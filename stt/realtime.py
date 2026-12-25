"""Realtime microphone transcription pipeline."""

from __future__ import annotations

import asyncio
import importlib
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from .engines import RuntimeSTTEngineLoader
from .settings import STTSettings


SAMPLE_RATE = 16_000
BLOCK_MS = 200
MAX_UTTERANCE_SEC = 30
FINAL_SILENCE_SEC = 3.6


@dataclass
class RealtimeStatus:
    running: bool = False
    engine_loaded: bool = False
    vad_backend: str = "none"
    microphone_id: str = ""
    error: str = ""
    started_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "running": self.running,
            "engine_loaded": self.engine_loaded,
            "vad_backend": self.vad_backend,
            "microphone_id": self.microphone_id,
            "error": self.error,
            "started_at": self.started_at,
        }


class RealtimeTranscriptionService:
    def __init__(self, runtime_loader: RuntimeSTTEngineLoader) -> None:
        self.runtime_loader = runtime_loader
        self.status = RealtimeStatus()
        self._settings: STTSettings | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._audio_queue: queue.Queue[bytes] = queue.Queue(maxsize=64)
        self._clients: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = []
        self._client_lock = threading.RLock()
        self._muted_until: float = 0.0
        self._manual_mute: bool = False

    def set_muted(self, muted: bool) -> None:
        self._manual_mute = bool(muted)
        if muted:
            self._drain_audio_queue()

    def mute_for(self, seconds: float) -> None:
        self._muted_until = max(self._muted_until, time.monotonic() + max(0.0, float(seconds)))
        self._drain_audio_queue()

    def is_muted(self) -> bool:
        return self._manual_mute or (time.monotonic() < self._muted_until)

    def start(self, settings: STTSettings) -> dict[str, Any]:
        if self.status.running:
            return {"success": True, "status": self.status.to_dict()}
        load_status = self.runtime_loader.load(settings)
        if not load_status.get("loaded"):
            self.status.error = load_status.get("error", "STT runtime failed to load")
            return {"success": False, "status": self.status.to_dict(), "error": self.status.error}
        self._settings = settings
        self._stop.clear()
        self._drain_audio_queue()
        self.status = RealtimeStatus(
            running=True,
            engine_loaded=True,
            vad_backend="loading",
            microphone_id=settings.microphone_id,
            started_at=time.time(),
        )
        self._thread = threading.Thread(target=self._run, daemon=True, name="stt-realtime")
        self._thread.start()
        self._broadcast({"type": "status", "status": self.status.to_dict()})
        return {"success": True, "status": self.status.to_dict()}

    def _drain_audio_queue(self) -> None:
        """Drop stale microphone blocks before a new live listening session."""
        while True:
            try:
                self._audio_queue.get_nowait()
            except queue.Empty:
                return

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        self.status.running = False
        self._broadcast({"type": "status", "status": self.status.to_dict()})
        return {"success": True, "status": self.status.to_dict()}

    def add_client(self) -> asyncio.Queue[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=128)
        with self._client_lock:
            self._clients.append((loop, q))
        q.put_nowait({"type": "status", "status": self.status.to_dict()})
        return q

    def remove_client(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        with self._client_lock:
            self._clients = [(loop, item) for loop, item in self._clients if item is not q]

    def _run(self) -> None:
        try:
            sd = importlib.import_module("sounddevice")
        except Exception as exc:
            self.status.running = False
            self.status.error = f"sounddevice is not available: {exc}"
            self._broadcast({"type": "error", "error": self.status.error})
            return

        vad = VoiceActivityDetector(self._settings.vad_sensitivity if self._settings else 0.55)
        self.status.vad_backend = vad.backend
        self._broadcast({"type": "status", "status": self.status.to_dict()})

        def callback(indata, frames, time_info, status) -> None:
            if status:
                self._broadcast({"type": "warning", "warning": str(status)})
            if self.is_muted():
                return
            try:
                self._audio_queue.put_nowait(bytes(indata))
            except queue.Full:
                self._broadcast({"type": "warning", "warning": "audio queue full; dropping microphone block"})

        device = self._settings.microphone_id if self._settings and self._settings.microphone_id else None
        try:
            with sd.RawInputStream(
                samplerate=SAMPLE_RATE,
                blocksize=int(SAMPLE_RATE * BLOCK_MS / 1000),
                dtype="int16",
                channels=1,
                device=device,
                callback=callback,
            ):
                self._process_audio(vad)
        except Exception as exc:
            self.status.running = False
            self.status.error = str(exc) or type(exc).__name__
            self._broadcast({"type": "error", "error": self.status.error})

    def _process_audio(self, vad: "VoiceActivityDetector") -> None:
        speech = bytearray()
        silence_blocks = 0
        while not self._stop.is_set():
            try:
                chunk = self._audio_queue.get(timeout=0.25)
            except queue.Empty:
                continue
            if self.is_muted():
                speech.clear()
                silence_blocks = 0
                continue
            voiced = vad.is_speech(chunk)
            if voiced:
                speech.extend(chunk)
                silence_blocks = 0
                if len(speech) >= SAMPLE_RATE * 2 * MAX_UTTERANCE_SEC:
                    self._transcribe(bytes(speech), partial=False)
                    speech.clear()
            elif speech:
                silence_blocks += 1
                if silence_blocks >= max(1, int(FINAL_SILENCE_SEC * 1000 / BLOCK_MS)):
                    self._transcribe(bytes(speech), partial=False)
                    speech.clear()
                    silence_blocks = 0
        if speech:
            self._transcribe(bytes(speech), partial=False)
        self.status.running = False
        self._broadcast({"type": "status", "status": self.status.to_dict()})

    def _transcribe(self, pcm: bytes, partial: bool) -> None:
        if not self._settings:
            return
        try:
            text = self.runtime_loader.transcribe_pcm16(pcm, SAMPLE_RATE, self._settings.language)
            if text:
                self._broadcast({"type": "partial" if partial else "final", "text": text, "ts": time.time()})
        except Exception as exc:
            self._broadcast({"type": "error", "error": str(exc) or type(exc).__name__})

    def _broadcast(self, payload: dict[str, Any]) -> None:
        with self._client_lock:
            clients = list(self._clients)
        for loop, q in clients:
            try:
                asyncio.run_coroutine_threadsafe(q.put(payload), loop)
            except RuntimeError:
                pass


class VoiceActivityDetector:
    def __init__(self, threshold: float) -> None:
        self.threshold = max(0.1, min(float(threshold), 0.95))
        self.backend = "rms"
        self._model = None
        try:
            self._torch = importlib.import_module("torch")
            self._model, _utils = self._torch.hub.load("snakers4/silero-vad", "silero_vad", trust_repo=True, verbose=False)
            self.backend = "silero-vad"
        except Exception:
            self._torch = None

    def is_speech(self, pcm16: bytes) -> bool:
        if self._model is not None and self._torch is not None:
            try:
                np = importlib.import_module("numpy")

                audio = np.frombuffer(pcm16, dtype=np.int16).astype("float32") / 32768.0
                tensor = self._torch.from_numpy(audio)
                probability = float(self._model(tensor, SAMPLE_RATE).item())
                return probability >= self.threshold
            except Exception:
                pass
        return rms_is_speech(pcm16, self.threshold)


def rms_is_speech(pcm16: bytes, threshold: float) -> bool:
    if not pcm16:
        return False
    total = 0
    count = 0
    for i in range(0, len(pcm16) - 1, 2):
        sample = int.from_bytes(pcm16[i : i + 2], "little", signed=True)
        total += sample * sample
        count += 1
    if not count:
        return False
    rms = (total / count) ** 0.5 / 32768.0
    return rms >= max(0.008, threshold * 0.05)

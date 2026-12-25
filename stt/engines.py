"""Runtime STT engine loading and transcription adapters."""

from __future__ import annotations

import json
import os
import importlib
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .downloads import ModelDownloadManager
from .hardware import HardwareDetector
from .settings import STTSettings

IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0
SW_HIDE = 0


@dataclass
class LoadedEngine:
    engine: str
    model_size: str
    device: str
    loaded: bool = False
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "engine": self.engine,
            "model_size": self.model_size,
            "device": self.device,
            "loaded": self.loaded,
            "error": self.error,
        }


class RuntimeSTTEngine:
    def transcribe_file(self, path: Path, language: str) -> str:
        raise NotImplementedError

    def transcribe_pcm16(self, pcm: bytes, sample_rate: int, language: str) -> str:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
            tmp = Path(handle.name)
        try:
            write_wav(tmp, pcm, sample_rate)
            return self.transcribe_file(tmp, language)
        finally:
            tmp.unlink(missing_ok=True)


class FasterWhisperRuntime(RuntimeSTTEngine):
    def __init__(self, model_name_or_path: str, device: str, compute_type: str, cpu_threads: int = 0) -> None:
        try:
            import av  # type: ignore

            _orig_av_open = av.open
            if not getattr(_orig_av_open, "_jarwis_metadata_patched", False):
                def _compat_av_open(*args: Any, **kwargs: Any) -> Any:
                    kwargs.pop("metadata_errors", None)
                    return _orig_av_open(*args, **kwargs)

                _compat_av_open._jarwis_metadata_patched = True  # type: ignore[attr-defined]
                av.open = _compat_av_open
        except Exception:
            pass
        WhisperModel = importlib.import_module("faster_whisper").WhisperModel

        kwargs: dict[str, Any] = {"device": device, "compute_type": compute_type}
        if cpu_threads > 0:
            kwargs["cpu_threads"] = cpu_threads
        self.model = WhisperModel(model_name_or_path, **kwargs)

    def transcribe_file(self, path: Path, language: str) -> str:
        segments, _info = self.model.transcribe(str(path), language=language or None, vad_filter=True, beam_size=1)
        return " ".join(segment.text.strip() for segment in segments).strip()


class OpenAIWhisperRuntime(RuntimeSTTEngine):
    def __init__(self, size: str, device: str, download_root: Path) -> None:
        whisper = importlib.import_module("whisper")

        self.model = whisper.load_model(size, device=device, download_root=str(download_root))

    def transcribe_file(self, path: Path, language: str) -> str:
        result = self.model.transcribe(str(path), language=language or None, fp16=False)
        return str(result.get("text") or "").strip()


class WhisperCppRuntime(RuntimeSTTEngine):
    def __init__(self, model_file: Path, binary_path: str, cpu_threads: int = 0) -> None:
        self.model_file = model_file
        self.binary_path = binary_path or os.environ.get("WHISPER_CPP_BIN", "")
        self.cpu_threads = cpu_threads
        if not self.binary_path:
            raise RuntimeError("Set STT setting whisper_cpp_binary or WHISPER_CPP_BIN to whisper-cli executable.")
        if not Path(self.binary_path).exists():
            raise RuntimeError(f"whisper.cpp binary not found: {self.binary_path}")

    def transcribe_file(self, path: Path, language: str) -> str:
        out = Path(tempfile.mkstemp(suffix=".json")[1])
        try:
            cmd = [
                self.binary_path,
                "-m",
                str(self.model_file),
                "-f",
                str(path),
                "-oj",
                "-of",
                str(out.with_suffix("")),
                "-l",
                language or "auto",
            ]
            if self.cpu_threads > 0:
                cmd.extend(["-t", str(self.cpu_threads)])
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
                creationflags=CREATE_NO_WINDOW,
                startupinfo=_hidden_startupinfo(),
            )
            json_path = out if out.exists() else out.with_suffix(".json")
            if proc.returncode != 0:
                raise RuntimeError((proc.stderr or proc.stdout or "whisper.cpp failed").strip())
            if json_path.exists():
                data = json.loads(json_path.read_text(encoding="utf-8"))
                transcript = data.get("transcription") or data.get("text")
                if isinstance(transcript, list):
                    return " ".join(str(item.get("text", "")) for item in transcript if isinstance(item, dict)).strip()
                return str(transcript or "").strip()
            return proc.stdout.strip()
        finally:
            out.unlink(missing_ok=True)
            out.with_suffix(".json").unlink(missing_ok=True)


class RuntimeSTTEngineLoader:
    def __init__(self, models: ModelDownloadManager, hardware: HardwareDetector) -> None:
        self.models = models
        self.hardware = hardware
        self.runtime: RuntimeSTTEngine | None = None
        self.loaded = LoadedEngine(engine="", model_size="", device="", loaded=False)

    def load(self, settings: STTSettings) -> dict[str, Any]:
        engine, _, size = settings.selected_model.partition(":")
        device = self._resolve_device(settings)
        try:
            if engine == "faster-whisper":
                path = self.models.model_path(settings.selected_model)
                model_ref = str(path) if self.models.verify_installed(settings.selected_model)["ok"] else size
                compute_type = "float16" if device == "cuda" else "int8"
                self.runtime = FasterWhisperRuntime(model_ref, device=device, compute_type=compute_type, cpu_threads=settings.cpu_threads)
            elif engine == "openai-whisper":
                self.runtime = OpenAIWhisperRuntime(size=size, device=device, download_root=self.models.models_root / "whisper")
            elif engine == "whisper.cpp":
                model_path = self._whisper_cpp_model_file(settings.selected_model)
                self.runtime = WhisperCppRuntime(model_path, settings.whisper_cpp_binary, cpu_threads=settings.cpu_threads)
                device = "cpu"
            else:
                raise RuntimeError(f"unsupported STT engine: {engine}")
            self.loaded = LoadedEngine(engine=engine, model_size=size, device=device, loaded=True)
        except Exception as exc:
            self.runtime = None
            self.loaded = LoadedEngine(engine=engine, model_size=size, device=device, loaded=False, error=str(exc))
        return self.loaded.to_dict()

    def unload(self) -> dict[str, Any]:
        self.runtime = None
        self.loaded = LoadedEngine(engine="", model_size="", device="", loaded=False)
        return self.loaded.to_dict()

    def status(self) -> dict[str, Any]:
        return self.loaded.to_dict()

    def transcribe_pcm16(self, pcm: bytes, sample_rate: int, language: str) -> str:
        if not self.runtime:
            raise RuntimeError("STT runtime is not loaded")
        return self.runtime.transcribe_pcm16(pcm, sample_rate, language)

    def _resolve_device(self, settings: STTSettings) -> str:
        if settings.compute_device == "cpu":
            return "cpu"
        if settings.compute_device == "cuda":
            return "cuda"
        return "cuda" if self.hardware.detect().cuda_available else "cpu"

    def _whisper_cpp_model_file(self, model_id: str) -> Path:
        path = self.models.model_path(model_id)
        files = sorted(path.glob("ggml-*.bin"))
        if not files:
            raise RuntimeError(f"whisper.cpp model is not installed: {model_id}")
        return files[0]


def write_wav(path: Path, pcm: bytes, sample_rate: int) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm)


def _hidden_startupinfo() -> subprocess.STARTUPINFO | None:
    if not IS_WINDOWS:
        return None
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = SW_HIDE
    return startupinfo

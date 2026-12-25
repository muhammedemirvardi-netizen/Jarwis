"""Local adaptive VAD, noise-floor tracking, and Turkish natural command/wake gate.

Runs 100% locally (numpy only, zero cloud traffic) to decide when microphone
audio should wake up and be streamed to Gemini Live, and when Jarwis should
stay in sleep mode without sending background room audio to the cloud.
"""

from __future__ import annotations

import collections
import re
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Deque

import numpy as np

# Normalized Turkish character map for resilient matching against ASR quirks
_TR_TRANS = str.maketrans({
    "ç": "c",
    "ğ": "g",
    "ı": "i",
    "İ": "i",
    "ö": "o",
    "ş": "s",
    "ü": "u",
    "â": "a",
    "î": "i",
    "û": "u",
})

WAKE_WORDS = (
    "jarvis",
    "jarwis",
    "carvis",
    "jarviz",
    "jarvi",
    "hey jarvis",
    "hey jarwis",
    "alo jarvis",
    "alo jarwis",
    "merhaba jarvis",
    "merhaba jarwis",
    "selam jarvis",
    "selam jarwis",
    "uyan jarvis",
    "uyan jarwis",
    "dinle jarvis",
    "dinle jarwis",
    "efendim jarvis",
    "uyansana",
    "uyan artik",
    "uyan",
    "dinle beni",
    "beni dinle",
    "uyku modundan cik",
    "aktif ol",
)

SLEEP_PHRASES = (
    "kendini kapat",
    "kendini kapa",
    "sagir mod",
    "sagir moda gec",
    "sus artik",
    "sussana",
    "bi sus",
    "bir sus",
    "sus",
    "uyku modu",
    "uyku moduna gec",
    "uykuya gec",
    "uyu artik",
    "uyu jarvis",
    "uyu jarwis",
    "uyuyabilirsin",
    "dinleme beni",
    "beni dinleme",
    "dinlemeyi birak",
    "dinlemeyi durdur",
    "beklemeye gec",
    "beklemede kal",
    "sessiz moda gec",
    "sessize al kendini",
    "kendini sessize al",
    "simdi uyu",
    "rahat ol",
    "uyu",
)

# Natural Turkish command verbs/keywords that should wake Jarwis even without
# explicitly saying "Jarwis" first.
NATURAL_COMMAND_PATTERNS = (
    # App / media / web actions
    r"\b(ac|acar misin|acabilir misin|calistir|baslat|goster|getir)\b",
    r"\b(kapat|kapa|kapatir misin|durdur|duraklat|sustur|sessize al|devam et)\b",
    r"\b(ara|arat|aramaya yaz|bul|sorgula|ogren|bak)\b",
    r"\b(tikla|bas|sec|yaz|sil|kaydir|yukari|asagi|geri|ileri)\b",
    r"\b(tam ekran|kucult|buyut|sekme|pencere|tarayici|chrome|youtube|spotify|steam|discord|whatsapp)\b",
    r"\b(sesi ac|sesi kis|ses ac|ses kis|kisar misin|kis|yukselt|dusur|azalt|artir|sonraki|onceki|video|muzik|sarki|film)\b",
    # Info / assistant queries
    r"\b(hava durumu|saat kac|bugun gunlerden|tarih ne|haberler|doviz|dolar|euro|altin)\b",
    r"\b(hatirlat|alarm|zamanlayici|not al|not et|planla|gorev ekle)\b",
    r"\b(ekran goruntusu|ekrana bak|ekranda ne var|ne goruyorsun|yardim et|yardim)\b",
    r"\b(ram temizle|sistem durumu|sicaklik|cpu|gpu|bilgisayari kapat|yeniden baslat|uyut)\b",
    r"\b(telegram|mesaj gonder|mail|dosya)\b",
    r"\b(nasil|nedir|kimdir|ne demek|cevir|ozetle|anlat|hesapla)\b",
)

_COMPILED_COMMAND_RE = [re.compile(p) for p in NATURAL_COMMAND_PATTERNS]


def normalize_tr(text: str) -> str:
    lowered = unicodedata.normalize("NFKC", text or "").lower().translate(_TR_TRANS)
    lowered = re.sub(r"[^a-z0-9\s]", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def classify_utterance(text: str) -> str:
    """Classify a Turkish transcript as 'sleep', 'wake', 'command', or 'ignore'."""
    norm = normalize_tr(text)
    if not norm:
        return "ignore"

    # Check explicit sleep phrases first (avoid matching "bilgisayari uyut" as assistant sleep)
    if "bilgisayar" not in norm and "pc" not in norm:
        for phrase in SLEEP_PHRASES:
            if norm == phrase or re.search(rf"\b{re.escape(phrase)}\b", norm):
                # Very short single-word "uyu" / "sus" only triggers if phrase is exact or short utterance
                if phrase in ("uyu", "sus") and len(norm.split()) > 3:
                    continue
                return "sleep"

    for phrase in WAKE_WORDS:
        if re.search(rf"\b{re.escape(phrase)}\b", norm):
            return "wake"

    # Fuzzy match common ASR distortions of "jarvis" / "jarwis"
    if re.search(r"\b(j|c|y)ar[vw]i[sz]?\b", norm):
        return "wake"

    for rx in _COMPILED_COMMAND_RE:
        if rx.search(norm):
            return "command"

    return "ignore"


@dataclass
class GateDecision:
    should_stream: bool
    triggered_wake: bool = False
    went_to_sleep: bool = False
    flush_frames: list[bytes] = field(default_factory=list)
    rms: float = 0.0
    snr: float = 0.0
    speech_ratio: float = 0.0
    mode: str = "sleeping"


class LocalWakeGate:
    """Adaptive local speech detector with sleep/wake state machine.

    Features:
    - Adaptive EMA noise floor (works in noisy rooms with fan/AC/traffic).
    - Speech-band FFT ratio (300-3400 Hz) to reject keyboard clicks & low hum.
    - Consecutive voiced frame confirmation to cut false triggers.
    - Pre-roll ring buffer (~640ms) so waking up never clips the first word.
    - Automatic return to sleep after inactivity (no cloud mic streaming in sleep).
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        frame_ms: int = 40,
        pre_roll_ms: int = 640,
        sleep_timeout_sec: float = 25.0,
        min_speech_frames: int = 3,
        snr_threshold: float = 2.8,
        min_rms: float = 0.012,
        min_speech_ratio: float = 0.42,
        false_wake_cooldown_sec: float = 1.2,
    ) -> None:
        self.sample_rate = max(8000, int(sample_rate))
        self.frame_ms = max(10, int(frame_ms))
        self.sleep_timeout_sec = max(5.0, float(sleep_timeout_sec))
        self.min_speech_frames = max(2, int(min_speech_frames))
        self.snr_threshold = max(1.6, float(snr_threshold))
        self.min_rms = max(0.004, float(min_rms))
        self.min_speech_ratio = max(0.2, min(0.85, float(min_speech_ratio)))
        self.false_wake_cooldown_sec = max(0.3, float(false_wake_cooldown_sec))

        pre_roll_len = max(4, int(pre_roll_ms / self.frame_ms))
        self._pre_roll: Deque[bytes] = collections.deque(maxlen=pre_roll_len)

        # Start in sleeping mode? No — user expects Jarwis ready immediately on launch,
        # OR sleep after inactivity. Starting awake gives instant responsiveness while
        # auto-sleeping stops continuous cloud mic streaming when idle.
        self._mode: str = "awake"
        self._deaf_mode: bool = False
        self._noise_floor: float = 0.006
        self._voiced_streak: int = 0
        self._last_voice_ts: float = time.monotonic()
        self._last_sleep_ts: float = 0.0
        self._last_wake_ts: float = time.monotonic()
        self._last_snr: float = 0.0
        self._last_rms: float = 0.0
        self._last_speech_ratio: float = 0.0
        self._last_wake_reason: str = "startup"
        self._cloud_blocked_frames: int = 0
        self._cloud_sent_frames: int = 0
        self._wake_count: int = 0
        self._sleep_count: int = 0
        self._speculative_wake: bool = False

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def is_sleeping(self) -> bool:
        return self._mode == "sleeping"

    def status(self) -> dict[str, object]:
        return {
            "wake_mode": self._mode,
            "sleeping": self.is_sleeping,
            "deaf_mode": self._deaf_mode,
            "sleep_timeout_sec": self.sleep_timeout_sec,
            "noise_floor": round(self._noise_floor, 5),
            "last_rms": round(self._last_rms, 5),
            "last_snr": round(self._last_snr, 2),
            "last_speech_ratio": round(self._last_speech_ratio, 3),
            "last_wake_reason": self._last_wake_reason,
            "cloud_blocked_frames": self._cloud_blocked_frames,
            "cloud_sent_frames": self._cloud_sent_frames,
            "wake_count": self._wake_count,
            "sleep_count": self._sleep_count,
        }

    def force_sleep(self, reason: str = "manual", deaf: bool = False) -> bool:
        was_deaf = self._deaf_mode
        if deaf:
            self._deaf_mode = True
        if self._mode == "sleeping" and (was_deaf == self._deaf_mode):
            return False
        self._mode = "sleeping"
        self._voiced_streak = 0
        self._speculative_wake = False
        self._last_sleep_ts = time.monotonic()
        self._last_wake_reason = reason
        self._sleep_count += 1
        return True

    def force_wake(self, reason: str = "manual", speculative: bool = False) -> bool:
        now = time.monotonic()
        was_sleeping = self._mode == "sleeping"
        self._mode = "awake"
        if not speculative:
            self._deaf_mode = False
        self._voiced_streak = 0
        self._last_voice_ts = now
        self._last_wake_ts = now
        self._last_wake_reason = reason
        self._speculative_wake = speculative
        if was_sleeping:
            self._wake_count += 1
        return was_sleeping

    def confirm_transcript(self, text: str) -> str:
        """Process recognized user transcript to drive sleep/wake transitions.

        Returns the classification: 'sleep', 'wake', 'command', or 'ignore'.
        """
        norm = normalize_tr(text)
        kind = classify_utterance(text)
        if kind == "sleep":
            is_deaf_cmd = any(p in norm for p in ("kendini kapat", "kendini kapa", "sagir mod", "dinleme beni", "beni dinleme", "sus"))
            self.force_sleep(
                reason=f"voice_deaf:{norm[:32]}" if is_deaf_cmd else f"voice_sleep:{norm[:32]}",
                deaf=is_deaf_cmd,
            )
        elif kind in ("wake", "command"):
            self._speculative_wake = False
            self._deaf_mode = False
            self._last_voice_ts = time.monotonic()
            self._last_wake_reason = f"voice_{kind}"
            if self._mode == "sleeping":
                self.force_wake(reason=f"voice_{kind}", speculative=False)
        elif self._speculative_wake or self._deaf_mode:
            # In speculative wake or deaf mode, ignore casual chatter and stay/return to sleep.
            self.force_sleep(reason="deaf_ignored_chatter" if self._deaf_mode else "false_trigger_filtered", deaf=self._deaf_mode)
        return kind

    def analyze_frame(self, pcm16: bytes) -> tuple[float, float, float, bool]:
        """Compute (rms, snr, speech_band_ratio, is_speech) purely locally."""
        if not pcm16 or len(pcm16) < 4:
            return 0.0, 0.0, 0.0, False

        samples = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        if samples.size < 16:
            return 0.0, 0.0, 0.0, False

        rms = float(np.sqrt(np.mean(samples * samples)))
        # Compute normalized speech-band energy (300 - 3400 Hz) using rFFT
        windowed = samples * np.hanning(samples.size)
        spectrum = np.abs(np.fft.rfft(windowed))
        freqs = np.fft.rfftfreq(samples.size, d=1.0 / self.sample_rate)
        power = spectrum * spectrum
        total_power = float(np.sum(power)) + 1e-12
        speech_mask = (freqs >= 300.0) & (freqs <= 3400.0)
        speech_ratio = float(np.sum(power[speech_mask]) / total_power)

        # Zero-crossing rate check to reject impulsive clicks/pops
        zcr = float(np.mean(np.abs(np.diff(np.signbit(samples))).astype(np.float32)))
        valid_zcr = 0.01 <= zcr <= 0.48

        noise_floor = max(0.0025, self._noise_floor)
        snr = rms / noise_floor
        # In very noisy environments raise required absolute RMS slightly automatically
        adaptive_min_rms = max(self.min_rms, noise_floor * 2.1)
        is_speech = (
            rms >= adaptive_min_rms
            and snr >= self.snr_threshold
            and speech_ratio >= self.min_speech_ratio
            and valid_zcr
        )

        # Update adaptive noise floor slowly when NOT speaking
        if not is_speech:
            alpha = 0.06 if rms < self._noise_floor else 0.02
            self._noise_floor = max(0.002, min(0.08, (1.0 - alpha) * self._noise_floor + alpha * rms))

        return rms, snr, speech_ratio, is_speech

    def process_frame(self, pcm16: bytes, now: float | None = None) -> GateDecision:
        """Process one PCM16 frame and decide whether to stream to cloud."""
        ts = time.monotonic() if now is None else now
        rms, snr, speech_ratio, is_speech = self.analyze_frame(pcm16)
        self._last_rms = rms
        self._last_snr = snr
        self._last_speech_ratio = speech_ratio

        if self._mode == "awake":
            if is_speech:
                self._last_voice_ts = ts
                self._voiced_streak = min(self.min_speech_frames + 2, self._voiced_streak + 1)
            elif ts - self._last_voice_ts >= self.sleep_timeout_sec:
                # Auto-enter sleep mode to stop sending silence/noise to cloud.
                self.force_sleep(reason="inactivity_timeout")
                self._pre_roll.clear()
                self._pre_roll.append(pcm16)
                self._cloud_blocked_frames += 1
                return GateDecision(
                    should_stream=False,
                    went_to_sleep=True,
                    rms=rms,
                    snr=snr,
                    speech_ratio=speech_ratio,
                    mode=self._mode,
                )

            self._cloud_sent_frames += 1
            return GateDecision(
                should_stream=True,
                rms=rms,
                snr=snr,
                speech_ratio=speech_ratio,
                mode=self._mode,
            )

        # Sleeping mode: keep frame only in local pre-roll ring buffer.
        self._pre_roll.append(pcm16)

        if ts - self._last_sleep_ts < self.false_wake_cooldown_sec:
            self._cloud_blocked_frames += 1
            return GateDecision(
                should_stream=False,
                rms=rms,
                snr=snr,
                speech_ratio=speech_ratio,
                mode=self._mode,
            )

        if is_speech:
            self._voiced_streak += 1
            if self._voiced_streak >= self.min_speech_frames:
                flush = list(self._pre_roll)
                self._pre_roll.clear()
                self.force_wake(reason="local_vad_speech", speculative=True)
                self._cloud_sent_frames += len(flush)
                return GateDecision(
                    should_stream=True,
                    triggered_wake=True,
                    flush_frames=flush,
                    rms=rms,
                    snr=snr,
                    speech_ratio=speech_ratio,
                    mode=self._mode,
                )
        else:
            self._voiced_streak = max(0, self._voiced_streak - 1)

        self._cloud_blocked_frames += 1
        return GateDecision(
            should_stream=False,
            rms=rms,
            snr=snr,
            speech_ratio=speech_ratio,
            mode=self._mode,
        )

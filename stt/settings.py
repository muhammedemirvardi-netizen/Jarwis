"""Persistent STT settings storage."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .catalog import ENGINES, MODEL_SIZES, PERFORMANCE_MODES


@dataclass
class STTSettings:
    selected_model: str = "faster-whisper:base"
    preferred_engine: str = "faster-whisper"
    language: str = "tr"
    transcription_mode: str = "balanced"
    microphone_id: str = ""
    vad_sensitivity: float = 0.55
    compute_device: str = "auto"
    cpu_threads: int = 0
    whisper_cpp_binary: str = ""
    updated_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class STTSettingsStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> STTSettings:
        if not self.path.exists():
            return STTSettings(updated_at=time.time())
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return STTSettings(updated_at=time.time())
        return sanitize_settings(payload)

    def save(self, patch: dict[str, Any]) -> STTSettings:
        current = self.load().to_dict()
        current.update(patch or {})
        current["updated_at"] = time.time()
        settings = sanitize_settings(current)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as handle:
            json.dump(settings.to_dict(), handle, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)
        return settings


def sanitize_settings(payload: dict[str, Any]) -> STTSettings:
    raw = payload if isinstance(payload, dict) else {}
    selected_model = str(raw.get("selected_model") or "faster-whisper:base").strip()
    engine, _, size = selected_model.partition(":")
    preferred_engine = str(raw.get("preferred_engine") or engine or "faster-whisper").strip()
    if preferred_engine not in ENGINES:
        preferred_engine = "faster-whisper"
    if engine not in ENGINES:
        engine = preferred_engine
    if size not in MODEL_SIZES:
        size = "base"
    mode = str(raw.get("transcription_mode") or "balanced").strip()
    if mode not in PERFORMANCE_MODES:
        mode = "balanced"
    device = str(raw.get("compute_device") or "auto").strip().lower()
    if device not in {"auto", "cuda", "cpu"}:
        device = "auto"
    try:
        vad = float(raw.get("vad_sensitivity", 0.55))
    except (TypeError, ValueError):
        vad = 0.55
    try:
        threads = int(raw.get("cpu_threads", 0))
    except (TypeError, ValueError):
        threads = 0
    return STTSettings(
        selected_model=f"{engine}:{size}",
        preferred_engine=preferred_engine,
        language=str(raw.get("language") or "tr").strip()[:12] or "tr",
        transcription_mode=mode,
        microphone_id=str(raw.get("microphone_id") or "").strip()[:160],
        vad_sensitivity=max(0.1, min(vad, 0.95)),
        compute_device=device,
        cpu_threads=max(0, min(threads, 64)),
        whisper_cpp_binary=str(raw.get("whisper_cpp_binary") or "").strip(),
        updated_at=float(raw.get("updated_at") or time.time()),
    )

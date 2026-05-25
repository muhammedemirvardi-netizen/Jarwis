"""Facade that wires STT hardware, recommendations, models, runtime, and realtime."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarwis_core import data_dir

from .downloads import ModelDownloadManager
from .engines import RuntimeSTTEngineLoader
from .hardware import HardwareDetector
from .recommendation import RecommendationEngine
from .realtime import RealtimeTranscriptionService
from .settings import STTSettingsStore


class STTService:
    def __init__(self, root: Path | None = None) -> None:
        base = root or data_dir().parent
        self.models_root = base / "models"
        self.settings = STTSettingsStore(data_dir() / "stt_settings.json")
        self.hardware = HardwareDetector(self.models_root)
        self.recommendations = RecommendationEngine()
        self.models = ModelDownloadManager(self.models_root)
        self.runtime = RuntimeSTTEngineLoader(self.models, self.hardware)
        self.realtime = RealtimeTranscriptionService(self.runtime)

    def overview(self) -> dict[str, Any]:
        hardware = self.hardware.detect()
        settings = self.settings.load()
        recommendation = self.recommendations.recommend(hardware, settings.transcription_mode)
        return {
            "hardware": hardware.to_dict(),
            "settings": settings.to_dict(),
            "recommendation": recommendation,
            "models": self.models.list_models(),
            "runtime": self.runtime.status(),
            "realtime": self.realtime.status.to_dict(),
            "downloads": self.models.list_jobs(),
        }

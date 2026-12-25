"""Facade that wires STT hardware, recommendations, models, runtime, and realtime."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from contextlib import contextmanager
import socket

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
        self.offline_enforced = True

    def overview(self) -> dict[str, Any]:
        hardware = self.hardware.detect()
        settings = self.settings.load()
        recommendation = self.recommendations.recommend(hardware, settings.transcription_mode)
        settings = self.settings.save(
            {
                "selected_model": recommendation["model_id"],
                "preferred_engine": recommendation["engine"],
                "compute_device": recommendation["device"],
                "transcription_mode": recommendation["performance_mode"],
            }
        )
        return {
            "hardware": hardware.to_dict(),
            "settings": settings.to_dict(),
            "recommendation": recommendation,
            "models": self.models.list_models(),
            "runtime": self.runtime.status(),
            "realtime": self.realtime.status.to_dict(),
            "downloads": self.models.list_jobs(),
            "offline": self.offline_status(settings.selected_model),
        }

    def load_runtime_offline(self) -> dict[str, Any]:
        """Load the selected STT runtime while blocking outbound sockets."""
        settings = self.settings.load()
        with self._offline_network_guard():
            return self.runtime.load(settings)

    def offline_status(self, selected_model: str = "") -> dict[str, Any]:
        """Return a compact status card payload for offline STT readiness."""
        settings = self.settings.load()
        model_id = selected_model or settings.selected_model
        installed = self.models.verify_installed(model_id).get("ok")
        engine, _, size = model_id.partition(":")
        return {
            "model_name": model_id,
            "engine": engine,
            "model_size": size or "base",
            "offline_enforced": self.offline_enforced,
            "ready": bool(installed or engine == "openai-whisper"),
            "label": "Çevrimdışı hazır" if installed or engine == "openai-whisper" else "Hazır değil",
        }

    def ensure_recommended_model(self, auto_download: bool = True) -> dict[str, Any]:
        """Select the best local STT model and queue its download when missing."""
        settings = self.settings.load()
        rec = self.recommendations.recommend(self.hardware.detect(), settings.transcription_mode)
        saved = self.settings.save(
            {
                "selected_model": rec["model_id"],
                "preferred_engine": rec["engine"],
                "compute_device": rec["device"],
                "transcription_mode": rec["performance_mode"],
                "language": settings.language or "tr",
            }
        )
        installed = self.models.verify_installed(rec["model_id"]).get("ok")
        active_jobs = [
            job for job in self.models.list_jobs()
            if job.get("model_id") == rec["model_id"] and job.get("status") in {"queued", "running", "paused"}
        ]
        job = None
        if auto_download and not installed and not active_jobs:
            try:
                job = self.models.create_job(rec["model_id"])
            except Exception as exc:
                job = {"success": False, "error": str(exc), "model_id": rec["model_id"]}
        return {
            "success": bool(installed or job or active_jobs),
            "settings": saved.to_dict(),
            "recommendation": rec,
            "installed": bool(installed),
            "job": job,
            "active_job": active_jobs[0] if active_jobs else None,
        }

    @contextmanager
    def _offline_network_guard(self):
        """Temporarily deny outbound network attempts made by STT loaders."""
        if not self.offline_enforced:
            yield
            return
        old_connect = socket.socket.connect
        old_create_connection = socket.create_connection

        def blocked_connect(*_args, **_kwargs):
            raise OSError("STT çevrimdışı modu dış ağ erişimini engelledi")

        socket.socket.connect = blocked_connect
        socket.create_connection = blocked_connect
        try:
            yield
        finally:
            socket.socket.connect = old_connect
            socket.create_connection = old_create_connection

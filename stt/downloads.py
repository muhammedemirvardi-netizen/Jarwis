"""HuggingFace model download and installation manager."""

from __future__ import annotations

import hashlib
import importlib
import http.client
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .catalog import MODEL_CATALOG, ModelDefinition


MANIFEST_NAME = "jarwis_model_manifest.json"


@dataclass
class DownloadJob:
    id: str
    model_id: str
    status: str = "queued"
    progress: float = 0.0
    downloaded_bytes: int = 0
    total_bytes: int = 0
    error: str = ""
    retry_count: int = 0
    current_file: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ModelDownloadManager:
    def __init__(self, models_root: Path) -> None:
        self.models_root = models_root
        self.models_root.mkdir(parents=True, exist_ok=True)
        (self.models_root / "whisper").mkdir(exist_ok=True)
        (self.models_root / "faster-whisper").mkdir(exist_ok=True)
        (self.models_root / "gguf").mkdir(exist_ok=True)
        self._jobs: dict[str, DownloadJob] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._pause_flags: dict[str, threading.Event] = {}
        self._cancel_flags: dict[str, threading.Event] = {}
        self._lock = threading.RLock()

    def model_path(self, model_id: str) -> Path:
        model = self._model(model_id)
        return self.models_root / model.local_dir

    def list_models(self) -> list[dict[str, Any]]:
        rows = []
        for model in MODEL_CATALOG.values():
            path = self.model_path(model.id)
            installed = self.verify_installed(model.id)["ok"]
            rows.append(
                {
                    **model.to_dict(),
                    "installed": installed,
                    "path": str(path),
                    "manifest": _read_manifest(path),
                }
            )
        return rows

    def verify_installed(self, model_id: str) -> dict[str, Any]:
        path = self.model_path(model_id)
        manifest = _read_manifest(path)
        if not manifest:
            return {"ok": False, "error": "manifest missing"}
        files = manifest.get("files") or []
        for row in files:
            rel = row.get("path")
            expected = row.get("sha256")
            if not rel or not expected:
                return {"ok": False, "error": "manifest invalid"}
            target = path / rel
            if not target.exists():
                return {"ok": False, "error": f"missing file: {rel}"}
            if sha256_file(target) != expected:
                return {"ok": False, "error": f"checksum mismatch: {rel}"}
        return {"ok": True, "path": str(path), "manifest": manifest}

    def create_job(self, model_id: str) -> dict[str, Any]:
        self._model(model_id)
        with self._lock:
            existing = next((job for job in self._jobs.values() if job.model_id == model_id and job.status in {"queued", "running", "paused"}), None)
            if existing:
                return existing.to_dict()
            job = DownloadJob(id=uuid.uuid4().hex, model_id=model_id)
            self._jobs[job.id] = job
            self._pause_flags[job.id] = threading.Event()
            self._cancel_flags[job.id] = threading.Event()
            thread = threading.Thread(target=self._run_job, args=(job.id,), daemon=True, name=f"stt-download-{job.id[:8]}")
            self._threads[job.id] = thread
            thread.start()
            return job.to_dict()

    def get_job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return {"error": "job not found"}
            return job.to_dict()

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            return [job.to_dict() for job in sorted(self._jobs.values(), key=lambda item: item.created_at, reverse=True)]

    def pause(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            if job_id in self._pause_flags:
                self._pause_flags[job_id].set()
            return self.get_job(job_id)

    def resume(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            if job_id in self._pause_flags:
                self._pause_flags[job_id].clear()
            job = self._jobs.get(job_id)
            thread = self._threads.get(job_id)
            if job and job.status == "paused" and (not thread or not thread.is_alive()):
                thread = threading.Thread(target=self._run_job, args=(job.id,), daemon=True, name=f"stt-download-{job.id[:8]}")
                self._threads[job.id] = thread
                thread.start()
            return self.get_job(job_id)

    def cancel(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            if job_id in self._cancel_flags:
                self._cancel_flags[job_id].set()
            return self.get_job(job_id)

    def delete_model(self, model_id: str) -> dict[str, Any]:
        path = self.model_path(model_id)
        if not path.exists():
            return {"success": True, "deleted": False}
        for item in sorted(path.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            if item.is_file():
                item.unlink(missing_ok=True)
            elif item.is_dir():
                try:
                    item.rmdir()
                except OSError:
                    pass
        try:
            path.rmdir()
        except OSError:
            pass
        return {"success": True, "deleted": True}

    def _run_job(self, job_id: str) -> None:
        job = self._jobs[job_id]
        try:
            model = self._model(job.model_id)
            files = resolve_hf_files(model)
            target_root = self.model_path(model.id)
            target_root.mkdir(parents=True, exist_ok=True)
            job.status = "running"
            self._touch(job)
            file_sizes = []
            for filename in files:
                size = remote_size(model.repo_id, filename)
                file_sizes.append((filename, size))
            job.total_bytes = sum(size for _name, size in file_sizes if size > 0)
            manifest_files = []
            for filename, expected_size in file_sizes:
                if self._cancel_flags[job_id].is_set():
                    job.status = "cancelled"
                    self._touch(job)
                    return
                while self._pause_flags[job_id].is_set():
                    job.status = "paused"
                    self._touch(job)
                    time.sleep(0.25)
                    if self._cancel_flags[job_id].is_set():
                        job.status = "cancelled"
                        self._touch(job)
                        return
                job.status = "running"
                job.current_file = filename
                self._touch(job)
                target = target_root / filename
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.is_file() and expected_size > 0 and target.stat().st_size == expected_size:
                    downloaded = expected_size
                    job.downloaded_bytes += downloaded
                    job.progress = min(0.999, job.downloaded_bytes / job.total_bytes) if job.total_bytes else job.progress
                else:
                    downloaded = self._download_file(model.repo_id, filename, target, job, job_id, expected_size)
                manifest_files.append({"path": filename, "sha256": sha256_file(target), "bytes": downloaded})
            manifest = {
                "model_id": model.id,
                "engine": model.engine,
                "size": model.size,
                "repo_id": model.repo_id,
                "files": manifest_files,
                "installed_at": time.time(),
            }
            with (target_root / MANIFEST_NAME).open("w", encoding="utf-8") as handle:
                json.dump(manifest, handle, indent=2)
            job.progress = 1.0
            job.status = "completed"
            job.current_file = ""
            self._touch(job)
        except Exception as exc:
            job.status = "cancelled" if self._cancel_flags[job_id].is_set() else "failed"
            job.error = str(exc) or type(exc).__name__
            self._touch(job)

    def _download_file(self, repo_id: str, filename: str, target: Path, job: DownloadJob, job_id: str, expected_size: int = 0) -> int:
        url = hf_file_url(repo_id, filename)
        part = target.with_suffix(target.suffix + ".part")
        attempt = 0
        while True:
            self._wait_until_running(job, job_id)
            resume_at = part.stat().st_size if part.exists() else 0
            if expected_size and resume_at == expected_size:
                os.replace(part, target)
                return target.stat().st_size
            if expected_size and resume_at > expected_size:
                part.unlink(missing_ok=True)
                job.downloaded_bytes = max(0, job.downloaded_bytes - resume_at)
                resume_at = 0
            request = urllib.request.Request(url)
            if resume_at:
                request.add_header("Range", f"bytes={resume_at}-")
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    status_code = int(getattr(response, "status", 200) or 200)
                    if resume_at and status_code == 200:
                        # The host ignored Range; restart this file instead of corrupting it by appending.
                        job.downloaded_bytes = max(0, job.downloaded_bytes - resume_at)
                        resume_at = 0
                    elif resume_at and status_code == 206:
                        content_range = str(response.headers.get("Content-Range") or "")
                        if content_range and not content_range.lower().startswith(f"bytes {resume_at}-"):
                            raise OSError(f"unexpected Content-Range: {content_range}")
                    mode = "ab" if resume_at else "wb"
                    remaining_expected = int(response.headers.get("Content-Length") or 0)
                    received = 0
                    with part.open(mode) as handle:
                        while True:
                            self._wait_until_running(job, job_id)
                            chunk = response.read(1024 * 512)
                            if not chunk:
                                break
                            handle.write(chunk)
                            received += len(chunk)
                            job.downloaded_bytes += len(chunk)
                            if job.total_bytes:
                                job.progress = min(0.999, job.downloaded_bytes / job.total_bytes)
                            self._touch(job)
                    if remaining_expected and received != remaining_expected:
                        raise http.client.IncompleteRead(b"", remaining_expected - received)
                    actual_size = part.stat().st_size
                    if expected_size and actual_size != expected_size:
                        raise http.client.IncompleteRead(b"", max(0, expected_size - actual_size))
                os.replace(part, target)
                job.error = ""
                return target.stat().st_size
            except Exception as exc:
                if self._cancel_flags[job_id].is_set():
                    raise RuntimeError("download cancelled") from exc
                if not _is_retryable_download_error(exc):
                    raise
                attempt += 1
                job.retry_count += 1
                job.status = "retrying"
                job.error = f"Bağlantı hatası; {min(30, 2 ** min(attempt - 1, 5))} sn sonra kaldığı yerden denenecek: {exc}"
                self._touch(job)
                self._wait_retry(job, job_id, min(30, 2 ** min(attempt - 1, 5)))

    def _wait_until_running(self, job: DownloadJob, job_id: str) -> None:
        while self._pause_flags[job_id].is_set():
            job.status = "paused"
            self._touch(job)
            if self._cancel_flags[job_id].is_set():
                raise RuntimeError("download cancelled")
            time.sleep(0.25)
        if self._cancel_flags[job_id].is_set():
            raise RuntimeError("download cancelled")
        if job.status in {"paused", "retrying"}:
            job.status = "running"
            self._touch(job)

    def _wait_retry(self, job: DownloadJob, job_id: str, seconds: int) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self._cancel_flags[job_id].is_set():
                raise RuntimeError("download cancelled")
            if self._pause_flags[job_id].is_set():
                self._wait_until_running(job, job_id)
            time.sleep(min(0.5, max(0.05, deadline - time.monotonic())))

    def _model(self, model_id: str) -> ModelDefinition:
        model = MODEL_CATALOG.get(str(model_id or ""))
        if not model:
            raise ValueError(f"unknown STT model: {model_id}")
        return model

    @staticmethod
    def _touch(job: DownloadJob) -> None:
        job.updated_at = time.time()


def resolve_hf_files(model: ModelDefinition) -> list[str]:
    if model.files:
        return list(model.files)
    try:
        HfApi = importlib.import_module("huggingface_hub").HfApi
    except Exception as exc:
        raise RuntimeError("huggingface_hub is required for snapshot downloads") from exc
    api = HfApi()
    files = [name for name in api.list_repo_files(model.repo_id) if not name.endswith(".gitattributes")]
    if not files:
        raise RuntimeError(f"no files found in HuggingFace repo {model.repo_id}")
    return files


def hf_file_url(repo_id: str, filename: str) -> str:
    try:
        hf_hub_url = importlib.import_module("huggingface_hub").hf_hub_url

        return hf_hub_url(repo_id=repo_id, filename=filename)
    except Exception:
        safe_file = urllib.parse.quote(filename.replace("\\", "/"))
        return f"https://huggingface.co/{repo_id}/resolve/main/{safe_file}"


def remote_size(repo_id: str, filename: str) -> int:
    try:
        request = urllib.request.Request(hf_file_url(repo_id, filename), method="HEAD")
        with urllib.request.urlopen(request, timeout=20) as response:
            return int(response.headers.get("Content-Length") or 0)
    except (OSError, urllib.error.URLError, ValueError):
        return 0


def _is_retryable_download_error(exc: Exception) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in {408, 425, 429, 500, 502, 503, 504}
    if isinstance(exc, urllib.error.URLError):
        return True
    return isinstance(
        exc,
        (http.client.IncompleteRead, http.client.RemoteDisconnected, TimeoutError, ConnectionError, socket.timeout, socket.gaierror),
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_manifest(path: Path) -> dict[str, Any] | None:
    manifest = path / MANIFEST_NAME
    if not manifest.exists():
        return None
    try:
        with manifest.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None

"""Resumable, monitored HTTP downloads for JARWIS tasks."""

from __future__ import annotations

import http.client
import json
import os
import re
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


@dataclass
class DownloadJob:
    id: str
    url: str
    path: str
    status: str = "queued"
    downloaded_bytes: int = 0
    total_bytes: int = 0
    retry_count: int = 0
    error: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        row = asdict(self)
        row["progress"] = round(self.downloaded_bytes / self.total_bytes, 4) if self.total_bytes else 0.0
        return row


class ResumableDownloadManager:
    """Download HTTP(S) files to the user's profile and retry transient failures."""

    def __init__(self, store_dir: Path) -> None:
        self.store_dir = Path(store_dir)
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self._state_file = self.store_dir / "jobs.json"
        self._jobs: dict[str, DownloadJob] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._cancel: dict[str, threading.Event] = {}
        self._lock = threading.RLock()
        self._load()
        for job in list(self._jobs.values()):
            if job.status in {"queued", "running", "retrying"}:
                job.status = "retrying"
                self._start_thread(job.id)

    def start(self, url: str, destination: str) -> dict[str, Any]:
        normalized_url = str(url or "").strip()
        parsed = urllib.parse.urlsplit(normalized_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("A valid HTTP or HTTPS URL is required")
        path = Path(str(destination or "").strip()).expanduser()
        if not path.is_absolute():
            path = Path.home() / path
        path = path.resolve()
        try:
            path.relative_to(Path.home().resolve())
        except ValueError as exc:
            raise ValueError("Download path must be inside the current user's profile") from exc
        if path.exists() and path.is_dir():
            raise ValueError("Download destination must be a file path")

        with self._lock:
            path_job = next((job for job in self._jobs.values() if job.path == str(path) and job.status in {"queued", "running", "retrying"}), None)
            if path_job and path_job.url != normalized_url:
                raise ValueError("Another active download is already using this destination")
            existing = next((job for job in self._jobs.values() if job.url == normalized_url and job.path == str(path) and job.status in {"queued", "running", "retrying"}), None)
            if existing:
                return existing.to_dict()
            job = DownloadJob(id=uuid.uuid4().hex, url=normalized_url, path=str(path))
            self._jobs[job.id] = job
            self._cancel[job.id] = threading.Event()
            self._save_locked()
            self._start_thread(job.id)
            return job.to_dict()

    def get(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            return job.to_dict() if job else {"error": "download job not found"}

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [job.to_dict() for job in sorted(self._jobs.values(), key=lambda item: item.created_at, reverse=True)]

    def cancel(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return {"error": "download job not found"}
            if job_id in self._cancel:
                self._cancel[job_id].set()
            if job.status in {"queued", "retrying"}:
                job.status = "cancelled"
            self._touch_locked(job)
            return job.to_dict()

    def _start_thread(self, job_id: str) -> None:
        if job_id not in self._cancel:
            self._cancel[job_id] = threading.Event()
        thread = threading.Thread(target=self._run_job, args=(job_id,), daemon=True, name=f"jarwis-download-{job_id[:8]}")
        self._threads[job_id] = thread
        thread.start()

    def _run_job(self, job_id: str) -> None:
        job = self._jobs[job_id]
        target = Path(job.path)
        part = target.with_name(target.name + ".part")
        attempt = 0
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            while True:
                if self._cancel[job_id].is_set():
                    self._finish(job, "cancelled")
                    return
                resume_at = part.stat().st_size if part.exists() else 0
                if job.total_bytes and resume_at == job.total_bytes:
                    os.replace(part, target)
                    self._finish(job, "completed")
                    return
                if job.total_bytes and resume_at > job.total_bytes:
                    part.unlink(missing_ok=True)
                    resume_at = 0
                request = urllib.request.Request(job.url, headers={"User-Agent": "JARWIS-Omega/1.0"})
                if resume_at:
                    request.add_header("Range", f"bytes={resume_at}-")
                try:
                    with urllib.request.urlopen(request, timeout=30) as response:
                        status = int(getattr(response, "status", 200) or 200)
                        if resume_at and status == 200:
                            resume_at = 0
                        elif resume_at and status == 206:
                            content_range = str(response.headers.get("Content-Range") or "")
                            match = re.match(r"bytes\s+(\d+)-(\d+)/(\d+|\*)", content_range, re.I)
                            if match and int(match.group(1)) != resume_at:
                                part.unlink(missing_ok=True)
                                resume_at = 0
                                raise urllib.error.URLError("server returned an unexpected byte range")
                            if match and match.group(3) != "*":
                                job.total_bytes = int(match.group(3))
                        length = int(response.headers.get("Content-Length") or 0)
                        if status == 200 and length:
                            job.total_bytes = length
                        elif status == 206 and length and not job.total_bytes:
                            job.total_bytes = resume_at + length
                        job.downloaded_bytes = resume_at
                        job.status = "running"
                        job.error = ""
                        self._touch(job)
                        received = 0
                        with part.open("ab" if resume_at else "wb") as handle:
                            while True:
                                if self._cancel[job_id].is_set():
                                    self._finish(job, "cancelled")
                                    return
                                chunk = response.read(512 * 1024)
                                if not chunk:
                                    break
                                handle.write(chunk)
                                received += len(chunk)
                                job.downloaded_bytes = resume_at + received
                                if received % (4 * 512 * 1024) < len(chunk):
                                    self._touch(job)
                        if length and received != length:
                            raise http.client.IncompleteRead(b"", max(0, length - received))
                        actual = part.stat().st_size
                        if job.total_bytes and actual != job.total_bytes:
                            raise http.client.IncompleteRead(b"", max(0, job.total_bytes - actual))
                    os.replace(part, target)
                    job.downloaded_bytes = target.stat().st_size
                    self._finish(job, "completed")
                    return
                except Exception as exc:
                    if self._cancel[job_id].is_set():
                        self._finish(job, "cancelled")
                        return
                    if not _retryable(exc):
                        self._finish(job, "failed", str(exc))
                        return
                    attempt += 1
                    job.retry_count += 1
                    job.status = "retrying"
                    delay = min(30, 2 ** min(attempt - 1, 5))
                    job.error = f"Bağlantı koptu; {delay} sn sonra indirme kaldığı yerden sürecek: {exc}"
                    self._touch(job)
                    if self._cancel[job_id].wait(delay):
                        self._finish(job, "cancelled")
                        return
        except Exception as exc:
            self._finish(job, "failed", str(exc))

    def _finish(self, job: DownloadJob, status: str, error: str = "") -> None:
        with self._lock:
            job.status = status
            job.error = error
            self._touch_locked(job)

    def _touch(self, job: DownloadJob) -> None:
        with self._lock:
            self._touch_locked(job)

    def _touch_locked(self, job: DownloadJob) -> None:
        job.updated_at = time.time()
        self._save_locked()

    def _save_locked(self) -> None:
        temp = self._state_file.with_suffix(".tmp")
        payload = {job_id: job.to_dict() for job_id, job in self._jobs.items()}
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, self._state_file)

    def _load(self) -> None:
        try:
            payload = json.loads(self._state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(payload, dict):
            return
        for job_id, raw in payload.items():
            if not isinstance(raw, dict):
                continue
            try:
                job = DownloadJob(
                    id=str(raw.get("id") or job_id),
                    url=str(raw.get("url") or ""),
                    path=str(raw.get("path") or ""),
                    status=str(raw.get("status") or "failed"),
                    downloaded_bytes=int(raw.get("downloaded_bytes") or 0),
                    total_bytes=int(raw.get("total_bytes") or 0),
                    retry_count=int(raw.get("retry_count") or 0),
                    error=str(raw.get("error") or ""),
                    created_at=float(raw.get("created_at") or time.time()),
                    updated_at=float(raw.get("updated_at") or time.time()),
                )
                if job.url and job.path:
                    parsed = urllib.parse.urlsplit(job.url)
                    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
                        continue
                    path = Path(job.path).resolve()
                    path.relative_to(Path.home().resolve())
                    job.path = str(path)
                    self._jobs[job.id] = job
            except (TypeError, ValueError, OSError):
                continue


def _retryable(exc: Exception) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in {408, 425, 429, 500, 502, 503, 504}
    return isinstance(exc, (urllib.error.URLError, http.client.IncompleteRead, http.client.RemoteDisconnected, TimeoutError, ConnectionError, socket.timeout, socket.gaierror))

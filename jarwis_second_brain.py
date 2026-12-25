"""Second Brain: local-only window activity timeline & searchable personal memory."""

from __future__ import annotations

import datetime as dt
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import jarwis_core


def _active_title() -> str:
    if os.name != "nt":
        return ""
    try:
        import ctypes

        u = ctypes.windll.user32
        hwnd = u.GetForegroundWindow()
        if not hwnd:
            return ""
        n = u.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(min(n + 1, 240))
        u.GetWindowTextW(hwnd, buf, len(buf))
        return buf.value.strip()
    except Exception:
        return ""


class SecondBrain:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (jarwis_core.data_dir() / "second_brain.jsonl")
        self._enabled = True
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_title = ""

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="jarwis-second-brain", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        self._enabled = bool(enabled)
        return {"enabled": self._enabled}

    def record(self, title: str, kind: str = "window") -> None:
        t = str(title or "").strip()[:200]
        if not t:
            return
        entry = {
            "ts": time.time(),
            "time": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "kind": kind,
            "title": t,
        }
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def search(self, query: str = "", limit: int = 25) -> list[dict[str, Any]]:
        q = str(query or "").lower().strip()
        if not self._path.exists():
            return []
        rows: list[dict[str, Any]] = []
        with self._lock:
            lines = self._path.read_text(encoding="utf-8", errors="ignore").splitlines()
        for line in reversed(lines):
            try:
                item = json.loads(line)
            except Exception:
                continue
            if q and q not in str(item.get("title") or "").lower() and q not in str(item.get("time") or "").lower():
                continue
            rows.append(item)
            if len(rows) >= max(1, min(100, limit)):
                break
        return rows

    def _loop(self) -> None:
        while not self._stop.is_set():
            if self._enabled:
                title = _active_title()
                if title and title != self._last_title:
                    self._last_title = title
                    try:
                        self.record(title)
                    except Exception:
                        pass
            if self._stop.wait(12.0):
                break

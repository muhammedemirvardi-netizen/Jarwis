"""Foreground app usage tracker with daily/category aggregation."""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import psutil

from ai_client import generate_text
from jarwis_core import data_dir, load_json, save_json
from jarwis_services import NotificationCenter


DISPLAY_NAMES = {
    "chrome.exe": ["Google Chrome", "Tarayıcı"],
    "msedge.exe": ["Microsoft Edge", "Tarayıcı"],
    "firefox.exe": ["Firefox", "Tarayıcı"],
    "code.exe": ["VS Code", "Üretkenlik"],
    "devenv.exe": ["Visual Studio", "Üretkenlik"],
    "photoshop.exe": ["Adobe Photoshop", "Üretkenlik"],
    "obs64.exe": ["OBS Studio", "Medya"],
    "spotify.exe": ["Spotify", "Medya"],
    "vlc.exe": ["VLC", "Medya"],
    "valorant-win64-shipping.exe": ["Valorant", "Oyun"],
    "league of legends.exe": ["League of Legends", "Oyun"],
    "robloxplayerbeta.exe": ["Roblox", "Oyun"],
    "steam.exe": ["Steam", "Oyun"],
    "explorer.exe": ["Windows Gezgini", "Sistem"],
}

CATEGORY_TRANSLATIONS = {
    "Browser": "Tarayıcı",
    "Productivity": "Üretkenlik",
    "Media": "Medya",
    "Gaming": "Oyun",
    "System": "Sistem",
    "Other": "Diğer",
}


class UsageTracker:
    """Sample the active foreground window and aggregate app usage."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or data_dir()
        self.log_path = self.root / "app_usage_log.json"
        self.map_path = self.root / "process_display_names.json"
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._last_flush = time.time()
        self._last_process = ""
        self._last_tick = time.time()
        if not self.map_path.exists():
            save_json(self.map_path, {key: {"display_name": value[0], "category": value[1], "daily_limit_minutes": 0} for key, value in DISPLAY_NAMES.items()})

    def start(self) -> None:
        """Start usage sampling in a background thread."""
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="jarwis-usage-tracker")
        self._thread.start()

    def stop(self) -> None:
        """Stop usage sampling."""
        self._stop.set()

    def today(self) -> dict[str, Any]:
        """Return today's app usage sorted by time."""
        return {"date": _today(), "entries": self._entries_for(_today())}

    def week(self) -> dict[str, Any]:
        """Return current week daily usage breakdown."""
        days = [_today_date() - timedelta(days=offset) for offset in range(6, -1, -1)]
        return {"days": [{"date": day.isoformat(), "entries": self._entries_for(day.isoformat())} for day in days]}

    def summary(self, days: int = 7) -> dict[str, Any]:
        """Return aggregate app totals for the last N days."""
        totals: dict[str, dict[str, Any]] = {}
        for day in _last_days(days):
            for entry in self._entries_for(day):
                row = totals.setdefault(entry["process"], {**entry, "seconds": 0})
                row["seconds"] += int(entry.get("seconds") or 0)
        return {"days": days, "entries": sorted(totals.values(), key=lambda row: row["seconds"], reverse=True)}

    def categories(self, days: int = 7) -> dict[str, Any]:
        """Return aggregate category totals for the last N days."""
        totals = defaultdict(int)
        for entry in self.summary(days).get("entries", []):
            totals[entry.get("category") or "Diğer"] += int(entry.get("seconds") or 0)
        return {"days": days, "categories": [{"category": key, "seconds": value} for key, value in sorted(totals.items(), key=lambda row: row[1], reverse=True)]}

    def insights(self, days: int = 7) -> dict[str, Any]:
        """Generate an AI weekly summary from usage data."""
        payload = {"summary": self.summary(days), "categories": self.categories(days)}
        try:
            text = generate_text(
                "Kullanıcı PC kullanım verilerini yorumlayan Türkçe bir verimlilik koçusun.",
                "Şu kullanım verisini 4-5 cümlede yorumla, oyun/üretkenlik/tarayıcı oranlarını belirt ve nazik öneriler ver:\n" + str(payload),
                timeout=45,
                task_type="power",
            )
        except Exception:
            cats = payload["categories"].get("categories", [])
            top = cats[0]["category"] if cats else "Diğer"
            text = f"Son {days} günde en baskın kategori {top}. Detaylı AI özeti için API anahtarını kontrol et."
        return {"days": days, "insight": text, **payload}

    def set_display_name(self, process: str, display_name: str, category: str, daily_limit_minutes: int = 0) -> dict[str, Any]:
        """Update friendly process name, category, and optional daily limit."""
        mapping = self._mapping()
        key = process.strip().lower()
        mapping[key] = {
            "display_name": str(display_name or process).strip(),
            "category": str(category or "Diğer").strip(),
            "daily_limit_minutes": max(0, int(daily_limit_minutes or 0)),
        }
        save_json(self.map_path, mapping)
        return {"process": key, **mapping[key]}

    def _loop(self) -> None:
        while not self._stop.wait(5.0):
            try:
                now = time.time()
                process = self._foreground_process()
                elapsed = max(1, int(now - self._last_tick))
                self._last_tick = now
                if process:
                    self._add_seconds(process, elapsed)
                    self._check_limit(process)
                if now - self._last_flush >= 300:
                    self._last_flush = now
                    self._flush_touch()
            except Exception:
                continue

    def _foreground_process(self) -> str:
        if psutil.WINDOWS:
            try:
                import win32gui
                import win32process

                hwnd = win32gui.GetForegroundWindow()
                _tid, pid = win32process.GetWindowThreadProcessId(hwnd)
                return (psutil.Process(pid).name() or "").lower()
            except Exception:
                return ""
        return ""

    def _add_seconds(self, process: str, seconds: int) -> None:
        log = self._log()
        today = _today()
        row = next((item for item in log if item.get("date") == today), None)
        if not row:
            row = {"date": today, "entries": []}
            log.append(row)
        entries = row.setdefault("entries", [])
        entry = next((item for item in entries if item.get("process") == process), None)
        meta = self._meta(process)
        if not entry:
            entry = {"process": process, "display_name": meta["display_name"], "category": meta["category"], "seconds": 0}
            entries.append(entry)
        entry["seconds"] = int(entry.get("seconds") or 0) + seconds
        entry["display_name"] = meta["display_name"]
        entry["category"] = meta["category"]
        save_json(self.log_path, log[-120:])

    def _check_limit(self, process: str) -> None:
        meta = self._meta(process)
        limit = int(meta.get("daily_limit_minutes") or 0)
        if not limit:
            return
        entry = next((row for row in self._entries_for(_today()) if row.get("process") == process), None)
        if entry and int(entry.get("seconds") or 0) >= limit * 60 and not entry.get("limit_warned"):
            entry["limit_warned"] = True
            NotificationCenter().push(f"{meta['display_name']} günlük kullanım limitini geçti.", "guardian", {"process": process})

    def _entries_for(self, day: str) -> list[dict[str, Any]]:
        row = next((item for item in self._log() if item.get("date") == day), None)
        entries = list(row.get("entries", [])) if isinstance(row, dict) else []
        for entry in entries:
            entry.update({k: v for k, v in self._meta(entry.get("process", "")).items() if k in {"display_name", "category"}})
        return sorted(entries, key=lambda item: int(item.get("seconds") or 0), reverse=True)

    def _mapping(self) -> dict[str, Any]:
        data = load_json(self.map_path, {})
        return data if isinstance(data, dict) else {}

    def _meta(self, process: str) -> dict[str, Any]:
        mapping = self._mapping()
        key = str(process or "").lower()
        row = mapping.get(key) or {}
        category = CATEGORY_TRANSLATIONS.get(str(row.get("category") or ""), row.get("category") or "Diğer")
        return {"display_name": row.get("display_name") or key or "Bilinmeyen", "category": category, "daily_limit_minutes": int(row.get("daily_limit_minutes") or 0)}

    def _log(self) -> list[dict[str, Any]]:
        rows = load_json(self.log_path, [])
        return rows if isinstance(rows, list) else []

    def _flush_touch(self) -> None:
        save_json(self.log_path, self._log())


def _today_date() -> date:
    return datetime.now().date()


def _today() -> str:
    return _today_date().isoformat()


def _last_days(days: int) -> list[str]:
    count = max(1, min(int(days or 7), 60))
    return [(_today_date() - timedelta(days=offset)).isoformat() for offset in range(count)]

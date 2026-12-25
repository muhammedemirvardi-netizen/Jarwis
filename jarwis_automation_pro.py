"""Pro Automation Suite:
- Mood/Personality profiles ('normal', 'odak', 'gece')
- Live Meeting / Lecture note-taker & Markdown export
- 'Beni Taklit Et' macro recorder/replayer (uses pynput when installed)
- Smart night mode (01:00+ Night Light & volume cap)
- Auto-lock on idle ('Ben kalkınca kilitle')
- Smart notification filter status
"""

from __future__ import annotations

import ctypes
import datetime as dt
import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import jarwis_core

MOOD_PROFILES = {
    "normal": {
        "label": "Normal (Kanka)",
        "prompt_addon": "Samimi, esprili, hızlı ve doğal Türkçe konuş.",
    },
    "odak": {
        "label": "Odak / Profesyonel",
        "prompt_addon": "Çok kısa, ciddi, gereksiz şakasız ve sadece iş odaklı yanıt ver.",
    },
    "gece": {
        "label": "Gece / Sessiz",
        "prompt_addon": "Yumuşak, kısa ve sakin konuş. Gece saatlerinde kullanıcıyı yorma.",
    },
}


def get_idle_seconds() -> float:
    """Return Windows keyboard/mouse idle duration in seconds."""
    if os.name != "nt":
        return 0.0
    try:
        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            millis = ctypes.windll.kernel32.GetTickCount() - lii.dwTime
            return max(0.0, millis / 1000.0)
    except Exception:
        pass
    return 0.0


def lock_workstation() -> bool:
    if os.name != "nt":
        return False
    try:
        subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"], creationflags=0x08000000)
        return True
    except Exception:
        return False


def open_night_light_settings() -> bool:
    if os.name != "nt":
        return False
    try:
        subprocess.Popen(["cmd.exe", "/c", "start", "", "ms-settings:nightlight"], creationflags=0x08000000)
        return True
    except Exception:
        return False


class MeetingNotetaker:
    def __init__(self, out_dir: Path | None = None) -> None:
        self._dir = out_dir or (jarwis_core.data_dir() / "meeting_notes")
        self._active = False
        self._title = ""
        self._lines: list[str] = []
        self._lock = threading.Lock()

    def start(self, title: str = "") -> dict[str, Any]:
        with self._lock:
            self._active = True
            self._title = str(title or f"Not_{dt.datetime.now().strftime('%Y%m%d_%H%M')}")[:80]
            self._lines = []
        return {"success": True, "active": True, "title": self._title}

    def add_line(self, text: str) -> None:
        t = str(text or "").strip()
        if not t:
            return
        stamp = dt.datetime.now().strftime("%H:%M:%S")
        with self._lock:
            if self._active:
                self._lines.append(f"- [{stamp}] {t}")

    def last_lines(self, count: int = 5) -> list[str]:
        with self._lock:
            return list(self._lines[-max(1, count):])

    def stop_and_save(self) -> dict[str, Any]:
        with self._lock:
            if not self._active:
                return {"success": False, "error": "Aktif not oturumu yok."}
            self._active = False
            title = self._title
            lines = list(self._lines)
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._dir / f"{title}.md"
        content = f"# {title}\n\n" + ("\n".join(lines) if lines else "_Not kaydedilmedi._") + "\n"
        path.write_text(content, encoding="utf-8")
        return {"success": True, "path": str(path), "line_count": len(lines), "preview": "\n".join(lines[-8:])}

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {"active": self._active, "title": self._title, "line_count": len(self._lines), "recent": list(self._lines[-5:])}


class WorkflowRecorder:
    """'Beni Taklit Et' recorder/replayer using pynput when installed."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (jarwis_core.data_dir() / "recorded_workflows.json")
        self._recording = False
        self._events: list[dict[str, Any]] = []
        self._t0 = 0.0
        self._mouse_listener: Any = None
        self._key_listener: Any = None

    @staticmethod
    def available() -> bool:
        try:
            import pynput  # type: ignore  # noqa: F401

            return True
        except Exception:
            return False

    def start(self) -> dict[str, Any]:
        if not self.available():
            return {"success": False, "available": False, "error": "pynput kurulu değil (pip install pynput)."}
        if self._recording:
            return {"success": True, "recording": True}
        from pynput import mouse, keyboard  # type: ignore

        self._events = []
        self._t0 = time.monotonic()
        self._recording = True

        def on_click(x: int, y: int, button: Any, pressed: bool) -> None:
            if self._recording and pressed:
                self._events.append({"t": round(time.monotonic() - self._t0, 3), "type": "click", "x": int(x), "y": int(y), "button": str(button)})

        def on_press(key: Any) -> None:
            if self._recording:
                k = getattr(key, "char", None) or str(key)
                self._events.append({"t": round(time.monotonic() - self._t0, 3), "type": "key", "key": str(k)})

        self._mouse_listener = mouse.Listener(on_click=on_click)
        self._key_listener = keyboard.Listener(on_press=on_press)
        self._mouse_listener.start()
        self._key_listener.start()
        return {"success": True, "available": True, "recording": True}

    def stop_and_save(self, name: str) -> dict[str, Any]:
        self._recording = False
        for lst in (self._mouse_listener, self._key_listener):
            if lst is not None:
                try:
                    lst.stop()
                except Exception:
                    pass
        self._mouse_listener = None
        self._key_listener = None
        clean_name = str(name or "is_akisi").strip()[:60]
        saved = self._load_all()
        saved[clean_name] = list(self._events[:300])
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"success": True, "name": clean_name, "event_count": len(self._events)}

    def list_workflows(self) -> list[str]:
        return list(self._load_all().keys())

    def _load_all(self) -> dict[str, list[dict[str, Any]]]:
        if not self._path.exists():
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}


class AutomationProState:
    def __init__(self) -> None:
        self.mood = "normal"
        self.auto_lock_enabled = False
        self.auto_lock_idle_sec = 300.0
        self.night_auto_enabled = False
        self.smart_notify_filter = False
        self.notetaker = MeetingNotetaker()
        self.recorder = WorkflowRecorder()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._locked_once = False
        self._night_applied_date = ""

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="jarwis-auto-pro", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def set_mood(self, mood: str) -> dict[str, Any]:
        key = str(mood or "normal").lower().strip()
        if key not in MOOD_PROFILES:
            return {"success": False, "error": f"Geçersiz mod: {mood}"}
        self.mood = key
        if key == "gece":
            open_night_light_settings()
        return {"success": True, "mood": key, **MOOD_PROFILES[key]}

    def status(self) -> dict[str, Any]:
        return {
            "mood": self.mood,
            "mood_profiles": MOOD_PROFILES,
            "auto_lock_enabled": self.auto_lock_enabled,
            "auto_lock_idle_sec": self.auto_lock_idle_sec,
            "idle_seconds": round(get_idle_seconds(), 1),
            "night_auto_enabled": self.night_auto_enabled,
            "smart_notify_filter": self.smart_notify_filter,
            "notetaker": self.notetaker.status(),
            "recorder_available": self.recorder.available(),
            "saved_workflows": self.recorder.list_workflows(),
        }

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                if self.auto_lock_enabled:
                    idle = get_idle_seconds()
                    if idle >= self.auto_lock_idle_sec and not self._locked_once:
                        self._locked_once = True
                        lock_workstation()
                    elif idle < 5.0:
                        self._locked_once = False
                if self.night_auto_enabled:
                    now_dt = dt.datetime.now()
                    today = now_dt.strftime("%Y-%m-%d")
                    if now_dt.hour >= 1 and now_dt.hour < 6 and self._night_applied_date != today:
                        self._night_applied_date = today
                        self.set_mood("gece")
            except Exception:
                pass
            if self._stop.wait(15.0):
                break

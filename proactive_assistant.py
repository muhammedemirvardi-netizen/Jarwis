"""Proactive context monitor for JARWIS.

Watches CPU, RAM, known game launches, and error/unresponsive foreground windows
in a lightweight background daemon thread with per-category cooldowns so it
offers genuinely helpful suggestions without spamming the user.
"""

from __future__ import annotations

import os
import re
import threading
import time
import uuid
from typing import Any, Callable

import psutil

GAME_PROCESS_NAMES = {
    "cs2.exe",
    "valorant.exe",
    "valorant-win64-shipping.exe",
    "leagueoflegends.exe",
    "league of legends.exe",
    "gta5.exe",
    "eldenring.exe",
    "cyberpunk2077.exe",
    "fortniteclient-win64-shipping.exe",
    "r5apex.exe",
    "rocketleague.exe",
    "minecraft.windows.exe",
    "javaw.exe",
    "dota2.exe",
    "overwatch.exe",
    "rustclient.exe",
    "tslgame.exe",
    "rdr2.exe",
    "starfield.exe",
    "hogwartslegacy.exe",
}

ERROR_TITLE_RE = re.compile(
    r"(yanıt vermiyor|not responding|uygulama hatası|application error|fatal error|"
    r"exception|çöktü|crash|çalışmayı durdurdu|has stopped working)",
    re.IGNORECASE,
)

OPPORTUNITY_TITLE_RE = re.compile(
    r"(giriş yap|oturum aç|sign in|log in|login|setup|kurulum|installer|yükle|download|indirilenler)",
    re.IGNORECASE,
)


def _foreground_window_title() -> str:
    if os.name != "nt":
        return ""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(min(length + 1, 256))
        user32.GetWindowTextW(hwnd, buf, len(buf))
        return buf.value.strip()
    except Exception:
        return ""


class ProactiveAssistant:
    def __init__(
        self,
        on_suggestion: Callable[[dict[str, Any]], None] | None = None,
        poll_interval_sec: float = 6.0,
    ) -> None:
        self._enabled = True
        self._poll_interval = max(3.0, float(poll_interval_sec))
        self._on_suggestion = on_suggestion
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._suggestions: list[dict[str, Any]] = []
        self._dismissed_ids: set[str] = set()
        self._cooldowns: dict[str, float] = {}
        self._seen_games: set[str] = set()
        self._high_cpu_streak = 0
        self._last_error_title = ""
        self._last_opportunity_title = ""

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="jarwis-proactive", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self._enabled = bool(enabled)
        return self.status()

    def status(self) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            active = [
                dict(s)
                for s in self._suggestions
                if s["id"] not in self._dismissed_ids and s.get("expires_at", now + 1) > now
            ]
            self._suggestions = active[-12:]
            return {
                "enabled": self._enabled,
                "running": bool(self._thread and self._thread.is_alive()),
                "suggestions": list(reversed(active)),
                "count": len(active),
            }

    def dismiss(self, suggestion_id: str) -> dict[str, Any]:
        with self._lock:
            self._dismissed_ids.add(str(suggestion_id or ""))
            self._suggestions = [s for s in self._suggestions if s["id"] != suggestion_id]
        return self.status()

    def pop_suggestion(self, suggestion_id: str) -> dict[str, Any] | None:
        with self._lock:
            for idx, s in enumerate(self._suggestions):
                if s["id"] == suggestion_id:
                    self._dismissed_ids.add(suggestion_id)
                    return self._suggestions.pop(idx)
        return None

    def _can_emit(self, key: str, cooldown_sec: float) -> bool:
        now = time.monotonic()
        last = self._cooldowns.get(key, 0.0)
        if now - last < cooldown_sec:
            return False
        self._cooldowns[key] = now
        return True

    def _push(
        self,
        category: str,
        title: str,
        message: str,
        action_type: str,
        action_label: str,
        payload: dict[str, Any] | None = None,
        ttl_sec: float = 120.0,
    ) -> dict[str, Any]:
        now = time.time()
        item: dict[str, Any] = {
            "id": uuid.uuid4().hex[:10],
            "category": category,
            "title": title,
            "message": message,
            "action_type": action_type,
            "action_label": action_label,
            "payload": dict(payload or {}),
            "created_at": now,
            "expires_at": now + ttl_sec,
        }
        with self._lock:
            self._suggestions.append(item)
            self._suggestions = self._suggestions[-12:]
        if self._on_suggestion is not None:
            try:
                self._on_suggestion(dict(item))
            except Exception:
                pass
        return item

    def check_once(self) -> list[dict[str, Any]]:
        """Run one context inspection cycle (safe to call from tests)."""
        if not self._enabled:
            return []
        emitted: list[dict[str, Any]] = []

        # 1) RAM pressure check (+40% more proactive: lower threshold & shorter cooldown)
        try:
            vm = psutil.virtual_memory()
            if vm.percent >= 78.0 and self._can_emit("high_ram", 360.0):
                emitted.append(
                    self._push(
                        category="ram",
                        title="Yüksek RAM kullanımı",
                        message=f"RAM %{vm.percent:.0f} dolu. Hızlı RAM temizliği yapayım mı?",
                        action_type="clean_ram",
                        action_label="RAM Temizle",
                        payload={"percent": vm.percent},
                    )
                )
        except Exception:
            pass

        # 2) Sustained high CPU check
        try:
            cpu = psutil.cpu_percent(interval=0.1)
            if cpu >= 82.0:
                self._high_cpu_streak += 1
                if self._high_cpu_streak >= 2 and self._can_emit("high_cpu", 360.0):
                    self._high_cpu_streak = 0
                    emitted.append(
                        self._push(
                            category="cpu",
                            title="Yüksek CPU yükü",
                            message=f"İşlemci %{cpu:.0f} kullanımda. Sistem durumunu inceleyeyim mi?",
                            action_type="pc_health",
                            action_label="Sistemi İncele",
                            payload={"percent": cpu},
                        )
                    )
            else:
                self._high_cpu_streak = 0
        except Exception:
            pass

        # 3) Newly launched game check
        try:
            running_games: set[str] = set()
            for proc in psutil.process_iter(["name"]):
                name = str((proc.info or {}).get("name") or "").lower()
                if name in GAME_PROCESS_NAMES:
                    running_games.add(name)
            new_games = running_games - self._seen_games
            self._seen_games = running_games
            if new_games and self._can_emit("game_launch", 180.0):
                game_label = sorted(new_games)[0].replace(".exe", "").replace("-win64-shipping", "")
                emitted.append(
                    self._push(
                        category="game",
                        title="Oyun algılandı",
                        message=f"{game_label} açıldı. RAM temizleyip Turbo/Oyun modunu açayım mı?",
                        action_type="turbo_on",
                        action_label="Turbo + RAM Temizle",
                        payload={"game": game_label},
                    )
                )
        except Exception:
            pass

        # 4) Error / unresponsive foreground window title
        try:
            title = _foreground_window_title()
            if title and title != self._last_error_title and ERROR_TITLE_RE.search(title):
                if self._can_emit("error_window", 110.0):
                    self._last_error_title = title
                    short_title = title[:80]
                    emitted.append(
                        self._push(
                            category="error",
                            title="Hata penceresi algılandı",
                            message=f"\"{short_title}\" görünüyor. Ekrana bakıp yardımcı olayım mı?",
                            action_type="analyze_screen",
                            action_label="Ekrana Bak",
                            payload={"window_title": short_title},
                        )
                    )
            elif not title or not ERROR_TITLE_RE.search(title):
                self._last_error_title = ""

            # 5) Helpful shortcut suggestion for sign-in / setup / download windows
            if title and title != self._last_opportunity_title and OPPORTUNITY_TITLE_RE.search(title):
                if self._can_emit("opportunity_window", 210.0):
                    self._last_opportunity_title = title
                    short_title = title[:70]
                    emitted.append(
                        self._push(
                            category="tip",
                            title="Hızlı ipucu",
                            message=f"\"{short_title}\" açık. İstersen hızlı kısayol veya kurulum için yardımcı olabilirim.",
                            action_type="analyze_screen",
                            action_label="Yardım Al",
                            payload={"window_title": short_title},
                        )
                    )
            elif not title or not OPPORTUNITY_TITLE_RE.search(title):
                self._last_opportunity_title = ""
        except Exception:
            pass

        return emitted

    def _loop(self) -> None:
        # Initial warm delay so startup telemetry settles first
        if self._stop.wait(12.0):
            return
        while not self._stop.is_set():
            try:
                self.check_once()
            except Exception:
                pass
            if self._stop.wait(self._poll_interval):
                break

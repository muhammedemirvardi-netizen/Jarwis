"""Voice timers, reminders, and Morning Briefing / 'Günaydın Jarwis' scene."""

from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import jarwis_core


def parse_turkish_timer(text: str) -> dict[str, Any] | None:
    """Parse phrases like '25 dakika sonra mola ver de' or 'saat 20:00 de maç var hatırlat'."""
    low = str(text or "").strip().lower()
    if not low:
        return None

    m_rel = re.search(
        r"(\d+)\s*(saniye|sn|dakika|dk|saat)\s*(?:sonra)?\s*(.*?)(?:hat[iı]rlat|alarm|de|s[öo]yle)?$",
        low,
    )
    if m_rel and any(k in low for k in ("hatırlat", "hatirlat", "alarm", "zamanlay", "sonra", "mola")):
        amount = max(1, int(m_rel.group(1)))
        unit = m_rel.group(2)
        mult = 1 if unit in ("saniye", "sn") else 60 if unit in ("dakika", "dk") else 3600
        label = re.sub(r"\b(hatırlat|hatirlat|alarm|kur|de|söyle|soyle)\b", "", m_rel.group(3)).strip(" .,:;-")
        return {
            "trigger_at": time.time() + amount * mult,
            "delay_sec": amount * mult,
            "label": label or f"{amount} {unit} zamanlayıcısı",
        }

    m_abs = re.search(r"(?:saat\s+)?(\d{1,2})[:.](\d{2})(?:['’]?(?:de|da|te|ta))?\s*(.*)", low)
    if m_abs and any(k in low for k in ("hatırlat", "hatirlat", "alarm", "saat")):
        hh, mm = int(m_abs.group(1)), int(m_abs.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            now_dt = dt.datetime.now()
            target = now_dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if target <= now_dt:
                target += dt.timedelta(days=1)
            label = re.sub(r"\b(hatırlat|hatirlat|alarm|kur|de|söyle|soyle)\b", "", m_abs.group(3)).strip(" .,:;-")
            return {
                "trigger_at": target.timestamp(),
                "delay_sec": int((target - now_dt).total_seconds()),
                "label": label or f"Saat {hh:02d}:{mm:02d} hatırlatıcısı",
            }
    return None


class TimerReminderManager:
    def __init__(
        self,
        path: Path | None = None,
        on_fire: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._path = path or (jarwis_core.data_dir() / "timers.json")
        self._on_fire = on_fire
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="jarwis-timers", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _load(self) -> list[dict[str, Any]]:
        if not self._path.exists():
            return []
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save(self, items: list[dict[str, Any]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

    def list_active(self) -> list[dict[str, Any]]:
        now = time.time()
        with self._lock:
            return [i for i in self._load() if not i.get("fired") and float(i.get("trigger_at") or 0) > now]

    def add_timer(self, label: str, delay_sec: float | None = None, trigger_at: float | None = None) -> dict[str, Any]:
        now = time.time()
        when = float(trigger_at) if trigger_at is not None else now + max(1.0, float(delay_sec or 60.0))
        item = {
            "id": uuid.uuid4().hex[:8],
            "label": str(label or "Hatırlatıcı").strip()[:120],
            "created_at": now,
            "trigger_at": when,
            "fired": False,
        }
        with self._lock:
            items = self._load()
            items.append(item)
            self._save(items[-100:])
        return item

    def cancel(self, timer_id: str) -> bool:
        with self._lock:
            items = self._load()
            kept = [i for i in items if i.get("id") != timer_id]
            if len(kept) == len(items):
                return False
            self._save(kept)
            return True

    def check_due(self) -> list[dict[str, Any]]:
        now = time.time()
        fired_now: list[dict[str, Any]] = []
        with self._lock:
            items = self._load()
            changed = False
            for item in items:
                if not item.get("fired") and float(item.get("trigger_at") or 0) <= now:
                    item["fired"] = True
                    fired_now.append(dict(item))
                    changed = True
            if changed:
                self._save(items[-100:])
        for item in fired_now:
            if self._on_fire is not None:
                try:
                    self._on_fire(item)
                except Exception:
                    pass
        return fired_now

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.check_due()
            except Exception:
                pass
            if self._stop.wait(2.0):
                break


def build_morning_briefing() -> dict[str, Any]:
    """Assemble weather + system health + pending timers/tasks for 'Günaydın Jarwis'."""
    import psutil

    now_str = dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    vm = psutil.virtual_memory()
    cpu = psutil.cpu_percent(interval=0.1)
    active_timers = TimerReminderManager().list_active()

    weather_line = "Hava durumu alınamadı"
    try:
        import urllib.request

        with urllib.request.urlopen("https://wttr.in/Istanbul?format=%C+%t", timeout=3.5) as resp:
            w = resp.read().decode("utf-8", errors="ignore").strip()
            if w:
                weather_line = w
    except Exception:
        pass

    summary = (
        f"Günaydın kanka! Saat {now_str}. "
        f"Hava: {weather_line}. "
        f"Sistem: CPU %{cpu:.0f}, RAM %{vm.percent:.0f}. "
        f"Bekleyen hatırlatıcı: {len(active_timers)}."
    )
    return {
        "success": True,
        "timestamp": now_str,
        "weather": weather_line,
        "cpu_percent": cpu,
        "ram_percent": vm.percent,
        "active_timers": len(active_timers),
        "message": summary,
    }

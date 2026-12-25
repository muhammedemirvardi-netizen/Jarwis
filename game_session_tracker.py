"""Post-game session tracker and summary generator."""

from __future__ import annotations

import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import psutil

from jarwis_core import data_dir, load_json, save_json
from jarwis_services import NotificationCenter
from gpu_probe import max_gpu_load_percent


class GameSessionTracker:
    """Track known game sessions and persist post-game summaries."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or data_dir()
        self.path = self.root / "game_sessions.json"
        self.active: dict[str, dict[str, Any]] = {}

    def start_session(self, key: str, game_name: str, process_name: str) -> None:
        """Start tracking a game process if it is not already active."""
        if key in self.active:
            return
        self.active[key] = {"game": game_name, "process": process_name, "started_at": time.time(), "samples": []}

    def sample(self, active_keys: set[str], fps_turbo_active: bool, guardian_active: bool) -> None:
        """Sample CPU/RAM/GPU for active sessions and finalize ended ones."""
        now = time.time()
        for key, session in list(self.active.items()):
            if key not in active_keys:
                self.end_session(key, fps_turbo_active=fps_turbo_active, guardian_active=guardian_active)
                continue
            last = session.get("last_sample_at", 0)
            if now - float(last) < 10:
                continue
            session["last_sample_at"] = now
            mem = psutil.virtual_memory()
            session.setdefault("samples", []).append({
                "timestamp": now,
                "cpu_percent": psutil.cpu_percent(interval=None),
                "ram_gb": round((mem.total - mem.available) / (1024**3), 2),
                "ram_percent": mem.percent,
                "gpu_percent": _gpu_percent(),
            })

    def end_session(self, key: str, fps_turbo_active: bool, guardian_active: bool) -> dict[str, Any] | None:
        """Finalize a game session and push a notification."""
        session = self.active.pop(key, None)
        if not session:
            return None
        samples = session.get("samples") or []
        duration_minutes = round((time.time() - float(session.get("started_at") or time.time())) / 60, 1)
        avg_cpu = round(sum(float(s.get("cpu_percent") or 0) for s in samples) / len(samples), 1) if samples else 0
        peak_ram = max((float(s.get("ram_gb") or 0) for s in samples), default=0)
        peak_ram_percent = max((float(s.get("ram_percent") or 0) for s in samples), default=0)
        score = 100
        if avg_cpu > 80:
            score -= 10
        if peak_ram_percent > 90:
            score -= 15
        if not fps_turbo_active:
            score -= 5
        if not guardian_active:
            score -= 5
        summary = {
            "game": session.get("game") or session.get("process"),
            "date": datetime.now().astimezone().isoformat(timespec="seconds"),
            "duration_minutes": duration_minutes,
            "avg_cpu_percent": avg_cpu,
            "peak_ram_gb": round(peak_ram, 2),
            "fps_turbo_active": bool(fps_turbo_active),
            "guardian_active": bool(guardian_active),
            "performance_score": max(0, score),
        }
        rows = self.sessions(oldest_first=True)
        rows.append(summary)
        save_json(self.path, rows[-500:])
        NotificationCenter().push(f"{summary['game']} oturumu bitti. Skor: {summary['performance_score']}", "gaming", summary)
        return summary

    def sessions(self, oldest_first: bool = False) -> list[dict[str, Any]]:
        """List game sessions."""
        rows = load_json(self.path, [])
        rows = rows if isinstance(rows, list) else []
        return rows if oldest_first else list(reversed(rows))

    def stats(self) -> dict[str, Any]:
        """Aggregate total play time and average performance score per game."""
        buckets: dict[str, dict[str, Any]] = defaultdict(lambda: {"game": "", "total_hours": 0.0, "sessions": 0, "avg_score": 0.0, "_score_sum": 0})
        for row in self.sessions(oldest_first=True):
            game = str(row.get("game") or "Unknown")
            bucket = buckets[game]
            bucket["game"] = game
            bucket["total_hours"] += float(row.get("duration_minutes") or 0) / 60
            bucket["sessions"] += 1
            bucket["_score_sum"] += int(row.get("performance_score") or 0)
        result = []
        for bucket in buckets.values():
            bucket["total_hours"] = round(bucket["total_hours"], 2)
            bucket["avg_score"] = round(bucket["_score_sum"] / bucket["sessions"], 1) if bucket["sessions"] else 0
            bucket.pop("_score_sum", None)
            result.append(bucket)
        return {"games": sorted(result, key=lambda row: row["total_hours"], reverse=True)}


def _gpu_percent() -> float:
    try:
        return max_gpu_load_percent()
    except Exception:
        return 0.0


_DEFAULT: GameSessionTracker | None = None


def default_tracker() -> GameSessionTracker:
    """Return the shared game session tracker."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = GameSessionTracker()
    return _DEFAULT

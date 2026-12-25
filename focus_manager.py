"""Focus / deep work mode with Pomodoro timing, hosts blocking, and history."""

from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from jarwis_core import data_dir, load_json, save_json


HOSTS_MARKER = "# JARWIS_FOCUS_BLOCK"
DEFAULT_BLOCKLIST = ["instagram.com", "www.instagram.com", "tiktok.com", "www.tiktok.com", "x.com", "www.x.com"]


class FocusManager:
    """Manage Pomodoro focus sessions and user blocklists."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or data_dir()
        self.state_path = self.root / "focus_state.json"
        self.history_path = self.root / "focus_history.json"
        self.blocklist_path = self.root / "focus_blocklist.json"
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._pause = threading.Event()
        self._state = {
            "phase": "idle",
            "state": "idle",
            "cycle": 0,
            "cycles": 4,
            "phase_started_at": 0.0,
            "phase_ends_at": 0.0,
            "work_minutes": 25,
            "break_minutes": 5,
            "long_break_minutes": 15,
            "sites_blocked": [],
            "admin_required": False,
            "dnd_applied": False,
        }
        if not self.blocklist_path.exists():
            save_json(self.blocklist_path, DEFAULT_BLOCKLIST)

    def start(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Start a new focus session."""
        with self._lock:
            if self._state["phase"] != "idle":
                return {"started": False, "reason": "already_running", "status": self.status()}
            self._stop.clear()
            self._pause.clear()
            work_minutes = _clamp_minutes(payload.get("work_minutes"), 25, 1, 240)
            break_minutes = _clamp_minutes(payload.get("break_minutes"), 5, 1, 120)
            cycles = max(1, min(int(payload.get("cycles") or 4), 12))
            sites = self._selected_sites(payload.get("block_sites"))
            block_result = self._apply_hosts_block(sites)
            dnd_result = self._set_dnd(True)
            self._state.update(
                {
                    "phase": "working",
                    "state": "working",
                    "cycle": 1,
                    "cycles": cycles,
                    "phase_started_at": time.time(),
                    "phase_ends_at": time.time() + work_minutes * 60,
                    "work_minutes": work_minutes,
                    "break_minutes": break_minutes,
                    "long_break_minutes": 15,
                    "sites_blocked": sites if block_result.get("applied") else [],
                    "admin_required": bool(block_result.get("admin_required")),
                    "dnd_applied": bool(dnd_result.get("applied")),
                    "started_at": time.time(),
                    "cycles_completed": 0,
                    "focus_seconds": 0,
                    "break_seconds": 0,
                }
            )
            self._save_state()
            self._thread = threading.Thread(target=self._loop, daemon=True, name="jarwis-focus-mode")
            self._thread.start()
            return {"started": True, "status": self.status(), "hosts": block_result, "dnd": dnd_result}

    def pause(self) -> dict[str, Any]:
        """Toggle focus timer pause state."""
        with self._lock:
            if self._state["phase"] == "idle":
                return {"paused": False, "reason": "idle"}
            now = time.time()
            if self._pause.is_set():
                paused_for = now - float(self._state.get("paused_at") or now)
                self._state["phase_ends_at"] = float(self._state.get("phase_ends_at") or now) + paused_for
                self._pause.clear()
                self._state["state"] = self._state["phase"]
                self._state["paused_at"] = 0
                result = {"paused": False}
            else:
                self._pause.set()
                self._state["state"] = "paused"
                self._state["paused_at"] = now
                result = {"paused": True}
            self._save_state()
            return {**result, "status": self.status()}

    def stop(self, interrupted: bool = True) -> dict[str, Any]:
        """Stop the current session and restore system changes."""
        with self._lock:
            if self._state["phase"] == "idle":
                return {"stopped": False, "reason": "idle", "status": self.status()}
            self._stop.set()
            summary = self._finalize(interrupted=interrupted)
            return {"stopped": True, "summary": summary, "status": self.status()}

    def status(self) -> dict[str, Any]:
        """Return the current focus state."""
        with self._lock:
            if self._state.get("phase") == "idle":
                return {**self._state, "time_remaining_sec": 0, "paused": False, "weekly_stats": self.weekly_stats()}
            remaining = max(0, int(float(self._state.get("phase_ends_at") or 0) - time.time()))
            if self._pause.is_set():
                remaining = max(0, int(float(self._state.get("phase_ends_at") or 0) - float(self._state.get("paused_at") or time.time())))
            return {**self._state, "time_remaining_sec": remaining, "paused": self._pause.is_set(), "weekly_stats": self.weekly_stats()}

    def history(self) -> list[dict[str, Any]]:
        """Return past focus session summaries newest first."""
        rows = load_json(self.history_path, [])
        return list(reversed(rows if isinstance(rows, list) else []))

    def blocklist(self) -> list[str]:
        """Return the editable site blocklist."""
        rows = load_json(self.blocklist_path, DEFAULT_BLOCKLIST)
        return [str(item).strip().lower() for item in rows if str(item).strip()]

    def update_blocklist(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Add or remove sites from the blocklist."""
        rows = self.blocklist()
        add = payload.get("add")
        remove = payload.get("remove")
        if add:
            for site in _as_list(add):
                cleaned = _clean_site(site)
                if cleaned and cleaned not in rows:
                    rows.append(cleaned)
        if remove:
            remove_set = {_clean_site(site) for site in _as_list(remove)}
            rows = [site for site in rows if site not in remove_set]
        save_json(self.blocklist_path, rows)
        return {"blocklist": rows}

    def weekly_stats(self) -> dict[str, Any]:
        """Aggregate current-week focus totals."""
        now = datetime.now()
        start = now - timedelta(days=now.weekday())
        total_focus = 0
        lengths = []
        for row in self.history():
            try:
                when = datetime.fromisoformat(str(row.get("date")))
            except ValueError:
                continue
            if when.date() >= start.date():
                focus = int(row.get("total_focus_minutes") or 0)
                total_focus += focus
                lengths.append(focus)
        return {
            "total_focus_hours": round(total_focus / 60, 2),
            "average_session_minutes": round(sum(lengths) / len(lengths), 1) if lengths else 0,
            "sessions": len(lengths),
        }

    def _loop(self) -> None:
        while not self._stop.wait(0.5):
            try:
                if self._pause.is_set():
                    continue
                if time.time() >= float(self._state.get("phase_ends_at") or 0):
                    self._advance_phase()
            except Exception:
                continue

    def _advance_phase(self) -> None:
        with self._lock:
            now = time.time()
            phase = self._state.get("phase")
            elapsed = max(0, int(now - float(self._state.get("phase_started_at") or now)))
            if phase == "working":
                self._state["focus_seconds"] += elapsed
                self._state["cycles_completed"] += 1
                if int(self._state["cycles_completed"]) >= int(self._state["cycles"]):
                    self._finalize(interrupted=False)
                    return
                next_phase = "long_break" if int(self._state["cycles_completed"]) % 4 == 0 else "short_break"
                minutes = int(self._state["long_break_minutes"] if next_phase == "long_break" else self._state["break_minutes"])
                self._state["phase"] = next_phase
                self._state["state"] = next_phase
                self._state["phase_started_at"] = now
                self._state["phase_ends_at"] = now + minutes * 60
                self._state["cycle"] = int(self._state["cycles_completed"]) + 1
            else:
                self._state["break_seconds"] += elapsed
                self._state["phase"] = "working"
                self._state["state"] = "working"
                self._state["phase_started_at"] = now
                self._state["phase_ends_at"] = now + int(self._state["work_minutes"]) * 60
            self._save_state()

    def _finalize(self, interrupted: bool) -> dict[str, Any]:
        now = time.time()
        paused_at = float(self._state.get("paused_at") or 0)
        effective_now = paused_at if self._pause.is_set() and paused_at > 0 else now
        phase = self._state.get("phase")
        elapsed = max(0, int(effective_now - float(self._state.get("phase_started_at") or effective_now)))
        if phase == "working":
            self._state["focus_seconds"] += elapsed
        elif phase in {"short_break", "long_break"}:
            self._state["break_seconds"] += elapsed
        summary = {
            "date": datetime.now().astimezone().isoformat(timespec="seconds"),
            "cycles_completed": int(self._state.get("cycles_completed") or 0),
            "total_focus_minutes": round(int(self._state.get("focus_seconds") or 0) / 60, 1),
            "total_break_minutes": round(int(self._state.get("break_seconds") or 0) / 60, 1),
            "sites_blocked": list(self._state.get("sites_blocked") or []),
            "interrupted": bool(interrupted),
        }
        history = load_json(self.history_path, [])
        history = history if isinstance(history, list) else []
        history.append(summary)
        save_json(self.history_path, history[-500:])
        self._clean_hosts_block()
        self._set_dnd(False)
        self._pause.clear()
        self._state.update({
            "phase": "idle",
            "state": "idle",
            "time_remaining_sec": 0,
            "phase_started_at": 0.0,
            "phase_ends_at": 0.0,
            "paused_at": 0,
            "sites_blocked": [],
        })
        self._save_state()
        return summary

    def _selected_sites(self, requested: Any) -> list[str]:
        if requested is True or requested is None:
            return self.blocklist()
        if requested is False:
            return []
        return [_clean_site(site) for site in _as_list(requested) if _clean_site(site)]

    def _apply_hosts_block(self, sites: list[str]) -> dict[str, Any]:
        if not sites:
            return {"applied": False, "reason": "empty"}
        if not _is_admin():
            return {"applied": False, "admin_required": True}
        hosts = _hosts_path()
        try:
            self._clean_hosts_block()
            lines = [f"127.0.0.1 {site} {HOSTS_MARKER}" for site in sites]
            with hosts.open("a", encoding="utf-8") as handle:
                handle.write("\n" + "\n".join(lines) + "\n")
            return {"applied": True, "count": len(sites)}
        except OSError as exc:
            return {"applied": False, "error": str(exc)}

    def _clean_hosts_block(self) -> dict[str, Any]:
        hosts = _hosts_path()
        try:
            if not hosts.exists():
                return {"cleaned": False}
            kept = [line for line in hosts.read_text(encoding="utf-8", errors="replace").splitlines() if HOSTS_MARKER not in line]
            hosts.write_text("\n".join(kept) + "\n", encoding="utf-8")
            return {"cleaned": True}
        except OSError as exc:
            return {"cleaned": False, "error": str(exc)}

    def _set_dnd(self, enabled: bool) -> dict[str, Any]:
        if sys.platform != "win32":
            return {"applied": False, "reason": "windows_only"}
        try:
            import winreg

            path = r"Software\Microsoft\Windows\CurrentVersion\Notifications\Settings"
            key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE)
            winreg.SetValueEx(key, "NOC_GLOBAL_SETTING_TOASTS_ENABLED", 0, winreg.REG_DWORD, 0 if enabled else 1)
            winreg.CloseKey(key)
            return {"applied": True, "enabled": enabled}
        except OSError as exc:
            return {"applied": False, "error": str(exc)}

    def _save_state(self) -> None:
        save_json(self.state_path, self._state)


def _is_admin() -> bool:
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _hosts_path() -> Path:
    root = os.environ.get("SystemRoot", r"C:\Windows")
    return Path(root) / "System32" / "drivers" / "etc" / "hosts"


def _clamp_minutes(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        number = int(value or default)
    except (TypeError, ValueError):
        number = default
    return max(minimum, min(number, maximum))


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return []


def _clean_site(value: Any) -> str:
    return str(value or "").replace("https://", "").replace("http://", "").split("/")[0].strip().lower()

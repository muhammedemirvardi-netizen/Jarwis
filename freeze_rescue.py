"""Detect and rescue likely frozen Windows applications."""

from __future__ import annotations

import subprocess
import sys
from typing import Any

import psutil

from jarwis_core import CREATE_NO_WINDOW, hidden_startupinfo, is_protected_network_tunnel


IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    import win32gui
    import win32process


class FreezeRescue:
    """Find hung top-level windows and offer dry-run rescue actions."""

    def scan(self) -> dict[str, Any]:
        """Return likely hung windows/processes."""
        if not IS_WINDOWS:
            return {"success": False, "error": "windows_only", "items": []}
        rows: list[dict[str, Any]] = []

        def enum(hwnd: int, _param: Any) -> None:
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = win32gui.GetWindowText(hwnd)
            if not title:
                return
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                proc = psutil.Process(pid)
                hung = bool(win32gui.IsHungAppWindow(hwnd))
                if hung:
                    rows.append({"hwnd": hwnd, "pid": pid, "name": proc.name(), "title": title, "status": proc.status(), "memory_mb": round(proc.memory_info().rss / (1024 * 1024), 1)})
            except Exception:
                return

        win32gui.EnumWindows(enum, None)
        return {"success": True, "hung_count": len(rows), "items": rows}

    def rescue(self, pid: int, action: str = "terminate", dry_run: bool = True) -> dict[str, Any]:
        """Terminate or restart a hung process after explicit user action."""
        try:
            proc = psutil.Process(int(pid))
        except Exception:
            return {"success": False, "error": "process_not_found"}
        exe = proc.exe() if proc.is_running() else ""
        row = {"pid": proc.pid, "name": proc.name(), "exe": exe, "action": action, "dry_run": bool(dry_run)}
        if is_protected_network_tunnel(row["name"]) or is_protected_network_tunnel(exe):
            return {"success": True, **row, "skipped": True, "protected": True, "reason": "network_tunnel_protected"}
        if dry_run:
            return {"success": True, **row}
        try:
            if action == "restart" and exe:
                proc.terminate()
                try:
                    proc.wait(timeout=6)
                except psutil.TimeoutExpired:
                    proc.kill()
                subprocess.Popen([exe], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW, startupinfo=hidden_startupinfo())
            elif action == "kill":
                proc.kill()
            else:
                proc.terminate()
            return {"success": True, **row}
        except Exception as exc:
            return {"success": False, **row, "error": type(exc).__name__}

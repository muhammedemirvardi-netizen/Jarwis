"""Owner Mode elevated helper orchestration for Windows."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from jarwis_core import CREATE_NO_WINDOW, IS_WINDOWS, hidden_startupinfo, is_admin, run_quiet


TASK_NAME = "JarwisOmegaOwnerHelper"


class OwnerHelper:
    """Install and run a highest-privilege scheduled task for JARWIS."""

    def status(self) -> dict[str, Any]:
        """Return helper/elevation readiness."""
        return {
            "success": True,
            "windows": IS_WINDOWS,
            "admin": is_admin(),
            "task_name": TASK_NAME,
            "task_installed": self.task_installed(),
            "exe": self.exe_path(),
            "note": "Install once as admin to relaunch JARWIS elevated without repeated in-app prompts.",
        }

    def exe_path(self) -> str:
        """Return the running JARWIS executable path."""
        if getattr(sys, "frozen", False):
            return sys.executable
        return str(Path(sys.executable))

    def task_installed(self) -> bool:
        """Return whether the scheduled task exists."""
        if not IS_WINDOWS:
            return False
        result = run_quiet(["schtasks", "/Query", "/TN", TASK_NAME], timeout=8)
        return result.returncode == 0

    def install_task(self) -> dict[str, Any]:
        """Create/update the elevated scheduled task."""
        if not IS_WINDOWS:
            return {"success": False, "error": "windows_only"}
        if not is_admin():
            return {"success": False, "admin_required": True, "error": "admin_required"}
        exe = self.exe_path()
        command = [
            "schtasks",
            "/Create",
            "/TN",
            TASK_NAME,
            "/TR",
            f'"{exe}"',
            "/SC",
            "ONDEMAND",
            "/RL",
            "HIGHEST",
            "/F",
        ]
        result = run_quiet(command, timeout=12)
        return {
            "success": result.returncode == 0,
            "code": result.returncode,
            "stdout": result.stdout[-1200:],
            "stderr": result.stderr[-1200:],
            "task_name": TASK_NAME,
        }

    def run_task(self) -> dict[str, Any]:
        """Run the elevated scheduled task if installed."""
        if not IS_WINDOWS:
            return {"success": False, "error": "windows_only"}
        if not self.task_installed():
            return {"success": False, "error": "task_not_installed", "admin_required": True}
        result = run_quiet(["schtasks", "/Run", "/TN", TASK_NAME], timeout=10)
        return {"success": result.returncode == 0, "code": result.returncode, "stdout": result.stdout[-1200:], "stderr": result.stderr[-1200:]}

    def restart_as_admin(self) -> dict[str, Any]:
        """Fallback to Windows runas when the helper task is missing."""
        if not IS_WINDOWS:
            return {"success": False, "error": "windows_only"}
        if is_admin():
            return {"success": True, "already_admin": True}
        try:
            import ctypes

            exe = self.exe_path()
            result = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, "", str(Path(exe).parent), 1)
            if int(result) <= 32:
                return {"success": False, "error": f"ShellExecuteW failed: {result}"}
            return {"success": True, "uac_requested": True}
        except Exception as exc:
            return {"success": False, "error": type(exc).__name__}


def launch_hidden(args: list[str]) -> subprocess.Popen:
    """Start a hidden process for future helper use."""
    return subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=os.getcwd(),
        creationflags=CREATE_NO_WINDOW,
        startupinfo=hidden_startupinfo(),
    )

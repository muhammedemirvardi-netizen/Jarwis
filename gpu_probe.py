"""Windowless GPU telemetry helpers.

GPUtil shells out to nvidia-smi on Windows without consistently hiding the
console window. JARWIS calls this module instead so telemetry never steals focus.
"""

from __future__ import annotations

import csv
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any


IS_WINDOWS = sys.platform == "win32"
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0
SW_HIDE = 0
_CACHE_TTL_SEC = 8.0
_CACHE_LOCK = threading.Lock()
_CACHE: tuple[float, list[dict[str, Any]]] = (0.0, [])


def nvidia_gpus(cache_ttl_sec: float = _CACHE_TTL_SEC) -> list[dict[str, Any]]:
    """Return NVIDIA GPU telemetry without creating a visible console window."""
    global _CACHE
    now = time.time()
    with _CACHE_LOCK:
        ts, rows = _CACHE
        if rows and now - ts < cache_ttl_sec:
            return [dict(row) for row in rows]

    rows = _query_nvidia_smi()
    with _CACHE_LOCK:
        _CACHE = (time.time(), rows)
    return [dict(row) for row in rows]


def max_gpu_load_percent() -> float:
    """Return max GPU load percent from hidden NVIDIA telemetry."""
    loads = [float(row.get("utilization_percent") or 0.0) for row in nvidia_gpus()]
    return round(max(loads), 1) if loads else 0.0


def _query_nvidia_smi() -> list[dict[str, Any]]:
    exe = _nvidia_smi_path()
    if not exe:
        return []
    args = [
        exe,
        "--query-gpu=name,memory.total,memory.free,utilization.gpu,driver_version",
        "--format=csv,noheader,nounits",
    ]
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=4,
            check=False,
            creationflags=CREATE_NO_WINDOW,
            startupinfo=_hidden_startupinfo(),
        )
    except Exception:
        return []
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    rows: list[dict[str, Any]] = []
    for fields in csv.reader(proc.stdout.splitlines()):
        if len(fields) < 5:
            continue
        name, total_mb, free_mb, util, driver = [field.strip() for field in fields[:5]]
        rows.append(
            {
                "name": name or "NVIDIA GPU",
                "vendor": "NVIDIA",
                "memory_total_gb": round(_to_float(total_mb) / 1024.0, 1),
                "memory_free_gb": round(_to_float(free_mb) / 1024.0, 1),
                "utilization_percent": round(_to_float(util), 1),
                "driver_version": driver,
                "cuda_available": True,
            }
        )
    return rows


def _nvidia_smi_path() -> str:
    found = shutil.which("nvidia-smi")
    if found:
        return found
    if IS_WINDOWS:
        candidate = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "nvidia-smi.exe"
        if candidate.exists():
            return str(candidate)
    return ""


def _hidden_startupinfo() -> subprocess.STARTUPINFO | None:
    if not IS_WINDOWS:
        return None
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = SW_HIDE
    return startupinfo


def _to_float(value: str) -> float:
    try:
        return float(str(value).strip().replace("%", ""))
    except (TypeError, ValueError):
        return 0.0

"""Per-application Windows audio mixer controller (uses pycaw when installed)."""

from __future__ import annotations

from typing import Any


def available() -> bool:
    try:
        import pycaw  # type: ignore  # noqa: F401

        return True
    except Exception:
        return False


def list_audio_apps() -> dict[str, Any]:
    if not available():
        return {"success": False, "available": False, "apps": [], "error": "pycaw kurulu değil (pip install pycaw)."}
    try:
        from pycaw.pycaw import AudioUtilities  # type: ignore

        rows: list[dict[str, Any]] = []
        for s in AudioUtilities.GetAllSessions():
            if s.Process:
                vol = s.SimpleAudioVolume
                rows.append({
                    "name": s.Process.name(),
                    "pid": s.Process.pid,
                    "volume": round(float(vol.GetMasterVolume()) * 100),
                    "muted": bool(vol.GetMute()),
                })
        return {"success": True, "available": True, "apps": rows}
    except Exception as exc:
        return {"success": False, "available": True, "apps": [], "error": str(exc)[:200]}


def set_app_volume(app_name: str, volume_percent: int | None = None, mute: bool | None = None) -> dict[str, Any]:
    if not available():
        return {"success": False, "available": False, "error": "pycaw kurulu değil (pip install pycaw)."}
    target = str(app_name or "").lower().strip()
    if not target:
        return {"success": False, "error": "Uygulama adı gerekli."}
    try:
        from pycaw.pycaw import AudioUtilities  # type: ignore

        updated: list[str] = []
        for s in AudioUtilities.GetAllSessions():
            if not s.Process:
                continue
            pname = s.Process.name().lower()
            if target in pname:
                vol = s.SimpleAudioVolume
                if volume_percent is not None:
                    vol.SetMasterVolume(max(0.0, min(1.0, float(volume_percent) / 100.0)), None)
                if mute is not None:
                    vol.SetMute(1 if mute else 0, None)
                updated.append(s.Process.name())
        if not updated:
            return {"success": False, "error": f"Ses oturumu bulunamadı: {app_name}"}
        return {"success": True, "updated": updated, "volume": volume_percent, "mute": mute}
    except Exception as exc:
        return {"success": False, "error": str(exc)[:200]}

"""Multi-window Workspace Presets ('kodlama düzeni', 'izleme düzeni', 'yayın düzeni')."""

from __future__ import annotations

import os
from typing import Any


def _work_area() -> tuple[int, int, int, int]:
    if os.name != "nt":
        return 0, 0, 1920, 1080
    import ctypes
    from ctypes import wintypes

    rect = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
    return rect.left, rect.top, max(800, rect.right - rect.left), max(600, rect.bottom - rect.top)


def _find_windows(keywords: tuple[str, ...]) -> list[int]:
    if os.name != "nt":
        return []
    import win32gui  # type: ignore

    low = tuple(k.lower() for k in keywords)
    hits: list[int] = []

    def _enum(hwnd: int, _extra: Any) -> None:
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = (win32gui.GetWindowText(hwnd) or "").lower()
        if title and any(k in title for k in low):
            hits.append(hwnd)

    win32gui.EnumWindows(_enum, None)
    return hits


def _place_window(hwnd: int, x: int, y: int, w: int, h: int) -> None:
    import win32con  # type: ignore
    import win32gui  # type: ignore

    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    win32gui.SetWindowPos(hwnd, 0, int(x), int(y), int(w), int(h), win32con.SWP_NOZORDER | win32con.SWP_SHOWWINDOW)


PRESETS = {
    "kodlama": {
        "label": "Kodlama Düzeni (VS Code %60 sol + Tarayıcı %40 sağ)",
        "slots": [
            (("visual studio code", "vscode", "cursor"), 0.0, 0.0, 0.60, 1.0),
            (("chrome", "opera", "edge", "firefox"), 0.60, 0.0, 0.40, 1.0),
        ],
    },
    "izleme": {
        "label": "İzleme Düzeni (Tarayıcı/YouTube tam alan)",
        "slots": [
            (("youtube", "chrome", "opera", "edge", "vlc"), 0.0, 0.0, 1.0, 1.0),
        ],
    },
    "yayin": {
        "label": "Yayın Düzeni (OBS sol üst + Discord sağ + Tarayıcı sol alt)",
        "slots": [
            (("obs",), 0.0, 0.0, 0.60, 0.65),
            (("discord",), 0.60, 0.0, 0.40, 1.0),
            (("chrome", "opera", "edge"), 0.0, 0.65, 0.60, 0.35),
        ],
    },
}


def apply_preset(preset_name: str) -> dict[str, Any]:
    key = str(preset_name or "").lower().strip()
    if key in ("kod", "code", "coding"):
        key = "kodlama"
    elif key in ("film", "video", "watch"):
        key = "izleme"
    elif key in ("yayın", "stream"):
        key = "yayin"
    preset = PRESETS.get(key)
    if not preset:
        return {"success": False, "error": f"Bilinmeyen düzen: {preset_name}. Seçenekler: {', '.join(PRESETS)}"}
    if os.name != "nt":
        return {"success": False, "error": "Pencere düzenleme yalnızca Windows'ta desteklenir."}

    ax, ay, aw, ah = _work_area()
    placed: list[str] = []
    for keywords, fx, fy, fw, fh in preset["slots"]:
        hwnds = _find_windows(keywords)
        if hwnds:
            _place_window(hwnds[0], ax + int(aw * fx), ay + int(ah * fy), int(aw * fw), int(ah * fh))
            placed.append(keywords[0])
    return {
        "success": True,
        "preset": key,
        "label": preset["label"],
        "placed_windows": placed,
        "message": f"{preset['label']} uygulandı ({len(placed)} pencere yerleştirildi).",
    }

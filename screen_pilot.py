"""PC screen understanding and guarded mouse/keyboard control for JARWIS."""

from __future__ import annotations

import base64
import ctypes
import json
import math
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageGrab

try:
    import requests
    _SP_HTTP_SESSION: requests.Session | None = requests.Session()
except Exception:
    requests = None  # type: ignore[assignment]
    _SP_HTTP_SESSION = None

_GENAI_CLIENTS: dict[str, Any] = {}
_CLIPBOARD_GEN = 0
_CLIPBOARD_LOCK = threading.Lock()
_GDI_LOCAL = threading.local()
_VISION_LOCK = threading.Lock()
_VISION_SESSION: Any = None
_VISION_TLS_WARMED_AT = 0.0
_VISION_MODEL_COOLDOWN: dict[str, float] = {}
_VISION_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
_DXCAM_LOCK = threading.Lock()
_DXCAM_INST: Any = None
_DXCAM_FAILED = False
_TEMPLATE_CACHE_LOCK = threading.Lock()
_TEMPLATE_CACHE_PATH = Path(__file__).resolve().parent / "data" / "icon_templates.npz"
_ICON_TEMPLATES: dict[str, Any] = {}
_ICON_TEMPLATES_LOADED = False


class _Httpx2SessionAdapter:
    """Thin requests-compatible adapter over httpx2 HTTP/2 multiplexed persistent client."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def post(self, url: str, headers: dict[str, str] | None = None, json: Any = None, timeout: Any = None) -> Any:
        t_val = timeout[1] if isinstance(timeout, (tuple, list)) and len(timeout) >= 2 else (timeout or 4.0)
        return self._client.post(url, headers=headers, json=json, timeout=float(t_val))

    def get(self, url: str, headers: dict[str, str] | None = None, timeout: Any = None) -> Any:
        t_val = timeout[1] if isinstance(timeout, (tuple, list)) and len(timeout) >= 2 else (timeout or 6.0)
        return self._client.get(url, headers=headers, timeout=float(t_val))


def _get_vision_session() -> Any:
    """Thread-safe persistent HTTP/2 (httpx2+h2) keep-alive client with requests HTTP/1.1 fallback."""
    global _VISION_SESSION
    with _VISION_LOCK:
        if _VISION_SESSION is None:
            try:
                import httpx2

                hc = httpx2.Client(
                    http2=True,
                    timeout=4.0,
                    limits=httpx2.Limits(max_connections=8, max_keepalive_connections=6),
                )
                _VISION_SESSION = _Httpx2SessionAdapter(hc)
            except Exception:
                if requests is not None:
                    s = requests.Session()
                    try:
                        from requests.adapters import HTTPAdapter

                        adapter = HTTPAdapter(pool_connections=4, pool_maxsize=8, max_retries=0)
                        s.mount("https://", adapter)
                    except Exception:
                        pass
                    _VISION_SESSION = s
        return _VISION_SESSION


def _dxcam_grab_bgr(left: int, top: int, width: int, height: int) -> Any:
    """Ultra-fast DXGI Desktop Duplication grab (~1.14ms vs 11.2ms BitBlt); None means unchanged/fallback."""
    global _DXCAM_INST, _DXCAM_FAILED
    if not IS_WINDOWS or _DXCAM_FAILED or left != 0 or top != 0:
        return None
    if not _DXCAM_LOCK.acquire(blocking=False):
        return None
    try:
        if _DXCAM_INST is None:
            try:
                import dxcam

                _DXCAM_INST = dxcam.create(output_color="BGR")
            except Exception:
                _DXCAM_FAILED = True
                return None
        frame = _DXCAM_INST.grab()
        if frame is not None and frame.shape[0] == height and frame.shape[1] == width:
            return frame
        return None
    except Exception:
        return None
    finally:
        _DXCAM_LOCK.release()


def _snap_box_to_widget_center(
    px1: float,
    py1: float,
    px2: float,
    py2: float,
    vs_l: int,
    vs_t: int,
    vs_r: int,
    vs_b: int,
) -> tuple[float, float] | None:
    """Snap a Vision box center to the nearest crisp UI widget/icon contour inside ±20px (~0.35ms)."""
    try:
        import cv2

        bw, bh = px2 - px1, py2 - py1
        if bw < 14 or bh < 12 or bw > 220 or bh > 120:
            return None
        pad = 16
        rx1 = max(vs_l, int(round(px1)) - pad)
        ry1 = max(vs_t, int(round(py1)) - pad)
        rx2 = min(vs_r, int(round(px2)) + pad)
        ry2 = min(vs_b, int(round(py2)) + pad)
        patch = get_cached_bgr_slice(rx1, ry1, rx2, ry2, max_age_sec=0.35)
        if patch is None or patch.size == 0:
            return None
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 55, 145)
        cnts, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            return None
        target_cx = ((px1 + px2) * 0.5) - rx1
        target_cy = ((py1 + py2) * 0.5) - ry1
        best_score = 999999.0
        best_pt: tuple[float, float] | None = None
        for c in cnts:
            x, y, w, h = cv2.boundingRect(c)
            if w < 18 or h < 14 or w > (bw + 24) or h > (bh + 24):
                continue
            if w < bw * 0.45 or h < bh * 0.40:
                continue
            cx, cy = x + w * 0.5, y + h * 0.5
            dist = ((cx - target_cx) ** 2 + (cy - target_cy) ** 2) ** 0.5
            if dist <= 18.0 and dist < best_score:
                best_score = dist
                best_pt = (rx1 + cx, ry1 + cy)
        return best_pt
    except Exception:
        return None


def _load_icon_templates() -> None:
    global _ICON_TEMPLATES_LOADED
    if _ICON_TEMPLATES_LOADED:
        return
    _ICON_TEMPLATES_LOADED = True
    try:
        if _TEMPLATE_CACHE_PATH.exists():
            import numpy as np

            data = np.load(str(_TEMPLATE_CACHE_PATH), allow_pickle=False)
            for k in data.files:
                _ICON_TEMPLATES[k] = data[k]
    except Exception:
        pass


def record_icon_template(target_key: str, bounds: list[int] | tuple[int, int, int, int]) -> None:
    """Save a compact BGR template of a Vision-found non-desktop widget for future ~2ms local hits."""
    key = re.sub(r"[^a-z0-9]+", "", (target_key or "").lower())[:40]
    if not key or len(key) < 3 or not isinstance(bounds, (list, tuple)) or len(bounds) != 4:
        return
    try:
        import cv2
        import numpy as np

        x1, y1, x2, y2 = (int(v) for v in bounds)
        w, h = x2 - x1, y2 - y1
        if w < 16 or h < 14 or w > 180 or h > 110:
            return
        patch = get_cached_bgr_slice(x1, y1, x2, y2, max_age_sec=0.5)
        if patch is None or patch.shape[0] < 14 or patch.shape[1] < 16:
            return
        if float(np.std(patch)) < 12.0:
            return
        # Store exact native resolution (avoid aspect-distorted resize which breaks cv2.matchTemplate!)
        tmpl = patch.copy()
        with _TEMPLATE_CACHE_LOCK:
            _load_icon_templates()
            if len(_ICON_TEMPLATES) >= 60 and key not in _ICON_TEMPLATES:
                _ICON_TEMPLATES.pop(next(iter(_ICON_TEMPLATES)), None)
            _ICON_TEMPLATES[key] = tmpl
            _TEMPLATE_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(str(_TEMPLATE_CACHE_PATH), **_ICON_TEMPLATES)
    except Exception:
        pass


def match_icon_template(target_key: str, bbox: tuple[int, int, int, int], threshold: float = 0.90) -> dict[str, Any] | None:
    """Match a previously learned widget template on the current screen (~1.5-3.5 ms)."""
    key = re.sub(r"[^a-z0-9]+", "", (target_key or "").lower())[:40]
    if not key or len(key) < 3:
        return None
    with _TEMPLATE_CACHE_LOCK:
        _load_icon_templates()
        tmpl = _ICON_TEMPLATES.get(key)
    if tmpl is None:
        return None
    try:
        import cv2

        vs_l, vs_t, vs_r, vs_b = bbox
        frame = get_cached_bgr_slice(vs_l, vs_t, vs_r, vs_b, max_age_sec=0.25)
        if frame is None:
            frame = _gdi_grab_bgr(vs_l, vs_t, vs_r - vs_l, vs_b - vs_t)
        if frame is None:
            return None
        th, tw = tmpl.shape[:2]
        if frame.shape[0] < th or frame.shape[1] < tw:
            return None
        # Half-res scan for speed (~1.8ms on 1080p!)
        fs = frame[::2, ::2]
        ts = tmpl[::2, ::2]
        if ts.shape[0] < 6 or ts.shape[1] < 6 or fs.shape[0] < ts.shape[0] or fs.shape[1] < ts.shape[1]:
            return None
        res = cv2.matchTemplate(fs, ts, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if float(max_val) < threshold:
            return None
        px1 = vs_l + max_loc[0] * 2
        py1 = vs_t + max_loc[1] * 2
        px2 = px1 + tw
        py2 = py1 + th
        # Exact full-res verification around candidate (~0.1ms)
        crop = frame[max(0, max_loc[1] * 2 - 4):min(frame.shape[0], py2 - vs_t + 4), max(0, max_loc[0] * 2 - 4):min(frame.shape[1], px2 - vs_l + 4)]
        if crop.shape[0] >= th and crop.shape[1] >= tw:
            r2 = cv2.matchTemplate(crop, tmpl, cv2.TM_CCOEFF_NORMED)
            _, v2, _, l2 = cv2.minMaxLoc(r2)
            if float(v2) < threshold:
                return None
            px1 = vs_l + max(0, max_loc[0] * 2 - 4) + l2[0]
            py1 = vs_t + max(0, max_loc[1] * 2 - 4) + l2[1]
            px2 = px1 + tw
            py2 = py1 + th
            max_val = v2
        vs_w = max(1.0, float(vs_r - vs_l))
        vs_h = max(1.0, float(vs_b - vs_t))
        return {
            "point": (((px1 + px2) * 0.5 - vs_l) / vs_w, ((py1 + py2) * 0.5 - vs_t) / vs_h),
            "bounds": [int(px1), int(py1), int(px2), int(py2)],
            "text": target_key,
            "method": "template_match",
            "score": round(float(max_val), 3),
        }
    except Exception:
        return None


def _parse_retry_delay_sec(text: str, default: float = 35.0) -> float:
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', str(text or ""))
    if m:
        try:
            return max(5.0, min(120.0, float(m.group(1))))
        except ValueError:
            pass
    return default


def _parse_box2d_candidates(raw_text: str) -> tuple[list[list[float]], bool]:
    """Parse Vision grounding response accepting raw [y1,x1,y2,x2], list of boxes, or JSON object.

    Returns (candidates, explicitly_not_found).
    """
    cleaned = str(raw_text or "").strip()
    if not cleaned:
        return [], False
    low = cleaned.lower()
    if '"found": false' in low or '"found":false' in low or cleaned == "[]" or low in {"none", "null", "not found"}:
        return [], True

    # Try JSON parse first (strip markdown fences if present)
    body = cleaned
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fenced:
        body = fenced.group(1).strip()

    def _valid_box(b: Any) -> list[float] | None:
        if not isinstance(b, (list, tuple)) or len(b) != 4:
            return None
        try:
            y1, x1, y2, x2 = (float(v) for v in b)
        except (TypeError, ValueError):
            return None
        if not all(math.isfinite(v) for v in (y1, x1, y2, x2)):
            return None
        if max(y1, x1, y2, x2) > 1000.0 or min(y1, x1, y2, x2) < 0.0:
            return None
        if y2 < y1:
            y1, y2 = y2, y1
        if x2 < x1:
            x1, x2 = x2, x1
        if (x2 - x1) < 1.0 or (y2 - y1) < 1.0:
            return None
        return [y1, x1, y2, x2]

    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict):
            if parsed.get("found") is False:
                return [], True
            single = _valid_box(parsed.get("box_2d") or parsed.get("b"))
            if single is not None:
                return [single], False
            multi = parsed.get("boxes")
            if isinstance(multi, list):
                valid = [vb for vb in (_valid_box(item) for item in multi) if vb is not None]
                if valid:
                    return valid, False
        elif isinstance(parsed, list):
            single = _valid_box(parsed)
            if single is not None:
                return [single], False
            valid = [vb for vb in (_valid_box(item) for item in parsed) if vb is not None]
            if valid:
                return valid, False
    except Exception:
        pass

    # Fallback regex extraction for ultra-compact responses like `[238, 345, 258, 410]`
    matches = re.findall(r"\[\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\]", cleaned)
    valid_rx = [vb for vb in (_valid_box(list(m)) for m in matches) if vb is not None]
    if valid_rx:
        return valid_rx, False
    return [], False


def _pick_best_box(boxes: list[list[float]], approx_x: float | None = None, approx_y: float | None = None) -> list[float] | None:
    if not boxes:
        return None
    if len(boxes) == 1 or approx_x is None or approx_y is None:
        return boxes[0]
    best = boxes[0]
    best_dist = float("inf")
    for b in boxes:
        cy = (b[0] + b[2]) * 0.0005
        cx = (b[1] + b[3]) * 0.0005
        d = (cx - approx_x) ** 2 + (cy - approx_y) ** 2
        if d < best_dist:
            best_dist = d
            best = b
    return best


_LAST_BGR_LOCK = threading.Lock()
_LAST_BGR_CACHE: tuple[float, tuple[int, int, int, int], Any] | None = None


def get_cached_bgr_slice(
    rx1: int,
    ry1: int,
    rx2: int,
    ry2: int,
    max_age_sec: float = 0.14,
) -> Any:
    """Return a zero-BitBlt read-only view sliced from the latest full-desktop BGR grab (~0.01ms)."""
    with _LAST_BGR_LOCK:
        item = _LAST_BGR_CACHE
    if item is None or (time.monotonic() - item[0]) > max_age_sec:
        return None
    cl, ct, cr, cb = item[1]
    if rx1 < cl or ry1 < ct or rx2 > cr or ry2 > cb or rx2 <= rx1 or ry2 <= ry1:
        return None
    bgr = item[2]
    if bgr is None:
        return None
    x0, y0 = rx1 - cl, ry1 - ct
    x1, y1 = rx2 - cl, ry2 - ct
    if y1 > bgr.shape[0] or x1 > bgr.shape[1]:
        return None
    return bgr[y0:y1, x0:x1]


def _gdi_grab_bgr(left: int, top: int, width: int, height: int) -> Any:
    """Thread-local reusable Win32 GDI BitBlt grab returning BGR ndarray (~11ms on 1080p)."""
    if not IS_WINDOWS:
        return None
    import numpy as np
    import win32gui
    import win32ui

    w, h = max(1, int(width)), max(1, int(height))
    state = getattr(_GDI_LOCAL, "state", None)
    if state is None or state["w"] != w or state["h"] != h:
        # Release previous GDI objects cleanly before recreating
        if state is not None:
            try:
                state["memdc"].DeleteDC()
            except Exception:
                pass
            try:
                state["srcdc"].DeleteDC()
            except Exception:
                pass
            try:
                win32gui.ReleaseDC(state["hwnd"], state["hwindc"])
            except Exception:
                pass
            try:
                win32gui.DeleteObject(state["bmp"].GetHandle())
            except Exception:
                pass
        hwnd = win32gui.GetDesktopWindow()
        hwindc = win32gui.GetWindowDC(hwnd)
        srcdc = win32ui.CreateDCFromHandle(hwindc)
        memdc = srcdc.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(srcdc, w, h)
        memdc.SelectObject(bmp)
        state = {"hwnd": hwnd, "hwindc": hwindc, "srcdc": srcdc, "memdc": memdc, "bmp": bmp, "w": w, "h": h}
        _GDI_LOCAL.state = state

    state["memdc"].BitBlt((0, 0), (w, h), state["srcdc"], (int(left), int(top)), win32con.SRCCOPY)
    raw = state["bmp"].GetBitmapBits(True)
    # GDI bitmap is BGRA; slicing [:, :, :3] yields OpenCV BGR with zero color conversion!
    return np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 4))[:, :, :3]


def _gdi_grab_patch_gray16(cx: int, cy: int, half_w: int = 24, half_h: int = 12) -> Any:
    """Ultra-fast tiny BitBlt patch around (cx, cy) resized to 16x16 grayscale (<0.4ms)."""
    if not IS_WINDOWS:
        return None
    try:
        import cv2

        vs_l, vs_t, vs_r, vs_b = virtual_screen_bbox()
        x1 = max(vs_l, int(cx) - half_w)
        y1 = max(vs_t, int(cy) - half_h)
        x2 = min(vs_r, int(cx) + half_w)
        y2 = min(vs_b, int(cy) + half_h)
        if (x2 - x1) < 8 or (y2 - y1) < 6:
            return None
        bgr = _gdi_grab_bgr(x1, y1, x2 - x1, y2 - y1)
        if bgr is None:
            return None
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        return cv2.resize(gray, (16, 16), interpolation=cv2.INTER_AREA)
    except Exception:
        return None


def prewarm_vision_client() -> None:
    """Pre-warm persistent TLS keep-alive socket for Gemini Vision REST (saves ~160ms on cold call)."""
    global _VISION_TLS_WARMED_AT
    try:
        api_key = str((load_settings(include_secrets=True).get("ai") or {}).get("api_key") or "").strip()
        if not api_key:
            return
        sess = _get_vision_session()
        if sess is not None and (time.monotonic() - _VISION_TLS_WARMED_AT) > 25.0:
            try:
                sess.get(f"{_VISION_API_BASE}/models", headers={"x-goog-api-key": api_key}, timeout=6)
                _VISION_TLS_WARMED_AT = time.monotonic()
            except Exception:
                pass
        if api_key not in _GENAI_CLIENTS:
            from google import genai

            _GENAI_CLIENTS[api_key] = genai.Client(api_key=api_key, http_options={"timeout": 10000})
    except Exception:
        pass

from model_router import (
    AUTO_MODEL,
    gemini_candidates,
    mark_model_failed,
    mark_model_succeeded,
    model_error_is_fallbackable,
)
from settings_store import load_settings


IS_WINDOWS = sys.platform == "win32"
MAX_ACTIONS = 6
MAX_SCREENSHOT_BYTES = 6 * 1024 * 1024
DEFAULT_DELAY_SEC = 2.0
_TASK_PROGRESS_LOCK = threading.Lock()
_TASK_PROGRESS: dict[str, dict[str, Any]] = {}

if IS_WINDOWS:
    import win32clipboard
    import win32con


def _enable_dpi_awareness() -> None:
    """Ensure screen metrics, grabs, and cursor coordinates share physical pixels."""
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


_enable_dpi_awareness()


VK_CODES = {
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "shift": 0x10,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "delete": 0x2E,
    "del": 0x2E,
    "win": 0x5B,
    "meta": 0x5B,
    "slash": 0xBF,
    "/": 0xBF,
    "volume_mute": 0xAD,
    "mute": 0xAD,
    "volume_down": 0xAE,
    "volume_up": 0xAF,
    "media_next": 0xB0,
    "next_track": 0xB0,
    "media_prev": 0xB1,
    "prev_track": 0xB1,
    "previous_track": 0xB1,
    "media_stop": 0xB2,
    "media_play_pause": 0xB3,
    "play_pause": 0xB3,
    "playpause": 0xB3,
    "pause": 0xB3,
}

EXTENDED_VKS = {0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E}

for index, char in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    VK_CODES[char.lower()] = 0x41 + index
for index, char in enumerate("0123456789"):
    VK_CODES[char] = 0x30 + index
for index in range(1, 13):
    VK_CODES[f"f{index}"] = 0x70 + index - 1


SENSITIVE_PATTERN = re.compile(
    r"(para|ödeme|odeme|satın al|satin al|checkout|purchase|buy|send money|"
    r"mesaj gönder|mesaj gonder|mail gönder|mail gonder|whatsapp|instagram|telegram|"
    r"sil|delete|remove|format|şifre|sifre|password|2fa|kod gir|hesap|account|"
    r"banka|kart|card|crypto|cüzdan|cuzdan|transfer|admin komut|powershell|cmd)",
    re.IGNORECASE,
)


def owner_mode_enabled() -> bool:
    """Return whether Screen Pilot may skip in-app confirmation gates."""
    try:
        features = (load_settings().get("features") or {})
        return bool(features.get("owner_mode_enabled", True))
    except Exception:
        return True


class ScreenPilot:
    """Capture the desktop, ask Gemini vision for a plan, and execute safe UI actions."""

    def get_task_progress(self, task_id: str) -> dict[str, Any]:
        """Return a compact live status for a running screen task."""
        key = str(task_id or "").strip()
        if not key:
            return {"success": False, "error": "task_id_required"}
        with _TASK_PROGRESS_LOCK:
            item = dict(_TASK_PROGRESS.get(key) or {})
        return {"success": bool(item), **item}

    def update_task_progress(self, task_id: str, phase: str, message: str, step: int | None = None, total: int | None = None) -> None:
        """Publish a short task update while the API prepares the next action."""
        _publish_task_progress(task_id, phase, message, step, total)

    def status(self) -> dict[str, Any]:
        """Return current Screen Pilot readiness."""
        owner_mode = owner_mode_enabled()
        return {
            "success": True,
            "available": IS_WINDOWS,
            "admin": is_admin(),
            "owner_mode": owner_mode,
            "default_delay_sec": DEFAULT_DELAY_SEC,
            "max_actions": MAX_ACTIONS,
            "vision_provider": "local_or_gemini",
            "safety": {
                "sensitive_actions_require_confirmation": not owner_mode,
                "automatic_admin_elevation": False,
                "screenshot_sent_only_to_selected_ai_provider": True,
            },
        }

    def capture(self, delay_sec: float = 0.0, max_dim: int = 1920, quality: int = 78) -> dict[str, Any]:
        """Capture and compress the current virtual desktop (backward-compatible base64 dict)."""
        raw_result = self.capture_bytes(delay_sec=delay_sec, max_dim=max_dim, quality=quality)
        raw = raw_result.pop("raw_bytes")
        raw_result.pop("thumb_gray", None)
        raw_result["image_b64"] = base64.b64encode(raw).decode("ascii")
        return raw_result

    def capture_bytes(
        self,
        delay_sec: float = 0.0,
        max_dim: int = 1920,
        quality: int = 78,
        compute_thumb: bool = False,
    ) -> dict[str, Any]:
        """Fast desktop capture returning raw JPEG bytes (zero base64 overhead)."""
        delay = max(0.0, min(float(delay_sec or 0), 5.0))
        if delay:
            time.sleep(delay)

        bbox = virtual_screen_bbox()
        vs_l, vs_t, vs_r, vs_b = bbox
        original_width = max(1, vs_r - vs_l)
        original_height = max(1, vs_b - vs_t)
        limit = max(640, min(int(max_dim or 1920), 2560))
        q = max(40, min(int(quality or 78), 95))

        raw = b""
        out_w, out_h = original_width, original_height
        thumb_gray = None
        # Fast path: Win32 GDI BitBlt -> direct BGR encode (zero PIL/RGB roundtrip!)
        if IS_WINDOWS:
            try:
                import cv2

                bgr_full = _dxcam_grab_bgr(vs_l, vs_t, original_width, original_height)
                if bgr_full is None:
                    bgr_full = _gdi_grab_bgr(vs_l, vs_t, original_width, original_height)
                if bgr_full is not None:
                    with _LAST_BGR_LOCK:
                        globals()["_LAST_BGR_CACHE"] = (time.monotonic(), bbox, bgr_full)
                    if original_width > limit or original_height > limit:
                        scale = min(limit / float(original_width), limit / float(original_height))
                        step = max(1, int(round(1.0 / scale)))
                        if step >= 2 and abs((original_width / float(step)) - (original_width * scale)) <= 16.0:
                            bgr_enc = bgr_full[::step, ::step]
                            out_h, out_w = int(bgr_enc.shape[0]), int(bgr_enc.shape[1])
                        else:
                            out_w = max(1, int(round(original_width * scale)))
                            out_h = max(1, int(round(original_height * scale)))
                            bgr_enc = cv2.resize(bgr_full, (out_w, out_h), interpolation=cv2.INTER_LINEAR)
                    else:
                        bgr_enc = bgr_full
                    if compute_thumb:
                        if bgr_full.shape[0] == 1080 and bgr_full.shape[1] == 1920:
                            thumb_gray = cv2.cvtColor(bgr_full[::30, ::30], cv2.COLOR_BGR2GRAY)
                        else:
                            thumb_gray = cv2.cvtColor(
                                cv2.resize(bgr_enc, (64, 36), interpolation=cv2.INTER_NEAREST),
                                cv2.COLOR_BGR2GRAY,
                            )
                    ok, encoded = cv2.imencode(".jpg", bgr_enc, [int(cv2.IMWRITE_JPEG_QUALITY), int(q)])
                    if ok:
                        raw = encoded.tobytes()
                        if len(raw) > MAX_SCREENSHOT_BYTES:
                            ok2, enc2 = cv2.imencode(".jpg", bgr_enc, [int(cv2.IMWRITE_JPEG_QUALITY), max(40, int(q) - 20)])
                            if ok2:
                                raw = enc2.tobytes()
            except Exception:
                raw = b""

        if not raw:
            image = ImageGrab.grab(bbox=bbox, all_screens=True)
            original_width, original_height = image.size
            raw, out_w, out_h, thumb_gray = _encode_image_fast(image, limit, q, compute_thumb=compute_thumb)
            if len(raw) > MAX_SCREENSHOT_BYTES:
                raw, out_w, out_h, thumb_gray = _encode_image_fast(image, limit, max(40, q - 20), compute_thumb=compute_thumb)
        if len(raw) > MAX_SCREENSHOT_BYTES:
            raise RuntimeError("screenshot_too_large")

        result: dict[str, Any] = {
            "success": True,
            "raw_bytes": raw,
            "image_mime": "image/jpeg",
            "width": out_w,
            "height": out_h,
            "original_width": original_width,
            "original_height": original_height,
            "virtual_screen": {
                "left": bbox[0],
                "top": bbox[1],
                "width": bbox[2] - bbox[0],
                "height": bbox[3] - bbox[1],
            },
            "bytes": len(raw),
        }
        if thumb_gray is not None:
            result["thumb_gray"] = thumb_gray
        return result

    def refine_click_point(
        self,
        target_text: str,
        approx_x: float | None = None,
        approx_y: float | None = None,
    ) -> tuple[float, float] | None:
        """Resolve an exact normalized click coordinate via UI Automation or full-res Gemini box_2d."""
        detail = self.refine_click_point_detailed(target_text, approx_x=approx_x, approx_y=approx_y)
        pt = detail.get("point")
        return pt if isinstance(pt, tuple) and len(pt) == 2 else None

    def refine_click_point_detailed(
        self,
        target_text: str,
        approx_x: float | None = None,
        approx_y: float | None = None,
        image_bytes: bytes | None = None,
        reason: str = "",
        skip_local: bool = False,
        crop_rect: tuple[int, int, int, int] | None = None,
    ) -> dict[str, Any]:
        """Resolve exact normalized (0-1) click coordinates with method metadata and timing.

        1) Pre-indexed RAM map (Tier 0) -> UI Automation (Tier 1) -> Windows OCR (Tier 2).
        2) Ultra-fast cropped Gemini Vision grounding over persistent TLS keep-alive REST
           (512px q55, MEDIA_RESOLUTION_LOW, ultra-short prompt, maxOutputTokens=28,
            per-model 429 cooldown across 3.1-flash-lite -> 2.5-flash -> 3.5-flash-lite).
        """
        needle = re.sub(r"\s+", " ", str(target_text or "")).strip()
        fallback_reason = re.sub(r"\s+", " ", str(reason or "")).strip()
        if not needle and not fallback_reason:
            return {"point": None, "method": "none", "error": "empty_target"}

        safe_ax: float | None = None
        safe_ay: float | None = None
        try:
            if approx_x is not None and approx_y is not None:
                ax_f = float(approx_x)
                ay_f = float(approx_y)
                if math.isfinite(ax_f) and math.isfinite(ay_f):
                    if 0.0 <= ax_f <= 1.0 and 0.0 <= ay_f <= 1.0:
                        safe_ax, safe_ay = ax_f, ay_f
                    elif 1.0 < ax_f <= 1000.0 and 1.0 < ay_f <= 1000.0:
                        safe_ax, safe_ay = ax_f / 1000.0, ay_f / 1000.0
        except (TypeError, ValueError):
            pass

        # 0. Anti-loop check: if local match failed 2x in same window, jump straight to Vision.
        if not skip_local:
            try:
                from screen_indexer import get_screen_indexer

                _indexer = get_screen_indexer()
                skip_local = _indexer.should_skip_local_for_target(needle) if needle else False
            except Exception:
                _indexer = None
        else:
            _indexer = None

        # 0b. Tier 0: Pre-indexed RAM screen map (~0.04ms, zero network, foreground-window aware)
        if needle and not skip_local and _indexer is not None and not _target_mentions_jarwis(needle, fallback_reason):
            try:
                pre_hit = _indexer.resolve_target(needle, approx_x=safe_ax, approx_y=safe_ay)
                if pre_hit is not None:
                    return {
                        "point": pre_hit["point"],
                        "method": pre_hit["method"],
                        "matched_name": pre_hit.get("text", ""),
                        "matched_window": pre_hit.get("window", ""),
                        "bounds": pre_hit.get("bounds"),
                        "score": pre_hit.get("score"),
                    }
            except Exception:
                pass

        # 1. Tier 1: Live Windows UI Automation exact bounding box match (actual foreground window)
        if needle and not skip_local and not _target_mentions_jarwis(needle, fallback_reason):
            try:
                uia_match = find_ui_element_point(needle, approx_x=safe_ax, approx_y=safe_ay)
                if uia_match is not None:
                    return {
                        "point": uia_match["point"],
                        "method": "uia",
                        "matched_name": uia_match.get("name", ""),
                        "matched_window": uia_match.get("window", ""),
                        "bounds": uia_match.get("bounds"),
                        "score": uia_match.get("score"),
                    }
            except Exception as exc:
                uia_err = str(exc)[:160]
            else:
                uia_err = ""
        else:
            uia_err = ""

        # 2. Tier 2: Live built-in Windows OCR on foreground window (works on non-fullscreen/canvas/games)
        if needle and not skip_local and _indexer is not None and not _target_mentions_jarwis(needle, fallback_reason):
            try:
                ocr_hit = _indexer.scan_ocr_region_live(needle, approx_x=safe_ax, approx_y=safe_ay)
                if ocr_hit is not None:
                    return {
                        "point": ocr_hit["point"],
                        "method": ocr_hit["method"],
                        "matched_name": ocr_hit.get("text", ""),
                        "matched_window": ocr_hit.get("window", ""),
                        "bounds": ocr_hit.get("bounds"),
                        "score": ocr_hit.get("score"),
                    }
            except Exception:
                pass

        # 3. Tier 3: Ultra-fast cropped Gemini Vision over persistent TLS keep-alive REST
        capture_ms = 0.0
        vision_ms = 0.0
        try:
            settings = load_settings(include_secrets=True)
            ai = settings.get("ai") or {}
            api_key = str(ai.get("api_key") or "").strip()
            if not api_key:
                return {"point": None, "method": "none", "error": "api_key_missing", "uia_error": uia_err}

            vs_l, vs_t, vs_r, vs_b = virtual_screen_bbox()
            vs_w = max(1, vs_r - vs_l)
            vs_h = max(1, vs_b - vs_t)

            # Determine active window crop rectangle for higher pixel density & fewer tokens
            eff_crop: tuple[int, int, int, int] = (vs_l, vs_t, vs_r, vs_b)
            is_cropped = False
            if image_bytes is None:
                t_cap = time.perf_counter()
                if crop_rect is None and IS_WINDOWS and not _target_mentions_jarwis(needle, fallback_reason):
                    try:
                        from screen_indexer import get_foreground_window_info

                        fg = get_foreground_window_info()
                        fg_r = fg.get("rect")
                        if isinstance(fg_r, (list, tuple)) and len(fg_r) == 4 and not fg.get("is_fullscreen"):
                            crop_rect = (int(fg_r[0]), int(fg_r[1]), int(fg_r[2]), int(fg_r[3]))
                    except Exception:
                        crop_rect = None
                if crop_rect is not None:
                    rx1 = max(vs_l, int(crop_rect[0]))
                    ry1 = max(vs_t, int(crop_rect[1]))
                    rx2 = min(vs_r, int(crop_rect[2]))
                    ry2 = min(vs_b, int(crop_rect[3]))
                    if (rx2 - rx1) >= 120 and (ry2 - ry1) >= 100:
                        eff_crop = (rx1, ry1, rx2, ry2)
                        is_cropped = (rx2 - rx1) < vs_w * 0.94 or (ry2 - ry1) < vs_h * 0.92
                cw, ch = eff_crop[2] - eff_crop[0], eff_crop[3] - eff_crop[1]
                max_dim = 512 if is_cropped else 640
                q = 48 if is_cropped else 38
                full_img_bytes = b""
                if IS_WINDOWS:
                    try:
                        import cv2

                        bgr = get_cached_bgr_slice(eff_crop[0], eff_crop[1], eff_crop[2], eff_crop[3], max_age_sec=0.14)
                        if bgr is None:
                            bgr = _gdi_grab_bgr(eff_crop[0], eff_crop[1], cw, ch)
                        if bgr is not None:
                            if max(cw, ch) > max_dim:
                                sc = max_dim / float(max(cw, ch))
                                step = max(1, int(round(1.0 / sc)))
                                if step >= 2 and abs((cw / float(step)) - (cw * sc)) <= 16.0:
                                    bgr = bgr[::step, ::step]
                                else:
                                    bgr = cv2.resize(bgr, (max(1, int(round(cw * sc))), max(1, int(round(ch * sc)))), interpolation=cv2.INTER_LINEAR)
                            # Grayscale first pass measured 90-154ms faster on gemini-3.1-flash-lite (color kept for high-res retry!).
                            gray_v = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                            ok, enc = cv2.imencode(".jpg", gray_v, [int(cv2.IMWRITE_JPEG_QUALITY), q])
                            if ok:
                                full_img_bytes = enc.tobytes()
                    except Exception:
                        full_img_bytes = b""
                if not full_img_bytes:
                    full_snap = self.capture_bytes(delay_sec=0.0, max_dim=max_dim, quality=q)
                    full_img_bytes = full_snap.get("raw_bytes") or b""
                    eff_crop = (vs_l, vs_t, vs_r, vs_b)
                    is_cropped = False
                capture_ms = (time.perf_counter() - t_cap) * 1000.0
                if not full_img_bytes:
                    return {"point": None, "method": "none", "error": "empty_capture"}
            else:
                full_img_bytes = image_bytes
                if crop_rect is not None:
                    rx1 = max(vs_l, int(crop_rect[0]))
                    ry1 = max(vs_t, int(crop_rect[1]))
                    rx2 = min(vs_r, int(crop_rect[2]))
                    ry2 = min(vs_b, int(crop_rect[3]))
                    if (rx2 - rx1) >= 120 and (ry2 - ry1) >= 100:
                        eff_crop = (rx1, ry1, rx2, ry2)
                        is_cropped = (rx2 - rx1) < vs_w * 0.94 or (ry2 - ry1) < vs_h * 0.92

            target_desc = f'"{needle}"' if needle else f'"{fallback_reason}"'
            # Include Turkish/English synonyms in Vision prompt so e.g. "Çöp Kutusu" matches "Recycle Bin"
            try:
                from screen_indexer import expand_target_aliases

                if needle:
                    _als = expand_target_aliases(needle)
                    if len(_als) >= 2:
                        alt_hint = ", ".join(f'"{a}"' for a in _als[1:3])
                        target_desc = f'"{needle}" (also known as {alt_hint})'
            except Exception:
                pass
            # Benchmarked fastest working models on Google AI Studio (separate 15-RPM buckets!)
            # Note: gemini-2.5-flash-lite is 404 (deprecated); gemini-3.5-flash-lite rejects thinkingBudget=0.
            # Tight per-model timeouts eliminate multi-second tail stalls (normal replies are 600-1100ms).
            grounding_models: list[tuple[str, dict[str, Any], float]] = [
                ("gemini-3.1-flash-lite", {"thinkingConfig": {"thinkingBudget": 0}, "mediaResolution": "MEDIA_RESOLUTION_LOW"}, 2.4),
                ("gemini-2.5-flash", {"thinkingConfig": {"thinkingBudget": 0}, "mediaResolution": "MEDIA_RESOLUTION_LOW"}, 2.8),
                ("gemini-3.5-flash-lite", {"mediaResolution": "MEDIA_RESOLUTION_LOW"}, 3.8),
            ]

            def _call_single_model(
                sess: Any,
                headers: dict[str, str],
                b64_img: str,
                local_prompt: str,
                crop_box: tuple[int, int, int, int],
                use_crop_flag: bool,
                model_name: str,
                extra_cfg: dict[str, Any],
                model_timeout: float,
                media_res_override: str | None,
                local_ax: float | None,
                local_ay: float | None,
            ) -> tuple[dict[str, Any] | None, str, float]:
                eff_extra = dict(extra_cfg)
                if media_res_override:
                    eff_extra["mediaResolution"] = media_res_override
                gen_cfg: dict[str, Any] = {"temperature": 0.0, "maxOutputTokens": 24, **eff_extra}
                payload = {
                    "contents": [{
                        "parts": [
                            {"inlineData": {"mimeType": "image/jpeg", "data": b64_img}},
                            {"text": local_prompt},
                        ]
                    }],
                    "generationConfig": gen_cfg,
                }
                url = f"{_VISION_API_BASE}/models/{model_name}:generateContent"
                t_v = time.perf_counter()
                try:
                    resp = sess.post(url, headers=headers, json=payload, timeout=(1.5, model_timeout))
                    dt_v = (time.perf_counter() - t_v) * 1000.0
                    if resp.status_code in (429, 503, 504):
                        delay = _parse_retry_delay_sec(resp.text, 35.0 if resp.status_code == 429 else 12.0)
                        _VISION_MODEL_COOLDOWN[model_name] = time.monotonic() + delay
                        return None, f"{model_name}:HTTP_{resp.status_code}", dt_v
                    if resp.status_code == 404:
                        _VISION_MODEL_COOLDOWN[model_name] = time.monotonic() + 300.0
                        return None, f"{model_name}:HTTP_404", dt_v
                    if resp.status_code != 200:
                        return None, f"{model_name}:HTTP_{resp.status_code}:{resp.text[:120]}", dt_v
                    data = resp.json()
                    parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [{}])
                    raw_txt = "".join(str(p.get("text") or "") for p in parts)
                    boxes, not_found = _parse_box2d_candidates(raw_txt)
                    if not_found:
                        return {
                            "point": None,
                            "method": "vision_not_found",
                            "model": model_name,
                            "cropped": use_crop_flag,
                            "uia_error": uia_err,
                            "capture_ms": round(capture_ms, 1),
                            "vision_ms": round(dt_v, 1),
                        }, "", dt_v
                    picked = _pick_best_box(boxes, local_ax if use_crop_flag else safe_ax, local_ay if use_crop_flag else safe_ay)
                    if picked is not None:
                        by1, bx1, by2, bx2 = picked
                        cx_l, cy_t, cx_r, cy_b = crop_box
                        cw_i = max(1.0, float(cx_r - cx_l))
                        ch_i = max(1.0, float(cy_b - cy_t))
                        px1 = cx_l + (bx1 / 1000.0) * cw_i
                        py1 = cy_t + (by1 / 1000.0) * ch_i
                        px2 = cx_l + (bx2 / 1000.0) * cw_i
                        py2 = cy_t + (by2 / 1000.0) * ch_i
                        # OpenCV box-to-widget edge snap (~0.35ms) eliminates 8-18px Vision drift!
                        snapped = _snap_box_to_widget_center(px1, py1, px2, py2, vs_l, vs_t, vs_r, vs_b)
                        mid_px = snapped[0] if snapped is not None else (px1 + px2) * 0.5
                        mid_py = snapped[1] if snapped is not None else (py1 + py2) * 0.5
                        mid_x = max(0.0, min(1.0, (mid_px - vs_l) / float(vs_w)))
                        mid_y = max(0.0, min(1.0, (mid_py - vs_t) / float(vs_h)))
                        return {
                            "point": (mid_x, mid_y),
                            "method": "vision_crop_box2d" if use_crop_flag else "vision_box2d",
                            "box_2d": picked,
                            "bounds": [int(round(px1)), int(round(py1)), int(round(px2)), int(round(py2))],
                            "label": needle[:120],
                            "model": model_name,
                            "cropped": use_crop_flag,
                            "snapped": snapped is not None,
                            "uia_error": uia_err,
                            "capture_ms": round(capture_ms, 1),
                            "vision_ms": round(dt_v, 1),
                        }, "", dt_v
                    return None, f"{model_name}:invalid_box:{raw_txt[:100]}", dt_v
                except Exception as model_exc:
                    dt_v = (time.perf_counter() - t_v) * 1000.0
                    emsg = str(model_exc)[:180]
                    if any(k in emsg for k in ("429", "503", "504", "404", "timed out", "Timeout")):
                        _VISION_MODEL_COOLDOWN[model_name] = time.monotonic() + 18.0
                    return None, f"{model_name}:{emsg}", dt_v

            def _call_rest(
                img_b: bytes,
                crop_box: tuple[int, int, int, int],
                use_crop_flag: bool,
                media_res_override: str | None = None,
            ) -> dict[str, Any]:
                nonlocal vision_ms
                # Recompute approx hint relative to the actual crop_box passed to this call
                local_ax: float | None = None
                local_ay: float | None = None
                if safe_ax is not None and safe_ay is not None:
                    px_a = vs_l + safe_ax * vs_w
                    py_a = vs_t + safe_ay * vs_h
                    cw_f = max(1.0, float(crop_box[2] - crop_box[0]))
                    ch_f = max(1.0, float(crop_box[3] - crop_box[1]))
                    if crop_box[0] <= px_a <= crop_box[2] and crop_box[1] <= py_a <= crop_box[3]:
                        local_ax = (px_a - crop_box[0]) / cw_f
                        local_ay = (py_a - crop_box[1]) / ch_f
                local_hint = ""
                if local_ax is not None and local_ay is not None:
                    local_hint = f" Near ({int(round(local_ax * 1000))},{int(round(local_ay * 1000))})."
                local_prompt = f"Find {target_desc}.{local_hint} Output ONLY [ymin,xmin,ymax,xmax] 0-1000 or []."
                b64_img = base64.b64encode(img_b).decode("ascii")
                sess = _get_vision_session()
                headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
                last_err = ""
                now_m = time.monotonic()
                ordered = [m for m in grounding_models if now_m >= _VISION_MODEL_COOLDOWN.get(m[0], 0.0)]
                if not ordered:
                    ordered = list(grounding_models)

                # Hedged Dual-Vision Race on HTTP/2: start primary model at t=0ms;
                # if still pending after 420ms, launch backup model in parallel — first valid reply wins!
                if sess is not None and len(ordered) >= 2 and media_res_override is None:
                    done_ev = threading.Event()
                    t1_fail_ev = threading.Event()
                    out_lock = threading.Lock()
                    winner: list[dict[str, Any]] = []
                    errors: list[str] = []
                    t_race0 = time.perf_counter()

                    def _run_hedge(m_tuple: tuple[str, dict[str, Any], float], is_primary: bool = False) -> None:
                        res_m, err_m, dt_m = _call_single_model(
                            sess, headers, b64_img, local_prompt, crop_box, use_crop_flag,
                            m_tuple[0], m_tuple[1], m_tuple[2], media_res_override, local_ax, local_ay,
                        )
                        with out_lock:
                            if res_m is not None and not winner:
                                winner.append(res_m)
                                done_ev.set()
                            elif err_m:
                                errors.append(err_m)
                                if is_primary:
                                    t1_fail_ev.set()

                    t1 = threading.Thread(target=_run_hedge, args=(ordered[0], True), name="jarwis-vis-h1", daemon=True)
                    t1.start()
                    wait_end = time.monotonic() + 0.42
                    while not done_ev.is_set() and not t1_fail_ev.is_set() and time.monotonic() < wait_end:
                        done_ev.wait(timeout=0.025)
                    if not done_ev.is_set():
                        t2 = threading.Thread(target=_run_hedge, args=(ordered[1], False), name="jarwis-vis-h2", daemon=True)
                        t2.start()
                        deadline = time.monotonic() + 2.6
                        while not done_ev.is_set() and time.monotonic() < deadline and (t1.is_alive() or t2.is_alive()):
                            done_ev.wait(timeout=0.025)
                    if winner:
                        win = winner[0]
                        wall_v = (time.perf_counter() - t_race0) * 1000.0
                        vision_ms += wall_v
                        win["vision_ms"] = round(wall_v, 1)
                        return win
                    last_err = "; ".join(errors[:2])
                    ordered = ordered[2:]

                for model_name, extra_cfg, model_timeout in ordered:
                    t_v = time.perf_counter()
                    if sess is not None:
                        res_m, err_m, dt_m = _call_single_model(
                            sess, headers, b64_img, local_prompt, crop_box, use_crop_flag,
                            model_name, extra_cfg, model_timeout, media_res_override, local_ax, local_ay,
                        )
                        vision_ms += dt_m
                        if res_m is not None:
                            return res_m
                        last_err = err_m
                        continue
                    try:
                        from google import genai
                        from google.genai import types

                        client = _GENAI_CLIENTS.get(api_key)
                        if client is None:
                            client = genai.Client(api_key=api_key, http_options={"timeout": 10000})
                            _GENAI_CLIENTS[api_key] = client
                        sdk_cfg: dict[str, Any] = {"temperature": 0.0, "max_output_tokens": 24}
                        if "thinkingConfig" in extra_cfg and hasattr(types, "ThinkingConfig"):
                            sdk_cfg["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
                        if hasattr(types, "MediaResolution"):
                            res_enum = (
                                types.MediaResolution.MEDIA_RESOLUTION_MEDIUM
                                if media_res_override == "MEDIA_RESOLUTION_MEDIUM"
                                else types.MediaResolution.MEDIA_RESOLUTION_LOW
                            )
                            sdk_cfg["media_resolution"] = res_enum
                        r_sdk = client.models.generate_content(
                            model=model_name,
                            contents=[types.Part.from_bytes(data=img_b, mime_type="image/jpeg"), local_prompt],
                            config=types.GenerateContentConfig(**sdk_cfg),
                        )
                        vision_ms += (time.perf_counter() - t_v) * 1000.0
                        raw_txt = str(r_sdk.text or "")
                        boxes, not_found = _parse_box2d_candidates(raw_txt)
                        if not_found:
                            return {
                                "point": None,
                                "method": "vision_not_found",
                                "model": model_name,
                                "cropped": use_crop_flag,
                                "uia_error": uia_err,
                                "capture_ms": round(capture_ms, 1),
                                "vision_ms": round(vision_ms, 1),
                            }
                        picked = _pick_best_box(boxes, local_ax if use_crop_flag else safe_ax, local_ay if use_crop_flag else safe_ay)
                        if picked is not None:
                            by1, bx1, by2, bx2 = picked
                            cx_l, cy_t, cx_r, cy_b = crop_box
                            cw_i = max(1.0, float(cx_r - cx_l))
                            ch_i = max(1.0, float(cy_b - cy_t))
                            px1 = cx_l + (bx1 / 1000.0) * cw_i
                            py1 = cy_t + (by1 / 1000.0) * ch_i
                            px2 = cx_l + (bx2 / 1000.0) * cw_i
                            py2 = cy_t + (by2 / 1000.0) * ch_i
                            mid_x = max(0.0, min(1.0, (((px1 + px2) * 0.5) - vs_l) / float(vs_w)))
                            mid_y = max(0.0, min(1.0, (((py1 + py2) * 0.5) - vs_t) / float(vs_h)))
                            return {
                                "point": (mid_x, mid_y),
                                "method": "vision_crop_box2d" if use_crop_flag else "vision_box2d",
                                "box_2d": picked,
                                "bounds": [int(round(px1)), int(round(py1)), int(round(px2)), int(round(py2))],
                                "label": needle[:120],
                                "model": model_name,
                                "cropped": use_crop_flag,
                                "uia_error": uia_err,
                                "capture_ms": round(capture_ms, 1),
                                "vision_ms": round(vision_ms, 1),
                            }
                        last_err = f"{model_name}:invalid_box:{raw_txt[:100]}"
                    except Exception as model_exc:
                        vision_ms += (time.perf_counter() - t_v) * 1000.0
                        emsg = str(model_exc)[:180]
                        if any(k in emsg for k in ("429", "503", "504", "404", "timed out", "Timeout")):
                            _VISION_MODEL_COOLDOWN[model_name] = time.monotonic() + 18.0
                        last_err = f"{model_name}:{emsg}"
                        continue
                return {
                    "point": None,
                    "method": "vision_error",
                    "error": last_err,
                    "uia_error": uia_err,
                    "capture_ms": round(capture_ms, 1),
                    "vision_ms": round(vision_ms, 1),
                }

            res = _call_rest(full_img_bytes, eff_crop, is_cropped)
            # Detect false 'vision_not_found' OR giant box OR wide multi-button box (e.g. "Evet  Hayır" merged!)
            # and retry once at higher resolution (1024q76 MEDIUM) so small buttons/icons hit dead center.
            def _is_giant_box(r_obj: dict[str, Any]) -> bool:
                b = r_obj.get("box_2d")
                if not isinstance(b, (list, tuple)) or len(b) != 4 or len(needle) > 28:
                    return False
                bh, bw = abs(float(b[2]) - float(b[0])), abs(float(b[3]) - float(b[1]))
                if bw >= 250.0 and bh >= 220.0:
                    return True
                # Short dialog button labels like "Evet", "OK", "Hayır", "Tamam" are never >95/1000 wide on full screen
                if not r_obj.get("cropped") and len(needle) <= 8 and bw >= 95.0 and bh <= 90.0:
                    return True
                return False

            if image_bytes is None and (res.get("method") == "vision_not_found" or _is_giant_box(res)):
                t_c2 = time.perf_counter()
                if is_cropped:
                    full_fb = self.capture_bytes(delay_sec=0.0, max_dim=1024, quality=74)
                    capture_ms += (time.perf_counter() - t_c2) * 1000.0
                    fb_bytes = full_fb.get("raw_bytes") or b""
                    if fb_bytes:
                        res2 = _call_rest(fb_bytes, (vs_l, vs_t, vs_r, vs_b), False, media_res_override="MEDIA_RESOLUTION_MEDIUM")
                        if res2.get("point") is not None:
                            res = res2
                elif safe_ax is not None and safe_ay is not None and IS_WINDOWS:
                    # Sharp native ROI crop around (safe_ax, safe_ay) at MEDIUM resolution catches tiny icons/labels!
                    try:
                        import cv2

                        cx_p = vs_l + int(round(safe_ax * vs_w))
                        cy_p = vs_t + int(round(safe_ay * vs_h))
                        rw, rh = 640, 420
                        rx1 = max(vs_l, min(vs_r - 120, cx_p - rw // 2))
                        ry1 = max(vs_t, min(vs_b - 80, cy_p - rh // 2))
                        rx2 = min(vs_r, rx1 + rw)
                        ry2 = min(vs_b, ry1 + rh)
                        bgr_r = get_cached_bgr_slice(rx1, ry1, rx2, ry2, max_age_sec=0.25)
                        if bgr_r is None:
                            bgr_r = _gdi_grab_bgr(rx1, ry1, rx2 - rx1, ry2 - ry1)
                        if bgr_r is not None:
                            ok_r, enc_r = cv2.imencode(".jpg", bgr_r, [int(cv2.IMWRITE_JPEG_QUALITY), 78])
                            capture_ms += (time.perf_counter() - t_c2) * 1000.0
                            if ok_r:
                                res2 = _call_rest(enc_r.tobytes(), (rx1, ry1, rx2, ry2), True, media_res_override="MEDIA_RESOLUTION_MEDIUM")
                                if res2.get("point") is not None:
                                    res = res2
                    except Exception:
                        pass
                else:
                    hi_fb = self.capture_bytes(delay_sec=0.0, max_dim=1024, quality=76)
                    capture_ms += (time.perf_counter() - t_c2) * 1000.0
                    hi_bytes = hi_fb.get("raw_bytes") or b""
                    if hi_bytes:
                        res2 = _call_rest(hi_bytes, (vs_l, vs_t, vs_r, vs_b), False, media_res_override="MEDIA_RESOLUTION_MEDIUM")
                        if res2.get("point") is not None:
                            res = res2
            return res
        except Exception as exc:
            return {
                "point": None,
                "method": "vision_error",
                "error": str(exc)[:200],
                "uia_error": uia_err,
                "capture_ms": round(capture_ms, 1),
                "vision_ms": round(vision_ms, 1),
            }

    def run(self, prompt: str, execute: bool = True, delay_sec: float = DEFAULT_DELAY_SEC) -> dict[str, Any]:
        """Capture the screen, generate a UI action plan, and optionally execute it."""
        prompt = str(prompt or "").strip()
        if not prompt:
            raise ValueError("prompt is required")

        started = time.time()
        capture = self.capture_for_analysis(delay_sec=delay_sec)
        plan = self.analyze(prompt, capture)
        if plan.get("success") is False:
            result = {
                "success": False,
                "answer": str(plan.get("answer") or "Screen Pilot çalışmadı."),
                "error": str(plan.get("error") or "screen_pilot_failed"),
                "actions": [],
                "executed": [],
                "admin": is_admin(),
                "elapsed_sec": round(time.time() - started, 2),
                "screenshot": capture_summary(capture),
            }
            record_action_log(result)
            return result
        actions = normalize_pc_actions(plan.get("actions"), _coordinate_screen_from_capture(capture))
        owner_mode = owner_mode_enabled()
        raw_sensitive = bool(SENSITIVE_PATTERN.search(prompt)) or bool(plan.get("requires_confirmation"))
        sensitive = raw_sensitive and not owner_mode
        plan["actions"] = actions
        plan["requires_confirmation"] = bool(sensitive)

        executed: list[dict[str, Any]] = []
        if execute and actions and not sensitive:
            executed = self.execute_actions(actions, capture)
        elif execute and sensitive:
            executed = [{
                "success": False,
                "result": "skipped",
                "reason": "requires_confirmation",
                "message": "Hassas işlem olduğu için otomatik tıklama/yazma yapılmadı.",
            }]

        result = {
            "success": True,
            "answer": str(plan.get("answer") or ""),
            "confidence": float(plan.get("confidence") or 0),
            "requires_confirmation": bool(plan.get("requires_confirmation")),
            "owner_mode": owner_mode,
            "actions": actions,
            "executed": executed,
            "admin": is_admin(),
            "elapsed_sec": round(time.time() - started, 2),
            "screenshot": capture_summary(capture),
            "model": plan.get("model"),
            "provider": plan.get("provider"),
        }
        record_action_log(result)
        return result

    def run_loop(self, prompt: str, cycles: int = 3, interval_sec: float = 4.5, execute: bool = True) -> dict[str, Any]:
        """Run repeated screen-analysis cycles for multi-step UI tasks."""
        prompt = str(prompt or "").strip()
        if not prompt:
            raise ValueError("prompt is required")
        total = max(1, min(int(cycles or 3), 8))
        wait = max(1.5, min(float(interval_sec or 4.5), 12.0))
        results: list[dict[str, Any]] = []
        started = time.time()
        for index in range(total):
            step_prompt = (
                f"{prompt}\n"
                f"Bu {index + 1}/{total}. tur. İş bittiyse actions boş dön ve answer içinde bittiğini söyle."
            )
            result = self.run(step_prompt, execute=execute, delay_sec=wait if index == 0 else 0)
            results.append(result)
            if not result.get("success"):
                break
            if not (result.get("actions") or []) or not (result.get("executed") or []):
                break
            time.sleep(wait)
        return {
            "success": any(item.get("success") for item in results),
            "cycles_requested": total,
            "cycles_completed": len(results),
            "elapsed_sec": round(time.time() - started, 2),
            "owner_mode": owner_mode_enabled(),
            "results": results,
        }

    def run_verified(
        self, prompt: str, cycles: int = 8, interval_sec: float = 2.0, execute: bool = True,
        task_id: str = "", target_video_url: str = "",
    ) -> dict[str, Any]:
        """Execute an ordered UI task, verifying the screen after each action."""
        prompt = str(prompt or "").strip()
        if not prompt:
            raise ValueError("prompt is required")
        total = max(1, min(int(cycles or 8), 20))
        wait = max(1.0, min(float(interval_sec or 2.0), 8.0))
        youtube_task = parse_youtube_sequence(prompt)
        if youtube_task:
            return self._run_ordered_youtube_task(prompt, youtube_task, total, wait, execute, task_id, target_video_url)
        return self._run_verified_actions(prompt, total, wait, execute, task_id)

    def _run_verified_actions(self, prompt: str, total: int, wait: float, execute: bool, task_id: str = "") -> dict[str, Any]:
        """Let the selected screen model choose one action, then verify it."""
        results: list[dict[str, Any]] = []
        started = time.time()
        consecutive_failures = 0
        for index in range(total):
            _publish_task_progress(task_id, "analyzing", f"Ekranı inceliyor; {index + 1}. adımı belirliyor…", index + 1, total)
            capture = self.capture_for_analysis(delay_sec=wait if index else 0)
            plan = self.analyze(
                f"{prompt}\nBu doğrulamalı adım {index + 1}/{total}. Ekrandaki son durumu kontrol et; yalnızca sıradaki TEK aksiyonu döndür. Görev tamamlandıysa actions boş olsun.",
                capture,
            )
            actions = normalize_pc_actions(plan.get("actions"), _coordinate_screen_from_capture(capture))
            if plan.get("success") is False:
                results.append({"success": False, "error": plan.get("error"), "plan": plan})
                _publish_task_progress(task_id, "error", str(plan.get("answer") or plan.get("error") or "Ekran analizi başarısız.")[:220], index + 1, total)
                consecutive_failures += 1
                if consecutive_failures <= 2 and index + 1 < total:
                    _publish_task_progress(task_id, "analyzing", "Analiz başarısız oldu; ekranı yeniden okuyup tekrar deniyor…", index + 1, total)
                    time.sleep(0.5)
                    continue
                break
            if not actions:
                results.append({"success": True, "done": True, "answer": plan.get("answer", "")})
                _publish_task_progress(task_id, "completed", str(plan.get("answer") or "Görev tamamlandı.")[:220], index + 1, total)
                break
            action_summary = str(plan.get("answer") or actions[0].get("reason") or "Sıradaki arayüz adımını uyguluyor.").strip()[:220]
            _publish_task_progress(task_id, "acting", action_summary, index + 1, total, provider=plan.get("provider"), model=plan.get("model"))
            owner_mode = owner_mode_enabled()
            sensitive = bool(SENSITIVE_PATTERN.search(prompt) or plan.get("requires_confirmation")) and not owner_mode
            executed = [] if sensitive or not execute else self.execute_actions(actions[:1], capture)
            action_result = {
                "success": not sensitive and bool(executed),
                "action": actions[0],
                "executed": executed,
                "requires_confirmation": sensitive,
                "answer": str(plan.get("answer") or ""),
                "provider": plan.get("provider"),
                "model": plan.get("model"),
            }
            if executed and executed[0].get("error"):
                action_result["error"] = executed[0].get("error")
            results.append(action_result)
            if sensitive or not executed:
                reason = "Hassas işlem nedeniyle durduruldu." if sensitive else str((executed or [{}])[0].get("error") or "Aksiyon uygulanamadı.")
                _publish_task_progress(task_id, "paused" if sensitive else "error", reason[:220], index + 1, total)
                if not sensitive:
                    consecutive_failures += 1
                    if consecutive_failures <= 2 and index + 1 < total:
                        _publish_task_progress(task_id, "analyzing", "Aksiyon uygulanmadı; ekranı yeniden okuyup güvenli biçimde tekrar deniyor…", index + 1, total)
                        time.sleep(0.5)
                        continue
                break
            consecutive_failures = 0
            _publish_task_progress(task_id, "verifying", "Adım uygulandı; ekrandaki sonucu doğruluyor…", index + 1, total, provider=plan.get("provider"), model=plan.get("model"))
            time.sleep(wait)
        needs_confirmation = any(bool(item.get("requires_confirmation")) for item in results)
        failed = next((item for item in reversed(results) if item.get("error")), {})
        final_answer = next((item.get("answer") for item in reversed(results) if item.get("answer")), "")
        last_model = next((item for item in reversed(results) if item.get("model") or item.get("provider")), {})
        completed = bool(results and results[-1].get("done"))
        response = {
            "success": completed,
            "verified": True,
            "cycles_requested": total,
            "cycles_completed": len(results),
            "elapsed_sec": round(time.time() - started, 2),
            "answer": final_answer,
            "error": failed.get("error") if not completed else None,
            "requires_confirmation": needs_confirmation,
            "results": results,
            "provider": last_model.get("provider"),
            "model": last_model.get("model"),
        }
        if task_id and completed and not needs_confirmation:
            _publish_task_progress(task_id, "completed", final_answer[:220] or "Görev tamamlandı.", len(results), total, provider=response["provider"], model=response["model"])
        elif task_id and not needs_confirmation:
            _publish_task_progress(task_id, "error", final_answer[:220] or "Adım sınırına ulaşıldı; görev tamamlandığı doğrulanamadı.", len(results), total, provider=response["provider"], model=response["model"])
        return response

    def _run_ordered_youtube_task(
        self, prompt: str, task: dict[str, Any], cycles: int, wait: float, execute: bool,
        task_id: str = "", target_video_url: str = "",
    ) -> dict[str, Any]:
        """Visit YouTube, verify the destination, search, then open the first result."""
        title = foreground_window_title()
        active_browser = next(
            (name for name in ("Opera GX", "Chrome", "Edge") if browser_title_matches(title, name)),
            "Opera GX",
        )
        browser = str(task.get("browser") or active_browser)
        if not browser_title_matches(title, browser):
            _publish_task_progress(task_id, "opening_browser", f"{browser} penceresini açıyor…", 1, 5)
            try:
                from app_adapters import open_app

                opened = open_app(browser, browser=(browser.lower() in {"opera", "opera gx"}))
            except Exception as exc:
                opened = {"success": False, "error": str(exc)}
            if not opened.get("success"):
                message = f"{browser} açılamadı: {opened.get('error') or opened.get('detail') or 'başlatma başarısız'}"
                _publish_task_progress(task_id, "error", message, 1, 5)
                return {"success": False, "verified": True, "answer": message, "error": opened.get("error"), "results": []}
            deadline = time.time() + 12.0
            while time.time() < deadline and not browser_title_matches(foreground_window_title(), browser):
                time.sleep(0.3)
            title = foreground_window_title()
        if not browser_title_matches(title, browser):
            message = f"{browser} penceresi ön plana alınamadı; güvenli şekilde durdum."
            _publish_task_progress(task_id, "error", message, 1, 5)
            return {"success": False, "verified": True, "answer": message, "error": "browser_not_foreground", "results": []}

        query = str(task.get("query") or "").strip()
        if task.get("open_first") and not youtube_video_url(target_video_url) and query:
            target_video_url = self._resolve_first_youtube_watch_url(query)
        if task.get("open_first") and youtube_video_url(target_video_url):
            direct_result = self._open_direct_youtube_video(browser, target_video_url, query, task_id)
            if direct_result:
                return direct_result

        home_url = "https://www.youtube.com/"
        if not self._navigate_youtube_and_verify(home_url, "home", "YouTube ana sayfasını açıyor…", task_id, 2, 5, browser=browser):
            message = "YouTube ana sayfası doğrulanamadı; aramayı yanlış yere göndermemek için durdum."
            _publish_task_progress(task_id, "error", message, 2, 5)
            return {"success": False, "verified": True, "answer": message, "error": "youtube_home_not_verified", "results": []}

        results_url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query})
        if not self._navigate_youtube_and_verify(results_url, "results", f"YouTube’da “{query}” arıyor…", task_id, 3, 5, query=query, browser=browser):
            message = "YouTube arama sonuçları doğrulanamadı; sonraki adıma geçmedim."
            _publish_task_progress(task_id, "error", message, 3, 5)
            return {"success": False, "verified": True, "answer": message, "error": "youtube_results_not_verified", "results": []}

        if not task.get("open_first"):
            answer = f"YouTube’da “{query}” araması açıldı."
            _publish_task_progress(task_id, "completed", answer, 3, 5)
            return {"success": True, "verified": True, "answer": answer, "query": query, "results": [], "provider": "browser_navigation"}

        results_state = read_browser_state()
        results_title = str(results_state.get("active_window") or "")
        _publish_task_progress(task_id, "choosing_result", "Arama sonuçları geldi; şimdi en üstteki videoyu açıyor…", 4, 5)
        result = self._run_verified_actions(
            "Tarayıcı şu anda doğrulanmış YouTube arama sonuçları sayfasında. Kullanıcının aradığı en üstteki video sonucunu aç. Adres çubuğuna yazma ve başka sonuç seçme. Video sayfası açıldıysa actions boş döndür.",
            max(1, min(cycles, 8)), wait, execute, task_id,
        )
        state = read_browser_state()
        current_url = str(state.get("browser_url") or "")
        current_title = str(state.get("active_window") or "")
        model_finished = bool(result.get("success") and (result.get("results") or [{}])[-1].get("done"))
        video_opened = youtube_video_url(current_url) or (
            model_finished and "youtube" in current_title.casefold() and current_title != results_title
        )
        success = bool(result.get("success") and video_opened)
        if success:
            answer = f"YouTube’da “{query}” aramasının en üstteki videosu açıldı."
            _publish_task_progress(task_id, "completed", answer, 5, 5, provider=result.get("provider"), model=result.get("model"))
        else:
            answer = "Arama sonuçları açıldı ancak en üstteki videonun açıldığı doğrulanamadı."
            _publish_task_progress(task_id, "error", answer, 5, 5, provider=result.get("provider"), model=result.get("model"))
        return {
            **result,
            "success": success,
            "answer": answer,
            "query": query,
            "browser_url": current_url,
            "browser_title": current_title,
            "ordered_task": True,
            "error": result.get("error") or (None if success else "first_video_not_verified"),
        }

    def _resolve_first_youtube_watch_url(self, query: str) -> str:
        """Fetch YouTube search HTML and return the first watch?v=... URL."""
        try:
            search_url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query})
            req = urllib.request.Request(
                search_url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            match = re.search(r'"videoId"\s*:\s*"([A-Za-z0-9_-]{11})"', html)
            if match:
                return f"https://www.youtube.com/watch?v={match.group(1)}"
        except Exception:
            pass
        return ""

    def _open_direct_youtube_video(self, browser: str, url: str, query: str, task_id: str = "") -> dict[str, Any] | None:
        """Open a resolved YouTube watch URL directly, avoiding uncertain result clicks."""
        before_title = foreground_window_title()
        _publish_task_progress(task_id, "opening_video", f"“{query}” için bulunan video bağlantısını {browser}’da açıyor…", 2, 5)
        try:
            from app_adapters import open_browser_url

            opened = open_browser_url(browser, url)
        except Exception as exc:
            opened = {"success": False, "error": str(exc)}
        if not opened.get("success"):
            _publish_task_progress(task_id, "fallback", "Doğrudan video açılamadı; YouTube arama adımlarına geçiyor…", 2, 5)
            return None

        deadline = time.time() + 15.0
        while time.time() < deadline:
            state = read_browser_state()
            current_url = str(state.get("browser_url") or "")
            current_title = str(state.get("active_window") or "")
            title_confirms_video = "youtube" in current_title.casefold() and current_title != before_title
            if youtube_video_url(current_url) or title_confirms_video:
                answer = f"YouTube’da “{query}” için bulunan video {browser}’da açıldı."
                _publish_task_progress(task_id, "completed", answer, 5, 5, provider="youtube_resolver")
                return {
                    "success": True,
                    "verified": True,
                    "answer": answer,
                    "query": query,
                    "browser_url": current_url or url,
                    "browser_title": current_title,
                    "ordered_task": True,
                    "direct_video": True,
                    "provider": "youtube_resolver",
                    "model": "",
                    "results": [],
                    "cycles_requested": 0,
                    "cycles_completed": 0,
                    "elapsed_sec": 0,
                }
            time.sleep(0.5)
        _publish_task_progress(task_id, "fallback", "Video bağlantısı doğrulanamadı; YouTube arama adımlarına geçiyor…", 2, 5)
        return None

    def _navigate_youtube_and_verify(
        self, url: str, expected: str, message: str, task_id: str, step: int, total: int, query: str = "", browser: str = "Opera GX"
    ) -> bool:
        """Open the URL in the selected browser and confirm YouTube loaded."""
        for attempt in range(2):
            attempt_message = message if attempt == 0 else f"Sayfa yüklenmedi; {message[:-1]} adımını yeniden deniyor…"
            _publish_task_progress(task_id, "navigating", attempt_message, step, total, attempt=attempt + 1)
            launched = {"success": False}
            try:
                from app_adapters import open_browser_url

                launched = open_browser_url(browser, url)
            except Exception as exc:
                launched = {"success": False, "error": str(exc)}
            if not launched.get("success"):
                try:
                    press_hotkey(["ctrl", "l"])
                    paste_text(url)
                    press_key("enter")
                except Exception as exc:
                    _publish_task_progress(task_id, "error", f"Tarayıcıya adres gönderilemedi: {exc}"[:220], step, total)
                    return False
            deadline = time.time() + 15.0
            keyboard_fallback_used = not launched.get("success")
            while time.time() < deadline:
                state = read_browser_state()
                address = str(state.get("browser_url") or "")
                if youtube_state_matches(state, expected, query):
                    _publish_task_progress(task_id, "verified", f"YouTube {('arama sonuçları' if expected == 'results' else 'ana sayfası')} doğrulandı.", step, total)
                    return True
                if not keyboard_fallback_used and time.time() > deadline - 10.0:
                    try:
                        press_hotkey(["ctrl", "l"])
                        paste_text(url)
                        press_key("enter")
                        keyboard_fallback_used = True
                    except Exception:
                        pass
                time.sleep(0.5)
        return False

    def capture_for_analysis(self, delay_sec: float = 0.0) -> dict[str, Any]:
        """Use Windows accessibility controls for local text models, screenshots for vision models."""
        settings = load_settings()
        provider = str((settings.get("ai") or {}).get("provider") or "gemini").lower()
        if provider == "local":
            delay = max(0.0, min(float(delay_sec or 0), 5.0))
            if delay:
                time.sleep(delay)
            return capture_accessibility_tree()
        return self.capture(delay_sec=delay_sec)

    def execute_actions(self, actions: list[dict[str, Any]], capture: dict[str, Any]) -> list[dict[str, Any]]:
        if capture.get("accessibility"):
            return execute_accessibility_actions(actions, capture)
        return execute_pc_actions(actions, capture["virtual_screen"])

    def analyze(self, prompt: str, capture: dict[str, Any]) -> dict[str, Any]:
        """Send the compressed screenshot to Gemini vision and return a normalized plan."""
        settings = load_settings(include_secrets=True)
        ai = settings.get("ai", {}) if isinstance(settings, dict) else {}
        provider = str(ai.get("provider") or "gemini").lower()
        if provider == "local":
            return self._analyze_local(prompt, capture, ai)
        api_key = str(ai.get("api_key") or "")
        if not api_key:
            return {"success": False, "answer": "AI API anahtarı kayıtlı değil.", "actions": [], "error": "api_key_missing"}
        if provider != "gemini":
            return {
                "success": False,
                "answer": "Screen Pilot şu an Gemini vision ile çalışıyor.",
                "actions": [],
                "error": "vision_provider_not_supported",
            }

        configured_model = str(ai.get("model") or AUTO_MODEL)
        custom_model = str(ai.get("custom_model") or "")
        body = {
            "contents": [{
                "role": "user",
                "parts": [
                    {"text": pc_screen_prompt(prompt, capture)},
                    {"inline_data": {"mime_type": capture.get("image_mime") or "image/jpeg", "data": capture.get("image_b64")}},
                ],
            }],
            "generationConfig": {
                "temperature": 0.05,
                "maxOutputTokens": 900,
                "response_mime_type": "application/json",
                "thinkingConfig": {"thinkingBudget": 0},
            },
        }

        last_error = ""
        candidates = gemini_candidates(configured_model, custom_model, "pc screen pilot", prompt, "vision")
        for index, model in enumerate(candidates):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(api_key)}"
            try:
                payload = post_json_with_retry(url, body, timeout=10, retries=0)
                text = "".join(
                    str(part.get("text") or "")
                    for part in (((payload.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
                    if isinstance(part, dict)
                )
                plan = json_from_model_text(text)
                plan["provider"] = "gemini"
                plan["model"] = model
                mark_model_succeeded(model, "vision")
                return plan
            except urllib.error.HTTPError as exc:
                last_error = exc.read().decode("utf-8", errors="replace")
                if model_error_is_fallbackable(exc.code, last_error):
                    mark_model_failed(model, exc.code)
                    if index < len(candidates) - 1:
                        continue
                return {"success": False, "answer": "AI ekran analizi çalışmadı.", "actions": [], "error": f"Gemini {exc.code}: {last_error}"}
            except Exception as exc:
                last_error = str(exc)
                mark_model_failed(model, 504)
                if index < len(candidates) - 1:
                    continue
                return {"success": False, "answer": "AI ekran analizi çalışmadı.", "actions": [], "error": last_error}
        return {"success": False, "answer": "AI ekran analizi çalışmadı.", "actions": [], "error": last_error or "no_model_response"}

    def _analyze_local(self, prompt: str, capture: dict[str, Any], ai: dict[str, Any]) -> dict[str, Any]:
        """Choose actions from accessible UI controls using the configured local text model."""
        base_url = str(ai.get("local_api_base_url") or "").rstrip("/")
        if not base_url:
            return {"success": False, "answer": "Yerel API adresi ayarlanmamış.", "actions": [], "error": "local_api_base_url_missing"}
        model = str(ai.get("custom_model") or ai.get("model") or "local-model").strip() or "local-model"
        body = {
            "model": model,
            "temperature": 0.05,
            "max_tokens": 320,
            "messages": [{
                "role": "user",
                "content": accessibility_screen_prompt(prompt, capture),
            }],
            "chat_template_kwargs": {"enable_thinking": False},
        }
        url = f"{base_url}/chat/completions"
        try:
            payload = post_json_with_retry(url, body, timeout=20, retries=4)
            content = (((payload.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
            plan = json_from_model_text(str(content))
            plan["provider"] = "local"
            plan["model"] = model
            return plan
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            return {"success": False, "answer": "Yerel ekran analizi çalışmadı.", "actions": [], "error": f"Local {exc.code}: {detail}"}
        except Exception as exc:
            return {"success": False, "answer": "Yerel ekran analizi çalışmadı.", "actions": [], "error": str(exc)}

    def restart_as_admin(self, exit_current: bool = False) -> dict[str, Any]:
        """Request a Windows UAC relaunch as administrator."""
        if not IS_WINDOWS:
            return {"success": False, "error": "windows_only"}
        if is_admin():
            return {"success": True, "already_admin": True}
        exe = sys.executable
        params = " ".join(f'"{arg}"' for arg in sys.argv[1:])
        result = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, str(Path(exe).parent), 1)
        if int(result) <= 32:
            return {"success": False, "error": f"ShellExecuteW failed: {result}"}
        if exit_current:
            threading.Timer(1.0, lambda: os._exit(0)).start()
        return {"success": True, "uac_requested": True, "exit_current": bool(exit_current)}


def parse_youtube_sequence(text: str) -> dict[str, Any] | None:
    """Recognize an ordered YouTube search request with an optional first-result action."""
    raw = str(text or "").strip()
    sites = list(re.finditer(r"\byoutube\b", raw, re.IGNORECASE))
    if not sites:
        # In a conversational request like “tarayıcıdan Ceza Yerli Plaka aç”,
        # the destination is implicit. Treat a browser request to open/play a
        # named piece of media as a YouTube search, instead of passing it to the
        # generic app launcher where the title may be mistaken for an app name.
        browser = re.search(r"\b(opera\s*gx|opera|chrome|edge|tarayıcı(?:dan|da)?|tarayici(?:dan|da)?|browser)\b", raw, re.IGNORECASE)
        action = re.search(r"\b(?:aç|ac|oynat|izle|dinle|play|watch|open)\b", raw, re.IGNORECASE)
        if not browser or not action:
            return None
        query = raw[browser.end():]
        query = re.sub(r"^\s*(?:['’]?(?:dan|den|tan|ten|da|de|ta|te|ya|ye|ı|i|u|ü))\b\s*", " ", query, flags=re.IGNORECASE)
        query = re.sub(r"\b(?:aç|ac|oynat|izle|dinle|play|watch|open)\b\s*$", "", query, flags=re.IGNORECASE)
        query = re.sub(r"^\s*(?:(?:bana|lütfen|lutfen|şunu|sunu|bunu)\s+)+", "", query, flags=re.IGNORECASE)
        query = re.sub(r"\s+", " ", query).strip(" \t\r\n,.:;!?\"'“”‘’")
        if not query:
            return None
        browser_name = "Opera GX" if re.search(r"opera", browser.group(0), re.IGNORECASE) else (
            "Chrome" if re.search(r"chrome", browser.group(0), re.IGNORECASE) else (
                "Edge" if re.search(r"edge", browser.group(0), re.IGNORECASE) else ""
            )
        )
        return {"query": query, "open_first": True, "browser": browser_name}

    tail_start = sites[0].end()
    search_marker = re.search(r"\b(?:yaz(?:dır)?|ara|search)\b", raw[tail_start:], re.IGNORECASE)
    media_actions = list(re.finditer(r"\b(?:aç|ac|oynat|izle|watch|play|open)\b", raw[tail_start:], re.IGNORECASE))
    first_result = bool(
        re.search(r"\b(?:ilk|birinci|top)\b", raw, re.IGNORECASE)
        or re.search(r"\ben\s+üst(?:teki|te)?\b", raw, re.IGNORECASE)
    )

    if search_marker:
        marker_start = tail_start + search_marker.start()
        marker_end = tail_start + search_marker.end()
        site_before_marker = [site for site in sites if site.start() < marker_start]
        query_start = site_before_marker[-1].end() if site_before_marker else tail_start
        navigation = re.search(r"\b(?:aç|ac|gir|git|open|go)\b", raw[query_start:marker_start], re.IGNORECASE)
        if navigation:
            query_start += navigation.end()
        query = raw[query_start:marker_start]
        query = re.sub(r"\s*\b(?:arama|search)\s+(?:çubuğuna|cubuguna|kutusuna|box|bar)\b\s*", " ", query, flags=re.IGNORECASE)
        query = re.sub(r"^\s*['’]?(?:a|u|da|de|ya|ye|dan|den|tan|ten)\b", " ", query, count=1, flags=re.IGNORECASE)
        query = query.lstrip(" \t\r\n,.:;!?\"'“”‘’")
        query = re.sub(r"^\s*(?:(?:sonra|ardından|ardindan|daha sonra|then|next)[\s,.:;]*)+", "", query, flags=re.IGNORECASE)
        query = query.strip(" \t\r\n,.:;!?\"'“”‘’")
        if not query and search_marker.group(0).casefold() in {"ara", "search"}:
            query = raw[marker_end:]
            query = re.split(r"\b(?:enter|return|then|sonra|ardından|ardindan|en\s+üstteki|ilk\s+video)\b", query, maxsplit=1, flags=re.IGNORECASE)[0]
            query = re.sub(r"\b(?:aç|ac|oynat|izle|watch|play|open)\b\s*$", "", query, flags=re.IGNORECASE)
            query = query.strip(" \t\r\n,.:;!?\"'“”‘’")
        open_first = bool(media_actions) or (first_result and bool(re.search(r"\b(?:video|sonuç|result)\w*\b", raw, re.IGNORECASE)))
    elif media_actions:
        action_start = tail_start + media_actions[-1].start()
        site_before_action = [site for site in sites if site.start() < action_start]
        query_start = site_before_action[-1].end() if site_before_action else tail_start
        navigation = re.search(r"\b(?:aç|ac|gir|git|open|go)\b", raw[query_start:action_start], re.IGNORECASE)
        if navigation:
            query_start += navigation.end()
        query = raw[query_start:action_start]
        query = re.sub(r"^\s*['’]?(?:a|u|da|de|ya|ye|dan|den|tan|ten)\b", " ", query, count=1, flags=re.IGNORECASE)
        query = query.lstrip(" \t\r\n,.:;!?\"'“”‘’")
        query = re.sub(r"^\s*(?:(?:sonra|ardından|ardindan|daha sonra|then|next)[\s,.:;]*)+", "", query, flags=re.IGNORECASE)
        query = re.sub(r"\b(?:video|videoyu|şarkıyı|sarkiyi|song)\b\s*$", "", query, flags=re.IGNORECASE)
        query = query.strip(" \t\r\n,.:;!?\"'“”‘’")
        open_first = True
    else:
        return None
    query = re.sub(r"\s+", " ", query)
    if not query:
        return None

    app = re.search(r"\b(opera\s*gx|opera|chrome|google\s*chrome|edge)\b", raw, re.IGNORECASE)
    browser = "Opera GX" if app and "opera" in app.group(0).lower() else (
        "Chrome" if app and "chrome" in app.group(0).lower() else "Edge" if app and "edge" in app.group(0).lower() else ""
    )
    return {"query": query, "open_first": open_first, "browser": browser}


def _publish_task_progress(
    task_id: str, phase: str, message: str, step: int | None = None, total: int | None = None, **extra: Any
) -> None:
    key = str(task_id or "").strip()
    if not key:
        return
    entry: dict[str, Any] = {
        "task_id": key,
        "phase": str(phase or "working"),
        "message": str(message or "").strip()[:240],
        "updated_at": time.time(),
    }
    if step is not None:
        entry["step"] = int(step)
    if total is not None:
        entry["total"] = int(total)
    entry.update({name: value for name, value in extra.items() if value is not None})
    with _TASK_PROGRESS_LOCK:
        previous = _TASK_PROGRESS.get(key) or {}
        _TASK_PROGRESS[key] = {**previous, **entry}
        if len(_TASK_PROGRESS) > 100:
            oldest = sorted(_TASK_PROGRESS, key=lambda item: _TASK_PROGRESS[item].get("updated_at", 0))
            for expired in oldest[:-80]:
                _TASK_PROGRESS.pop(expired, None)


def foreground_window_title() -> str:
    """Return the title of the active Windows window, if available."""
    if not IS_WINDOWS:
        return ""
    try:
        import win32gui

        hwnd = int(win32gui.GetForegroundWindow())
        return str(win32gui.GetWindowText(hwnd) or "")[:240]
    except Exception:
        return ""


def browser_title_matches(title: str, browser: str) -> bool:
    lowered = str(title or "").casefold()
    wanted = str(browser or "opera gx").casefold()
    if wanted in {"opera", "opera gx"}:
        return "opera" in lowered
    if wanted == "chrome":
        return "chrome" in lowered
    if wanted == "edge":
        return "edge" in lowered
    return False


def read_browser_state() -> dict[str, str]:
    """Read the foreground title and YouTube URL from the browser's address control."""
    state = {"active_window": foreground_window_title(), "browser_url": ""}
    if not IS_WINDOWS:
        return state
    try:
        import pythoncom
        import win32gui
        from pywinauto import Desktop

        pythoncom.CoInitialize()
        try:
            hwnd = int(win32gui.GetForegroundWindow())
            if not hwnd:
                return state
            root = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
            state["active_window"] = str(root.window_text() or state["active_window"])
            for control_type in ("Edit", "ComboBox"):
                for wrapper in root.descendants(control_type=control_type):
                    try:
                        info = wrapper.element_info
                        name = str(info.name or "").casefold()
                        auto_id = str(info.automation_id or "").casefold()
                        if not (
                            any(word in name for word in ("address", "adres", "omnibox"))
                            or any(word in auto_id for word in ("address", "omnibox"))
                        ):
                            continue
                        value = str(wrapper.get_value() or "").strip()
                        parsed = urllib.parse.urlsplit(value if "://" in value else f"https://{value}")
                        host = (parsed.hostname or "").casefold().removeprefix("www.")
                        if host in {"youtube.com", "m.youtube.com"}:
                            state["browser_url"] = value if "://" in value else f"https://{value}"
                            return state
                    except Exception:
                        continue
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        pass
    return state


def youtube_url_matches(url: str, expected: str, query: str = "") -> bool:
    """Check that navigation reached the expected YouTube page before continuing."""
    try:
        parsed = urllib.parse.urlsplit(str(url or "").strip())
        if (parsed.hostname or "").casefold().removeprefix("www.") not in {"youtube.com", "m.youtube.com"}:
            return False
        if expected == "home":
            return not parsed.path.startswith(("/results", "/watch", "/shorts/"))
        if expected == "results":
            if not parsed.path.startswith("/results"):
                return False
            actual = urllib.parse.parse_qs(parsed.query).get("search_query", [""])[0]
            return actual.strip().casefold() == str(query or "").strip().casefold()
        return expected == "any"
    except Exception:
        return False


def youtube_state_matches(state: dict[str, Any], expected: str, query: str = "") -> bool:
    """Use the address bar first, with the active YouTube tab title as a fallback."""
    url = str(state.get("browser_url") or "")
    if youtube_url_matches(url, expected, query):
        return True
    title = re.sub(r"\s+", " ", str(state.get("active_window") or "").casefold()).strip()
    if expected == "home":
        return bool(re.match(r"^youtube(?:\s|[-|])", title))
    if expected == "results":
        wanted = re.sub(r"\s+", " ", str(query or "").casefold()).strip()
        return bool(wanted and "youtube" in title and wanted in title)
    return False


def youtube_video_url(url: str) -> bool:
    """Return whether a URL points to an individual YouTube video page."""
    try:
        parsed = urllib.parse.urlsplit(str(url or "").strip())
        host = (parsed.hostname or "").casefold().removeprefix("www.")
        if host not in {"youtube.com", "m.youtube.com"}:
            return False
        if parsed.path == "/watch":
            return bool(urllib.parse.parse_qs(parsed.query).get("v", [""])[0])
        return parsed.path.startswith("/shorts/") and len(parsed.path.split("/")) > 2
    except Exception:
        return False


def accessibility_screen_prompt(user_prompt: str, capture: dict[str, Any]) -> str:
    elements = capture.get("elements") or []
    return (
        "Windows arayüz otomasyon yardımcısısın. Ekran görüntüsü desteklenmiyor; aşağıdaki erişilebilir UI öğelerinden "
        "yalnızca bir sonraki güvenli adımı seç. SADECE JSON döndür. Şema: "
        '{"answer":"kısa Türkçe durum","confidence":0.0,"requires_confirmation":false,"actions":'
        '[{"type":"ui_click","element_id":12,"reason":"..."}] veya '
        '[{"type":"ui_type","element_id":12,"text":"...","reason":"..."}] veya '
        '[{"type":"hotkey","keys":["ctrl","l"],"reason":"..."}] / '
        '[{"type":"key","key":"enter","reason":"..."}]. '
        "Görev bittiyse actions boş olsun. Parola, ödeme, mesaj gönderme veya kalıcı silmede actions boş olsun. "
        "UI öğesinin adını ve türünü eşleştir; emin değilsen işlem yapma. En fazla bir aksiyon üret.\n"
        f"Ön plan penceresi: {capture.get('active_window') or '(başlıksız)'}. "
        f"Öğeler: {json.dumps(elements, ensure_ascii=False, separators=(',', ':'))}\n"
        f"Kullanıcı komutu: {str(user_prompt or '')[:1200]}"
    )


def _encode_image_fast(
    image: Image.Image,
    max_dim: int,
    quality: int,
    compute_thumb: bool = False,
) -> tuple[bytes, int, int, Any]:
    """Use OpenCV INTER_AREA (3.7x faster) when available, with Pillow fallback."""
    orig_w, orig_h = image.size
    thumb_gray = None
    try:
        import cv2
        import numpy as np

        rgb = image.convert("RGB") if image.mode != "RGB" else image
        arr = np.asarray(rgb)
        if compute_thumb:
            gray_small = cv2.resize(arr, (64, 36), interpolation=cv2.INTER_AREA)
            thumb_gray = cv2.cvtColor(gray_small, cv2.COLOR_RGB2GRAY)

        if orig_w > max_dim or orig_h > max_dim:
            scale = min(max_dim / float(orig_w), max_dim / float(orig_h))
            out_w = max(1, int(round(orig_w * scale)))
            out_h = max(1, int(round(orig_h * scale)))
            arr = cv2.resize(arr, (out_w, out_h), interpolation=cv2.INTER_AREA)
            bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
            ok, encoded = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
            if ok:
                return encoded.tobytes(), out_w, out_h, thumb_gray
    except Exception:
        pass

    # Fallback (or full-res 1920x1080 where Pillow JPEG encode is already ~9ms)
    work = image.convert("RGB") if image.mode != "RGB" else image
    if work.width > max_dim or work.height > max_dim:
        work = work.copy()
        work.thumbnail((max_dim, max_dim), getattr(Image, "Resampling", Image).LANCZOS)
    buffer = BytesIO()
    work.save(buffer, format="JPEG", quality=int(quality))
    return buffer.getvalue(), work.size[0], work.size[1], thumb_gray


def _coordinate_screen_from_capture(capture: dict[str, Any]) -> dict[str, Any]:
    """Attach captured image dimensions to virtual_screen so pixel coords map cleanly."""
    screen = dict(capture.get("virtual_screen") or {})
    if capture.get("width"):
        screen["image_width"] = capture["width"]
    if capture.get("height"):
        screen["image_height"] = capture["height"]
    return screen


def _target_mentions_jarwis(target_text: str, reason: str = "") -> bool:
    combined = f"{target_text} {reason}".casefold()
    return "jarwis" in combined or "jarvis" in combined


def _box2d_to_normalized_center(box_2d: Any) -> tuple[float, float] | None:
    """Convert Gemini's native [ymin, xmin, ymax, xmax] (0-1000) box to (x, y) center in [0, 1]."""
    if not isinstance(box_2d, (list, tuple)) or len(box_2d) != 4:
        return None
    try:
        ymin, xmin, ymax, xmax = (float(v) for v in box_2d)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (ymin, xmin, ymax, xmax)):
        return None
    # Strictly reject mixed/out-of-range values rather than clamping garbage to screen edges.
    if ymin < 0 or xmin < 0 or ymax > 1000 or xmax > 1000:
        return None
    if ymax <= ymin or xmax <= xmin:
        return None
    box_w = xmax - xmin
    box_h = ymax - ymin
    if box_w > 980 and box_h > 980:
        return None
    nx = clamp_float(((xmin + xmax) / 2.0) / 1000.0, 0.0, 1.0)
    ny = clamp_float(((ymin + ymax) / 2.0) / 1000.0, 0.0, 1.0)
    return nx, ny


def find_ui_element_point(
    target_text: str,
    approx_x: float | None = None,
    approx_y: float | None = None,
    time_budget_sec: float = 0.08,
) -> dict[str, Any] | None:
    """Find an exact screen control bounding box via Windows UI Automation.

    Skips JARWIS's own window so non-fullscreen target apps behind it still match.
    """
    if not IS_WINDOWS:
        return None
    needle = re.sub(r"\s+", " ", str(target_text or "")).strip()
    if not needle:
        return None

    import pythoncom
    import win32gui
    from pywinauto import Desktop

    bbox = virtual_screen_bbox()
    s_left = float(bbox[0])
    s_top = float(bbox[1])
    s_width = max(1.0, float(bbox[2] - bbox[0]))
    s_height = max(1.0, float(bbox[3] - bbox[1]))
    needle_cf = needle.casefold()
    current_pid = os.getpid()

    candidates: list[tuple[int, str]] = []
    fg_hwnd = int(win32gui.GetForegroundWindow() or 0)
    seen: set[int] = set()

    def _maybe_add(hwnd: int) -> None:
        if not hwnd or hwnd in seen:
            return
        seen.add(hwnd)
        try:
            if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
                return
            title = str(win32gui.GetWindowText(hwnd) or "").strip()
            if not title:
                return
            title_cf = title.casefold()
            if "jarwis omega" in title_cf or title_cf in {"jarwis", "jarwis v1.0", "jarwis v1.1", "jarwis v1.2"}:
                return
            _, win_pid = (0, 0)
            try:
                import win32process

                _, win_pid = win32process.GetWindowThreadProcessId(hwnd)
            except Exception:
                pass
            if win_pid == current_pid:
                return
            rect = win32gui.GetWindowRect(hwnd)
            if (rect[2] - rect[0]) < 80 or (rect[3] - rect[1]) < 60:
                return
            candidates.append((hwnd, title))
        except Exception:
            return

    if fg_hwnd:
        _maybe_add(fg_hwnd)

    # Only enumerate fallback windows when foreground window is missing or JARWIS itself.
    if not candidates:
        def _enum_cb(hwnd: int, _extra: Any) -> bool:
            if len(candidates) >= 2:
                return False
            _maybe_add(int(hwnd))
            return True

        try:
            win32gui.EnumWindows(_enum_cb, None)
        except Exception:
            pass

    if not candidates:
        return None

    supported = {
        "Button", "Edit", "ComboBox", "CheckBox", "RadioButton", "ListItem", "MenuItem",
        "TabItem", "Hyperlink", "TreeItem", "DataItem", "Text",
    }
    deadline = time.monotonic() + max(0.04, float(time_budget_sec))
    best_score = 0.0
    best_match: dict[str, Any] | None = None

    pythoncom.CoInitialize()
    try:
        desktop = Desktop(backend="uia")
        for win_idx, (hwnd, title) in enumerate(candidates):
            if time.monotonic() >= deadline:
                break
            try:
                root = desktop.window(handle=hwnd).wrapper_object()
                descendants = root.descendants()
            except Exception:
                continue
            nodes_checked = 0
            for wrapper in descendants:
                if nodes_checked >= 260 or time.monotonic() >= deadline:
                    break
                nodes_checked += 1
                try:
                    info = wrapper.element_info
                    control_type = str(info.control_type or "")
                    if control_type not in supported:
                        continue
                    name = str(info.name or "").strip()
                    if not name:
                        continue
                    name_cf = name.casefold()
                    score = 0.0
                    if name_cf == needle_cf:
                        score = 1.0
                    elif needle_cf in name_cf:
                        # Prefer tighter matches over huge parent sentences
                        ratio = len(needle_cf) / max(1, len(name_cf))
                        score = 0.78 + 0.14 * ratio
                    elif name_cf in needle_cf and len(name_cf) >= 4:
                        score = 0.74
                    else:
                        continue
                    if not wrapper.is_enabled() or not wrapper.is_visible():
                        continue
                    rect = wrapper.rectangle()
                    rw = float(rect.right - rect.left)
                    rh = float(rect.bottom - rect.top)
                    if rw < 4 or rh < 4 or (rw > s_width * 0.92 and rh > s_height * 0.92):
                        continue
                    cx = (float(rect.left) + float(rect.right)) / 2.0
                    cy = (float(rect.top) + float(rect.bottom)) / 2.0
                    if cx < s_left or cx > s_left + s_width or cy < s_top or cy > s_top + s_height:
                        continue
                    nx = clamp_float((cx - s_left) / max(1.0, s_width - 1.0), 0.0, 1.0)
                    ny = clamp_float((cy - s_top) / max(1.0, s_height - 1.0), 0.0, 1.0)
                    if control_type in {"Button", "Hyperlink", "MenuItem", "TabItem", "Edit", "CheckBox", "RadioButton"}:
                        score += 0.04
                    if win_idx > 0:
                        score -= 0.03 * win_idx
                    if approx_x is not None and approx_y is not None:
                        dist = math.hypot(nx - approx_x, ny - approx_y)
                        score -= min(0.40, dist * 0.65)
                        if approx_y >= 0.12 and ny < 0.045:
                            score -= 0.25
                    if score > best_score:
                        best_score = score
                        best_match = {
                            "point": (nx, ny),
                            "name": name[:140],
                            "window": title[:140],
                            "control_type": control_type,
                            "bounds": [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)],
                            "score": round(score, 3),
                        }
                except Exception:
                    continue
            if best_match is not None and best_score >= 0.98:
                break
    finally:
        pythoncom.CoUninitialize()

    if best_match is not None and best_score >= 0.80:
        return best_match
    return None


def capture_accessibility_tree() -> dict[str, Any]:
    """Capture a compact UI Automation tree for the active Windows window."""
    if not IS_WINDOWS:
        raise RuntimeError("Windows UI Automation is only available on Windows")
    try:
        import pythoncom
        import win32gui
        from pywinauto import Desktop
    except ImportError as exc:
        raise RuntimeError("PC control dependency missing: install pywinauto") from exc

    pythoncom.CoInitialize()
    try:
        hwnd = int(win32gui.GetForegroundWindow())
        if not hwnd:
            raise RuntimeError("No foreground window is available")
        root = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
        title = str(root.window_text() or "")[:240]
        descendants = [root, *root.descendants()]
        supported = {
            "Button", "Edit", "ComboBox", "CheckBox", "RadioButton", "ListItem", "MenuItem",
            "TabItem", "Hyperlink", "TreeItem", "Document", "Text", "DataItem", "Slider",
        }
        elements: list[dict[str, Any]] = []
        wrappers: list[Any] = []
        browser_url = ""
        for wrapper in descendants:
            try:
                info = wrapper.element_info
                control_type = str(info.control_type or "")
                name = str(info.name or wrapper.window_text() or "").strip()
                auto_id = str(info.automation_id or "")
                if control_type == "Edit" and not browser_url and (
                    any(word in name.casefold() for word in ("address", "adres", "address bar", "omnibox"))
                    or any(word in auto_id.casefold() for word in ("address", "omnibox"))
                ):
                    try:
                        value = str(wrapper.get_value() or "").strip()
                        parsed = urllib.parse.urlsplit(value if "://" in value else f"https://{value}")
                        host = (parsed.hostname or "").casefold().removeprefix("www.")
                        if host in {"youtube.com", "m.youtube.com"}:
                            browser_url = value if "://" in value else f"https://{value}"
                    except Exception:
                        pass
                if control_type not in supported or not name:
                    continue
                enabled = bool(wrapper.is_enabled())
                visible = bool(wrapper.is_visible())
                if not visible:
                    continue
                rect = wrapper.rectangle()
                element_id = len(wrappers)
                wrappers.append(wrapper)
                elements.append({
                    "id": element_id,
                    "name": name[:160],
                    "type": control_type,
                    "enabled": enabled,
                    "auto_id": str(info.automation_id or "")[:80],
                    "bounds": [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)],
                })
                if len(elements) >= 100:
                    break
            except Exception:
                continue
        bbox = virtual_screen_bbox()
        return {
            "success": True,
            "accessibility": True,
            "active_window": title,
            "foreground_hwnd": hwnd,
            "browser_url": browser_url,
            "elements": elements,
            "_wrappers": wrappers,
            "virtual_screen": {
                "left": bbox[0], "top": bbox[1],
                "width": bbox[2] - bbox[0], "height": bbox[3] - bbox[1],
            },
        }
    finally:
        pythoncom.CoUninitialize()


def execute_accessibility_actions(actions: list[dict[str, Any]], capture: dict[str, Any]) -> list[dict[str, Any]]:
    """Invoke a control from the captured foreground window, if it is still active."""
    import pythoncom
    import win32gui

    results: list[dict[str, Any]] = []
    pythoncom.CoInitialize()
    try:
        for action in actions[:1]:
            kind = action.get("type")
            if kind not in {"ui_click", "ui_type", "hotkey", "key"}:
                return [{"success": False, "type": kind, "error": "unsupported_accessibility_action"}]
            if int(win32gui.GetForegroundWindow()) != int(capture.get("foreground_hwnd") or 0):
                return [{"success": False, "type": kind, "error": "foreground_window_changed"}]
            if kind == "hotkey":
                press_hotkey(action.get("keys") or [])
                results.append({"success": True, "type": kind, "keys": action.get("keys") or []})
                continue
            if kind == "key":
                press_key(str(action.get("key") or ""))
                results.append({"success": True, "type": kind, "key": action.get("key")})
                continue
            element_id = int(action.get("element_id", -1))
            wrappers = capture.get("_wrappers") or []
            if element_id < 0 or element_id >= len(wrappers):
                return [{"success": False, "type": kind, "error": "unknown_ui_element"}]
            wrapper = wrappers[element_id]
            if not wrapper.is_enabled() or not wrapper.is_visible():
                return [{"success": False, "type": kind, "error": "ui_element_not_actionable"}]
            if kind == "ui_click":
                try:
                    wrapper.invoke()
                except Exception:
                    wrapper.click_input()
                results.append({"success": True, "type": kind, "element_id": element_id})
            else:
                if str(wrapper.element_info.control_type or "") != "Edit":
                    return [{"success": False, "type": kind, "error": "ui_type_requires_edit_control"}]
                value = str(action.get("text") or "")[:1000]
                try:
                    wrapper.set_edit_text(value)
                except Exception:
                    wrapper.click_input()
                    wrapper.set_focus()
                    press_hotkey(["ctrl", "a"])
                    paste_text(value)
                results.append({"success": True, "type": kind, "element_id": element_id, "chars": len(value)})
        return results
    except Exception as exc:
        return [{"success": False, "type": actions[0].get("type") if actions else "", "error": str(exc)}]
    finally:
        pythoncom.CoUninitialize()


def capture_summary(capture: dict[str, Any]) -> dict[str, Any]:
    if capture.get("accessibility"):
        return {"active_window": capture.get("active_window"), "controls": len(capture.get("elements") or [])}
    return {
        "width": capture.get("width"),
        "height": capture.get("height"),
        "bytes": capture.get("bytes"),
        "virtual_screen": capture.get("virtual_screen"),
    }


def post_json_with_retry(url: str, body: dict[str, Any], timeout: float = 20, retries: int = 2) -> dict[str, Any]:
    """Retry transient failures with short backoff; let 429/404 fall back immediately."""
    delays = (0.35, 0.9, 1.8, 3.0)
    for attempt in range(retries + 1):
        try:
            if _SP_HTTP_SESSION is not None:
                resp = _SP_HTTP_SESSION.post(url, json=body, headers={"Content-Type": "application/json"}, timeout=timeout)
                if resp.status_code >= 400:
                    raise urllib.error.HTTPError(url, resp.status_code, resp.reason or "", resp.headers, BytesIO(resp.content))
                return resp.json()
            req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            if exc.code not in {408, 425, 500, 502, 503, 504} or attempt >= retries:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            if attempt >= retries:
                raise
        time.sleep(delays[min(attempt, len(delays) - 1)])
    raise RuntimeError("local_api_retry_exhausted")


def pc_screen_prompt(user_prompt: str, capture: dict[str, Any]) -> str:
    """Build the Gemini instruction for guarded PC control."""
    screen = capture.get("virtual_screen") or {}
    owner_note = (
        "Owner Mode açık: kullanıcı açıkça istediğinde mesaj yazma, uygulama ayarı, pencere yönetimi ve dosya seçimi gibi işlemler için aksiyon üretebilirsin. "
        "Yine de şifre/2FA, banka/ödeme ve geri dönüşsüz kalıcı silme işlemlerinde actions boş kalsın. "
        if owner_mode_enabled()
        else "Owner Mode kapalı: hassas işlemlerde actions boş kalsın ve requires_confirmation true olsun. "
    )
    return (
        "Sen JARWIS OMEGA PC Screen Pilot planlayıcısısın. Kullanıcı Windows ekranındaki bir işi yapmanı istedi. "
        "Görüntüyü analiz et ve SADECE JSON döndür. Tıklama hedeflerinde öncelikle 0-1000 normalize ölçekte box_2d [ymin, xmin, ymax, xmax] ve target_text döndür (en yüksek hassasiyet için). "
        "ÖNEMLİ: Ekran görüntüsü Windows görev çubuğunu, tarayıcı sekme/adres çubuğunu ve pencere kenarlıklarını içerir (F11 tam ekran değildir). "
        "Tarayıcı içi öğelere tıklarken üstteki sekme/adres çubuğu ve alttaki görev çubuğu payını mutlaka hesaba kat. "
        "JARWIS penceresi yardımcı paneldir; onu hedef uygulama sanma ve ona tıklama. Kullanıcının istediği uygulama görünür değilse actions boş döndür. "
        "Sadece düşük riskli UI işleri için aksiyon ver: pencere seçme, buton tıklama, metin kutusuna yazma, menü açma, kaydırma. "
        f"{owner_note}Emin değilsen actions boş dön. En fazla 6 aksiyon üret. "
        "JSON şeması: {\"answer\":\"kısa Türkçe yanıt\",\"confidence\":0.0,\"requires_confirmation\":false,"
        "\"actions\":[{\"type\":\"click\",\"box_2d\":[500,450,540,550],\"target_text\":\"Buton yazısı\",\"x\":0.5,\"y\":0.52,\"button\":\"left\",\"reason\":\"...\"},"
        "{\"type\":\"double_click\",\"box_2d\":[500,450,540,550],\"target_text\":\"Öğe yazısı\",\"x\":0.5,\"y\":0.52,\"reason\":\"...\"},"
        "{\"type\":\"type\",\"text\":\"...\",\"reason\":\"...\"},"
        "{\"type\":\"hotkey\",\"keys\":[\"ctrl\",\"l\"],\"reason\":\"...\"},"
        "{\"type\":\"key\",\"key\":\"enter\",\"reason\":\"...\"},"
        "{\"type\":\"scroll\",\"amount\":-3,\"reason\":\"...\"},"
        "{\"type\":\"wait\",\"duration_ms\":500,\"reason\":\"...\"},"
        "{\"type\":\"speak\",\"text\":\"...\",\"reason\":\"...\"}]}. "
        f"Ekran: {screen.get('width')}x{screen.get('height')} admin={is_admin()}. "
        f"Kullanıcı komutu: {user_prompt[:1800]}"
    )


def normalize_pc_actions(actions: Any, screen: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate and normalize model-proposed PC actions."""
    allowed = {
        "click", "double_click", "right_click", "move", "drag",
        "type", "hotkey", "key", "hold", "release",
        "scroll", "wait", "speak", "ui_click", "ui_type", "none",
    }
    normalized: list[dict[str, Any]] = []
    if not isinstance(actions, list):
        return normalized
    for raw in actions[:MAX_ACTIONS]:
        if not isinstance(raw, dict):
            continue
        kind = str(raw.get("type") or "none").strip().lower()
        if kind == "press":
            kind = "key"
        if kind not in allowed:
            kind = "none"
        item: dict[str, Any] = {"type": kind, "reason": str(raw.get("reason") or "")[:400]}
        if kind in {"click", "double_click", "right_click", "move"}:
            point = _box2d_to_normalized_center(raw.get("box_2d"))
            if point is None:
                point = normalize_action_coordinates(raw.get("x"), raw.get("y"), screen)
            if point is None:
                continue
            item["x"], item["y"] = point
            if isinstance(raw.get("_screen_bounds"), (list, tuple)) and len(raw["_screen_bounds"]) == 4:
                item["_screen_bounds"] = list(raw["_screen_bounds"])
            if raw.get("target_text"):
                item["target_text"] = str(raw.get("target_text") or "")[:80]
            if isinstance(raw.get("modifiers"), list):
                item["modifiers"] = [
                    str(m).strip().lower()
                    for m in raw["modifiers"]
                    if str(m).strip().lower() in {"ctrl", "control", "shift", "alt"}
                ]
            item["x"], item["y"] = point
            if raw.get("target_text"):
                item["target_text"] = str(raw.get("target_text") or "")[:160]
            if isinstance(raw.get("box_2d"), (list, tuple)) and len(raw.get("box_2d")) == 4:
                item["box_2d"] = raw.get("box_2d")
            if isinstance(raw.get("_screen_bounds"), (list, tuple)) and len(raw.get("_screen_bounds")) == 4:
                item["_screen_bounds"] = list(raw.get("_screen_bounds"))
            item["button"] = "right" if kind == "right_click" else str(raw.get("button") or "left").lower()
        elif kind == "drag":
            p1 = normalize_action_coordinates(raw.get("x1", raw.get("from_x", raw.get("x"))), raw.get("y1", raw.get("from_y", raw.get("y"))), screen)
            p2 = normalize_action_coordinates(raw.get("x2", raw.get("to_x")), raw.get("y2", raw.get("to_y")), screen)
            if p1 is None or p2 is None:
                continue
            item["x1"], item["y1"] = p1
            item["x2"], item["y2"] = p2
            item["button"] = "right" if str(raw.get("button") or "left").lower() == "right" else "left"
            item["duration_ms"] = max(0, min(int(raw.get("duration_ms") or 55), 1000))
        elif kind == "type":
            item["text"] = str(raw.get("text") or "")[:1000]
            if raw.get("enter"):
                item["enter"] = True
        elif kind == "hotkey":
            keys = raw.get("keys") if isinstance(raw.get("keys"), list) else []
            item["keys"] = [str(key).strip().lower() for key in keys[:4] if str(key).strip().lower() in VK_CODES]
        elif kind in {"key", "hold", "release"}:
            key = str(raw.get("key") or "").strip().lower()
            item["key"] = key if key in VK_CODES else ""
        elif kind == "scroll":
            item["amount"] = max(-10, min(int(raw.get("amount") or 0), 10))
        elif kind == "wait":
            item["duration_ms"] = max(100, min(int(raw.get("duration_ms") or 500), 5000))
        elif kind == "speak":
            item["text"] = str(raw.get("text") or "")[:1000]
        elif kind == "ui_click":
            try:
                item["element_id"] = max(0, min(int(raw.get("element_id")), 99))
            except (TypeError, ValueError):
                continue
        elif kind == "ui_type":
            try:
                item["element_id"] = max(0, min(int(raw.get("element_id")), 99))
            except (TypeError, ValueError):
                continue
            item["text"] = str(raw.get("text") or "")[:1000]
        normalized.append(item)
    return normalized


def normalize_action_coordinates(x_value: Any, y_value: Any, screen: dict[str, Any]) -> tuple[float, float] | None:
    """Accept normalized coordinates or screenshot pixels without clamping bad values to an edge."""
    try:
        x = float(x_value)
        y = float(y_value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x) or not math.isfinite(y) or x < 0 or y < 0:
        return None
    if x <= 1 and y <= 1:
        return x, y
    # Mixed units are almost always malformed model output. Reject them rather
    # than turning the out-of-range value into a click on the screen edge.
    if (x <= 1) != (y <= 1):
        return None
    try:
        image_width = max(1.0, float(screen.get("image_width") or screen.get("width") or 1))
        image_height = max(1.0, float(screen.get("image_height") or screen.get("height") or 1))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(image_width) or not math.isfinite(image_height):
        return None
    if x <= image_width and y <= image_height:
        return min(1.0, x / max(1.0, image_width - 1)), min(1.0, y / max(1.0, image_height - 1))
    return None


def execute_pc_actions(actions: list[dict[str, Any]], screen: dict[str, Any]) -> list[dict[str, Any]]:
    """Execute validated mouse and keyboard actions on Windows."""
    if not IS_WINDOWS:
        return [{"success": False, "error": "windows_only"}]
    # Invalidate cached raw BGR frame as soon as real mouse/keyboard input runs.
    with _LAST_BGR_LOCK:
        globals()["_LAST_BGR_CACHE"] = None
    results: list[dict[str, Any]] = []
    batch = actions[:MAX_ACTIONS]
    for idx, action in enumerate(batch):
        kind = action.get("type")
        try:
            if kind in {"click", "double_click", "right_click"}:
                x, y = to_screen_point(action, screen)
                accent = "amber" if kind == "right_click" else "cyan"
                click_box = None
                raw_bounds = action.get("_screen_bounds")
                if isinstance(raw_bounds, (list, tuple)) and len(raw_bounds) == 4:
                    click_box = (int(raw_bounds[0]), int(raw_bounds[1]), int(raw_bounds[2]), int(raw_bounds[3]))
                try:
                    from skydive_overlay import animate_cursor_to, mark_agent_cursor, show_click_ripple

                    mark_agent_cursor(x, y)
                except Exception:
                    animate_cursor_to = None  # type: ignore[assignment]
                    show_click_ripple = None  # type: ignore[assignment]
                # Dispatch real SendInput click FIRST (~0.1ms) before queuing visual animations!
                t_inp = time.perf_counter()
                mods = action.get("modifiers") if isinstance(action.get("modifiers"), list) else []
                atomic_click(
                    x,
                    y,
                    button="right" if kind == "right_click" else "left",
                    double=(kind == "double_click"),
                    modifiers=mods,
                )
                input_ms = round((time.perf_counter() - t_inp) * 1000.0, 2)
                try:
                    if animate_cursor_to is not None:
                        animate_cursor_to(x, y, duration_ms=65, color=accent)
                    if show_click_ripple is not None:
                        show_click_ripple(
                            x,
                            y,
                            label=str(action.get("target_text") or action.get("reason") or "")[:40],
                            color=accent,
                            box=click_box,
                        )
                except Exception:
                    pass
                results.append({"success": True, "type": kind, "x": x, "y": y, "modifiers": mods, "input_ms": input_ms})
            elif kind == "type":
                text_val = str(action.get("text") or "")
                type_text_fast(text_val, enter=bool(action.get("enter", False)))
                results.append({"success": True, "type": kind, "chars": len(text_val)})
            elif kind == "move":
                x, y = to_screen_point(action, screen)
                move_mouse(x, y, smooth=False)
                results.append({"success": True, "type": kind, "x": x, "y": y})
            elif kind == "drag":
                x1, y1 = to_screen_point({"x": action.get("x1", action.get("x", 0)), "y": action.get("y1", action.get("y", 0))}, screen)
                x2, y2 = to_screen_point({"x": action.get("x2", action.get("to_x", 0)), "y": action.get("y2", action.get("to_y", 0))}, screen)
                drag_mouse(x1, y1, x2, y2, button=str(action.get("button") or "left"), duration_ms=int(action.get("duration_ms") or 55))
                results.append({"success": True, "type": kind, "x1": x1, "y1": y1, "x2": x2, "y2": y2})
            elif kind == "hold":
                hold_key(str(action.get("key") or ""))
                results.append({"success": True, "type": kind, "key": action.get("key")})
            elif kind == "release":
                release_key(str(action.get("key") or ""))
                results.append({"success": True, "type": kind, "key": action.get("key")})
            elif kind == "hotkey":
                press_hotkey(action.get("keys") or [])
                results.append({"success": True, "type": kind, "keys": action.get("keys") or []})
            elif kind == "key":
                press_key(str(action.get("key") or ""))
                results.append({"success": True, "type": kind, "key": action.get("key")})
            elif kind == "scroll":
                scroll_mouse(int(action.get("amount") or 0))
                results.append({"success": True, "type": kind, "amount": int(action.get("amount") or 0)})
            elif kind == "wait":
                time.sleep(int(action.get("duration_ms") or 500) / 1000)
                results.append({"success": True, "type": kind})
            elif kind == "speak":
                results.append({"success": True, "type": kind, "text": str(action.get("text") or "")})
            else:
                results.append({"success": True, "type": kind, "result": "skipped"})
        except Exception as exc:
            results.append({"success": False, "type": kind, "error": str(exc)})
            break
        if idx + 1 < len(batch):
            time.sleep(0.001)
    return results


def virtual_screen_bbox() -> tuple[int, int, int, int]:
    """Return the Windows virtual desktop rectangle."""
    if not IS_WINDOWS:
        return (0, 0, 0, 0)
    user32 = ctypes.windll.user32
    left = int(user32.GetSystemMetrics(76))
    top = int(user32.GetSystemMetrics(77))
    width = int(user32.GetSystemMetrics(78))
    height = int(user32.GetSystemMetrics(79))
    if width <= 0 or height <= 0:
        width = int(user32.GetSystemMetrics(0))
        height = int(user32.GetSystemMetrics(1))
        left = top = 0
    return (left, top, left + width, top + height)


def to_screen_point(action: dict[str, Any], screen: dict[str, Any]) -> tuple[int, int]:
    """Convert normalized action coordinates into virtual screen coordinates."""
    left = int(screen.get("left") or 0)
    top = int(screen.get("top") or 0)
    width = max(1, int(screen.get("width") or 1))
    height = max(1, int(screen.get("height") or 1))
    x = left + round(clamp_float(action.get("x"), 0.0, 1.0) * (width - 1))
    y = top + round(clamp_float(action.get("y"), 0.0, 1.0) * (height - 1))
    return x, y


def move_mouse(x: int, y: int, smooth: bool = False) -> None:
    """Move the cursor to an absolute physical screen point via SendInput (or smooth glide)."""
    tx, ty = int(x), int(y)
    user32 = ctypes.windll.user32
    if smooth and IS_WINDOWS:
        try:
            class _POINT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

            pt = _POINT()
            if user32.GetCursorPos(ctypes.byref(pt)):
                sx, sy = int(pt.x), int(pt.y)
                dist = math.hypot(tx - sx, ty - sy)
                if dist >= 18.0:
                    try:
                        from skydive_overlay import mark_agent_cursor
                    except Exception:
                        mark_agent_cursor = None  # type: ignore[assignment]
                    steps = max(3, min(7, int(dist / 130.0) + 3))
                    for i in range(1, steps + 1):
                        t = i / float(steps)
                        ease = 1.0 - (1.0 - t) ** 3
                        nx = int(round(sx + (tx - sx) * ease))
                        ny = int(round(sy + (ty - sy) * ease))
                        _send_inputs([_make_mouse_input(nx, ny, _MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE | _MOUSEEVENTF_VIRTUALDESK, absolute=True)])
                        if mark_agent_cursor is not None:
                            mark_agent_cursor(nx, ny)
                        time.sleep(0.004)
                    return
        except Exception:
            pass
    if not IS_WINDOWS or not _send_inputs([_make_mouse_input(tx, ty, _MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE | _MOUSEEVENTF_VIRTUALDESK, absolute=True)]):
        user32.SetCursorPos(tx, ty)


# ─── Atomic Win32 SendInput Primitives (<1-2ms single kernel dispatch) ─────────
_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1
_MOUSEEVENTF_MOVE = 0x0001
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_VIRTUALDESK = 0x4000
_MOUSEEVENTF_ABSOLUTE = 0x8000
_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
_MOUSEEVENTF_MIDDLEDOWN = 0x0020
_MOUSEEVENTF_MIDDLEUP = 0x0040

if IS_WINDOWS:
    _ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_uint32),
            ("dwFlags", ctypes.c_uint32),
            ("time", ctypes.c_uint32),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_uint16),
            ("wScan", ctypes.c_uint16),
            ("dwFlags", ctypes.c_uint32),
            ("time", ctypes.c_uint32),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", ctypes.c_uint32),
            ("wParamL", ctypes.c_uint16),
            ("wParamH", ctypes.c_uint16),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", _MOUSEINPUT),
            ("ki", _KEYBDINPUT),
            ("hi", _HARDWAREINPUT),
        ]

    class _INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", ctypes.c_uint32), ("u", _INPUT_UNION)]

    _SEND_INPUT_FN = ctypes.windll.user32.SendInput
    _SEND_INPUT_FN.argtypes = (ctypes.c_uint, ctypes.POINTER(_INPUT), ctypes.c_int)
    _SEND_INPUT_FN.restype = ctypes.c_uint
else:
    _SEND_INPUT_FN = None


def _abs_virtual_coords(x: int, y: int) -> tuple[int, int]:
    vs_l, vs_t, vs_r, vs_b = virtual_screen_bbox()
    vs_w = max(1, vs_r - vs_l)
    vs_h = max(1, vs_b - vs_t)
    nx = int(round(((int(x) - vs_l) * 65535.0) / max(1, vs_w - 1)))
    ny = int(round(((int(y) - vs_t) * 65535.0) / max(1, vs_h - 1)))
    return max(0, min(65535, nx)), max(0, min(65535, ny))


def _make_mouse_input(dx: int, dy: int, flags: int, mouse_data: int = 0, absolute: bool = False) -> Any:
    if absolute:
        dx, dy = _abs_virtual_coords(dx, dy)
    inp = _INPUT()
    inp.type = _INPUT_MOUSE
    inp.mi = _MOUSEINPUT(int(dx), int(dy), int(mouse_data) & 0xFFFFFFFF, int(flags), 0, 0)
    return inp


def _make_key_input(vk: int, key_up: bool = False) -> Any:
    ext = _KEYEVENTF_EXTENDEDKEY if vk in EXTENDED_VKS else 0
    flags = ext | (_KEYEVENTF_KEYUP if key_up else 0)
    inp = _INPUT()
    inp.type = _INPUT_KEYBOARD
    inp.ki = _KEYBDINPUT(int(vk), 0, flags, 0, 0)
    return inp


def _send_inputs(items: list[Any]) -> bool:
    if not IS_WINDOWS or _SEND_INPUT_FN is None or not items:
        return False
    arr_t = _INPUT * len(items)
    arr = arr_t(*items)
    sent = _SEND_INPUT_FN(len(items), arr, ctypes.sizeof(_INPUT))
    return int(sent) == len(items)


def _make_unicode_inputs(text: str) -> list[Any]:
    """Encode arbitrary Unicode text (including Turkish chars & surrogates) as SendInput events."""
    events: list[Any] = []
    for ch in str(text or ""):
        if ch == "\r":
            continue
        if ch == "\n":
            events.append(_make_key_input(0x0D, key_up=False))
            events.append(_make_key_input(0x0D, key_up=True))
            continue
        if ch == "\t":
            events.append(_make_key_input(0x09, key_up=False))
            events.append(_make_key_input(0x09, key_up=True))
            continue
        raw_u16 = ch.encode("utf-16-le")
        for i in range(0, len(raw_u16), 2):
            unit = int.from_bytes(raw_u16[i:i + 2], "little")
            down = _INPUT()
            down.type = _INPUT_KEYBOARD
            down.ki = _KEYBDINPUT(0, unit, _KEYEVENTF_UNICODE, 0, 0)
            up = _INPUT()
            up.type = _INPUT_KEYBOARD
            up.ki = _KEYBDINPUT(0, unit, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP, 0, 0)
            events.append(down)
            events.append(up)
    return events


def type_text_fast(text: str, enter: bool = False, delay_ms: int = 0) -> None:
    """Ultra-fast Unicode typing via atomic SendInput (0 clipboard race, ~0.1ms for short text).

    Falls back to clipboard paste for very long blocks (>160 chars) where Ctrl+V is faster.
    """
    s = str(text or "")
    if not s:
        if enter:
            press_key("enter")
        return
    if IS_WINDOWS and len(s) <= 160 and delay_ms <= 0:
        events = _make_unicode_inputs(s)
        if enter:
            events.append(_make_key_input(0x0D, key_up=False))
            events.append(_make_key_input(0x0D, key_up=True))
        if events and _send_inputs(events):
            return
    elif IS_WINDOWS and len(s) <= 160 and delay_ms > 0:
        step_sec = max(0.0, min(float(delay_ms) / 1000.0, 0.12))
        ok_all = True
        for ch in s:
            chunk_ev = _make_unicode_inputs(ch)
            if not _send_inputs(chunk_ev):
                ok_all = False
                break
            if step_sec > 0.0:
                time.sleep(step_sec)
        if ok_all:
            if enter:
                press_key("enter")
            return
    paste_text(s)
    if enter:
        press_key("enter")


def hold_key(key: str) -> None:
    """Hold a single virtual key down via SendInput (pair with release_key!)."""
    vk = VK_CODES.get(str(key or "").strip().lower())
    if not vk:
        raise ValueError(f"unsupported key: {key}")
    if IS_WINDOWS and _send_inputs([_make_key_input(vk, key_up=False)]):
        return
    ext = 0x0001 if vk in EXTENDED_VKS else 0
    ctypes.windll.user32.keybd_event(vk, 0, ext, 0)


def release_key(key: str) -> None:
    """Release a held virtual key via SendInput."""
    vk = VK_CODES.get(str(key or "").strip().lower())
    if not vk:
        raise ValueError(f"unsupported key: {key}")
    if IS_WINDOWS and _send_inputs([_make_key_input(vk, key_up=True)]):
        return
    ext = 0x0001 if vk in EXTENDED_VKS else 0
    ctypes.windll.user32.keybd_event(vk, 0, ext | 0x0002, 0)


def drag_mouse(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    button: str = "left",
    duration_ms: int = 55,
    steps: int = 8,
) -> None:
    """Perform an atomic/smooth mouse drag from (x1, y1) to (x2, y2) via SendInput."""
    sx, sy, tx, ty = int(x1), int(y1), int(x2), int(y2)
    down, up = (_MOUSEEVENTF_RIGHTDOWN, _MOUSEEVENTF_RIGHTUP) if button == "right" else (_MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP)
    n_steps = max(2, min(int(steps or 8), 24))
    dur = max(0.0, min(float(duration_ms or 55) / 1000.0, 1.0))
    step_sleep = dur / float(n_steps) if dur > 0 else 0.0
    if IS_WINDOWS:
        abs_flags = _MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE | _MOUSEEVENTF_VIRTUALDESK
        if _send_inputs([
            _make_mouse_input(sx, sy, abs_flags, absolute=True),
            _make_mouse_input(0, 0, down),
        ]):
            try:
                for i in range(1, n_steps + 1):
                    t = i / float(n_steps)
                    nx = int(round(sx + (tx - sx) * t))
                    ny = int(round(sy + (ty - sy) * t))
                    _send_inputs([_make_mouse_input(nx, ny, abs_flags, absolute=True)])
                    if step_sleep > 0.0:
                        time.sleep(step_sleep)
            finally:
                _send_inputs([_make_mouse_input(0, 0, up)])
            return
    # Safe fallback
    user32 = ctypes.windll.user32
    user32.SetCursorPos(sx, sy)
    user32.mouse_event(down, 0, 0, 0, 0)
    try:
        for i in range(1, n_steps + 1):
            t = i / float(n_steps)
            user32.SetCursorPos(int(round(sx + (tx - sx) * t)), int(round(sy + (ty - sy) * t)))
            if step_sleep > 0.0:
                time.sleep(step_sleep)
    finally:
        user32.mouse_event(up, 0, 0, 0, 0)


def atomic_click(
    x: int,
    y: int,
    button: str = "left",
    double: bool = False,
    modifiers: list[str] | None = None,
) -> None:
    """Single-dispatch atomic move + optional modifiers + click/double-click via SendInput (<0.1ms)."""
    tx, ty = int(x), int(y)
    down, up = (_MOUSEEVENTF_RIGHTDOWN, _MOUSEEVENTF_RIGHTUP) if button == "right" else (_MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP)
    mod_vk_map = {"ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "meta": 0x5B}
    held_vks = [mod_vk_map[str(m).lower()] for m in (modifiers or []) if str(m).lower() in mod_vk_map]
    if IS_WINDOWS:
        # Pure SendInput absolute virtual-desk dispatch (verified 0px error on 1920x1080, p50=0.067ms!).
        events: list[Any] = [_make_mouse_input(tx, ty, _MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE | _MOUSEEVENTF_VIRTUALDESK, absolute=True)]
        for vk in held_vks:
            events.append(_make_key_input(vk, key_up=False))
        events.append(_make_mouse_input(0, 0, down))
        events.append(_make_mouse_input(0, 0, up))
        if double:
            events.append(_make_mouse_input(0, 0, down))
            events.append(_make_mouse_input(0, 0, up))
        for vk in reversed(held_vks):
            events.append(_make_key_input(vk, key_up=True))
        if _send_inputs(events):
            return
    # Safe fallback if SendInput is blocked (e.g. UIPI)
    user32 = ctypes.windll.user32
    user32.SetCursorPos(tx, ty)
    try:
        for vk in held_vks:
            user32.keybd_event(vk, 0, 0, 0)
        if held_vks:
            time.sleep(0.008)
        user32.mouse_event(down, 0, 0, 0, 0)
        time.sleep(0.003)
        user32.mouse_event(up, 0, 0, 0, 0)
        if double:
            time.sleep(0.014)
            user32.mouse_event(down, 0, 0, 0, 0)
            time.sleep(0.003)
            user32.mouse_event(up, 0, 0, 0, 0)
    finally:
        for vk in reversed(held_vks):
            user32.keybd_event(vk, 0, 0x0002, 0)


def click_mouse(button: str = "left") -> None:
    """Click the requested mouse button via atomic SendInput."""
    down, up = (_MOUSEEVENTF_RIGHTDOWN, _MOUSEEVENTF_RIGHTUP) if button == "right" else (_MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP)
    if IS_WINDOWS and _send_inputs([_make_mouse_input(0, 0, down), _make_mouse_input(0, 0, up)]):
        return
    user32 = ctypes.windll.user32
    user32.mouse_event(down, 0, 0, 0, 0)
    time.sleep(0.003)
    user32.mouse_event(up, 0, 0, 0, 0)


def scroll_mouse(amount: int) -> None:
    """Scroll the mouse wheel via atomic SendInput."""
    delta = int(amount) * 120
    if IS_WINDOWS and _send_inputs([_make_mouse_input(0, 0, _MOUSEEVENTF_WHEEL, mouse_data=delta)]):
        return
    ctypes.windll.user32.mouse_event(0x0800, 0, 0, delta, 0)


def press_key(key: str) -> None:
    """Press a single virtual key atomically via SendInput (Turkish-Q '/' supported)."""
    key_l = str(key or "").strip().lower()
    user32 = ctypes.windll.user32
    if key_l in {"/", "slash"} and IS_WINDOWS:
        scan = int(user32.VkKeyScanW(ord("/")))
        if scan != -1:
            vk = scan & 0xFF
            mods = (scan >> 8) & 0xFF
            seq: list[Any] = []
            if mods & 1:
                seq.append(_make_key_input(0x10, key_up=False))
            seq.append(_make_key_input(vk, key_up=False))
            seq.append(_make_key_input(vk, key_up=True))
            if mods & 1:
                seq.append(_make_key_input(0x10, key_up=True))
            if _send_inputs(seq):
                return
            if mods & 1:
                user32.keybd_event(0x10, 0, 0, 0)
            user32.keybd_event(vk, 0, 0, 0)
            time.sleep(0.004)
            user32.keybd_event(vk, 0, 0x0002, 0)
            if mods & 1:
                user32.keybd_event(0x10, 0, 0x0002, 0)
            return
    vk = VK_CODES.get(key_l)
    if not vk:
        raise ValueError(f"unsupported key: {key}")
    if vk == 0x1B:
        try:
            from skydive_overlay import mark_agent_escape

            mark_agent_escape(0.6)
        except Exception:
            pass
    if IS_WINDOWS and _send_inputs([_make_key_input(vk, key_up=False), _make_key_input(vk, key_up=True)]):
        return
    ext = 0x0001 if vk in EXTENDED_VKS else 0
    user32.keybd_event(vk, 0, ext, 0)
    time.sleep(0.004)
    user32.keybd_event(vk, 0, ext | 0x0002, 0)


def press_hotkey(keys: list[str]) -> None:
    """Press a key combination in one atomic SendInput batch (<1ms)."""
    vks = [VK_CODES[str(key).strip().lower()] for key in keys if str(key).strip().lower() in VK_CODES]
    if not vks:
        raise ValueError("no supported hotkey keys")
    if 0x1B in vks:
        try:
            from skydive_overlay import mark_agent_escape

            mark_agent_escape(0.6)
        except Exception:
            pass
    if IS_WINDOWS:
        seq = [_make_key_input(vk, key_up=False) for vk in vks] + [_make_key_input(vk, key_up=True) for vk in reversed(vks)]
        if _send_inputs(seq):
            return
    user32 = ctypes.windll.user32
    for vk in vks:
        ext = 0x0001 if vk in EXTENDED_VKS else 0
        user32.keybd_event(vk, 0, ext, 0)
        time.sleep(0.003)
    for vk in reversed(vks):
        ext = 0x0001 if vk in EXTENDED_VKS else 0
        user32.keybd_event(vk, 0, ext | 0x0002, 0)
        time.sleep(0.003)


def paste_text(text: str) -> None:
    """Paste text through the clipboard with non-blocking generation-guarded restore."""
    if not text:
        return
    global _CLIPBOARD_GEN
    with _CLIPBOARD_LOCK:
        _CLIPBOARD_GEN += 1
        my_gen = _CLIPBOARD_GEN
        previous = get_clipboard_text()
        set_clipboard_text(text)
    press_hotkey(["ctrl", "v"])
    if previous is not None:
        def _restore() -> None:
            time.sleep(0.065)
            with _CLIPBOARD_LOCK:
                if _CLIPBOARD_GEN == my_gen:
                    set_clipboard_text(previous)

        threading.Thread(target=_restore, daemon=True, name="jarwis-clip-restore").start()


def get_clipboard_text() -> str | None:
    """Return current text clipboard content when available."""
    try:
        win32clipboard.OpenClipboard()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                return str(win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT))
        finally:
            win32clipboard.CloseClipboard()
    except Exception:
        return None
    return None


def set_clipboard_text(text: str) -> None:
    """Set Unicode text clipboard content."""
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, str(text))
    finally:
        win32clipboard.CloseClipboard()


def json_from_model_text(text: str) -> dict[str, Any]:
    """Parse model JSON, tolerating fenced output."""
    cleaned = str(text or "").strip()
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fenced:
        cleaned = fenced.group(1).strip()
    try:
        payload = json.loads(cleaned)
        if isinstance(payload, dict):
            payload.setdefault("success", True)
            return payload
        return {"success": False, "answer": cleaned, "actions": [], "error": "invalid_model_json"}
    except json.JSONDecodeError:
        start = cleaned.find("{")
        if start >= 0:
            depth = 0
            in_string = False
            escaped = False
            for index in range(start, len(cleaned)):
                char = cleaned[index]
                if escaped:
                    escaped = False
                    continue
                if char == "\\":
                    escaped = True
                    continue
                if char == '"':
                    in_string = not in_string
                    continue
                if in_string:
                    continue
                if char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            payload = json.loads(cleaned[start:index + 1])
                            if isinstance(payload, dict):
                                payload.setdefault("success", True)
                                return payload
                        except json.JSONDecodeError:
                            break
        return {"success": False, "answer": cleaned, "actions": [], "error": "invalid_model_json"}


def clamp_float(value: Any, low: float, high: float) -> float:
    """Return a float constrained to a closed range."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = low
    return max(low, min(number, high))


def is_admin() -> bool:
    """Return whether the current process is elevated."""
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def record_action_log(result: dict[str, Any]) -> None:
    """Best-effort user-facing trace of Screen Pilot activity."""
    try:
        from jarwis_services import ActionLog, NotificationCenter

        status = "success" if result.get("success") and not result.get("requires_confirmation") else "skipped"
        description = str(result.get("answer") or "Screen Pilot çalıştı")[:300]
        ActionLog().add("screen_pilot", description, status, "user")
        NotificationCenter().push(description, "screen_pilot", {"executed": result.get("executed") or []})
    except Exception:
        pass


def default_screen_pilot() -> ScreenPilot:
    """Return a fresh Screen Pilot service."""
    return ScreenPilot()

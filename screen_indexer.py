"""Background pre-indexing & 3-tier hybrid screen element resolver for JARWIS.

Architecture (speed -> accuracy):
  Tier 0: Pre-indexed RAM screen map (~1-5 ms, zero network, zero capture)
  Tier 1: Live Windows UI Automation on actual foreground window (~50-140 ms)
  Tier 2: Live built-in Windows.Media.Ocr (Turkish 'tr', zero installs, ~100-280 ms)
  Tier 3: Caller Vision fallback (Gemini box_2d) — only when Tiers 0-2 miss

Also provides:
  - Perceptual change-driven post-action wait (returns the instant screen changes)
  - Foreground window rect tracking (fixes non-fullscreen / side-window clicking)
  - Anti-loop failure tracking (escalates UIA -> OCR -> Vision on repeat misses)
  - Bounded RAM usage & clean shutdown for hours-long uninterrupted operation
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

IS_WINDOWS = os.name == "nt"

_TR_TRANS = str.maketrans({
    "ç": "c", "ğ": "g", "ı": "i", "İ": "i", "ö": "o", "ş": "s", "ü": "u",
    "â": "a", "î": "i", "û": "u",
})

# Persistent PowerShell worker running built-in Windows.Media.Ocr with zero cold-start per call.
_OCR_WORKER_PS = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.StorageFile, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.Streams.IRandomAccessStream, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await-WinRT($op, [Type]$resultType) {
    $task = $asTaskGeneric.MakeGenericMethod($resultType).Invoke($null, @($op))
    $task.Wait() | Out-Null
    return $task.Result
}

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (-not $engine) {
    $lang = New-Object Windows.Globalization.Language('tr')
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
}
if (-not $engine) {
    [Console]::Out.WriteLine('{"ok":false,"error":"no_ocr_engine"}')
    [Console]::Out.Flush()
    exit 1
}

[Console]::Out.WriteLine('{"ok":true,"ready":true}')
[Console]::Out.Flush()

while ($null -ne ($line = [Console]::In.ReadLine())) {
    $path = $line.Trim()
    if (-not $path -or $path -eq '__QUIT__') { break }
    try {
        $file = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
        $stream = Await-WinRT ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bmp = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $ocr = Await-WinRT ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
        $items = New-Object System.Collections.Generic.List[object]
        foreach ($ln in $ocr.Lines) {
            $lt = [string]$ln.Text
            if (-not $lt) { continue }
            $minX = 999999.0; $minY = 999999.0; $maxX = 0.0; $maxY = 0.0
            foreach ($w in $ln.Words) {
                $r = $w.BoundingRect
                if ($r.X -lt $minX) { $minX = $r.X }
                if ($r.Y -lt $minY) { $minY = $r.Y }
                if (($r.X + $r.Width) -gt $maxX) { $maxX = $r.X + $r.Width }
                if (($r.Y + $r.Height) -gt $maxY) { $maxY = $r.Y + $r.Height }
            }
            if ($maxX -gt $minX -and $maxY -gt $minY) {
                $items.Add(@{ text = $lt; x1 = [int]$minX; y1 = [int]$minY; x2 = [int]$maxX; y2 = [int]$maxY })
            }
        }
        $stream.Dispose()
        $bmp.Dispose()
        $json = @{ ok = $true; items = $items } | ConvertTo-Json -Compress -Depth 4
        [Console]::Out.WriteLine($json)
        [Console]::Out.Flush()
    } catch {
        try { if ($stream) { $stream.Dispose() } } catch {}
        try { if ($bmp) { $bmp.Dispose() } } catch {}
        $err = ($_.Exception.Message -replace '"', "'")
        [Console]::Out.WriteLine('{"ok":false,"error":"' + $err + '"}')
        [Console]::Out.Flush()
    }
}
"""


def _norm(text: str) -> str:
    lowered = unicodedata.normalize("NFKC", text or "").lower().translate(_TR_TRANS)
    lowered = re.sub(r"\s+", " ", lowered).strip()
    return lowered


def _virtual_screen_bbox() -> tuple[int, int, int, int]:
    if not IS_WINDOWS:
        return (0, 0, 1920, 1080)
    import ctypes

    u = ctypes.windll.user32
    left = int(u.GetSystemMetrics(76))
    top = int(u.GetSystemMetrics(77))
    w = max(1, int(u.GetSystemMetrics(78)))
    h = max(1, int(u.GetSystemMetrics(79)))
    return (left, top, left + w, top + h)


def get_foreground_window_info() -> dict[str, Any]:
    """Return active non-JARWIS foreground window rect & title."""
    if not IS_WINDOWS:
        return {"hwnd": 0, "title": "", "rect": (0, 0, 1920, 1080), "is_fullscreen": True}
    try:
        import win32gui

        current_pid = os.getpid()
        vs_l, vs_t, vs_r, vs_b = _virtual_screen_bbox()
        vs_w = max(1, vs_r - vs_l)
        vs_h = max(1, vs_b - vs_t)

        def _check(hwnd: int) -> dict[str, Any] | None:
            if not hwnd or not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
                return None
            title = str(win32gui.GetWindowText(hwnd) or "").strip()
            if not title:
                return None
            _, pid = win32gui.GetWindowThreadProcessId(hwnd)
            if pid == current_pid:
                return None
            rect = win32gui.GetWindowRect(hwnd)
            rw, rh = rect[2] - rect[0], rect[3] - rect[1]
            if rw < 100 or rh < 80:
                return None
            is_fs = rw >= vs_w * 0.94 and rh >= vs_h * 0.92
            return {"hwnd": int(hwnd), "title": title, "rect": tuple(int(v) for v in rect), "is_fullscreen": is_fs}

        fg = _check(int(win32gui.GetForegroundWindow() or 0))
        if fg is not None:
            return fg
        # Fallback: first visible non-JARWIS window
        found: list[dict[str, Any]] = []

        def _enum(hwnd: int, _extra: Any) -> bool:
            info = _check(int(hwnd))
            if info is not None:
                found.append(info)
                return False
            return True

        win32gui.EnumWindows(_enum, None)
        if found:
            return found[0]
    except Exception:
        pass
    return {"hwnd": 0, "title": "", "rect": _virtual_screen_bbox(), "is_fullscreen": True}


class WindowsOCRClient:
    """Reusable background Windows.Media.Ocr worker (zero external pip installs)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._script_path = Path(tempfile.gettempdir()) / "jarwis_ocr_worker.ps1"
        self._ready = False
        self._failed_until = 0.0

    def _ensure_started(self) -> bool:
        if not IS_WINDOWS:
            return False
        if time.monotonic() < self._failed_until:
            return False
        if self._proc is not None and self._proc.poll() is None and self._ready:
            return True
        try:
            self._script_path.write_text(_OCR_WORKER_PS, encoding="utf-8")
            self._proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self._script_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=0x08000000,  # CREATE_NO_WINDOW
            )
            assert self._proc.stdout is not None
            line = self._proc.stdout.readline()
            data = json.loads(line) if line.strip() else {}
            if data.get("ok"):
                self._ready = True
                return True
        except Exception:
            pass
        self._ready = False
        self._failed_until = time.monotonic() + 30.0
        self.close()
        return False

    def recognize_image_file(self, image_path: Path) -> list[dict[str, Any]]:
        with self._lock:
            if not self._ensure_started():
                return []
            try:
                assert self._proc is not None and self._proc.stdin is not None and self._proc.stdout is not None
                self._proc.stdin.write(str(image_path.resolve()) + "\n")
                self._proc.stdin.flush()
                line = self._proc.stdout.readline()
                if not line.strip():
                    self.close()
                    return []
                data = json.loads(line)
                if data.get("ok") and isinstance(data.get("items"), list):
                    return data["items"]
            except Exception:
                self.close()
        return []

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        self._ready = False
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.write("__QUIT__\n")
                    proc.stdin.flush()
            except Exception:
                pass
            try:
                proc.terminate()
            except Exception:
                pass


@dataclass
class IndexedElement:
    text: str
    norm: str
    x_norm: float
    y_norm: float
    bounds: tuple[int, int, int, int]
    source: str  # "uia" or "ocr"
    control_type: str = ""
    window_hwnd: int = 0


@dataclass
class ScreenMapSnapshot:
    elements: list[IndexedElement] = field(default_factory=list)
    exact_map: dict[str, IndexedElement] = field(default_factory=dict)
    fg_window: dict[str, Any] = field(default_factory=dict)
    screen_bbox: tuple[int, int, int, int] = (0, 0, 1920, 1080)
    indexed_at: float = 0.0
    index_ms: float = 0.0
    uia_count: int = 0
    ocr_count: int = 0


class ScreenIndexer:
    """Continuously pre-indexes visible screen controls (UIA + local Windows OCR)."""

    def __init__(self, poll_sec: float = 0.55) -> None:
        self._poll_sec = max(0.25, float(poll_sec))
        self._ocr = WindowsOCRClient()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._snapshot = ScreenMapSnapshot()
        self._last_thumb: Any = None
        self._last_hwnd = 0
        self._last_rect: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._fail_counts: dict[str, int] = {}
        self._tmp_imgs = (
            Path(tempfile.gettempdir()) / "jarwis_ocr_frame_0.jpg",
            Path(tempfile.gettempdir()) / "jarwis_ocr_frame_1.jpg",
        )
        self._tmp_idx = 0
        self._index_runs = 0
        self._cache_hits = 0

    def start(self) -> None:
        if not IS_WINDOWS:
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        # Pre-warm persistent Windows.Media.Ocr PowerShell worker immediately so first OCR hit is ~95ms.
        threading.Thread(target=self._ocr._ensure_started, name="jarwis-ocr-prewarm", daemon=True).start()
        self._thread = threading.Thread(target=self._loop, name="jarwis-screen-indexer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self._ocr.close()

    def trigger_reindex(self) -> None:
        """Immediately wake background indexer (e.g., right after a click or app launch)."""
        self._last_thumb = None
        self._wake.set()

    def record_failure(self, target_text: str) -> int:
        key = f"{self._snapshot.fg_window.get('hwnd', 0)}:{_norm(target_text)}"
        count = self._fail_counts.get(key, 0) + 1
        if len(self._fail_counts) > 128:
            self._fail_counts.clear()
        self._fail_counts[key] = count
        return count

    def clear_failure(self, target_text: str) -> None:
        key = f"{self._snapshot.fg_window.get('hwnd', 0)}:{_norm(target_text)}"
        self._fail_counts.pop(key, None)

    def should_skip_local_for_target(self, target_text: str) -> bool:
        """Anti-loop escalation: if local match failed twice in the same window, jump to Vision."""
        key = f"{self._snapshot.fg_window.get('hwnd', 0)}:{_norm(target_text)}"
        return self._fail_counts.get(key, 0) >= 2

    def stats(self) -> dict[str, Any]:
        with self._lock:
            snap = self._snapshot
        age_ms = (time.monotonic() - snap.indexed_at) * 1000.0 if snap.indexed_at else -1.0
        return {
            "running": bool(self._thread and self._thread.is_alive()),
            "index_runs": self._index_runs,
            "cache_hits": self._cache_hits,
            "age_ms": round(age_ms, 1),
            "last_index_ms": round(snap.index_ms, 1),
            "uia_count": snap.uia_count,
            "ocr_count": snap.ocr_count,
            "total_elements": len(snap.elements),
            "fg_window": snap.fg_window,
            "ocr_ready": self._ocr._ready,
        }

    def resolve_target(
        self,
        target_text: str,
        approx_x: float | None = None,
        approx_y: float | None = None,
        max_age_sec: float = 3.5,
    ) -> dict[str, Any] | None:
        """Tier 0 lookup against the pre-indexed RAM map (returns in ~1-5 ms)."""
        needle = _norm(target_text)
        if not needle:
            return None
        with self._lock:
            snap = self._snapshot
        if not snap.elements or (time.monotonic() - snap.indexed_at) > max_age_sec:
            return None
        # Verify foreground window hasn't changed dramatically since index
        fg_now = get_foreground_window_info()
        if fg_now.get("hwnd") and snap.fg_window.get("hwnd") and fg_now["hwnd"] != snap.fg_window["hwnd"]:
            return None

        # O(1) exact match fast-path (~0.01ms) when no tie-breaking approx coords are needed
        if approx_x is None and approx_y is None and needle in snap.exact_map:
            el = snap.exact_map[needle]
            self._cache_hits += 1
            return {
                "point": (el.x_norm, el.y_norm),
                "bounds": list(el.bounds),
                "text": el.text,
                "method": f"preindex_{el.source}",
                "score": 1.04 if el.source == "uia" else 1.0,
                "window": snap.fg_window.get("title", ""),
            }

        best_score = 0.0
        best_el: IndexedElement | None = None
        for el in snap.elements:
            score = 0.0
            if el.norm == needle:
                score = 1.0
            elif needle in el.norm:
                ratio = len(needle) / max(1, len(el.norm))
                score = 0.80 + 0.14 * ratio
            elif el.norm in needle and len(el.norm) >= 4:
                score = 0.72
            else:
                continue
            # Slight preference for UIA precision over OCR when scores tie
            if el.source == "uia":
                score += 0.04
            # Tie-breaker using model's approximate normalized coordinates
            if approx_x is not None and approx_y is not None:
                try:
                    dx = el.x_norm - float(approx_x)
                    dy = el.y_norm - float(approx_y)
                    dist = (dx * dx + dy * dy) ** 0.5
                    score -= min(0.18, dist * 0.25)
                except (TypeError, ValueError):
                    pass
            if score > best_score:
                best_score = score
                best_el = el

        if best_el is None or best_score < 0.58:
            return None
        self._cache_hits += 1
        return {
            "point": (best_el.x_norm, best_el.y_norm),
            "bounds": list(best_el.bounds),
            "text": best_el.text,
            "method": f"preindex_{best_el.source}",
            "score": round(best_score, 3),
            "window": snap.fg_window.get("title", ""),
        }

    def scan_ocr_region_live(
        self,
        target_text: str,
        approx_x: float | None = None,
        approx_y: float | None = None,
    ) -> dict[str, Any] | None:
        """Tier 2 live OCR scan on the active foreground window (accurate on non-fullscreen apps)."""
        if not IS_WINDOWS:
            return None
        needle = _norm(target_text)
        if not needle:
            return None
        fg = get_foreground_window_info()
        items = self._capture_and_ocr(fg)
        if not items:
            return None

        best_score = 0.0
        best_el: IndexedElement | None = None
        for el in items:
            score = 0.0
            if el.norm == needle:
                score = 1.0
            elif needle in el.norm:
                score = 0.80 + 0.14 * (len(needle) / max(1, len(el.norm)))
            elif el.norm in needle and len(el.norm) >= 4:
                score = 0.72
            else:
                continue
            if approx_x is not None and approx_y is not None:
                try:
                    dx = el.x_norm - float(approx_x)
                    dy = el.y_norm - float(approx_y)
                    score -= min(0.18, ((dx * dx + dy * dy) ** 0.5) * 0.25)
                except (TypeError, ValueError):
                    pass
            if score > best_score:
                best_score = score
                best_el = el
        if best_el is None or best_score < 0.58:
            return None
        return {
            "point": (best_el.x_norm, best_el.y_norm),
            "bounds": list(best_el.bounds),
            "text": best_el.text,
            "method": "ocr_live",
            "score": round(best_score, 3),
            "window": fg.get("title", ""),
        }

    def capture_thumb(self) -> Any:
        """Grab a fast 64x36 grayscale thumbnail via Win32 GDI BitBlt (~11ms)."""
        if not IS_WINDOWS:
            return None
        try:
            import cv2
            from screen_pilot import _gdi_grab_bgr

            s_l, s_t, s_r, s_b = _virtual_screen_bbox()
            bgr = _gdi_grab_bgr(s_l, s_t, s_r - s_l, s_b - s_t)
            if bgr is not None:
                small = cv2.resize(bgr, (64, 36), interpolation=cv2.INTER_NEAREST)
                return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        except Exception:
            pass
        try:
            import cv2
            import numpy as np
            from PIL import ImageGrab

            img = ImageGrab.grab(all_screens=True)
            arr = np.asarray(img)
            small = cv2.resize(arr, (64, 36), interpolation=cv2.INTER_NEAREST)
            return cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
        except Exception:
            return None

    def wait_for_screen_change(self, prev_thumb: Any, max_wait_sec: float = 0.35, threshold: float = 1.6) -> bool:
        """Return immediately once the screen changes visually (15ms polling via BitBlt)."""
        if prev_thumb is None or not IS_WINDOWS:
            time.sleep(min(0.03, max_wait_sec))
            return True
        try:
            import numpy as np
        except Exception:
            time.sleep(min(0.03, max_wait_sec))
            return True
        prev_i16 = prev_thumb.astype(np.int16)
        deadline = time.monotonic() + max(0.04, float(max_wait_sec))
        while time.monotonic() < deadline:
            cur = self.capture_thumb()
            if cur is not None and cur.shape == prev_thumb.shape:
                mad = float(np.mean(np.abs(cur.astype(np.int16) - prev_i16)))
                if mad >= threshold:
                    self.trigger_reindex()
                    return True
            time.sleep(0.015)
        self.trigger_reindex()
        return False

    def _collect_uia_elements(self, fg: dict[str, Any], bbox: tuple[int, int, int, int]) -> list[IndexedElement]:
        if not fg.get("hwnd"):
            return []
        elements: list[IndexedElement] = []
        s_l, s_t, s_r, s_b = bbox
        s_w = max(1.0, float(s_r - s_l))
        s_h = max(1.0, float(s_b - s_t))
        supported = {
            "Button", "Edit", "ComboBox", "CheckBox", "RadioButton",
            "ListItem", "MenuItem", "TabItem", "Hyperlink", "TreeItem", "DataItem", "Text",
        }
        deadline = time.monotonic() + 0.16
        try:
            import pythoncom
            from pywinauto import Desktop

            pythoncom.CoInitialize()
            try:
                root = Desktop(backend="uia").window(handle=int(fg["hwnd"])).wrapper_object()
                for idx, wrapper in enumerate(root.descendants()):
                    if idx >= 220 or time.monotonic() >= deadline:
                        break
                    try:
                        info = wrapper.element_info
                        ctype = str(info.control_type or "")
                        if ctype not in supported:
                            continue
                        name = str(info.name or "").strip()
                        if not name or len(name) > 120:
                            continue
                        rect = info.rectangle
                        w = int(rect.right - rect.left)
                        h = int(rect.bottom - rect.top)
                        if w < 6 or h < 6:
                            continue
                        cx = (rect.left + rect.right) * 0.5
                        cy = (rect.top + rect.bottom) * 0.5
                        x_norm = max(0.0, min(1.0, (cx - s_l) / s_w))
                        y_norm = max(0.0, min(1.0, (cy - s_t) / s_h))
                        elements.append(
                            IndexedElement(
                                text=name,
                                norm=_norm(name),
                                x_norm=x_norm,
                                y_norm=y_norm,
                                bounds=(int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)),
                                source="uia",
                                control_type=ctype,
                                window_hwnd=int(fg["hwnd"]),
                            )
                        )
                    except Exception:
                        continue
            finally:
                pythoncom.CoUninitialize()
        except Exception:
            pass
        return elements

    def _capture_and_ocr(self, fg: dict[str, Any]) -> list[IndexedElement]:
        """Crop the actual foreground window (not full desktop!) for crisp fast local OCR."""
        if not IS_WINDOWS:
            return []
        bbox = _virtual_screen_bbox()
        s_l, s_t, s_r, s_b = bbox
        s_w = max(1.0, float(s_r - s_l))
        s_h = max(1.0, float(s_b - s_t))
        rect = fg.get("rect") or bbox
        rx1 = max(s_l, int(rect[0]))
        ry1 = max(s_t, int(rect[1]))
        rx2 = min(s_r, int(rect[2]))
        ry2 = min(s_b, int(rect[3]))
        if (rx2 - rx1) < 80 or (ry2 - ry1) < 60:
            rx1, ry1, rx2, ry2 = s_l, s_t, s_r, s_b
        img_path = self._tmp_imgs[self._tmp_idx % 2]
        self._tmp_idx += 1
        saved = False
        try:
            import cv2
            from screen_pilot import _gdi_grab_bgr

            bgr = _gdi_grab_bgr(rx1, ry1, rx2 - rx1, ry2 - ry1)
            if bgr is not None:
                saved = bool(cv2.imwrite(str(img_path), bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 74]))
        except Exception:
            saved = False
        if not saved:
            try:
                from PIL import ImageGrab

                img = ImageGrab.grab(bbox=(rx1, ry1, rx2, ry2), all_screens=True)
                img.convert("RGB").save(img_path, format="JPEG", quality=74)
            except Exception:
                return []
        raw_items = self._ocr.recognize_image_file(img_path)
        results: list[IndexedElement] = []
        for item in raw_items:
            text = str(item.get("text") or "").strip()
            norm = _norm(text)
            if not norm:
                continue
            bx1 = rx1 + int(item.get("x1") or 0)
            by1 = ry1 + int(item.get("y1") or 0)
            bx2 = rx1 + int(item.get("x2") or 0)
            by2 = ry1 + int(item.get("y2") or 0)
            cx = (bx1 + bx2) * 0.5
            cy = (by1 + by2) * 0.5
            results.append(
                IndexedElement(
                    text=text,
                    norm=norm,
                    x_norm=max(0.0, min(1.0, (cx - s_l) / s_w)),
                    y_norm=max(0.0, min(1.0, (cy - s_t) / s_h)),
                    bounds=(bx1, by1, bx2, by2),
                    source="ocr",
                    window_hwnd=int(fg.get("hwnd") or 0),
                )
            )
        return results

    def index_once(self) -> ScreenMapSnapshot:
        """Build a fresh hybrid UIA + OCR snapshot of the active foreground window."""
        t0 = time.monotonic()
        bbox = _virtual_screen_bbox()
        fg = get_foreground_window_info()
        uia_items = self._collect_uia_elements(fg, bbox)
        ocr_items = self._capture_and_ocr(fg)
        merged = uia_items + ocr_items
        exact_map: dict[str, IndexedElement] = {}
        # UIA entries inserted first so exact matches prefer UIA precision over OCR
        for el in merged:
            if el.norm and el.norm not in exact_map:
                exact_map[el.norm] = el
        snap = ScreenMapSnapshot(
            elements=merged,
            exact_map=exact_map,
            fg_window=fg,
            screen_bbox=bbox,
            indexed_at=time.monotonic(),
            index_ms=(time.monotonic() - t0) * 1000.0,
            uia_count=len(uia_items),
            ocr_count=len(ocr_items),
        )
        with self._lock:
            self._snapshot = snap
            self._index_runs += 1
        return snap

    def _loop(self) -> None:
        import gc
        try:
            import numpy as np
        except Exception:
            np = None  # type: ignore[assignment]

        last_gc = time.monotonic()
        while not self._stop.is_set():
            try:
                fg = get_foreground_window_info()
                hwnd = int(fg.get("hwnd") or 0)
                rect = tuple(fg.get("rect") or (0, 0, 0, 0))
                thumb = self.capture_thumb()
                changed = (hwnd != self._last_hwnd) or (rect != self._last_rect)
                if not changed and thumb is not None and self._last_thumb is not None and np is not None:
                    if thumb.shape == self._last_thumb.shape:
                        mad = float(np.mean(np.abs(thumb.astype(np.int16) - self._last_thumb.astype(np.int16))))
                        changed = mad >= 1.8
                elif self._last_thumb is None:
                    changed = True

                if changed:
                    self._last_hwnd = hwnd
                    self._last_rect = rect
                    self._last_thumb = thumb
                    self.index_once()

                # Periodic gentle GC for hours-long uninterrupted runs
                if time.monotonic() - last_gc > 300.0:
                    last_gc = time.monotonic()
                    gc.collect()
            except Exception:
                pass
            self._wake.wait(self._poll_sec)
            self._wake.clear()


_GLOBAL_INDEXER: ScreenIndexer | None = None
_GLOBAL_LOCK = threading.Lock()


def get_screen_indexer() -> ScreenIndexer:
    global _GLOBAL_INDEXER
    with _GLOBAL_LOCK:
        if _GLOBAL_INDEXER is None:
            _GLOBAL_INDEXER = ScreenIndexer(poll_sec=0.25)
            _GLOBAL_INDEXER.start()
        return _GLOBAL_INDEXER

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

import base64
import json
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

IS_WINDOWS = os.name == "nt"
_CACHE_FILE = Path(__file__).resolve().parent / "data" / "window_coord_cache.json"
_DIGIT_RX = re.compile(r"\d+")
_NUM_NORM_RX = re.compile(r"\d+")
_PROC_NAME_CACHE: dict[int, tuple[float, str]] = {}
# Apps where Windows UIA is either slow/blocking on huge DOM trees (browsers/Electron)
# or exposes almost zero useful text nodes (Packet Tracer canvas). Skip Tier 1 UIA -> jump to ~29ms ROI OCR!
_SKIP_UIA_EXES = frozenset({
    "chrome.exe", "opera.exe", "msedge.exe", "brave.exe", "firefox.exe",
    "discord.exe", "code.exe", "whatsapp.exe", "whatsapp.root.exe",
    "packettracer.exe", "steamwebhelper.exe", "spotify.exe", "telegram.exe",
})

_DESKTOP_CLASSES = frozenset({"Progman", "WorkerW"})

# Turkish <-> English UI / Desktop icon synonym groups (normalized via _norm)
_TARGET_SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("cop kutusu", "geri donusum kutusu", "recycle bin", "trash"),
    ("bu bilgisayar", "bilgisayarim", "this pc", "my computer"),
    ("denetim masasi", "control panel"),
    ("ag", "network"),
    ("ayarlar", "settings"),
    ("indirilenler", "downloads"),
    ("belgeler", "documents"),
    ("masaustu", "desktop"),
)

_SYNONYM_LOOKUP: dict[str, tuple[str, ...]] = {}
for _grp in _TARGET_SYNONYM_GROUPS:
    for _term in _grp:
        _SYNONYM_LOOKUP[_term] = _grp

# Words that indicate the user actually wants to click empty canvas/relative area (NOT an icon/button by name)
_BLANK_AREA_WORDS = (
    "bos alan", "bos yer", "bos kisim", "bosluk", "bos ekran", "tuval", "canvas",
    "arka plan", "masa ustu bos", "ortasina", "buraya", "suraya", "su nokta", "koordinat",
)

# Common Turkish verbs/stopwords that must never be picked as an element target
_STOP_TARGETS = frozenset({
    "tikla", "tiklar", "bas", "ac", "sec", "sag", "sol", "cift", "bir", "bu", "su", "o",
    "ekran", "ekranda", "ekrandan", "ekranin", "masaustu", "masaustunde", "masaustunden",
    "uygulama", "program", "ikon", "simge", "buton", "dugme", "lutfen", "kanka", "jarwis",
    "jarvis", "bana", "benim", "icin", "hemen", "simdi", "ustune", "altina", "sagina", "soluna",
    "yer", "yere", "alan", "alana", "ara", "yaz", "sil", "kapat", "kapa", "acik", "tara",
})

_CLICK_TARGET_RX = re.compile(
    r"(?:(?:ekrandan|ekranda|masaustunden|masaustunde|soldan|sagdan|ustten|alttan)\s+)?"
    r"([a-z0-9çğıöşüİ\s'\-]{2,48}?)"
    r"\s*(?:simgesine|ikonuna|butonuna|dugmesine|uzerine|ustune)?\s*"
    r"\b(?:sag\s+tikla(?:yabilir\s+misin)?|cift\s+tikla(?:yabilir\s+misin)?|tikla(?:yabilir\s+misin)?|bas(?:abilir\s+misin)?|sec(?:ebilir\s+misin)?)\b",
    re.IGNORECASE,
)


_APOSTROPHE_SUFFIX_RX = re.compile(
    r"^(.{2,}?)['’`](?:y?[aeiuo]|s[iu]|l[ae]|d[ae]n?|t[ae]n?|n[aeiuo]|n[iu]n|[iu]?m(?:[iu]z[iu]?)?|[iu]?n)$"
)
_COMPACT_ALNUM_RX = re.compile(r"[^a-z0-9]+")


def _compact_alnum(text: str) -> str:
    return _COMPACT_ALNUM_RX.sub("", text or "")


def expand_target_aliases(target_text: str) -> list[str]:
    """Return normalized target text plus apostrophe-stripped and Turkish/English UI synonyms."""
    n = _norm(target_text)
    if not n:
        return []
    aliases: list[str] = [n]
    m_ap = _APOSTROPHE_SUFFIX_RX.match(n)
    if m_ap:
        stem = m_ap.group(1).strip()
        if stem and stem not in aliases:
            aliases.append(stem)
    for seed in list(aliases):
        if seed in _SYNONYM_LOOKUP:
            for alt in _SYNONYM_LOOKUP[seed]:
                if alt not in aliases:
                    aliases.append(alt)
        else:
            for term, grp in _SYNONYM_LOOKUP.items():
                if len(term) >= 4 and (term in seed or (len(seed) >= 4 and seed in term)):
                    for alt in grp:
                        if alt not in aliases:
                            aliases.append(alt)
                    break
    return aliases


def _strip_tr_case_suffix(phrase: str) -> str:
    """Strip common Turkish apostrophe/attached dative-accusative suffixes from icon/app names."""
    s = re.sub(r"\s+", " ", str(phrase or "")).strip()
    if not s:
        return ""
    # Strip apostrophe suffix: "League of Legends'a" -> "League of Legends"
    s = re.sub(r"['’`](?:y?[aeiıuüoö]|n[aeiıuü]|d[ae]n|t[ae]n|d[ae]|t[ae]|l[ae]|in|ın|un|ün|nin|nın|nun|nün)$", "", s, flags=re.IGNORECASE).strip()
    # Handle attached known desktop synonym roots like "cop kutusuna" -> "cop kutusu"
    n = _norm(s)
    for stem, canonical in (
        ("cop kutusu", "Çöp Kutusu"),
        ("geri donusum kutusu", "Geri Dönüşüm Kutusu"),
        ("geri donusum", "Geri Dönüşüm Kutusu"),
        ("recycle bin", "Recycle Bin"),
        ("bu bilgisayar", "Bu bilgisayar"),
        ("bilgisayarim", "Bilgisayarım"),
        ("denetim masasi", "Denetim Masası"),
        ("indirilenler", "İndirilenler"),
    ):
        if stem in n:
            return canonical
    # Strip attached Turkish dative/accusative endings on last word if safe
    parts = s.split()
    if parts:
        last = parts[-1]
        if len(last) >= 5 and re.search(r"(?:suna|süne|sına|sine|y[ae]|n[ae])$", last, re.IGNORECASE):
            # Keep words ending naturally like "chrome" or "opera" untouched
            if not re.search(r"(?:e|a)$", last[:-1]):
                cand = re.sub(r"(?:una|üne|ına|ine|na|ne|ya|ye)$", "", last, flags=re.IGNORECASE)
                if len(cand) >= 3:
                    parts[-1] = cand
                    s = " ".join(parts)
    return s.strip()


def is_blank_canvas_request(text: str) -> bool:
    """Return True when user explicitly asked to click an empty area / canvas."""
    n = _norm(text)
    if not n:
        return False
    return any(w in n for w in _BLANK_AREA_WORDS)


def is_desktop_window(fg: dict[str, Any]) -> bool:
    """Return True when the active window is the Windows desktop icon layer."""
    if not fg:
        return True
    if fg.get("is_desktop"):
        return True
    if str(fg.get("class") or "") in _DESKTOP_CLASSES:
        return True
    return int(fg.get("hwnd") or 0) == 0


def is_browser_or_canvas_window(fg: dict[str, Any]) -> bool:
    """Return True when Tier 1 UIA should be skipped in favor of fast ROI Windows OCR."""
    if is_desktop_window(fg):
        return True
    hwnd = int(fg.get("hwnd") or 0)
    if not hwnd:
        return False
    return _get_process_basename(hwnd) in _SKIP_UIA_EXES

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


def _fuzzy_match_score(needle: str, candidate: str) -> float:
    """Digit-safe Turkish fuzzy text match score (0.0..1.0).

    Compares both spaced and spaceless compact forms so 'TheHunterCallOfTheWild'
    matches 'TheHunter Call of the Wild' and OCR-merged labels still resolve.
    Never lets 'ipv4 address' match 'ipv6 address' when digits disagree.
    """
    if not needle or not candidate:
        return 0.0
    if candidate == needle:
        return 1.0
    n_cmp = _compact_alnum(needle)
    c_cmp = _compact_alnum(candidate)
    if len(n_cmp) >= 3 and n_cmp == c_cmp:
        return 0.99
    n_digits = _DIGIT_RX.findall(needle)
    c_digits = _DIGIT_RX.findall(candidate)
    if n_digits and c_digits and n_digits != c_digits:
        if not re.search(rf"(?<![0-9]){re.escape(needle)}(?![0-9])", candidate):
            return 0.0
    if needle in candidate:
        return 0.82 + 0.14 * (len(needle) / max(1, len(candidate)))
    if len(n_cmp) >= 5 and n_cmp in c_cmp:
        return 0.81 + 0.14 * (len(n_cmp) / max(1, len(c_cmp)))
    if candidate in needle and len(candidate) >= 4:
        return 0.74
    if len(c_cmp) >= 5 and c_cmp in n_cmp:
        return 0.72
    if n_digits and c_digits and n_digits != c_digits:
        return 0.0
    if len(needle) < 4 or len(candidate) < 4:
        return 0.0
    # Avoid matching very different lengths
    ratio_len = min(len(needle), len(candidate)) / float(max(len(needle), len(candidate)))
    if ratio_len >= 0.62:
        sim = SequenceMatcher(None, needle, candidate).ratio()
        if sim >= 0.78:
            # Guard against single-digit substitution even when missing in one string (e.g. "ipv4" vs "ipv6")
            if n_digits and not c_digits:
                return sim * 0.72
            return sim * 0.90
    if len(n_cmp) >= 4 and len(c_cmp) >= 4:
        ratio_cmp = min(len(n_cmp), len(c_cmp)) / float(max(len(n_cmp), len(c_cmp)))
        if ratio_cmp >= 0.62:
            sim_cmp = SequenceMatcher(None, n_cmp, c_cmp).ratio()
            if sim_cmp >= 0.78:
                if n_digits and not c_digits:
                    return sim_cmp * 0.72
                return sim_cmp * 0.89
    return 0.0


def _get_process_basename(hwnd: int) -> str:
    """Fast cached lookup of window executable basename (e.g. 'packettracer.exe')."""
    if not IS_WINDOWS or not hwnd:
        return ""
    now = time.monotonic()
    cached = _PROC_NAME_CACHE.get(int(hwnd))
    if cached is not None and (now - cached[0]) < 15.0:
        return cached[1]
    name = ""
    try:
        import ctypes
        import win32process

        _, pid = win32process.GetWindowThreadProcessId(int(hwnd))
        if pid:
            k32 = ctypes.windll.kernel32
            hproc = k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
            if hproc:
                try:
                    buf = ctypes.create_unicode_buffer(512)
                    size = ctypes.c_uint32(512)
                    if k32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                        name = os.path.basename(buf.value).lower()
                finally:
                    k32.CloseHandle(hproc)
    except Exception:
        name = ""
    if len(_PROC_NAME_CACHE) > 256:
        _PROC_NAME_CACHE.clear()
    _PROC_NAME_CACHE[int(hwnd)] = (now, name)
    return name


def make_window_app_key(fg: dict[str, Any]) -> str:
    """Build a stable layout key shared across twin dialogs (e.g., PC0, PC1, PC2 -> 'packettracer.exe|pc#')."""
    hwnd = int(fg.get("hwnd") or 0)
    exe = _get_process_basename(hwnd)
    title_norm = _norm(str(fg.get("title") or ""))
    # Replace dynamic trailing/standalone digits so Packet Tracer PC0/PC1/PC2 share one layout key.
    title_pat = _NUM_NORM_RX.sub("#", title_norm)[:64]
    return f"{exe}|{title_pat}" if exe else title_pat


class WindowRelativeCache:
    """Persistent window-relative coordinate cache with 16x16 patch verification (<2ms hits)."""

    def __init__(self, cache_path: Path = _CACHE_FILE, max_entries: int = 400) -> None:
        self._path = cache_path
        self._max_entries = max_entries
        self._lock = threading.Lock()
        self._entries: dict[str, dict[str, Any]] = {}
        self._dirty = False
        self._last_save = 0.0
        self._load()

    def _make_key(self, app_key: str, target_text: str, relation: str = "center") -> str:
        rel = _norm(relation or "center") or "center"
        return f"{app_key}||{_norm(target_text)}||{rel}"

    def _load(self) -> None:
        try:
            if self._path.exists():
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._entries = raw
        except Exception:
            self._entries = {}

    def _save_if_dirty(self, force: bool = False) -> None:
        if not self._dirty:
            return
        now = time.monotonic()
        if not force and (now - self._last_save) < 2.0:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            with self._lock:
                if len(self._entries) > self._max_entries:
                    items = sorted(self._entries.items(), key=lambda kv: float(kv[1].get("ts") or 0.0))
                    self._entries = dict(items[-self._max_entries:])
                payload = json.dumps(self._entries, ensure_ascii=False)
                self._dirty = False
                self._last_save = now
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, self._path)
        except Exception:
            pass

    def lookup(
        self,
        fg: dict[str, Any],
        target_text: str,
        relation: str = "center",
        bbox: tuple[int, int, int, int] | None = None,
    ) -> dict[str, Any] | None:
        if not IS_WINDOWS or not target_text or not fg.get("hwnd"):
            return None
        if bool(fg.get("is_desktop")) or str(fg.get("class") or "") in _DESKTOP_CLASSES:
            return None
        app_key = make_window_app_key(fg)
        if not app_key or app_key == "|":
            return None
        key = self._make_key(app_key, target_text, relation)
        with self._lock:
            entry = self._entries.get(key)
            if not isinstance(entry, dict):
                return None
            entry = dict(entry)
        rect = fg.get("rect")
        if not isinstance(rect, (list, tuple)) or len(rect) != 4:
            return None
        wl, wt, wr, wb = (float(v) for v in rect)
        ww, wh = max(1.0, wr - wl), max(1.0, wb - wt)
        saved_ar = float(entry.get("ar") or 0.0)
        cur_ar = ww / wh
        if saved_ar > 0.0 and abs(cur_ar - saved_ar) / saved_ar > 0.16:
            return None
        rx = float(entry.get("rx") or 0.0)
        ry = float(entry.get("ry") or 0.0)
        if not (0.0 <= rx <= 1.0 and 0.0 <= ry <= 1.0):
            return None
        px = wl + rx * ww
        py = wt + ry * wh

        # Verify tiny 16x16 grayscale patch around anchor (<0.4ms) to avoid wrong-tab clicks!
        patch_b64 = str(entry.get("patch") or "")
        if patch_b64:
            try:
                import numpy as np
                from screen_pilot import _gdi_grab_patch_gray16

                saved_patch = np.frombuffer(base64.b64decode(patch_b64), dtype=np.uint8)
                if saved_patch.size == 256 and float(np.std(saved_patch)) < 5.0:
                    return None
                cur_patch = _gdi_grab_patch_gray16(int(round(px)), int(round(py)))
                if saved_patch.size == 256 and cur_patch is not None and cur_patch.size == 256:
                    mad = float(np.mean(np.abs(cur_patch.reshape(-1).astype(np.int16) - saved_patch.astype(np.int16))))
                    if mad >= 16.5:
                        return None
            except Exception:
                return None

        s_l, s_t, s_r, s_b = bbox or _virtual_screen_bbox()
        s_w, s_h = max(1.0, float(s_r - s_l)), max(1.0, float(s_b - s_t))
        x_norm = max(0.0, min(1.0, (px - s_l) / s_w))
        y_norm = max(0.0, min(1.0, (py - s_t) / s_h))
        bounds = None
        rb = entry.get("rb")
        if isinstance(rb, list) and len(rb) == 4:
            bounds = [
                int(round(wl + float(rb[0]) * ww)),
                int(round(wt + float(rb[1]) * wh)),
                int(round(wl + float(rb[2]) * ww)),
                int(round(wt + float(rb[3]) * wh)),
            ]
        with self._lock:
            if key in self._entries:
                self._entries[key]["hits"] = int(self._entries[key].get("hits") or 0) + 1
                self._entries[key]["ts"] = time.time()
                self._dirty = True
        return {
            "point": (x_norm, y_norm),
            "bounds": bounds,
            "text": target_text,
            "method": "win_cache",
            "score": 1.0,
            "window": fg.get("title", ""),
        }

    def record(
        self,
        fg: dict[str, Any],
        target_text: str,
        relation: str,
        x_norm: float,
        y_norm: float,
        bounds: list[int] | tuple[int, int, int, int] | None = None,
        bbox: tuple[int, int, int, int] | None = None,
    ) -> None:
        if not IS_WINDOWS or not target_text or not fg.get("hwnd"):
            return
        if bool(fg.get("is_desktop")) or str(fg.get("class") or "") in _DESKTOP_CLASSES:
            return
        app_key = make_window_app_key(fg)
        if not app_key or app_key == "|":
            return
        rect = fg.get("rect")
        if not isinstance(rect, (list, tuple)) or len(rect) != 4:
            return
        wl, wt, wr, wb = (float(v) for v in rect)
        ww, wh = max(1.0, wr - wl), max(1.0, wb - wt)
        s_l, s_t, s_r, s_b = bbox or _virtual_screen_bbox()
        s_w, s_h = max(1.0, float(s_r - s_l)), max(1.0, float(s_b - s_t))
        px = s_l + float(x_norm) * s_w
        py = s_t + float(y_norm) * s_h
        if not (wl <= px <= wr and wt <= py <= wb):
            return
        rx = (px - wl) / ww
        ry = (py - wt) / wh
        patch_b64 = ""
        try:
            from screen_pilot import _gdi_grab_patch_gray16

            patch = _gdi_grab_patch_gray16(int(round(px)), int(round(py)))
            if patch is not None and patch.size == 256:
                patch_b64 = base64.b64encode(patch.tobytes()).decode("ascii")
        except Exception:
            patch_b64 = ""
        rb = None
        if isinstance(bounds, (list, tuple)) and len(bounds) == 4:
            rb = [
                round((float(bounds[0]) - wl) / ww, 5),
                round((float(bounds[1]) - wt) / wh, 5),
                round((float(bounds[2]) - wl) / ww, 5),
                round((float(bounds[3]) - wt) / wh, 5),
            ]
        key = self._make_key(app_key, target_text, relation)
        with self._lock:
            self._entries[key] = {
                "rx": round(rx, 5),
                "ry": round(ry, 5),
                "ar": round(ww / wh, 4),
                "rb": rb,
                "patch": patch_b64,
                "ts": time.time(),
                "hits": int((self._entries.get(key) or {}).get("hits") or 0),
            }
            self._dirty = True
        # Disk flush happens on the background indexer thread (and on stop()) for zero click jitter!

    def invalidate(self, fg: dict[str, Any], target_text: str, relation: str = "center") -> None:
        app_key = make_window_app_key(fg)
        if not app_key:
            return
        key = self._make_key(app_key, target_text, relation)
        with self._lock:
            if key in self._entries:
                self._entries.pop(key, None)
                self._dirty = True
        self._save_if_dirty(force=True)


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
        import win32process

        current_pid = os.getpid()
        vs_l, vs_t, vs_r, vs_b = _virtual_screen_bbox()
        vs_w = max(1, vs_r - vs_l)
        vs_h = max(1, vs_b - vs_t)

        def _check(hwnd: int, allow_desktop: bool = False) -> dict[str, Any] | None:
            if not hwnd or not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
                return None
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid == current_pid:
                return None
            cls_name = ""
            try:
                cls_name = str(win32gui.GetClassName(hwnd) or "")
            except Exception:
                cls_name = ""
            if cls_name in _DESKTOP_CLASSES:
                if not allow_desktop:
                    return None
                return {
                    "hwnd": int(hwnd),
                    "title": "Desktop",
                    "class": cls_name,
                    "rect": _virtual_screen_bbox(),
                    "is_fullscreen": True,
                    "is_desktop": True,
                }
            title = str(win32gui.GetWindowText(hwnd) or "").strip()
            if not title:
                return None
            rect = win32gui.GetWindowRect(hwnd)
            rw, rh = rect[2] - rect[0], rect[3] - rect[1]
            if rw < 100 or rh < 80:
                return None
            is_fs = rw >= vs_w * 0.94 and rh >= vs_h * 0.92
            return {
                "hwnd": int(hwnd),
                "title": title,
                "class": cls_name,
                "rect": tuple(int(v) for v in rect),
                "is_fullscreen": is_fs,
                "is_desktop": False,
            }

        fg = _check(int(win32gui.GetForegroundWindow() or 0), allow_desktop=True)
        if fg is not None:
            return fg
        # Fallback: first visible non-JARWIS window (excluding hidden WorkerW layers)
        found: list[dict[str, Any]] = []

        def _enum(hwnd: int, _extra: Any) -> bool:
            info = _check(int(hwnd), allow_desktop=False)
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
    """Reusable background Windows.Media.Ocr worker with hard read timeouts (never hangs!)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._out_q: "queue.Queue[str | None]" = queue.Queue()
        self._script_path = Path(tempfile.gettempdir()) / "jarwis_ocr_worker.ps1"
        self._ready = False
        self._failed_until = 0.0

    def _start_reader_thread(self, proc: subprocess.Popen[str]) -> None:
        q: "queue.Queue[str | None]" = queue.Queue()
        self._out_q = q

        def _reader() -> None:
            try:
                assert proc.stdout is not None
                for ln in proc.stdout:
                    q.put(ln)
            except Exception:
                pass
            finally:
                q.put(None)

        threading.Thread(target=_reader, name="jarwis-ocr-stdout", daemon=True).start()

    def _ensure_started(self) -> bool:
        if not IS_WINDOWS:
            return False
        if time.monotonic() < self._failed_until:
            return False
        if self._proc is not None and self._proc.poll() is None and self._ready:
            return True
        try:
            self._script_path.write_text(_OCR_WORKER_PS, encoding="utf-8")
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self._script_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=0x08000000,  # CREATE_NO_WINDOW
            )
            self._proc = proc
            self._start_reader_thread(proc)
            line = self._out_q.get(timeout=4.0)
            data = json.loads(line) if line and line.strip() else {}
            if data.get("ok"):
                self._ready = True
                return True
        except Exception:
            pass
        self._ready = False
        self._failed_until = time.monotonic() + 15.0
        self.close()
        return False

    def recognize_image_file(self, image_path: Path, timeout_sec: float = 0.45) -> list[dict[str, Any]]:
        if not self._lock.acquire(timeout=max(0.15, float(timeout_sec))):
            return []
        try:
            if not self._ensure_started():
                return []
            try:
                assert self._proc is not None and self._proc.stdin is not None
                # Drain any stale line before sending a fresh request
                while not self._out_q.empty():
                    try:
                        self._out_q.get_nowait()
                    except queue.Empty:
                        break
                self._proc.stdin.write(str(image_path.resolve()) + "\n")
                self._proc.stdin.flush()
                line = self._out_q.get(timeout=max(0.15, float(timeout_sec)))
                if not line or not line.strip():
                    self.close()
                    return []
                data = json.loads(line)
                if data.get("ok") and isinstance(data.get("items"), list):
                    return data["items"]
            except queue.Empty:
                # Hard timeout hit — kill hung worker so next call stays snappy!
                self.close()
            except Exception:
                self.close()
        finally:
            self._lock.release()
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
    compact_map: dict[str, IndexedElement] = field(default_factory=dict)
    fg_window: dict[str, Any] = field(default_factory=dict)
    screen_bbox: tuple[int, int, int, int] = (0, 0, 1920, 1080)
    indexed_at: float = 0.0
    index_ms: float = 0.0
    uia_count: int = 0
    ocr_count: int = 0
    thumb_gray: Any = None


class ScreenIndexer:
    """Continuously pre-indexes visible screen controls (UIA + local Windows OCR)."""

    def __init__(self, poll_sec: float = 0.25) -> None:
        self._active_poll_sec = max(0.14, float(poll_sec))
        self._idle_poll_sec = 0.60
        self._poll_sec = self._active_poll_sec
        self._idle_streak = 0
        self._ocr = WindowsOCRClient()
        self.coord_cache = WindowRelativeCache()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._snapshot = ScreenMapSnapshot()
        self._last_thumb: Any = None
        self._last_hwnd = 0
        self._last_rect: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._fail_counts: dict[str, int] = {}
        self._tmp_imgs = tuple(
            Path(tempfile.gettempdir()) / f"jarwis_ocr_frame_{i}.bmp" for i in range(8)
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
        # Pre-warm persistent Windows.Media.Ocr worker AND Win32 SysListView32/Taskbar native maps immediately.
        threading.Thread(target=self._ocr._ensure_started, name="jarwis-ocr-prewarm", daemon=True).start()
        try:
            from win32_native_map import get_win32_native_map

            threading.Thread(target=get_win32_native_map().read_desktop_icons, name="jarwis-lv-prewarm", daemon=True).start()
            get_win32_native_map().refresh_taskbar_async()
        except Exception:
            pass
        self._thread = threading.Thread(target=self._loop, name="jarwis-screen-indexer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        try:
            self.coord_cache._save_if_dirty(force=True)
        except Exception:
            pass
        self._ocr.close()

    def trigger_reindex(self) -> None:
        """Immediately wake background indexer (e.g., right after a click or app launch)."""
        self._last_thumb = None
        self._idle_streak = 0
        self._poll_sec = self._active_poll_sec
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

    def resolve_instant_voice_click(
        self,
        transcript: str,
        current_thumb: Any = None,
        max_age_sec: float = 4.0,
    ) -> dict[str, Any] | None:
        """0.05ms zero-cloud reflex resolver for complete standalone Turkish desktop click commands.

        Requires sentence-final punctuation (. ! ?), no multi-step/relative words, fresh RAM map,
        and a UNIQUE exact/compact match (>= 0.98) so it never misclicks or double-fires mid-sentence.
        """
        raw = str(transcript or "").strip()
        if not raw or raw[-1] not in ".!?" or is_blank_canvas_request(raw):
            return None
        # Strip trailing punctuation after checking sentence completion
        body = raw.rstrip(".!? ").strip()
        norm_full = _norm(body)
        if not norm_full or len(norm_full) > 72:
            return None
        # Standalone confirmation reply ("Evet.", "Tamam.") hits open #32770 dialog directly in 0.08ms!
        if norm_full in {"evet", "hayir", "tamam", "iptal", "devam", "uygula", "ok", "yes", "no"}:
            try:
                from win32_native_map import get_win32_native_map

                fg_dlg = get_foreground_window_info()
                dlg_hit = get_win32_native_map().resolve_native(
                    norm_full,
                    _virtual_screen_bbox(),
                    prefer_taskbar=False,
                    fg_is_desktop=False,
                    fg_hwnd=int(fg_dlg.get("hwnd") or 0),
                )
                if dlg_hit is not None and dlg_hit.get("method") == "win32_dialog":
                    self._cache_hits += 1
                    return {
                        "action": "click",
                        "target_text": dlg_hit["text"],
                        "target_norm": _norm(dlg_hit["text"]),
                        "point": dlg_hit["point"],
                        "bounds": dlg_hit["bounds"],
                        "method": "instant_win32_dialog",
                        "score": dlg_hit["score"],
                        "fg_window": fg_dlg,
                    }
            except Exception:
                pass
            return None

        # Reject multi-step, relative, launch, or destructive phrases -> hand off to gemini-4-live
        _reject_tokens = (
            " ve ", " sonra ", " once ", " ac ", " kapat", " kapa", " yaz", " ara ", " git ",
            " sil", " kaldir", " gonder", " altina", " ustune", " sagina", " soluna", " ctrl",
            " shift", " bos ", " giris", " arama ", " adres", " degil", " ama ", " neden", " niye",
        )
        padded = f" {norm_full} "
        if any(tok in padded for tok in _reject_tokens):
            return None
        prefer_tb = any(k in padded for k in (" asagidan ", " asagidaki ", " gorev cubugu", " taskbar "))
        m = re.match(
            r"^(?:(?:kanka|jarwis|jarvis|lutfen|bana|simdi|hemen|ekrandan|ekranda|ekranimdan|ekranindan|masaustunden|masaustunde|asagidan|asagidaki|sag\s+ustten|sol\s+ustten|soldan|sagdan|ustten|alttan)\s+)*"
            r"(.{2,44}?)"
            r"\s*(?:simgesine|ikonuna|butonuna|dugmesine|uzerine|ustune)?\s*"
            r"(sag\s+tikla|cift\s+tikla|iki\s+kez\s+tikla|tikla|bas)(?:yabilir\s+misin|r\s+misin)?$",
            norm_full,
        )
        if not m:
            return None
        raw_target = _strip_tr_case_suffix(m.group(1))
        if not raw_target or _norm(raw_target) in _STOP_TARGETS:
            return None
        verb = m.group(2)
        if "sag" in verb:
            action_type = "right_click"
        elif "cift" in verb or "iki" in verb:
            action_type = "double_click"
        else:
            action_type = "click"
        needles = expand_target_aliases(raw_target)
        if not needles:
            return None
        fg_now = get_foreground_window_info()

        # Priority 0: Exact Win32 Native Map (#32770 dialog / SysListView32 desktop / Taskbar) in <1ms!
        try:
            from win32_native_map import get_win32_native_map

            nat = get_win32_native_map().resolve_native(
                raw_target,
                _virtual_screen_bbox(),
                prefer_taskbar=prefer_tb,
                fg_is_desktop=is_desktop_window(fg_now),
                fg_hwnd=int(fg_now.get("hwnd") or 0),
            )
            if nat is not None:
                self._cache_hits += 1
                return {
                    "action": action_type,
                    "target_text": nat["text"],
                    "target_norm": _norm(nat["text"]),
                    "point": nat["point"],
                    "bounds": nat["bounds"],
                    "method": f"instant_{nat['method']}",
                    "score": nat["score"],
                    "fg_window": fg_now,
                }
        except Exception:
            pass

        with self._lock:
            snap = self._snapshot
        if not snap.elements or (time.monotonic() - snap.indexed_at) > max_age_sec:
            return None
        if fg_now.get("hwnd") and snap.fg_window.get("hwnd") and fg_now["hwnd"] != snap.fg_window["hwnd"]:
            return None
        if current_thumb is not None and snap.thumb_gray is not None:
            try:
                if current_thumb.shape == snap.thumb_gray.shape:
                    import numpy as np

                    if float(np.mean(np.abs(current_thumb.astype(np.int16) - snap.thumb_gray.astype(np.int16)))) >= 4.0:
                        return None
            except Exception:
                return None
        # Require strictly UNIQUE exact/compact match (>= 0.98) — zero guessing!
        strong: list[tuple[float, IndexedElement]] = []
        seen_ids: set[int] = set()
        for el in snap.elements:
            sc = max((_fuzzy_match_score(ndl, el.norm) for ndl in needles), default=0.0)
            if sc >= 0.98 and id(el) not in seen_ids:
                seen_ids.add(id(el))
                strong.append((sc, el))
        # Deduplicate stacked single/merged items occupying the exact same icon slot (<35px apart)
        if len(strong) > 1:
            p0 = strong[0][1]
            if all(abs(e.x_norm - p0.x_norm) < 0.025 and abs(e.y_norm - p0.y_norm) < 0.035 for _, e in strong[1:]):
                strong.sort(key=lambda pair: len(pair[1].text), reverse=True)
                strong = [strong[0]]
        if len(strong) != 1:
            return None
        el = strong[0][1]
        self._cache_hits += 1
        return {
            "action": action_type,
            "target_text": el.text,
            "target_norm": _norm(el.text),
            "point": (el.x_norm, el.y_norm),
            "bounds": list(el.bounds),
            "method": "instant_voice_ocr",
            "score": round(strong[0][0], 3),
            "fg_window": fg_now,
        }

    def pre_resolve_partial_voice(self, partial_text: str) -> dict[str, Any] | None:
        """Speculative zero-cost lookup while user is still speaking (warms caches before final syllable!)."""
        raw = _norm(partial_text)
        if len(raw) < 4:
            return None
        raw = re.sub(r"^(?:kanka|jarwis|jarvis|lutfen|ekrandan|ekranimdan|masaustunden|sag\s+ustten|sol\s+ustten|soldan|sagdan)\s+", "", raw).strip()
        raw = _strip_tr_case_suffix(raw)
        if len(raw) < 3 or _norm(raw) in _STOP_TARGETS:
            return None
        try:
            from win32_native_map import get_win32_native_map

            fg = get_foreground_window_info()
            return get_win32_native_map().resolve_native(
                raw,
                _virtual_screen_bbox(),
                fg_is_desktop=is_desktop_window(fg),
                fg_hwnd=int(fg.get("hwnd") or 0),
            )
        except Exception:
            return None

    def _compute_dirty_rect(self, prev_thumb: Any, cur_thumb: Any, bbox: tuple[int, int, int, int]) -> tuple[int, int, int, int] | None:
        """Compute screen-space bounding box of changed region between two 64x36 thumbs (<0.05ms)."""
        try:
            import numpy as np

            if prev_thumb is None or cur_thumb is None or prev_thumb.shape != cur_thumb.shape:
                return None
            diff = np.abs(cur_thumb.astype(np.int16) - prev_thumb.astype(np.int16))
            ys, xs = np.where(diff >= 6)
            if xs.size == 0:
                return None
            th, tw = cur_thumb.shape[:2]
            x1_n = max(0.0, (float(xs.min()) - 2.0) / float(tw))
            x2_n = min(1.0, (float(xs.max()) + 3.0) / float(tw))
            y1_n = max(0.0, (float(ys.min()) - 2.0) / float(th))
            y2_n = min(1.0, (float(ys.max()) + 3.0) / float(th))
            area = (x2_n - x1_n) * (y2_n - y1_n)
            if area >= 0.42 or area <= 0.0005:
                return None
            s_l, s_t, s_r, s_b = bbox
            sw, sh = float(s_r - s_l), float(s_b - s_t)
            return (
                int(s_l + x1_n * sw),
                int(s_t + y1_n * sh),
                int(s_l + x2_n * sw),
                int(s_t + y2_n * sh),
            )
        except Exception:
            return None

    def _index_dirty_rect(self, dirty_rect: tuple[int, int, int, int], fg: dict[str, Any], thumb_gray: Any) -> ScreenMapSnapshot:
        """Incremental OCR only on changed screen region (~16ms vs 71ms full OCR!), merging into live snapshot."""
        t0 = time.monotonic()
        bbox = _virtual_screen_bbox()
        dx1, dy1, dx2, dy2 = dirty_rect
        fresh_ocr = self._capture_and_ocr(fg, override_rect=dirty_rect, force_gray=True, timeout_sec=0.22)
        with self._lock:
            old_snap = self._snapshot
        # Keep old elements strictly outside the dirty box, replace everything inside!
        kept: list[IndexedElement] = []
        for el in old_snap.elements:
            ex1, ey1, ex2, ey2 = el.bounds
            ecx, ecy = (ex1 + ex2) * 0.5, (ey1 + ey2) * 0.5
            if dx1 <= ecx <= dx2 and dy1 <= ecy <= dy2:
                continue
            kept.append(el)
        merged = kept + fresh_ocr
        exact_map: dict[str, IndexedElement] = {}
        compact_map: dict[str, IndexedElement] = {}
        for el in merged:
            if el.norm and el.norm not in exact_map:
                exact_map[el.norm] = el
            ck = _compact_alnum(el.norm)
            if len(ck) >= 3 and ck not in compact_map:
                compact_map[ck] = el
        snap = ScreenMapSnapshot(
            elements=merged,
            exact_map=exact_map,
            compact_map=compact_map,
            fg_window=fg,
            screen_bbox=bbox,
            indexed_at=time.monotonic(),
            index_ms=(time.monotonic() - t0) * 1000.0,
            uia_count=old_snap.uia_count,
            ocr_count=len(fresh_ocr),
            thumb_gray=thumb_gray if thumb_gray is not None else self._last_thumb,
        )
        with self._lock:
            self._snapshot = snap
            self._index_runs += 1
        return snap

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

    def extract_target_from_utterance(self, text: str) -> str:
        """Infer a click target_text from Turkish utterance/reason when model omitted target_text.

        Checks: (1) desktop/UI synonym phrases, (2) currently indexed RAM elements,
        (3) phrase right before click verbs (with Turkish suffix stripping).
        """
        raw = re.sub(r"\s+", " ", str(text or "")).strip()
        if not raw or is_blank_canvas_request(raw):
            return ""
        norm = _norm(raw)

        # 1) Explicit Turkish/English desktop synonym match (e.g. "çöp kutusuna sağ tıkla")
        for stem, canonical in (
            ("geri donusum kutusu", "Geri Dönüşüm Kutusu"),
            ("geri donusum", "Geri Dönüşüm Kutusu"),
            ("cop kutusu", "Çöp Kutusu"),
            ("recycle bin", "Recycle Bin"),
            ("bu bilgisayar", "Bu bilgisayar"),
            ("bilgisayarim", "Bilgisayarım"),
            ("denetim masasi", "Denetim Masası"),
            ("control panel", "Control Panel"),
            ("indirilenler", "İndirilenler"),
        ):
            if stem in norm:
                return canonical

        # 2) Direct match against currently indexed RAM elements (zero capture, <0.1ms!)
        with self._lock:
            snap = self._snapshot
        if snap.elements and (time.monotonic() - snap.indexed_at) <= 8.0:
            best_el_text = ""
            best_len = 0
            for el in snap.elements:
                en = el.norm
                if len(en) < 4 or en in _STOP_TARGETS:
                    continue
                if re.search(rf"(?<![a-z0-9]){re.escape(en)}(?![a-z0-9])", norm):
                    if len(en) > best_len:
                        best_len = len(en)
                        best_el_text = el.text
            if best_el_text:
                return best_el_text[:120]

        # 3) Fallback: phrase before click verb ("League of Legends'a tıkla", "Nvidia App aç")
        m = _CLICK_TARGET_RX.search(raw)
        if m:
            cand = _strip_tr_case_suffix(m.group(1))
            # Drop leading filler words like "ekranda", "lütfen", "önce", "şimdi"
            cand_parts = [p for p in cand.split() if _norm(p) not in {"once", "simdi", "hemen", "lutfen", "kanka", "jarwis", "jarvis", "bana", "benim", "buradaki", "oradaki", "su", "bu", "o", "bir", "ekrandan", "ekranda", "ekrandaki", "masaustunden", "masaustunde", "masaustundeki", "soldan", "sagdan", "ustten", "alttan"}]
            clean = " ".join(cand_parts).strip()
            if len(clean) >= 3 and _norm(clean) not in _STOP_TARGETS:
                return clean[:120]
        return ""

    def resolve_target(
        self,
        target_text: str,
        approx_x: float | None = None,
        approx_y: float | None = None,
        max_age_sec: float = 6.0,
        current_thumb: Any = None,
    ) -> dict[str, Any] | None:
        """Tier 0 lookup against the pre-indexed RAM map (returns in ~1-5 ms)."""
        needles = expand_target_aliases(target_text)
        if not needles:
            return None
        with self._lock:
            snap = self._snapshot
        if not snap.elements or (time.monotonic() - snap.indexed_at) > max_age_sec:
            return None
        # Verify foreground window hasn't changed dramatically since index
        fg_now = get_foreground_window_info()
        if fg_now.get("hwnd") and snap.fg_window.get("hwnd") and fg_now["hwnd"] != snap.fg_window["hwnd"]:
            return None
        # Zero-cost perceptual stale-screen guard (catches fullscreen hwnd==0 app/game switches!)
        if current_thumb is not None and snap.thumb_gray is not None:
            try:
                if current_thumb.shape == snap.thumb_gray.shape:
                    import numpy as np

                    mad = float(np.mean(np.abs(current_thumb.astype(np.int16) - snap.thumb_gray.astype(np.int16))))
                    if mad >= 4.0:
                        return None
            except Exception:
                pass

        # O(1) exact & spaceless compact match fast-path (~0.01ms) across target + synonyms
        if approx_x is None and approx_y is None:
            for ndl in needles:
                if ndl in snap.exact_map:
                    el = snap.exact_map[ndl]
                    self._cache_hits += 1
                    return {
                        "point": (el.x_norm, el.y_norm),
                        "bounds": list(el.bounds),
                        "text": el.text,
                        "method": f"preindex_{el.source}",
                        "score": 1.04 if el.source == "uia" else 1.0,
                        "window": snap.fg_window.get("title", ""),
                    }
            for ndl in needles:
                ck = _compact_alnum(ndl)
                if len(ck) >= 3 and ck in snap.compact_map:
                    el = snap.compact_map[ck]
                    self._cache_hits += 1
                    return {
                        "point": (el.x_norm, el.y_norm),
                        "bounds": list(el.bounds),
                        "text": el.text,
                        "method": f"preindex_{el.source}",
                        "score": 1.03 if el.source == "uia" else 0.99,
                        "window": snap.fg_window.get("title", ""),
                    }

        candidates: list[tuple[float, IndexedElement]] = []
        for el in snap.elements:
            base_score = max((_fuzzy_match_score(ndl, el.norm) for ndl in needles), default=0.0)
            if base_score <= 0.0:
                continue
            candidates.append((base_score, el))
        if not candidates:
            return None

        # Soften penalty when there is a UNIQUE exact/compact hit on a non-browser window/desktop
        # (e.g. drifted "Çöp Kutusu" or Gemini Live guessing x=0.07 for the sole "TL auncher" icon at x=0.970!),
        # while still strictly rejecting far duplicates inside scrollable browsers (Opera/Chrome/etc.).
        _fg_low_title = _norm(str(snap.fg_window.get("title") or ""))
        _fg_is_browser = (
            _get_process_basename(int(snap.fg_window.get("hwnd") or 0)) in {"chrome.exe", "opera.exe", "msedge.exe", "brave.exe", "firefox.exe"}
            or any(b in _fg_low_title for b in ("opera", "chrome", "edge", "firefox", "brave"))
        )
        strong_hits = [c for c in candidates if c[0] >= 0.96]
        is_unique_non_browser = (
            len(strong_hits) == 1
            and not _fg_is_browser
            and (
                (bool(snap.fg_window.get("is_desktop")) or str(snap.fg_window.get("class") or "") in _DESKTOP_CLASSES)
                and any(ndl in _SYNONYM_LOOKUP for ndl in needles)
                or (strong_hits[0][0] >= 0.98 and any(len(_compact_alnum(ndl)) >= 5 for ndl in needles))
            )
        )
        max_dist_penalty = 0.36 if is_unique_non_browser else 0.50

        best_score = 0.0
        best_el: IndexedElement | None = None
        for base_score, el in candidates:
            score = base_score
            # Slight preference for UIA precision over OCR when scores tie
            if el.source == "uia":
                score += 0.04
            # Tie-breaker using model's approximate normalized coordinates (avoids top-tab/duplicate misclicks!)
            if approx_x is not None and approx_y is not None:
                try:
                    ay_f = float(approx_y)
                    dx = el.x_norm - float(approx_x)
                    dy = el.y_norm - ay_f
                    dist = (dx * dx + dy * dy) ** 0.5
                    score -= min(max_dist_penalty, dist * 0.72)
                    if ay_f >= 0.12 and el.y_norm < 0.045:
                        score -= 0.25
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

    def _match_ocr_items(
        self,
        items: list[IndexedElement],
        needles: str | list[str],
        approx_x: float | None,
        approx_y: float | None,
        title: str,
        method: str = "ocr_live",
    ) -> dict[str, Any] | None:
        alias_list = [needles] if isinstance(needles, str) else list(needles)
        candidates: list[tuple[float, IndexedElement]] = []
        for el in items:
            base_score = max((_fuzzy_match_score(ndl, el.norm) for ndl in alias_list), default=0.0)
            if base_score <= 0.0:
                continue
            candidates.append((base_score, el))
        if not candidates:
            return None
        _low_t = _norm(title)
        _is_browser = any(b in _low_t for b in ("opera", "chrome", "edge", "firefox", "brave"))
        strong_hits = [c for c in candidates if c[0] >= 0.96]
        max_dist_penalty = (
            0.36
            if (len(strong_hits) == 1 and not _is_browser and strong_hits[0][0] >= 0.98 and any(len(_compact_alnum(ndl)) >= 5 for ndl in alias_list))
            else 0.50
        )
        best_score = 0.0
        best_el: IndexedElement | None = None
        for base_score, el in candidates:
            score = base_score
            if approx_x is not None and approx_y is not None:
                try:
                    ay_f = float(approx_y)
                    dx = el.x_norm - float(approx_x)
                    dy = el.y_norm - ay_f
                    dist = (dx * dx + dy * dy) ** 0.5
                    score -= min(max_dist_penalty, dist * 0.72)
                    if ay_f >= 0.12 and el.y_norm < 0.045:
                        score -= 0.25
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
            "method": method,
            "score": round(best_score, 3),
            "window": title,
        }

    def is_fresh_full_snapshot(self, current_thumb: Any = None, max_age_sec: float = 0.65) -> bool:
        """Return True when the RAM snapshot already covers the current unchanged screen (skip duplicate 106ms full OCR)."""
        with self._lock:
            snap = self._snapshot
        if not snap.elements or snap.ocr_count == 0 or (time.monotonic() - snap.indexed_at) > max_age_sec:
            return False
        fg_now = get_foreground_window_info()
        if fg_now.get("hwnd") and snap.fg_window.get("hwnd") and fg_now["hwnd"] != snap.fg_window["hwnd"]:
            return False
        if current_thumb is not None and snap.thumb_gray is not None:
            try:
                if current_thumb.shape == snap.thumb_gray.shape:
                    import numpy as np

                    mad = float(np.mean(np.abs(current_thumb.astype(np.int16) - snap.thumb_gray.astype(np.int16))))
                    return mad < 1.8
            except Exception:
                return False
        return current_thumb is None

    def scan_ocr_roi_only(
        self,
        target_text: str,
        approx_x: float | None = None,
        approx_y: float | None = None,
        timeout_sec: float = 0.18,
    ) -> dict[str, Any] | None:
        """Ultra-fast 560x300 grayscale ROI OCR (~23.7ms p50, 25.4ms max)."""
        if not IS_WINDOWS or approx_x is None or approx_y is None:
            return None
        needles = expand_target_aliases(target_text)
        if not needles:
            return None
        fg = get_foreground_window_info()
        title = str(fg.get("title") or "")
        try:
            bbox = _virtual_screen_bbox()
            s_l, s_t, s_r, s_b = bbox
            s_w, s_h = max(1, s_r - s_l), max(1, s_b - s_t)
            cx = s_l + int(round(float(approx_x) * s_w))
            cy = s_t + int(round(float(approx_y) * s_h))
            roi_w, roi_h = 560, 300
            rx1 = max(s_l, min(s_r - 120, cx - roi_w // 2))
            ry1 = max(s_t, min(s_b - 80, cy - roi_h // 2))
            rx2 = min(s_r, rx1 + roi_w)
            ry2 = min(s_b, ry1 + roi_h)
            if (rx2 - rx1) >= 120 and (ry2 - ry1) >= 80:
                roi_items = self._capture_and_ocr(fg, override_rect=(rx1, ry1, rx2, ry2), force_gray=True, timeout_sec=timeout_sec)
                return self._match_ocr_items(roi_items, needles, approx_x, approx_y, title, method="ocr_roi")
        except Exception:
            pass
        return None

    def scan_ocr_full_only(
        self,
        target_text: str,
        approx_x: float | None = None,
        approx_y: float | None = None,
        timeout_sec: float = 0.30,
    ) -> dict[str, Any] | None:
        """Full foreground-window OCR (~106ms p50, 300ms hard cap); ideal to race against Tier 3 Vision."""
        if not IS_WINDOWS:
            return None
        needles = expand_target_aliases(target_text)
        if not needles:
            return None
        fg = get_foreground_window_info()
        title = str(fg.get("title") or "")
        items = self._capture_and_ocr(fg, timeout_sec=timeout_sec)
        if not items:
            return None
        return self._match_ocr_items(items, needles, approx_x, approx_y, title, method="ocr_live")

    def scan_ocr_region_live(
        self,
        target_text: str,
        approx_x: float | None = None,
        approx_y: float | None = None,
    ) -> dict[str, Any] | None:
        """Tier 2 live OCR scan: tries tight ~24ms 560x300 ROI (180ms cap) before 300ms full-window OCR."""
        if not IS_WINDOWS:
            return None
        needles = expand_target_aliases(target_text)
        if not needles:
            return None
        fg = get_foreground_window_info()
        title = str(fg.get("title") or "")
        # Fast path: tight 560x300 grayscale ROI centered on model's approx hint (~24ms p50, 180ms hard cap!).
        if approx_x is not None and approx_y is not None:
            try:
                bbox = _virtual_screen_bbox()
                s_l, s_t, s_r, s_b = bbox
                s_w, s_h = max(1, s_r - s_l), max(1, s_b - s_t)
                cx = s_l + int(round(float(approx_x) * s_w))
                cy = s_t + int(round(float(approx_y) * s_h))
                roi_w, roi_h = 560, 300
                rx1 = max(s_l, min(s_r - 120, cx - roi_w // 2))
                ry1 = max(s_t, min(s_b - 80, cy - roi_h // 2))
                rx2 = min(s_r, rx1 + roi_w)
                ry2 = min(s_b, ry1 + roi_h)
                if (rx2 - rx1) >= 120 and (ry2 - ry1) >= 80:
                    roi_items = self._capture_and_ocr(fg, override_rect=(rx1, ry1, rx2, ry2), force_gray=True, timeout_sec=0.18)
                    roi_hit = self._match_ocr_items(roi_items, needles, approx_x, approx_y, title, method="ocr_roi")
                    if roi_hit is not None:
                        return roi_hit
            except Exception:
                pass
        # Full foreground window fallback (300ms hard cap to eliminate stalls!)
        items = self._capture_and_ocr(fg, timeout_sec=0.30)
        if not items:
            return None
        return self._match_ocr_items(items, needles, approx_x, approx_y, title, method="ocr_live")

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
                if bgr.shape[0] == 1080 and bgr.shape[1] == 1920:
                    return cv2.cvtColor(bgr[::30, ::30], cv2.COLOR_BGR2GRAY)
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

    def wait_for_screen_change(self, prev_thumb: Any, max_wait_sec: float = 0.20, threshold: float = 1.2) -> bool:
        """Return immediately once the screen changes visually (10ms polling via BitBlt)."""
        if prev_thumb is None or not IS_WINDOWS:
            time.sleep(min(0.02, max_wait_sec))
            return True
        try:
            import numpy as np
        except Exception:
            time.sleep(min(0.02, max_wait_sec))
            return True
        prev_i16 = prev_thumb.astype(np.int16)
        deadline = time.monotonic() + max(0.03, float(max_wait_sec))
        while time.monotonic() < deadline:
            cur = self.capture_thumb()
            if cur is not None and cur.shape == prev_thumb.shape:
                mad = float(np.mean(np.abs(cur.astype(np.int16) - prev_i16)))
                if mad >= threshold:
                    self.trigger_reindex()
                    return True
            time.sleep(0.002)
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

    @staticmethod
    def _merge_stacked_ocr_lines(
        items: list[IndexedElement],
        s_l: int,
        s_t: int,
        s_w: float,
        s_h: float,
    ) -> list[IndexedElement]:
        """Append 2-line vertically stacked captions (e.g. 'Geri Dönüşüm' + 'Kutusu') without replacing singles."""
        if len(items) < 2:
            return items
        seen_norms = {el.norm for el in items}
        ordered = sorted(items, key=lambda e: (e.bounds[1], e.bounds[0]))
        merged_extra: list[IndexedElement] = []
        n = len(ordered)
        for i in range(n):
            a = ordered[i]
            ax1, ay1, ax2, ay2 = a.bounds
            aw, ah = max(1, ax2 - ax1), max(1, ay2 - ay1)
            acx = (ax1 + ax2) * 0.5
            for j in range(i + 1, n):
                b = ordered[j]
                bx1, by1, bx2, by2 = b.bounds
                gap_y = by1 - ay2
                if gap_y > 26:
                    break
                if gap_y < -4:
                    continue
                bh = max(1, by2 - by1)
                if gap_y > max(14, int(1.35 * max(ah, bh))):
                    continue
                h_ratio = ah / float(bh)
                if h_ratio < 0.55 or h_ratio > 1.85:
                    continue
                bw = max(1, bx2 - bx1)
                bcx = (bx1 + bx2) * 0.5
                if abs(acx - bcx) > max(70.0, 0.65 * max(aw, bw)):
                    continue
                comb_text = f"{a.text} {b.text}"
                if len(comb_text) > 80:
                    continue
                comb_norm = _norm(comb_text)
                if not comb_norm or comb_norm in seen_norms:
                    continue
                seen_norms.add(comb_norm)
                mx1, my1 = min(ax1, bx1), min(ay1, by1)
                mx2, my2 = max(ax2, bx2), max(ay2, by2)
                mcx = (mx1 + mx2) * 0.5
                mcy = (my1 + my2) * 0.5
                merged_extra.append(
                    IndexedElement(
                        text=comb_text,
                        norm=comb_norm,
                        x_norm=max(0.0, min(1.0, (mcx - s_l) / s_w)),
                        y_norm=max(0.0, min(1.0, (mcy - s_t) / s_h)),
                        bounds=(mx1, my1, mx2, my2),
                        source="ocr",
                        window_hwnd=a.window_hwnd,
                    )
                )
        return items + merged_extra if merged_extra else items

    def _capture_and_ocr(
        self,
        fg: dict[str, Any],
        override_rect: tuple[int, int, int, int] | None = None,
        force_gray: bool = False,
        timeout_sec: float = 0.30,
    ) -> list[IndexedElement]:
        """Crop the foreground window (or tight ROI!) for crisp fast local Windows OCR."""
        if not IS_WINDOWS:
            return []
        bbox = _virtual_screen_bbox()
        s_l, s_t, s_r, s_b = bbox
        s_w = max(1.0, float(s_r - s_l))
        s_h = max(1.0, float(s_b - s_t))
        rect = override_rect or fg.get("rect") or bbox
        rx1 = max(s_l, int(rect[0]))
        ry1 = max(s_t, int(rect[1]))
        rx2 = min(s_r, int(rect[2]))
        ry2 = min(s_b, int(rect[3]))
        if (rx2 - rx1) < 80 or (ry2 - ry1) < 60:
            rx1, ry1, rx2, ry2 = s_l, s_t, s_r, s_b
        cw, ch = rx2 - rx1, ry2 - ry1
        # Upscale small dialogs/popups (NOT ROI strips of fullscreen browsers!) 2.0x gray cubic for 8/8 recall.
        ocr_scale = 2.0 if (override_rect is None and cw <= 1100 and ch <= 950) else 1.0
        use_gray = force_gray or (ocr_scale > 1.0)
        img_path = self._tmp_imgs[self._tmp_idx % len(self._tmp_imgs)]
        self._tmp_idx += 1
        saved = False
        try:
            import cv2
            from screen_pilot import _gdi_grab_bgr, get_cached_bgr_slice

            bgr = get_cached_bgr_slice(rx1, ry1, rx2, ry2, max_age_sec=0.14)
            if bgr is None:
                bgr = _gdi_grab_bgr(rx1, ry1, cw, ch)
            if bgr is not None:
                proc = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if use_gray else bgr
                if ocr_scale > 1.0:
                    proc = cv2.resize(proc, None, fx=ocr_scale, fy=ocr_scale, interpolation=cv2.INTER_CUBIC)
                # Uncompressed BMP is 21% faster (15.9ms vs 20.1ms) and eliminates JPEG artifacts (7x more OCR recall!).
                saved = bool(cv2.imwrite(str(img_path), proc))
        except Exception:
            saved = False
            ocr_scale = 1.0
        if not saved:
            try:
                from PIL import ImageGrab

                ocr_scale = 1.0
                img = ImageGrab.grab(bbox=(rx1, ry1, rx2, ry2), all_screens=True)
                img.convert("RGB").save(img_path, format="BMP")
            except Exception:
                return []
        raw_items = self._ocr.recognize_image_file(img_path, timeout_sec=timeout_sec)
        inv_s = 1.0 / ocr_scale
        results: list[IndexedElement] = []
        for item in raw_items:
            text = str(item.get("text") or "").strip()
            norm = _norm(text)
            if not norm:
                continue
            bx1 = rx1 + int(round(int(item.get("x1") or 0) * inv_s))
            by1 = ry1 + int(round(int(item.get("y1") or 0) * inv_s))
            bx2 = rx1 + int(round(int(item.get("x2") or 0) * inv_s))
            by2 = ry1 + int(round(int(item.get("y2") or 0) * inv_s))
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
        return self._merge_stacked_ocr_lines(results, s_l, s_t, s_w, s_h)

    def index_once(self, thumb_gray: Any = None) -> ScreenMapSnapshot:
        """Build a fresh hybrid UIA + OCR snapshot of the active foreground window."""
        t0 = time.monotonic()
        bbox = _virtual_screen_bbox()
        fg = get_foreground_window_info()
        uia_items = [] if is_browser_or_canvas_window(fg) else self._collect_uia_elements(fg, bbox)
        ocr_items = self._capture_and_ocr(fg, timeout_sec=0.35)
        merged = uia_items + ocr_items
        exact_map: dict[str, IndexedElement] = {}
        compact_map: dict[str, IndexedElement] = {}
        # UIA entries inserted first so exact/compact matches prefer UIA precision over OCR
        for el in merged:
            if el.norm and el.norm not in exact_map:
                exact_map[el.norm] = el
            ck = _compact_alnum(el.norm)
            if len(ck) >= 3 and ck not in compact_map:
                compact_map[ck] = el
        snap = ScreenMapSnapshot(
            elements=merged,
            exact_map=exact_map,
            compact_map=compact_map,
            fg_window=fg,
            screen_bbox=bbox,
            indexed_at=time.monotonic(),
            index_ms=(time.monotonic() - t0) * 1000.0,
            uia_count=len(uia_items),
            ocr_count=len(ocr_items),
            thumb_gray=thumb_gray if thumb_gray is not None else self._last_thumb,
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
                    hwnd_changed = (hwnd != self._last_hwnd) or (rect != self._last_rect)
                    prev_t = self._last_thumb
                    self._last_hwnd = hwnd
                    self._last_rect = rect
                    self._last_thumb = thumb
                    self._idle_streak = 0
                    self._poll_sec = self._active_poll_sec
                    dirty = None if (hwnd_changed or not self._snapshot.elements) else self._compute_dirty_rect(prev_t, thumb, _virtual_screen_bbox())
                    if dirty is not None:
                        self._index_dirty_rect(dirty, fg, thumb)
                    else:
                        self.index_once(thumb_gray=thumb)
                else:
                    self._idle_streak += 1
                    if self._idle_streak >= 4:
                        self._poll_sec = self._idle_poll_sec
                # Flush debounced coordinate cache writes cleanly
                self.coord_cache._save_if_dirty()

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
            _GLOBAL_INDEXER = ScreenIndexer(poll_sec=0.15)
            _GLOBAL_INDEXER.start()
        return _GLOBAL_INDEXER

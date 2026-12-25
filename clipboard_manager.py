"""Persistent Windows clipboard history manager."""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from typing import Any

from ai_client import generate_text
from jarwis_core import data_dir, load_json, save_json


AI_ACTION_PROMPTS = {
    "summarize": "Metni kısa ve net Türkçe özetle.",
    "translate_tr": "Metni doğal Türkçeye çevir.",
    "translate_en": "Translate the text into natural English.",
    "fix_grammar": "Metindeki yazım ve dilbilgisi hatalarını düzelt, anlamı koru.",
    "reformat_code": "Kodu okunabilir biçimde yeniden formatla. Açıklama ekleme, sadece kodu ver.",
}


class ClipboardManager:
    """Monitor text clipboard changes and persist the recent history."""

    def __init__(self, root: Path | None = None, limit: int = 30) -> None:
        self.root = root or data_dir()
        self.path = self.root / "clipboard_history.json"
        self.limit = limit
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._last_seen = ""

    def start(self) -> None:
        """Start the clipboard polling thread."""
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="jarwis-clipboard")
        self._thread.start()

    def stop(self) -> None:
        """Stop the clipboard polling thread."""
        self._stop.set()

    def history(self) -> list[dict[str, Any]]:
        """Return entries newest first."""
        rows = load_json(self.path, [])
        rows = rows if isinstance(rows, list) else []
        return list(reversed(rows))

    def copy(self, entry_id: str) -> dict[str, Any]:
        """Copy a historical entry back to the active clipboard."""
        entry = self._find(entry_id)
        if not entry:
            return {"copied": False, "reason": "not_found"}
        if entry.get("type") != "text":
            return {"copied": False, "reason": "unsupported_type"}
        self._set_clipboard_text(str(entry.get("full_content") or ""))
        return {"copied": True, "entry": entry}

    def toggle_pin(self, entry_id: str) -> dict[str, Any]:
        """Toggle pin status for one history entry."""
        rows = self._load_oldest_first()
        changed = None
        for row in rows:
            if row.get("id") == entry_id:
                row["pinned"] = not bool(row.get("pinned"))
                changed = row
                break
        self._save(rows)
        return {"entry": changed, "pinned": bool(changed and changed.get("pinned"))}

    def delete(self, entry_id: str) -> dict[str, Any]:
        """Delete one history entry."""
        rows = self._load_oldest_first()
        kept = [row for row in rows if row.get("id") != entry_id]
        self._save(kept)
        return {"deleted": len(rows) - len(kept)}

    def clear_unpinned(self) -> dict[str, Any]:
        """Clear all unpinned history entries."""
        rows = self._load_oldest_first()
        kept = [row for row in rows if row.get("pinned")]
        self._save(kept)
        return {"removed": len(rows) - len(kept), "remaining": len(kept)}

    def ai_action(self, entry_id: str, action: str) -> dict[str, Any]:
        """Run an AI transform on clipboard text and copy the result."""
        entry = self._find(entry_id)
        if not entry:
            return {"success": False, "error": "Pano kaydı bulunamadı"}
        action = str(action or "")
        if action not in AI_ACTION_PROMPTS:
            return {"success": False, "error": "Bilinmeyen işlem"}
        content = str(entry.get("full_content") or "")
        system = "Sen JARWIS'in pano yardımcısısın. Kullanıcı metnine belirtilen işlemi uygula."
        result = generate_text(system, f"Görev: {AI_ACTION_PROMPTS[action]}\n\nMetin:\n{content}", timeout=45)
        self._set_clipboard_text(result)
        self.capture_manual(result, source_type="text")
        return {"success": True, "action": action, "result": result}

    def capture_manual(self, content: str, source_type: str = "text") -> dict[str, Any]:
        """Add an entry directly, used after AI actions."""
        entry = {
            "id": "clip_" + uuid.uuid4().hex[:12],
            "timestamp": time.time(),
            "content_preview": str(content)[:200],
            "full_content": str(content),
            "type": source_type,
            "pinned": False,
        }
        rows = self._load_oldest_first()
        if rows and rows[-1].get("full_content") == entry["full_content"]:
            return rows[-1]
        rows.append(entry)
        self._save(rows)
        return entry

    def _loop(self) -> None:
        while not self._stop.wait(1.0):
            try:
                kind, content = self._read_clipboard()
                if not content or content == self._last_seen:
                    continue
                self._last_seen = content
                self.capture_manual(content, kind)
            except Exception:
                continue

    def _find(self, entry_id: str) -> dict[str, Any] | None:
        for row in self._load_oldest_first():
            if row.get("id") == entry_id:
                return row
        return None

    def _load_oldest_first(self) -> list[dict[str, Any]]:
        rows = load_json(self.path, [])
        return rows if isinstance(rows, list) else []

    def _save(self, rows: list[dict[str, Any]]) -> None:
        pinned = [row for row in rows if row.get("pinned")]
        unpinned = [row for row in rows if not row.get("pinned")]
        save_json(self.path, pinned + unpinned[-self.limit :])

    def _read_clipboard(self) -> tuple[str, str]:
        try:
            import win32clipboard
            import win32con

            win32clipboard.OpenClipboard()
            try:
                if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                    return "text", str(win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT) or "")
                if win32clipboard.IsClipboardFormatAvailable(win32con.CF_BITMAP):
                    return "image", "[Görsel]"
            finally:
                win32clipboard.CloseClipboard()
        except Exception:
            return "", ""
        return "", ""

    def _set_clipboard_text(self, text: str) -> None:
        import win32clipboard
        import win32con

        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, str(text))
        finally:
            win32clipboard.CloseClipboard()

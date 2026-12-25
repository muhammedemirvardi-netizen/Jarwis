"""Quick note scratch pad persistence helpers."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from jarwis_core import data_dir, load_json, save_json


class ScratchPadStore:
    """Store quick-note drafts and recent saved notes."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or data_dir()
        self.draft_path = self.root / "scratch_draft.txt"
        self.recent_path = self.root / "quick_notes.json"

    def draft(self) -> dict[str, Any]:
        """Return current scratch draft."""
        text = self.draft_path.read_text(encoding="utf-8", errors="replace") if self.draft_path.exists() else ""
        return {"content": text, "restored": bool(text.strip())}

    def save_draft(self, content: str) -> dict[str, Any]:
        """Persist scratch draft text."""
        self.draft_path.write_text(str(content or ""), encoding="utf-8")
        return {"saved": True, "has_draft": bool(str(content or "").strip())}

    def clear_draft(self) -> dict[str, Any]:
        """Clear the scratch draft."""
        self.draft_path.unlink(missing_ok=True)
        return {"cleared": True}

    def add_recent(self, content: str) -> dict[str, Any]:
        """Add a saved note to the recent strip."""
        note = {"id": f"note_{int(time.time() * 1000)}", "content": str(content or "")[:4000], "created_at": time.time()}
        rows = self.recent()
        rows.insert(0, note)
        save_json(self.recent_path, rows[:20])
        self.clear_draft()
        return note

    def recent(self) -> list[dict[str, Any]]:
        """Return recent quick notes newest first."""
        rows = load_json(self.recent_path, [])
        return rows if isinstance(rows, list) else []

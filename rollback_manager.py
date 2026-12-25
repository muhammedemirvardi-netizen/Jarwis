"""Rollback history for reversible JARWIS system actions."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from jarwis_core import data_dir, load_json, save_json


class RollbackManager:
    """Store reversible action records and apply supported undo operations."""

    def __init__(self, path: Path | None = None, max_entries: int = 120) -> None:
        self.path = path or data_dir() / "rollback_history.json"
        self.max_entries = max_entries
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, action_type: str, description: str, undo: dict[str, Any]) -> dict[str, Any]:
        """Append a reversible action entry."""
        entry = {
            "id": f"rb_{int(time.time() * 1000)}",
            "timestamp": time.time(),
            "action_type": str(action_type or "system"),
            "description": str(description or "")[:600],
            "undo": undo if isinstance(undo, dict) else {},
            "undone": False,
        }
        items = self._load()
        items.insert(0, entry)
        save_json(self.path, items[: self.max_entries])
        return entry

    def list(self, limit: int = 40) -> dict[str, Any]:
        """Return newest rollback entries."""
        items = self._load()
        return {"count": len(items), "items": items[: max(1, min(int(limit or 40), self.max_entries))]}

    def undo(self, entry_id: str) -> dict[str, Any]:
        """Undo one supported action entry."""
        from jarwis_core import service_control, set_power_plan

        items = self._load()
        for entry in items:
            if str(entry.get("id")) != str(entry_id):
                continue
            if entry.get("undone"):
                return {"success": True, "already_undone": True, "entry": entry}
            undo = entry.get("undo") if isinstance(entry.get("undo"), dict) else {}
            kind = str(undo.get("type") or "")
            if kind == "set_power_plan":
                result = set_power_plan(str(undo.get("scheme") or "SCHEME_BALANCED"))
            elif kind == "service_control":
                result = service_control(str(undo.get("service") or ""), str(undo.get("action") or "start"))
            else:
                return {"success": False, "error": "unsupported_undo", "entry": entry}
            entry["undone"] = bool(result.get("success"))
            entry["undo_result"] = result
            entry["undone_at"] = time.time()
            save_json(self.path, items[: self.max_entries])
            return {"success": bool(result.get("success")), "result": result, "entry": entry}
        return {"success": False, "error": "rollback_entry_not_found", "id": entry_id}

    def _load(self) -> list[dict[str, Any]]:
        data = load_json(self.path, [])
        return data if isinstance(data, list) else []

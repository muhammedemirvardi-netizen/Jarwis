"""Lightweight local plugin registry for future JARWIS extensions."""

from __future__ import annotations

import time
from typing import Any

from jarwis_core import data_dir, load_json, save_json


DEFAULT_PLUGINS = [
    {"id": "steam", "name": "Steam Adapter", "category": "gaming", "enabled": True, "description": "Steam appid acma/indirme komutlari."},
    {"id": "spotify", "name": "Spotify Adapter", "category": "media", "enabled": True, "description": "Spotify arama ve muzik komutlari."},
    {"id": "screen_pilot", "name": "Screen Pilot", "category": "automation", "enabled": True, "description": "Ekran goruntusu ile klavye/mouse planlama."},
    {"id": "knowledge_base", "name": "Knowledge Base", "category": "productivity", "enabled": True, "description": "Yerel dosya bilgi kasasi."},
]


class PluginRegistry:
    """Store enabled/disabled state for modular JARWIS capabilities."""

    def __init__(self) -> None:
        self.path = data_dir() / "plugin_registry.json"

    def list(self) -> dict[str, Any]:
        """Return plugin registry."""
        items = self._load()
        return {"success": True, "plugins": items, "enabled": [item["id"] for item in items if item.get("enabled")]}

    def set_enabled(self, plugin_id: str, enabled: bool) -> dict[str, Any]:
        """Enable or disable one plugin registry entry."""
        items = self._load()
        for item in items:
            if item.get("id") == plugin_id:
                item["enabled"] = bool(enabled)
                item["updated_at"] = time.time()
                save_json(self.path, items)
                return {"success": True, "plugin": item}
        return {"success": False, "error": "plugin_not_found"}

    def _load(self) -> list[dict[str, Any]]:
        data = load_json(self.path, DEFAULT_PLUGINS)
        if not isinstance(data, list):
            return DEFAULT_PLUGINS
        known = {item.get("id"): item for item in data}
        for item in DEFAULT_PLUGINS:
            known.setdefault(item["id"], item)
        return list(known.values())

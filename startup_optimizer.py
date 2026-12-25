"""Windows startup item inventory and safe toggle support."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any

from jarwis_core import data_dir, load_json, save_json


IS_WINDOWS = sys.platform == "win32"
DISABLED_PREFIX = "__jarwis_disabled__"

if IS_WINDOWS:
    import winreg


class StartupOptimizer:
    """List and disable user-approved startup items with reversible backups."""

    def __init__(self) -> None:
        self.backup_path = data_dir() / "startup_optimizer_backups.json"

    def list_items(self) -> dict[str, Any]:
        """Return startup entries from registry and Startup folders."""
        items = []
        if IS_WINDOWS:
            items.extend(self._registry_items(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", "HKCU"))
            items.extend(self._registry_items(winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run", "HKLM"))
        items.extend(self._folder_items())
        return {"success": True, "items": items, "summary": self._summary(items)}

    def set_enabled(self, item_id: str, enabled: bool, dry_run: bool = True) -> dict[str, Any]:
        """Enable or disable a startup entry. HKLM changes may require admin."""
        item = next((row for row in self.list_items().get("items", []) if row.get("id") == item_id), None)
        if not item:
            return {"success": False, "error": "startup_item_not_found"}
        if dry_run:
            return {"success": True, "dry_run": True, "item": item, "enabled": bool(enabled)}
        if item.get("source") == "registry":
            return self._toggle_registry(item, enabled)
        if item.get("source") == "folder":
            return self._toggle_file(item, enabled)
        return {"success": False, "error": "unsupported_startup_item"}

    def _registry_items(self, hive: Any, subkey: str, hive_name: str) -> list[dict[str, Any]]:
        rows = []
        try:
            with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as key:
                index = 0
                while True:
                    try:
                        name, value, _kind = winreg.EnumValue(key, index)
                    except OSError:
                        break
                    enabled = not name.startswith(DISABLED_PREFIX)
                    clean_name = name.replace(DISABLED_PREFIX, "", 1)
                    rows.append({
                        "id": f"reg:{hive_name}:{clean_name}",
                        "name": clean_name,
                        "raw_name": name,
                        "command": str(value),
                        "enabled": enabled,
                        "source": "registry",
                        "hive": hive_name,
                        "subkey": subkey,
                        "impact": _impact(str(value)),
                    })
                    index += 1
        except OSError:
            pass
        return rows

    def _folder_items(self) -> list[dict[str, Any]]:
        folders = [
            Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\Startup",
            Path(os.environ.get("PROGRAMDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\Startup",
        ]
        rows = []
        for folder in folders:
            if not folder.exists():
                continue
            for path in folder.iterdir():
                if not path.is_file():
                    continue
                enabled = not path.name.endswith(".jarwis-disabled")
                name = path.name.replace(".jarwis-disabled", "")
                rows.append({"id": f"file:{path}", "name": name, "path": str(path), "enabled": enabled, "source": "folder", "impact": _impact(path.name)})
        return rows

    def _toggle_registry(self, item: dict[str, Any], enabled: bool) -> dict[str, Any]:
        hive = winreg.HKEY_CURRENT_USER if item.get("hive") == "HKCU" else winreg.HKEY_LOCAL_MACHINE
        access = winreg.KEY_SET_VALUE | winreg.KEY_READ
        old_name = str(item.get("raw_name") or item.get("name"))
        new_name = str(item.get("name") or old_name)
        if not enabled:
            new_name = DISABLED_PREFIX + new_name
        try:
            with winreg.OpenKey(hive, str(item.get("subkey")), 0, access) as key:
                value, kind = winreg.QueryValueEx(key, old_name)
                winreg.SetValueEx(key, new_name, 0, kind, value)
                if old_name != new_name:
                    winreg.DeleteValue(key, old_name)
            self._backup(item, enabled)
            return {"success": True, "item": item, "enabled": bool(enabled)}
        except PermissionError:
            return {"success": False, "error": "admin_required"}
        except OSError as exc:
            return {"success": False, "error": type(exc).__name__}

    def _toggle_file(self, item: dict[str, Any], enabled: bool) -> dict[str, Any]:
        path = Path(str(item.get("path") or ""))
        target = Path(str(path).replace(".jarwis-disabled", "")) if enabled else Path(str(path) + ".jarwis-disabled")
        try:
            path.rename(target)
            self._backup(item, enabled)
            return {"success": True, "from": str(path), "to": str(target), "enabled": bool(enabled)}
        except OSError as exc:
            return {"success": False, "error": type(exc).__name__}

    def _backup(self, item: dict[str, Any], enabled: bool) -> None:
        rows = load_json(self.backup_path, [])
        rows = rows if isinstance(rows, list) else []
        rows.insert(0, {"timestamp": time.time(), "item": item, "enabled": bool(enabled)})
        save_json(self.backup_path, rows[:200])

    def _summary(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        enabled = [item for item in items if item.get("enabled")]
        high = [item for item in enabled if item.get("impact") == "high"]
        return {"total": len(items), "enabled": len(enabled), "high_impact": len(high), "suggest_disable": [item for item in high[:8]]}


def _impact(command: str) -> str:
    lowered = command.lower()
    high_terms = ("adobe", "onedrive", "teams", "discord", "steam", "epic", "launcher", "updater", "spotify")
    medium_terms = ("java", "office", "edge", "chrome")
    if any(term in lowered for term in high_terms):
        return "high"
    if any(term in lowered for term in medium_terms):
        return "medium"
    return "low"

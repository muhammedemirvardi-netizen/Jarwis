"""Small JSON settings store for non-secret JARWIS preferences."""

from __future__ import annotations

import json
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

from jarwis_core import data_dir


DEFAULT_SETTINGS: dict[str, Any] = {
    "first_run_done": False,
    "created_at": None,
    "updated_at": None,
    "ui": {
        "open_config_on_first_run": True,
    },
    "features": {
        "confirm_high_risk_actions": True,
        "action_log_enabled": True,
    },
}


def settings_path() -> Path:
    base = data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / "settings.json"


def load_settings() -> dict[str, Any]:
    path = settings_path()
    if not path.exists():
        settings = deepcopy(DEFAULT_SETTINGS)
        now = time.time()
        settings["created_at"] = now
        settings["updated_at"] = now
        save_settings(settings)
        return settings
    try:
        with path.open("r", encoding="utf-8") as f:
            loaded = json.load(f)
    except (OSError, json.JSONDecodeError):
        loaded = {}
    return _merge_defaults(loaded)


def save_settings(settings: dict[str, Any]) -> dict[str, Any]:
    merged = _merge_defaults(settings)
    now = time.time()
    merged["created_at"] = merged.get("created_at") or now
    merged["updated_at"] = now
    path = settings_path()
    with path.open("w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    return merged


def update_settings(patch: dict[str, Any]) -> dict[str, Any]:
    current = load_settings()
    merged = _deep_update(current, patch)
    return save_settings(merged)


def mark_first_run_done() -> dict[str, Any]:
    return update_settings({"first_run_done": True})


def _merge_defaults(settings: dict[str, Any]) -> dict[str, Any]:
    base = deepcopy(DEFAULT_SETTINGS)
    return _deep_update(base, settings if isinstance(settings, dict) else {})


def _deep_update(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = _deep_update(base[key], value)
        else:
            base[key] = value
    return base

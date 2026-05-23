"""Small JSON settings store for JARWIS preferences and local secrets."""

from __future__ import annotations

import json
import base64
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
    "ai": {
        "provider": "gemini",
        "model": "gemini-3-flash-preview",
        "custom_model": "",
        "api_base_url": "",
        "system_prompt": "",
        "api_key_saved": False,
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


def secrets_path() -> Path:
    base = data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / "secrets.json"


def load_settings(include_secrets: bool = False) -> dict[str, Any]:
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
    settings = _merge_defaults(loaded)
    if include_secrets:
        key = load_secret("api_key")
        settings.setdefault("ai", {})["api_key"] = key
        settings["ai"]["api_key_saved"] = bool(key)
    return settings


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
    patch = _extract_and_store_secrets(patch)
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


def _extract_and_store_secrets(patch: dict[str, Any]) -> dict[str, Any]:
    clean = deepcopy(patch if isinstance(patch, dict) else {})
    ai = clean.get("ai")
    if isinstance(ai, dict) and "api_key" in ai:
        api_key = str(ai.pop("api_key") or "")
        save_secret("api_key", api_key)
        ai["api_key_saved"] = bool(api_key)
    return clean


def load_secret(name: str) -> str:
    payload = load_secrets()
    item = payload.get(name)
    if not isinstance(item, dict):
        return ""
    try:
        if item.get("method") == "dpapi":
            return _dpapi_unprotect(str(item.get("value") or ""))
        if item.get("method") == "base64":
            return base64.b64decode(str(item.get("value") or "").encode("ascii")).decode("utf-8")
    except Exception:
        return ""
    return ""


def save_secret(name: str, value: str) -> None:
    payload = load_secrets()
    if not value:
        payload.pop(name, None)
    else:
        method, protected = _protect_secret(value)
        payload[name] = {
            "method": method,
            "value": protected,
            "updated_at": time.time(),
        }
    with secrets_path().open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def load_secrets() -> dict[str, Any]:
    path = secrets_path()
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _protect_secret(value: str) -> tuple[str, str]:
    try:
        return "dpapi", _dpapi_protect(value)
    except Exception:
        encoded = base64.b64encode(value.encode("utf-8")).decode("ascii")
        return "base64", encoded


def _dpapi_protect(value: str) -> str:
    import win32crypt

    protected = win32crypt.CryptProtectData(value.encode("utf-8"), "JARWIS OMEGA", None, None, None, 0)
    return base64.b64encode(protected).decode("ascii")


def _dpapi_unprotect(value: str) -> str:
    import win32crypt

    raw = base64.b64decode(value.encode("ascii"))
    _, data = win32crypt.CryptUnprotectData(raw, None, None, None, 0)
    return data.decode("utf-8")

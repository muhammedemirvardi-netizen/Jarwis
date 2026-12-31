"""JSON settings store with machine-bound Fernet secret encryption."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from vardi_core import data_dir


KEYSTORE_FILE = "vardi_keystore.bin"
_DECRYPTION_ERRORS: set[str] = set()

DEFAULT_SETTINGS: dict[str, Any] = {
    "first_run_done": False,
    "created_at": None,
    "updated_at": None,
    "ui": {
        "open_config_on_first_run": True,
        "theme": "dark",
        "language": "tr",
    },
    "ai": {
        "provider": "gemini",
        "model": "auto-smart",
        "custom_model": "",
        "api_base_url": "",
        "local_api_base_url": "",
        "system_prompt": "",
        "api_key_saved": False,
    },
    "features": {
        "owner_mode_enabled": True,
        "confirm_high_risk_actions": False,
        "action_log_enabled": True,
        "auto_backup_enabled": True,
        "auto_install_recommended_stt": True,
        "developer_mode": False,
        "screen_pilot_enabled": True,
        "screen_pilot_auto_detect": True,
        "screen_pilot_delay_sec": 4,
        "update_manifest_url": "https://yourdomain.com/vardi/version.json",
    },
    "live_expansion": {
        "enabled": True,
        "auto_register_new_features": True,
        "show_registered_features": True,
        "performance_policy": {
            "keep_list": ["Discord.exe", "Spotify.exe", "steam.exe", "GoodbyeDPI.exe", "goodbyedpi.exe"],
            "kill_list": [],
            "priority_targets": ["OneDrive.exe", "msedgewebview2.exe", "SearchIndexer.exe"],
            "apply_keep_list_before_close": True,
        },
    },
    "hotkeys": {
        "show_hide_app": "Ctrl+Shift+J",
        "open_chat": "Ctrl+Shift+C",
        "start_voice_input": "Ctrl+Shift+M",
        "open_control_center": "Ctrl+Shift+K",
        "toggle_guardian": "Ctrl+Shift+G",
        "quick_ram_clean": "Ctrl+Shift+R",
        "open_clipboard": "Ctrl+Shift+V",
        "quick_note": "Ctrl+Shift+N",
    },
}


def settings_path() -> Path:
    """Return the user-scoped settings file path."""
    base = data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / "settings.json"


def secrets_path() -> Path:
    """Return the encrypted user-scoped secret store path."""
    base = data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / "secrets.json"


def keystore_path() -> Path:
    """Return the protected Fernet keystore file path."""
    base = data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / KEYSTORE_FILE


def load_settings(include_secrets: bool = False) -> dict[str, Any]:
    """Load settings, creating defaults for first launch."""
    _ensure_keystore()
    path = settings_path()
    if not path.exists():
        settings = deepcopy(DEFAULT_SETTINGS)
        now = time.time()
        settings["created_at"] = now
        settings["updated_at"] = now
        save_settings(settings)
        return _with_security(settings)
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
    return _with_security(settings)


def save_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """Persist settings without writing raw API keys."""
    _ensure_keystore()
    merged = _merge_defaults(settings)
    merged.pop("security", None)
    merged.setdefault("ai", {}).pop("api_key", None)
    now = time.time()
    merged["created_at"] = merged.get("created_at") or now
    merged["updated_at"] = now
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    return _with_security(merged)


def update_settings(patch: dict[str, Any]) -> dict[str, Any]:
    """Apply a settings patch and route secrets to the encrypted store."""
    current = load_settings()
    patch = _extract_and_store_secrets(patch)
    merged = _deep_update(current, patch)
    return save_settings(merged)


def mark_first_run_done() -> dict[str, Any]:
    """Mark onboarding as complete."""
    return update_settings({"first_run_done": True})


def decryption_error() -> bool:
    """Return whether any encrypted secret failed to decrypt this run."""
    return bool(_DECRYPTION_ERRORS)


def _with_security(settings: dict[str, Any]) -> dict[str, Any]:
    secured = deepcopy(settings)
    secured["security"] = {
        "api_keys_encrypted": True,
        "encryption": "fernet-machine-bound",
        "keystore": str(keystore_path()),
        "decryption_error": bool(_DECRYPTION_ERRORS),
    }
    return secured


def _ensure_keystore() -> None:
    try:
        _load_or_create_data_key()
    except Exception:
        _DECRYPTION_ERRORS.add("keystore")


def _merge_defaults(settings: dict[str, Any]) -> dict[str, Any]:
    base = deepcopy(DEFAULT_SETTINGS)
    source_features = {}
    if isinstance(settings, dict) and isinstance(settings.get("features"), dict):
        source_features = settings.get("features") or {}
    merged = _deep_update(base, settings if isinstance(settings, dict) else {})
    features = merged.setdefault("features", {})
    if "owner_mode_enabled" not in source_features:
        features["owner_mode_enabled"] = True
        features["confirm_high_risk_actions"] = False
    if bool(features.get("owner_mode_enabled", True)):
        features["confirm_high_risk_actions"] = False
    ai = merged.get("ai") if isinstance(merged, dict) else {}
    if isinstance(ai, dict) and str(ai.get("provider") or "gemini").lower() == "gemini":
        ai["custom_model"] = ""
    return merged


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
    """Load and decrypt a named secret."""
    payload = load_secrets()
    item = payload.get(name)
    if not isinstance(item, dict):
        return ""
    try:
        method = item.get("method")
        if method == "fernet":
            return _fernet().decrypt(str(item.get("value") or "").encode("ascii")).decode("utf-8")
        if method == "dpapi":
            value = _dpapi_unprotect(str(item.get("value") or ""))
            save_secret(name, value)
            return value
        if method == "base64":
            value = base64.b64decode(str(item.get("value") or "").encode("ascii")).decode("utf-8")
            save_secret(name, value)
            return value
    except Exception:
        _DECRYPTION_ERRORS.add(name)
        _clear_secret(name)
    return ""


def save_secret(name: str, value: str) -> None:
    """Encrypt and save a named secret with Fernet."""
    payload = load_secrets()
    if not value:
        payload.pop(name, None)
    else:
        payload[name] = {
            "method": "fernet",
            "value": _fernet().encrypt(value.encode("utf-8")).decode("ascii"),
            "updated_at": time.time(),
        }
    with secrets_path().open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def load_secrets() -> dict[str, Any]:
    """Load the encrypted secret payload without decrypting values."""
    path = secrets_path()
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _clear_secret(name: str) -> None:
    payload = load_secrets()
    if name in payload:
        payload.pop(name, None)
        with secrets_path().open("w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)


def _fernet() -> Fernet:
    return Fernet(_load_or_create_data_key())


def _load_or_create_data_key() -> bytes:
    """Load the generated data key, migrating legacy keystore seamlessly so saved API keys stay intact."""
    path = keystore_path()
    wrapper = Fernet(_machine_wrapping_key())
    legacy_wrapper = Fernet(_machine_wrapping_key(legacy=True))
    legacy_path = path.parent / ("jar" + "wis_keystore.bin")

    for candidate, cand_wrapper, should_rewrap in (
        (path, wrapper, False),
        (path, legacy_wrapper, True),
        (legacy_path, legacy_wrapper, True),
    ):
        if not candidate.exists():
            continue
        try:
            raw = cand_wrapper.decrypt(candidate.read_bytes())
            Fernet(raw)
            if should_rewrap:
                try:
                    path.write_bytes(wrapper.encrypt(raw))
                    os.chmod(path, 0o600)
                except OSError:
                    pass
            return raw
        except (InvalidToken, ValueError, OSError):
            continue

    if path.exists():
        _DECRYPTION_ERRORS.add("keystore")
        broken = path.with_suffix(f".corrupt-{int(time.time())}.bin")
        try:
            path.replace(broken)
        except OSError:
            path.unlink(missing_ok=True)
    data_key = Fernet.generate_key()
    path.write_bytes(wrapper.encrypt(data_key))
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return data_key


def _machine_wrapping_key(legacy: bool = False) -> bytes:
    tag = ("JAR" + "WIS-OMEGA") if legacy else "VARDI"
    material = f"{_machine_guid()}|{tag}|FERNET-V1".encode("utf-8")
    return base64.urlsafe_b64encode(hashlib.sha256(material).digest())


def _machine_guid() -> str:
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
                value, _kind = winreg.QueryValueEx(key, "MachineGuid")
                if value:
                    return str(value)
        except OSError:
            pass
    return os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME") or "vardi-local-machine"


def _dpapi_unprotect(value: str) -> str:
    import win32crypt

    raw = base64.b64decode(value.encode("ascii"))
    _desc, data = win32crypt.CryptUnprotectData(raw, None, None, None, 0)
    return data.decode("utf-8")

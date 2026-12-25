"""Persistent chat history store for the local JARWIS WebHUD."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from jarwis_core import data_dir


MAX_SESSIONS = 40
MAX_MESSAGES_PER_SESSION = 120
MAX_CONTENT_CHARS = 12_000
VALID_ROLES = {"user", "assistant", "system"}

_LOCK = threading.RLock()


def chat_history_path() -> Path:
    base = data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / "chat_history.json"


def load_chat_history() -> dict[str, Any]:
    with _LOCK:
        path = chat_history_path()
        if not path.exists():
            return _empty_history()
        try:
            with path.open("r", encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, json.JSONDecodeError):
            return _empty_history()
        return _sanitize_history(payload)


def save_chat_history(payload: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        history = _sanitize_history(payload)
        history["updated_at"] = time.time()
        path = chat_history_path()
        tmp_path = path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
        return history


def merge_chat_history(payload: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        current = load_chat_history()
        incoming = _sanitize_history(payload)
        sessions: dict[str, dict[str, Any]] = {item["id"]: item for item in current.get("sessions", [])}
        for session in incoming.get("sessions", []):
            existing = sessions.get(session["id"])
            if not existing:
                sessions[session["id"]] = session
                continue
            existing_messages = _merge_messages(existing.get("messages", []), session.get("messages", []))
            newer = session if float(session.get("updated_at") or 0) >= float(existing.get("updated_at") or 0) else existing
            sessions[session["id"]] = {
                "id": session["id"],
                "title": newer.get("title") or existing.get("title") or "Yeni Sohbet",
                "messages": existing_messages,
                "created_at": min(
                    _safe_timestamp(existing.get("created_at"), time.time()),
                    _safe_timestamp(session.get("created_at"), time.time()),
                ),
                "updated_at": max(
                    _safe_timestamp(existing.get("updated_at"), time.time()),
                    _safe_timestamp(session.get("updated_at"), time.time()),
                ),
            }
        active_chat_id = str(incoming.get("active_chat_id") or current.get("active_chat_id") or "").strip()
        merged = {
            "version": 1,
            "active_chat_id": active_chat_id,
            "sessions": list(sessions.values()),
            "created_at": min(
                _safe_timestamp(current.get("created_at"), time.time()),
                _safe_timestamp(incoming.get("created_at"), time.time()),
            ),
            "updated_at": time.time(),
        }
        return save_chat_history(merged)


def _empty_history() -> dict[str, Any]:
    now = time.time()
    return {
        "version": 1,
        "active_chat_id": "",
        "sessions": [],
        "created_at": now,
        "updated_at": now,
    }


def _sanitize_history(payload: Any) -> dict[str, Any]:
    now = time.time()
    raw = payload if isinstance(payload, dict) else {}
    sessions = [_sanitize_session(item, now) for item in raw.get("sessions", []) if isinstance(item, dict)]
    sessions = [item for item in sessions if item]
    sessions.sort(key=lambda item: float(item.get("updated_at") or 0), reverse=True)
    sessions = sessions[:MAX_SESSIONS]

    active_chat_id = str(raw.get("active_chat_id") or "").strip()
    if active_chat_id and not any(item["id"] == active_chat_id for item in sessions):
        active_chat_id = ""

    created_at = _safe_timestamp(raw.get("created_at"), now)
    return {
        "version": 1,
        "active_chat_id": active_chat_id,
        "sessions": sessions,
        "created_at": created_at,
        "updated_at": _safe_timestamp(raw.get("updated_at"), now),
    }


def _sanitize_session(raw: dict[str, Any], fallback_ts: float) -> dict[str, Any]:
    session_id = _safe_id(raw.get("id"))
    title = _clean_text(raw.get("title"), 120) or "Yeni Sohbet"
    messages = [_sanitize_message(item, fallback_ts) for item in raw.get("messages", []) if isinstance(item, dict)]
    messages = [item for item in messages if item]
    messages = messages[-MAX_MESSAGES_PER_SESSION:]
    created_at = _safe_timestamp(raw.get("created_at"), fallback_ts)
    updated_at = _safe_timestamp(raw.get("updated_at"), messages[-1]["created_at"] if messages else created_at)
    return {
        "id": session_id,
        "title": title,
        "messages": messages,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def _sanitize_message(raw: dict[str, Any], fallback_ts: float) -> dict[str, Any]:
    role = str(raw.get("role") or "").strip().lower()
    if role not in VALID_ROLES:
        return {}
    content = _clean_text(raw.get("content"), MAX_CONTENT_CHARS)
    if not content:
        return {}
    message = {
        "role": role,
        "content": content,
        "created_at": _safe_timestamp(raw.get("created_at"), fallback_ts),
    }
    source = _clean_text(raw.get("source"), 40)
    if source:
        message["source"] = source
    return message


def _merge_messages(*message_groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for group in message_groups:
        for raw in group:
            message = _sanitize_message(raw, time.time()) if isinstance(raw, dict) else {}
            if not message:
                continue
            key = f"{message.get('role')}|{message.get('created_at'):.3f}|{message.get('content')}"
            merged[key] = message
    return sorted(merged.values(), key=lambda item: float(item.get("created_at") or 0))[-MAX_MESSAGES_PER_SESSION:]


def _safe_id(value: Any) -> str:
    text = str(value or "").strip()
    if 8 <= len(text) <= 80 and all(ch.isalnum() or ch in "-_" for ch in text):
        return text
    return f"chat_{uuid.uuid4().hex}"


def _clean_text(value: Any, limit: int) -> str:
    text = str(value or "").replace("\x00", "").strip()
    if len(text) > limit:
        return text[:limit]
    return text


def _safe_timestamp(value: Any, fallback: float) -> float:
    try:
        ts = float(value)
    except (TypeError, ValueError):
        return float(fallback)
    if ts <= 0 or ts > time.time() + 86_400:
        return float(fallback)
    return ts

"""Smart AI model routing for JARWIS.

The router keeps one saved API key while choosing a lighter or stronger Gemini
model per task, then provides ordered fallback candidates for quota/model errors.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Iterable


_HEALTH_LOCK = threading.Lock()
_FAILED_MODELS: dict[str, float] = {}
_PREFERRED_MODELS: dict[str, str] = {}


AUTO_MODEL = "auto-smart"

DAILY_CANDIDATES = (
    "gemini-2.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
    "gemini-2.0-flash",
)

POWER_CANDIDATES = (
    "gemini-2.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
    "gemini-2.5-pro",
    "gemini-2.0-flash",
)

VISION_CANDIDATES = (
    "gemini-2.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
    "gemini-2.0-flash",
)

STABLE_FALLBACKS = (
    "gemini-2.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.0-flash",
)

MODEL_ALIASES = {
    "": AUTO_MODEL,
    "auto": AUTO_MODEL,
    "auto-smart": AUTO_MODEL,
    "gemini-auto": AUTO_MODEL,
    "gemini smart": AUTO_MODEL,
    "gemini-3.0-flash": "gemini-3-flash",
    "gemini-3.0-flash-preview": "gemini-3-flash-preview",
    "gemini-3-pro": "gemini-3.1-pro",
    "gemini-3.1-pro-preview": "gemini-3.1-pro-preview",
}

POWER_PATTERNS = re.compile(
    r"\b("
    r"kod|code|python|javascript|typescript|react|html|css|sql|fastapi|pyqt|debug|traceback|hata|"
    r"bug|refactor|optimi[sz]e|mimari|architecture|compile|build|test|regex|api|endpoint|"
    r"analiz|analysis|rapor|plan|diagnose|te[şs]his|bilgisayar[ıi]m neden yava[şs]"
    r")\b",
    re.IGNORECASE,
)


def normalize_model(model: str | None) -> str:
    """Return a canonical internal model id."""
    value = str(model or "").strip()
    key = value.lower().replace("_", "-")
    return MODEL_ALIASES.get(key, value or AUTO_MODEL)


def classify_task(system_prompt: str = "", user_prompt: str = "", task_type: str | None = None) -> str:
    """Classify the task into daily, power, or vision routing lanes."""
    explicit = str(task_type or "").strip().lower()
    if explicit in {"daily", "power", "vision"}:
        return explicit
    text = f"{system_prompt}\n{user_prompt}".lower()
    if "screenshot" in text or "ekran" in text or "görüntü" in text or "goruntu" in text:
        return "vision"
    if len(user_prompt) > 2200 or POWER_PATTERNS.search(text):
        return "power"
    return "daily"


def gemini_candidates(
    configured_model: str | None,
    custom_model: str | None = "",
    system_prompt: str = "",
    user_prompt: str = "",
    task_type: str | None = None,
) -> list[str]:
    """Return ordered Gemini model ids for the current task and fallback chain."""
    custom = str(custom_model or "").strip()
    configured = normalize_model(configured_model)
    lane = classify_task(system_prompt, user_prompt, task_type)
    if custom and configured != AUTO_MODEL:
        base = _unique([custom, configured, *STABLE_FALLBACKS])
    elif configured and configured != AUTO_MODEL:
        tail = POWER_CANDIDATES if lane in {"power", "vision"} else DAILY_CANDIDATES
        base = _unique([configured, *tail, *STABLE_FALLBACKS])
    elif lane == "vision":
        base = _unique([*VISION_CANDIDATES, *POWER_CANDIDATES, *STABLE_FALLBACKS])
    elif lane == "power":
        base = _unique([*POWER_CANDIDATES, *DAILY_CANDIDATES, *STABLE_FALLBACKS])
    else:
        base = _unique([*DAILY_CANDIDATES, *POWER_CANDIDATES, *STABLE_FALLBACKS])

    return _apply_health_order(base, lane, promote_preferred=(configured == AUTO_MODEL and not custom))


def mark_model_failed(model: str, status_code: int = 404, ttl_sec: float | None = None) -> None:
    """Temporarily demote a model that returned a fallbackable error (404/429/503)."""
    norm = normalize_model(model)
    if not norm or norm == AUTO_MODEL:
        return
    if ttl_sec is None:
        ttl_sec = 90.0 if status_code in {429, 503} else 600.0
    expiry = time.monotonic() + max(5.0, float(ttl_sec))
    with _HEALTH_LOCK:
        _FAILED_MODELS[norm] = expiry
        for lane_key, pref in list(_PREFERRED_MODELS.items()):
            if pref == norm:
                _PREFERRED_MODELS.pop(lane_key, None)


def mark_model_succeeded(model: str, lane: str = "daily") -> None:
    """Remember a working model for fast subsequent routing."""
    norm = normalize_model(model)
    if not norm or norm == AUTO_MODEL:
        return
    with _HEALTH_LOCK:
        _FAILED_MODELS.pop(norm, None)
        if lane:
            _PREFERRED_MODELS[str(lane)] = norm


def reset_model_health() -> None:
    """Clear cached model health (e.g. when API key or settings change)."""
    with _HEALTH_LOCK:
        _FAILED_MODELS.clear()
        _PREFERRED_MODELS.clear()


def _apply_health_order(candidates: list[str], lane: str, promote_preferred: bool = True) -> list[str]:
    now = time.monotonic()
    with _HEALTH_LOCK:
        expired = [m for m, exp in _FAILED_MODELS.items() if exp <= now]
        for m in expired:
            _FAILED_MODELS.pop(m, None)
        failed = set(_FAILED_MODELS.keys())
        preferred = _PREFERRED_MODELS.get(lane) if promote_preferred else None

    healthy = [m for m in candidates if m not in failed]
    demoted = [m for m in candidates if m in failed]
    if preferred and preferred in healthy:
        healthy = [preferred] + [m for m in healthy if m != preferred]
    return healthy + demoted


def model_error_is_fallbackable(status: int, body: str = "") -> bool:
    """Return True when trying the next candidate is safer than surfacing error."""
    text = str(body or "").lower()
    if status in {404, 429, 503}:
        return True
    if status == 403 and any(token in text for token in ("quota", "rate", "limit", "resource_exhausted")):
        return True
    if status == 400 and any(token in text for token in ("not found", "not supported", "model", "invalid")):
        return True
    return False


def display_strategy(configured_model: str | None = None) -> str:
    """Return a short user-facing strategy label."""
    model = normalize_model(configured_model)
    if model == AUTO_MODEL:
        return "Akıllı Gemini: günlükte 3.1 Flash Lite, ağır işte 3.5 Flash, limitte Pro/Flash fallback"
    return model


def _unique(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    rows: list[str] = []
    for item in items:
        value = normalize_model(item)
        if not value or value == AUTO_MODEL or value in seen:
            continue
        seen.add(value)
        rows.append(value)
    return rows

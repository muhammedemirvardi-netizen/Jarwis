"""Small non-streaming AI client used by backend feature modules."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from typing import Any

try:
    import requests
    _HTTP_SESSION: requests.Session | None = requests.Session()
except Exception:
    requests = None  # type: ignore[assignment]
    _HTTP_SESSION = None

from model_router import (
    classify_task,
    gemini_candidates,
    mark_model_failed,
    mark_model_succeeded,
    model_error_is_fallbackable,
)
from settings_store import load_settings


def generate_text(system_prompt: str, user_prompt: str, timeout: int = 45, task_type: str | None = None) -> str:
    """Generate one complete text response with the configured AI provider."""
    settings = load_settings(include_secrets=True)
    ai = settings.get("ai", {}) if isinstance(settings, dict) else {}
    provider = str(ai.get("provider") or "gemini")
    model = str(ai.get("custom_model") or ai.get("model") or "gemini-2.0-flash")
    configured_model = str(ai.get("model") or "")
    custom_model = str(ai.get("custom_model") or "")
    api_key = str(ai.get("api_key") or "")
    base_url = str(ai.get("api_base_url") or "").rstrip("/")
    if provider == "local":
        api_key = ""
        base_url = _normalize_local_api_base(str(ai.get("local_api_base_url") or ""))
        if not base_url:
            raise RuntimeError("local_api_base_url_missing")
    elif not api_key:
        raise RuntimeError("api_key_missing")
    if provider == "gemini":
        return _generate_gemini_with_fallback(api_key, configured_model or model, custom_model, system_prompt, user_prompt, timeout, task_type)
    if provider == "anthropic":
        return _generate_anthropic(api_key, model, system_prompt, user_prompt, timeout)
    extra_body = {"chat_template_kwargs": {"enable_thinking": False}} if provider == "local" else None
    return _generate_openai_compatible(
        api_key,
        model,
        base_url or _provider_base_url(provider),
        system_prompt,
        user_prompt,
        timeout,
        extra_body=extra_body,
    )


def generate_vision(
    system_prompt: str,
    user_prompt: str,
    image_bytes: bytes,
    mime_type: str = "image/jpeg",
    timeout: int = 45,
) -> str:
    """Analyze an image with the configured AI provider."""
    settings = load_settings(include_secrets=True)
    ai = settings.get("ai", {}) if isinstance(settings, dict) else {}
    provider = str(ai.get("provider") or "gemini")
    model = str(ai.get("custom_model") or ai.get("model") or "gemini-2.0-flash")
    configured_model = str(ai.get("model") or "")
    custom_model = str(ai.get("custom_model") or "")
    api_key = str(ai.get("api_key") or "")
    base_url = str(ai.get("api_base_url") or "").rstrip("/")
    if provider == "local":
        api_key = ""
        base_url = _normalize_local_api_base(str(ai.get("local_api_base_url") or ""))
        if not base_url:
            raise RuntimeError("local_api_base_url_missing")
    elif not api_key:
        raise RuntimeError("api_key_missing")

    b64 = base64.b64encode(image_bytes).decode("ascii")
    if provider == "gemini":
        models = gemini_candidates(configured_model or model, custom_model, system_prompt, user_prompt, "vision")
        last_error: Exception | None = None
        for index, cand in enumerate(models):
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{cand}:generateContent?key={api_key}"
                body = {
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{
                        "role": "user",
                        "parts": [
                            {"text": user_prompt},
                            {"inline_data": {"mime_type": mime_type or "image/jpeg", "data": b64}},
                        ],
                    }],
                    "generationConfig": {"temperature": 0.25, "maxOutputTokens": 1600},
                }
                data = _post_json(url, body, {}, min(timeout, 12))
                parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
                mark_model_succeeded(cand, "vision")
                return "".join(str(part.get("text") or "") for part in parts).strip()
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")
                last_error = RuntimeError(f"Gemini {exc.code} ({cand}): {err_body}")
                if model_error_is_fallbackable(exc.code, err_body):
                    mark_model_failed(cand, exc.code)
                    if index < len(models) - 1:
                        continue
                raise last_error from exc
            except Exception as exc:
                last_error = RuntimeError(f"Gemini timeout/net ({cand}): {exc}")
                mark_model_failed(cand, 504)
                if index < len(models) - 1:
                    continue
                raise last_error from exc
        if last_error:
            raise last_error
        raise RuntimeError("no_gemini_vision_candidates")

    if provider == "anthropic":
        body = {
            "model": model,
            "max_tokens": 1600,
            "temperature": 0.25,
            "system": system_prompt,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": mime_type or "image/jpeg", "data": b64}},
                    {"type": "text", "text": user_prompt},
                ],
            }],
        }
        data = _post_json(
            "https://api.anthropic.com/v1/messages",
            body,
            {"x-api-key": api_key, "anthropic-version": "2023-06-01"},
            timeout,
        )
        return "".join(str(part.get("text") or "") for part in data.get("content", []) if isinstance(part, dict)).strip()

    # OpenAI-compatible vision
    url = f"{(base_url or _provider_base_url(provider)).rstrip('/')}/chat/completions"
    body = {
        "model": model,
        "temperature": 0.25,
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type or 'image/jpeg'};base64,{b64}"}},
                ],
            },
        ],
    }
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    data = _post_json(url, body, headers, timeout)
    return str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()


def _generate_gemini_with_fallback(
    api_key: str,
    configured_model: str,
    custom_model: str,
    system_prompt: str,
    user_prompt: str,
    timeout: int,
    task_type: str | None,
) -> str:
    """Try the smart Gemini route, then fallback on missing/quota-limited models."""
    last_error: Exception | None = None
    lane = classify_task(system_prompt, user_prompt, task_type)
    models = gemini_candidates(configured_model, custom_model, system_prompt, user_prompt, task_type)
    for index, model in enumerate(models):
        try:
            text = _generate_gemini(api_key, model, system_prompt, user_prompt, min(timeout, 12))
            mark_model_succeeded(model, lane)
            return text
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            last_error = RuntimeError(f"Gemini {exc.code} ({model}): {body}")
            if model_error_is_fallbackable(exc.code, body):
                mark_model_failed(model, exc.code)
                if index < len(models) - 1:
                    continue
            raise last_error from exc
        except Exception as exc:
            last_error = RuntimeError(f"Gemini timeout/net ({model}): {exc}")
            mark_model_failed(model, 504)
            if index < len(models) - 1:
                continue
            raise last_error from exc
    if last_error:
        raise last_error
    raise RuntimeError("no_gemini_model_candidates")


def _generate_gemini(api_key: str, model: str, system_prompt: str, user_prompt: str, timeout: int) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    body = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.25, "maxOutputTokens": 1600},
    }
    data = _post_json(url, body, {}, timeout)
    parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
    return "".join(str(part.get("text") or "") for part in parts).strip()


def _generate_openai_compatible(
    api_key: str,
    model: str,
    base_url: str,
    system_prompt: str,
    user_prompt: str,
    timeout: int,
    extra_body: dict[str, Any] | None = None,
) -> str:
    url = f"{base_url.rstrip('/')}/chat/completions"
    body = {
        "model": model,
        "temperature": 0.25,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if extra_body:
        body.update(extra_body)
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    data = _post_json(url, body, headers, timeout)
    return str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()


def _normalize_local_api_base(base_url: str) -> str:
    """Normalize a local OpenAI-compatible endpoint so callers can enter its host or /v1 base."""
    base = str(base_url or "").strip().rstrip("/")
    completion_suffix = "/chat/completions"
    if base.lower().endswith(completion_suffix):
        base = base[:-len(completion_suffix)].rstrip("/")
    version = base.rsplit("/", 1)[-1].lower()
    if not (version.startswith("v") and version[1:].isdigit()):
        base += "/v1"
    return base


def _generate_anthropic(api_key: str, model: str, system_prompt: str, user_prompt: str, timeout: int) -> str:
    body = {
        "model": model,
        "max_tokens": 1600,
        "temperature": 0.25,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_prompt}],
    }
    data = _post_json(
        "https://api.anthropic.com/v1/messages",
        body,
        {"x-api-key": api_key, "anthropic-version": "2023-06-01"},
        timeout,
    )
    return "".join(str(part.get("text") or "") for part in data.get("content", []) if isinstance(part, dict)).strip()


def _post_json(url: str, body: dict[str, Any], headers: dict[str, str], timeout: int) -> dict[str, Any]:
    if _HTTP_SESSION is not None:
        resp = _HTTP_SESSION.post(url, json=body, headers={"Content-Type": "application/json", **headers}, timeout=timeout)
        if resp.status_code >= 400:
            raise urllib.error.HTTPError(url, resp.status_code, resp.reason or "", resp.headers, fp=None if not resp.content else __import__("io").BytesIO(resp.content))
        return resp.json()
    payload = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=payload, method="POST", headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def _provider_base_url(provider: str) -> str:
    mapping = {
        "openai": "https://api.openai.com/v1",
        "groq": "https://api.groq.com/openai/v1",
        "xai": "https://api.x.ai/v1",
        "mistral": "https://api.mistral.ai/v1",
        "deepseek": "https://api.deepseek.com/v1",
        "together": "https://api.together.xyz/v1",
        "openrouter": "https://openrouter.ai/api/v1",
        "fireworks": "https://api.fireworks.ai/inference/v1",
        "perplexity": "https://api.perplexity.ai",
        "cerebras": "https://api.cerebras.ai/v1",
        "sambanova": "https://api.sambanova.ai/v1",
        "novita": "https://api.novita.ai/v3/openai",
        "nvidia": "https://integrate.api.nvidia.com/v1",
        "local": "",
    }
    return mapping.get(provider, "https://api.openai.com/v1")

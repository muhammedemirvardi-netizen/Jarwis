"""
JARWIS — API Engine
Gemini, OpenAI ve Anthropic için streaming API çağrıları.
"""

import json
import threading
import urllib.request
import urllib.error

from model_router import AUTO_MODEL, gemini_candidates, model_error_is_fallbackable


class APIEngine:
    PROVIDERS = {
        "gemini":    [AUTO_MODEL],
        "openai":    ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo"],
        "anthropic": ["claude-opus-4-5", "claude-sonnet-4-5", "claude-haiku-3-5"],
    }

    def __init__(self):
        self.provider = "gemini"
        self.model    = AUTO_MODEL
        self.api_key  = ""
        self.system_prompt = ""
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def reset_cancel(self):
        self._cancel.clear()

    # ── Ana generate metodu ──────────────────────────────────
    def generate_stream(self, history: list, on_token, on_done, on_error):
        """Background thread'de streaming yanıt üretir."""
        self._cancel.clear()
        t = threading.Thread(
            target=self._run_stream,
            args=(history, on_token, on_done, on_error),
            daemon=True
        )
        t.start()

    def _run_stream(self, history, on_token, on_done, on_error):
        try:
            if self.provider == "gemini":
                self._stream_gemini(history, on_token, on_done)
            elif self.provider == "openai":
                self._stream_openai(history, on_token, on_done)
            elif self.provider == "anthropic":
                self._stream_anthropic(history, on_token, on_done)
        except Exception as e:
            on_error(str(e))

    # ── Gemini ───────────────────────────────────────────────
    def _stream_gemini(self, history, on_token, on_done):
        contents = []
        for m in history:
            contents.append({
                "role": "model" if m["role"] == "assistant" else "user",
                "parts": [{"text": m["content"]}]
            })

        body = json.dumps({
            "system_instruction": {"parts": [{"text": self.system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.8, "maxOutputTokens": 1024}
        }).encode()

        user_prompt = next((m.get("content", "") for m in reversed(history) if m.get("role") == "user"), "")
        models = gemini_candidates(self.model, "", self.system_prompt, user_prompt)
        last_error = None
        for index, actual_model in enumerate(models):
            url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
                   f"{actual_model}:streamGenerateContent?alt=sse&key={self.api_key}")
            req = urllib.request.Request(url, data=body,
                                         headers={"Content-Type": "application/json"},
                                         method="POST")
            full = ""
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    for raw_line in resp:
                        if self._cancel.is_set():
                            break
                        line = raw_line.decode("utf-8").strip()
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        try:
                            data = json.loads(payload)
                            token = (data.get("candidates", [{}])[0]
                                     .get("content", {})
                                     .get("parts", [{}])[0]
                                     .get("text", ""))
                            if token:
                                full += token
                                on_token(token)
                        except Exception:
                            pass
                on_done(full)
                return
            except urllib.error.HTTPError as exc:
                body_text = exc.read().decode("utf-8", errors="replace")
                last_error = RuntimeError(f"Gemini {exc.code} ({actual_model}): {body_text}")
                if index < len(models) - 1 and model_error_is_fallbackable(exc.code, body_text):
                    continue
                raise last_error
        if last_error:
            raise last_error

    # ── OpenAI ───────────────────────────────────────────────
    def _stream_openai(self, history, on_token, on_done):
        url = "https://api.openai.com/v1/chat/completions"
        messages = [{"role": "system", "content": self.system_prompt}]
        for m in history:
            messages.append({"role": m["role"], "content": m["content"]})

        body = json.dumps({
            "model": self.model, "stream": True, "messages": messages
        }).encode()

        req = urllib.request.Request(url, data=body, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}"
        }, method="POST")

        full = ""
        with urllib.request.urlopen(req, timeout=60) as resp:
            for raw_line in resp:
                if self._cancel.is_set():
                    break
                line = raw_line.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    data = json.loads(payload)
                    token = (data.get("choices", [{}])[0]
                             .get("delta", {}).get("content", ""))
                    if token:
                        full += token
                        on_token(token)
                except Exception:
                    pass
        on_done(full)

    # ── Anthropic ────────────────────────────────────────────
    def _stream_anthropic(self, history, on_token, on_done):
        url = "https://api.anthropic.com/v1/messages"
        messages = [{"role": m["role"] if m["role"] == "assistant" else "user",
                     "content": m["content"]} for m in history]

        body = json.dumps({
            "model": self.model, "max_tokens": 1024, "stream": True,
            "system": self.system_prompt, "messages": messages
        }).encode()

        req = urllib.request.Request(url, data=body, headers={
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01"
        }, method="POST")

        full = ""
        with urllib.request.urlopen(req, timeout=60) as resp:
            for raw_line in resp:
                if self._cancel.is_set():
                    break
                line = raw_line.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                try:
                    data = json.loads(payload)
                    token = data.get("delta", {}).get("text", "")
                    if token:
                        full += token
                        on_token(token)
                except Exception:
                    pass
        on_done(full)

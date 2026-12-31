"""Screen reading, 3-bullet Turkish summarization, screen translation, and clipboard rewrite."""

from __future__ import annotations

import base64
import json
import re
from typing import Any

from settings_store import load_settings


def _gemini_client() -> tuple[Any, Any]:
    from google import genai
    from google.genai import types

    settings = load_settings(include_secrets=True)
    api_key = str((settings.get("ai") or {}).get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("Gemini API anahtarı kayıtlı değil.")
    return genai.Client(api_key=api_key), types


def summarize_screen(screen_pilot: Any, question: str = "Ekranda ne yazıyor? 3 kısa maddeyle Türkçe özetle.") -> dict[str, Any]:
    """Capture screen and return a crisp 3-bullet Turkish summary."""
    if screen_pilot is None:
        return {"success": False, "error": "ScreenPilot hazır değil."}
    snap = screen_pilot.capture_bytes(0, 1280, 72) if hasattr(screen_pilot, "capture_bytes") else screen_pilot.capture(0, 1280, 72)
    raw = snap.get("raw_bytes") or (base64.b64decode(snap["image_b64"]) if snap.get("image_b64") else b"")
    if not raw:
        return {"success": False, "error": "Ekran görüntüsü alınamadı."}
    client, types = _gemini_client()
    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[
            types.Part.from_bytes(data=raw, mime_type="image/jpeg"),
            f"{question} Sadece net ve kısa Türkçe maddeler yaz.",
        ],
        config=types.GenerateContentConfig(thinking_config=types.ThinkingConfig(thinking_budget=0)),
    )
    text = str(getattr(resp, "text", "") or "").strip()
    return {"success": bool(text), "summary": text}


def translate_screen(screen_pilot: Any, target_lang: str = "Türkçe") -> dict[str, Any]:
    """Detect visible foreign text regions and return Turkish translations + optional bounding boxes."""
    if screen_pilot is None:
        return {"success": False, "error": "ScreenPilot hazır değil."}
    snap = screen_pilot.capture_bytes(0, 1280, 72) if hasattr(screen_pilot, "capture_bytes") else screen_pilot.capture(0, 1280, 72)
    raw = snap.get("raw_bytes") or (base64.b64decode(snap["image_b64"]) if snap.get("image_b64") else b"")
    if not raw:
        return {"success": False, "error": "Ekran görüntüsü alınamadı."}
    client, types = _gemini_client()
    prompt = (
        f"Ekrandaki önemli yabancı metinleri tespit et ve {target_lang} diline çevir. "
        'Sadece JSON dizisi döndür: [{"orig":"...","tr":"...","box_2d":[ymin,xmin,ymax,xmax]}] (0-1000 arası, en fazla 8 öğe).'
    )
    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[types.Part.from_bytes(data=raw, mime_type="image/jpeg"), prompt],
        config=types.GenerateContentConfig(thinking_config=types.ThinkingConfig(thinking_budget=0)),
    )
    raw_txt = str(getattr(resp, "text", "") or "").strip()
    m = re.search(r"\[.*\]", raw_txt, flags=re.DOTALL)
    items: list[dict[str, Any]] = []
    if m:
        try:
            parsed = json.loads(m.group(0))
            if isinstance(parsed, list):
                items = [x for x in parsed if isinstance(x, dict)][:8]
        except Exception:
            pass
    return {"success": True, "items": items, "raw": raw_txt[:800]}


def transform_text(text: str, mode: str = "duzelt") -> dict[str, Any]:
    """Rewrite/summarize/translate clipboard text ('duzelt', 'ozetle', 'ingilizce', 'profesyonel')."""
    src = str(text or "").strip()
    if not src:
        return {"success": False, "error": "Metin boş."}
    prompts = {
        "duzelt": "Bu metnin yazım ve anlatım hatalarını düzelt, anlamı koru:",
        "ozetle": "Bu metni 3 kısa Türkçe maddeyle özetle:",
        "ingilizce": "Bu metni doğal ve akıcı İngilizceye çevir:",
        "turkce": "Bu metni doğal Türkçeye çevir:",
        "profesyonel": "Bu metni kibar, net ve profesyonel bir mesaja dönüştür:",
    }
    instr = prompts.get(mode.lower(), prompts["duzelt"])
    client, types = _gemini_client()
    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[f"{instr}\n\n{src}"],
        config=types.GenerateContentConfig(thinking_config=types.ThinkingConfig(thinking_budget=0)),
    )
    out = str(getattr(resp, "text", "") or "").strip()
    return {"success": bool(out), "mode": mode, "result": out}

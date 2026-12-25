"""Saved prompt library for chat reuse."""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Any

from jarwis_core import data_dir, load_json, save_json


DEFAULT_CATEGORIES = ["Yazma", "Kodlama", "Analiz", "Çeviri", "E-posta", "Genel"]

STARTER_PROMPTS = [
    ("Kod İncelemesi", "Bu kodu hata, uç durumlar, sürdürülebilirlik ve eksik testler açısından incele.", "Kodlama"),
    ("Hata Düzelt", "Bu hatanın kök nedenini bul ve en küçük güvenli düzeltmeyi öner.", "Kodlama"),
    ("5 Yaşındaymışım Gibi Anlat", "Bu konuyu çok basit dille ve somut bir örnekle açıkla.", "Genel"),
    ("Toplantı Özeti", "Bu toplantı metnini kararlar, aksiyonlar, sahipler ve teslim tarihleri halinde özetle.", "Analiz"),
    ("E-posta Taslağı", "Bu maddelere göre açık ve nazik bir e-posta taslağı yaz.", "E-posta"),
    ("İngilizceye Çevir", "Bu metni tonu koruyarak doğal İngilizceye çevir.", "Çeviri"),
    ("Türkçeye Çevir", "Bunu doğal Türkçeye çevir ve tonu koru.", "Çeviri"),
    ("Dil Bilgisi Düzelt", "Anlamı değiştirmeden yazım ve dil bilgisi hatalarını düzelt.", "Yazma"),
    ("Notları Düzenle", "Bu dağınık notları temiz ve düzenli bir taslağa çevir.", "Yazma"),
    ("Artı Eksi Analizi", "Artıları ve eksileri analiz et, ardından pratik bir öneri ver.", "Analiz"),
    ("Hata Ayıklama Planı", "Bu sorun için adım adım hata ayıklama planı oluştur.", "Kodlama"),
    ("SQL Yardımcısı", "Bu gereksinim için SQL sorgusu yaz veya mevcut sorguyu iyileştir.", "Kodlama"),
    ("Metni Kısalt", "Önemli noktaları koruyarak bu metni yüzde 50 kısalt.", "Yazma"),
    ("Beyin Fırtınası", "10 kaliteli fikir üret ve en iyi 3 tanesini sırala.", "Genel"),
    ("Risk Kontrolü", "Riskleri, varsayımları ve azaltma adımlarını listele.", "Analiz"),
]

CATEGORY_TRANSLATIONS = {
    "Writing": "Yazma",
    "Coding": "Kodlama",
    "Analysis": "Analiz",
    "Translation": "Çeviri",
    "Email": "E-posta",
    "General": "Genel",
}

STARTER_PROMPT_IDS = [
    "builtin_code_review",
    "builtin_fix_bug",
    "builtin_explain_like_i_am_5",
    "builtin_meeting_summary",
    "builtin_email_draft",
    "builtin_translate_to_english",
    "builtin_translate_to_turkish",
    "builtin_grammar_fix",
    "builtin_reformat_notes",
    "builtin_pros_cons",
    "builtin_debug_plan",
    "builtin_sql_helper",
    "builtin_shorten_text",
    "builtin_brainstorm",
    "builtin_risk_check",
]

LEGACY_BUILTIN_PROMPTS = dict(zip(STARTER_PROMPT_IDS, STARTER_PROMPTS))


class PromptLibrary:
    """Create, edit, delete, and use saved prompts."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or data_dir()
        self.path = self.root / "prompt_library.json"
        self._ensure()

    def list(self, category: str = "") -> dict[str, Any]:
        """List prompts, optionally filtered by category."""
        payload = self._load()
        prompts = payload.get("prompts", [])
        if category:
            prompts = [row for row in prompts if row.get("category") == category]
        return {"categories": payload.get("categories", DEFAULT_CATEGORIES), "prompts": prompts}

    def create(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Create a user prompt."""
        title = str(payload.get("title") or "").strip()
        content = str(payload.get("content") or "").strip()
        if not title or not content:
            raise ValueError("title and content are required")
        data = self._load()
        category = str(payload.get("category") or "Genel").strip()
        if category not in data["categories"]:
            data["categories"].append(category)
        prompt = {
            "id": "prompt_" + uuid.uuid4().hex[:12],
            "title": title[:120],
            "content": content[:8000],
            "category": category,
            "created_at": time.time(),
            "use_count": 0,
            "built_in": False,
        }
        data["prompts"].append(prompt)
        self._save(data)
        return prompt

    def update(self, prompt_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        """Edit a prompt by id."""
        data = self._load()
        for prompt in data["prompts"]:
            if prompt["id"] == prompt_id:
                if "title" in patch:
                    prompt["title"] = str(patch["title"])[:120]
                if "content" in patch:
                    prompt["content"] = str(patch["content"])[:8000]
                if "category" in patch:
                    category = str(patch["category"] or "Genel")
                    if category not in data["categories"]:
                        data["categories"].append(category)
                    prompt["category"] = category
                self._save(data)
                return prompt
        raise KeyError("prompt_not_found")

    def delete(self, prompt_id: str) -> dict[str, Any]:
        """Delete a non-built-in prompt."""
        data = self._load()
        prompt = next((row for row in data["prompts"] if row["id"] == prompt_id), None)
        if not prompt:
            return {"deleted": False, "reason": "not_found"}
        if prompt.get("built_in"):
            return {"deleted": False, "reason": "built_in"}
        data["prompts"] = [row for row in data["prompts"] if row["id"] != prompt_id]
        self._save(data)
        return {"deleted": True}

    def use(self, prompt_id: str) -> dict[str, Any]:
        """Increment use_count and return prompt content."""
        data = self._load()
        for prompt in data["prompts"]:
            if prompt["id"] == prompt_id:
                prompt["use_count"] = int(prompt.get("use_count") or 0) + 1
                self._save(data)
                return {"prompt": prompt, "content": prompt["content"]}
        raise KeyError("prompt_not_found")

    def _ensure(self) -> None:
        if self.path.exists():
            data = self._load()
        else:
            data = {"categories": list(DEFAULT_CATEGORIES), "prompts": []}
        for prompt in data.get("prompts", []):
            prompt["category"] = CATEGORY_TRANSLATIONS.get(str(prompt.get("category") or ""), prompt.get("category") or "Genel")
            legacy = LEGACY_BUILTIN_PROMPTS.get(str(prompt.get("id") or ""))
            if legacy and prompt.get("built_in"):
                prompt["title"], prompt["content"], prompt["category"] = legacy
        existing = {prompt.get("id") for prompt in data.get("prompts", [])}
        for prompt_id, (title, content, category) in zip(STARTER_PROMPT_IDS, STARTER_PROMPTS):
            if prompt_id in existing:
                continue
            data.setdefault("prompts", []).append({
                "id": prompt_id,
                "title": title,
                "content": content,
                "category": category,
                "created_at": 0,
                "use_count": 0,
                "built_in": True,
            })
        data["categories"] = list(dict.fromkeys([*DEFAULT_CATEGORIES, *[CATEGORY_TRANSLATIONS.get(str(cat), cat) for cat in data.get("categories", []) if cat not in CATEGORY_TRANSLATIONS]]))
        self._save(data)

    def _load(self) -> dict[str, Any]:
        data = load_json(self.path, {"categories": list(DEFAULT_CATEGORIES), "prompts": []})
        if not isinstance(data, dict):
            return {"categories": list(DEFAULT_CATEGORIES), "prompts": []}
        data.setdefault("categories", list(DEFAULT_CATEGORIES))
        data.setdefault("prompts", [])
        return data

    def _save(self, data: dict[str, Any]) -> None:
        save_json(self.path, data)

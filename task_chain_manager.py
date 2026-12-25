"""Deterministic task-chain planner for multi-step JARWIS commands."""

from __future__ import annotations

import time
from typing import Any


class TaskChainManager:
    """Plan and optionally run small local task chains using existing services."""

    def plan(self, text: str) -> dict[str, Any]:
        """Create an ordered plan from a natural-language command."""
        text = str(text or "").strip()
        if not text:
            raise ValueError("text is required")
        lowered = text.lower()
        steps: list[dict[str, Any]] = []
        if any(word in lowered for word in ("yavaş", "yavas", "slow", "kasıyor", "kasiyor")):
            steps.append({"id": "health", "title": "PC saglik skorunu hesapla", "endpoint": "/api/pc/health"})
            steps.append({"id": "why_slow", "title": "Yavaslik teshisi calistir", "endpoint": "/api/system/why-slow"})
        if any(word in lowered for word in ("temizle", "dosya", "yer aç", "yer ac", "disk")):
            steps.append({"id": "file_scan", "title": "Dosya temizleyici tara", "endpoint": "/api/files/cleaner/scan"})
        if any(word in lowered for word in ("startup", "başlangıç", "baslangic", "açılış", "acilis")):
            steps.append({"id": "startup", "title": "Baslangic uygulamalarini analiz et", "endpoint": "/api/startup/items"})
        if any(word in lowered for word in ("ekrana bak", "tıkla", "tikla", "ekran", "ss")):
            steps.append({"id": "screen_pilot", "title": "Ekrani analiz et", "endpoint": "/api/screen-pilot/run", "requires_prompt": True})
        if any(word in lowered for word in ("youtube", "spotify", "google", "tarayıcı", "tarayici")):
            steps.append({"id": "browser", "title": "Tarayici gorev ajanini calistir", "endpoint": "/api/browser-task/run", "requires_prompt": True})
        if not steps:
            steps.append({"id": "chat", "title": "Komutu sohbet/asistan katmanina aktar", "endpoint": "/api/chat"})
        return {"success": True, "text": text, "steps": steps, "created_at": time.time()}

    def simulate(self, text: str) -> dict[str, Any]:
        """Return a dry-run execution report for a planned task chain."""
        plan = self.plan(text)
        return {
            "success": True,
            "plan": plan,
            "results": [
                {"step": step["id"], "result": "dry_run", "message": f"Would call {step.get('endpoint')}"}
                for step in plan["steps"]
            ],
        }

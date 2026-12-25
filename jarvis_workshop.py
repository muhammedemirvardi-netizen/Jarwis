"""Workshop Engineering Co-Pilot, Autonomous Deep Research & Barge-in Dialogue Engine."""

from __future__ import annotations

import ast
import json
import re
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from jarwis_core import data_dir, load_json, save_json


PERSONA_TONES: dict[str, dict[str, Any]] = {
    "classic_wit": {
        "id": "classic_wit",
        "label": "Klasik J.A.R.V.I.S. (Kibar & Esprili)",
        "rate": 1.0,
        "pitch": 0.96,
        "prefix": "Elbette efendim.",
    },
    "crisis_urgent": {
        "id": "crisis_urgent",
        "label": "Kriz Modu (Ciddi & Hızlı)",
        "rate": 1.18,
        "pitch": 0.92,
        "prefix": "Dikkat efendim!",
    },
    "workshop_analytical": {
        "id": "workshop_analytical",
        "label": "Atölye Analitik",
        "rate": 1.04,
        "pitch": 1.0,
        "prefix": "Teknik analiz tamamlandı efendim.",
    },
    "calm_night": {
        "id": "calm_night",
        "label": "Gece Sakin",
        "rate": 0.92,
        "pitch": 0.9,
        "prefix": "İyi akşamlar efendim.",
    },
}


class WorkshopCopilotEngine:
    """Code/error inspector, autonomous research synthesizer, and barge-in controller."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or data_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.research_path = self.root / "jarvis_research_reports.json"
        self.dialogue_state: dict[str, Any] = {
            "speaking": False,
            "current_utterance_id": None,
            "current_text": "",
            "interrupted_count": 0,
            "last_barge_in_at": None,
            "active_tone": "classic_wit",
        }

    # ── Live Code & Error Inspector ───────────────────────────────────────
    def inspect_code(self, code: str, *, language: str = "python", filename: str = "snippet.py") -> dict[str, Any]:
        src = str(code or "")
        if not src.strip():
            raise ValueError("code is required")

        findings: list[dict[str, Any]] = []
        lines = src.splitlines()

        if language.lower() == "python":
            try:
                tree = ast.parse(src)
                for node in ast.walk(tree):
                    if isinstance(node, ast.While) and isinstance(node.test, ast.Constant) and node.test.value is True:
                        has_break = any(isinstance(n, (ast.Break, ast.Return, ast.Raise)) for n in ast.walk(node))
                        if not has_break:
                            findings.append({
                                "line": getattr(node, "lineno", 1),
                                "severity": "high",
                                "type": "infinite_loop_risk",
                                "message": "Çıkış koşulu (break/return) olmayan 'while True' döngüsü bellek/CPU kilitlenmesine yol açabilir.",
                            })
                    elif isinstance(node, ast.ExceptHandler) and node.type is None:
                        findings.append({
                            "line": getattr(node, "lineno", 1),
                            "severity": "medium",
                            "type": "bare_except",
                            "message": "Yalın 'except:' kullanımı hataları gizleyebilir; spesifik Exception yakalayın.",
                        })
                    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec"}:
                        findings.append({
                            "line": getattr(node, "lineno", 1),
                            "severity": "high",
                            "type": "unsafe_execution",
                            "message": f"'{node.func.id}()' çağrısı güvenlik riski taşır.",
                        })
            except SyntaxError as exc:
                findings.append({
                    "line": exc.lineno or 1,
                    "severity": "critical",
                    "type": "syntax_error",
                    "message": f"Sözdizimi hatası: {exc.msg}",
                })

        for idx, line in enumerate(lines, start=1):
            if "shell=True" in line:
                findings.append({
                    "line": idx,
                    "severity": "high",
                    "type": "shell_injection_risk",
                    "message": "subprocess içinde shell=True kullanımı komut enjeksiyonu riski oluşturabilir.",
                })
            if re.search(r"(password|api_key|secret)\s*=\s*['\"][^'\"]{6,}['\"]", line, re.IGNORECASE):
                findings.append({
                    "line": idx,
                    "severity": "high",
                    "type": "hardcoded_secret",
                    "message": "Kod içinde sabitlenmiş gizli anahtar/parola tespit edildi.",
                })

        findings.sort(key=lambda f: {"critical": 0, "high": 1, "medium": 2, "low": 3}.get(f["severity"], 4))
        voice_summary = (
            f"Efendim {filename} dosyasında {len(findings)} bulgu tespit ettim. İlk kritik nokta {findings[0]['line']}. satırda: {findings[0]['message']}"
            if findings
            else f"Efendim {filename} temiz görünüyor, kritik bir hata tespit edilmedi."
        )

        return {
            "success": True,
            "filename": filename,
            "language": language,
            "line_count": len(lines),
            "issue_count": len(findings),
            "findings": findings,
            "voice_summary": voice_summary,
        }

    # ── Autonomous Deep Research ──────────────────────────────────────────
    def deep_research(self, topic: str, *, include_web: bool = False, workspace_root: Path | None = None) -> dict[str, Any]:
        topic_clean = str(topic or "").strip()
        if not topic_clean:
            raise ValueError("topic is required")

        ws = workspace_root or Path(__file__).resolve().parent
        tokens = [t.lower() for t in re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9_]{3,}", topic_clean)]
        local_hits: list[dict[str, Any]] = []

        for path in ws.glob("*.py"):
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            low = text.lower()
            score = sum(low.count(tok) for tok in tokens) if tokens else 0
            if score > 0:
                local_hits.append({"file": path.name, "matches": score})
        local_hits.sort(key=lambda item: item["matches"], reverse=True)

        web_repos: list[dict[str, Any]] = []
        if include_web:
            try:
                q = urllib.parse.quote(topic_clean)
                req = urllib.request.Request(
                    f"https://api.github.com/search/repositories?q={q}&sort=stars&per_page=3",
                    headers={"User-Agent": "JarwisOmega/7.0"},
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                    for item in (payload.get("items") or [])[:3]:
                        web_repos.append({
                            "name": item.get("full_name"),
                            "stars": item.get("stargazers_count"),
                            "url": item.get("html_url"),
                            "description": item.get("description"),
                        })
            except Exception:
                web_repos = []

        bullets = [
            f"Konu kapsamı '{topic_clean}' olarak analiz edildi.",
            f"Yerel kod tabanında {len(local_hits)} ilgili modül tarandı.",
            f"En yüksek eşleşme: {local_hits[0]['file']}" if local_hits else "Yerel kod tabanında doğrudan eşleşme bulunamadı.",
            f"Harici GitHub taraması: {len(web_repos)} depo bulundu." if include_web else "Çevrimdışı hızlı tarama modu kullanıldı.",
            "Öneri: Modüler API router ve birim testleriyle entegrasyon sürdürülmeli.",
        ]

        comparison_table = [
            {"option": hit["file"], "relevance_score": hit["matches"], "source": "local_workspace"}
            for hit in local_hits[:4]
        ] + [
            {"option": repo["name"], "relevance_score": repo.get("stars", 0), "source": "github"}
            for repo in web_repos
        ]

        report = {
            "id": f"res_{uuid.uuid4().hex[:10]}",
            "topic": topic_clean,
            "created_at": time.time(),
            "bullets": bullets,
            "comparison_table": comparison_table,
            "voice_report": f"Efendim '{topic_clean}' araştırmasını tamamladım. {bullets[1]} {bullets[2]}",
        }

        history = load_json(self.research_path, [])
        history = history if isinstance(history, list) else []
        history.insert(0, report)
        save_json(self.research_path, history[:30])
        return {"success": True, "report": report}

    # ── Barge-in & Dynamic Personality Tone ───────────────────────────────
    def start_speech(self, text: str, *, urgency: str = "normal", context: str = "general") -> dict[str, Any]:
        tone_id = "crisis_urgent" if urgency == "critical" else (
            "workshop_analytical" if context == "workshop" else (
                "calm_night" if context == "night" else "classic_wit"
            )
        )
        tone = PERSONA_TONES[tone_id]
        utt_id = f"utt_{uuid.uuid4().hex[:8]}"
        self.dialogue_state.update({
            "speaking": True,
            "current_utterance_id": utt_id,
            "current_text": text,
            "active_tone": tone_id,
        })
        return {
            "success": True,
            "utterance_id": utt_id,
            "tone": tone,
            "styled_text": f"{tone['prefix']} {text}".strip(),
        }

    def barge_in(self, new_command: str = "") -> dict[str, Any]:
        prev_id = self.dialogue_state.get("current_utterance_id")
        was_speaking = bool(self.dialogue_state.get("speaking"))
        self.dialogue_state["speaking"] = False
        self.dialogue_state["current_utterance_id"] = None
        self.dialogue_state["current_text"] = ""
        self.dialogue_state["interrupted_count"] = int(self.dialogue_state.get("interrupted_count", 0)) + 1
        self.dialogue_state["last_barge_in_at"] = time.time()

        return {
            "success": True,
            "interrupted": was_speaking,
            "stopped_utterance_id": prev_id,
            "new_command": str(new_command or "").strip(),
            "voice_ack": "Anlaşıldı efendim, dinliyorum.",
        }

    def status(self) -> dict[str, Any]:
        history = load_json(self.research_path, [])
        return {
            "success": True,
            "dialogue": dict(self.dialogue_state),
            "available_tones": list(PERSONA_TONES.keys()),
            "saved_research_count": len(history) if isinstance(history, list) else 0,
        }


workshop_engine = WorkshopCopilotEngine()
router = APIRouter(prefix="/api/jarvis/workshop", tags=["jarvis-workshop"])


@router.get("/status")
async def api_workshop_status():
    return workshop_engine.status()


@router.post("/inspect-code")
async def api_workshop_inspect(request: Request):
    body = await request.json()
    try:
        return workshop_engine.inspect_code(
            code=str(body.get("code") or ""),
            language=str(body.get("language") or "python"),
            filename=str(body.get("filename") or "snippet.py"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/research")
async def api_workshop_research(request: Request):
    body = await request.json()
    try:
        return workshop_engine.deep_research(
            topic=str(body.get("topic") or ""),
            include_web=bool(body.get("include_web", False)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/dialogue/speak")
async def api_dialogue_speak(request: Request):
    body = await request.json()
    return workshop_engine.start_speech(
        text=str(body.get("text") or ""),
        urgency=str(body.get("urgency") or "normal"),
        context=str(body.get("context") or "general"),
    )


@router.post("/dialogue/barge-in")
async def api_dialogue_barge_in(request: Request):
    body = await request.json() if await request.body() else {}
    return workshop_engine.barge_in(new_command=str(body.get("new_command") or ""))

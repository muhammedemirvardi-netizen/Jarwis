"""Episodic Memory & Personal Digital Twin Engine for J.A.R.V.I.S.

Provides:
- Timeline-indexed episodic memory with TF-IDF cosine similarity + temporal/context filtering.
- Entity/graph linking across apps, people, and tags.
- Habit & productivity pattern learning (Digital Twin).
- Movie-style proactive daily briefing synthesis.
"""

from __future__ import annotations

import math
import re
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from jarwis_core import data_dir, load_json, save_json


_TOKEN_RE = re.compile(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9_]{2,}")
_STOPWORDS = {
    "ve", "ile", "bir", "bu", "şu", "o", "da", "de", "mi", "mu", "mı", "mü",
    "için", "ama", "fakat", "gibi", "ne", "nasıl", "neden", "the", "and", "for",
    "with", "that", "this", "from", "was", "were", "are", "is", "in", "on", "to",
}

MAX_EPISODES = 2500
MAX_HABIT_EVENTS = 5000


def _tokenize(text: str) -> list[str]:
    tokens = [t.lower() for t in _TOKEN_RE.findall(text or "")]
    return [t for t in tokens if t not in _STOPWORDS]


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat(timespec="seconds")


class EpisodicMemoryEngine:
    """Temporal + semantic episodic memory & digital twin learner."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or data_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.episodes_path = self.root / "jarvis_episodes.json"
        self.habits_path = self.root / "jarvis_twin_habits.json"

    # ── Storage helpers ───────────────────────────────────────────────────
    def _load_episodes(self) -> list[dict[str, Any]]:
        data = load_json(self.episodes_path, [])
        return data if isinstance(data, list) else []

    def _save_episodes(self, rows: list[dict[str, Any]]) -> None:
        save_json(self.episodes_path, rows[:MAX_EPISODES])

    def _load_habits(self) -> dict[str, Any]:
        default = {
            "events": [],
            "hour_focus": {},
            "app_counts": {},
            "preferences": {"honorific": "efendim", "style": "jarvis_classic"},
        }
        data = load_json(self.habits_path, default)
        if not isinstance(data, dict):
            return default
        for k, v in default.items():
            data.setdefault(k, v)
        return data

    def _save_habits(self, payload: dict[str, Any]) -> None:
        events = payload.get("events") or []
        if len(events) > MAX_HABIT_EVENTS:
            payload["events"] = events[-MAX_HABIT_EVENTS:]
        save_json(self.habits_path, payload)

    # ── Episodic Memory CRUD & Recall ─────────────────────────────────────
    def record_episode(
        self,
        title: str,
        content: str,
        *,
        app: str = "jarvis",
        context_type: str = "general",
        tags: list[str] | None = None,
        people: list[str] | None = None,
        importance: int = 3,
        timestamp: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        title = str(title or "").strip()
        content = str(content or "").strip()
        if not title and not content:
            raise ValueError("title or content is required")

        ts = float(timestamp if timestamp is not None else time.time())
        clean_tags = sorted({str(t).strip().lower() for t in (tags or []) if str(t).strip()})
        clean_people = sorted({str(p).strip() for p in (people or []) if str(p).strip()})
        imp = max(1, min(5, int(importance or 3)))

        episode = {
            "id": f"ep_{uuid.uuid4().hex[:12]}",
            "timestamp": ts,
            "iso_time": _iso(ts),
            "app": str(app or "jarvis").strip().lower(),
            "context_type": str(context_type or "general").strip().lower(),
            "title": title or content[:60],
            "content": content or title,
            "tags": clean_tags,
            "people": clean_people,
            "importance": imp,
            "metadata": metadata if isinstance(metadata, dict) else {},
        }
        rows = self._load_episodes()
        rows.insert(0, episode)
        rows.sort(key=lambda item: float(item.get("timestamp") or 0), reverse=True)
        self._save_episodes(rows)
        return episode

    def list_episodes(
        self,
        *,
        limit: int = 50,
        app: str | None = None,
        context_type: str | None = None,
        person: str | None = None,
        days_back: float | None = None,
    ) -> dict[str, Any]:
        rows = self._load_episodes()
        now = time.time()
        filtered = []
        for ep in rows:
            if app and str(ep.get("app") or "").lower() != app.strip().lower():
                continue
            if context_type and str(ep.get("context_type") or "").lower() != context_type.strip().lower():
                continue
            if person:
                p_low = person.strip().lower()
                if not any(p_low in str(p).lower() for p in (ep.get("people") or [])):
                    continue
            if days_back is not None and days_back > 0:
                if (now - float(ep.get("timestamp") or 0)) > float(days_back) * 86400.0:
                    continue
            filtered.append(ep)
        lim = max(1, min(int(limit or 50), 200))
        return {"count": len(filtered), "items": filtered[:lim]}

    def recall(
        self,
        query: str,
        *,
        limit: int = 8,
        app: str | None = None,
        context_type: str | None = None,
        person: str | None = None,
        days_back: float | None = None,
    ) -> dict[str, Any]:
        query = str(query or "").strip()
        if not query:
            raise ValueError("query is required")

        candidates = self.list_episodes(
            limit=MAX_EPISODES,
            app=app,
            context_type=context_type,
            person=person,
            days_back=days_back,
        )["items"]
        if not candidates:
            return {"query": query, "count": 0, "items": []}

        q_tokens = _tokenize(query)
        if not q_tokens:
            q_tokens = [query.lower()]

        # Build document frequency for TF-IDF
        doc_tokens: list[list[str]] = []
        df: Counter[str] = Counter()
        for ep in candidates:
            blob = " ".join([
                str(ep.get("title") or ""),
                str(ep.get("content") or ""),
                str(ep.get("app") or ""),
                " ".join(ep.get("tags") or []),
                " ".join(ep.get("people") or []),
            ])
            toks = _tokenize(blob)
            doc_tokens.append(toks)
            for t in set(toks):
                df[t] += 1

        n_docs = len(candidates)
        q_tf = Counter(q_tokens)
        q_vec = {t: (1.0 + math.log(c)) * math.log(1.0 + n_docs / (1.0 + df.get(t, 0))) for t, c in q_tf.items()}
        q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

        now = time.time()
        scored: list[dict[str, Any]] = []
        for ep, toks in zip(candidates, doc_tokens):
            if not toks:
                continue
            d_tf = Counter(toks)
            d_vec = {t: (1.0 + math.log(c)) * math.log(1.0 + n_docs / (1.0 + df.get(t, 0))) for t, c in d_tf.items()}
            d_norm = math.sqrt(sum(v * v for v in d_vec.values())) or 1.0

            dot = sum(q_vec[t] * d_vec.get(t, 0.0) for t in q_vec)
            cosine = dot / (q_norm * d_norm)

            # Bonus for substring match & importance & recency
            text_low = f"{ep.get('title', '')} {ep.get('content', '')}".lower()
            exact_bonus = 0.25 if query.lower() in text_low else 0.0
            age_days = max(0.0, (now - float(ep.get("timestamp") or now)) / 86400.0)
            recency = 1.0 / (1.0 + age_days / 30.0)
            importance_weight = 0.05 * float(ep.get("importance") or 3)

            score = cosine + exact_bonus + (0.12 * recency) + importance_weight
            if cosine > 0.01 or exact_bonus > 0:
                scored.append({**ep, "score": round(score, 4)})

        scored.sort(key=lambda item: item["score"], reverse=True)
        lim = max(1, min(int(limit or 8), 50))
        return {"query": query, "count": len(scored), "items": scored[:lim]}

    def related_episodes(self, episode_id: str, limit: int = 6) -> dict[str, Any]:
        rows = self._load_episodes()
        target = next((ep for ep in rows if ep.get("id") == episode_id), None)
        if not target:
            raise KeyError(f"episode not found: {episode_id}")

        t_tags = set(target.get("tags") or [])
        t_people = {p.lower() for p in (target.get("people") or [])}
        t_app = str(target.get("app") or "").lower()

        links: list[dict[str, Any]] = []
        for ep in rows:
            if ep.get("id") == episode_id:
                continue
            shared_tags = t_tags & set(ep.get("tags") or [])
            shared_people = t_people & {p.lower() for p in (ep.get("people") or [])}
            same_app = 1 if (t_app and str(ep.get("app") or "").lower() == t_app) else 0
            weight = len(shared_tags) * 2.0 + len(shared_people) * 3.0 + same_app * 0.5
            if weight > 0:
                links.append({
                    **ep,
                    "link_weight": round(weight, 2),
                    "shared_tags": sorted(shared_tags),
                    "shared_people": sorted(shared_people),
                })
        links.sort(key=lambda item: item["link_weight"], reverse=True)
        return {"episode_id": episode_id, "count": len(links), "items": links[: max(1, min(limit, 25))]}

    # ── Digital Twin & Habit Learning ─────────────────────────────────────
    def record_habit_event(
        self,
        activity: str,
        *,
        app: str = "desktop",
        focus_score: float = 0.8,
        mood: str = "neutral",
        timestamp: float | None = None,
    ) -> dict[str, Any]:
        ts = float(timestamp if timestamp is not None else time.time())
        dt = datetime.fromtimestamp(ts)
        hour_key = f"{dt.hour:02d}"
        focus_val = max(0.0, min(1.0, float(focus_score)))

        habits = self._load_habits()
        event = {
            "timestamp": ts,
            "iso_time": _iso(ts),
            "hour": dt.hour,
            "activity": str(activity or "work").strip(),
            "app": str(app or "desktop").strip().lower(),
            "focus_score": focus_val,
            "mood": str(mood or "neutral").strip().lower(),
        }
        habits["events"].append(event)

        hf = habits["hour_focus"].setdefault(hour_key, {"count": 0, "focus_sum": 0.0})
        hf["count"] = int(hf.get("count", 0)) + 1
        hf["focus_sum"] = round(float(hf.get("focus_sum", 0.0)) + focus_val, 3)

        app_key = event["app"]
        habits["app_counts"][app_key] = int(habits["app_counts"].get(app_key, 0)) + 1
        self._save_habits(habits)
        return event

    def digital_twin_profile(self) -> dict[str, Any]:
        habits = self._load_habits()
        episodes = self._load_episodes()

        hour_stats = []
        for hour_key, stats in (habits.get("hour_focus") or {}).items():
            cnt = int(stats.get("count") or 0)
            if cnt <= 0:
                continue
            avg = float(stats.get("focus_sum") or 0.0) / cnt
            hour_stats.append({"hour": int(hour_key), "avg_focus": round(avg, 3), "samples": cnt})
        hour_stats.sort(key=lambda item: (item["avg_focus"], item["samples"]), reverse=True)
        peak_hours = [f"{item['hour']:02d}:00" for item in hour_stats[:3]]

        top_apps = sorted(
            (habits.get("app_counts") or {}).items(),
            key=lambda kv: kv[1],
            reverse=True,
        )[:6]

        recent_moods = [e.get("mood") for e in (habits.get("events") or [])[-10:] if e.get("mood")]
        dominant_mood = Counter(recent_moods).most_common(1)[0][0] if recent_moods else "steady"

        promises = [
            ep for ep in episodes
            if ep.get("context_type") in {"promise", "task", "decision", "whatsapp"}
            or "söz" in (ep.get("tags") or [])
        ][:5]

        return {
            "total_episodes": len(episodes),
            "total_habit_events": len(habits.get("events") or []),
            "peak_focus_hours": peak_hours,
            "top_apps": [{"app": k, "count": v} for k, v in top_apps],
            "dominant_mood": dominant_mood,
            "recent_commitments": promises,
            "preferences": habits.get("preferences") or {},
        }

    def generate_briefing(self) -> dict[str, Any]:
        twin = self.digital_twin_profile()
        episodes = self._load_episodes()
        now = time.time()
        last_24h = [ep for ep in episodes if (now - float(ep.get("timestamp") or 0)) <= 86400.0]
        high_priority = [ep for ep in last_24h if int(ep.get("importance") or 3) >= 4]

        hour = datetime.now().hour
        if 5 <= hour < 12:
            greeting = "Günaydın efendim"
        elif 12 <= hour < 18:
            greeting = "İyi günler efendim"
        else:
            greeting = "İyi akşamlar efendim"

        peaks = ", ".join(twin["peak_focus_hours"]) if twin["peak_focus_hours"] else "henüz öğreniliyor"
        lines = [
            f"{greeting}. Sistemleriniz çevrimiçi ve epizodik hafıza aktif.",
            f"Son 24 saatte {len(last_24h)} yeni olay kaydedildi ({len(high_priority)} yüksek öncelikli).",
            f"Öğrenilen en verimli odak saatleriniz: {peaks}.",
        ]
        if twin["recent_commitments"]:
            lines.append(f"Takibinizde {len(twin['recent_commitments'])} aktif taahhüt/karar kaydı bulunuyor.")

        return {
            "success": True,
            "greeting": greeting,
            "spoken_summary": " ".join(lines),
            "last_24h_count": len(last_24h),
            "high_priority": high_priority[:5],
            "twin": twin,
        }

    def status(self) -> dict[str, Any]:
        episodes = self._load_episodes()
        habits = self._load_habits()
        return {
            "success": True,
            "episode_count": len(episodes),
            "habit_event_count": len(habits.get("events") or []),
            "latest_episode": episodes[0] if episodes else None,
        }


# ── FastAPI Router ────────────────────────────────────────────────────────────
memory_engine = EpisodicMemoryEngine()
router = APIRouter(prefix="/api/jarvis/memory", tags=["jarvis-memory"])


@router.get("/status")
async def api_memory_status():
    return memory_engine.status()


@router.get("/episodes")
async def api_memory_episodes(
    limit: int = 50,
    app: str | None = None,
    context_type: str | None = None,
    person: str | None = None,
    days_back: float | None = None,
):
    return {"success": True, **memory_engine.list_episodes(limit=limit, app=app, context_type=context_type, person=person, days_back=days_back)}


@router.post("/episodes")
async def api_memory_record(request: Request):
    body = await request.json()
    try:
        ep = memory_engine.record_episode(
            title=str(body.get("title") or ""),
            content=str(body.get("content") or ""),
            app=str(body.get("app") or "jarvis"),
            context_type=str(body.get("context_type") or "general"),
            tags=body.get("tags") if isinstance(body.get("tags"), list) else None,
            people=body.get("people") if isinstance(body.get("people"), list) else None,
            importance=int(body.get("importance") or 3),
            timestamp=body.get("timestamp"),
            metadata=body.get("metadata") if isinstance(body.get("metadata"), dict) else None,
        )
        return {"success": True, "episode": ep}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/recall")
async def api_memory_recall(request: Request):
    body = await request.json()
    try:
        res = memory_engine.recall(
            query=str(body.get("query") or ""),
            limit=int(body.get("limit") or 8),
            app=body.get("app"),
            context_type=body.get("context_type"),
            person=body.get("person"),
            days_back=body.get("days_back"),
        )
        return {"success": True, **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/episodes/{episode_id}/related")
async def api_memory_related(episode_id: str, limit: int = 6):
    try:
        return {"success": True, **memory_engine.related_episodes(episode_id, limit=limit)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/habits/record")
async def api_memory_habit_record(request: Request):
    body = await request.json()
    ev = memory_engine.record_habit_event(
        activity=str(body.get("activity") or "work"),
        app=str(body.get("app") or "desktop"),
        focus_score=float(body.get("focus_score") if body.get("focus_score") is not None else 0.8),
        mood=str(body.get("mood") or "neutral"),
        timestamp=body.get("timestamp"),
    )
    return {"success": True, "event": ev}


@router.get("/twin")
async def api_memory_twin():
    return {"success": True, **memory_engine.digital_twin_profile()}


@router.get("/briefing")
async def api_memory_briefing():
    return memory_engine.generate_briefing()

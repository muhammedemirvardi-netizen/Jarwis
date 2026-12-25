"""Local capability hub for JARWIS feature groups.

The hub keeps user-owned state in the app data folder and exposes safe,
dependency-light implementations for productivity, personalization, realtime
data, integrations, wellness, speech metadata, and media helpers.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import time
import uuid
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any


CAPABILITY_CATEGORIES: list[dict[str, Any]] = [
    {
        "id": "personalization",
        "title": "Kişiselleştirme",
        "accent": "#047857",
        "features": [
            "Kullanıcı profilleri ve hafıza",
            "Alışkanlık öğrenme",
            "Kişisel takip ve hatırlatıcı",
            "İsim ve kişilik ayarı",
            "Günlük özet ve brifing",
        ],
    },
    {
        "id": "productivity",
        "title": "Üretkenlik",
        "accent": "#3f6212",
        "features": [
            "Görev ve proje yönetimi",
            "Toplantı özeti ve transkript",
            "E-posta taslağı oluşturma",
            "Kod yazma ve hata ayıklama desteği",
            "Dosya analizi PDF Excel CSV JSON TXT",
        ],
    },
    {
        "id": "realtime",
        "title": "Gerçek Zamanlı Veri",
        "accent": "#075985",
        "features": [
            "Hava durumu ve trafik",
            "Borsa ve kripto fiyatları",
            "Haberler ve gündem özeti",
            "Spor sonuçları",
        ],
    },
    {
        "id": "integrations",
        "title": "Platform Entegrasyonu",
        "accent": "#3f3f46",
        "features": [
            "Telegram bot entegrasyonu",
            "Web ve mobil uygulama hazırlığı",
            "API pazaryeri altyapısı",
            "Webhook ve Zapier desteği",
            "Yakında: WhatsApp hızlı bağlantı (Business API gerekir)",
        ],
    },
    {
        "id": "wellness",
        "title": "Sağlık ve İyi Oluş",
        "accent": "#9f1239",
        "features": [
            "Su içme ve egzersiz hatırlatıcı",
            "Uyku takibi ve analiz",
            "Meditasyon ve nefes koçu",
            "Kalori ve besin sayacı",
        ],
    },
    {
        "id": "speech",
        "title": "Ses ve Konuşma",
        "accent": "#4338ca",
        "features": [
            "Gerçek zamanlı ses tanıma STT",
            "Doğal sesli yanıt TTS",
            "Uyku komutu Hey Jarvis",
            "Çok dil desteği",
            "Duygu analizi ile ton uyumu",
        ],
    },
    {
        "id": "media",
        "title": "Eğlence ve Medya",
        "accent": "#9a3412",
        "features": [
            "Müzik, film ve dizi öneri",
            "Oyun asistanı ve strateji",
            "Hikaye ve içerik üretme",
            "Spotify YouTube entegrasyonu",
            "Bilgi yarışması ve quiz modu",
        ],
    },
]


def _now() -> float:
    return time.time()


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _merge_dict(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_dict(merged[key], value)
        else:
            merged[key] = value
    return merged


def _request_json(url: str, timeout: int = 8, headers: dict[str, str] | None = None) -> Any:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "JARWIS-OMEGA/7.0 (+local assistant)",
            "Accept": "application/json,text/plain,*/*",
            **(headers or {}),
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def _request_text(url: str, timeout: int = 8, headers: dict[str, str] | None = None) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "JARWIS-OMEGA/7.0 (+local assistant)",
            "Accept": "application/rss+xml,text/xml,text/plain,*/*",
            **(headers or {}),
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def _post_json(url: str, payload: dict[str, Any], timeout: int = 8) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "User-Agent": "JARWIS-OMEGA/7.0 (+local assistant)",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = {"body": body[:2000]}
        return {"status": response.status, "response": parsed}


class CapabilityHub:
    def __init__(self, data_root: Path) -> None:
        self.data_root = data_root
        self.path = data_root / "capability_hub.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_state()

    def _default_state(self) -> dict[str, Any]:
        return {
            "profile": {
                "display_name": "",
                "preferred_name": "Kanka",
                "personality": "pragmatic",
                "languages": ["tr"],
                "timezone": "Europe/Istanbul",
                "interests": [],
                "daily_briefing_enabled": True,
            },
            "memory": [],
            "habits": [],
            "tasks": [],
            "projects": [],
            "wellness": {
                "water_goal_ml": 2000,
                "water": [],
                "exercise": [],
                "sleep": [],
                "meals": [],
            },
            "integrations": {
                "webhooks": [],
                "telegram": {"enabled": False, "chat_id": ""},
                "whatsapp": {"enabled": False},
                "zapier": {"enabled": False, "webhook_url": ""},
                "marketplace": {"enabled": False, "seller_mode": "draft"},
            },
            "created_at": _now(),
            "updated_at": _now(),
        }

    def _ensure_state(self) -> None:
        if not self.path.exists():
            self._save(self._default_state())
            return
        state = self._load()
        self._save(_merge_dict(self._default_state(), state))

    def _load(self) -> dict[str, Any]:
        try:
            if self.path.exists():
                return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
        return self._default_state()

    def _save(self, state: dict[str, Any]) -> dict[str, Any]:
        state["updated_at"] = _now()
        self.path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
        return state

    def overview(self) -> dict[str, Any]:
        state = self._load()
        return {
            "success": True,
            "categories": CAPABILITY_CATEGORIES,
            "counts": {
                "memory": len(state.get("memory", [])),
                "habits": len(state.get("habits", [])),
                "tasks": len(state.get("tasks", [])),
                "projects": len(state.get("projects", [])),
                "wellness_logs": sum(len(state.get("wellness", {}).get(key, [])) for key in ("water", "exercise", "sleep", "meals")),
            },
            "runtime": {
                "python_required_for_packaged_exe": False,
                "external_accounts_required": ["Telegram bot", "WhatsApp Business/API", "Zapier/Webhook", "paid market integrations"],
                "internet_required": ["weather", "crypto", "stocks", "news", "sports", "model downloads"],
            },
        }

    def get_profile(self) -> dict[str, Any]:
        return {"success": True, "profile": self._load().get("profile", {})}

    def update_profile(self, patch: dict[str, Any]) -> dict[str, Any]:
        state = self._load()
        state["profile"] = _merge_dict(state.get("profile", {}), patch or {})
        self._save(state)
        return {"success": True, "profile": state["profile"]}

    def add_memory(self, content: str, tags: list[str] | None = None, source: str = "manual") -> dict[str, Any]:
        content = str(content or "").strip()
        if not content:
            raise ValueError("memory content is required")
        state = self._load()
        item = {
            "id": _new_id("mem"),
            "content": content[:4000],
            "tags": [str(tag).strip() for tag in (tags or []) if str(tag).strip()],
            "source": str(source or "manual"),
            "created_at": _now(),
        }
        state.setdefault("memory", []).append(item)
        state["memory"] = state["memory"][-500:]
        self._save(state)
        return {"success": True, "memory": item}

    def list_memory(self, query: str = "", limit: int = 50) -> dict[str, Any]:
        state = self._load()
        query_l = str(query or "").strip().lower()
        items = list(reversed(state.get("memory", [])))
        if query_l:
            items = [item for item in items if query_l in str(item.get("content", "")).lower() or any(query_l in str(tag).lower() for tag in item.get("tags", []))]
        return {"success": True, "memory": items[: max(1, min(int(limit or 50), 200))]}

    def record_habit(self, name: str, value: float = 1, unit: str = "count", note: str = "") -> dict[str, Any]:
        name = str(name or "").strip()
        if not name:
            raise ValueError("habit name is required")
        state = self._load()
        event = {
            "id": _new_id("habit"),
            "name": name,
            "value": float(value or 0),
            "unit": str(unit or "count"),
            "note": str(note or "")[:1000],
            "created_at": _now(),
        }
        state.setdefault("habits", []).append(event)
        state["habits"] = state["habits"][-1000:]
        self._save(state)
        return {"success": True, "habit": event}

    def daily_briefing(self) -> dict[str, Any]:
        state = self._load()
        open_tasks = [task for task in state.get("tasks", []) if task.get("status") != "done"]
        recent_memory = list(reversed(state.get("memory", [])))[:5]
        wellness = self.wellness_summary()["summary"]
        profile = state.get("profile", {})
        lines = [
            f"Merhaba {profile.get('preferred_name') or 'Kanka'}.",
            f"Acik gorev: {len(open_tasks)}.",
            f"Bugunku su: {wellness.get('water_today_ml', 0)} / {wellness.get('water_goal_ml', 2000)} ml.",
        ]
        if open_tasks[:3]:
            lines.append("Oncelikli isler: " + "; ".join(task.get("title", "") for task in open_tasks[:3]))
        if recent_memory:
            lines.append("Son hafiza notlari: " + "; ".join(item.get("content", "")[:80] for item in recent_memory[:3]))
        return {"success": True, "briefing": "\n".join(lines), "tasks": open_tasks[:10], "memory": recent_memory, "wellness": wellness}

    def create_task(self, payload: dict[str, Any]) -> dict[str, Any]:
        title = str(payload.get("title") or "").strip()
        if not title:
            raise ValueError("task title is required")
        state = self._load()
        task = {
            "id": _new_id("task"),
            "title": title[:300],
            "project_id": str(payload.get("project_id") or ""),
            "priority": str(payload.get("priority") or "normal"),
            "due_at": str(payload.get("due_at") or ""),
            "status": str(payload.get("status") or "open"),
            "notes": str(payload.get("notes") or "")[:4000],
            "created_at": _now(),
            "updated_at": _now(),
        }
        state.setdefault("tasks", []).append(task)
        self._save(state)
        return {"success": True, "task": task}

    def list_tasks(self, status: str = "") -> dict[str, Any]:
        tasks = list(reversed(self._load().get("tasks", [])))
        if status:
            tasks = [task for task in tasks if task.get("status") == status]
        return {"success": True, "tasks": tasks[:200]}

    def update_task(self, task_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        state = self._load()
        for task in state.get("tasks", []):
            if task.get("id") == task_id:
                task.update({key: value for key, value in (patch or {}).items() if key in {"title", "project_id", "priority", "due_at", "status", "notes"}})
                task["updated_at"] = _now()
                self._save(state)
                return {"success": True, "task": task}
        return {"success": False, "error": "task_not_found"}

    def create_project(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise ValueError("project name is required")
        state = self._load()
        project = {
            "id": _new_id("project"),
            "name": name[:200],
            "description": str(payload.get("description") or "")[:2000],
            "status": str(payload.get("status") or "active"),
            "created_at": _now(),
        }
        state.setdefault("projects", []).append(project)
        self._save(state)
        return {"success": True, "project": project}

    def list_projects(self) -> dict[str, Any]:
        return {"success": True, "projects": list(reversed(self._load().get("projects", [])))[:100]}

    def summarize_meeting(self, transcript: str) -> dict[str, Any]:
        text = re.sub(r"\s+", " ", str(transcript or "")).strip()
        if not text:
            raise ValueError("transcript is required")
        sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]
        keywords = ("karar", "aksiyon", "action", "todo", "yapilacak", "yapılacak", "deadline", "son tarih", "plan")
        important = [s for s in sentences if any(k in s.lower() for k in keywords)]
        summary = (important[:5] or sentences[:5])
        actions = [s for s in sentences if any(k in s.lower() for k in ("todo", "aksiyon", "yapilacak", "yapılacak", "atama", "sorumlu"))]
        return {
            "success": True,
            "summary": summary,
            "action_items": actions[:10],
            "decisions": [s for s in sentences if "karar" in s.lower() or "decided" in s.lower()][:10],
            "sentence_count": len(sentences),
        }

    def email_draft(self, payload: dict[str, Any]) -> dict[str, Any]:
        to = str(payload.get("to") or "").strip()
        subject = str(payload.get("subject") or "Konu").strip()
        tone = str(payload.get("tone") or "net ve profesyonel").strip()
        bullets = payload.get("bullets") or payload.get("points") or []
        if isinstance(bullets, str):
            bullets = [line.strip() for line in bullets.splitlines() if line.strip()]
        body_lines = [f"Merhaba{(' ' + to) if to else ''},", "", f"{tone.capitalize()} bir not olarak:"]
        body_lines += [f"- {str(item)}" for item in bullets[:12]]
        body_lines += ["", "Uygunsa geri dönüşünü bekliyorum.", "", "Saygılarımla,"]
        return {"success": True, "subject": subject, "body": "\n".join(body_lines)}

    def code_debug(self, payload: dict[str, Any]) -> dict[str, Any]:
        code = str(payload.get("code") or "")
        error = str(payload.get("error") or "")
        language = str(payload.get("language") or "auto")
        haystack = f"{code}\n{error}".lower()
        findings = []
        if "traceback" in haystack or "exception" in haystack:
            findings.append("Stack trace'in en alt satirindaki exception tipi ve dosya/satir numarasi ilk kontrol noktasi.")
        if "none" in haystack or "null" in haystack or "undefined" in haystack:
            findings.append("Bos/null deger kontrolu eksik olabilir; girdileri ve API response alanlarini dogrula.")
        if "permission" in haystack or "access is denied" in haystack:
            findings.append("Yetki veya dosya kilidi problemi olabilir; process ve dosya izinlerini kontrol et.")
        if "timeout" in haystack:
            findings.append("Timeout icin ag/IO bekleme suresi, retry ve async bloklama noktalarini kontrol et.")
        if not findings:
            findings.append("Repro adimlarini kucult, input/output sozlesmesini yaz, sonra hatayi tek fonksiyona indir.")
        return {
            "success": True,
            "language": language,
            "findings": findings,
            "checklist": ["minimal repro", "input validation", "logs", "unit test", "regression test"],
        }

    def analyze_file(self, raw_path: str) -> dict[str, Any]:
        path = Path(str(raw_path or "")).expanduser()
        if not path.exists() or not path.is_file():
            raise ValueError("file does not exist")
        suffix = path.suffix.lower()
        stat = path.stat()
        result: dict[str, Any] = {
            "success": True,
            "path": str(path),
            "name": path.name,
            "extension": suffix,
            "size_bytes": stat.st_size,
            "modified_at": stat.st_mtime,
            "summary": [],
        }
        if suffix in {".txt", ".md", ".log", ".py", ".js", ".css", ".html", ".json"}:
            text = path.read_text(encoding="utf-8", errors="replace")
            result["line_count"] = text.count("\n") + 1
            result["preview"] = text[:2000]
            result["summary"].append(f"{result['line_count']} satir metin okundu.")
            if suffix == ".json":
                try:
                    parsed = json.loads(text)
                    result["json_type"] = type(parsed).__name__
                    result["json_keys"] = list(parsed.keys())[:30] if isinstance(parsed, dict) else []
                except json.JSONDecodeError as exc:
                    result["json_error"] = str(exc)
        elif suffix == ".csv":
            with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
                rows = list(csv.reader(handle))
            result["rows"] = len(rows)
            result["columns"] = len(rows[0]) if rows else 0
            result["preview_rows"] = rows[:10]
            result["summary"].append(f"{result['rows']} satir, {result['columns']} kolon CSV.")
        elif suffix == ".xlsx":
            result.update(_analyze_xlsx(path))
        elif suffix == ".pdf":
            result.update(_analyze_pdf(path))
        else:
            result["summary"].append("Dosya turu icin metadata analizi yapildi.")
        return result

    def weather(self, location: str) -> dict[str, Any]:
        location = str(location or "Istanbul").strip()
        try:
            geo_url = "https://geocoding-api.open-meteo.com/v1/search?count=1&language=tr&format=json&name=" + urllib.parse.quote(location)
            geo = _request_json(geo_url)
            place = (geo.get("results") or [])[0]
            lat, lon = place["latitude"], place["longitude"]
            forecast_url = (
                "https://api.open-meteo.com/v1/forecast?"
                + urllib.parse.urlencode({
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m",
                    "timezone": "auto",
                })
            )
            data = _request_json(forecast_url)
            return {"success": True, "location": place, "current": data.get("current", {}), "source": "open-meteo"}
        except Exception as exc:
            return {"success": False, "error": str(exc), "location": location}

    def traffic(self, location: str) -> dict[str, Any]:
        location = str(location or "").strip() or "current location"
        q = urllib.parse.quote_plus(location)
        return {
            "success": True,
            "location": location,
            "map_url": f"https://www.google.com/maps/search/?api=1&query={q}",
            "note": "Canli trafik skoru icin Google/Here/TomTom API anahtari gerekir; harita linki hazirlandi.",
        }

    def crypto_prices(self, symbols: str = "bitcoin,ethereum", currency: str = "usd") -> dict[str, Any]:
        alias = {"btc": "bitcoin", "eth": "ethereum", "sol": "solana", "doge": "dogecoin", "bnb": "binancecoin"}
        ids = [alias.get(part.strip().lower(), part.strip().lower()) for part in symbols.split(",") if part.strip()]
        try:
            url = "https://api.coingecko.com/api/v3/simple/price?" + urllib.parse.urlencode({
                "ids": ",".join(ids[:20]),
                "vs_currencies": currency,
                "include_24hr_change": "true",
            })
            return {"success": True, "prices": _request_json(url), "source": "coingecko"}
        except Exception as exc:
            return {"success": False, "error": str(exc), "symbols": ids}

    def stock_quote(self, symbol: str) -> dict[str, Any]:
        symbol = str(symbol or "AAPL").strip().lower()
        stooq_symbol = symbol if "." in symbol else f"{symbol}.us"
        try:
            url = "https://stooq.com/q/l/?" + urllib.parse.urlencode({"s": stooq_symbol, "f": "sd2t2ohlcv", "h": "", "e": "csv"})
            text = _request_text(url)
            rows = list(csv.DictReader(io.StringIO(text)))
            quote = rows[0] if rows else {}
            return {"success": True, "symbol": symbol.upper(), "quote": quote, "source": "stooq"}
        except Exception as exc:
            return {"success": False, "error": str(exc), "symbol": symbol.upper()}

    def news(self, query: str = "", limit: int = 8) -> dict[str, Any]:
        query = str(query or "").strip()
        try:
            if query:
                url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": query, "hl": "tr", "gl": "TR", "ceid": "TR:tr"})
            else:
                url = "https://news.google.com/rss?hl=tr&gl=TR&ceid=TR:tr"
            xml = _request_text(url)
            root = ET.fromstring(xml)
            items = []
            for item in root.findall(".//item")[: max(1, min(int(limit or 8), 20))]:
                items.append({
                    "title": item.findtext("title") or "",
                    "link": item.findtext("link") or "",
                    "published": item.findtext("pubDate") or "",
                    "source": (item.findtext("source") or ""),
                })
            return {"success": True, "items": items, "source": "google-news-rss"}
        except Exception as exc:
            return {"success": False, "error": str(exc), "items": []}

    def sports(self, league: str = "nba") -> dict[str, Any]:
        league = str(league or "nba").lower()
        league_map = {
            "nba": ("basketball", "nba"),
            "nfl": ("football", "nfl"),
            "mlb": ("baseball", "mlb"),
            "nhl": ("hockey", "nhl"),
            "wnba": ("basketball", "wnba"),
            "epl": ("soccer", "eng.1"),
        }
        sport, espn_league = league_map.get(league, league_map["nba"])
        try:
            url = f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{espn_league}/scoreboard"
            data = _request_json(url)
            events = []
            for event in data.get("events", [])[:12]:
                comp = (event.get("competitions") or [{}])[0]
                events.append({
                    "name": event.get("name"),
                    "short_name": event.get("shortName"),
                    "date": event.get("date"),
                    "status": comp.get("status", {}).get("type", {}).get("description"),
                    "competitors": [
                        {"team": c.get("team", {}).get("displayName"), "score": c.get("score")}
                        for c in comp.get("competitors", [])
                    ],
                })
            return {"success": True, "league": league, "events": events, "source": "espn"}
        except Exception as exc:
            return {"success": False, "error": str(exc), "league": league, "events": []}

    def integration_status(self) -> dict[str, Any]:
        state = self._load().get("integrations", {})
        redacted = json.loads(json.dumps(state))
        if redacted.get("telegram", {}).get("token"):
            redacted["telegram"]["token"] = "***"
        return {
            "success": True,
            "integrations": redacted,
            "web_app": {"available": True, "local_url": "http://127.0.0.1:8888"},
            "mobile_app": {"available": False, "status": "API hazir; mobil istemci ayri paketlenmeli."},
            "marketplace": {"status": state.get("marketplace", {}).get("seller_mode", "draft")},
        }

    def update_integrations(self, patch: dict[str, Any]) -> dict[str, Any]:
        state = self._load()
        state["integrations"] = _merge_dict(state.get("integrations", {}), patch or {})
        self._save(state)
        return self.integration_status()

    def webhook_test(self, url: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not str(url or "").startswith(("http://", "https://")):
            raise ValueError("webhook url must be http(s)")
        return {"success": True, "webhook": _post_json(url, payload or {"source": "jarwis", "test": True})}

    def telegram_send(self, token: str, chat_id: str, text: str) -> dict[str, Any]:
        token = token or os.environ.get("JARWIS_TELEGRAM_BOT_TOKEN", "")
        chat_id = chat_id or os.environ.get("JARWIS_TELEGRAM_CHAT_ID", "")
        if not token or not chat_id:
            return {"success": False, "setup_required": True, "message": "Telegram bot token ve chat_id gerekli."}
        url = f"https://api.telegram.org/bot{urllib.parse.quote(token)}/sendMessage"
        return {"success": True, "telegram": _post_json(url, {"chat_id": chat_id, "text": str(text or "")[:3500]})}

    def whatsapp_link(self, phone: str, text: str) -> dict[str, Any]:
        clean_phone = re.sub(r"[^0-9+]", "", str(phone or ""))
        url = "https://wa.me/" + clean_phone.replace("+", "") + "?text=" + urllib.parse.quote(str(text or ""))
        return {"success": True, "url": url, "background_send": False, "note": "WhatsApp resmi arka plan gonderimi icin Business API gerekir."}

    def wellness_log(self, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
        kind = str(kind or "").lower()
        mapping = {"water": "water", "exercise": "exercise", "sleep": "sleep", "meal": "meals", "meals": "meals"}
        bucket = mapping.get(kind)
        if not bucket:
            raise ValueError("unsupported wellness kind")
        if (payload or {}).get("__test"):
            return {"success": True, "kind": kind, "entry": {"id": "test", "created_at": _now(), **(payload or {})}, "dry_run": True}
        state = self._load()
        item = {"id": _new_id(kind), "created_at": _now(), **(payload or {})}
        state.setdefault("wellness", {}).setdefault(bucket, []).append(item)
        state["wellness"][bucket] = state["wellness"][bucket][-500:]
        self._save(state)
        return {"success": True, "kind": kind, "entry": item}

    def wellness_summary(self) -> dict[str, Any]:
        state = self._load()
        wellness = state.get("wellness", {})
        day_start = _now() - 86400
        water_today = sum(float(item.get("ml") or item.get("amount_ml") or 0) for item in wellness.get("water", []) if float(item.get("created_at", 0)) >= day_start)
        exercise_today = sum(float(item.get("minutes") or 0) for item in wellness.get("exercise", []) if float(item.get("created_at", 0)) >= day_start)
        calories_today = sum(float(item.get("calories") or 0) for item in wellness.get("meals", []) if float(item.get("created_at", 0)) >= day_start)
        latest_sleep = (wellness.get("sleep", []) or [{}])[-1]
        return {
            "success": True,
            "summary": {
                "water_today_ml": water_today,
                "water_goal_ml": wellness.get("water_goal_ml", 2000),
                "exercise_today_min": exercise_today,
                "calories_today": calories_today,
                "latest_sleep": latest_sleep,
            },
        }

    def breathing_plan(self, mode: str = "box") -> dict[str, Any]:
        plans = {
            "box": {"name": "Box breathing", "cycle": [("nefes al", 4), ("tut", 4), ("ver", 4), ("tut", 4)], "rounds": 5},
            "calm": {"name": "4-7-8", "cycle": [("nefes al", 4), ("tut", 7), ("ver", 8)], "rounds": 4},
            "focus": {"name": "Odak sıfırlama", "cycle": [("nefes al", 3), ("ver", 5)], "rounds": 8},
        }
        return {"success": True, "plan": plans.get(str(mode or "box"), plans["box"])}

    def analyze_tone(self, text: str) -> dict[str, Any]:
        lowered = str(text or "").lower()
        negative = sum(1 for word in ("kotu", "kötü", "sinir", "stres", "hata", "problem", "yorgun", "berbat") if word in lowered)
        positive = sum(1 for word in ("iyi", "harika", "super", "süper", "tesekkur", "teşekkür", "guzel", "güzel") if word in lowered)
        if negative > positive:
            mood, voice = "stressed", "sakin, net, kisa"
        elif positive > negative:
            mood, voice = "positive", "enerjik ve hizli"
        else:
            mood, voice = "neutral", "dogal ve dengeli"
        return {"success": True, "mood": mood, "tone_instruction": voice, "scores": {"positive": positive, "negative": negative}}

    def media_recommend(self, kind: str = "music", mood: str = "focus") -> dict[str, Any]:
        catalog = {
            "music": {
                "focus": ["lofi coding radio", "deep focus instrumental", "Hans Zimmer live"],
                "game": ["phonk gaming mix", "drum and bass gaming", "rock workout mix"],
                "calm": ["acoustic chill", "piano sleep", "ambient focus"],
            },
            "film": {
                "focus": ["The Social Network", "Arrival", "The Imitation Game"],
                "game": ["Ready Player One", "Free Guy", "Edge of Tomorrow"],
                "calm": ["Her", "Chef", "The Secret Life of Walter Mitty"],
            },
            "dizi": {
                "focus": ["Severance", "Mr. Robot", "Silicon Valley"],
                "game": ["Arcane", "The Last of Us", "Cyberpunk Edgerunners"],
                "calm": ["Ted Lasso", "Detectorists", "Midnight Diner"],
            },
        }
        kind = str(kind or "music").lower()
        mood = str(mood or "focus").lower()
        return {"success": True, "kind": kind, "mood": mood, "items": catalog.get(kind, catalog["music"]).get(mood, catalog.get(kind, catalog["music"])["focus"])}

    def game_strategy(self, game: str, goal: str = "ranked") -> dict[str, Any]:
        game_l = str(game or "").lower()
        base = ["Isinma rutini 10 dakika", "FPS ve ping kontrolu", "Her mac sonrasi tek hata notu", "Tilt olunca 3 dakika mola"]
        if "valorant" in game_l:
            base += ["Crosshair placement'i kafa hizasinda tut", "Utility kullanmadan peek alma", "Ekonomi roundlarini onceden planla"]
        elif "lol" in game_l or "league" in game_l:
            base += ["Ilk 10 dakika CS hedefi koy", "Objektif zamanlarini 60 sn onceden ping'le", "Koridor itmeden roam atma"]
        return {"success": True, "game": game or "general", "goal": goal, "strategy": base}

    def story(self, prompt: str, genre: str = "sci-fi") -> dict[str, Any]:
        prompt = str(prompt or "Jarvis ile gece vardiyasi").strip()
        return {
            "success": True,
            "title": prompt[:80].title(),
            "outline": [
                f"Kurulum: {prompt} fikri {genre} tonunda tanitilir.",
                "Gerilim: Ana karakter beklenmeyen bir sistem sinyali yakalar.",
                "Donusum: Karar aninda risk ile sadakat arasinda secim yapilir.",
                "Final: Kucuk ama net bir zaferle yeni bir kapı acilir.",
            ],
        }

    def trivia(self, category: str = "general", difficulty: str = "normal") -> dict[str, Any]:
        questions = [
            {"q": "Python'da sozluk veri tipinin temel amaci nedir?", "a": "Anahtar-deger eslesmesi tutmak."},
            {"q": "HTTP 404 genel olarak neyi ifade eder?", "a": "Kaynak bulunamadi."},
            {"q": "Valorant'ta spike kurulduktan sonra temel oncelik nedir?", "a": "Alan kontrolu ve zamani iyi kullanmak."},
            {"q": "Bir API webhook'u ne zaman calisir?", "a": "Belirli olay olunca hedef URL'ye istek gonderildiginde."},
        ]
        return {"success": True, "category": category, "difficulty": difficulty, "questions": questions}

    def self_test(self, include_external: bool = False) -> dict[str, Any]:
        tests: list[dict[str, Any]] = []

        def add(name: str, fn) -> None:
            try:
                value = fn()
                tests.append({"name": name, "success": bool(value.get("success", True)), "result": value})
            except Exception as exc:
                tests.append({"name": name, "success": False, "error": str(exc)})

        add("overview", self.overview)
        add("profile", self.get_profile)
        add("memory", lambda: self.list_memory(limit=1))
        add("briefing", self.daily_briefing)
        add("tasks", self.list_tasks)
        add("projects", self.list_projects)
        add("meeting_summary", lambda: self.summarize_meeting("Karar: paketlenecek. Aksiyon: smoke test calisacak."))
        add("email_draft", lambda: self.email_draft({"to": "ekip", "subject": "Test", "bullets": ["Paket hazir"]}))
        add("code_debug", lambda: self.code_debug({"error": "PermissionError: access is denied"}))
        add("integrations", self.integration_status)
        add("wellness", self.wellness_summary)
        add("breathing", self.breathing_plan)
        add("tone", lambda: self.analyze_tone("Bugun biraz stres var ama durum iyi."))
        add("media", lambda: self.media_recommend("music", "focus"))
        add("game_strategy", lambda: self.game_strategy("Valorant"))
        add("story", lambda: self.story("Jarvis yeni modul"))
        add("trivia", self.trivia)
        if include_external:
            add("weather", lambda: self.weather("Istanbul"))
            add("traffic", lambda: self.traffic("Istanbul"))
            add("crypto", lambda: self.crypto_prices("bitcoin"))
            add("stock", lambda: self.stock_quote("AAPL"))
            add("news", lambda: self.news("teknoloji", 3))
            add("sports", lambda: self.sports("nba"))
        return {"success": all(test["success"] for test in tests), "tests": tests}


def _analyze_pdf(path: Path) -> dict[str, Any]:
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(path))
        text_parts = []
        for page in reader.pages[:5]:
            text_parts.append(page.extract_text() or "")
        text = "\n".join(text_parts)
        return {
            "pages": len(reader.pages),
            "preview": text[:2000],
            "summary": [f"{len(reader.pages)} sayfa PDF okundu."],
        }
    except Exception as exc:
        raw = path.read_bytes()[:20000].decode("latin-1", errors="ignore")
        return {
            "pages": None,
            "preview": re.sub(r"[^A-Za-z0-9üğışçöÜĞİŞÇÖ .,;:!?@/_-]+", " ", raw)[:1200],
            "summary": ["PDF icin temel metadata/raw onizleme yapildi. Tam metin icin pypdf paketlenmeli."],
            "parser_warning": str(exc),
        }


def _analyze_xlsx(path: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(path) as archive:
            shared = []
            if "xl/sharedStrings.xml" in archive.namelist():
                root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                for item in root.findall(".//a:si", ns):
                    shared.append("".join(t.text or "" for t in item.findall(".//a:t", ns)))
            sheet_names = [name for name in archive.namelist() if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")]
            preview_rows = []
            if sheet_names:
                root = ET.fromstring(archive.read(sheet_names[0]))
                ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                for row in root.findall(".//a:sheetData/a:row", ns)[:10]:
                    values = []
                    for cell in row.findall("a:c", ns)[:12]:
                        value = cell.findtext("a:v", default="", namespaces=ns)
                        if cell.attrib.get("t") == "s" and value.isdigit() and int(value) < len(shared):
                            value = shared[int(value)]
                        values.append(value)
                    preview_rows.append(values)
            return {
                "sheets": len(sheet_names),
                "preview_rows": preview_rows,
                "summary": [f"{len(sheet_names)} Excel sayfasi bulundu."],
            }
    except Exception as exc:
        return {"summary": ["Excel metadata analizi basarisiz."], "parser_warning": str(exc)}

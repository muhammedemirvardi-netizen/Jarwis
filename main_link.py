"""
JARWIS OMEGA local core API.
FastAPI WebSocket/REST server that wraps local system modules.
"""

import sys
import os
import json
import asyncio
import html
import re
import time
import secrets
import urllib.parse
import urllib.request
from pathlib import Path

try:
    from version import APP_NAME, APP_VERSION, API_VERSION, version_payload
except Exception:
    APP_NAME = "JARWIS OMEGA"
    APP_VERSION = "7.0"
    API_VERSION = "7.0"

    def version_payload() -> dict:
        return {
            "name": APP_NAME,
            "version": APP_VERSION,
            "api_version": API_VERSION,
            "codename": "Fallback",
            "channel": "standalone",
        }


def _disk_usage_path() -> str:
    if sys.platform == "win32":
        return os.environ.get("SystemDrive", "C:") + "\\"
    return os.path.expanduser("~") or "/"


try:
    from contextlib import asynccontextmanager
    from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import JSONResponse, FileResponse, HTMLResponse
    import uvicorn
except ImportError:
    raise RuntimeError("FastAPI/Uvicorn dependencies are missing. Run GUNCELLE.bat once.")

# ─── Standalone Core Imports ──────────────────────────────────────────────────
try:
    from jarwis_core import (
        AutomationEngine,
        BandwidthPrioritizer,
        DPIFirewall,
        GameOptimizer,
        LeakPreventer,
        PerformanceTurboManager,
        RAMManager,
        ScheduledActionManager,
        ServiceOptimizer,
        SystemGuardian,
        TempCleaner,
        WifiOptimizer,
        active_power_scheme_guid,
        automation_capabilities,
        data_dir,
        disk_snapshot,
        is_admin,
        kill_named_process,
        list_power_plans,
        list_processes,
        list_services,
        network_ping,
        runtime_summary,
        run_shell_command,
        service_control,
        set_autostart,
        set_named_process_priority,
        set_power_plan,
        system_snapshot,
        top_processes,
    )
    from jarwis_voice import JarwisVoiceEngine
    print("[JARWIS-LINK] Standalone system core loaded")
    MODULES_LOADED = True
except Exception as e:
    print(f"[JARWIS-LINK] Standalone core not available: {e}")
    MODULES_LOADED = False

import psutil

# ─── Constants ────────────────────────────────────────────────────────────────
LINK_HOST = "127.0.0.1"
LINK_PORT = 8888
RUNTIME_HOST = LINK_HOST
RUNTIME_PORT = LINK_PORT
STARTUP_TOKEN = secrets.token_hex(16)
YOUTUBE_RESOLVE_CACHE: dict[str, tuple[float, str]] = {}

# Determine base directory (PyInstaller or normal)
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    BASE_DIR = sys._MEIPASS
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ─── Module Instances (monitors start via lifespan, not import) ───────────────
if MODULES_LOADED:
    ram_manager = RAMManager()
    temp_cleaner = TempCleaner()
    bw_prior = BandwidthPrioritizer()
    wifi_opt = WifiOptimizer()
    leak_prev = LeakPreventer()
    dpi_firewall = DPIFirewall()
    scheduled_actions = ScheduledActionManager()
    automation_engine = AutomationEngine(scheduled_actions)
    service_optimizer = ServiceOptimizer()
    game_optimizer = GameOptimizer(automation_engine, service_optimizer)
    performance_turbo = PerformanceTurboManager(ram_manager, temp_cleaner, service_optimizer, game_optimizer)
    system_guardian = SystemGuardian(service_optimizer, temp_cleaner)
    voice_engine = JarwisVoiceEngine()
else:
    ram_manager = temp_cleaner = bw_prior = wifi_opt = leak_prev = dpi_firewall = None
    automation_engine = service_optimizer = game_optimizer = performance_turbo = None
    system_guardian = scheduled_actions = voice_engine = None

try:
    from settings_store import load_settings, mark_first_run_done, update_settings
    SETTINGS_LOADED = True
except Exception as e:
    print(f"[JARWIS] Settings store not available: {e}")
    SETTINGS_LOADED = False

try:
    from chat_store import load_chat_history, save_chat_history
    CHAT_HISTORY_LOADED = True
except Exception as e:
    print(f"[JARWIS] Chat history store not available: {e}")
    CHAT_HISTORY_LOADED = False

try:
    from stt import STTService
    stt_service = STTService()
    STT_LOADED = True
except Exception as e:
    print(f"[JARWIS] STT service not available: {e}")
    stt_service = None
    STT_LOADED = False

try:
    from capability_hub import CapabilityHub

    capability_hub = CapabilityHub(data_dir() if MODULES_LOADED else Path(BASE_DIR) / "data")
    CAPABILITY_HUB_LOADED = True
except Exception as e:
    print(f"[JARWIS] Capability hub not available: {e}")
    capability_hub = None
    CAPABILITY_HUB_LOADED = False


@asynccontextmanager
async def _lifespan(application: FastAPI):
    if MODULES_LOADED:
        ram_manager.start()
        dpi_firewall.start()
        game_optimizer.start()
        system_guardian.start()
        scheduled_actions.start()
    print(f"[JARWIS] Local core online http://{RUNTIME_HOST}:{RUNTIME_PORT} token={STARTUP_TOKEN[:8]}...")
    try:
        yield
    finally:
        if MODULES_LOADED:
            system_guardian.stop()
            scheduled_actions.stop()


# ─── App Init ─────────────────────────────────────────────────────────────────
app = FastAPI(title=f"{APP_NAME} Local Core API", version=APP_VERSION, lifespan=_lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["null"],
    allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost):\d+$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Active WebSocket connections
connected_clients: list[WebSocket] = []


def _action_log_path() -> str:
    try:
        if callable(globals().get("data_dir")):
            base = data_dir()
            base.mkdir(parents=True, exist_ok=True)
            return str(base / "action_log.jsonl")
    except Exception:
        pass
    fallback = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    os.makedirs(fallback, exist_ok=True)
    return os.path.join(fallback, "action_log.jsonl")


def _append_action_log(entry: dict) -> None:
    try:
        with open(_action_log_path(), "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:
        _debug_log("H8", "main_link.py:_append_action_log", "write_failed", {"error": str(e)})


@app.middleware("http")
async def action_log_middleware(request: Request, call_next):
    started = time.time()
    response = await call_next(request)
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.url.path.startswith("/api/"):
        _append_action_log({
            "timestamp": started,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": round((time.time() - started) * 1000, 1),
            "client": request.client.host if request.client else "",
        })
    return response

# ─── Helpers ──────────────────────────────────────────────────────────────────
def get_system_telemetry() -> dict:
    """Gather real-time system metrics."""
    try:
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage(_disk_usage_path())
        net_io = psutil.net_io_counters()

        # Temp size
        temp_mb = 0.0
        if MODULES_LOADED and temp_cleaner:
            temp_mb = temp_cleaner.get_temp_size()
        else:
            temp_path = os.environ.get("TEMP", "")
            if temp_path and os.path.exists(temp_path):
                for r, _, files in os.walk(temp_path):
                    for f in files:
                        try:
                            temp_mb += os.path.getsize(os.path.join(r, f))
                        except Exception:
                            pass
                temp_mb = round(temp_mb / (1024 * 1024), 1)

        # WiFi signal
        wifi_signal = 0
        if MODULES_LOADED and wifi_opt:
            wifi_signal = wifi_opt.get_signal_strength()

        # Firewall stats
        blocked_ips = 0
        active_conns = 0
        if MODULES_LOADED and dpi_firewall:
            fw_status = dpi_firewall.get_status()
            blocked_ips = fw_status.get("blocked_ips", 0)
            active_conns = fw_status.get("connections_tracked", 0)
        else:
            try:
                active_conns = len(psutil.net_connections(kind='inet'))
            except Exception:
                active_conns = 0

        return {
            "cpu_percent": psutil.cpu_percent(interval=None),
            "ram_percent": mem.percent,
            "ram_available_gb": round(mem.available / (1024**3), 1),
            "ram_total_gb": round(mem.total / (1024**3), 1),
            "disk_percent": disk.percent,
            "disk_free_gb": round(disk.free / (1024**3), 1),
            "temp_mb": temp_mb,
            "wifi_signal": wifi_signal,
            "active_conns": active_conns,
            "blocked_ips": blocked_ips,
            "net_sent_mb": round(net_io.bytes_sent / (1024**2), 1),
            "net_recv_mb": round(net_io.bytes_recv / (1024**2), 1),
            "game": game_optimizer.status() if MODULES_LOADED and game_optimizer else {},
            "performance": performance_turbo.status() if MODULES_LOADED and performance_turbo else {},
            "guardian": system_guardian.status() if MODULES_LOADED and system_guardian else {},
            "power_scheme": active_power_scheme_guid() if MODULES_LOADED else None,
            "admin": is_admin() if MODULES_LOADED else False,
            "top_processes": top_processes() if MODULES_LOADED else [],
            "runtime": runtime_summary() if MODULES_LOADED else {"standalone_core": False},
            "timestamp": time.time()
        }
    except Exception as e:
        return {"error": str(e), "timestamp": time.time()}


# ─── REST Routes ──────────────────────────────────────────────────────────────

@app.get("/")
async def root():
    html_path = os.path.join(BASE_DIR, "index.html")
    if os.path.exists(html_path):
        return FileResponse(html_path, media_type="text/html")
    payload = version_payload()
    payload.update({"status": "JARWIS local core online", "standalone": MODULES_LOADED})
    return payload


def _safe_file_response(filename: str, media_type: str):
    safe_name = os.path.basename(filename)
    path = os.path.join(BASE_DIR, safe_name)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail=f"{safe_name} not found")
    headers = {}
    if media_type.startswith("video/"):
        headers = {
            "Accept-Ranges": "bytes",
            "Cache-Control": "public, max-age=86400",
        }
    return FileResponse(path, media_type=media_type, headers=headers)


@app.get("/index.css")
async def serve_css():
    return _safe_file_response("index.css", "text/css")


@app.get("/app.js")
async def serve_js():
    return _safe_file_response("app.js", "application/javascript")


@app.get("/hologram_globe.webm")
async def serve_video():
    return _safe_file_response("hologram_globe.webm", "video/webm")


@app.get("/hologram_globe.mp4")
async def serve_video_mp4():
    return _safe_file_response("hologram_globe.mp4", "video/mp4")


@app.get("/media/{filename}")
async def serve_media(filename: str):
    ext = os.path.splitext(filename)[1].lower()
    media_types = {
        ".webm": "video/webm",
        ".mp4": "video/mp4",
        ".css": "text/css",
        ".js": "application/javascript",
    }
    media_type = media_types.get(ext, "application/octet-stream")
    return _safe_file_response(filename, media_type)


@app.get("/music/youtube-lite")
async def youtube_lite(query: str = ""):
    q = urllib.parse.unquote_plus(query or "").strip()
    safe_q = html.escape(q or "JARWIS music")
    video_id = resolve_youtube_video_id(q)
    if video_id:
        embed_url = f"https://www.youtube-nocookie.com/embed/{video_id}?autoplay=1&playsinline=1&controls=1&modestbranding=1&rel=0&vq=tiny&enablejsapi=1"
        player_html = f"""
  <iframe id="player" src="{html.escape(embed_url)}" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>
  <script>
    setTimeout(function(){{
      try {{
        var f = document.getElementById('player');
        f.contentWindow.postMessage(JSON.stringify({{event:'command',func:'setPlaybackQuality',args:['tiny']}}), '*');
        f.contentWindow.postMessage(JSON.stringify({{event:'command',func:'playVideo',args:[]}}), '*');
      }} catch (_err) {{}}
    }}, 1200);
  </script>"""
    else:
        search = html.escape(f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q or 'JARWIS music')}")
        player_html = f"""
  <div class="fallback">
    <strong>Video otomatik çözülemedi.</strong>
    <a href="{search}" target="_blank">YouTube aramasını aç</a>
  </div>"""
    return HTMLResponse(f"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>JARWIS YouTube Lite</title>
  <style>
    html,body{{height:100%;margin:0;background:#020617;color:#e2e8f0;font-family:system-ui,sans-serif}}
    #player{{position:fixed;inset:0;width:100%;height:100%;border:0}}
    .fallback{{display:grid;place-content:center;height:100%;gap:14px;text-align:center}}
    .fallback a{{color:#22d3ee}}
    .bar{{position:fixed;left:12px;bottom:12px;right:12px;padding:10px 12px;border:1px solid rgba(6,182,212,.25);border-radius:10px;background:rgba(2,6,23,.72);backdrop-filter:blur(14px);font-size:13px}}
    .bar strong{{color:#22d3ee}}
  </style>
</head>
<body>
  {player_html}
  <div class="bar"><strong>JARWIS Lite:</strong> {safe_q} için ilk video açılıyor. Kalite düşük bant genişliği için tiny/144p isteniyor.</div>
</body>
</html>""")


def resolve_youtube_video_id(query: str) -> str:
    q = (query or "").strip()
    if not q:
        return ""
    key = q.lower()
    cached = YOUTUBE_RESOLVE_CACHE.get(key)
    if cached and time.time() - cached[0] < 3600:
        return cached[1]
    url = "https://www.youtube.com/results?sp=EgIQAQ%253D%253D&search_query=" + urllib.parse.quote_plus(q)
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.6,en;q=0.5",
            },
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            text = resp.read(1_500_000).decode("utf-8", errors="ignore")
    except Exception:
        return ""
    for video_id in re.findall(r'"videoId":"([a-zA-Z0-9_-]{11})"', text):
        if video_id:
            YOUTUBE_RESOLVE_CACHE[key] = (time.time(), video_id)
            return video_id
    return ""


@app.get("/api/system/status")
async def system_status():
    return get_system_telemetry()


@app.get("/api/health")
async def health():
    payload = version_payload()
    payload.update({
        "ok": True,
        "host": RUNTIME_HOST,
        "port": RUNTIME_PORT,
        "standalone": MODULES_LOADED,
        "core": "ready" if MODULES_LOADED else "degraded",
        "timestamp": time.time(),
    })
    return payload


@app.get("/api/version")
async def version_info():
    payload = version_payload()
    payload.update({
        "standalone": MODULES_LOADED,
        "host": RUNTIME_HOST,
        "port": RUNTIME_PORT,
        "base_dir": BASE_DIR,
    })
    return payload


@app.get("/api/capabilities")
async def capabilities_info():
    hub = capability_hub.overview() if CAPABILITY_HUB_LOADED and capability_hub else {"categories": []}
    if MODULES_LOADED:
        payload = automation_capabilities()
        payload["hub"] = hub
        return payload
    return {"actions": [], "rule_triggers": [], "scheduled_actions": [], "hub": hub}


def _capability_or_503() -> "CapabilityHub":
    if not (CAPABILITY_HUB_LOADED and capability_hub):
        raise HTTPException(status_code=503, detail="Capability hub not loaded")
    return capability_hub


@app.get("/api/capability/overview")
async def capability_overview():
    return _capability_or_503().overview()


@app.get("/api/capability/self-test")
async def capability_self_test(external: bool = False):
    return _capability_or_503().self_test(include_external=external)


@app.get("/api/profile")
async def user_profile_get():
    return _capability_or_503().get_profile()


@app.post("/api/profile")
async def user_profile_update(request: Request):
    body = await request.json()
    return _capability_or_503().update_profile(body)


@app.get("/api/memory")
async def memory_list(query: str = "", limit: int = 50):
    return _capability_or_503().list_memory(query=query, limit=limit)


@app.post("/api/memory")
async def memory_add(request: Request):
    body = await request.json()
    try:
        return _capability_or_503().add_memory(
            str(body.get("content") or ""),
            tags=body.get("tags") or [],
            source=str(body.get("source") or "manual"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/habits/event")
async def habit_event(request: Request):
    body = await request.json()
    try:
        return _capability_or_503().record_habit(
            str(body.get("name") or ""),
            value=float(body.get("value") or 1),
            unit=str(body.get("unit") or "count"),
            note=str(body.get("note") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/briefing/daily")
async def daily_briefing():
    return _capability_or_503().daily_briefing()


@app.get("/api/tasks")
async def task_list(status: str = ""):
    return _capability_or_503().list_tasks(status=status)


@app.post("/api/tasks")
async def task_create(request: Request):
    body = await request.json()
    try:
        return _capability_or_503().create_task(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.patch("/api/tasks/{task_id}")
async def task_update(task_id: str, request: Request):
    body = await request.json()
    return _capability_or_503().update_task(task_id, body)


@app.get("/api/projects")
async def project_list():
    return _capability_or_503().list_projects()


@app.post("/api/projects")
async def project_create(request: Request):
    body = await request.json()
    try:
        return _capability_or_503().create_project(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/productivity/meeting-summary")
async def productivity_meeting_summary(request: Request):
    body = await request.json()
    try:
        return _capability_or_503().summarize_meeting(str(body.get("transcript") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/productivity/email-draft")
async def productivity_email_draft(request: Request):
    return _capability_or_503().email_draft(await request.json())


@app.post("/api/productivity/code-debug")
async def productivity_code_debug(request: Request):
    return _capability_or_503().code_debug(await request.json())


@app.post("/api/productivity/file-analyze")
async def productivity_file_analyze(request: Request):
    body = await request.json()
    try:
        return _capability_or_503().analyze_file(str(body.get("path") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/realtime/weather")
async def realtime_weather(location: str = "Istanbul"):
    return _capability_or_503().weather(location)


@app.get("/api/realtime/traffic")
async def realtime_traffic(location: str = "Istanbul"):
    return _capability_or_503().traffic(location)


@app.get("/api/realtime/crypto")
async def realtime_crypto(symbols: str = "bitcoin,ethereum", currency: str = "usd"):
    return _capability_or_503().crypto_prices(symbols=symbols, currency=currency)


@app.get("/api/realtime/stock")
async def realtime_stock(symbol: str = "AAPL"):
    return _capability_or_503().stock_quote(symbol)


@app.get("/api/realtime/news")
async def realtime_news(query: str = "", limit: int = 8):
    return _capability_or_503().news(query=query, limit=limit)


@app.get("/api/realtime/sports")
async def realtime_sports(league: str = "nba"):
    return _capability_or_503().sports(league)


@app.get("/api/integrations/status")
async def integrations_status():
    return _capability_or_503().integration_status()


@app.post("/api/integrations/config")
async def integrations_config(request: Request):
    return _capability_or_503().update_integrations(await request.json())


@app.post("/api/integrations/webhook/test")
async def integrations_webhook_test(request: Request):
    body = await request.json()
    try:
        return _capability_or_503().webhook_test(str(body.get("url") or ""), payload=body.get("payload") or {})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/integrations/telegram/send")
async def integrations_telegram_send(request: Request):
    body = await request.json()
    return _capability_or_503().telegram_send(
        token=str(body.get("token") or ""),
        chat_id=str(body.get("chat_id") or ""),
        text=str(body.get("text") or ""),
    )


@app.post("/api/integrations/whatsapp/link")
async def integrations_whatsapp_link(request: Request):
    body = await request.json()
    return _capability_or_503().whatsapp_link(phone=str(body.get("phone") or ""), text=str(body.get("text") or ""))


@app.get("/api/wellness/summary")
async def wellness_summary():
    return _capability_or_503().wellness_summary()


@app.post("/api/wellness/log/{kind}")
async def wellness_log(kind: str, request: Request):
    try:
        return _capability_or_503().wellness_log(kind, await request.json())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/wellness/breathing")
async def wellness_breathing(mode: str = "box"):
    return _capability_or_503().breathing_plan(mode)


@app.post("/api/speech/tone")
async def speech_tone(request: Request):
    body = await request.json()
    return _capability_or_503().analyze_tone(str(body.get("text") or ""))


@app.get("/api/media/recommend")
async def media_recommend(kind: str = "music", mood: str = "focus"):
    return _capability_or_503().media_recommend(kind, mood)


@app.get("/api/media/game-strategy")
async def media_game_strategy(game: str = "general", goal: str = "ranked"):
    return _capability_or_503().game_strategy(game, goal)


@app.post("/api/media/story")
async def media_story(request: Request):
    body = await request.json()
    return _capability_or_503().story(str(body.get("prompt") or ""), str(body.get("genre") or "sci-fi"))


@app.get("/api/media/trivia")
async def media_trivia(category: str = "general", difficulty: str = "normal"):
    return _capability_or_503().trivia(category, difficulty)


@app.get("/api/settings")
async def api_settings():
    if not SETTINGS_LOADED:
        return {"first_run_done": True, "error": "Settings store unavailable"}
    return load_settings(include_secrets=True)


@app.post("/api/settings")
async def api_settings_update(request: Request):
    if not SETTINGS_LOADED:
        return {"success": False, "error": "Settings store unavailable"}
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Settings payload must be an object")
    return {"success": True, "settings": update_settings(body)}


@app.post("/api/settings/first-run/complete")
async def api_settings_first_run_complete():
    if not SETTINGS_LOADED:
        return {"success": False, "error": "Settings store unavailable"}
    return {"success": True, "settings": mark_first_run_done()}


@app.get("/api/chat/history")
async def api_chat_history():
    if not CHAT_HISTORY_LOADED:
        return {"version": 1, "active_chat_id": "", "sessions": [], "error": "Chat history store unavailable"}
    return load_chat_history()


@app.post("/api/chat/history")
async def api_chat_history_update(request: Request):
    if not CHAT_HISTORY_LOADED:
        return {"success": False, "error": "Chat history store unavailable"}
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Chat history payload must be an object")
    return {"success": True, "history": save_chat_history(body)}


# RAM Routes
@app.post("/api/ram/clean_standby")
async def ram_clean_standby():
    if MODULES_LOADED and ram_manager:
        result = ram_manager.clean_standby()
        return {"success": bool(result), "action": "clean_standby", "detail": ram_manager.last_result}
    return {"success": False, "error": "Module not loaded"}


@app.post("/api/ram/force_clean")
async def ram_force_clean():
    if MODULES_LOADED and ram_manager:
        result = ram_manager.force_clean()
        return {"success": bool(result), "action": "force_clean", "detail": ram_manager.last_result}
    return {"success": False, "error": "Module not loaded"}


@app.get("/api/ram/status")
async def ram_status():
    if MODULES_LOADED and ram_manager:
        return ram_manager.get_status()
    mem = psutil.virtual_memory()
    return {"used_percent": mem.percent, "available_gb": round(mem.available / (1024**3), 1)}


# Temp Routes
@app.post("/api/temp/clean")
async def temp_clean():
    if MODULES_LOADED and temp_cleaner:
        mb_freed = temp_cleaner.clean_all()
        return {"success": True, "mb_freed": mb_freed}
    return {"success": False, "error": "Module not loaded"}


@app.get("/api/temp/status")
async def temp_status():
    if MODULES_LOADED and temp_cleaner:
        return temp_cleaner.get_status()
    return {"last_cleaned_mb": 0, "current_temp_mb": 0}


# Network Routes
@app.post("/api/network/qos/apply")
async def network_qos_apply():
    if MODULES_LOADED and bw_prior:
        result = bw_prior.apply()
        if game_optimizer:
            game_optimizer.apply_game_mode()
        return {"success": bool(result), "action": "apply_qos", "detail": bw_prior.last_result}
    return {"success": False, "error": "Module not loaded"}


@app.post("/api/network/qos/remove")
async def network_qos_remove():
    if MODULES_LOADED and bw_prior:
        result = bw_prior.remove()
        return {"success": bool(result), "action": "remove_qos", "detail": bw_prior.last_result}
    return {"success": False, "error": "Module not loaded"}


@app.get("/api/network/wifi")
async def network_wifi():
    if MODULES_LOADED and wifi_opt:
        return {"signal": wifi_opt.get_signal_strength(), "scan": wifi_opt.scan_channels()[:500]}
    return {"signal": 0}


@app.post("/api/network/killswitch/enable")
async def killswitch_enable():
    if MODULES_LOADED and leak_prev:
        result = leak_prev.enable_kill_switch()
        return {"success": result, "active": True}
    return {"success": False, "error": "Module not loaded"}


@app.post("/api/network/killswitch/disable")
async def killswitch_disable():
    if MODULES_LOADED and leak_prev:
        result = leak_prev.disable_kill_switch()
        return {"success": result, "active": False}
    return {"success": False, "error": "Module not loaded"}


@app.get("/api/network/ip")
async def get_public_ip():
    if MODULES_LOADED and leak_prev:
        ip = leak_prev.check_ip_leak()
        return {"public_ip": ip}
    return {"public_ip": "unknown"}


# Game + Automation Routes
@app.get("/api/game/status")
async def game_status():
    if MODULES_LOADED and game_optimizer:
        return game_optimizer.status()
    return {"active": False, "active_processes": [], "active_games": [], "monitor": "process"}


@app.post("/api/game/optimize")
async def game_optimize():
    if MODULES_LOADED and game_optimizer:
        return game_optimizer.apply_game_mode()
    return {"success": False, "error": "Module not loaded"}


@app.post("/api/game/restore")
async def game_restore():
    if MODULES_LOADED and game_optimizer:
        return game_optimizer.restore_balanced()
    return {"success": False, "error": "Module not loaded"}


@app.post("/api/game/framegen/launch")
async def game_framegen_launch():
    if MODULES_LOADED and automation_engine:
        result = automation_engine.execute_action({"type": "launch_lossless_scaling"}, {"name": "Manual"}, "manual")
        return result
    return {"success": False, "error": "Module not loaded"}


@app.get("/api/performance/turbo/status")
async def performance_turbo_status():
    if MODULES_LOADED and performance_turbo:
        return performance_turbo.status()
    return {"active": False, "error": "Module not loaded"}


@app.post("/api/performance/turbo/apply")
async def performance_turbo_apply(request: Request):
    if MODULES_LOADED and performance_turbo:
        body = await request.json()
        return performance_turbo.apply(level=body.get("level", "aggressive"))
    return {"success": False, "error": "Module not loaded"}


@app.post("/api/performance/turbo/restore")
async def performance_turbo_restore():
    if MODULES_LOADED and performance_turbo:
        return performance_turbo.restore()
    return {"success": False, "error": "Module not loaded"}


@app.get("/api/automation/profiles")
async def automation_profiles():
    if MODULES_LOADED and automation_engine:
        return {"profiles": automation_engine.list_profiles()}
    return {"profiles": []}


@app.post("/api/automation/profile")
async def automation_profile(request: Request):
    if not (MODULES_LOADED and automation_engine):
        return {"success": False, "error": "Module not loaded"}
    body = await request.json()
    try:
        profile = automation_engine.add_or_update_profile(body)
        return {"success": True, "profile": profile}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/automation/profile/{profile_id}")
async def automation_profile_delete(profile_id: str):
    if not (MODULES_LOADED and automation_engine):
        return {"success": False, "error": "Module not loaded"}
    return automation_engine.delete_profile(profile_id)


@app.post("/api/automation/profile/{profile_id}/enabled")
async def automation_profile_enabled(profile_id: str, request: Request):
    if not (MODULES_LOADED and automation_engine):
        return {"success": False, "error": "Module not loaded"}
    body = await request.json()
    return automation_engine.set_profile_enabled(profile_id, bool(body.get("enabled", True)))


@app.get("/api/automation/rules")
async def automation_rules():
    if MODULES_LOADED and automation_engine:
        return {"rules": automation_engine.list_rules()}
    return {"rules": []}


@app.get("/api/automation/status")
async def automation_status():
    if MODULES_LOADED and automation_engine and game_optimizer:
        status = game_optimizer.status()
        status.update({
            "profiles": len(automation_engine.list_profiles()),
            "rules": len(automation_engine.list_rules()),
        })
        return status
    return {
        "active": False,
        "active_processes": [],
        "active_games": [],
        "profiles": 0,
        "rules": 0,
        "monitor": "process",
    }


@app.post("/api/automation/rule")
async def automation_rule(request: Request):
    if not (MODULES_LOADED and automation_engine):
        return {"success": False, "error": "Module not loaded"}
    body = await request.json()
    try:
        rule = automation_engine.add_or_update_rule(body)
        return {"success": True, "rule": rule}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/system/snapshot")
async def api_system_snapshot():
    if MODULES_LOADED:
        return system_snapshot()
    return {"error": "Module not loaded"}


@app.get("/api/system/action-log")
async def api_system_action_log(limit: int = 50):
    limit = max(1, min(int(limit or 50), 200))
    path = _action_log_path()
    if not os.path.exists(path):
        return {"count": 0, "items": []}
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()[-limit:]
        items = []
        for line in lines:
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return {"count": len(items), "items": items}
    except OSError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/api/system/processes")
async def api_processes(limit: int = 120):
    if MODULES_LOADED:
        return {"processes": list_processes(limit)}
    return {"processes": []}


@app.post("/api/system/process/priority")
async def api_process_priority(request: Request):
    if not MODULES_LOADED:
        return {"success": False, "error": "Module not loaded"}
    body = await request.json()
    name = body.get("name", "")
    level = body.get("level", "below")
    return {"success": True, "changed": set_named_process_priority(name, level)}


@app.post("/api/system/process/kill")
async def api_process_kill(request: Request):
    if not MODULES_LOADED:
        return {"success": False, "error": "Module not loaded"}
    body = await request.json()
    name = body.get("name", "")
    return {"success": True, "killed": kill_named_process(name)}


@app.get("/api/system/services")
async def api_services():
    if MODULES_LOADED:
        return {"services": list_services()}
    return {"services": []}


@app.post("/api/system/service")
async def api_service(request: Request):
    if not MODULES_LOADED:
        return {"success": False, "error": "Module not loaded"}
    body = await request.json()
    return service_control(body.get("service", ""), body.get("action", "stop"))


@app.get("/api/system/power")
async def api_power():
    if MODULES_LOADED:
        return list_power_plans()
    return {"active": None, "plans": []}


@app.post("/api/system/power")
async def api_set_power(request: Request):
    if not MODULES_LOADED:
        return {"success": False, "error": "Module not loaded"}
    body = await request.json()
    return set_power_plan(body.get("scheme", "SCHEME_BALANCED"))


@app.get("/api/guardian/status")
async def api_guardian_status():
    if MODULES_LOADED and system_guardian:
        return system_guardian.status()
    return {"active": False, "error": "Module not loaded"}


@app.post("/api/guardian/apply")
async def api_guardian_apply():
    if MODULES_LOADED and system_guardian:
        return system_guardian.apply_now(reason="manual")
    return {"success": False, "error": "Module not loaded"}


@app.post("/api/guardian/policy")
async def api_guardian_policy(request: Request):
    if not (MODULES_LOADED and system_guardian):
        return {"success": False, "error": "Module not loaded"}
    body = await request.json()
    return system_guardian.apply_policy(body)


@app.get("/api/system/disk")
async def api_disk():
    if MODULES_LOADED:
        return disk_snapshot()
    return {"partitions": []}


@app.post("/api/system/autostart")
async def api_autostart(request: Request):
    if not MODULES_LOADED:
        return {"success": False, "error": "Module not loaded"}
    body = await request.json()
    return set_autostart(bool(body.get("enabled", True)), body.get("command", ""))


@app.get("/api/system/schedule")
async def api_schedule_status():
    if MODULES_LOADED and scheduled_actions:
        return scheduled_actions.status()
    return {"active": False, "pending": [], "history": []}


@app.post("/api/system/schedule")
async def api_schedule_action(request: Request):
    if not (MODULES_LOADED and scheduled_actions):
        return {"success": False, "error": "Module not loaded"}
    body = await request.json()
    try:
        task = scheduled_actions.schedule(
            action=body.get("action", ""),
            delay_sec=body.get("delay_sec", 0),
            run_at=body.get("run_at"),
            params=body.get("params") or {},
        )
        return {"success": True, "task": task}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/system/shell")
async def api_system_shell(request: Request):
    if not MODULES_LOADED:
        return {"success": False, "error": "Module not loaded"}
    body = await request.json()
    try:
        return run_shell_command(
            body.get("command", ""),
            shell=body.get("shell", "powershell"),
            timeout=int(body.get("timeout", 30)),
            allow_dangerous=bool(body.get("allow_dangerous", False)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/network/ping")
async def api_network_ping(host: str = "1.1.1.1"):
    if MODULES_LOADED:
        return network_ping(host)
    return {"success": False, "error": "Module not loaded"}


@app.get("/api/voice/status")
async def voice_status():
    if MODULES_LOADED and voice_engine:
        voices = voice_engine.list_voices()
        return {
            "available": voice_engine.available(),
            "recognition_available": voice_engine.recognition_available(),
            "turkish_available": any(v.get("turkish") for v in voices),
            "preferred_voice": voice_engine.preferred_voice_name(),
            "voices": voices,
        }
    return {"available": False, "recognition_available": False, "voices": []}


@app.post("/api/voice/speak")
async def voice_speak(request: Request):
    if not (MODULES_LOADED and voice_engine and voice_engine.available()):
        return JSONResponse({"success": False, "error": "Local voice engine not available"}, status_code=503)
    body = await request.json()
    text = body.get("text", "")
    voice_name = body.get("voice", "")
    rate = body.get("rate", -1)
    try:
        path = voice_engine.synthesize(text, voice_name=voice_name, rate=rate)
        return FileResponse(str(path), media_type="audio/wav")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        return JSONResponse({"success": False, "error": str(e)}, status_code=422)
    except Exception as e:
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@app.post("/api/voice/listen")
async def voice_listen(request: Request):
    if not (MODULES_LOADED and voice_engine and voice_engine.recognition_available()):
        return JSONResponse({"success": False, "text": "", "error": "Local microphone recognition not available"}, status_code=503)
    body = await request.json()
    timeout = body.get("timeout", 8)
    try:
        return await asyncio.to_thread(voice_engine.listen_once, timeout)
    except Exception as e:
        return JSONResponse({"success": False, "text": "", "error": str(e)}, status_code=500)


def _stt_or_503():
    if not (STT_LOADED and stt_service):
        raise HTTPException(status_code=503, detail="STT service not available")
    return stt_service


@app.get("/api/stt/overview")
async def stt_overview():
    return _stt_or_503().overview()


@app.get("/api/stt/hardware")
async def stt_hardware():
    return _stt_or_503().hardware.detect().to_dict()


@app.get("/api/stt/recommendation")
async def stt_recommendation(mode: str = "balanced"):
    service = _stt_or_503()
    hardware = service.hardware.detect()
    return service.recommendations.recommend(hardware, mode)


@app.get("/api/stt/catalog")
async def stt_catalog(mode: str = "balanced"):
    service = _stt_or_503()
    return {"models": service.recommendations.catalog(service.hardware.detect(), mode)}


@app.get("/api/stt/models")
async def stt_models():
    return {"models": _stt_or_503().models.list_models()}


@app.delete("/api/stt/models/{model_id}")
async def stt_model_delete(model_id: str):
    return _stt_or_503().models.delete_model(model_id)


@app.post("/api/stt/models/download")
async def stt_model_download(request: Request):
    body = await request.json()
    model_id = str(body.get("model_id") or "").strip()
    if not model_id:
        engine = str(body.get("engine") or "").strip()
        size = str(body.get("size") or "").strip()
        model_id = f"{engine}:{size}"
    try:
        return {"success": True, "job": _stt_or_503().models.create_job(model_id)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/stt/downloads")
async def stt_downloads():
    return {"jobs": _stt_or_503().models.list_jobs()}


@app.get("/api/stt/downloads/{job_id}")
async def stt_download(job_id: str):
    return _stt_or_503().models.get_job(job_id)


@app.post("/api/stt/downloads/{job_id}/pause")
async def stt_download_pause(job_id: str):
    return {"success": True, "job": _stt_or_503().models.pause(job_id)}


@app.post("/api/stt/downloads/{job_id}/resume")
async def stt_download_resume(job_id: str):
    return {"success": True, "job": _stt_or_503().models.resume(job_id)}


@app.post("/api/stt/downloads/{job_id}/cancel")
async def stt_download_cancel(job_id: str):
    return {"success": True, "job": _stt_or_503().models.cancel(job_id)}


@app.get("/api/stt/settings")
async def stt_settings_get():
    return _stt_or_503().settings.load().to_dict()


@app.post("/api/stt/settings")
async def stt_settings_update(request: Request):
    body = await request.json()
    return {"success": True, "settings": _stt_or_503().settings.save(body).to_dict()}


@app.post("/api/stt/recommendation/apply")
async def stt_recommendation_apply(request: Request):
    body = await request.json()
    service = _stt_or_503()
    current = service.settings.load()
    mode = str(body.get("mode") or current.transcription_mode)
    rec = service.recommendations.recommend(service.hardware.detect(), mode)
    settings = service.settings.save(
        {
            "selected_model": rec["model_id"],
            "preferred_engine": rec["engine"],
            "compute_device": rec["device"],
            "transcription_mode": rec["performance_mode"],
        }
    )
    return {"success": True, "settings": settings.to_dict(), "recommendation": rec}


@app.post("/api/stt/runtime/load")
async def stt_runtime_load():
    service = _stt_or_503()
    return {"success": True, "runtime": service.runtime.load(service.settings.load())}


@app.post("/api/stt/runtime/unload")
async def stt_runtime_unload():
    return {"success": True, "runtime": _stt_or_503().runtime.unload()}


@app.get("/api/stt/runtime/status")
async def stt_runtime_status():
    return _stt_or_503().runtime.status()


@app.post("/api/stt/realtime/start")
async def stt_realtime_start():
    service = _stt_or_503()
    return service.realtime.start(service.settings.load())


@app.post("/api/stt/realtime/stop")
async def stt_realtime_stop():
    return _stt_or_503().realtime.stop()


@app.get("/api/stt/realtime/status")
async def stt_realtime_status():
    return _stt_or_503().realtime.status.to_dict()


# Firewall Routes
@app.post("/api/firewall/block")
async def firewall_block(request: Request):
    body = await request.json()
    ip = body.get("ip", "")
    if not ip:
        raise HTTPException(status_code=400, detail="IP address required")
    if MODULES_LOADED and dpi_firewall:
        try:
            ok = dpi_firewall.block_ip(ip)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid IP address")
        return {"success": ok, "blocked_ip": ip}
    return {"success": False, "error": "Module not loaded"}


@app.post("/api/firewall/unblock")
async def firewall_unblock(request: Request):
    body = await request.json()
    ip = body.get("ip", "")
    if not ip:
        raise HTTPException(status_code=400, detail="IP address required")
    if MODULES_LOADED and dpi_firewall:
        try:
            ok = dpi_firewall.unblock_ip(ip)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid IP address")
        return {"success": ok, "unblocked_ip": ip}
    return {"success": False, "error": "Module not loaded"}


@app.get("/api/firewall/connections")
async def firewall_connections():
    if MODULES_LOADED and dpi_firewall:
        return {"connections": dpi_firewall.get_active_connections()}
    try:
        conns = psutil.net_connections(kind='inet')
        return {"connections": [
            {"local": f"{c.laddr.ip}:{c.laddr.port}" if c.laddr else "",
             "remote": f"{c.raddr.ip}:{c.raddr.port}" if c.raddr else "",
             "status": c.status, "pid": c.pid}
            for c in conns[:30]
        ]}
    except Exception:
        return {"connections": []}


# ─── WebSocket Telemetry Stream ────────────────────────────────────────────────

@app.websocket("/ws/telemetry")
async def ws_telemetry(websocket: WebSocket):
    await websocket.accept()
    connected_clients.append(websocket)
    print(f"[JARWIS-LINK] WebSocket client connected ({len(connected_clients)} total)")
    try:
        while True:
            telemetry = get_system_telemetry()
            # Also add firewall connections
            if MODULES_LOADED and dpi_firewall:
                telemetry["connections"] = dpi_firewall.get_active_connections()[:15]
            await websocket.send_text(json.dumps(telemetry))
            await asyncio.sleep(3)
    except WebSocketDisconnect:
        if websocket in connected_clients:
            connected_clients.remove(websocket)
        print(f"[JARWIS-LINK] WebSocket client disconnected ({len(connected_clients)} total)")
    except Exception as e:
        print(f"[JARWIS-LINK] WebSocket error: {e}")
        if websocket in connected_clients:
            connected_clients.remove(websocket)


@app.websocket("/ws/stt/realtime")
async def ws_stt_realtime(websocket: WebSocket):
    await websocket.accept()
    if not (STT_LOADED and stt_service):
        await websocket.send_json({"type": "error", "error": "STT service not available"})
        await websocket.close()
        return
    queue = stt_service.realtime.add_client()
    try:
        while True:
            receive_task = asyncio.create_task(websocket.receive_json())
            send_task = asyncio.create_task(queue.get())
            done, pending = await asyncio.wait({receive_task, send_task}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            if receive_task in done:
                message = receive_task.result()
                command = str(message.get("command") or "").strip().lower()
                if command == "start":
                    result = stt_service.realtime.start(stt_service.settings.load())
                    await websocket.send_json({"type": "command_result", "command": command, "result": result})
                elif command == "stop":
                    result = stt_service.realtime.stop()
                    await websocket.send_json({"type": "command_result", "command": command, "result": result})
                elif command == "status":
                    await websocket.send_json({"type": "status", "status": stt_service.realtime.status.to_dict()})
            if send_task in done:
                await websocket.send_json(send_task.result())
    except WebSocketDisconnect:
        pass
    finally:
        stt_service.realtime.remove_client(queue)


# ─── Single server entry (main.py thread + CLI) ───────────────────────────────
def _ensure_stdio():
    devnull = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = devnull
    if sys.stdout is None:
        sys.stdout = devnull


def _debug_log(hypothesis_id, location, message, data=None):
    # #region agent log
    try:
        log_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
        payload = {
            "sessionId": "2a695b",
            "hypothesisId": hypothesis_id,
            "location": location,
            "message": message,
            "data": data or {},
            "timestamp": int(time.time() * 1000),
            "runId": "run1",
        }
        for path in (
            os.path.join(log_dir, "debug-2a695b.log"),
            os.path.normpath(os.path.join(log_dir, "..", "..", "debug-2a695b.log")),
        ):
            try:
                with open(path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(payload, ensure_ascii=False) + "\n")
                    break
            except OSError:
                continue
    except Exception:
        pass
    # #endregion


def run_server(host: str = LINK_HOST, port: int = LINK_PORT) -> None:
    """Tek sunucu başlatıcı — exe, thread ve CLI aynı yolu kullanır."""
    global LINK_HOST, LINK_PORT, RUNTIME_HOST, RUNTIME_PORT
    LINK_HOST = host
    LINK_PORT = port
    RUNTIME_HOST = host
    RUNTIME_PORT = port
    _debug_log("H2", "main_link.py:run_server", "enter", {"host": host, "port": port, "frozen": getattr(sys, "frozen", False)})
    if getattr(sys, "frozen", False):
        _ensure_stdio()
    try:
        uvicorn.run(app, host=host, port=port, log_level="error", log_config=None)
    except Exception as e:
        _debug_log("H2", "main_link.py:run_server", "uvicorn_exit", {"error": str(e)})
        raise


if __name__ == "__main__":
    run_server()

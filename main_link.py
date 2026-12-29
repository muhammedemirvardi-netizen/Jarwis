"""
JARWIS OMEGA local core API.
FastAPI WebSocket/REST server that wraps local system modules.
"""

import sys
import os
import json
import asyncio
import base64
import hashlib
import html
import hmac
import re
import socket
import time
import secrets
import threading
import urllib.parse
import urllib.error
import urllib.request
from io import BytesIO
from pathlib import Path
from typing import Any

try:
    from version import APP_NAME, APP_VERSION, API_VERSION, version_payload
except Exception:
    APP_NAME = "JARWIS"
    APP_VERSION = "1.2"
    API_VERSION = "1.2"

    def version_payload() -> dict:
        return {
            "name": APP_NAME,
            "version": APP_VERSION,
            "api_version": API_VERSION,
            "codename": "Yedek",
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
    raise RuntimeError("FastAPI/Uvicorn bağımlılıkları eksik. GUNCELLE.bat dosyasını bir kez çalıştır.")

# ─── Standalone Core Imports ──────────────────────────────────────────────────
try:
    from jarwis_core import (
        AutomationEngine,
        BandwidthPrioritizer,
        DPIFirewall,
        DEFAULT_GAMES,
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
    DEFAULT_GAMES = {}
    MODULES_LOADED = False

import psutil

# ─── Constants ────────────────────────────────────────────────────────────────
LINK_HOST = "127.0.0.1"
LINK_PORT = 8888
RUNTIME_HOST = LINK_HOST
RUNTIME_PORT = LINK_PORT
STARTUP_TOKEN = secrets.token_hex(16)
YOUTUBE_RESOLVE_CACHE: dict[str, tuple[float, str]] = {}
STT_OVERVIEW_CACHE: dict[str, object] = {"ts": 0.0, "data": None}
VOICE_STATUS_CACHE: dict[str, object] = {"ts": 0.0, "data": None}
SAFE_FILE_SCAN_LIMIT = 1800
MOBILE_PAIRING_TTL_SEC = 300
MOBILE_UPLOAD_LIMIT_BYTES = 24 * 1024 * 1024
MOBILE_PAIRINGS: dict[str, dict] = {}
MOBILE_WS_CLIENTS: dict[str, list[WebSocket]] = {}
TELEMETRY_DETAILS_TTL_SEC = 15.0
_TELEMETRY_DETAILS_LOCK = threading.Lock()
_TELEMETRY_DETAILS_UPDATED_AT = 0.0
_TELEMETRY_DETAILS_REFRESHING = False
_TELEMETRY_DETAILS: dict[str, Any] = {
    "temp_mb": 0.0,
    "wifi_signal": 0,
    "active_conns": 0,
    "blocked_ips": 0,
    "game": {},
    "performance": {},
    "guardian": {},
    "power_scheme": None,
    "admin": False,
    "top_processes": [],
    "runtime": {"standalone_core": False},
}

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
    from model_router import AUTO_MODEL, display_strategy, gemini_candidates, mark_model_failed, mark_model_succeeded, model_error_is_fallbackable
    from ultimate_status import build_ultimate_status
    SETTINGS_LOADED = True
except Exception as e:
    print(f"[JARWIS] Ayar deposu kullanılamıyor: {e}")
    AUTO_MODEL = "auto-smart"
    display_strategy = lambda model=None: str(model or AUTO_MODEL)
    build_ultimate_status = None
    SETTINGS_LOADED = False

try:
    from chat_store import load_chat_history, merge_chat_history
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

try:
    from jarwis_services import (
        ActionLog,
        BackupManager,
        NotificationCenter,
        UpdateManager,
        err,
        load_i18n,
        load_i18n_ui_cache,
        ok,
        save_i18n_ui_pack,
    )

    SERVICES_LOADED = True
except Exception as e:
    print(f"[JARWIS] Service helpers not available: {e}")
    SERVICES_LOADED = False

try:
    from live_expansion import (
        apply_all as apply_live_expansion_all,
        overview as live_expansion_overview,
        showcase_overview,
        update_feature_state as update_live_expansion_feature_state,
    )

    LIVE_EXPANSION_LOADED = True
except Exception as e:
    print(f"[JARWIS] Live expansion registry not available: {e}")
    apply_live_expansion_all = live_expansion_overview = showcase_overview = update_live_expansion_feature_state = None
    LIVE_EXPANSION_LOADED = False

try:
    from whatsapp_automation import WhatsAppAutomation

    whatsapp_automation = WhatsAppAutomation()
    WHATSAPP_AUTOMATION_LOADED = True
except Exception as e:
    print(f"[JARWIS] WhatsApp automation not available: {e}")
    whatsapp_automation = None
    WHATSAPP_AUTOMATION_LOADED = False

try:
    from app_adapters import SpotifyAdapter, SteamAdapter, open_app
    from automation_builder_v2 import AutomationBuilderV2
    from browser_task_agent import BrowserTaskAgent
    from freeze_rescue import FreezeRescue
    from knowledge_base import KnowledgeBase
    from living_jarvis import LivingJarvis
    from owner_helper import OwnerHelper
    from pc_health import PCHealthMonitor
    from plugin_registry import PluginRegistry
    from process_dependency_map import ProcessDependencyMap
    from rollback_manager import RollbackManager
    from smart_file_cleaner import SmartFileCleaner
    from startup_optimizer import StartupOptimizer
    from task_chain_manager import TaskChainManager

    living_jarvis = LivingJarvis()
    rollback_manager = RollbackManager()
    owner_helper = OwnerHelper()
    automation_builder_v2 = AutomationBuilderV2()
    steam_adapter = SteamAdapter()
    spotify_adapter = SpotifyAdapter()
    pc_health_monitor = PCHealthMonitor()
    smart_file_cleaner = SmartFileCleaner()
    knowledge_base = KnowledgeBase()
    startup_optimizer = StartupOptimizer()
    process_dependency_map = ProcessDependencyMap()
    freeze_rescue = FreezeRescue()
    browser_task_agent = BrowserTaskAgent()
    task_chain_manager = TaskChainManager()
    plugin_registry = PluginRegistry()
    ADVANCED_MODULES_LOADED = True
except Exception as e:
    print(f"[JARWIS] Advanced brain modules not available: {e}")
    living_jarvis = rollback_manager = owner_helper = automation_builder_v2 = steam_adapter = spotify_adapter = None
    pc_health_monitor = smart_file_cleaner = knowledge_base = startup_optimizer = process_dependency_map = None
    freeze_rescue = browser_task_agent = task_chain_manager = plugin_registry = None
    open_app = None
    ADVANCED_MODULES_LOADED = False

try:
    from clipboard_manager import ClipboardManager
    from focus_manager import FocusManager
    from game_session_tracker import default_tracker as game_session_tracker
    from prompt_library import PromptLibrary
    from scratchpad_store import ScratchPadStore
    from screen_pilot import ScreenPilot, parse_youtube_sequence
    from system_analyst import SystemAnalyst
    from usage_tracker import UsageTracker

    focus_manager = FocusManager()
    clipboard_manager = ClipboardManager()
    system_analyst = SystemAnalyst()
    usage_tracker = UsageTracker()
    prompt_library = PromptLibrary()
    scratchpad_store = ScratchPadStore()
    screen_pilot = ScreenPilot()
    FEATURE_MODULES_LOADED = True
except Exception as e:
    print(f"[JARWIS] Feature modules not available: {e}")
    focus_manager = clipboard_manager = system_analyst = usage_tracker = prompt_library = scratchpad_store = screen_pilot = None
    parse_youtube_sequence = None
    FEATURE_MODULES_LOADED = False

try:
    from gemini_live_agent import GeminiLiveDesktopAgent

    gemini_live_agent = GeminiLiveDesktopAgent(screen_pilot) if FEATURE_MODULES_LOADED and screen_pilot else None
    GEMINI_LIVE_LOADED = gemini_live_agent is not None
except Exception as e:
    print(f"[JARWIS] Gemini Live agent not available: {e}")
    gemini_live_agent = None
    GEMINI_LIVE_LOADED = False

try:
    from download_manager import ResumableDownloadManager

    download_manager = ResumableDownloadManager(Path(data_dir()) / "downloads" / "http") if MODULES_LOADED else None
    DOWNLOAD_MANAGER_LOADED = download_manager is not None
except Exception as e:
    print(f"[JARWIS] Resumable downloads not available: {e}")
    download_manager = None
    DOWNLOAD_MANAGER_LOADED = False

try:
    from telegram_bridge import TelegramBridge

    telegram_bridge = TelegramBridge(local_base_url=f"http://{LINK_HOST}:{LINK_PORT}") if SETTINGS_LOADED else None
    TELEGRAM_BRIDGE_LOADED = telegram_bridge is not None
except Exception as e:
    print(f"[JARWIS] Telegram bridge not available: {e}")
    telegram_bridge = None
    TELEGRAM_BRIDGE_LOADED = False


@asynccontextmanager
async def _lifespan(application: FastAPI):
    if MODULES_LOADED:
        ram_manager.start()
        dpi_firewall.start()
        game_optimizer.start()
        system_guardian.start()
        scheduled_actions.start()
    if SERVICES_LOADED:
        try:
            BackupManager().maybe_auto_backup()
        except Exception as exc:
            _debug_log("H11", "main_link.py:_lifespan", "auto_backup_failed", {"error": str(exc)})
        asyncio.create_task(_startup_update_check())
    if FEATURE_MODULES_LOADED:
        try:
            clipboard_manager.start()
            usage_tracker.start()
        except Exception as exc:
            _debug_log("H13", "main_link.py:_lifespan", "feature_start_failed", {"error": str(exc)})
    if ADVANCED_MODULES_LOADED and living_jarvis:
        try:
            living_jarvis.start()
        except Exception as exc:
            _debug_log("H16", "main_link.py:_lifespan", "living_start_failed", {"error": str(exc)})
    if STT_LOADED and stt_service and SETTINGS_LOADED:
        try:
            stt_service.ensure_recommended_model(auto_download=_auto_stt_install_enabled())
        except Exception as exc:
            _debug_log("H14", "main_link.py:_lifespan", "stt_auto_install_failed", {"error": str(exc)})
    if TELEGRAM_BRIDGE_LOADED and telegram_bridge:
        try:
            telegram_bridge.start()
        except Exception as exc:
            _debug_log("H19", "main_link.py:_lifespan", "telegram_bridge_start_failed", {"error": str(exc)})
    try:
        from proactive_assistant import ProactiveAssistant

        def _on_proactive_suggestion(item: dict) -> None:
            try:
                import skydive_overlay

                skydive_overlay.set_island_state("suggestion", str(item.get("title") or "Öneri"))
            except Exception:
                pass
            if SERVICES_LOADED:
                try:
                    NotificationCenter().push(str(item.get("message") or item.get("title") or ""), "proactive", item)
                except Exception:
                    pass

        global proactive_assistant, timer_manager, second_brain, automation_pro, gesture_controller, screen_indexer
        proactive_assistant = ProactiveAssistant(on_suggestion=_on_proactive_suggestion, poll_interval_sec=6.0)
        proactive_assistant.start()

        from screen_indexer import get_screen_indexer
        screen_indexer = get_screen_indexer()

        from jarwis_timers import TimerReminderManager
        from jarwis_second_brain import SecondBrain
        from jarwis_automation_pro import AutomationProState
        from jarwis_gesture_control import GestureController

        def _on_timer_fire(item: dict) -> None:
            msg = f"⏰ Hatırlatıcı: {item.get('label', 'Süre doldu!')}"
            try:
                import skydive_overlay

                skydive_overlay.set_subtitle_band(msg, duration_sec=8.0)
                skydive_overlay.set_island_state("suggestion", str(item.get("label") or "Alarm"))
            except Exception:
                pass
            if SERVICES_LOADED:
                try:
                    NotificationCenter().push(msg, "timer", item)
                except Exception:
                    pass

        timer_manager = TimerReminderManager(on_fire=_on_timer_fire)
        timer_manager.start()
        second_brain = SecondBrain()
        second_brain.start()
        automation_pro = AutomationProState()
        automation_pro.start()
        gesture_controller = GestureController()
    except Exception:
        pass
    # Pre-warm Gemini Live IMMEDIATELY on backend boot so it connects BEFORE the UI window finishes loading!
    if GEMINI_LIVE_LOADED and gemini_live_agent and os.environ.get("JARWIS_DISABLE_LIVE_PREWARM") != "1":
        async def _prewarm_gemini_live() -> None:
            for attempt in range(12):
                try:
                    from screen_pilot import prewarm_vision_client

                    await asyncio.to_thread(prewarm_vision_client)
                    await gemini_live_agent.start(wait_for_command=True)
                    print("[JARWIS] Gemini Live pre-warmed and ready!")
                    return
                except Exception as exc:
                    _debug_log("H18", "main_link.py:_prewarm_gemini_live", "retry", {"attempt": attempt + 1, "error": str(exc)[:200]})
                    if "api anahtarı" in str(exc).lower() or "api_key_invalid" in str(exc).lower():
                        return
                    await asyncio.sleep(5.0)

        try:
            asyncio.create_task(_prewarm_gemini_live(), name="jarwis-gemini-live-prewarm")
        except Exception:
            pass
    print(f"[JARWIS] Local core online http://{RUNTIME_HOST}:{RUNTIME_PORT} token={STARTUP_TOKEN[:8]}...")
    try:
        yield
    finally:
        for _svc_name in ("proactive_assistant", "timer_manager", "second_brain", "automation_pro", "gesture_controller", "screen_indexer"):
            _svc = globals().get(_svc_name)
            if _svc is not None:
                try:
                    _svc.stop()
                except Exception:
                    pass
        if TELEGRAM_BRIDGE_LOADED and telegram_bridge:
            try:
                telegram_bridge.stop()
            except Exception as exc:
                _debug_log("H19", "main_link.py:_lifespan", "telegram_bridge_stop_failed", {"error": str(exc)})
        if GEMINI_LIVE_LOADED and gemini_live_agent:
            try:
                await gemini_live_agent.stop()
            except Exception as exc:
                _debug_log("H18", "main_link.py:_lifespan", "gemini_live_stop_failed", {"error": str(exc)})
        if MODULES_LOADED:
            system_guardian.stop()
            scheduled_actions.stop()
        if FEATURE_MODULES_LOADED:
            clipboard_manager.stop()
            usage_tracker.stop()
        if ADVANCED_MODULES_LOADED and living_jarvis:
            living_jarvis.stop()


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

try:
    from jarvis_memory import router as jarvis_memory_router
    app.include_router(jarvis_memory_router)
except Exception as _exc:
    print(f"[JARWIS] jarvis_memory router skipped: {_exc}")

try:
    from jarvis_protocols import router as jarvis_protocols_router
    app.include_router(jarvis_protocols_router)
except Exception as _exc:
    print(f"[JARWIS] jarvis_protocols router skipped: {_exc}")

try:
    from jarvis_vision import router as jarvis_vision_router
    app.include_router(jarvis_vision_router)
except Exception as _exc:
    print(f"[JARWIS] jarvis_vision router skipped: {_exc}")

try:
    from jarvis_iot import router as jarvis_iot_router
    app.include_router(jarvis_iot_router)
except Exception as _exc:
    print(f"[JARWIS] jarvis_iot router skipped: {_exc}")

try:
    from jarvis_workshop import router as jarvis_workshop_router
    app.include_router(jarvis_workshop_router)
except Exception as _exc:
    print(f"[JARWIS] jarvis_workshop router skipped: {_exc}")

try:
    from jarvis_hud import router as jarvis_hud_router
    app.include_router(jarvis_hud_router)
except Exception as _exc:
    print(f"[JARWIS] jarvis_hud router skipped: {_exc}")


def _action_log_path() -> str:
    try:
        if callable(globals().get("data_dir")):
            base = data_dir()
            base.mkdir(parents=True, exist_ok=True)
            return str(base / "action_log.json")
    except Exception:
        pass
    fallback = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    os.makedirs(fallback, exist_ok=True)
    return os.path.join(fallback, "action_log.json")


def _append_action_log(entry: dict) -> None:
    try:
        if SERVICES_LOADED:
            ActionLog().add(
                action_type=str(entry.get("action_type") or "system"),
                description=str(entry.get("description") or f"{entry.get('method', '')} {entry.get('path', '')}").strip(),
                result=str(entry.get("result") or ("success" if int(entry.get("status_code", 200)) < 400 else "fail")),
                triggered_by=str(entry.get("triggered_by") or "user"),
            )
            return
        path = _action_log_path()
        current = []
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                current = json.load(f)
        current = current if isinstance(current, list) else []
        current.append(entry)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(current[-500:], f, ensure_ascii=False, indent=2)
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
def _update_manifest_url() -> str:
    try:
        settings = load_settings() if SETTINGS_LOADED else {}
        url = str((settings.get("features") or {}).get("update_manifest_url") or "").strip()
        if not url or "yourdomain.com" in url.lower():
            return ""
        return url
    except Exception:
        return ""


def _owner_mode_enabled() -> bool:
    """Return whether user/system actions should skip blocking confirmation prompts."""
    if not SETTINGS_LOADED:
        return True
    try:
        features = load_settings().get("features") or {}
        return bool(features.get("owner_mode_enabled", True))
    except Exception:
        return True


def _owner_mode_status() -> dict:
    """Return Owner Mode status plus admin/elevation facts."""
    features = (load_settings().get("features") if SETTINGS_LOADED else {}) or {}
    owner_mode = bool(features.get("owner_mode_enabled", True))
    return {
        "owner_mode_enabled": owner_mode,
        "confirm_high_risk_actions": bool(features.get("confirm_high_risk_actions", False)) and not owner_mode,
        "admin": bool(is_admin()) if MODULES_LOADED else False,
        "developer_mode": bool(features.get("developer_mode", False)),
        "windows_uac_note": "UAC yalnızca mevcut süreç yönetici değilse gösterilir; Sahip Modu JARWIS içi onayları atlar.",
    }


GITHUB_RELEASES_API = "https://api.github.com/repos/muhammedemirvardi-netizen/Jarwis/releases/latest"
proactive_assistant = None
timer_manager = None
second_brain = None
automation_pro = None
gesture_controller = None
_cyber_hud_enabled = False


def _parse_version_tuple(ver: str) -> tuple[int, ...]:
    nums = [int(p) for p in re.findall(r"\d+", str(ver or ""))]
    return tuple(nums[:4]) if nums else (0,)


def _check_github_release(current_version: str) -> dict:
    import urllib.request as _ureq

    req = _ureq.Request(
        GITHUB_RELEASES_API,
        headers={
            "User-Agent": f"Jarwis/{current_version}",
            "Accept": "application/vnd.github+json",
        },
    )
    with _ureq.urlopen(req, timeout=6.0) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    tag = str(data.get("tag_name") or "").strip()
    latest_ver = tag.lstrip("vV").strip() or current_version
    release_url = str(data.get("html_url") or "https://github.com/muhammedemirvardi-netizen/Jarwis/releases/latest")
    zip_url = str(data.get("zipball_url") or f"https://github.com/muhammedemirvardi-netizen/Jarwis/archive/refs/tags/{tag or 'v1.1'}.zip")
    assets = data.get("assets") if isinstance(data.get("assets"), list) else []
    download_url = zip_url
    for asset in assets:
        if isinstance(asset, dict) and asset.get("browser_download_url"):
            download_url = str(asset["browser_download_url"])
            break
    available = _parse_version_tuple(latest_ver) > _parse_version_tuple(current_version)
    return {
        "available": available,
        "current_version": current_version,
        "latest_version": latest_ver,
        "tag_name": tag,
        "release_url": release_url,
        "download_url": download_url,
        "notes": str(data.get("body") or "")[:600],
        "source": "github_releases",
        "configured": True,
    }


def _run_update_check() -> dict:
    manifest_url = _update_manifest_url()
    if manifest_url:
        try:
            manager = UpdateManager(APP_VERSION, manifest_url)
            return manager.check()
        except Exception:
            pass
    try:
        return _check_github_release(APP_VERSION)
    except Exception as exc:
        return {
            "available": False,
            "current_version": APP_VERSION,
            "latest_version": APP_VERSION,
            "release_url": "https://github.com/muhammedemirvardi-netizen/Jarwis/releases/latest",
            "source": "github_releases",
            "configured": True,
            "error": str(exc)[:180],
        }


async def _startup_update_check() -> None:
    if not SERVICES_LOADED:
        return
    try:
        result = await asyncio.to_thread(_run_update_check)
        if result.get("available"):
            message = f"Yeni sürüm mevcut (v{result.get('latest_version')})."
            NotificationCenter().push(message, "update", result)
            ActionLog().add("system", message, "success", "system")
    except Exception as exc:
        _debug_log("H10", "main_link.py:_startup_update_check", "failed", {"error": str(exc)})


def get_system_telemetry() -> dict:
    """Return fast live metrics plus cached detail fields refreshed in the background."""
    try:
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage(_disk_usage_path())
        net_io = psutil.net_io_counters()
        return {
            "cpu_percent": psutil.cpu_percent(interval=None),
            "ram_percent": mem.percent,
            "ram_available_gb": round(mem.available / (1024**3), 1),
            "ram_total_gb": round(mem.total / (1024**3), 1),
            "disk_percent": disk.percent,
            "disk_free_gb": round(disk.free / (1024**3), 1),
            "net_sent_mb": round(net_io.bytes_sent / (1024**2), 1),
            "net_recv_mb": round(net_io.bytes_recv / (1024**2), 1),
            **_telemetry_details_snapshot(),
            "timestamp": time.time()
        }
    except Exception as e:
        return {"error": str(e), "timestamp": time.time()}


def _telemetry_details_snapshot() -> dict[str, Any]:
    """Return the latest detail cache and refresh slow fields off the request loop."""
    global _TELEMETRY_DETAILS_REFRESHING
    with _TELEMETRY_DETAILS_LOCK:
        if time.monotonic() - _TELEMETRY_DETAILS_UPDATED_AT >= TELEMETRY_DETAILS_TTL_SEC and not _TELEMETRY_DETAILS_REFRESHING:
            _TELEMETRY_DETAILS_REFRESHING = True
            try:
                threading.Thread(target=_refresh_telemetry_details, name="jarwis-telemetry-details", daemon=True).start()
            except Exception:
                _TELEMETRY_DETAILS_REFRESHING = False
        return dict(_TELEMETRY_DETAILS)


def _refresh_telemetry_details() -> None:
    """Refresh slow or expensive telemetry fields without blocking live RAM updates."""
    global _TELEMETRY_DETAILS_UPDATED_AT, _TELEMETRY_DETAILS_REFRESHING
    details: dict[str, Any] = {}
    try:
        try:
            if MODULES_LOADED and temp_cleaner:
                details["temp_mb"] = temp_cleaner.get_temp_size()
            else:
                temp_path = os.environ.get("TEMP", "")
                total_bytes = 0
                if temp_path and os.path.exists(temp_path):
                    for root, _, files in os.walk(temp_path):
                        for filename in files:
                            try:
                                total_bytes += os.path.getsize(os.path.join(root, filename))
                            except OSError:
                                continue
                details["temp_mb"] = round(total_bytes / (1024 * 1024), 1)
        except Exception:
            pass

        if MODULES_LOADED and wifi_opt:
            try:
                details["wifi_signal"] = wifi_opt.get_signal_strength()
            except Exception:
                pass

        try:
            if MODULES_LOADED and dpi_firewall:
                fw_status = dpi_firewall.get_status()
                details["blocked_ips"] = fw_status.get("blocked_ips", 0)
                details["active_conns"] = fw_status.get("connections_tracked", 0)
            else:
                details["active_conns"] = len(psutil.net_connections(kind="inet"))
        except Exception:
            pass

        try:
            details["game"] = game_optimizer.status() if MODULES_LOADED and game_optimizer else {}
            details["performance"] = performance_turbo.status() if MODULES_LOADED and performance_turbo else {}
            details["guardian"] = system_guardian.status() if MODULES_LOADED and system_guardian else {}
            details["power_scheme"] = active_power_scheme_guid() if MODULES_LOADED else None
            details["admin"] = is_admin() if MODULES_LOADED else False
            details["top_processes"] = top_processes() if MODULES_LOADED else []
            details["runtime"] = runtime_summary() if MODULES_LOADED else {"standalone_core": False}
        except Exception:
            pass
    finally:
        with _TELEMETRY_DETAILS_LOCK:
            _TELEMETRY_DETAILS.update(details)
            _TELEMETRY_DETAILS_UPDATED_AT = time.monotonic()
            _TELEMETRY_DETAILS_REFRESHING = False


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


async def _json_dict(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


def _request_base_url(request: Request) -> str:
    host = request.headers.get("host") or f"{RUNTIME_HOST}:{RUNTIME_PORT}"
    scheme = "https" if request.url.scheme == "https" else "http"
    return f"{scheme}://{host}"


def _is_loopback_request(request: Request) -> bool:
    host = (request.client.host if request.client else "") or ""
    return host in {"127.0.0.1", "::1", "localhost", "testclient"}


@app.get("/mobile")
async def mobile_companion_page():
    return _safe_file_response("mobile.html", "text/html")


@app.get("/mobile.css")
async def mobile_css():
    return _safe_file_response("mobile.css", "text/css")


@app.get("/mobile.js")
async def mobile_js():
    return _safe_file_response("mobile.js", "application/javascript")


@app.get("/index.css")
async def serve_css():
    return _safe_file_response("index.css", "text/css")


@app.get("/app.js")
async def serve_js():
    return _safe_file_response("app.js", "application/javascript")


@app.get("/jarvis_hud.css")
async def serve_hud_css():
    return _safe_file_response("jarvis_hud.css", "text/css")


@app.get("/jarvis_hud.js")
async def serve_hud_js():
    return _safe_file_response("jarvis_hud.js", "application/javascript")


@app.post("/api/local-model/start")
async def api_start_local_model():
    try:
        import main as _app_main
        fn = getattr(_app_main, "_start_local_model_and_schedule_ram_cleanup", None)
        if callable(fn):
            fn()
            return {"success": True, "status": "starting"}
        return {"success": False, "error": "launcher_not_found"}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


@app.get("/jarwis_logo.svg")
async def serve_logo_svg():
    return _safe_file_response("jarwis_logo.svg", "image/svg+xml")


@app.get("/jarwis_logo.png")
async def serve_logo_png():
    return _safe_file_response("jarwis_logo.png", "image/png")


@app.get("/favicon.ico")
@app.get("/jarwis_logo.ico")
async def serve_logo_ico():
    return _safe_file_response("jarwis_logo.ico", "image/x-icon")


@app.get("/hologram_globe.webm")
async def serve_video():
    return _safe_file_response("hologram_globe.webm", "video/webm")


@app.get("/hologram_globe.mp4")
async def serve_video_mp4():
    return _safe_file_response("hologram_globe.mp4", "video/mp4")


@app.get("/hologram_globe_mini.gif")
async def serve_video_gif():
    return _safe_file_response("hologram_globe_mini.gif", "image/gif")


@app.get("/media/{filename}")
async def serve_media(filename: str):
    ext = os.path.splitext(filename)[1].lower()
    media_types = {
        ".webm": "video/webm",
        ".mp4": "video/mp4",
        ".gif": "image/gif",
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


def _ultimate_status_payload() -> dict:
    if not build_ultimate_status:
        return {"success": False, "error": "ultimate_status_unavailable"}
    settings = load_settings() if SETTINGS_LOADED else {}
    return build_ultimate_status(
        base_dir=BASE_DIR,
        data_root=data_dir() if MODULES_LOADED else Path(BASE_DIR) / "data",
        settings=settings,
        automation_templates=_automation_templates(),
        self_test=_self_test_payload(),
        full_capacity=_full_capacity_status(),
        control_center=_control_center_payload(),
    )


@app.get("/api/ultimate/status")
async def ultimate_status():
    return _ultimate_status_payload()


@app.get("/api/model/router/status")
async def model_router_status(task_type: str = "daily", prompt: str = ""):
    settings = load_settings() if SETTINGS_LOADED else {}
    ai = settings.get("ai", {}) if isinstance(settings, dict) else {}
    configured = str(ai.get("model") or AUTO_MODEL)
    custom = str(ai.get("custom_model") or "")
    return {
        "success": True,
        "provider": str(ai.get("provider") or "gemini"),
        "configured": configured,
        "strategy": display_strategy(configured),
        "task_type": task_type,
        "candidates": gemini_candidates(configured, custom, "model router status", prompt, task_type)[:12],
        "api_key_saved": bool(ai.get("api_key_saved")),
    }


def _smart_automation_rules() -> list[dict]:
    return [
        {
            "id": "smart-ram-guard",
            "name": "RAM 86 uzerine cikinca temizle",
            "cooldown_sec": 180,
            "when": {"type": "ram_above", "percent": 86},
            "actions": [
                {"type": "notify", "message": "RAM yuksek, temizlik basliyor."},
                {"type": "set_process_priority", "name": "OneDrive.exe", "level": "below"},
            ],
        },
        {
            "id": "smart-game-turbo",
            "name": "Oyun algılanınca FPS Turbo",
            "cooldown_sec": 120,
            "when": {"type": "game_active"},
            "actions": [
                {"type": "optimize_game_mode"},
            ],
        },
        {
            "id": "smart-cpu-background-guard",
            "name": "CPU 92 üzerine çıkınca arka planı kıs",
            "cooldown_sec": 180,
            "when": {"type": "cpu_above", "percent": 92},
            "actions": [
                {"type": "set_process_priority", "name": "msedgewebview2.exe", "level": "below"},
                {"type": "set_process_priority", "name": "OneDrive.exe", "level": "below"},
            ],
        },
    ]


def _automation_templates() -> list[dict]:
    template_path = Path(BASE_DIR) / "automation_templates.json"
    try:
        if template_path.exists():
            loaded = json.loads(template_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list) and loaded:
                return loaded
    except Exception as exc:
        _debug_log("H12", "main_link.py:_automation_templates", "load_failed", {"error": str(exc)})
    return [
        {
            "id": "game-turbo-music",
            "title": "Oyun Turbo + Müzik",
            "category": "oyun",
            "description": "Oyun açılınca performans modunu uygular, düşük bant YouTube oynatıcı açar ve çıkışta dengeli moda döner.",
            "profile": {
                "id": "tpl-game-turbo-music",
                "name": "Oyun Turbo + Müzik",
                "process_names": ["VALORANT-Win64-Shipping.exe", "League of Legends.exe", "cs2.exe", "RobloxPlayerBeta.exe"],
                "on_start": [
                    {"type": "optimize_game_mode"},
                    {"type": "open_music", "provider": "youtube", "query": "odak oyun müziği", "low_bandwidth": True, "background": True, "base_url": "http://127.0.0.1:8888"},
                    {"type": "notify", "message": "Oyun modu aktif."},
                ],
                "on_stop": [{"type": "restore_balanced"}, {"type": "stop_music"}],
            },
        },
        {
            "id": "code-focus",
            "title": "Kod Odak Modu",
            "category": "üretim",
            "description": "VS Code açılınca odak müziği açar, arka plan önceliklerini kısar ve mola hatırlatıcısı kurar.",
            "profile": {
                "id": "tpl-code-focus",
                "name": "Kod Odak Modu",
                "process_names": ["Code.exe"],
                "on_start": [
                    {"type": "set_process_priority", "name": "OneDrive.exe", "level": "below"},
                    {"type": "open_music", "provider": "youtube_music", "query": "derin odak kodlama müziği", "low_bandwidth": True, "background": True},
                    {"type": "set_alarm", "minutes": 45, "message": "45 dakika doldu. Kısa mola iyi olur."},
                ],
                "on_stop": [{"type": "stop_music"}],
            },
        },
        {
            "id": "creative-suite",
            "title": "Tasarım / Photoshop Modu",
            "category": "yaratıcı",
            "description": "Photoshop açılınca RAM ve CPU arka planını rahatlatır.",
            "profile": {
                "id": "tpl-creative-suite",
                "name": "Tasarım Modu",
                "process_names": ["Photoshop.exe", "Illustrator.exe", "AfterFX.exe"],
                "on_start": [
                    {"type": "set_process_priority", "name": "OneDrive.exe", "level": "below"},
                    {"type": "set_process_priority", "name": "msedgewebview2.exe", "level": "below"},
                    {"type": "notify", "message": "Tasarım modu hazır."},
                ],
                "on_stop": [],
            },
        },
        {
            "id": "meeting-capture",
            "title": "Toplantı Hazırlığı",
            "category": "üretim",
            "description": "Teams/Zoom açılınca hatırlatıcı ve düşük arka plan önceliği ayarlar.",
            "profile": {
                "id": "tpl-meeting-capture",
                "name": "Toplantı Hazırlığı",
                "process_names": ["Teams.exe", "ms-teams.exe", "Zoom.exe"],
                "on_start": [
                    {"type": "set_process_priority", "name": "OneDrive.exe", "level": "below"},
                    {"type": "notify", "message": "Toplantı modu aktif. Not ve özet için hazırım."},
                ],
                "on_stop": [{"type": "notify", "message": "Toplantı bitti. Özet çıkarmak istersen transkripti gönderebilirsin."}],
            },
        },
        {
            "id": "low-battery-quiet",
            "title": "Laptop Pil Koruma",
            "category": "sistem",
            "description": "Pil sağlığı için Guardian politikasını ve sessiz arka plan kısıtlamasını hazırlar.",
            "rule": {
                "id": "tpl-battery-performance-guard",
                "name": "Pil ve performans koruma",
                "cooldown_sec": 300,
                "when": {"type": "cpu_above", "percent": 65},
                "actions": [
                    {"type": "set_process_priority", "name": "OneDrive.exe", "level": "below"},
                    {"type": "set_process_priority", "name": "msedgewebview2.exe", "level": "below"},
                ],
            },
        },
    ]


def _find_template(template_id: str) -> dict | None:
    for template in _automation_templates():
        if template.get("id") == template_id:
            return template
    return None


def _mobile_pairing_qr_image(payload: dict) -> str:
    try:
        import qrcode
    except Exception:
        return ""
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
    qr.add_data(raw)
    qr.make(fit=True)
    image = qr.make_image(fill_color="#071425", back_color="#ffffff").convert("RGB")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _mobile_pairing_ai_payload() -> dict:
    if not SETTINGS_LOADED:
        return {}
    try:
        settings = load_settings(include_secrets=True)
    except Exception:
        return {}
    ai = settings.get("ai", {}) if isinstance(settings, dict) else {}
    payload = {
        "provider": str(ai.get("provider") or "gemini"),
        "model": str(ai.get("model") or AUTO_MODEL),
    }
    api_key = str(ai.get("api_key") or "")
    if api_key:
        payload["api_key"] = api_key
    return payload


def _local_network_ip() -> str:
    candidates: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.2)
            sock.connect(("8.8.8.8", 80))
            candidates.append(sock.getsockname()[0])
    except OSError:
        pass
    try:
        candidates.append(socket.gethostbyname(socket.gethostname()))
    except OSError:
        pass
    for ip in candidates:
        if ip and not ip.startswith("127.") and ip != "0.0.0.0":
            return ip
    return ""


def _mobile_pairing_base_url(request: Request, requested_host: str = "") -> str:
    raw = (requested_host or _request_base_url(request)).strip().rstrip("/")
    if not raw:
        return _request_base_url(request).rstrip("/")
    parsed = urllib.parse.urlparse(raw if "://" in raw else f"http://{raw}")
    hostname = (parsed.hostname or "").lower()
    if hostname in {"127.0.0.1", "localhost", "::1"}:
        lan_ip = _local_network_ip()
        if lan_ip:
            scheme = parsed.scheme or "http"
            port = parsed.port or RUNTIME_PORT
            netloc = f"{lan_ip}:{port}" if port else lan_ip
            return urllib.parse.urlunparse((scheme, netloc, "", "", "", "")).rstrip("/")
    return raw


def _full_capacity_policy(body: dict) -> dict:
    return {
        "enabled": True,
        "always_performance": bool(body.get("always_performance", False)),
        "trim_safe_services": True,
        "lower_background_processes": True,
        "cpu_guard": bool(body.get("cpu_guard", True)),
        "cpu_guard_threshold": int(body.get("cpu_guard_threshold") or 35),
        "cpu_hog_min_percent": int(body.get("cpu_hog_min_percent") or 8),
        "memory_guard": bool(body.get("memory_guard", True)),
        "memory_hog_min_mb": int(body.get("memory_hog_min_mb") or 1536),
        "memory_hog_power_boost": bool(body.get("memory_hog_power_boost", True)),
        "close_safe_cpu_hogs": True,
        "learn_usage_patterns": bool(body.get("learn_usage_patterns", False)),
        "battery_health_guard": True,
        "battery_limit_percent": int(body.get("battery_limit_percent") or 80),
        "laptop_power_only_on_game": bool(body.get("laptop_power_only_on_game", True)),
    }


def _auto_stt_install_enabled() -> bool:
    """Return whether JARWIS may queue the recommended local STT model."""
    if os.environ.get("JARWIS_DISABLE_AUTO_STT_INSTALL", "").lower() in {"1", "true", "yes"}:
        return False
    if not SETTINGS_LOADED:
        return True
    try:
        settings = load_settings()
        return bool((settings.get("features") or {}).get("auto_install_recommended_stt", True))
    except Exception:
        return True


def _stt_overview_cached(max_age_sec: int = 45) -> dict:
    """Return the full STT overview with a short cache to avoid UI stalls."""
    if not (STT_LOADED and stt_service):
        return {"loaded": False, "models": [], "downloads": []}
    now_ts = time.time()
    cached = STT_OVERVIEW_CACHE.get("data")
    if isinstance(cached, dict) and now_ts - float(STT_OVERVIEW_CACHE.get("ts") or 0) < max_age_sec:
        return cached
    overview = stt_service.overview()
    STT_OVERVIEW_CACHE["data"] = overview
    STT_OVERVIEW_CACHE["ts"] = now_ts
    return overview


def _stt_fast_status_payload() -> dict:
    """Return a lightweight STT status for startup/control-center cards."""
    payload = {"loaded": bool(STT_LOADED), "installed_model_count": 0, "recommended_model": "", "downloads": []}
    if not (STT_LOADED and stt_service):
        return payload
    try:
        settings = stt_service.settings.load()
        downloads = stt_service.models.list_jobs()
        models = stt_service.models.list_models()
        payload.update({
            "installed_model_count": sum(1 for item in models if item.get("installed")),
            "recommended_model": str(getattr(settings, "selected_model", "") or ""),
            "runtime_loaded": stt_service.runtime.status().get("loaded", False),
            "downloads": downloads,
            "auto_installing": any(item.get("status") in {"queued", "running", "paused"} for item in downloads),
        })
    except Exception as exc:
        payload["error"] = type(exc).__name__
    return payload


def _voice_fast_status_payload() -> dict:
    """Return non-blocking voice status for dashboard cards."""
    payload = {"available": False, "turkish_available": False, "preferred_voice": "", "voice_count": 0}
    if not (MODULES_LOADED and voice_engine):
        return payload
    cached = VOICE_STATUS_CACHE.get("data")
    if isinstance(cached, dict):
        payload.update({
            "available": bool(cached.get("available")),
            "turkish_available": bool(cached.get("turkish_available")),
            "preferred_voice": str(cached.get("preferred_voice") or ""),
            "voice_count": len(cached.get("voices") or []),
        })
        return payload
    try:
        payload["available"] = bool(voice_engine.available())
    except Exception as exc:
        payload["error"] = type(exc).__name__
    return payload


def _full_capacity_status() -> dict:
    settings = load_settings(include_secrets=True) if SETTINGS_LOADED else {}
    ai = settings.get("ai", {}) if isinstance(settings, dict) else {}
    build_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dist_portable", "JarwisOmega")
    if getattr(sys, "frozen", False):
        build_root = os.path.dirname(sys.executable)
    exe_path = os.path.join(build_root, "JarwisOmega.exe")
    internal_path = os.path.join(build_root, "_internal")
    voice_status_payload = _voice_fast_status_payload()
    stt_payload = _stt_fast_status_payload()
    integration_status_payload = capability_hub.integration_status() if CAPABILITY_HUB_LOADED and capability_hub else {"integrations": {}}
    guardian_status_payload = system_guardian.status() if MODULES_LOADED and system_guardian else {}
    guardian_ready = bool(
        MODULES_LOADED
        and system_guardian
        and guardian_status_payload.get("monitor") == "guardian"
        and isinstance(guardian_status_payload.get("policy"), dict)
    )
    checks = [
        {"id": "portable_runtime", "ok": bool(getattr(sys, "frozen", False) or (os.path.exists(exe_path) and os.path.isdir(internal_path))), "label": "Python gerektirmeyen portable runtime"},
        {"id": "local_core", "ok": bool(MODULES_LOADED), "label": "Yerel sistem cekirdegi"},
        {"id": "ai_key", "ok": bool(ai.get("api_key_saved") or ai.get("api_key")), "label": "AI API anahtari"},
        {"id": "guardian", "ok": guardian_ready, "label": "Guardian optimizasyon altyapisi", "enabled": bool((guardian_status_payload.get("policy") or {}).get("enabled")), "active": bool(guardian_status_payload.get("active"))},
        {"id": "automation_rules", "ok": bool(MODULES_LOADED and automation_engine and len(automation_engine.list_rules()) >= 3), "label": "Akilli otomasyon kurallari"},
        {"id": "voice", "ok": voice_status_payload["available"], "label": "Yerel TTS ses motoru"},
        {"id": "turkish_voice", "ok": voice_status_payload["turkish_available"], "label": "Turkce Windows sesi", "fallback_ok": voice_status_payload["available"]},
        {"id": "stt_service", "ok": stt_payload["loaded"], "label": "STT servis katmani"},
        {"id": "stt_model", "ok": stt_payload["installed_model_count"] > 0 or stt_payload.get("auto_installing"), "label": "Otomatik yonetilen yerel STT modeli"},
        {"id": "telegram", "ok": bool((integration_status_payload.get("integrations") or {}).get("telegram", {}).get("enabled")) or bool(TELEGRAM_BRIDGE_LOADED and telegram_bridge and telegram_bridge.status().get("running")), "label": "Telegram bot konfigurasyonu"},
        {"id": "admin", "ok": bool(is_admin() if MODULES_LOADED else False), "label": "Admin yetkisi", "optional": True},
    ]
    ready_required = all(item["ok"] or item.get("fallback_ok") or item.get("optional") for item in checks if item["id"] not in {"telegram"})
    return {
        "success": True,
        "full_capacity_ready": ready_required,
        "checks": checks,
        "build": {
            "frozen": bool(getattr(sys, "frozen", False)),
            "exe_path": exe_path,
            "internal_path": internal_path,
            "portable_zip": str(Path(BASE_DIR).parent / "release" / "JarwisOmega_Portable.zip") if not getattr(sys, "frozen", False) else "",
        },
        "ai": {
            "provider": ai.get("provider", "gemini"),
            "model": ai.get("model", AUTO_MODEL),
            "api_key_saved": bool(ai.get("api_key_saved") or ai.get("api_key")),
        },
        "voice": voice_status_payload,
        "stt": stt_payload,
        "integrations": integration_status_payload.get("integrations", {}),
        "notes": [
            "Telegram/WhatsApp Business/Zapier icin kullanicinin kendi hesap/API bilgileri gerekir.",
            "Yerel STT modeli JARWIS tarafindan donanima gore otomatik secilir ve eksikse kuruluma alinir.",
            "Admin gerektiren sistem islemleri admin olmadan guvenli sekilde pas gecilir.",
        ],
    }


def _usage_summary() -> dict:
    guardian = system_guardian.status() if MODULES_LOADED and system_guardian else {}
    usage = guardian.get("usage_top", []) if isinstance(guardian, dict) else []
    now_ts = time.time()
    rows = []
    for item in usage[:20]:
        last_seen = float(item.get("last_seen") or 0)
        hours = item.get("hours") or {}
        peak_hour = max(hours.items(), key=lambda pair: int(pair[1] or 0))[0] if hours else ""
        rows.append({
            "name": item.get("name"),
            "launch_count": int(item.get("launch_count") or 0),
            "last_seen_sec_ago": round(max(now_ts - last_seen, 0), 1) if last_seen else None,
            "peak_hour": peak_hour,
            "hours": hours,
        })
    return {
        "success": True,
        "learned_processes": len((system_guardian.state.get("usage") if MODULES_LOADED and system_guardian else {}) or {}),
        "top": rows,
        "guardian_active": bool(guardian.get("active")),
    }


def _security_overview() -> dict:
    connections = dpi_firewall.get_active_connections() if MODULES_LOADED and dpi_firewall else []
    blocked = sorted(getattr(dpi_firewall, "blocked", set())) if MODULES_LOADED and dpi_firewall else []
    risky_ports = {"3389", "5900", "23", "445"}
    listening = []
    remote_processes: dict[str, int] = {}
    for conn in connections:
        local = str(conn.get("local") or "")
        remote = str(conn.get("remote") or "")
        process = str(conn.get("process") or "unknown")
        if conn.get("status") == "LISTEN" and any(local.endswith(f":{port}") for port in risky_ports):
            listening.append(conn)
        if remote:
            remote_processes[process] = remote_processes.get(process, 0) + 1
    top_remote = sorted(
        [{"process": name, "connections": count} for name, count in remote_processes.items()],
        key=lambda row: row["connections"],
        reverse=True,
    )[:10]
    return {
        "success": True,
        "connections": len(connections),
        "blocked_ips": blocked,
        "risky_listeners": listening[:12],
        "top_remote_processes": top_remote,
        "recommendations": [
            "Bilinmeyen LISTEN portlarini kontrol et.",
            "Oyun modunda gereksiz overlay ve cloud sync uygulamalarini kis.",
            "Firewall block/unblock aksiyonlari yalnizca kullanici onayi ile uygulanmali.",
        ],
    }


def _scan_root(raw_path: str = "") -> Path:
    if raw_path:
        root = Path(raw_path).expanduser()
    else:
        root = Path.home() / "Downloads"
        if not root.exists():
            root = Path.home()
    root = root.resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError("scan path must be an existing directory")
    return root


def _iter_scan_files(root: Path, limit: int = SAFE_FILE_SCAN_LIMIT):
    scanned = 0
    stack = [root]
    while stack and scanned < limit:
        current = stack.pop()
        try:
            entries = list(current.iterdir())
        except OSError:
            continue
        for entry in entries:
            if scanned >= limit:
                break
            try:
                if entry.is_dir():
                    if entry.name.lower() in {"node_modules", ".git", "__pycache__", "venv", ".venv"}:
                        continue
                    stack.append(entry)
                elif entry.is_file():
                    scanned += 1
                    yield entry
            except OSError:
                continue


def _file_insights(raw_path: str = "", limit: int = 20) -> dict:
    root = _scan_root(raw_path)
    limit = max(1, min(int(limit or 20), 80))
    rows = []
    ext_totals: dict[str, int] = {}
    scanned = 0
    for path in _iter_scan_files(root):
        try:
            stat = path.stat()
        except OSError:
            continue
        scanned += 1
        suffix = path.suffix.lower() or "[no-ext]"
        ext_totals[suffix] = ext_totals.get(suffix, 0) + stat.st_size
        rows.append({
            "path": str(path),
            "name": path.name,
            "size_mb": round(stat.st_size / (1024 * 1024), 2),
            "modified_at": stat.st_mtime,
            "extension": suffix,
        })
    rows.sort(key=lambda item: item["size_mb"], reverse=True)
    ext_rows = sorted(
        [{"extension": ext, "size_mb": round(size / (1024 * 1024), 2)} for ext, size in ext_totals.items()],
        key=lambda item: item["size_mb"],
        reverse=True,
    )[:12]
    return {
        "success": True,
        "root": str(root),
        "scanned_files": scanned,
        "scan_limit": SAFE_FILE_SCAN_LIMIT,
        "large_files": rows[:limit],
        "extension_totals": ext_rows,
        "safe_note": "Bu endpoint dosya silmez; sadece adaylari listeler.",
    }


def _live_expansion_root() -> Path:
    return data_dir() if MODULES_LOADED else Path(BASE_DIR) / "data"


def _live_expansion_runtime() -> dict:
    profiles = rules = mobile_devices = 0
    if MODULES_LOADED and automation_engine:
        try:
            profiles = len(automation_engine.list_profiles())
            rules = len(automation_engine.list_rules())
        except Exception:
            profiles = rules = 0
    try:
        mobile_devices = len(_load_mobile_store().get("devices", []))
    except Exception:
        mobile_devices = 0
    return {
        "modules_loaded": bool(MODULES_LOADED),
        "settings_loaded": bool(SETTINGS_LOADED),
        "services_loaded": bool(SERVICES_LOADED),
        "advanced_modules_loaded": bool(ADVANCED_MODULES_LOADED),
        "automation_profiles": profiles,
        "automation_rules": rules,
        "mobile_devices": mobile_devices,
        "screen_pilot": bool(FEATURE_MODULES_LOADED and screen_pilot),
        "voice": bool(MODULES_LOADED and voice_engine and voice_engine.available()),
        "stt": bool(STT_LOADED and stt_service),
        "mobile": Path(BASE_DIR, "mobile.html").is_file(),
        "settings": bool(SETTINGS_LOADED),
        "action_log": bool(SERVICES_LOADED),
        "backup": bool(SERVICES_LOADED),
        "rollback": bool(ADVANCED_MODULES_LOADED and rollback_manager),
        "game": bool(MODULES_LOADED and game_optimizer),
        "automation": bool(MODULES_LOADED and automation_engine),
        "pc_health": bool(ADVANCED_MODULES_LOADED and pc_health_monitor),
        "files": bool(ADVANCED_MODULES_LOADED and smart_file_cleaner),
        "knowledge": bool(ADVANCED_MODULES_LOADED and knowledge_base),
        "focus": bool(FEATURE_MODULES_LOADED and focus_manager),
        "clipboard": bool(FEATURE_MODULES_LOADED and clipboard_manager),
        "usage": bool(FEATURE_MODULES_LOADED and usage_tracker),
        "capability": bool(CAPABILITY_HUB_LOADED and capability_hub),
        "scheduler": bool(MODULES_LOADED and scheduled_actions),
        "task_chain": bool(ADVANCED_MODULES_LOADED and task_chain_manager),
        "freeze": bool(ADVANCED_MODULES_LOADED and freeze_rescue),
        "startup": bool(ADVANCED_MODULES_LOADED and startup_optimizer),
        "process_map": bool(ADVANCED_MODULES_LOADED and process_dependency_map),
        "guardian": bool(MODULES_LOADED and system_guardian),
        "integrations": bool(CAPABILITY_HUB_LOADED and capability_hub),
        "security": bool(MODULES_LOADED and dpi_firewall),
        "network": bool(MODULES_LOADED and leak_prev),
        "telemetry": True,
    }


def _live_expansion_payload() -> dict:
    if not (LIVE_EXPANSION_LOADED and live_expansion_overview):
        return {"success": False, "error": "live_expansion_unavailable", "features": [], "groups": []}
    return live_expansion_overview(_live_expansion_root(), _live_expansion_runtime())


def _showcase_payload() -> dict:
    if not (LIVE_EXPANSION_LOADED and showcase_overview):
        return {"success": False, "error": "showcase_registry_unavailable", "features": [], "groups": []}
    return showcase_overview(_live_expansion_root(), _live_expansion_runtime())


def _default_game_expansion_profiles() -> list[dict]:
    games = DEFAULT_GAMES if isinstance(DEFAULT_GAMES, dict) else {}
    profile_specs = [
        ("valorant-default", "Valorant FPS Mode", "Valorant"),
        ("lol-default", "League FPS Mode", "League of Legends"),
        ("roblox-default", "Roblox FPS Mode", "Roblox"),
        ("cs2-default", "Counter-Strike 2 FPS Mode", "Counter-Strike 2"),
        ("fortnite-default", "Fortnite FPS Mode", "Fortnite"),
        ("minecraft-default", "Minecraft FPS Mode", "Minecraft"),
    ]
    profiles = []
    for profile_id, name, game in profile_specs:
        process_names = list(games.get(game) or [])
        if not process_names:
            continue
        profiles.append({
            "id": profile_id,
            "name": name,
            "enabled": True,
            "process_names": process_names,
            "on_start": [{"type": "optimize_game_mode"}],
            "on_stop": [{"type": "restore_balanced"}],
        })
    return profiles


def _install_live_expansion_defaults() -> dict:
    result: dict[str, Any] = {"profiles": [], "rules": [], "settings": {}, "state": {}}
    if LIVE_EXPANSION_LOADED and apply_live_expansion_all:
        result["state"] = apply_live_expansion_all(_live_expansion_root())
    if SETTINGS_LOADED:
        result["settings"] = update_settings({
            "live_expansion": {
                "enabled": True,
                "auto_register_new_features": True,
                "show_registered_features": True,
            }
        }).get("live_expansion", {})
    if MODULES_LOADED and automation_engine:
        for profile in _default_game_expansion_profiles():
            result["profiles"].append(automation_engine.add_or_update_profile(profile))
        for rule in _smart_automation_rules():
            result["rules"].append(automation_engine.add_or_update_rule(rule))
    if SERVICES_LOADED:
        ActionLog().add(
            "system",
            f"Canlı genişleme paketi işlendi: {len(result['profiles'])} profil, {len(result['rules'])} kural.",
            "success",
            "user",
        )
    return result


def _process_name_items(value: object, limit: int = 80) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw in value[:limit]:
        name = os.path.basename(str(raw or "").strip().replace("\\", "/"))[:96]
        if not name or not re.match(r"^[A-Za-z0-9_. -]+(?:\.exe)?$", name):
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(name)
    return out


def _performance_policy_payload() -> dict:
    settings = load_settings() if SETTINGS_LOADED else {}
    live = settings.get("live_expansion", {}) if isinstance(settings, dict) else {}
    policy = live.get("performance_policy", {}) if isinstance(live, dict) else {}
    return {
        "keep_list": _process_name_items(policy.get("keep_list", [])),
        "kill_list": _process_name_items(policy.get("kill_list", [])),
        "priority_targets": _process_name_items(policy.get("priority_targets", [])),
        "apply_keep_list_before_close": bool(policy.get("apply_keep_list_before_close", True)),
    }


def _save_performance_policy(body: dict, persist: bool = True) -> dict:
    policy = _performance_policy_payload()
    patch = {}
    if "keep_list" in body:
        patch["keep_list"] = _process_name_items(body.get("keep_list", []))
    if "kill_list" in body:
        patch["kill_list"] = _process_name_items(body.get("kill_list", []))
    if "priority_targets" in body:
        patch["priority_targets"] = _process_name_items(body.get("priority_targets", []))
    if "apply_keep_list_before_close" in body:
        patch["apply_keep_list_before_close"] = bool(body.get("apply_keep_list_before_close"))
    policy.update(patch)
    if SETTINGS_LOADED and persist:
        update_settings({"live_expansion": {"performance_policy": policy}})
    return policy


def _fps_benchmark_path() -> Path:
    return _live_expansion_root() / "fps_benchmarks.json"


def _load_fps_benchmarks(limit: int = 100) -> list[dict]:
    path = _fps_benchmark_path()
    try:
        if path.exists():
            rows = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(rows, list):
                return list(reversed(rows))[: max(1, min(int(limit or 100), 500))]
    except (OSError, json.JSONDecodeError):
        pass
    return []


def _save_fps_benchmark(body: dict, persist: bool = True) -> dict:
    game = str(body.get("game") or "Manual benchmark").strip()[:120] or "Manual benchmark"
    before = max(0.0, min(float(body.get("before_fps") or 0), 1000.0))
    after = max(0.0, min(float(body.get("after_fps") or 0), 1000.0))
    framegen = bool(body.get("framegen_enabled", False))
    delta = round(after - before, 2)
    percent = round((delta / before) * 100, 2) if before > 0 else 0.0
    entry = {
        "id": f"fps_{int(time.time() * 1000)}",
        "timestamp": time.time(),
        "game": game,
        "before_fps": before,
        "after_fps": after,
        "delta_fps": delta,
        "gain_percent": percent,
        "framegen_enabled": framegen,
        "notes": str(body.get("notes") or "")[:500],
        "honest_note": "Frame generation improves perceived smoothness; it is not counted as native render FPS.",
    }
    if persist:
        path = _fps_benchmark_path()
        try:
            rows = []
            if path.exists():
                loaded = json.loads(path.read_text(encoding="utf-8"))
                rows = loaded if isinstance(loaded, list) else []
            rows.append(entry)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(rows[-500:], indent=2, ensure_ascii=False), encoding="utf-8")
        except (OSError, json.JSONDecodeError):
            pass
    return entry


def _control_center_payload() -> dict:
    full = _full_capacity_status()
    usage = _usage_summary()
    security = _security_overview()
    automation_status_payload = {}
    if MODULES_LOADED and automation_engine and game_optimizer:
        automation_status_payload = game_optimizer.status()
        automation_status_payload.update({
            "profiles": len(automation_engine.list_profiles()),
            "rules": len(automation_engine.list_rules()),
            "recent_events": automation_engine.last_events[:8],
        })
    voice = full.get("voice", {})
    stt = full.get("stt", {})
    capability = capability_hub.overview() if CAPABILITY_HUB_LOADED and capability_hub else {"categories": [], "counts": {}}
    living_status = living_jarvis.status() if ADVANCED_MODULES_LOADED and living_jarvis else {"running": False, "events": []}
    owner_status = owner_helper.status() if ADVANCED_MODULES_LOADED and owner_helper else {"admin": False, "task_installed": False}
    rollback_status = rollback_manager.list(limit=5) if ADVANCED_MODULES_LOADED and rollback_manager else {"count": 0, "items": []}
    health_status = pc_health_monitor.score() if ADVANCED_MODULES_LOADED and pc_health_monitor else {"score": 0, "status": "unavailable"}
    plugin_status = plugin_registry.list() if ADVANCED_MODULES_LOADED and plugin_registry else {"plugins": []}
    expansion = _live_expansion_payload()
    expansion_counts = expansion.get("counts", {}).get("by_status", {}) if isinstance(expansion.get("counts"), dict) else {}
    showcase = _showcase_payload()
    showcase_counts = showcase.get("counts", {}).get("by_quality", {}) if isinstance(showcase.get("counts"), dict) else {}
    cards = [
        {"id": "automation", "title": "Otomasyon Beyni", "status": "active" if automation_status_payload.get("profiles", 0) else "needs_setup", "metric": f"{automation_status_payload.get('profiles', 0)} profil / {automation_status_payload.get('rules', 0)} kural"},
        {"id": "voice", "title": "Ses ve Konuşma", "status": "active" if voice.get("available") or stt.get("installed_model_count") else "needs_setup", "metric": f"TTS {'var' if voice.get('available') else 'yok'} / STT {stt.get('installed_model_count', 0)} model"},
        {"id": "guardian", "title": "Sistem Optimizasyonu", "status": "active" if full.get("full_capacity_ready") or any(x.get("id") == "guardian" and x.get("ok") for x in full.get("checks", [])) else "needs_setup", "metric": "Guardian aktif" if MODULES_LOADED and system_guardian and system_guardian.status().get("active") else "Guardian pasif"},
        {"id": "live_expansion", "title": "Canlı Genişleme", "status": "ready" if expansion.get("success") else "needs_setup", "metric": f"{expansion_counts.get('wired', 0)} bağlı / {expansion.get('total', 0)} kayıt"},
        {"id": "showcase", "title": "Reklamlık Özellikler", "status": "ready" if showcase.get("success") else "needs_setup", "metric": f"{showcase_counts.get('passed', 0)} passed / {showcase.get('total', 0)} özellik"},
        {"id": "pc_health", "title": "PC Sağlık Skoru", "status": health_status.get("status", "ready"), "metric": f"{health_status.get('score', 0)}/100"},
        {"id": "living", "title": "Canlı JARWIS", "status": "watching" if living_status.get("running") else "needs_setup", "metric": f"{len(living_status.get('events') or [])} son olay"},
        {"id": "owner_helper", "title": "Sahip Yardımcısı", "status": "active" if owner_status.get("admin") or owner_status.get("task_installed") else "needs_setup", "metric": "Admin hazır" if owner_status.get("admin") else ("Yardımcı kurulu" if owner_status.get("task_installed") else "Kurulum bekliyor")},
        {"id": "rollback", "title": "Geri Alma", "status": "ready" if rollback_status.get("count", 0) else "idle", "metric": f"{rollback_status.get('count', 0)} kayıt"},
        {"id": "plugins", "title": "Eklenti Kaydı", "status": "ready", "metric": f"{len(plugin_status.get('enabled') or [])} aktif"},
        {"id": "memory", "title": "Kişisel Hafıza", "status": "active", "metric": f"{(capability.get('counts') or {}).get('memory', 0)} hafıza"},
        {"id": "security", "title": "Güvenlik", "status": "watching", "metric": f"{security.get('connections', 0)} bağlantı"},
        {"id": "files", "title": "Dosya ve Disk", "status": "ready", "metric": f"{(disk_snapshot().get('partitions') or [{}])[0].get('free_gb', '-')} GB boş"},
    ]
    return {
        "success": True,
        "cards": cards,
        "full_capacity": full,
        "automation": automation_status_payload,
        "usage": usage,
        "security": security,
        "live_expansion": expansion,
        "showcase": showcase,
        "capability": capability,
        "advanced": {
            "living": living_status,
            "owner_helper": owner_status,
            "rollback": rollback_status,
            "pc_health": health_status,
            "plugins": plugin_status,
            "steam": steam_adapter.status() if ADVANCED_MODULES_LOADED and steam_adapter else {"success": False},
            "spotify": spotify_adapter.status() if ADVANCED_MODULES_LOADED and spotify_adapter else {"success": False},
        },
        "templates": _automation_templates(),
        "next_best_actions": [
            "Tam Kapasite Modu'nu uygula.",
            "Otomasyon şablonlarından en az birini kur.",
            "Yerel STT modelini indirip sesli komutları STT üzerinden kullan.",
            "Telegram için bot token/chat_id girersen gerçek mesaj testi açılır.",
        ],
    }


def _self_test_payload() -> dict:
    tests = []

    def add(name: str, ok: bool, detail: dict | None = None) -> None:
        tests.append({"name": name, "success": bool(ok), "detail": detail or {}})

    add("local_core", bool(MODULES_LOADED), runtime_summary() if MODULES_LOADED else {})
    add("full_capacity_status", bool(_full_capacity_status().get("success")))
    add("automation_templates", len(_automation_templates()) >= 5)
    add("automation_engine", bool(MODULES_LOADED and automation_engine), {"profiles": len(automation_engine.list_profiles()) if MODULES_LOADED and automation_engine else 0})
    guardian_status = system_guardian.status() if MODULES_LOADED and system_guardian else {}
    add(
        "guardian",
        bool(
            MODULES_LOADED
            and system_guardian
            and guardian_status.get("monitor") == "guardian"
            and isinstance(guardian_status.get("policy"), dict)
        ),
        {
            "active": bool(guardian_status.get("active")),
            "enabled": bool((guardian_status.get("policy") or {}).get("enabled")),
        },
    )
    add("voice_tts", bool(MODULES_LOADED and voice_engine and voice_engine.available()))
    add("stt_service", bool(STT_LOADED and stt_service))
    add("capability_hub", bool(CAPABILITY_HUB_LOADED and capability_hub))
    add("security_overview", bool(_security_overview().get("success")))
    add("usage_summary", bool(_usage_summary().get("success")))
    add("mobile_bridge", len(_mobile_templates()) >= 4 and Path(BASE_DIR, "mobile.html").is_file())
    add("advanced_brain_modules", bool(ADVANCED_MODULES_LOADED), {"living": bool(living_jarvis), "rollback": bool(rollback_manager), "owner_helper": bool(owner_helper)})
    add("app_adapters", bool(ADVANCED_MODULES_LOADED and steam_adapter and spotify_adapter))
    add("pc_health", bool(ADVANCED_MODULES_LOADED and pc_health_monitor and pc_health_monitor.score().get("success")))
    add("smart_file_cleaner", bool(ADVANCED_MODULES_LOADED and smart_file_cleaner))
    add("knowledge_base", bool(ADVANCED_MODULES_LOADED and knowledge_base))
    add("startup_optimizer", bool(ADVANCED_MODULES_LOADED and startup_optimizer))
    add("freeze_rescue", bool(ADVANCED_MODULES_LOADED and freeze_rescue))
    add("browser_task_agent", bool(ADVANCED_MODULES_LOADED and browser_task_agent))
    add("task_chain_manager", bool(ADVANCED_MODULES_LOADED and task_chain_manager))
    return {"success": all(item["success"] for item in tests), "tests": tests, "passed": sum(1 for item in tests if item["success"]), "total": len(tests)}


def _mobile_store_path() -> Path:
    return (data_dir() if MODULES_LOADED else Path(BASE_DIR) / "data") / "mobile_devices.json"


def _load_mobile_store() -> dict:
    path = _mobile_store_path()
    if not path.exists():
        return {"devices": [], "events": [], "clipboard": {}, "files": [], "templates": []}
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {"devices": [], "events": [], "clipboard": {}, "files": [], "templates": []}
    return {
        "devices": payload.get("devices", []) if isinstance(payload.get("devices"), list) else [],
        "events": payload.get("events", []) if isinstance(payload.get("events"), list) else [],
        "clipboard": payload.get("clipboard", {}) if isinstance(payload.get("clipboard"), dict) else {},
        "files": payload.get("files", []) if isinstance(payload.get("files"), list) else [],
        "templates": payload.get("templates", []) if isinstance(payload.get("templates"), list) else [],
    }


def _save_mobile_store(store: dict) -> None:
    path = _mobile_store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    payload = {
        "devices": store.get("devices", [])[-80:],
        "events": store.get("events", [])[-200:],
        "clipboard": store.get("clipboard", {}),
        "files": store.get("files", [])[-160:],
        "templates": store.get("templates", [])[-80:],
    }
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _hash_device_secret(secret: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{secret}".encode("utf-8")).hexdigest()


def _public_device(row: dict) -> dict:
    return {
        "id": row.get("id"),
        "name": row.get("name"),
        "platform": row.get("platform"),
        "capabilities": row.get("capabilities", []),
        "enabled": row.get("enabled", True),
        "paired_at": row.get("paired_at"),
        "last_seen": row.get("last_seen"),
    }


def _prune_pairings() -> None:
    now_ts = time.time()
    expired = [key for key, row in MOBILE_PAIRINGS.items() if float(row.get("expires_at") or 0) <= now_ts]
    for key in expired:
        MOBILE_PAIRINGS.pop(key, None)


def _authenticate_mobile_device(device_id: str, secret: str) -> dict | None:
    if not device_id or not secret:
        return None
    store = _load_mobile_store()
    for row in store.get("devices", []):
        if row.get("id") != device_id or not row.get("enabled", True):
            continue
        salt = str(row.get("salt") or "")
        if hmac.compare_digest(str(row.get("secret_hash") or ""), _hash_device_secret(secret, salt)):
            row["last_seen"] = time.time()
            _save_mobile_store(store)
            return row
    return None


def _record_mobile_event(device_id: str, event_type: str, payload: dict) -> list[dict]:
    store = _load_mobile_store()
    event = {
        "device_id": device_id,
        "type": str(event_type or "event")[:80],
        "payload": payload if isinstance(payload, dict) else {},
        "timestamp": time.time(),
    }
    store["events"] = [event] + store.get("events", [])[:199]
    runs = _run_mobile_event_templates(store, event)
    if MODULES_LOADED and automation_engine:
        try:
            runs.extend(automation_engine.evaluate_rules({"mobile_event": event["type"], "payload": event["payload"]}))
        except Exception as exc:
            runs.append({"success": False, "error": str(exc), "source": "automation_rules"})
    _save_mobile_store(store)
    return runs


def _mobile_templates() -> list[dict]:
    return [
        {
            "id": "phone-away-guard",
            "title": "Telefon uzaklaşınca koruma",
            "description": "Telefon presence=away gönderirse Guardian optimizasyonunu yeniler ve güvenlik bildirimi oluşturur.",
            "trigger": {"type": "presence", "state": "away"},
            "actions": [{"type": "guardian_apply"}, {"type": "notify", "message": "Telefon uzaklaştı. Koruma modu tazelendi."}],
        },
        {
            "id": "home-arrival-ready",
            "title": "Eve gelince PC hazırla",
            "description": "Telefon location.zone=home gönderirse Tam Kapasite ayarlarını uygular.",
            "trigger": {"type": "location", "zone": "home"},
            "actions": [{"type": "full_capacity_apply"}],
        },
        {
            "id": "nfc-focus-mode",
            "title": "NFC odak modu",
            "description": "Telefon nfc tag=focus gönderirse kod odak otomasyon şablonunu kurar.",
            "trigger": {"type": "nfc", "tag": "focus"},
            "actions": [{"type": "install_template", "template_id": "code-focus"}],
        },
        {
            "id": "phone-mic-ready",
            "title": "Telefon mikrofon modu",
            "description": "Telefon mic_ready olayı gönderirse JARWIS sesli komut modunu STT kanalına hazırlar.",
            "trigger": {"type": "mic_ready"},
            "actions": [{"type": "notify", "message": "Telefon mikrofonu hazır. Sesli komut bekleniyor."}],
        },
    ]


def _run_mobile_event_templates(store: dict, event: dict) -> list[dict]:
    installed = {row.get("template_id") for row in store.get("templates", []) if row.get("enabled", True)}
    if not installed:
        return []
    runs = []
    payload = event.get("payload") or {}
    for template in _mobile_templates():
        if template.get("id") not in installed:
            continue
        trigger = template.get("trigger") or {}
        if trigger.get("type") != event.get("type"):
            continue
        matched = True
        for key, value in trigger.items():
            if key == "type":
                continue
            if payload.get(key) != value:
                matched = False
                break
        if not matched:
            continue
        action_results = [_execute_mobile_bridge_action(action.get("type", ""), action) for action in template.get("actions", [])]
        runs.append({"template_id": template.get("id"), "actions": action_results})
    return runs


def _execute_mobile_bridge_action(action: str, params: dict | None = None) -> dict:
    params = params or {}
    if action == "control_center":
        return _control_center_payload()
    if action == "full_capacity_status":
        return _full_capacity_status()
    if action == "full_capacity_apply":
        if MODULES_LOADED and system_guardian:
            system_guardian.apply_policy(_full_capacity_policy({}))
            system_guardian.apply_now(reason="mobile")
        if MODULES_LOADED and automation_engine:
            for rule in _smart_automation_rules():
                automation_engine.add_or_update_rule(rule)
        return {"success": True, "action": action, "status": _full_capacity_status()}
    if action == "guardian_apply":
        return system_guardian.apply_now(reason="mobile") if MODULES_LOADED and system_guardian else {"success": False, "error": "guardian_unavailable"}
    if action == "ram_clean":
        result = ram_manager.force_clean() if MODULES_LOADED and ram_manager else False
        return {"success": bool(result), "detail": getattr(ram_manager, "last_result", {}) if MODULES_LOADED and ram_manager else {}}
    if action == "temp_clean":
        freed = temp_cleaner.clean_all() if MODULES_LOADED and temp_cleaner else 0
        return {"success": bool(MODULES_LOADED and temp_cleaner), "mb_freed": freed}
    if action == "panic":
        return _panic_payload(params)
    if action == "open_url":
        url = str(params.get("url") or "")
        if not (url.startswith("http://") or url.startswith("https://")):
            return {"success": False, "error": "http_url_required"}
        if scheduled_actions:
            return {"success": True, "task": scheduled_actions.schedule("open_url", delay_sec=0, params={"url": url, "background": False})}
        return {"success": False, "error": "scheduler_unavailable"}
    if action == "notify":
        message = str(params.get("message") or "JARWIS bildirimi")
        if scheduled_actions:
            return {"success": True, "task": scheduled_actions.schedule("notify", delay_sec=0, params={"message": message})}
        return {"success": False, "error": "scheduler_unavailable"}
    if action == "install_template":
        template = _find_template(str(params.get("template_id") or ""))
        if not template or not (MODULES_LOADED and automation_engine):
            return {"success": False, "error": "template_unavailable"}
        result = {"success": True}
        if template.get("profile"):
            result["profile"] = automation_engine.add_or_update_profile(template["profile"])
        if template.get("rule"):
            result["rule"] = automation_engine.add_or_update_rule(template["rule"])
        return result
    return {"success": False, "error": "unknown_mobile_action", "action": action}


def _panic_payload(body: dict | None = None) -> dict:
    body = body or {}
    steps = []
    if MODULES_LOADED and system_guardian:
        steps.append({"name": "guardian_apply", "result": system_guardian.apply_now(reason="panic")})
    if MODULES_LOADED and automation_engine:
        for profile in list(automation_engine.list_profiles()):
            steps.append({"name": "stop_media", "profile": profile.get("id"), "result": automation_engine.stop_media_session(str(profile.get("id") or ""))})
    if body.get("lock") and scheduled_actions:
        steps.append({"name": "lock", "result": scheduled_actions.schedule("lock", delay_sec=0, params={})})
    return {"success": True, "mode": "panic", "lock_requested": bool(body.get("lock")), "steps": steps}


def _json_from_model_text(text: str) -> dict:
    cleaned = str(text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        payload = json.loads(cleaned)
        return payload if isinstance(payload, dict) else {"answer": cleaned, "actions": []}
    except json.JSONDecodeError:
        return {"answer": cleaned, "actions": []}


def _normalize_mobile_screen_actions(actions: object) -> list[dict]:
    normalized: list[dict] = []
    if not isinstance(actions, list):
        return normalized
    allowed = {"tap", "type", "swipe", "wait", "speak", "none"}
    for raw in actions[:8]:
        if not isinstance(raw, dict):
            continue
        action = str(raw.get("type") or "none").strip().lower()
        if action not in allowed:
            action = "none"
        item: dict[str, object] = {"type": action, "reason": str(raw.get("reason") or "")[:500]}
        if action == "tap":
            item["x"] = float(raw.get("x") or 0)
            item["y"] = float(raw.get("y") or 0)
        elif action == "type":
            item["text"] = str(raw.get("text") or "")[:1000]
        elif action == "swipe":
            item["x1"] = float(raw.get("x1") or 0)
            item["y1"] = float(raw.get("y1") or 0)
            item["x2"] = float(raw.get("x2") or 0)
            item["y2"] = float(raw.get("y2") or 0)
            item["duration_ms"] = int(raw.get("duration_ms") or 420)
        elif action == "wait":
            item["duration_ms"] = max(100, min(int(raw.get("duration_ms") or 500), 5000))
        elif action == "speak":
            item["text"] = str(raw.get("text") or "")[:1000]
        normalized.append(item)
    return normalized


def _mobile_screen_prompt(user_prompt: str) -> str:
    return (
        "Sen JARWIS Mobil ekran kontrol planlayicisisin. Kullanici telefonda bir ekranla ilgili komut verdi. "
        "Goruntuyu analiz et ve SADECE JSON dondur. Koordinatlar 0.0-1.0 arasi normalize olsun. "
        "Riskli para/mesaj gonderme/silme/satin alma/gizlilik/hesap islemlerinde otomatik aksiyon verme; "
        "kisa aciklama ve actions=[] dondur. JSON semasi: "
        "{\"answer\":\"kisa Turkce yanit\",\"confidence\":0.0,\"requires_confirmation\":false,"
        "\"actions\":[{\"type\":\"tap\",\"x\":0.5,\"y\":0.5,\"reason\":\"...\"},"
        "{\"type\":\"type\",\"text\":\"...\",\"reason\":\"...\"},"
        "{\"type\":\"swipe\",\"x1\":0.5,\"y1\":0.8,\"x2\":0.5,\"y2\":0.2,\"duration_ms\":420},"
        "{\"type\":\"wait\",\"duration_ms\":500},{\"type\":\"speak\",\"text\":\"...\"}]}. "
        f"Kullanici komutu: {user_prompt[:1500]}"
    )


def _gemini_screen_analysis(user_prompt: str, screenshot_b64: str, image_mime: str) -> dict:
    if not SETTINGS_LOADED:
        return {"success": False, "error": "settings_store_unavailable", "answer": "AI ayarlari okunamadi.", "actions": []}
    settings = load_settings(include_secrets=True)
    ai = settings.get("ai", {}) if isinstance(settings, dict) else {}
    api_key = str(ai.get("api_key") or "")
    if not api_key:
        return {"success": False, "error": "ai_api_key_missing", "answer": "AI API anahtari kayitli degil.", "actions": []}
    provider = str(ai.get("provider") or "gemini").lower()
    if provider != "gemini":
        return {"success": False, "error": "vision_provider_not_supported", "answer": "Mobil ekran yorumlama su an Gemini vision ile calisiyor.", "actions": []}
    configured_model = str(ai.get("model") or AUTO_MODEL)
    custom_model = str(ai.get("custom_model") or "")
    body = {
        "contents": [{
            "role": "user",
            "parts": [
                {"text": _mobile_screen_prompt(user_prompt)},
                {"inline_data": {"mime_type": image_mime or "image/png", "data": screenshot_b64}},
            ],
        }],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 900, "response_mime_type": "application/json"},
    }
    payload = None
    actual_model = ""
    last_error = ""
    try:
        candidates = gemini_candidates(configured_model, custom_model, "mobile screen analysis", user_prompt, "vision")
    except Exception:
        candidates = ["gemini-2.0-flash"]
    from ai_client import _post_json as _pooled_post_json
    for index, candidate in enumerate(candidates):
        actual_model = candidate
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(candidate)}:generateContent?key={urllib.parse.quote(api_key)}"
        try:
            payload = _pooled_post_json(url, body, {}, 45)
            mark_model_succeeded(candidate, "vision")
            break
        except urllib.error.HTTPError as exc:
            last_error = exc.read().decode("utf-8", errors="replace")
            if model_error_is_fallbackable(exc.code, last_error):
                mark_model_failed(candidate, exc.code)
                if index < len(candidates) - 1:
                    continue
            return {"success": False, "error": f"Gemini {exc.code}: {last_error}", "answer": "AI ekran analizi calismadi.", "actions": []}
        except Exception as exc:
            return {"success": False, "error": str(exc), "answer": "AI ekran analizi calismadi.", "actions": []}
    if payload is None:
        return {"success": False, "error": last_error or "no_model_response", "answer": "AI ekran analizi calismadi.", "actions": []}
    parts = (((payload.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
    text = "".join(str(part.get("text") or "") for part in parts if isinstance(part, dict))
    plan = _json_from_model_text(text)
    plan["actions"] = _normalize_mobile_screen_actions(plan.get("actions"))
    return {
        "success": True,
        "provider": "gemini",
        "model": actual_model,
        "answer": str(plan.get("answer") or ""),
        "confidence": float(plan.get("confidence") or 0),
        "requires_confirmation": bool(plan.get("requires_confirmation")),
        "actions": plan.get("actions") or [],
        "raw": plan,
    }


async def _broadcast_mobile(device_id: str, payload: dict) -> None:
    clients = list(MOBILE_WS_CLIENTS.get(device_id, []))
    for ws in clients:
        try:
            await ws.send_json(payload)
        except Exception:
            try:
                MOBILE_WS_CLIENTS.get(device_id, []).remove(ws)
            except ValueError:
                pass


@app.get("/api/full-capacity/status")
async def full_capacity_status():
    return _full_capacity_status()


@app.post("/api/full-capacity/apply")
async def full_capacity_apply(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    results: list[dict] = []
    dry_run = bool(body.get("dry_run"))
    policy = _full_capacity_policy(body)
    if dry_run:
        stt_recommendation = None
        if STT_LOADED and stt_service:
            settings = stt_service.settings.load()
            stt_recommendation = stt_service.recommendations.recommend(stt_service.hardware.detect(), settings.transcription_mode)
        return {
            "success": True,
            "dry_run": True,
            "planned": {
                "guardian_policy": policy,
                "smart_automation_rules": _smart_automation_rules(),
                "stt_recommendation": stt_recommendation,
                "auto_install_stt_model": True,
                "enable_autostart": bool(body.get("enable_autostart")),
            },
            "status": _full_capacity_status(),
        }
    if MODULES_LOADED and system_guardian:
        results.append({"step": "guardian_policy", "result": system_guardian.apply_policy(policy)})
        results.append({"step": "guardian_apply_now", "result": system_guardian.apply_now(reason="full_capacity")})
    if MODULES_LOADED and automation_engine:
        installed = []
        for rule in _smart_automation_rules():
            installed.append(automation_engine.add_or_update_rule(rule))
        results.append({"step": "smart_automation_rules", "count": len(installed), "rules": installed})
    if STT_LOADED and stt_service:
        stt_result = stt_service.ensure_recommended_model(auto_download=_auto_stt_install_enabled())
        STT_OVERVIEW_CACHE["data"] = None
        STT_OVERVIEW_CACHE["ts"] = 0.0
        results.append({"step": "stt_auto_managed", "result": stt_result})
    if body.get("enable_autostart") and MODULES_LOADED:
        command = f'"{sys.executable}"' if getattr(sys, "frozen", False) else f'"{sys.executable}" "{os.path.join(BASE_DIR, "main.py")}"'
        results.append({"step": "autostart", "result": set_autostart(True, command)})
    return {"success": True, "results": results, "status": _full_capacity_status()}


@app.get("/api/control-center")
async def control_center():
    return _control_center_payload()


@app.get("/api/live-expansion")
async def live_expansion_status():
    return _live_expansion_payload()


@app.get("/api/showcase/features")
async def showcase_features_status():
    return _showcase_payload()


@app.get("/api/showcase/quality-check")
async def showcase_quality_check():
    payload = _showcase_payload()
    counts = payload.get("counts", {}).get("by_quality", {}) if isinstance(payload.get("counts"), dict) else {}
    return {
        "success": bool(payload.get("success")),
        "total": payload.get("total", 0),
        "passed": counts.get("passed", 0),
        "limited": counts.get("limited", 0),
        "external_required": counts.get("external_required", 0),
        "registered": counts.get("registered", 0),
        "summary": payload.get("quality_summary", []),
        "features": payload.get("features", []),
    }


@app.post("/api/live-expansion/apply-all")
async def live_expansion_apply_all(request: Request):
    body = await _json_dict(request)
    if bool(body.get("dry_run", False)):
        return {
            "success": True,
            "dry_run": True,
            "would_install": {
                "profiles": _default_game_expansion_profiles(),
                "rules": _smart_automation_rules(),
            },
            "overview": _live_expansion_payload(),
        }
    result = _install_live_expansion_defaults()
    return {
        "success": True,
        "installed": result,
        "overview": _live_expansion_payload(),
    }


@app.post("/api/live-expansion/feature/{feature_id}/enabled")
async def live_expansion_feature_enabled(feature_id: str, request: Request):
    if not (LIVE_EXPANSION_LOADED and update_live_expansion_feature_state):
        raise HTTPException(status_code=503, detail="live expansion registry unavailable")
    body = await _json_dict(request)
    try:
        state = update_live_expansion_feature_state(_live_expansion_root(), feature_id, bool(body.get("enabled", True)))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="feature not found") from exc
    if SERVICES_LOADED:
        ActionLog().add("system", f"Canlı genişleme özelliği güncellendi: {feature_id}", "success", "user")
    return {"success": True, "state": state, "overview": _live_expansion_payload()}


@app.get("/api/live-expansion/performance-policy")
async def live_expansion_performance_policy():
    return {"success": True, "policy": _performance_policy_payload()}


@app.post("/api/live-expansion/performance-policy")
async def live_expansion_performance_policy_update(request: Request):
    body = await _json_dict(request)
    dry_run = bool(body.get("dry_run", False))
    policy = _save_performance_policy(body, persist=not dry_run)
    if SERVICES_LOADED and not dry_run:
        ActionLog().add("system", "Canlı genişleme performans policy güncellendi.", "success", "user")
    return {"success": True, "dry_run": dry_run, "policy": policy}


@app.get("/api/self-test/full")
async def self_test_full():
    return _self_test_payload()


@app.get("/api/usage/overview")
async def usage_overview():
    return _usage_summary()


@app.get("/api/security/overview")
async def security_overview():
    return _security_overview()


@app.get("/api/files/insights")
async def files_insights(path: str = "", limit: int = 20):
    try:
        return _file_insights(path, limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/automation/templates")
async def automation_templates():
    return {"success": True, "templates": _automation_templates()}


@app.post("/api/automation/templates/{template_id}/install")
async def automation_template_install(template_id: str):
    if not (MODULES_LOADED and automation_engine):
        return {"success": False, "error": "Module not loaded"}
    template = _find_template(template_id)
    if not template:
        raise HTTPException(status_code=404, detail="template not found")
    installed: dict[str, object] = {"template_id": template_id}
    if template.get("profile"):
        installed["profile"] = automation_engine.add_or_update_profile(template["profile"])
    if template.get("rule"):
        installed["rule"] = automation_engine.add_or_update_rule(template["rule"])
    return {"success": True, **installed}


@app.post("/api/devices/pair/start")
async def device_pair_start(request: Request):
    body = await _json_dict(request)
    if not _is_loopback_request(request):
        raise HTTPException(status_code=403, detail="Eşleşme yerel PC üzerinden başlatılmalı")
    _prune_pairings()
    pairing_id = secrets.token_urlsafe(12)
    pin = f"{secrets.randbelow(1_000_000):06d}"
    expires_at = time.time() + MOBILE_PAIRING_TTL_SEC
    label = str(body.get("label") or "JARWIS Mobil Eşleşme")[:80]
    MOBILE_PAIRINGS[pairing_id] = {"pin": pin, "expires_at": expires_at, "label": label}
    host = _mobile_pairing_base_url(request, str(body.get("host") or ""))
    qr_payload = {
        "type": "jarwis_pairing",
        "pairing_id": pairing_id,
        "pin": pin,
        "host": host,
        "base_url": host,
        "expires_at": expires_at,
        "ai": _mobile_pairing_ai_payload(),
    }
    return {
        "success": True,
        "pairing_id": pairing_id,
        "pin": pin,
        "expires_at": expires_at,
        "qr_payload": qr_payload,
        "qr_image": _mobile_pairing_qr_image(qr_payload),
        "mobile_url": f"{host}/mobile",
    }


@app.post("/api/devices/pair/confirm")
async def device_pair_confirm(request: Request):
    body = await _json_dict(request)
    _prune_pairings()
    pairing_id = str(body.get("pairing_id") or "")
    pin = str(body.get("pin") or "")
    pairing = MOBILE_PAIRINGS.get(pairing_id)
    if not pairing or not hmac.compare_digest(str(pairing.get("pin")), pin):
        raise HTTPException(status_code=401, detail="Eşleşme geçersiz veya süresi dolmuş")
    device_id = "dev-" + secrets.token_urlsafe(10)
    secret = secrets.token_urlsafe(32)
    salt = secrets.token_hex(8)
    store = _load_mobile_store()
    row = {
        "id": device_id,
        "name": str(body.get("device_name") or body.get("name") or "Telefon")[:80],
        "platform": str(body.get("platform") or "mobile")[:40],
        "capabilities": body.get("capabilities") if isinstance(body.get("capabilities"), list) else [],
        "salt": salt,
        "secret_hash": _hash_device_secret(secret, salt),
        "enabled": True,
        "paired_at": time.time(),
        "last_seen": time.time(),
    }
    store["devices"] = [item for item in store.get("devices", []) if item.get("id") != device_id] + [row]
    _save_mobile_store(store)
    MOBILE_PAIRINGS.pop(pairing_id, None)
    return {"success": True, "device": _public_device(row), "device_id": device_id, "secret": secret}


@app.get("/api/devices")
async def devices_list():
    store = _load_mobile_store()
    return {"success": True, "devices": [_public_device(row) for row in store.get("devices", [])]}


@app.delete("/api/devices/{device_id}")
async def device_delete(device_id: str):
    store = _load_mobile_store()
    before = len(store.get("devices", []))
    store["devices"] = [row for row in store.get("devices", []) if row.get("id") != device_id]
    _save_mobile_store(store)
    return {"success": True, "removed": before - len(store.get("devices", []))}


@app.get("/api/mobile/control-center")
async def mobile_control_center(device_id: str = "", secret: str = ""):
    if not _authenticate_mobile_device(device_id, secret):
        raise HTTPException(status_code=401, detail="Cihaz doğrulaması başarısız")
    return _control_center_payload()


@app.get("/api/mobile/templates")
async def mobile_templates():
    store = _load_mobile_store()
    installed = {row.get("template_id") for row in store.get("templates", []) if row.get("enabled", True)}
    return {"success": True, "templates": [{**tpl, "installed": tpl.get("id") in installed} for tpl in _mobile_templates()]}


@app.post("/api/mobile/templates/{template_id}/install")
async def mobile_template_install(template_id: str, request: Request):
    body = await _json_dict(request)
    if not _authenticate_mobile_device(str(body.get("device_id") or ""), str(body.get("secret") or "")):
        raise HTTPException(status_code=401, detail="Cihaz doğrulaması başarısız")
    template = next((tpl for tpl in _mobile_templates() if tpl.get("id") == template_id), None)
    if not template:
        raise HTTPException(status_code=404, detail="Şablon bulunamadı")
    store = _load_mobile_store()
    store["templates"] = [row for row in store.get("templates", []) if row.get("template_id") != template_id]
    store["templates"].append({"template_id": template_id, "enabled": True, "installed_at": time.time()})
    _save_mobile_store(store)
    return {"success": True, "template": template}


@app.post("/api/mobile/event")
async def mobile_event(request: Request):
    body = await _json_dict(request)
    device_id = str(body.get("device_id") or "")
    secret = str(body.get("secret") or "")
    if not _authenticate_mobile_device(device_id, secret):
        raise HTTPException(status_code=401, detail="Cihaz doğrulaması başarısız")
    runs = _record_mobile_event(device_id, str(body.get("type") or "event"), body.get("payload") or {})
    await _broadcast_mobile(device_id, {"type": "event_ack", "event": body.get("type"), "automations": runs})
    return {"success": True, "automations": runs}


@app.post("/api/mobile/command")
async def mobile_command(request: Request):
    body = await _json_dict(request)
    device_id = str(body.get("device_id") or "")
    secret = str(body.get("secret") or "")
    if not _authenticate_mobile_device(device_id, secret):
        raise HTTPException(status_code=401, detail="Cihaz doğrulaması başarısız")
    action = str(body.get("action") or "")
    result = _execute_mobile_bridge_action(action, body.get("params") or {})
    await _broadcast_mobile(device_id, {"type": "command_result", "action": action, "result": result})
    return {"success": bool(result.get("success", True)), "action": action, "result": result}


@app.post("/api/mobile/clipboard")
async def mobile_clipboard(request: Request):
    body = await _json_dict(request)
    device_id = str(body.get("device_id") or "")
    secret = str(body.get("secret") or "")
    if not _authenticate_mobile_device(device_id, secret):
        raise HTTPException(status_code=401, detail="Cihaz doğrulaması başarısız")
    text = str(body.get("text") or "")[:20000]
    store = _load_mobile_store()
    item = {"device_id": device_id, "text": text, "timestamp": time.time()}
    store["clipboard"] = item
    _save_mobile_store(store)
    await _broadcast_mobile(device_id, {"type": "clipboard", "text": text, "timestamp": item["timestamp"]})
    return {"success": True, "clipboard": item}


@app.post("/api/mobile/file")
async def mobile_file(request: Request):
    body = await _json_dict(request)
    device_id = str(body.get("device_id") or "")
    secret = str(body.get("secret") or "")
    if not _authenticate_mobile_device(device_id, secret):
        raise HTTPException(status_code=401, detail="Cihaz doğrulaması başarısız")
    filename = os.path.basename(str(body.get("filename") or "mobil_yukleme.bin"))[:140] or "mobil_yukleme.bin"
    raw_b64 = str(body.get("content_b64") or "")
    try:
        content = base64.b64decode(raw_b64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Base64 dosya içeriği geçersiz") from exc
    if len(content) > MOBILE_UPLOAD_LIMIT_BYTES:
        raise HTTPException(status_code=413, detail="Dosya çok büyük")
    upload_dir = _mobile_store_path().parent / "mobile_uploads" / device_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    target = upload_dir / filename
    target.write_bytes(content)
    store = _load_mobile_store()
    item = {"device_id": device_id, "filename": filename, "path": str(target), "bytes": len(content), "timestamp": time.time()}
    store["files"] = [item] + store.get("files", [])[:159]
    _save_mobile_store(store)
    return {"success": True, "file": item}


@app.post("/api/mobile/screen/analyze")
async def mobile_screen_analyze(request: Request):
    body = await _json_dict(request)
    device_id = str(body.get("device_id") or "")
    secret = str(body.get("secret") or "")
    if not _authenticate_mobile_device(device_id, secret):
        raise HTTPException(status_code=401, detail="Cihaz doğrulaması başarısız")
    prompt = str(body.get("prompt") or body.get("transcript") or "")[:2000]
    screenshot_b64 = str(body.get("screenshot_b64") or "")
    image_mime = str(body.get("image_mime") or "image/png")
    if not prompt:
        raise HTTPException(status_code=400, detail="Komut gerekli")
    try:
        raw = base64.b64decode(screenshot_b64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Ekran görüntüsü Base64 verisi geçersiz") from exc
    if len(raw) > MOBILE_UPLOAD_LIMIT_BYTES:
        raise HTTPException(status_code=413, detail="Ekran görüntüsü çok büyük")
    result = _gemini_screen_analysis(prompt, screenshot_b64, image_mime)
    await _broadcast_mobile(device_id, {"type": "screen_analysis", "prompt": prompt, "result": result})
    return result


@app.get("/api/mobile/chat/history")
async def mobile_chat_history(device_id: str = "", secret: str = ""):
    if not _authenticate_mobile_device(device_id, secret):
        raise HTTPException(status_code=401, detail="Cihaz doğrulaması başarısız")
    if not CHAT_HISTORY_LOADED:
        return {"version": 1, "active_chat_id": "", "sessions": [], "error": "Sohbet geçmişi deposu kullanılamıyor"}
    return load_chat_history()


@app.post("/api/mobile/chat/history")
async def mobile_chat_history_update(request: Request):
    body = await _json_dict(request)
    device_id = str(body.get("device_id") or "")
    secret = str(body.get("secret") or "")
    if not _authenticate_mobile_device(device_id, secret):
        raise HTTPException(status_code=401, detail="Cihaz doğrulaması başarısız")
    if not CHAT_HISTORY_LOADED:
        return {"success": False, "error": "Sohbet geçmişi deposu kullanılamıyor"}
    payload = body.get("history") if isinstance(body.get("history"), dict) else body
    history = merge_chat_history(payload)
    await _broadcast_mobile(device_id, {"type": "chat_history_updated", "updated_at": history.get("updated_at")})
    return {"success": True, "history": history}


@app.post("/api/security/panic")
async def security_panic(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    return _panic_payload(body if isinstance(body, dict) else {})


@app.get("/api/screen-pilot/status")
async def screen_pilot_status():
    if not (FEATURE_MODULES_LOADED and screen_pilot):
        return {"success": False, "available": False, "error": "Ekran Pilotu modülü yüklü değil"}
    return screen_pilot.status()


@app.post("/api/screen-pilot/capture")
async def screen_pilot_capture(request: Request):
    if not (FEATURE_MODULES_LOADED and screen_pilot):
        return {"success": False, "error": "Ekran Pilotu modülü yüklü değil"}
    body = await _json_dict(request)
    include_image = bool(body.get("include_image"))
    result = screen_pilot.capture(delay_sec=float(body.get("delay_sec") or 0))
    if not include_image:
        result.pop("image_b64", None)
    return result


@app.post("/api/screen-pilot/run")
async def screen_pilot_run(request: Request):
    if not (FEATURE_MODULES_LOADED and screen_pilot):
        return {"success": False, "error": "Ekran Pilotu modülü yüklü değil"}
    body = await _json_dict(request)
    prompt = str(body.get("prompt") or body.get("text") or "").strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Komut gerekli")
    execute = bool(body.get("execute", True))
    delay_sec = float(body.get("delay_sec") if body.get("delay_sec") is not None else 4)
    return await asyncio.to_thread(screen_pilot.run, prompt, execute, delay_sec)


@app.post("/api/screen-pilot/loop")
async def screen_pilot_loop(request: Request):
    if not (FEATURE_MODULES_LOADED and screen_pilot):
        return {"success": False, "error": "Ekran Pilotu modülü yüklü değil"}
    body = await _json_dict(request)
    prompt = str(body.get("prompt") or body.get("text") or "").strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Komut gerekli")
    cycles = int(body.get("cycles") or 3)
    interval_sec = float(body.get("interval_sec") if body.get("interval_sec") is not None else 2.0)
    execute = bool(body.get("execute", True))
    if bool(body.get("verify_each_action", True)):
        task_id = str(body.get("task_id") or "").strip()
        target_video_url = ""
        youtube_task = parse_youtube_sequence(prompt) if parse_youtube_sequence else None
        if youtube_task and youtube_task.get("open_first"):
            query = str(youtube_task.get("query") or "").strip()
            screen_pilot.update_task_progress(task_id, "searching_video", f"YouTube’da “{query}” için ilk video bağlantısını buluyor…", 1, 5)
            try:
                video_id = await asyncio.to_thread(resolve_youtube_video_id, query)
                if video_id:
                    target_video_url = f"https://www.youtube.com/watch?v={urllib.parse.quote(video_id)}"
                else:
                    screen_pilot.update_task_progress(task_id, "fallback", "Video bağlantısı bulunamadı; ekrandan YouTube aramasına geçiyor…", 1, 5)
            except Exception:
                screen_pilot.update_task_progress(task_id, "fallback", "Video araması yanıt vermedi; ekrandan YouTube aramasına geçiyor…", 1, 5)
        return await asyncio.to_thread(
            screen_pilot.run_verified, prompt, max(cycles, 8), interval_sec or 2.0, execute, task_id, target_video_url
        )
    return await asyncio.to_thread(screen_pilot.run_loop, prompt, cycles, interval_sec, execute)


@app.get("/api/screen-pilot/progress/{task_id}")
async def screen_pilot_progress(task_id: str):
    if not (FEATURE_MODULES_LOADED and screen_pilot):
        return {"success": False, "error": "Ekran Pilotu modülü yüklü değil"}
    return screen_pilot.get_task_progress(task_id)


@app.post("/api/screen-pilot/admin/restart")
async def screen_pilot_admin_restart(request: Request):
    if not (FEATURE_MODULES_LOADED and screen_pilot):
        return {"success": False, "error": "Ekran Pilotu modülü yüklü değil"}
    body = await _json_dict(request)
    return screen_pilot.restart_as_admin(exit_current=bool(body.get("exit_current", True)))


@app.get("/api/gemini-live/status")
async def gemini_live_status(after_id: int = 0):
    if not (GEMINI_LIVE_LOADED and gemini_live_agent):
        return {"available": False, "active": False, "error": "Gemini Live ekran ajanı kullanılamıyor."}
    return {"available": True, **gemini_live_agent.status(after_id)}


@app.post("/api/gemini-live/start")
async def gemini_live_start(request: Request):
    if not (GEMINI_LIVE_LOADED and gemini_live_agent):
        raise HTTPException(status_code=503, detail="Gemini Live ekran ajanı kullanılamıyor.")
    body = await _json_dict(request)
    try:
        return {
            "success": True,
            **await gemini_live_agent.start(
                str(body.get("text") or ""),
                wait_for_command=bool(body.get("wait_for_command")),
            ),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)[:500])


@app.post("/api/gemini-live/input")
async def gemini_live_input(request: Request):
    if not (GEMINI_LIVE_LOADED and gemini_live_agent):
        raise HTTPException(status_code=503, detail="Gemini Live ekran ajanı kullanılamıyor.")
    body = await _json_dict(request)
    result = await gemini_live_agent.submit_text(str(body.get("text") or ""))
    if not result.get("success"):
        raise HTTPException(status_code=409, detail=str(result.get("error") or "Live oturumu etkin değil."))
    return result


@app.post("/api/gemini-live/stop")
async def gemini_live_stop():
    if not (GEMINI_LIVE_LOADED and gemini_live_agent):
        return {"success": False, "error": "Gemini Live ekran ajanı kullanılamıyor."}
    return {"success": True, **await gemini_live_agent.stop()}


@app.post("/api/gemini-live/sleep")
async def gemini_live_sleep():
    if not (GEMINI_LIVE_LOADED and gemini_live_agent):
        raise HTTPException(status_code=503, detail="Gemini Live ekran ajanı kullanılamıyor.")
    return {"success": True, **gemini_live_agent.set_sleep_mode(True, reason="api_manual")}


@app.post("/api/gemini-live/wake")
async def gemini_live_wake():
    if not (GEMINI_LIVE_LOADED and gemini_live_agent):
        raise HTTPException(status_code=503, detail="Gemini Live ekran ajanı kullanılamıyor.")
    return {"success": True, **gemini_live_agent.set_sleep_mode(False, reason="api_manual")}


@app.post("/api/gemini-live/approve")
async def gemini_live_approve(request: Request):
    if not (GEMINI_LIVE_LOADED and gemini_live_agent):
        raise HTTPException(status_code=503, detail="Gemini Live ekran ajanı kullanılamıyor.")
    body = await _json_dict(request)
    result = gemini_live_agent.resolve_approval(str(body.get("id") or ""), bool(body.get("approved")))
    if not result.get("success"):
        raise HTTPException(status_code=409, detail=str(result.get("error") or "Onay isteği sona ermiş."))
    return result


@app.get("/api/hid/schema")
async def hid_schema():
    from hid_executor import build_hid_contract_spec

    return build_hid_contract_spec()


@app.post("/api/hid/execute")
async def hid_execute(request: Request):
    from hid_executor import execute_hid_plan

    body = await _json_dict(request)
    plan = body.get("plan") if isinstance(body.get("plan"), dict) else body
    confirmed = bool(body.get("confirmed", False))
    dry_run = bool(body.get("dry_run", False))
    honor_delays = bool(body.get("honor_delays", True))
    ground_local = bool(body.get("ground_local", False))
    return await asyncio.to_thread(
        execute_hid_plan,
        plan,
        confirmed=confirmed,
        dry_run=dry_run,
        honor_delays=honor_delays,
        ground_local=ground_local,
    )


@app.post("/api/hid/plan")
async def hid_plan(request: Request):
    from hid_executor import execute_hid_plan, plan_hid_v21

    body = await _json_dict(request)
    intent = str(body.get("intent") or body.get("prompt") or "").strip()
    if not intent:
        raise HTTPException(status_code=400, detail="intent required")
    planned = await asyncio.to_thread(plan_hid_v21, intent)
    if not planned.get("success") or not body.get("execute"):
        return planned
    if planned.get("requires_confirmation") and not body.get("confirmed"):
        return {**planned, "executed": False, "blocked": True, "error": "confirmation_required"}
    exec_res = await asyncio.to_thread(
        execute_hid_plan,
        planned["plan"],
        confirmed=bool(body.get("confirmed", False)),
        ground_local=bool(body.get("ground_local", False)),
    )
    return {**planned, "executed": True, "execution": exec_res}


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


@app.get("/api/integrations/telegram/status")
async def integrations_telegram_status():
    if not (TELEGRAM_BRIDGE_LOADED and telegram_bridge):
        return {"success": False, "available": False, "error": "Telegram bridge unavailable"}
    return {"success": True, "available": True, **telegram_bridge.status()}


@app.post("/api/integrations/telegram/config")
async def integrations_telegram_config(request: Request):
    if not (TELEGRAM_BRIDGE_LOADED and telegram_bridge):
        return {"success": False, "available": False, "error": "Telegram bridge unavailable"}
    body = await _json_dict(request)
    token = body.get("token") if "token" in body else None
    enabled = body.get("enabled") if "enabled" in body else None
    allowed_chat_ids = body.get("allowed_chat_ids") if "allowed_chat_ids" in body else None
    notify_on_startup = body.get("notify_on_startup") if "notify_on_startup" in body else None
    status_payload = telegram_bridge.configure(
        token=str(token) if token is not None else None,
        enabled=bool(enabled) if enabled is not None else None,
        allowed_chat_ids=[str(x) for x in allowed_chat_ids] if isinstance(allowed_chat_ids, list) else None,
        notify_on_startup=bool(notify_on_startup) if notify_on_startup is not None else None,
    )
    if CAPABILITY_HUB_LOADED and capability_hub:
        capability_hub.update_integrations({"telegram": {"enabled": bool(status_payload.get("enabled"))}})
    return {"success": True, "available": True, **status_payload}


@app.post("/api/integrations/telegram/pair")
async def integrations_telegram_pair():
    if not (TELEGRAM_BRIDGE_LOADED and telegram_bridge):
        return {"success": False, "available": False, "error": "Telegram bridge unavailable"}
    return {"success": True, "available": True, **telegram_bridge.generate_pair_code()}


@app.post("/api/integrations/telegram/unpair")
async def integrations_telegram_unpair(request: Request):
    if not (TELEGRAM_BRIDGE_LOADED and telegram_bridge):
        return {"success": False, "available": False, "error": "Telegram bridge unavailable"}
    body = await _json_dict(request)
    return {"success": True, "available": True, **telegram_bridge.unpair_chat(str(body.get("chat_id") or ""))}


@app.post("/api/integrations/telegram/send")
async def integrations_telegram_send(request: Request):
    body = await request.json()
    token = str(body.get("token") or "")
    if not token and TELEGRAM_BRIDGE_LOADED and telegram_bridge:
        token = telegram_bridge.get_token()
    chat_id = str(body.get("chat_id") or "")
    if not chat_id and TELEGRAM_BRIDGE_LOADED and telegram_bridge:
        allowed = telegram_bridge.status().get("allowed_chat_ids") or []
        if allowed:
            chat_id = str(allowed[0])
    return _capability_or_503().telegram_send(
        token=token,
        chat_id=chat_id,
        text=str(body.get("text") or ""),
    )


@app.post("/api/integrations/whatsapp/link")
async def integrations_whatsapp_link(request: Request):
    body = await request.json()
    return _capability_or_503().whatsapp_link(phone=str(body.get("phone") or ""), text=str(body.get("text") or ""))


@app.get("/api/integrations/whatsapp/status")
async def integrations_whatsapp_status():
    if not (WHATSAPP_AUTOMATION_LOADED and whatsapp_automation):
        return {"success": False, "available": False, "error": "WhatsApp automation unavailable"}
    return {"success": True, "available": True, **whatsapp_automation.status()}


@app.post("/api/integrations/whatsapp/send")
async def integrations_whatsapp_send(request: Request):
    if not (WHATSAPP_AUTOMATION_LOADED and whatsapp_automation):
        return {"success": False, "error": "WhatsApp automation unavailable"}
    body = await request.json()
    result = whatsapp_automation.send_message(
        phone=str(body.get("phone") or ""),
        contact=str(body.get("contact") or ""),
        text=str(body.get("text") or body.get("message") or ""),
        prefer_desktop=bool(body.get("prefer_desktop", True)),
        background=bool(body.get("background", True)),
        auto_send=bool(body.get("auto_send", _owner_mode_enabled())),
        dry_run=bool(body.get("dry_run", False)),
    )
    if SERVICES_LOADED:
        status = "success" if result.get("success") else "fail"
        ActionLog().add("system", f"WhatsApp message automation: {result.get('mode', 'unknown')}", status, "user")
    return result


@app.get("/api/integrations/steam/status")
async def integrations_steam_status():
    if not (ADVANCED_MODULES_LOADED and steam_adapter):
        return err("Steam adapter unavailable")
    return ok(steam_adapter.status())


@app.post("/api/integrations/steam/open")
async def integrations_steam_open(request: Request):
    if not (ADVANCED_MODULES_LOADED and steam_adapter):
        return err("Steam adapter unavailable")
    body = await _json_dict(request)
    result = steam_adapter.launch(name=str(body.get("name") or ""), appid=str(body.get("appid") or ""))
    if SERVICES_LOADED:
        ActionLog().add("system", f"Steam launch requested: {result.get('appid') or body.get('name')}", "success" if result.get("success") else "fail", "user")
    return ok(result, "steam_launch_requested") if result.get("success") else err(result.get("error", "steam_launch_failed"), result)


@app.post("/api/integrations/steam/install")
async def integrations_steam_install(request: Request):
    if not (ADVANCED_MODULES_LOADED and steam_adapter):
        return err("Steam adapter unavailable")
    body = await _json_dict(request)
    result = steam_adapter.install(name=str(body.get("name") or ""), appid=str(body.get("appid") or ""))
    if SERVICES_LOADED:
        ActionLog().add("system", f"Steam install requested: {result.get('appid') or body.get('name')}", "success" if result.get("success") else "fail", "user")
    return ok(result, "steam_install_requested") if result.get("success") else err(result.get("error", "steam_install_failed"), result)


@app.get("/api/integrations/spotify/status")
async def integrations_spotify_status():
    if not (ADVANCED_MODULES_LOADED and spotify_adapter):
        return err("Spotify adapter unavailable")
    return ok(spotify_adapter.status())


@app.post("/api/integrations/spotify/open")
async def integrations_spotify_open(request: Request):
    if not (ADVANCED_MODULES_LOADED and spotify_adapter):
        return err("Spotify adapter unavailable")
    body = await _json_dict(request)
    try:
        result = spotify_adapter.play_search(str(body.get("query") or ""), background=bool(body.get("background", True)))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if SERVICES_LOADED:
        ActionLog().add("system", f"Spotify search requested: {result.get('query')}", "success" if result.get("success") else "fail", "user")
    return ok(result, "spotify_open_requested") if result.get("success") else err(result.get("error", "spotify_open_failed"), result)


@app.post("/api/integrations/open-app")
async def integrations_open_app(request: Request):
    if not (ADVANCED_MODULES_LOADED and open_app):
        return err("App adapter unavailable")
    body = await _json_dict(request)
    try:
        result = open_app(str(body.get("name") or ""), browser=bool(body.get("browser", False)))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return ok(result, "app_open_requested") if result.get("success") else err(result.get("error", "app_open_failed"), result)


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
        return {"first_run_done": True, "error": "Ayar deposu kullanılamıyor"}
    return load_settings(include_secrets=True)


@app.post("/api/settings")
async def api_settings_update(request: Request):
    if not SETTINGS_LOADED:
        return {"success": False, "error": "Ayar deposu kullanılamıyor"}
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Ayar içeriği nesne olmalı")
    return {"success": True, "settings": update_settings(body)}


@app.get("/api/owner-mode/status")
async def api_owner_mode_status():
    return ok(_owner_mode_status())


@app.post("/api/owner-mode")
async def api_owner_mode_update(request: Request):
    if not SETTINGS_LOADED:
        return err("Ayar deposu kullanılamıyor")
    body = await request.json()
    enabled = bool((body or {}).get("enabled", True))
    patch = {
        "features": {
            "owner_mode_enabled": enabled,
            "confirm_high_risk_actions": False if enabled else bool((body or {}).get("confirm_high_risk_actions", True)),
        }
    }
    update_settings(patch)
    if SERVICES_LOADED:
        ActionLog().add("system", f"Sahip Modu {'açıldı' if enabled else 'kapatıldı'}.", "success", "user")
    return ok(_owner_mode_status(), "owner_mode_updated")


@app.get("/api/owner-helper/status")
async def api_owner_helper_status():
    if not (ADVANCED_MODULES_LOADED and owner_helper):
        return err("Sahip Yardımcısı kullanılamıyor")
    return ok(owner_helper.status())


@app.post("/api/owner-helper/install")
async def api_owner_helper_install():
    if not (ADVANCED_MODULES_LOADED and owner_helper):
        return err("Sahip Yardımcısı kullanılamıyor")
    result = owner_helper.install_task()
    if SERVICES_LOADED:
        ActionLog().add("system", "Sahip Yardımcısı kurulum isteği gönderildi.", "success" if result.get("success") else "fail", "user")
    return ok(result, "owner_helper_install_finished") if result.get("success") else err(result.get("error", "owner_helper_install_failed"), result)


@app.post("/api/owner-helper/run")
async def api_owner_helper_run():
    if not (ADVANCED_MODULES_LOADED and owner_helper):
        return err("Sahip Yardımcısı kullanılamıyor")
    result = owner_helper.run_task()
    if SERVICES_LOADED:
        ActionLog().add("system", "Sahip Yardımcısı çalıştırma isteği gönderildi.", "success" if result.get("success") else "fail", "user")
    return ok(result, "owner_helper_run_finished") if result.get("success") else err(result.get("error", "owner_helper_run_failed"), result)


@app.get("/api/living/status")
async def api_living_status():
    if not (ADVANCED_MODULES_LOADED and living_jarvis):
        return err("Canlı JARWIS kullanılamıyor")
    return ok(living_jarvis.status())


@app.get("/api/living/events")
async def api_living_events(limit: int = 50):
    if not (ADVANCED_MODULES_LOADED and living_jarvis):
        return err("Canlı JARWIS kullanılamıyor")
    return ok(living_jarvis.events(limit=limit))


@app.delete("/api/living/events")
async def api_living_events_clear():
    if not (ADVANCED_MODULES_LOADED and living_jarvis):
        return err("Canlı JARWIS kullanılamıyor")
    return ok(living_jarvis.clear(), "living_events_cleared")


@app.post("/api/living/policy")
async def api_living_policy(request: Request):
    if not (ADVANCED_MODULES_LOADED and living_jarvis):
        return err("Canlı JARWIS kullanılamıyor")
    return ok(living_jarvis.update_policy(await _json_dict(request)), "living_policy_updated")


@app.get("/api/rollback")
async def api_rollback_list(limit: int = 40):
    if not (ADVANCED_MODULES_LOADED and rollback_manager):
        return err("Geri alma kullanılamıyor")
    return ok(rollback_manager.list(limit=limit))


@app.post("/api/rollback/undo")
async def api_rollback_undo(request: Request):
    if not (ADVANCED_MODULES_LOADED and rollback_manager):
        return err("Geri alma kullanılamıyor")
    body = await _json_dict(request)
    entry_id = str(body.get("id") or body.get("entry_id") or "")
    if not entry_id:
        items = rollback_manager.list(limit=1).get("items") or []
        entry_id = str((items[0] if items else {}).get("id") or "")
    if not entry_id:
        return err("rollback_entry_required")
    result = rollback_manager.undo(entry_id)
    if SERVICES_LOADED:
        ActionLog().add("system", f"Rollback undo: {entry_id}", "success" if result.get("success") else "fail", "user")
    return ok(result, "rollback_undo_finished") if result.get("success") else err(result.get("error", "rollback_failed"), result)


@app.get("/api/pc/health")
async def api_pc_health():
    if not (ADVANCED_MODULES_LOADED and pc_health_monitor):
        return err("PC sağlık izleyicisi kullanılamıyor")
    return ok(pc_health_monitor.score(), "pc_health_ready")


@app.get("/api/process/dependency-map")
async def api_process_dependency_map(limit: int = 220):
    if not (ADVANCED_MODULES_LOADED and process_dependency_map):
        return err("Süreç bağımlılık haritası kullanılamıyor")
    return ok(process_dependency_map.map(limit=limit), "process_map_ready")


@app.get("/api/files/cleaner/scan")
async def api_file_cleaner_scan(path: str = "", limit: int = 60, duplicates: bool = True):
    if not (ADVANCED_MODULES_LOADED and smart_file_cleaner):
        return err("Akıllı dosya temizleyici kullanılamıyor")
    return ok(smart_file_cleaner.scan(root=path, limit=limit, include_duplicates=duplicates), "file_scan_ready")


@app.get("/api/files/cleaner/unused")
async def api_file_cleaner_unused(days: int = 20, min_size_mb: float = 50, limit: int = 80, roots: str = "", empty: bool = True):
    if not (ADVANCED_MODULES_LOADED and smart_file_cleaner):
        return err("Akıllı dosya temizleyici kullanılamıyor")
    root_list = [part.strip() for part in str(roots or "").split(",") if part.strip()]
    result = await asyncio.to_thread(
        smart_file_cleaner.scan_unused,
        roots=root_list or None,
        days_unused=days,
        min_size_mb=min_size_mb,
        limit=limit,
        include_empty=empty,
    )
    return ok(result, "unused_file_scan_ready")


async def _unused_file_report_response(body: dict[str, Any]):
    if not (ADVANCED_MODULES_LOADED and smart_file_cleaner):
        return err("Akıllı dosya temizleyici kullanılamıyor")
    raw_roots = body.get("roots")
    roots = raw_roots if isinstance(raw_roots, (list, str)) else None
    result = await asyncio.to_thread(
        smart_file_cleaner.write_unused_report,
        roots=roots,
        days_unused=body.get("days_unused", body.get("days", 20)),
        min_size_mb=body.get("min_size_mb", body.get("min_mb", 50)),
        limit=body.get("limit", 120),
        include_empty=bool(body.get("include_empty", True)),
        target_path=str(body.get("target_path") or ""),
    )
    if SERVICES_LOADED:
        summary = result.get("scan", {}).get("summary", {}) if isinstance(result.get("scan"), dict) else {}
        ActionLog().add(
            "system",
            f"Kullanılmayan dosya raporu oluşturuldu: {summary.get('candidate_count', 0)} aday",
            "success" if result.get("success") else "fail",
            "user",
        )
    return ok(result, "unused_file_report_ready") if result.get("success") else err("unused_file_report_failed", result)


@app.get("/api/files/cleaner/unused-report")
async def api_file_cleaner_unused_report_get(
    days: int = 20,
    min_mb: float = 50,
    min_size_mb: float | None = None,
    limit: int = 120,
    empty: bool = True,
    roots: str = "",
):
    return await _unused_file_report_response(
        {
            "days": days,
            "min_mb": min_size_mb if min_size_mb is not None else min_mb,
            "limit": limit,
            "include_empty": empty,
            "roots": roots,
        }
    )


@app.post("/api/files/cleaner/unused-report")
async def api_file_cleaner_unused_report(request: Request):
    return await _unused_file_report_response(await _json_dict(request))


@app.post("/api/files/cleaner/quarantine")
async def api_file_cleaner_quarantine(request: Request):
    if not (ADVANCED_MODULES_LOADED and smart_file_cleaner):
        return err("Akıllı dosya temizleyici kullanılamıyor")
    body = await _json_dict(request)
    paths = body.get("paths") if isinstance(body.get("paths"), list) else []
    result = smart_file_cleaner.quarantine([str(item) for item in paths], dry_run=bool(body.get("dry_run", True)))
    if SERVICES_LOADED:
        ActionLog().add("system", f"Dosya karantina isteği: {len(paths)} dosya", "success" if result.get("success") else "fail", "user")
    return ok(result, "file_quarantine_finished") if result.get("success") else err("file_quarantine_failed", result)


@app.post("/api/files/cleaner/temp")
async def api_file_cleaner_temp(request: Request):
    if not (ADVANCED_MODULES_LOADED and smart_file_cleaner):
        return err("Akıllı dosya temizleyici kullanılamıyor")
    body = await _json_dict(request)
    result = smart_file_cleaner.clean_temp(dry_run=bool(body.get("dry_run", True)), max_files=int(body.get("max_files") or 500))
    if SERVICES_LOADED:
        ActionLog().add("system", f"Temp temizleyici {'simüle edildi' if result.get('dry_run') else 'uygulandı'}: {result.get('freed_mb')} MB", "success", "user")
    return ok(result, "temp_cleaner_finished")


@app.get("/api/files/cleaner/quarantine")
async def api_file_cleaner_quarantine_list(limit: int = 50):
    if not (ADVANCED_MODULES_LOADED and smart_file_cleaner):
        return err("Akıllı dosya temizleyici kullanılamıyor")
    return ok(smart_file_cleaner.quarantine_list(limit=limit), "quarantine_list_ready")


@app.post("/api/files/cleaner/restore")
async def api_file_cleaner_restore(request: Request):
    if not (ADVANCED_MODULES_LOADED and smart_file_cleaner):
        return err("Akıllı dosya temizleyici kullanılamıyor")
    body = await _json_dict(request)
    result = smart_file_cleaner.restore(str(body.get("id") or ""))
    return ok(result, "file_restored") if result.get("success") else err(result.get("error", "restore_failed"), result)


@app.get("/api/knowledge/stats")
async def api_knowledge_stats():
    if not (ADVANCED_MODULES_LOADED and knowledge_base):
        return err("Bilgi kasası kullanılamıyor")
    return ok(knowledge_base.stats(), "knowledge_stats_ready")


@app.post("/api/knowledge/index")
async def api_knowledge_index(request: Request):
    if not (ADVANCED_MODULES_LOADED and knowledge_base):
        return err("Bilgi kasası kullanılamıyor")
    body = await _json_dict(request)
    roots = body.get("roots") if isinstance(body.get("roots"), list) else None
    result = knowledge_base.index(roots=[str(item) for item in roots] if roots else None, reset=bool(body.get("reset", False)))
    if SERVICES_LOADED:
        ActionLog().add("system", f"Bilgi kasası indekslendi: {result.get('indexed_files')} dosya", "success", "user")
    return ok(result, "knowledge_indexed")


@app.post("/api/knowledge/query")
async def api_knowledge_query(request: Request):
    if not (ADVANCED_MODULES_LOADED and knowledge_base):
        return err("Bilgi kasası kullanılamıyor")
    body = await _json_dict(request)
    try:
        result = knowledge_base.query(str(body.get("question") or body.get("query") or ""), limit=int(body.get("limit") or 8))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return ok(result, "knowledge_query_ready")


@app.get("/api/startup/items")
async def api_startup_items():
    if not (ADVANCED_MODULES_LOADED and startup_optimizer):
        return err("Başlangıç iyileştirici kullanılamıyor")
    return ok(startup_optimizer.list_items(), "startup_items_ready")


@app.post("/api/startup/item")
async def api_startup_item_update(request: Request):
    if not (ADVANCED_MODULES_LOADED and startup_optimizer):
        return err("Başlangıç iyileştirici kullanılamıyor")
    body = await _json_dict(request)
    result = startup_optimizer.set_enabled(str(body.get("id") or ""), enabled=bool(body.get("enabled", False)), dry_run=bool(body.get("dry_run", True)))
    if SERVICES_LOADED:
        ActionLog().add("system", f"Başlangıç öğesi güncellendi: {body.get('id')}", "success" if result.get("success") else "fail", "user")
    return ok(result, "startup_item_updated") if result.get("success") else err(result.get("error", "startup_update_failed"), result)


@app.get("/api/freeze/scan")
async def api_freeze_scan():
    if not (ADVANCED_MODULES_LOADED and freeze_rescue):
        return err("Donma kurtarıcı kullanılamıyor")
    return ok(freeze_rescue.scan(), "freeze_scan_ready")


@app.post("/api/freeze/rescue")
async def api_freeze_rescue(request: Request):
    if not (ADVANCED_MODULES_LOADED and freeze_rescue):
        return err("Donma kurtarıcı kullanılamıyor")
    body = await _json_dict(request)
    result = freeze_rescue.rescue(pid=int(body.get("pid") or 0), action=str(body.get("action") or "terminate"), dry_run=bool(body.get("dry_run", True)))
    if SERVICES_LOADED:
        ActionLog().add("system", f"Donma kurtarıcı: {body.get('pid')} {body.get('action')}", "success" if result.get("success") else "fail", "user")
    return ok(result, "freeze_rescue_finished") if result.get("success") else err(result.get("error", "freeze_rescue_failed"), result)


@app.post("/api/browser-task/run")
async def api_browser_task_run(request: Request):
    if not (ADVANCED_MODULES_LOADED and browser_task_agent):
        return err("Tarayıcı görev ajanı kullanılamıyor")
    body = await _json_dict(request)
    try:
        result = browser_task_agent.run(str(body.get("text") or body.get("prompt") or ""), background=bool(body.get("background", True)), dry_run=bool(body.get("dry_run", False)))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if SERVICES_LOADED:
        ActionLog().add("system", f"Tarayıcı görevi: {result.get('action', {}).get('url', '')}", "success" if result.get("success") else "fail", "user")
    return ok(result, "browser_task_finished") if result.get("success") else err("browser_task_failed", result)


@app.post("/api/task-chain/plan")
async def api_task_chain_plan(request: Request):
    if not (ADVANCED_MODULES_LOADED and task_chain_manager):
        return err("Görev zinciri yöneticisi kullanılamıyor")
    body = await _json_dict(request)
    try:
        return ok(task_chain_manager.plan(str(body.get("text") or body.get("prompt") or "")), "task_chain_planned")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/task-chain/simulate")
async def api_task_chain_simulate(request: Request):
    if not (ADVANCED_MODULES_LOADED and task_chain_manager):
        return err("Görev zinciri yöneticisi kullanılamıyor")
    body = await _json_dict(request)
    try:
        return ok(task_chain_manager.simulate(str(body.get("text") or body.get("prompt") or "")), "task_chain_simulated")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/plugins")
async def api_plugins():
    if not (ADVANCED_MODULES_LOADED and plugin_registry):
        return err("Eklenti kaydı kullanılamıyor")
    return ok(plugin_registry.list(), "plugins_ready")


@app.post("/api/plugins/{plugin_id}/enabled")
async def api_plugin_enabled(plugin_id: str, request: Request):
    if not (ADVANCED_MODULES_LOADED and plugin_registry):
        return err("Eklenti kaydı kullanılamıyor")
    body = await _json_dict(request)
    result = plugin_registry.set_enabled(plugin_id, bool(body.get("enabled", True)))
    return ok(result, "plugin_updated") if result.get("success") else err(result.get("error", "plugin_update_failed"), result)


@app.post("/api/settings/first-run/complete")
async def api_settings_first_run_complete():
    if not SETTINGS_LOADED:
        return {"success": False, "error": "Ayar deposu kullanılamıyor"}
    return {"success": True, "settings": mark_first_run_done()}


@app.get("/api/i18n")
async def api_i18n():
    if not SERVICES_LOADED:
        return err("Servis yardımcıları kullanılamıyor")
    return ok({"keys": load_i18n(), "ui_cache": load_i18n_ui_cache()})


@app.post("/api/i18n/auto-translate")
async def api_i18n_auto_translate(request: Request):
    if not SERVICES_LOADED:
        return err("Servis yardımcıları kullanılamıyor")
    body = await _json_dict(request)
    language = str(body.get("language") or "").strip()[:16]
    strings = body.get("strings") if isinstance(body.get("strings"), list) else []
    unique: list[str] = []
    seen: set[str] = set()
    for value in strings:
        text = re.sub(r"\s+", " ", str(value or "").strip())[:300]
        if not text or text in seen:
            continue
        seen.add(text)
        unique.append(text)
        if len(unique) >= 180:
            break
    if not language or not unique:
        return ok({"language": language, "translations": {}})
    cached = load_i18n_ui_cache().get(language, {})
    missing = [text for text in unique if text not in cached]
    if not missing:
        return ok({"language": language, "translations": cached, "cached": True})
    try:
        from ai_client import generate_text

        prompt = (
            "Translate these JARWIS OMEGA desktop application UI strings from Turkish into "
            f"language code {language}. Keep product names, keyboard shortcuts, file extensions, "
            "API/model names, placeholders, numbers, and emoji unchanged. Return only a compact "
            "JSON object whose keys are the exact original strings and values are the translations.\n\n"
            + json.dumps(missing, ensure_ascii=False)
        )
        raw = await asyncio.to_thread(
            generate_text,
            "You are a professional software localization engine. Output strict JSON only.",
            prompt,
            45,
            "translation",
        )
        match = re.search(r"\{[\s\S]*\}", raw or "")
        translations = json.loads(match.group(0) if match else raw)
        if not isinstance(translations, dict):
            raise ValueError("translation_payload_not_object")
        saved = save_i18n_ui_pack(language, translations)
        return ok({"language": language, "translations": saved, "cached": False})
    except Exception as exc:
        saved = save_i18n_ui_pack(language, cached)
        return err("Dil paketi hazırlanamadı", {"language": language, "translations": saved, "error": str(exc)})


def _feature_or_503(name: str):
    if not FEATURE_MODULES_LOADED:
        raise HTTPException(status_code=503, detail="Özellik modülleri kullanılamıyor")
    obj = globals().get(name)
    if obj is None:
        raise HTTPException(status_code=503, detail=f"{name} kullanılamıyor")
    return obj


@app.post("/focus/start")
@app.post("/api/focus/start")
async def api_focus_start(request: Request):
    body = await _json_dict(request)
    result = _feature_or_503("focus_manager").start(body)
    if SERVICES_LOADED:
        ActionLog().add("system", "Odak oturumu başladı.", "success" if result.get("started") else "skipped", "user")
        if result.get("started"):
            NotificationCenter().push("Odak Modu başladı.", "focus", result)
    return ok(result, "focus_started" if result.get("started") else "focus_not_started")


@app.post("/focus/pause")
@app.post("/api/focus/pause")
async def api_focus_pause():
    return ok(_feature_or_503("focus_manager").pause(), "focus_pause_toggled")


@app.post("/focus/stop")
@app.post("/api/focus/stop")
async def api_focus_stop():
    result = _feature_or_503("focus_manager").stop(interrupted=True)
    if SERVICES_LOADED:
        ActionLog().add("system", "Odak oturumu durdu.", "success", "user")
    return ok(result, "focus_stopped")


@app.get("/focus/status")
@app.get("/api/focus/status")
async def api_focus_status():
    return ok(_feature_or_503("focus_manager").status())


@app.get("/focus/history")
@app.get("/api/focus/history")
async def api_focus_history():
    return ok({"sessions": _feature_or_503("focus_manager").history()})


@app.get("/focus/blocklist")
@app.get("/api/focus/blocklist")
async def api_focus_blocklist_get():
    return ok({"blocklist": _feature_or_503("focus_manager").blocklist()})


@app.post("/focus/blocklist")
@app.post("/api/focus/blocklist")
async def api_focus_blocklist_update(request: Request):
    return ok(_feature_or_503("focus_manager").update_blocklist(await _json_dict(request)), "focus_blocklist_updated")


@app.get("/clipboard/history")
@app.get("/api/clipboard/history")
async def api_clipboard_history():
    return ok({"entries": _feature_or_503("clipboard_manager").history()})


@app.post("/clipboard/copy/{entry_id}")
@app.post("/api/clipboard/copy/{entry_id}")
async def api_clipboard_copy(entry_id: str):
    result = _feature_or_503("clipboard_manager").copy(entry_id)
    return ok(result, "clipboard_copied" if result.get("copied") else "clipboard_copy_failed")


@app.post("/clipboard/pin/{entry_id}")
@app.post("/api/clipboard/pin/{entry_id}")
async def api_clipboard_pin(entry_id: str):
    return ok(_feature_or_503("clipboard_manager").toggle_pin(entry_id), "clipboard_pin_toggled")


@app.delete("/clipboard/entry/{entry_id}")
@app.delete("/api/clipboard/entry/{entry_id}")
async def api_clipboard_delete(entry_id: str):
    return ok(_feature_or_503("clipboard_manager").delete(entry_id), "clipboard_entry_deleted")


@app.delete("/clipboard/clear")
@app.delete("/api/clipboard/clear")
async def api_clipboard_clear():
    return ok(_feature_or_503("clipboard_manager").clear_unpinned(), "clipboard_unpinned_cleared")


@app.post("/clipboard/ai-action")
@app.post("/api/clipboard/ai-action")
async def api_clipboard_ai_action(request: Request):
    body = await _json_dict(request)
    result = await asyncio.to_thread(_feature_or_503("clipboard_manager").ai_action, str(body.get("entry_id") or ""), str(body.get("action") or ""))
    if not result.get("success"):
        return err(result.get("error", "clipboard_ai_failed"), result)
    return ok(result, "clipboard_ai_complete")


@app.get("/system/why-slow")
@app.get("/api/system/why-slow")
async def api_system_why_slow():
    result = await asyncio.to_thread(_feature_or_503("system_analyst").analyze_slowness)
    if SERVICES_LOADED:
        ActionLog().add("system", "Yavaşlık tanısı tamamlandı.", "success", "user")
    return ok(result, "diagnosis_complete")


@app.post("/system/apply-suggestion/{action_id}")
@app.post("/api/system/apply-suggestion/{action_id}")
async def api_system_apply_suggestion(action_id: str):
    result = _feature_or_503("system_analyst").apply_suggestion(action_id)
    if SERVICES_LOADED:
        ActionLog().add("system", f"Yavaşlık önerisi uygulandı: {action_id}", "success" if result.get("applied") else "skipped", "user")
    return ok(result, "suggestion_applied" if result.get("applied") else "suggestion_not_applied")


@app.post("/api/system/background-priority")
async def api_system_background_priority():
    if not MODULES_LOADED:
        return err("Modül yüklü değil")
    return ok({"changed": set_named_process_priority("OneDrive.exe", "below") + set_named_process_priority("msedgewebview2.exe", "below")}, "background_priority_lowered")


@app.get("/usage/today")
@app.get("/api/usage/today")
async def api_usage_today():
    return ok(_feature_or_503("usage_tracker").today())


@app.get("/usage/week")
@app.get("/api/usage/week")
async def api_usage_week():
    return ok(_feature_or_503("usage_tracker").week())


@app.get("/usage/summary")
@app.get("/api/usage/summary")
async def api_usage_summary_new(days: int = 7):
    return ok(_feature_or_503("usage_tracker").summary(days))


@app.get("/usage/categories")
@app.get("/api/usage/categories")
async def api_usage_categories(days: int = 7):
    return ok(_feature_or_503("usage_tracker").categories(days))


@app.get("/usage/insights")
@app.get("/api/usage/insights")
async def api_usage_insights(days: int = 7):
    return ok(await asyncio.to_thread(_feature_or_503("usage_tracker").insights, days), "usage_insights_ready")


@app.post("/usage/set-display-name")
@app.post("/api/usage/set-display-name")
async def api_usage_set_display_name(request: Request):
    body = await _json_dict(request)
    return ok(_feature_or_503("usage_tracker").set_display_name(str(body.get("process") or ""), str(body.get("display_name") or ""), str(body.get("category") or "Diğer"), int(body.get("daily_limit_minutes") or 0)), "usage_mapping_saved")


@app.get("/gaming/sessions")
@app.get("/api/gaming/sessions")
@app.get("/api/game/sessions")
async def api_gaming_sessions():
    return ok({"sessions": game_session_tracker().sessions()})


@app.get("/gaming/sessions/stats")
@app.get("/api/gaming/sessions/stats")
@app.get("/api/game/sessions/stats")
async def api_gaming_session_stats():
    return ok(game_session_tracker().stats())


@app.get("/scratchpad/draft")
@app.get("/api/scratchpad/draft")
async def api_scratchpad_draft():
    return ok(_feature_or_503("scratchpad_store").draft())


@app.post("/scratchpad/draft")
@app.post("/api/scratchpad/draft")
async def api_scratchpad_save_draft(request: Request):
    body = await _json_dict(request)
    return ok(_feature_or_503("scratchpad_store").save_draft(str(body.get("content") or "")), "scratch_draft_saved")


@app.delete("/scratchpad/draft")
@app.delete("/api/scratchpad/draft")
async def api_scratchpad_clear_draft():
    return ok(_feature_or_503("scratchpad_store").clear_draft(), "scratch_draft_cleared")


@app.get("/scratchpad/recent")
@app.get("/api/scratchpad/recent")
async def api_scratchpad_recent():
    return ok({"notes": _feature_or_503("scratchpad_store").recent()})


@app.post("/scratchpad/recent")
@app.post("/api/scratchpad/recent")
async def api_scratchpad_add_recent(request: Request):
    body = await _json_dict(request)
    note = _feature_or_503("scratchpad_store").add_recent(str(body.get("content") or ""))
    return ok({"note": note}, "quick_note_saved")


@app.get("/prompts")
@app.get("/api/prompts")
async def api_prompts(category: str = ""):
    return ok(_feature_or_503("prompt_library").list(category))


@app.post("/prompts")
@app.post("/api/prompts")
async def api_prompts_create(request: Request):
    try:
        prompt = _feature_or_503("prompt_library").create(await _json_dict(request))
        return ok({"prompt": prompt}, "prompt_created")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.put("/prompts/{prompt_id}")
@app.put("/api/prompts/{prompt_id}")
async def api_prompts_update(prompt_id: str, request: Request):
    try:
        prompt = _feature_or_503("prompt_library").update(prompt_id, await _json_dict(request))
        return ok({"prompt": prompt}, "prompt_updated")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/prompts/{prompt_id}")
@app.delete("/api/prompts/{prompt_id}")
async def api_prompts_delete(prompt_id: str):
    return ok(_feature_or_503("prompt_library").delete(prompt_id), "prompt_deleted")


@app.post("/prompts/{prompt_id}/use")
@app.post("/api/prompts/{prompt_id}/use")
async def api_prompts_use(prompt_id: str):
    try:
        return ok(_feature_or_503("prompt_library").use(prompt_id), "prompt_used")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/updates/check")
async def api_updates_check():
    if not SERVICES_LOADED:
        return err("Servis yardımcıları kullanılamıyor")
    try:
        result = await asyncio.to_thread(_run_update_check)
        if result.get("available"):
            NotificationCenter().push(f"Yeni sürüm mevcut (v{result.get('latest_version')}).", "update", result)
            return ok(result, "update_available")
        return ok(result, "up_to_date")
    except Exception as exc:
        _debug_log("H10", "main_link.py:api_updates_check", "failed", {"error": str(exc)})
        return err("update_check_failed", {"error": str(exc)})


@app.get("/api/backup/status")
async def api_backup_status():
    if not SERVICES_LOADED:
        return err("Servis yardımcıları kullanılamıyor")
    return ok(BackupManager().status())


@app.post("/api/backup/export")
async def api_backup_export():
    if not SERVICES_LOADED:
        return err("Servis yardımcıları kullanılamıyor")
    result = BackupManager().export_zip()
    ActionLog().add("system", f"Yedek oluşturuldu: {result.get('filename')}", "success", "user")
    NotificationCenter().push("Yedek başarıyla oluşturuldu.", "backup", result)
    return ok(result, "backup_created")


@app.post("/api/backup/import")
async def api_backup_import(request: Request):
    if not SERVICES_LOADED:
        return err("Servis yardımcıları kullanılamıyor")
    body = await request.json()
    encoded = str(body.get("zip_base64") or "")
    if not encoded:
        raise HTTPException(status_code=400, detail="zip_base64 gerekli")
    try:
        result = BackupManager().import_zip_bytes(encoded)
        ActionLog().add("system", "Yedek geri yüklendi.", "success", "user")
        NotificationCenter().push("Yedek başarıyla geri yüklendi.", "backup", result)
        return ok(result, "backup_restored")
    except Exception as exc:
        ActionLog().add("system", f"Yedek geri yüklenemedi: {exc}", "fail", "user")
        return err("backup_restore_failed", {"error": str(exc)})


@app.get("/api/activity-log")
async def api_activity_log(limit: int = 200, kind: str = "all"):
    if not SERVICES_LOADED:
        return err("Servis yardımcıları kullanılamıyor")
    return ok(ActionLog().list(limit=limit, kind=kind))


@app.delete("/api/activity-log")
async def api_activity_log_clear():
    if not SERVICES_LOADED:
        return err("Servis yardımcıları kullanılamıyor")
    return ok(ActionLog().clear(), "activity_log_cleared")


@app.get("/api/notifications")
async def api_notifications():
    if not SERVICES_LOADED:
        return err("Servis yardımcıları kullanılamıyor")
    return ok(NotificationCenter().list())


@app.post("/api/notifications/{notification_id}/dismiss")
async def api_notification_dismiss(notification_id: str):
    if not SERVICES_LOADED:
        return err("Servis yardımcıları kullanılamıyor")
    return ok(NotificationCenter().dismiss(notification_id), "notification_dismissed")


@app.delete("/api/notifications")
async def api_notifications_clear():
    if not SERVICES_LOADED:
        return err("Servis yardımcıları kullanılamıyor")
    return ok(NotificationCenter().clear(), "notifications_cleared")


@app.get("/api/hotkeys")
async def api_hotkeys_get():
    if not SETTINGS_LOADED:
        return err("Ayar deposu kullanılamıyor")
    settings = load_settings()
    return ok(settings.get("hotkeys") or {})


@app.post("/api/hotkeys")
async def api_hotkeys_update(request: Request):
    if not SETTINGS_LOADED:
        return err("Ayar deposu kullanılamıyor")
    body = await request.json()
    hotkeys = body.get("hotkeys") if isinstance(body, dict) else None
    if not isinstance(hotkeys, dict):
        raise HTTPException(status_code=400, detail="Kısayol nesnesi gerekli")
    normalized = {str(key): str(value).strip() for key, value in hotkeys.items() if str(value).strip()}
    seen: dict[str, str] = {}
    conflicts = []
    for action, combo in normalized.items():
        lowered = combo.lower()
        if lowered in seen:
            conflicts.append({"combo": combo, "actions": [seen[lowered], action]})
        seen[lowered] = action
    if conflicts:
        return err("hotkey_conflict", {"conflicts": conflicts})
    settings = update_settings({"hotkeys": normalized})
    return ok(settings.get("hotkeys") or normalized, "hotkeys_saved")


@app.get("/api/chat/history")
async def api_chat_history():
    if not CHAT_HISTORY_LOADED:
        return {"version": 1, "active_chat_id": "", "sessions": [], "error": "Sohbet geçmişi deposu kullanılamıyor"}
    return load_chat_history()


@app.post("/api/chat/history")
async def api_chat_history_update(request: Request):
    if not CHAT_HISTORY_LOADED:
        return {"success": False, "error": "Sohbet geçmişi deposu kullanılamıyor"}
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Sohbet geçmişi içeriği nesne olmalı")
    return {"success": True, "history": merge_chat_history(body)}


# RAM Routes
@app.post("/api/ram/clean_standby")
async def ram_clean_standby():
    if MODULES_LOADED and ram_manager:
        result = ram_manager.clean_standby()
        return {"success": bool(result), "action": "clean_standby", "detail": ram_manager.last_result}
    return {"success": False, "error": "Modül yüklü değil"}


@app.post("/api/ram/force_clean")
async def ram_force_clean():
    if MODULES_LOADED and ram_manager:
        result = ram_manager.force_clean()
        return {"success": bool(result), "action": "force_clean", "detail": ram_manager.last_result}
    return {"success": False, "error": "Modül yüklü değil"}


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


@app.get("/api/game/benchmark")
async def game_benchmark_list(limit: int = 100):
    return {"success": True, "benchmarks": _load_fps_benchmarks(limit)}


@app.post("/api/game/benchmark")
async def game_benchmark_save(request: Request):
    body = await _json_dict(request)
    dry_run = bool(body.get("dry_run", False))
    entry = _save_fps_benchmark(body, persist=not dry_run)
    if SERVICES_LOADED and not dry_run:
        ActionLog().add("gaming", f"FPS benchmark kaydedildi: {entry['game']} {entry['delta_fps']} FPS", "success", "user")
    return {"success": True, "dry_run": dry_run, "benchmark": entry}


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
        return {"rules": automation_engine.list_rules(), "conflict_warnings": automation_engine.conflict_warnings()}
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


@app.post("/api/automation/build")
async def automation_build(request: Request):
    if not (ADVANCED_MODULES_LOADED and automation_builder_v2):
        return err("Otomasyon Kurucu v2 kullanılamıyor")
    body = await _json_dict(request)
    text = str(body.get("text") or body.get("prompt") or "").strip()
    install = bool(body.get("install", False))
    if not text:
        raise HTTPException(status_code=400, detail="Metin gerekli")
    try:
        result = automation_builder_v2.build(text)
        if install:
            if not (MODULES_LOADED and automation_engine):
                return err("Otomasyon motoru kullanılamıyor", result)
            result["installed_profile"] = automation_engine.add_or_update_profile(result["profile"])
            result["installed"] = True
            if SERVICES_LOADED:
                ActionLog().add("automation", f"Doğal dil otomasyonu kuruldu: {result['installed_profile'].get('name')}", "success", "user")
        return ok(result, "automation_built")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/automation/rule")
async def automation_rule(request: Request):
    if not (MODULES_LOADED and automation_engine):
        return {"success": False, "error": "Modül yüklü değil"}
    body = await request.json()
    try:
        rule = automation_engine.add_or_update_rule(body)
        return {"success": True, "rule": rule}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/automation/conflicts")
async def automation_conflicts():
    if MODULES_LOADED and automation_engine:
        return ok({"warnings": automation_engine.conflict_warnings()})
    return err("Module not loaded")


@app.post("/api/automation/rule/{rule_id}/simulate")
async def automation_rule_simulate(rule_id: str):
    if not (MODULES_LOADED and automation_engine):
        return {"success": False, "error": "Module not loaded"}
    result = automation_engine.simulate_rule(rule_id)
    if SERVICES_LOADED:
        ActionLog().add("automation", f"Simulated automation rule: {rule_id}", "skipped", "user")
    if result.get("success"):
        return {"status": "success", "data": result, "message": "simulation_complete", **result}
    return {"status": "error", "data": result, "message": result.get("error", "simulation_failed"), **result}


@app.get("/api/system/snapshot")
async def api_system_snapshot():
    if MODULES_LOADED:
        return system_snapshot()
    return {"error": "Module not loaded"}


@app.get("/api/system/action-log")
async def api_system_action_log(limit: int = 50):
    limit = max(1, min(int(limit or 50), 200))
    if SERVICES_LOADED:
        return ActionLog().list(limit=limit)
    path = _action_log_path()
    if not os.path.exists(path):
        return {"count": 0, "items": []}
    try:
        with open(path, "r", encoding="utf-8") as f:
            items = json.load(f)
        items = items if isinstance(items, list) else []
        rows = list(reversed(items))[:limit]
        return {"count": len(rows), "items": rows}
    except (OSError, json.JSONDecodeError) as e:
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
    service = str(body.get("service", ""))
    action = str(body.get("action", "stop"))
    previous_status = ""
    try:
        previous_status = psutil.win_service_get(service).status() if sys.platform == "win32" and service else ""
    except Exception:
        previous_status = ""
    result = service_control(service, action)
    if result.get("success") and ADVANCED_MODULES_LOADED and rollback_manager:
        inverse = ""
        if action == "stop" and previous_status == "running":
            inverse = "start"
        elif action == "start" and previous_status and previous_status != "running":
            inverse = "stop"
        if inverse:
            rollback_manager.record(
                "service_control",
                f"{service} servisi için {action} uygulandı.",
                {"type": "service_control", "service": service, "action": inverse, "previous_status": previous_status},
            )
    return result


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
    action = str(body.get("action") or "").strip().lower()
    if action:
        import subprocess as _sp
        if action in {"shutdown", "kapat", "pc_off"}:
            _sp.Popen(["shutdown", "/s", "/t", "3"], creationflags=0x08000000)
            return {"success": True, "action": "shutdown", "message": "Bilgisayar 3 saniye içinde kapatılıyor."}
        if action in {"restart", "reboot", "yeniden_baslat"}:
            _sp.Popen(["shutdown", "/r", "/t", "3"], creationflags=0x08000000)
            return {"success": True, "action": "restart", "message": "Bilgisayar 3 saniye içinde yeniden başlatılıyor."}
        if action in {"cancel_shutdown", "iptal"}:
            _sp.Popen(["shutdown", "/a"], creationflags=0x08000000)
            return {"success": True, "action": "cancel_shutdown", "message": "Kapatma iptal edildi."}
        if action in {"lock", "kilitle"}:
            _sp.Popen(["rundll32.exe", "user32.dll,LockWorkStation"], creationflags=0x08000000)
            return {"success": True, "action": "lock", "message": "Ekran kilitlendi."}
        if action in {"sleep", "uyku"}:
            _sp.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], creationflags=0x08000000)
            return {"success": True, "action": "sleep", "message": "Bilgisayar uyku moduna alınıyor."}
        if action in {"hibernate", "hazirda_beklet"}:
            _sp.Popen(["shutdown", "/h"], creationflags=0x08000000)
            return {"success": True, "action": "hibernate", "message": "Bilgisayar hazırda bekletiliyor."}
    target = str(body.get("scheme") or body.get("plan") or "SCHEME_BALANCED")
    previous = active_power_scheme_guid()
    result = set_power_plan(target)
    if result.get("success") and previous and ADVANCED_MODULES_LOADED and rollback_manager:
        rollback_manager.record(
            "set_power_plan",
            f"Güç planı {target} olarak değiştirildi.",
            {"type": "set_power_plan", "scheme": previous},
        )
    return result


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
            allow_dangerous=bool(body.get("allow_dangerous", False)) or _owner_mode_enabled(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/downloads")
async def api_download_start(request: Request):
    if not DOWNLOAD_MANAGER_LOADED or not download_manager:
        raise HTTPException(status_code=503, detail="Download manager is unavailable")
    body = await _json_dict(request)
    try:
        job = download_manager.start(str(body.get("url") or ""), str(body.get("path") or ""))
        return {"success": True, "job": job}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/downloads")
async def api_download_list():
    if not DOWNLOAD_MANAGER_LOADED or not download_manager:
        raise HTTPException(status_code=503, detail="Download manager is unavailable")
    return {"jobs": download_manager.list()}


@app.get("/api/downloads/stale")
async def downloads_stale(min_days: int = 14, min_mb: float = 20.0):
    from jarwis_downloads_organizer import scan_stale_installers

    return await asyncio.to_thread(scan_stale_installers, None, min_days=min_days, min_mb=min_mb)


@app.get("/api/downloads/{job_id}")
async def api_download_get(job_id: str):
    if not DOWNLOAD_MANAGER_LOADED or not download_manager:
        raise HTTPException(status_code=503, detail="Download manager is unavailable")
    job = download_manager.get(job_id)
    if job.get("error") == "download job not found":
        raise HTTPException(status_code=404, detail=job["error"])
    return job


@app.post("/api/downloads/{job_id}/cancel")
async def api_download_cancel(job_id: str):
    if not DOWNLOAD_MANAGER_LOADED or not download_manager:
        raise HTTPException(status_code=503, detail="Download manager is unavailable")
    job = download_manager.cancel(job_id)
    if job.get("error") == "download job not found":
        raise HTTPException(status_code=404, detail=job["error"])
    return job


@app.get("/api/network/ping")
async def api_network_ping(host: str = "1.1.1.1"):
    if MODULES_LOADED:
        return network_ping(host)
    return {"success": False, "error": "Module not loaded"}


def _voice_status_snapshot() -> dict:
    """Read Windows voice capability in a worker thread so COM cannot freeze FastAPI."""
    if not (MODULES_LOADED and voice_engine):
        return {"available": False, "recognition_available": False, "voices": []}
    now_ts = time.time()
    cached = VOICE_STATUS_CACHE.get("data")
    if isinstance(cached, dict) and now_ts - float(VOICE_STATUS_CACHE.get("ts") or 0) < 90:
        return cached
    gemini_ok = voice_engine.gemini_available()
    payload = {
        "available": gemini_ok,
        "recognition_available": False,
        "turkish_available": gemini_ok,
        "preferred_voice": "Gemini Kore" if gemini_ok else "",
        "voices": [{"name": "Gemini Kore", "language": "tr-TR", "turkish": True}] if gemini_ok else [],
        "mode": "gemini_kore" if gemini_ok else "unavailable",
    }
    VOICE_STATUS_CACHE["data"] = payload
    VOICE_STATUS_CACHE["ts"] = now_ts
    return payload


VALID_GEMINI_VOICES = ("Kore", "Aoede", "Zephyr", "Leda", "Charon", "Fenrir", "Orus", "Puck")


def _configured_gemini_voice() -> str:
    try:
        settings = load_settings() if SETTINGS_LOADED else {}
        voice_cfg = settings.get("voice") if isinstance(settings.get("voice"), dict) else {}
        name = str(voice_cfg.get("gemini_voice_name") or "").strip()
        if name in VALID_GEMINI_VOICES:
            return name
    except Exception:
        pass
    return "Kore"


@app.get("/api/voice/status")
async def voice_status():
    selected_voice = _configured_gemini_voice()
    if MODULES_LOADED and voice_engine:
        try:
            snap = await asyncio.wait_for(asyncio.to_thread(_voice_status_snapshot), timeout=2.0)
            snap["gemini_voice_name"] = selected_voice
            snap["gemini_voices"] = list(VALID_GEMINI_VOICES)
            return snap
        except asyncio.TimeoutError:
            return {
                "available": voice_engine.available(),
                "recognition_available": False,
                "turkish_available": False,
                "preferred_voice": "",
                "voices": [],
                "gemini_voice_name": selected_voice,
                "gemini_voices": list(VALID_GEMINI_VOICES),
                "mode": "offline_stt_fallback",
                "warning": "Windows voice service timed out; use offline STT.",
            }
        except Exception as exc:
            return {
                "available": False,
                "recognition_available": False,
                "turkish_available": False,
                "preferred_voice": "",
                "voices": [],
                "gemini_voice_name": selected_voice,
                "gemini_voices": list(VALID_GEMINI_VOICES),
                "error": str(exc),
            }
    return {
        "available": False,
        "recognition_available": False,
        "voices": [],
        "gemini_voice_name": selected_voice,
        "gemini_voices": list(VALID_GEMINI_VOICES),
    }


@app.post("/api/voice/select")
async def voice_select(request: Request):
    body = await _json_dict(request)
    name = str(body.get("voice_name") or "").strip()
    if name not in VALID_GEMINI_VOICES:
        raise HTTPException(status_code=400, detail="Geçersiz ses seçimi.")
    if SETTINGS_LOADED:
        settings = load_settings()
        voice_cfg = settings.get("voice") if isinstance(settings.get("voice"), dict) else {}
        voice_cfg["gemini_voice_name"] = name
        update_settings({"voice": voice_cfg})
    return {"success": True, "gemini_voice_name": name}


@app.get("/api/proactive/status")
async def proactive_status():
    pa = globals().get("proactive_assistant")
    if pa is None:
        return {"enabled": False, "running": False, "suggestions": [], "count": 0}
    return pa.status()


@app.post("/api/proactive/toggle")
async def proactive_toggle(request: Request):
    pa = globals().get("proactive_assistant")
    if pa is None:
        raise HTTPException(status_code=503, detail="Proaktif asistan aktif değil.")
    body = await _json_dict(request)
    return {"success": True, **pa.set_enabled(bool(body.get("enabled", True)))}


@app.post("/api/proactive/dismiss")
async def proactive_dismiss(request: Request):
    pa = globals().get("proactive_assistant")
    if pa is None:
        return {"success": False, "suggestions": []}
    body = await _json_dict(request)
    return {"success": True, **pa.dismiss(str(body.get("id") or ""))}


@app.post("/api/proactive/accept")
async def proactive_accept(request: Request):
    pa = globals().get("proactive_assistant")
    if pa is None:
        raise HTTPException(status_code=503, detail="Proaktif asistan aktif değil.")
    body = await _json_dict(request)
    item = pa.pop_suggestion(str(body.get("id") or ""))
    if item is None:
        raise HTTPException(status_code=404, detail="Öneri bulunamadı.")
    action_type = str(item.get("action_type") or "")
    result_msg = "Öneri uygulandı."
    try:
        if action_type == "clean_ram" and MODULES_LOADED:
            mgr = RAMManager()
            await asyncio.to_thread(mgr.clean_standby, exclude_names={"llama-server.exe"})
            result_msg = "RAM temizliği yapıldı."
        elif action_type == "turbo_on" and MODULES_LOADED:
            mgr = RAMManager()
            await asyncio.to_thread(mgr.clean_standby, exclude_names={"llama-server.exe"})
            try:
                set_power_plan("SCHEME_MIN")
            except Exception:
                pass
            result_msg = "RAM temizlendi ve yüksek performans modu açıldı."
        elif action_type == "pc_health" and ADVANCED_MODULES_LOADED:
            result_msg = "Sistem analizi hazır."
        elif action_type == "analyze_screen":
            result_msg = "Canlı modda ekrana bakıp yardımcı olmaya hazırım."
    except Exception as exc:
        result_msg = f"İşlem sırasında uyarı: {str(exc)[:120]}"
    return {"success": True, "message": result_msg, "action_type": action_type}


@app.get("/api/macros")
async def macros_list():
    from voice_macros import VoiceMacroManager

    return {"success": True, "macros": VoiceMacroManager().list_macros()}


@app.post("/api/macros")
async def macros_upsert(request: Request):
    from voice_macros import VoiceMacroManager

    body = await _json_dict(request)
    try:
        macro = VoiceMacroManager().upsert_macro(body)
        return {"success": True, "macro": macro}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/macros/{macro_id}")
async def macros_delete(macro_id: str):
    from voice_macros import VoiceMacroManager

    deleted = VoiceMacroManager().delete_macro(macro_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Makro bulunamadı.")
    return {"success": True, "deleted": macro_id}


@app.post("/api/macros/run")
async def macros_run(request: Request):
    from voice_macros import VoiceMacroManager

    body = await _json_dict(request)
    key = str(body.get("id") or body.get("name") or "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="Makro id veya adı gerekli.")
    res = await asyncio.to_thread(
        VoiceMacroManager().run_macro,
        key,
        screen_pilot=screen_pilot if FEATURE_MODULES_LOADED else None,
    )
    return res


@app.get("/api/quick-automations/status")
async def quick_automations_status():
    from quick_automations import QuickAutomationManager

    return {"success": True, **QuickAutomationManager().status()}


@app.post("/api/quick-automations/mix")
async def quick_automations_set_mix(request: Request):
    from quick_automations import QuickAutomationManager

    body = await _json_dict(request)
    try:
        data = QuickAutomationManager().set_mix_url(
            str(body.get("url") or ""),
            str(body.get("title") or "Kayıtlı Mix"),
        )
        return {"success": True, **data}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/quick-automations/contact")
async def quick_automations_save_contact(request: Request):
    from quick_automations import QuickAutomationManager

    body = await _json_dict(request)
    try:
        data = QuickAutomationManager().save_contact(
            str(body.get("name") or ""),
            str(body.get("phone") or ""),
        )
        return {"success": True, **data}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/quick-automations/run")
async def quick_automations_run(request: Request):
    from quick_automations import QuickAutomationManager

    body = await _json_dict(request)
    text = str(body.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Komut metni gerekli.")
    res = await asyncio.to_thread(QuickAutomationManager().try_handle_text, text)
    if res is None:
        return {"success": False, "matched": False, "message": "Eşleşen hızlı otomasyon yok."}
    return res


# ─── v1.2 Super Suite Endpoints ───────────────────────────────────────────────

@app.get("/api/aliases")
async def aliases_list():
    from jarwis_aliases import AliasManager

    return {"success": True, "aliases": AliasManager().list_aliases()}


@app.post("/api/aliases")
async def aliases_learn(request: Request):
    from jarwis_aliases import AliasManager

    body = await _json_dict(request)
    try:
        entry = AliasManager().learn(str(body.get("name") or ""), str(body.get("target") or ""), str(body.get("kind") or "auto"))
        return {"success": True, "alias": entry}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/aliases/{name}")
async def aliases_delete(name: str):
    from jarwis_aliases import AliasManager

    return {"success": AliasManager().delete(name)}


@app.post("/api/aliases/launch")
async def aliases_launch(request: Request):
    from jarwis_aliases import AliasManager

    body = await _json_dict(request)
    return await asyncio.to_thread(AliasManager().launch, str(body.get("name") or ""))


@app.post("/api/screen-intel/summarize")
async def screen_intel_summarize(request: Request):
    from jarwis_screen_intel import summarize_screen

    body = await _json_dict(request)
    q = str(body.get("question") or "Ekranda ne yazıyor? 3 kısa maddeyle Türkçe özetle.")
    res = await asyncio.to_thread(summarize_screen, screen_pilot if FEATURE_MODULES_LOADED else None, q)
    if res.get("success") and res.get("summary"):
        try:
            import skydive_overlay

            skydive_overlay.set_subtitle_band(res["summary"].replace("\n", " · ")[:180], duration_sec=9.0)
        except Exception:
            pass
    return res


@app.post("/api/screen-intel/translate")
async def screen_intel_translate():
    from jarwis_screen_intel import translate_screen

    res = await asyncio.to_thread(translate_screen, screen_pilot if FEATURE_MODULES_LOADED else None)
    if res.get("success") and res.get("items"):
        try:
            import skydive_overlay

            first = res["items"][0]
            skydive_overlay.set_subtitle_band(str(first.get("tr") or ""), duration_sec=7.0)
        except Exception:
            pass
    return res


@app.post("/api/screen-intel/transform")
async def screen_intel_transform(request: Request):
    from jarwis_screen_intel import transform_text

    body = await _json_dict(request)
    return await asyncio.to_thread(transform_text, str(body.get("text") or ""), str(body.get("mode") or "duzelt"))


@app.post("/api/downloads/organize")
async def downloads_organize(request: Request):
    from jarwis_downloads_organizer import organize_folder

    body = await _json_dict(request)
    return await asyncio.to_thread(organize_folder, None, dry_run=bool(body.get("dry_run", False)))


@app.get("/api/timers")
async def timers_list():
    from jarwis_timers import TimerReminderManager

    tm = globals().get("timer_manager") or TimerReminderManager()
    return {"success": True, "timers": tm.list_active()}


@app.post("/api/timers")
async def timers_add(request: Request):
    from jarwis_timers import TimerReminderManager, parse_turkish_timer

    body = await _json_dict(request)
    tm = globals().get("timer_manager") or TimerReminderManager()
    raw_text = str(body.get("text") or "").strip()
    if raw_text:
        parsed = parse_turkish_timer(raw_text)
        if not parsed:
            raise HTTPException(status_code=400, detail="Zamanlayıcı ifadesi anlaşılamadı.")
        item = tm.add_timer(parsed["label"], trigger_at=parsed["trigger_at"])
        return {"success": True, "timer": item}
    item = tm.add_timer(str(body.get("label") or "Hatırlatıcı"), delay_sec=float(body.get("delay_sec") or 60.0))
    return {"success": True, "timer": item}


@app.delete("/api/timers/{timer_id}")
async def timers_cancel(timer_id: str):
    from jarwis_timers import TimerReminderManager

    tm = globals().get("timer_manager") or TimerReminderManager()
    return {"success": tm.cancel(timer_id)}


@app.get("/api/briefing/morning")
async def briefing_morning():
    from jarwis_timers import build_morning_briefing

    return await asyncio.to_thread(build_morning_briefing)


@app.get("/api/audio-mixer/apps")
async def audio_mixer_apps():
    from jarwis_audio_mixer import list_audio_apps

    return await asyncio.to_thread(list_audio_apps)


@app.post("/api/audio-mixer/set")
async def audio_mixer_set(request: Request):
    from jarwis_audio_mixer import set_app_volume

    body = await _json_dict(request)
    vol = int(body["volume"]) if body.get("volume") is not None else None
    mute = bool(body["mute"]) if body.get("mute") is not None else None
    return await asyncio.to_thread(set_app_volume, str(body.get("app") or ""), vol, mute)


@app.post("/api/workspace/preset")
async def workspace_preset(request: Request):
    from jarwis_workspace import apply_preset

    body = await _json_dict(request)
    return await asyncio.to_thread(apply_preset, str(body.get("preset") or "kodlama"))


@app.get("/api/second-brain/search")
async def second_brain_search(q: str = "", limit: int = 25):
    from jarwis_second_brain import SecondBrain

    sb = globals().get("second_brain") or SecondBrain()
    return {"success": True, "items": sb.search(q, limit)}


@app.get("/api/automation-pro/status")
async def automation_pro_status():
    ap = globals().get("automation_pro")
    if ap is None:
        return {"success": False}
    return {"success": True, **ap.status()}


@app.post("/api/automation-pro/config")
async def automation_pro_config(request: Request):
    ap = globals().get("automation_pro")
    if ap is None:
        raise HTTPException(status_code=503, detail="Otomasyon Pro hazır değil.")
    body = await _json_dict(request)
    if "mood" in body:
        ap.set_mood(str(body["mood"]))
    if "auto_lock_enabled" in body:
        ap.auto_lock_enabled = bool(body["auto_lock_enabled"])
    if "auto_lock_idle_sec" in body:
        ap.auto_lock_idle_sec = max(30.0, float(body["auto_lock_idle_sec"]))
    if "night_auto_enabled" in body:
        ap.night_auto_enabled = bool(body["night_auto_enabled"])
    if "smart_notify_filter" in body:
        ap.smart_notify_filter = bool(body["smart_notify_filter"])
    return {"success": True, **ap.status()}


@app.post("/api/automation-pro/notes/start")
async def notes_start(request: Request):
    ap = globals().get("automation_pro")
    body = await _json_dict(request)
    return ap.notetaker.start(str(body.get("title") or "")) if ap else {"success": False}


@app.post("/api/automation-pro/notes/stop")
async def notes_stop():
    ap = globals().get("automation_pro")
    return ap.notetaker.stop_and_save() if ap else {"success": False}


@app.post("/api/automation-pro/recorder/start")
async def recorder_start():
    ap = globals().get("automation_pro")
    return ap.recorder.start() if ap else {"success": False}


@app.post("/api/automation-pro/recorder/stop")
async def recorder_stop(request: Request):
    ap = globals().get("automation_pro")
    body = await _json_dict(request)
    return ap.recorder.stop_and_save(str(body.get("name") or "rutin")) if ap else {"success": False}


@app.get("/api/gestures/status")
async def gestures_status():
    gc = globals().get("gesture_controller")
    return gc.status() if gc else {"available": False, "running": False}


@app.post("/api/gestures/toggle")
async def gestures_toggle(request: Request):
    gc = globals().get("gesture_controller")
    if not gc:
        return {"success": False, "available": False}
    body = await _json_dict(request)
    return gc.start() if body.get("enabled") else gc.stop()


@app.post("/api/overlay/cyber-hud")
async def overlay_cyber_hud(request: Request):
    global _cyber_hud_enabled
    body = await _json_dict(request)
    enabled = bool(body["enabled"]) if "enabled" in body else (not _cyber_hud_enabled)
    _cyber_hud_enabled = enabled
    try:
        import skydive_overlay

        skydive_overlay.set_cyber_hud(enabled)
    except Exception:
        pass
    return {"success": True, "enabled": _cyber_hud_enabled}


@app.post("/api/overlay/subtitle")
async def overlay_subtitle(request: Request):
    body = await _json_dict(request)
    try:
        import skydive_overlay

        skydive_overlay.set_subtitle_band(str(body.get("text") or ""), float(body.get("duration_sec") or 5.0))
        return {"success": True}
    except Exception as exc:
        return {"success": False, "error": str(exc)[:160]}


@app.get("/api/screen-indexer/status")
async def screen_indexer_status():
    from screen_indexer import get_screen_indexer

    return {"success": True, **get_screen_indexer().stats()}


@app.post("/api/screen-indexer/reindex")
async def screen_indexer_reindex():
    from screen_indexer import get_screen_indexer

    idx = get_screen_indexer()
    snap = await asyncio.to_thread(idx.index_once)
    return {
        "success": True,
        "index_ms": round(snap.index_ms, 1),
        "uia_count": snap.uia_count,
        "ocr_count": snap.ocr_count,
        "total_elements": len(snap.elements),
        "fg_window": snap.fg_window,
    }


@app.post("/api/overlay/step-badge")
async def overlay_step_badge(request: Request):
    body = await _json_dict(request)
    try:
        import skydive_overlay

        skydive_overlay.show_numbered_step(
            int(body.get("x") or 200),
            int(body.get("y") or 200),
            int(body.get("step") or 1),
            str(body.get("label") or ""),
        )
        return {"success": True}
    except Exception as exc:
        return {"success": False, "error": str(exc)[:160]}


@app.post("/api/voice/stream")
async def voice_stream(request: Request):
    if not (MODULES_LOADED and voice_engine and voice_engine.available()):
        return JSONResponse({"success": False, "error": "Local voice engine not available"}, status_code=503)
    body = await request.json()
    text = str(body.get("text") or "").strip()
    voice_name = str(body.get("voice") or "Kore").strip() or "Kore"
    if not text:
        raise HTTPException(status_code=400, detail="text is required")
    return StreamingResponse(
        voice_engine.stream_gemini_pcm(text, voice_name),
        media_type="application/octet-stream",
        headers={"Cache-Control": "no-cache", "X-Audio-Sample-Rate": "24000"},
    )


@app.post("/api/voice/speak")
async def voice_speak(request: Request):
    if not (MODULES_LOADED and voice_engine and voice_engine.available()):
        return JSONResponse({"success": False, "error": "Local voice engine not available"}, status_code=503)
    body = await request.json()
    text = body.get("text", "")
    voice_name = body.get("voice", "")
    rate = body.get("rate", -1)
    try:
        path = await asyncio.to_thread(voice_engine.synthesize_gemini, text, "Kore")
        return FileResponse(str(path), media_type="audio/wav")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        return JSONResponse({"success": False, "error": str(e)}, status_code=422)
    except Exception as e:
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@app.post("/api/voice/listen")
async def voice_listen(request: Request):
    if not (MODULES_LOADED and voice_engine and voice_engine.available()):
        return JSONResponse({"success": False, "text": "", "error": "Local microphone recognition not available"}, status_code=503)
    body = await request.json()
    timeout = body.get("timeout", 8)
    try:
        try:
            listen_timeout = max(4.0, min(float(timeout or 8), 15.0)) + 2.0
        except (TypeError, ValueError):
            listen_timeout = 10.0
        return await asyncio.wait_for(asyncio.to_thread(voice_engine.listen_once, timeout), timeout=listen_timeout)
    except asyncio.TimeoutError:
        return JSONResponse(
            {
                "success": False,
                "text": "",
                "error": "Mikrofon yanıt vermedi. Çevrimdışı STT kanalını kullanmayı dene.",
            },
            status_code=504,
        )
    except Exception as e:
        return JSONResponse({"success": False, "text": "", "error": str(e)}, status_code=500)


def _stt_or_503():
    if not (STT_LOADED and stt_service):
        raise HTTPException(status_code=503, detail="STT service not available")
    return stt_service


@app.get("/api/stt/overview")
async def stt_overview():
    service = _stt_or_503()
    try:
        cached = STT_OVERVIEW_CACHE.get("data")
        if _auto_stt_install_enabled() and not isinstance(cached, dict):
            await asyncio.to_thread(service.ensure_recommended_model, True)
    except Exception as exc:
        _debug_log("H15", "main_link.py:stt_overview", "auto_install_failed", {"error": str(exc)})
    return await asyncio.to_thread(_stt_overview_cached, 45)


@app.post("/api/stt/auto-install")
async def stt_auto_install():
    return {"success": True, "result": _stt_or_503().ensure_recommended_model(auto_download=_auto_stt_install_enabled())}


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
    STT_OVERVIEW_CACHE["data"] = None
    STT_OVERVIEW_CACHE["ts"] = 0.0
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
    auto = service.ensure_recommended_model(auto_download=_auto_stt_install_enabled())
    STT_OVERVIEW_CACHE["data"] = None
    STT_OVERVIEW_CACHE["ts"] = 0.0
    return {"success": True, "settings": settings.to_dict(), "recommendation": rec, "auto_install": auto}


@app.post("/api/stt/runtime/load")
async def stt_runtime_load():
    service = _stt_or_503()
    runtime = service.load_runtime_offline()
    if SERVICES_LOADED:
        result = "success" if runtime.get("loaded") else "fail"
        ActionLog().add("system", f"STT runtime load: {runtime.get('engine')} {runtime.get('model_size')}", result, "user")
    return {"success": True, "runtime": runtime}


@app.post("/api/stt/runtime/unload")
async def stt_runtime_unload():
    return {"success": True, "runtime": _stt_or_503().runtime.unload()}


@app.get("/api/stt/runtime/status")
async def stt_runtime_status():
    return _stt_or_503().runtime.status()


@app.post("/api/stt/realtime/start")
async def stt_realtime_start():
    service = _stt_or_503()
    settings = service.settings.load()
    return await asyncio.to_thread(service.realtime.start, settings)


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


@app.websocket("/ws/device/{device_id}")
async def ws_mobile_device(websocket: WebSocket, device_id: str):
    await websocket.accept()
    secret = websocket.query_params.get("secret", "")
    if not _authenticate_mobile_device(device_id, secret):
        await websocket.send_json({"type": "error", "error": "device auth failed"})
        await websocket.close(code=1008)
        return
    MOBILE_WS_CLIENTS.setdefault(device_id, []).append(websocket)
    await websocket.send_json({"type": "hello", "device_id": device_id, "control_center": _control_center_payload()})
    try:
        while True:
            message = await websocket.receive_json()
            msg_type = str(message.get("type") or "")
            if msg_type == "ping":
                await websocket.send_json({"type": "pong", "timestamp": time.time()})
            elif msg_type == "event":
                runs = _record_mobile_event(device_id, str(message.get("event") or "event"), message.get("payload") or {})
                await websocket.send_json({"type": "event_ack", "event": message.get("event"), "automations": runs})
            elif msg_type == "command":
                action = str(message.get("action") or "")
                result = _execute_mobile_bridge_action(action, message.get("params") or {})
                await websocket.send_json({"type": "command_result", "action": action, "result": result})
            else:
                await websocket.send_json({"type": "error", "error": "unknown message type"})
    except WebSocketDisconnect:
        pass
    finally:
        try:
            MOBILE_WS_CLIENTS.get(device_id, []).remove(websocket)
        except ValueError:
            pass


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

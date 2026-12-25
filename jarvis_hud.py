"""Unified J.A.R.V.I.S. Hologram HUD Aggregator & Command Router."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Request

from jarvis_iot import iot_hub
from jarvis_memory import memory_engine
from jarvis_protocols import protocol_manager
from jarvis_vision import vision_engine
from jarvis_workshop import workshop_engine


router = APIRouter(prefix="/api/jarvis/hud", tags=["jarvis-hud"])


def get_hud_state() -> dict[str, Any]:
    """Aggregate live state from all J.A.R.V.I.S. subsystems for the HUD."""
    proto = protocol_manager.status()
    radar = protocol_manager.scan_radar(strict=bool(proto.get("privacy_shield")))
    vision = vision_engine.status()
    mem = memory_engine.status()
    iot = iot_hub.status()
    workshop = workshop_engine.status()

    return {
        "success": True,
        "timestamp": time.time(),
        "protocol": {
            "active": proto.get("active_protocol") or "standby",
            "dnd_enabled": proto.get("dnd_enabled", False),
            "privacy_shield": proto.get("privacy_shield", False),
        },
        "radar": {
            "status": radar.get("radar_status", "CLEAR"),
            "threat_score": radar.get("threat_score", 0),
            "external_connections": radar.get("active_external_connections", 0),
        },
        "vision": {
            "presence": vision.get("presence", "unknown"),
            "mood": vision.get("last_mood", "steady"),
            "fatigue_score": vision.get("last_fatigue_score", 0),
            "camera_enabled": vision.get("camera_enabled", False),
        },
        "memory": {
            "episode_count": mem.get("episode_count", 0),
            "habit_event_count": mem.get("habit_event_count", 0),
        },
        "iot": {
            "device_count": len(iot.get("devices") or {}),
            "ha_enabled": iot.get("home_assistant", {}).get("enabled", False),
        },
        "dialogue": workshop.get("dialogue", {}),
    }


def dispatch_hud_command(command: str) -> dict[str, Any]:
    """Route natural-language or quick HUD commands to J.A.R.V.I.S. subsystems."""
    raw = str(command or "").strip()
    low = raw.lower()
    if not low:
        return {"success": False, "error": "empty command"}

    if any(k in low for k in ("dur", "kes", "sus", "orayı geç", "barge")):
        res = workshop_engine.barge_in(new_command=raw)
        return {"success": True, "subsystem": "workshop.barge_in", "voice_ack": res["voice_ack"], "result": res}

    if "savaş" in low or "odak protokol" in low or "combat" in low:
        res = protocol_manager.activate_protocol("combat")
        return {"success": True, "subsystem": "protocols", "voice_ack": res["voice_ack"], "result": res}

    if "atölye" in low or "workshop" in low:
        res = protocol_manager.activate_protocol("workshop")
        return {"success": True, "subsystem": "protocols", "voice_ack": res["voice_ack"], "result": res}

    if "oyun" in low or "gaming" in low:
        res = protocol_manager.activate_protocol("gaming")
        return {"success": True, "subsystem": "protocols", "voice_ack": res["voice_ack"], "result": res}

    if "gizlilik" in low or "stealth" in low:
        res = protocol_manager.activate_protocol("stealth")
        return {"success": True, "subsystem": "protocols", "voice_ack": res["voice_ack"], "result": res}

    if "loş" in low or "ışık" in low:
        res = iot_hub.run_scene("dim_room")
        return {"success": True, "subsystem": "iot", "voice_ack": res["voice_ack"], "result": res}

    if "brifing" in low or "özet" in low:
        res = memory_engine.generate_briefing()
        return {"success": True, "subsystem": "memory", "voice_ack": res["spoken_summary"], "result": res}

    if "radar" in low or "güvenlik" in low:
        res = protocol_manager.scan_radar(strict=True)
        ack = f"Ağ ve USB radarı tarandı efendim. Durum: {res['radar_status']}, harici bağlantı: {res['active_external_connections']}."
        return {"success": True, "subsystem": "radar", "voice_ack": ack, "result": res}

    if "araştır" in low:
        res = workshop_engine.deep_research(raw)
        return {"success": True, "subsystem": "workshop.research", "voice_ack": res["report"]["voice_report"], "result": res}

    if any(k in low for k in ("http://", "https://", ".com", ".net", ".org", ".io", "sitesini aç", "sitesine gir", "youtube", "spotify")):
        from browser_task_agent import BrowserTaskAgent
        res = BrowserTaskAgent().run(raw, background=False, dry_run=False)
        url = (res.get("action") or {}).get("url") or raw
        return {"success": True, "subsystem": "browser", "voice_ack": f"Tarayıcıda açılıyor efendim: {url}", "result": res}

    # Default: recall from episodic memory
    rec = memory_engine.recall(raw, limit=4)
    if rec["count"] > 0:
        top = rec["items"][0]
        ack = f"Hafızada eşleşme buldum efendim: {top['title']} — {top['content']}"
    else:
        ack = "Komutunuz alındı efendim, ancak epizodik hafızada doğrudan kayıt bulunamadı."
    return {"success": True, "subsystem": "memory.recall", "voice_ack": ack, "result": rec}


@router.get("/state")
async def api_hud_state():
    return get_hud_state()


@router.post("/command")
async def api_hud_command(request: Request):
    body = await request.json()
    return dispatch_hud_command(str(body.get("command") or ""))

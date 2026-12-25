"""Smart Home IoT Bridge (Home Assistant), Wake-on-LAN & Seamless Handoff for J.A.R.V.I.S."""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from jarwis_core import data_dir, load_json, save_json


DEFAULT_SCENES: dict[str, dict[str, Any]] = {
    "dim_room": {
        "id": "dim_room",
        "name": "Odayı Loş Moda Al",
        "actions": [{"entity_id": "light.workshop_main", "state": "on", "brightness": 25}],
        "voice_ack": "Oda aydınlatması loş moda alındı efendim.",
    },
    "workshop_bright": {
        "id": "workshop_bright",
        "name": "Atölye Tam Aydınlatma",
        "actions": [{"entity_id": "light.workshop_main", "state": "on", "brightness": 100}],
        "voice_ack": "Atölye ışıkları tam güce çıkarıldı efendim.",
    },
    "all_off": {
        "id": "all_off",
        "name": "Tüm Cihazları Kapat",
        "actions": [
            {"entity_id": "light.workshop_main", "state": "off", "brightness": 0},
            {"entity_id": "climate.workshop_ac", "state": "off"},
        ],
        "voice_ack": "Tüm akıllı ev cihazları kapatıldı efendim.",
    },
}


def build_wol_packet(mac_address: str) -> bytes:
    """Build a 102-byte Wake-on-LAN magic packet."""
    cleaned = mac_address.replace(":", "").replace("-", "").replace(".", "").strip()
    if len(cleaned) != 12:
        raise ValueError(f"invalid MAC address: {mac_address}")
    mac_bytes = bytes.fromhex(cleaned)
    return b"\xff" * 6 + mac_bytes * 16


class JarvisIoTHub:
    """Home Assistant bridge, Wake-on-LAN sender, and cross-device handoff manager."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or data_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.state_path = self.root / "jarvis_iot_state.json"

    def _load(self) -> dict[str, Any]:
        default = {
            "home_assistant": {"url": "", "token": "", "enabled": False},
            "devices": {
                "light.workshop_main": {"name": "Atölye Ana Işık", "domain": "light", "state": "on", "brightness": 80},
                "climate.workshop_ac": {"name": "Atölye Klima", "domain": "climate", "state": "cool", "temperature": 22},
                "switch.desk_power": {"name": "Masa Güç Prizi", "domain": "switch", "state": "on"},
            },
            "wol_targets": {},
            "handoffs": [],
        }
        data = load_json(self.state_path, default)
        if not isinstance(data, dict):
            return default
        for k, v in default.items():
            data.setdefault(k, v)
        return data

    def _save(self, state: dict[str, Any]) -> None:
        state["handoffs"] = (state.get("handoffs") or [])[:40]
        save_json(self.state_path, state)

    def configure_home_assistant(self, *, url: str | None = None, token: str | None = None, enabled: bool | None = None) -> dict[str, Any]:
        state = self._load()
        ha = state["home_assistant"]
        if url is not None:
            ha["url"] = str(url).rstrip("/")
        if token is not None:
            ha["token"] = str(token)
        if enabled is not None:
            ha["enabled"] = bool(enabled)
        self._save(state)
        return {"success": True, "url": ha["url"], "enabled": ha["enabled"], "has_token": bool(ha.get("token"))}

    def _call_home_assistant(self, domain: str, service: str, payload: dict[str, Any]) -> dict[str, Any]:
        state = self._load()
        ha = state["home_assistant"]
        if not ha.get("enabled") or not ha.get("url") or not ha.get("token"):
            return {"forwarded": False, "mode": "local_state"}

        endpoint = f"{ha['url']}/api/services/{domain}/{service}"
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {ha['token']}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return {"forwarded": True, "mode": "home_assistant", "status_code": resp.status}
        except Exception as exc:
            return {"forwarded": False, "mode": "local_fallback", "error": str(exc)}

    def control_device(
        self,
        entity_id: str,
        *,
        state_val: str = "on",
        brightness: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        eid = str(entity_id or "").strip()
        if "." not in eid:
            raise ValueError("entity_id must be in domain.name format (e.g. light.workshop_main)")

        domain = eid.split(".", 1)[0]
        data = self._load()
        dev = data["devices"].setdefault(eid, {"name": eid, "domain": domain, "state": "off"})
        dev["state"] = str(state_val).lower()
        if brightness is not None:
            dev["brightness"] = max(0, min(100, int(brightness)))
        if temperature is not None:
            dev["temperature"] = float(temperature)
        dev["updated_at"] = time.time()
        self._save(data)

        service = "turn_on" if dev["state"] not in {"off", "false", "0"} else "turn_off"
        ha_payload: dict[str, Any] = {"entity_id": eid}
        if brightness is not None and service == "turn_on":
            ha_payload["brightness_pct"] = dev["brightness"]
        ha_res = self._call_home_assistant(domain, service, ha_payload)

        return {"success": True, "entity_id": eid, "device": dev, "bridge": ha_res}

    def run_scene(self, scene_id: str) -> dict[str, Any]:
        sid = str(scene_id or "").strip().lower()
        if sid not in DEFAULT_SCENES:
            raise KeyError(f"unknown scene: {sid}")
        scene = DEFAULT_SCENES[sid]
        results = []
        for act in scene["actions"]:
            results.append(
                self.control_device(
                    act["entity_id"],
                    state_val=act.get("state", "on"),
                    brightness=act.get("brightness"),
                    temperature=act.get("temperature"),
                )
            )
        return {"success": True, "scene": scene, "results": results, "voice_ack": scene["voice_ack"]}

    def send_wol(
        self,
        mac_address: str,
        *,
        broadcast_ip: str = "255.255.255.255",
        port: int = 9,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        packet = build_wol_packet(mac_address)
        if not dry_run:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.sendto(packet, (broadcast_ip, int(port)))
        return {
            "success": True,
            "mac_address": mac_address,
            "broadcast_ip": broadcast_ip,
            "port": int(port),
            "packet_bytes": len(packet),
            "dry_run": dry_run,
        }

    def create_handoff(
        self,
        *,
        source_device: str,
        target_device: str,
        context_title: str,
        workspace_path: str = "",
        active_url: str = "",
        eta_minutes: int | None = None,
        wake_mac: str | None = None,
        dry_run_wol: bool = True,
    ) -> dict[str, Any]:
        wol_res = None
        if wake_mac:
            wol_res = self.send_wol(wake_mac, dry_run=dry_run_wol)

        handoff = {
            "id": f"ho_{uuid.uuid4().hex[:10]}",
            "created_at": time.time(),
            "source_device": str(source_device or "mobile").strip(),
            "target_device": str(target_device or "desktop").strip(),
            "context_title": str(context_title or "Son Çalışma Oturumu").strip(),
            "workspace_path": str(workspace_path or "").strip(),
            "active_url": str(active_url or "").strip(),
            "eta_minutes": eta_minutes,
            "status": "prepared",
            "wol": wol_res,
        }
        state = self._load()
        state["handoffs"].insert(0, handoff)
        self._save(state)

        ack = f"Cihaz geçişi hazırlandı efendim: {handoff['context_title']} ({handoff['source_device']} -> {handoff['target_device']})."
        return {"success": True, "handoff": handoff, "voice_ack": ack}

    def status(self) -> dict[str, Any]:
        state = self._load()
        return {
            "success": True,
            "home_assistant": {
                "enabled": state["home_assistant"].get("enabled", False),
                "url": state["home_assistant"].get("url", ""),
                "has_token": bool(state["home_assistant"].get("token")),
            },
            "devices": state["devices"],
            "scenes": list(DEFAULT_SCENES.keys()),
            "recent_handoffs": (state.get("handoffs") or [])[:5],
        }


iot_hub = JarvisIoTHub()
router = APIRouter(prefix="/api/jarvis/iot", tags=["jarvis-iot"])


@router.get("/status")
async def api_iot_status():
    return iot_hub.status()


@router.post("/ha/config")
async def api_iot_ha_config(request: Request):
    body = await request.json()
    return iot_hub.configure_home_assistant(
        url=body.get("url"),
        token=body.get("token"),
        enabled=body.get("enabled"),
    )


@router.post("/device/control")
async def api_iot_device_control(request: Request):
    body = await request.json()
    try:
        return iot_hub.control_device(
            entity_id=str(body.get("entity_id") or ""),
            state_val=str(body.get("state") or "on"),
            brightness=body.get("brightness"),
            temperature=body.get("temperature"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/scene")
async def api_iot_scene(request: Request):
    body = await request.json()
    try:
        return iot_hub.run_scene(str(body.get("scene") or ""))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/wol")
async def api_iot_wol(request: Request):
    body = await request.json()
    try:
        return iot_hub.send_wol(
            mac_address=str(body.get("mac_address") or ""),
            broadcast_ip=str(body.get("broadcast_ip") or "255.255.255.255"),
            port=int(body.get("port") or 9),
            dry_run=bool(body.get("dry_run", False)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/handoff")
async def api_iot_handoff(request: Request):
    body = await request.json()
    try:
        return iot_hub.create_handoff(
            source_device=str(body.get("source_device") or "mobile"),
            target_device=str(body.get("target_device") or "desktop"),
            context_title=str(body.get("context_title") or "Son Proje"),
            workspace_path=str(body.get("workspace_path") or ""),
            active_url=str(body.get("active_url") or ""),
            eta_minutes=body.get("eta_minutes"),
            wake_mac=body.get("wake_mac"),
            dry_run_wol=bool(body.get("dry_run_wol", True)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

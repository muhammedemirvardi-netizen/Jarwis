"""Proactive Crisis Self-Healing, Network/USB Security Radar & One-Command Protocols."""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Any

import psutil
from fastapi import APIRouter, HTTPException, Request

from jarwis_core import data_dir, load_json, save_json


DEFAULT_PROTOCOLS: dict[str, dict[str, Any]] = {
    "combat": {
        "id": "combat",
        "name": "Savaş / Derin Odak Protokolü",
        "codename": "HOUSE_PARTY_FOCUS",
        "description": "Bildirimleri susturur, odak modunu açar, arka plan dikkat dağıtıcıları izole eder.",
        "actions": ["dnd_on", "focus_timer_start", "trim_background_ram", "radar_standard"],
        "voice_ack": "Savaş protokolü devrede efendim. Tüm gereksiz bildirimler susturuldu, tam odak modundayız.",
    },
    "workshop": {
        "id": "workshop",
        "name": "Atölye / Mühendislik Protokolü",
        "codename": "MARK_VII_WORKSHOP",
        "description": "Kod analizi, sistem telemetrisi ve geliştirme ortamı için yüksek performans profili.",
        "actions": ["telemetry_high", "workshop_copilot_ready", "trim_background_ram"],
        "voice_ack": "Atölye protokolü aktif efendim. Telemetri ve mühendislik tarayıcıları hazır.",
    },
    "gaming": {
        "id": "gaming",
        "name": "Oyun Performans Protokolü",
        "codename": "OVERDRIVE",
        "description": "RAM temizliği yapar, bildirimleri gizler, ağ gecikmesini optimize eder.",
        "actions": ["dnd_on", "trim_background_ram", "network_priority"],
        "voice_ack": "Oyun protokolü başlatıldı efendim. Sistem kaynakları maksimum FPS için optimize edildi.",
    },
    "stealth": {
        "id": "stealth",
        "name": "Gizlilik & Güvenlik Protokolü",
        "codename": "CLEAN_SLATE",
        "description": "Ağ ve USB radarını yüksek hassasiyete alır, harici bağlantıları denetler.",
        "actions": ["radar_strict", "privacy_shield_on", "audit_listening_ports"],
        "voice_ack": "Gizlilik protokolü devrede efendim. Ağ radarı sıkı denetim moduna geçirildi.",
    },
    "sleep": {
        "id": "sleep",
        "name": "Gece / Dinlenme Protokolü",
        "codename": "STANDBY",
        "description": "Düşük güç profili, günlük kapanış özeti ve sessiz arka plan bakımı.",
        "actions": ["low_power_hint", "daily_summary", "dnd_on"],
        "voice_ack": "Dinlenme protokolüne geçildi efendim. İyi geceler, sistem nöbette.",
    },
}

SUSPICIOUS_PORTS = {23, 135, 445, 1433, 3389, 4444, 5555, 6667, 31337}


class JarvisProtocolManager:
    """Manages self-healing checks, network/USB security radar, and protocols."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or data_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.state_path = self.root / "jarvis_protocols_state.json"

    def _load_state(self) -> dict[str, Any]:
        default = {
            "active_protocol": None,
            "activated_at": None,
            "dnd_enabled": False,
            "privacy_shield": False,
            "known_drives": [],
            "heal_history": [],
            "protocol_history": [],
            "custom_protocols": {},
        }
        data = load_json(self.state_path, default)
        if not isinstance(data, dict):
            return default
        for k, v in default.items():
            data.setdefault(k, v)
        return data

    def _save_state(self, state: dict[str, Any]) -> None:
        state["heal_history"] = (state.get("heal_history") or [])[:50]
        state["protocol_history"] = (state.get("protocol_history") or [])[:50]
        save_json(self.state_path, state)

    # ── Self-Healing Monitor ──────────────────────────────────────────────
    def self_heal(self, *, dry_run: bool = False, ram_threshold: float = 85.0) -> dict[str, Any]:
        vm = psutil.virtual_memory()
        cpu = psutil.cpu_percent(interval=0.05)
        disk = psutil.disk_usage(str(Path.home().anchor or "C:\\"))

        heavy_procs: list[dict[str, Any]] = []
        for proc in psutil.process_iter(["pid", "name", "memory_info"]):
            try:
                info = proc.info
                rss_mb = round((info["memory_info"].rss if info.get("memory_info") else 0) / (1024 * 1024), 1)
                if rss_mb >= 350:
                    heavy_procs.append({"pid": info["pid"], "name": info["name"], "ram_mb": rss_mb})
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        heavy_procs.sort(key=lambda item: item["ram_mb"], reverse=True)

        actions_taken: list[str] = []
        freed_mb = 0.0
        needs_heal = vm.percent >= ram_threshold or cpu >= 90.0

        if not dry_run and needs_heal:
            try:
                from jarwis_core import RAMManager
                ram_res = RAMManager().trim_working_sets()
                freed_mb = float(ram_res.get("freed_mb") or 0.0)
                actions_taken.append(f"RAM working sets trimmed ({freed_mb:.1f} MB)")
            except Exception:
                actions_taken.append("RAM trim simulated (core helper unavailable)")
        elif dry_run:
            actions_taken.append("dry_run_check_only")

        alerts: list[str] = []
        if vm.percent >= ram_threshold:
            alerts.append(f"RAM kullanımı yüksek (%{vm.percent:.1f})")
        if cpu >= 88.0:
            alerts.append(f"CPU yükü kritik (%{cpu:.1f})")
        if (disk.free / (1024 ** 3)) < 10.0:
            alerts.append(f"Disk alanı az ({disk.free / (1024 ** 3):.1f} GB)")

        record = {
            "id": f"heal_{uuid.uuid4().hex[:10]}",
            "timestamp": time.time(),
            "dry_run": dry_run,
            "cpu_percent": round(cpu, 1),
            "ram_percent": round(vm.percent, 1),
            "disk_free_gb": round(disk.free / (1024 ** 3), 2),
            "needs_heal": needs_heal,
            "freed_mb": round(freed_mb, 2),
            "actions_taken": actions_taken,
            "alerts": alerts,
            "top_memory_processes": heavy_procs[:5],
        }

        state = self._load_state()
        state["heal_history"].insert(0, record)
        self._save_state(state)
        return {"success": True, **record}

    # ── Network & USB Security Radar ──────────────────────────────────────
    def scan_radar(self, *, strict: bool = False) -> dict[str, Any]:
        state = self._load_state()
        current_drives = []
        for part in psutil.disk_partitions(all=False):
            current_drives.append({
                "device": part.device,
                "mountpoint": part.mountpoint,
                "fstype": part.fstype,
                "opts": part.opts,
            })

        known_set = set(state.get("known_drives") or [])
        current_names = [d["device"] for d in current_drives]
        if not known_set:
            state["known_drives"] = current_names
            new_drives: list[str] = []
        else:
            new_drives = [d for d in current_names if d not in known_set]

        listening_ports: list[dict[str, Any]] = []
        flagged_connections: list[dict[str, Any]] = []
        active_external = 0

        try:
            conns = psutil.net_connections(kind="inet")
        except (psutil.AccessDenied, PermissionError):
            conns = []

        for conn in conns:
            laddr = conn.laddr
            raddr = conn.raddr
            lport = getattr(laddr, "port", None)
            lip = getattr(laddr, "ip", "")
            if conn.status == "LISTEN" and lport is not None:
                item = {"ip": lip, "port": lport, "pid": conn.pid}
                listening_ports.append(item)
                if lport in SUSPICIOUS_PORTS or (strict and lip == "0.0.0.0" and lport > 1024):
                    flagged_connections.append({**item, "reason": f"flagged_listen_port_{lport}"})
            elif raddr:
                rip = getattr(raddr, "ip", "")
                rport = getattr(raddr, "port", None)
                if rip and not rip.startswith(("127.", "::1", "192.168.", "10.")):
                    active_external += 1
                    if rport in SUSPICIOUS_PORTS:
                        flagged_connections.append({
                            "remote_ip": rip,
                            "remote_port": rport,
                            "pid": conn.pid,
                            "reason": f"suspicious_remote_port_{rport}",
                        })

        threat_score = min(100, len(new_drives) * 35 + len(flagged_connections) * 20)
        radar_status = "ALERT" if threat_score >= 50 else ("ELEVATED" if threat_score >= 20 else "CLEAR")

        self._save_state(state)
        return {
            "success": True,
            "radar_status": radar_status,
            "threat_score": threat_score,
            "strict_mode": strict,
            "drives": current_drives,
            "new_drives_detected": new_drives,
            "listening_count": len(listening_ports),
            "active_external_connections": active_external,
            "flagged": flagged_connections[:20],
            "scanned_at": time.time(),
        }

    # ── Protocols ─────────────────────────────────────────────────────────
    def list_protocols(self) -> list[dict[str, Any]]:
        state = self._load_state()
        merged = dict(DEFAULT_PROTOCOLS)
        merged.update(state.get("custom_protocols") or {})
        return list(merged.values())

    def activate_protocol(self, protocol_id: str, *, dry_run: bool = False) -> dict[str, Any]:
        pid = str(protocol_id or "").strip().lower()
        protocols = {p["id"]: p for p in self.list_protocols()}
        if pid not in protocols:
            raise KeyError(f"unknown protocol: {pid}")

        proto = protocols[pid]
        state = self._load_state()
        executed: list[dict[str, Any]] = []

        for action in proto.get("actions") or []:
            if action == "dnd_on":
                if not dry_run:
                    state["dnd_enabled"] = True
                executed.append({"action": action, "status": "applied" if not dry_run else "simulated"})
            elif action == "privacy_shield_on":
                if not dry_run:
                    state["privacy_shield"] = True
                executed.append({"action": action, "status": "applied" if not dry_run else "simulated"})
            elif action == "trim_background_ram":
                heal = self.self_heal(dry_run=dry_run, ram_threshold=0.0 if not dry_run else 85.0)
                executed.append({"action": action, "freed_mb": heal.get("freed_mb", 0.0)})
            elif action in {"radar_strict", "radar_standard"}:
                radar = self.scan_radar(strict=(action == "radar_strict"))
                executed.append({"action": action, "radar_status": radar["radar_status"]})
            else:
                executed.append({"action": action, "status": "ready"})

        if not dry_run:
            state["active_protocol"] = pid
            state["activated_at"] = time.time()
        state["protocol_history"].insert(0, {
            "protocol": pid,
            "timestamp": time.time(),
            "dry_run": dry_run,
        })
        self._save_state(state)

        return {
            "success": True,
            "protocol": proto,
            "dry_run": dry_run,
            "executed": executed,
            "voice_ack": proto.get("voice_ack"),
            "active_protocol": state.get("active_protocol"),
        }

    def status(self) -> dict[str, Any]:
        state = self._load_state()
        return {
            "success": True,
            "active_protocol": state.get("active_protocol"),
            "activated_at": state.get("activated_at"),
            "dnd_enabled": state.get("dnd_enabled", False),
            "privacy_shield": state.get("privacy_shield", False),
            "available_protocols": len(self.list_protocols()),
            "recent_heals": (state.get("heal_history") or [])[:5],
        }


protocol_manager = JarvisProtocolManager()
router = APIRouter(prefix="/api/jarvis/protocols", tags=["jarvis-protocols"])


@router.get("/status")
async def api_protocols_status():
    return protocol_manager.status()


@router.get("/list")
async def api_protocols_list():
    return {"success": True, "items": protocol_manager.list_protocols()}


@router.post("/activate")
async def api_protocols_activate(request: Request):
    body = await request.json()
    try:
        return protocol_manager.activate_protocol(
            protocol_id=str(body.get("protocol") or ""),
            dry_run=bool(body.get("dry_run", False)),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/self-heal")
async def api_protocols_self_heal(request: Request):
    body = await request.json() if await request.body() else {}
    return protocol_manager.self_heal(
        dry_run=bool(body.get("dry_run", False)),
        ram_threshold=float(body.get("ram_threshold") or 85.0),
    )


@router.get("/radar")
async def api_protocols_radar(strict: bool = False):
    return protocol_manager.scan_radar(strict=strict)

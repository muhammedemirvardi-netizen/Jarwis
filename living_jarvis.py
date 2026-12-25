"""Proactive local system observer for the 'Living JARWIS' layer."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import psutil

from jarwis_core import data_dir, disk_snapshot, load_json, save_json, top_processes
from jarwis_services import ActionLog, NotificationCenter


DEFAULT_POLICY = {
    "enabled": True,
    "poll_sec": 10,
    "notify_high_cpu": True,
    "notify_disk_low": True,
    "notify_process_changes": True,
    "cpu_threshold": 88,
    "ram_threshold": 92,
    "disk_free_gb_threshold": 8,
}


class LivingJarvis:
    """Watch important PC events and surface concise proactive observations."""

    def __init__(self) -> None:
        self.root = data_dir()
        self.path = self.root / "living_jarvis.json"
        self.policy_path = self.root / "living_policy.json"
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._last_processes: set[str] = set()
        self._last_event_at: dict[str, float] = {}

    def start(self) -> None:
        """Start the background observer."""
        if self._thread and self._thread.is_alive():
            return
        if not self.policy().get("enabled", True):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="jarwis-living-observer")
        self._thread.start()

    def stop(self) -> None:
        """Stop the observer thread."""
        self._stop.set()

    def status(self) -> dict[str, Any]:
        """Return current observer status and latest events."""
        return {
            "success": True,
            "running": bool(self._thread and self._thread.is_alive()),
            "policy": self.policy(),
            "events": self.events(limit=12)["items"],
            "summary": self.summary(),
        }

    def policy(self) -> dict[str, Any]:
        """Load observer policy."""
        data = load_json(self.policy_path, DEFAULT_POLICY)
        policy = dict(DEFAULT_POLICY)
        if isinstance(data, dict):
            policy.update(data)
        return policy

    def update_policy(self, patch: dict[str, Any]) -> dict[str, Any]:
        """Update observer policy and restart if needed."""
        policy = self.policy()
        for key in DEFAULT_POLICY:
            if key in patch:
                policy[key] = patch[key]
        save_json(self.policy_path, policy)
        if policy.get("enabled", True):
            self.start()
        else:
            self.stop()
        return policy

    def events(self, limit: int = 50) -> dict[str, Any]:
        """Return newest observer events."""
        items = load_json(self.path, [])
        items = items if isinstance(items, list) else []
        return {"count": len(items), "items": items[: max(1, min(int(limit or 50), 200))]}

    def clear(self) -> dict[str, Any]:
        """Clear stored events."""
        save_json(self.path, [])
        return {"success": True, "cleared": True}

    def summary(self) -> dict[str, Any]:
        """Return a compact live system summary."""
        vm = psutil.virtual_memory()
        return {
            "cpu": psutil.cpu_percent(interval=0.05),
            "ram": round(vm.percent, 1),
            "top": top_processes(5),
            "disk": disk_snapshot(),
        }

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.scan_once()
            except Exception as exc:
                self._add_event("living_error", f"Living Jarvis hata yakaladı: {type(exc).__name__}", "error", {"error": str(exc)})
            self._stop.wait(max(3, min(int(self.policy().get("poll_sec") or 10), 120)))

    def scan_once(self) -> list[dict[str, Any]]:
        """Run one observer scan and return emitted events."""
        policy = self.policy()
        emitted: list[dict[str, Any]] = []
        cpu = psutil.cpu_percent(interval=0.18)
        ram = psutil.virtual_memory().percent
        if policy.get("notify_high_cpu") and cpu >= float(policy.get("cpu_threshold", 88)):
            emitted.append(self._rate_event("high_cpu", f"CPU %{cpu:.0f} seviyesine çıktı. Ağır process kontrolü önerilir.", {"cpu": cpu, "top": top_processes(5)}))
        if ram >= float(policy.get("ram_threshold", 92)):
            emitted.append(self._rate_event("high_ram", f"RAM %{ram:.0f} seviyesinde. RAM temizliği iyi olabilir.", {"ram": ram, "top": top_processes(5)}))
        disk = disk_snapshot()
        first = (disk.get("partitions") or [{}])[0]
        free_gb = float(first.get("free_gb") or 0)
        if policy.get("notify_disk_low") and free_gb and free_gb <= float(policy.get("disk_free_gb_threshold", 8)):
            emitted.append(self._rate_event("disk_low", f"Diskte sadece {free_gb:.1f} GB boş yer kaldı.", {"disk": first}))
        if policy.get("notify_process_changes"):
            current = {str(p.info.get("name") or "").lower() for p in psutil.process_iter(["name"]) if p.info.get("name")}
            if self._last_processes:
                started = sorted(current - self._last_processes)[:8]
                important = [name for name in started if any(key in name for key in ("steam", "whatsapp", "spotify", "chrome", "code", "valorant", "photoshop"))]
                if important:
                    emitted.append(self._rate_event("process_started", f"Yeni önemli uygulama açıldı: {', '.join(important[:3])}", {"started": important}))
            self._last_processes = current
        return [item for item in emitted if item]

    def _rate_event(self, event_type: str, message: str, payload: dict[str, Any], cooldown_sec: int = 180) -> dict[str, Any]:
        now = time.time()
        if now - self._last_event_at.get(event_type, 0) < cooldown_sec:
            return {}
        self._last_event_at[event_type] = now
        return self._add_event(event_type, message, "info", payload)

    def _add_event(self, event_type: str, message: str, level: str, payload: dict[str, Any]) -> dict[str, Any]:
        entry = {"id": f"liv_{int(time.time() * 1000)}", "timestamp": time.time(), "type": event_type, "level": level, "message": message, "payload": payload}
        items = load_json(self.path, [])
        items = items if isinstance(items, list) else []
        items.insert(0, entry)
        save_json(self.path, items[:200])
        try:
            ActionLog().add("guardian", message, "success" if level != "error" else "fail", "living")
            if level != "error":
                NotificationCenter().push(message, "living", entry)
        except Exception:
            pass
        return entry

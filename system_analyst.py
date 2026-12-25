"""AI-assisted Windows slowness diagnostics."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import psutil

from ai_client import generate_text
from jarwis_core import data_dir, load_json, save_json, set_background_priorities, set_power_plan


RESOURCE_HOGS = {
    "AdobeCollabSync.exe",
    "AdobeUpdateService.exe",
    "SearchIndexer.exe",
    "OneDrive.exe",
    "GoogleDriveFS.exe",
    "Dropbox.exe",
    "Teams.exe",
    "ms-teams.exe",
    "Widgets.exe",
    "PhoneExperienceHost.exe",
    "YourPhone.exe",
    "GameBar.exe",
    "GameBarFTServer.exe",
    "Copilot.exe",
    "RuntimeBroker.exe",
    "msedgewebview2.exe",
    "Cortana.exe",
    "Microsoft.Photos.exe",
    "OfficeClickToRun.exe",
    "EpicWebHelper.exe",
}


class SystemAnalyst:
    """Collect metrics, ask AI for diagnosis, and apply safe suggestions."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or data_dir()
        self.last_path = self.root / "last_slowness_diagnosis.json"

    def analyze_slowness(self) -> dict[str, Any]:
        """Run the full diagnostic chain."""
        metrics = self.collect_metrics()
        try:
            diagnosis_text = generate_text(
                "Windows performans uzmanisin. Turkce, net ve uygulanabilir yaz. Cevabini JSON olarak ver.",
                "Bu metrikleri analiz et. JSON semasi: {summary:string, problems:[{id,title,severity,details}], suggested_actions:[{id,label,endpoint,method,payload,severity}]}.\n"
                + json.dumps(metrics, ensure_ascii=False),
                timeout=55,
                task_type="power",
            )
            parsed = _extract_json(diagnosis_text)
        except Exception:
            parsed = self._fallback_diagnosis(metrics)
            diagnosis_text = parsed["summary"]
        if not parsed:
            parsed = self._fallback_diagnosis(metrics)
        result = {
            "diagnosis": parsed.get("summary") or diagnosis_text,
            "problems": parsed.get("problems") or [],
            "suggested_actions": self._normalize_actions(parsed.get("suggested_actions") or [], metrics),
            "raw_metrics": metrics,
            "created_at": time.time(),
        }
        save_json(self.last_path, result)
        return result

    def collect_metrics(self) -> dict[str, Any]:
        """Collect structured Windows performance metrics."""
        mem = psutil.virtual_memory()
        cpu_sample = psutil.cpu_percent(interval=0.25)
        processes = []
        for proc in psutil.process_iter(["pid", "name", "memory_info", "cpu_percent"]):
            try:
                info = proc.info
                rss = getattr(info.get("memory_info"), "rss", 0)
                processes.append({
                    "pid": info.get("pid"),
                    "name": info.get("name") or "",
                    "ram_mb": round(rss / (1024 * 1024), 1),
                    "cpu_percent": float(info.get("cpu_percent") or 0),
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        disk = psutil.disk_io_counters()
        active_hogs = [row for row in processes if row["name"] in RESOURCE_HOGS]
        return {
            "ram_usage_percent": mem.percent,
            "available_ram_gb": round(mem.available / (1024**3), 2),
            "cpu_percent": cpu_sample,
            "top_ram_processes": sorted(processes, key=lambda row: row["ram_mb"], reverse=True)[:5],
            "top_cpu_processes": sorted(processes, key=lambda row: row["cpu_percent"], reverse=True)[:5],
            "disk_io": {
                "read_mb": round((disk.read_bytes if disk else 0) / (1024 * 1024), 1),
                "write_mb": round((disk.write_bytes if disk else 0) / (1024 * 1024), 1),
            },
            "resource_hogs": active_hogs[:20],
            "startup_items_count": _startup_count(),
            "uptime_hours": round((time.time() - psutil.boot_time()) / 3600, 1),
        }

    def apply_suggestion(self, action_id: str) -> dict[str, Any]:
        """Apply one previously generated safe suggestion."""
        diagnosis = load_json(self.last_path, {})
        actions = diagnosis.get("suggested_actions", []) if isinstance(diagnosis, dict) else []
        action = next((row for row in actions if str(row.get("id")) == str(action_id)), None)
        if not action:
            return {"applied": False, "reason": "not_found"}
        endpoint = str(action.get("endpoint") or "")
        if endpoint == "/api/ram/force_clean":
            return {"applied": True, "action": action, "result": "RAM yöneticisi uç noktası arayüzden kullanılacak"}
        if endpoint == "/api/game/optimize":
            return {"applied": True, "action": action, "result": set_power_plan("SCHEME_MIN")}
        if endpoint == "/api/system/background-priority":
            return {"applied": True, "action": action, "result": set_background_priorities()}
            return {"applied": False, "reason": "desteklenmiyor", "action": action}

    def _fallback_diagnosis(self, metrics: dict[str, Any]) -> dict[str, Any]:
        problems = []
        actions = []
        if float(metrics.get("ram_usage_percent") or 0) > 80:
            problems.append({"id": "high_ram", "title": "RAM kullanımı yüksek", "severity": "high", "details": "Bellek baskısı sistemi yavaşlatabilir."})
            actions.append({"id": "clean_ram", "label": "RAM temizle", "endpoint": "/api/ram/force_clean", "method": "POST", "payload": {}, "severity": "high"})
        if metrics.get("resource_hogs"):
            problems.append({"id": "background_hogs", "title": "Arka plan servisleri yük bindiriyor", "severity": "medium", "details": "Senkronizasyon ve yardımcı servisler kaynak kullanıyor."})
            actions.append({"id": "lower_background", "label": "Arka plan önceliğini düşür", "endpoint": "/api/system/background-priority", "method": "POST", "payload": {}, "severity": "medium"})
        if float(metrics.get("cpu_percent") or 0) > 65:
            problems.append({"id": "cpu_load", "title": "CPU yüksek", "severity": "high", "details": "CPU oranı yüksek, en üst süreçleri kontrol et."})
        if not problems:
            problems.append({"id": "normal", "title": "Kritik bir yavaşlık sinyali yok", "severity": "low", "details": "Sistem metrikleri normal aralıkta görünüyor."})
        return {"summary": "Sistem metriklerine göre en olası yavaşlık nedenleri listelendi.", "problems": problems, "suggested_actions": actions}

    def _normalize_actions(self, actions: list[dict[str, Any]], metrics: dict[str, Any]) -> list[dict[str, Any]]:
        if not actions:
            return self._fallback_diagnosis(metrics)["suggested_actions"]
        normalized = []
        for index, action in enumerate(actions[:8], start=1):
            endpoint = str(action.get("endpoint") or "")
            if endpoint not in {"/api/ram/force_clean", "/api/game/optimize", "/api/system/background-priority"}:
                endpoint = "/api/system/background-priority"
            normalized.append({
                "id": str(action.get("id") or f"suggestion_{index}"),
                "label": str(action.get("label") or "Uygula"),
                "endpoint": endpoint,
                "method": str(action.get("method") or "POST"),
                "payload": action.get("payload") if isinstance(action.get("payload"), dict) else {},
                "severity": str(action.get("severity") or "medium").lower(),
            })
        return normalized


def _extract_json(text: str) -> dict[str, Any]:
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        raw = raw.replace("json", "", 1).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        return json.loads(raw[start : end + 1])
    return {}


def _startup_count() -> int:
    if os.name != "nt":
        return 0
    count = 0
    try:
        import winreg

        roots = [(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"), (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run")]
        for root, path in roots:
            try:
                key = winreg.OpenKey(root, path)
                index = 0
                while True:
                    try:
                        winreg.EnumValue(key, index)
                        count += 1
                        index += 1
                    except OSError:
                        break
                winreg.CloseKey(key)
            except OSError:
                continue
    except OSError:
        return count
    return count

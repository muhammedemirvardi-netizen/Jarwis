"""PC health scoring and actionable diagnostics for JARWIS."""

from __future__ import annotations

import os
import time
from typing import Any

import psutil

from jarwis_core import active_power_scheme_guid, disk_snapshot, is_admin, top_processes


class PCHealthMonitor:
    """Compute a compact health score from local Windows telemetry."""

    def score(self) -> dict[str, Any]:
        """Return a 0-100 health score with ranked recommendations."""
        started = time.time()
        cpu = psutil.cpu_percent(interval=0.18)
        memory = psutil.virtual_memory()
        disk = _primary_disk()
        boot_age_hours = max(0.0, (time.time() - psutil.boot_time()) / 3600)
        penalties: list[dict[str, Any]] = []

        _penalize(penalties, "cpu", cpu > 85, 18, "CPU cok yuksek", "CPU yiyen surecleri kis veya kapat.")
        _penalize(penalties, "cpu", 65 < cpu <= 85, 9, "CPU yuksek", "Arka plan uygulamalarini dusuk oncelige al.")
        _penalize(penalties, "ram", memory.percent > 90, 18, "RAM cok dolu", "RAM temizligi ve buyuk uygulama kontrolu yap.")
        _penalize(penalties, "ram", 75 < memory.percent <= 90, 9, "RAM yuksek", "Gereksiz sekmeleri ve servisleri azalt.")
        _penalize(penalties, "disk", float(disk.get("free_gb") or 0) < 8, 14, "Disk alani kritik", "Dosya temizleyici ile buyuk/gecici dosyalari tara.")
        _penalize(penalties, "disk", float(disk.get("percent") or 0) > 92, 10, "Disk doluluk yuksek", "Indirilenler ve temp klasorlerini temizle.")
        _penalize(penalties, "uptime", boot_age_hours > 120, 6, "Sistem uzun suredir acik", "Uygun bir zamanda yeniden baslat.")
        _penalize(penalties, "admin", not is_admin(), 4, "Admin degil", "Owner Helper ile admin modunu kur.")

        score = max(0, min(100, 100 - sum(int(item["penalty"]) for item in penalties)))
        status = "excellent" if score >= 86 else "good" if score >= 70 else "warning" if score >= 50 else "critical"
        return {
            "success": True,
            "score": score,
            "status": status,
            "summary": _summary(score, status),
            "metrics": {
                "cpu_percent": round(cpu, 1),
                "ram_percent": round(memory.percent, 1),
                "ram_available_gb": round(memory.available / (1024 ** 3), 2),
                "disk": disk,
                "uptime_hours": round(boot_age_hours, 1),
                "admin": bool(is_admin()),
                "power_scheme": active_power_scheme_guid(),
                "top_processes": top_processes(8),
            },
            "recommendations": sorted(penalties, key=lambda item: item["penalty"], reverse=True),
            "elapsed_ms": int((time.time() - started) * 1000),
        }


def _primary_disk() -> dict[str, Any]:
    snapshot = disk_snapshot()
    partitions = snapshot.get("partitions") or []
    if partitions:
        return partitions[0]
    try:
        usage = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        return {
            "mountpoint": os.environ.get("SystemDrive", "C:") + "\\",
            "percent": usage.percent,
            "free_gb": round(usage.free / (1024 ** 3), 1),
            "total_gb": round(usage.total / (1024 ** 3), 1),
        }
    except Exception:
        return {}


def _penalize(items: list[dict[str, Any]], category: str, condition: bool, penalty: int, title: str, action: str) -> None:
    if not condition:
        return
    items.append({"category": category, "severity": "high" if penalty >= 14 else "medium", "penalty": penalty, "title": title, "action": action})


def _summary(score: int, status: str) -> str:
    if status == "excellent":
        return f"Sistem gayet temiz gorunuyor. Saglik skoru {score}."
    if status == "good":
        return f"Sistem genel olarak iyi; ufak optimizasyonlarla {score} skor daha da yukselir."
    if status == "warning":
        return f"Sistemde hissedilir yuk var. Skor {score}; oncelikli onerileri uygula."
    return f"Sistem ciddi yuk altinda. Skor {score}; once CPU/RAM/disk sorunlarini ele al."

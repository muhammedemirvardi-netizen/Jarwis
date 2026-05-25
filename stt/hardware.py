"""Hardware detection for adaptive local STT recommendations."""

from __future__ import annotations

import os
import platform
import shutil
import importlib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import psutil


@dataclass
class GPUInfo:
    name: str
    vendor: str = ""
    memory_total_gb: float = 0.0
    memory_free_gb: float = 0.0
    cuda_available: bool = False
    cuda_version: str = ""
    compute_capability: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class HardwareProfile:
    os: str
    os_version: str
    architecture: str
    cpu_model: str
    cpu_cores_physical: int
    cpu_cores_logical: int
    ram_total_gb: float
    ram_available_gb: float
    disk_free_gb: float
    disk_total_gb: float
    cuda_available: bool
    gpus: list[GPUInfo]

    def to_dict(self) -> dict[str, Any]:
        row = asdict(self)
        row["tier"] = hardware_tier(self)
        row["best_gpu"] = best_gpu(self).to_dict() if best_gpu(self) else None
        return row


class HardwareDetector:
    def __init__(self, models_root: Path) -> None:
        self.models_root = models_root

    def detect(self) -> HardwareProfile:
        vm = psutil.virtual_memory()
        usage = shutil.disk_usage(str(self.models_root.parent if self.models_root.parent.exists() else Path.cwd()))
        gpus = self._detect_gpus()
        cuda_available = any(g.cuda_available for g in gpus)
        return HardwareProfile(
            os=platform.system(),
            os_version=platform.version(),
            architecture=platform.machine(),
            cpu_model=_cpu_name(),
            cpu_cores_physical=psutil.cpu_count(logical=False) or 0,
            cpu_cores_logical=psutil.cpu_count(logical=True) or 0,
            ram_total_gb=round(vm.total / (1024**3), 1),
            ram_available_gb=round(vm.available / (1024**3), 1),
            disk_free_gb=round(usage.free / (1024**3), 1),
            disk_total_gb=round(usage.total / (1024**3), 1),
            cuda_available=cuda_available,
            gpus=gpus,
        )

    def _detect_gpus(self) -> list[GPUInfo]:
        rows: list[GPUInfo] = []
        rows.extend(_torch_gpus())
        known = {row.name.lower() for row in rows}
        for gpu in _gputil_gpus():
            if gpu.name.lower() not in known:
                rows.append(gpu)
        return rows


def _torch_gpus() -> list[GPUInfo]:
    try:
        torch = importlib.import_module("torch")
    except Exception:
        return []
    try:
        if not torch.cuda.is_available():
            return []
        rows = []
        for index in range(torch.cuda.device_count()):
            props = torch.cuda.get_device_properties(index)
            rows.append(
                GPUInfo(
                    name=str(props.name),
                    vendor="NVIDIA",
                    memory_total_gb=round(float(props.total_memory) / (1024**3), 1),
                    memory_free_gb=_torch_free_vram_gb(index),
                    cuda_available=True,
                    cuda_version=str(torch.version.cuda or ""),
                    compute_capability=f"{props.major}.{props.minor}",
                )
            )
        return rows
    except Exception:
        return []


def _torch_free_vram_gb(index: int) -> float:
    try:
        torch = importlib.import_module("torch")

        free, _total = torch.cuda.mem_get_info(index)
        return round(float(free) / (1024**3), 1)
    except Exception:
        return 0.0


def _gputil_gpus() -> list[GPUInfo]:
    try:
        GPUtil = importlib.import_module("GPUtil")
    except Exception:
        return []
    rows: list[GPUInfo] = []
    try:
        for gpu in GPUtil.getGPUs():
            name = str(getattr(gpu, "name", "") or "Unknown GPU")
            total = float(getattr(gpu, "memoryTotal", 0.0) or 0.0) / 1024.0
            free = float(getattr(gpu, "memoryFree", 0.0) or 0.0) / 1024.0
            rows.append(
                GPUInfo(
                    name=name,
                    vendor="NVIDIA" if "nvidia" in name.lower() or "rtx" in name.lower() or "gtx" in name.lower() else "",
                    memory_total_gb=round(total, 1),
                    memory_free_gb=round(free, 1),
                    cuda_available="nvidia" in name.lower() or "rtx" in name.lower() or "gtx" in name.lower(),
                )
            )
    except Exception:
        return []
    return rows


def _cpu_name() -> str:
    cpu = platform.processor() or platform.machine()
    if os.name == "nt":
        cpu = os.environ.get("PROCESSOR_IDENTIFIER", cpu)
    return str(cpu or "Unknown CPU")


def best_gpu(profile: HardwareProfile) -> GPUInfo | None:
    if not profile.gpus:
        return None
    return sorted(profile.gpus, key=lambda item: (item.cuda_available, item.memory_total_gb), reverse=True)[0]


def hardware_tier(profile: HardwareProfile) -> str:
    gpu = best_gpu(profile)
    ram = profile.ram_total_gb
    if not gpu or not profile.cuda_available or ram < 8:
        return "low"
    name = gpu.name.lower()
    if ram >= 30 and (gpu.memory_total_gb >= 10 or _is_rtx_4070_or_better(name)):
        return "high"
    if ram >= 12 and gpu.memory_total_gb >= 4:
        return "mid"
    return "low"


def _is_rtx_4070_or_better(name: str) -> bool:
    for token in ("rtx 40", "rtx40", "rtx 50", "rtx50"):
        if token in name:
            return True
    return False

"""Adaptive STT model recommendation engine."""

from __future__ import annotations

from typing import Any

from .catalog import MODEL_CATALOG, model_estimate
from .hardware import HardwareProfile, best_gpu, hardware_tier


class RecommendationEngine:
    def recommend(self, hardware: HardwareProfile, performance_mode: str = "balanced") -> dict[str, Any]:
        mode = performance_mode if performance_mode in {"low_latency", "balanced", "high_accuracy"} else "balanced"
        tier = hardware_tier(hardware)
        gpu = best_gpu(hardware)
        device = "cuda" if hardware.cuda_available and gpu else "cpu"

        if tier == "high":
            engine, size = "faster-whisper", "large-v3"
            if mode == "low_latency":
                size = "medium"
        elif tier == "mid":
            engine = "faster-whisper"
            if mode == "high_accuracy" and gpu and gpu.memory_total_gb >= 8:
                size = "medium"
            elif gpu and gpu.memory_total_gb >= 6 and hardware.ram_total_gb >= 16:
                size = "medium"
            else:
                size = "small"
        else:
            engine = "faster-whisper"
            device = "cpu"
            size = "tiny" if hardware.ram_total_gb < 8 or mode == "low_latency" else "base"

        model_id = f"{engine}:{size}"
        estimate = model_estimate(engine, size, device, mode)
        warnings = []
        if not hardware.cuda_available:
            warnings.append("CUDA GPU yok; CPU yedek modu aktif.")
        if hardware.ram_total_gb < MODEL_CATALOG[model_id].min_ram_gb:
            warnings.append("Sistem RAM'i bu model için önerilen seviyenin altında.")
        if device == "cuda" and gpu and gpu.memory_total_gb < MODEL_CATALOG[model_id].min_vram_gb:
            warnings.append("GPU VRAM önerilen seviyenin altında; CPU yedek modu kullanılabilir.")

        return {
            "model_id": model_id,
            "engine": engine,
            "size": size,
            "device": device,
            "performance_mode": mode,
            "hardware_tier": tier,
            "recommended": True,
            "estimate": estimate,
            "reason": self._reason(tier, engine, size, device, hardware),
            "warnings": warnings,
            "model": MODEL_CATALOG[model_id].to_dict(),
        }

    def catalog(self, hardware: HardwareProfile, performance_mode: str = "balanced") -> list[dict[str, Any]]:
        rec = self.recommend(hardware, performance_mode)
        rows = []
        for model in MODEL_CATALOG.values():
            device = "cuda" if hardware.cuda_available and model.engine != "whisper.cpp" else "cpu"
            feasible = hardware.ram_total_gb >= model.min_ram_gb and (
                device == "cpu" or any(g.memory_total_gb >= model.min_vram_gb for g in hardware.gpus)
            )
            rows.append(
                {
                    **model.to_dict(),
                    "recommended": model.id == rec["model_id"],
                    "feasible": feasible,
                    "device": device,
                    "estimate": model_estimate(model.engine, model.size, device, performance_mode),
                }
            )
        return rows

    @staticmethod
    def _reason(tier: str, engine: str, size: str, device: str, hardware: HardwareProfile) -> str:
        if tier == "high":
            return f"Üst seviye donanım algılandı ({hardware.ram_total_gb} GB RAM, CUDA {device == 'cuda'}); {engine} {size} en iyi kaliteyi verir."
        if tier == "mid":
            return f"Orta seviye CUDA sistemi algılandı; {engine} {size} gecikme ve kaliteyi dengeler."
        return f"Düşük seviye veya yalnızca CPU kullanan sistem algılandı; {engine} {size} gecikme ve bellek kullanımını güvenli tutar."

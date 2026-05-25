"""Static STT model catalog and estimates.

The catalog intentionally keeps heavyweight ML packages out of import-time code.
Every dependency is loaded only by the runtime engine that needs it.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


ENGINES = ("faster-whisper", "whisper.cpp", "openai-whisper")
MODEL_SIZES = ("tiny", "base", "small", "medium", "large-v3")
PERFORMANCE_MODES = ("low_latency", "balanced", "high_accuracy")

ENGINE_LABELS = {
    "faster-whisper": "faster-whisper",
    "whisper.cpp": "whisper.cpp",
    "openai-whisper": "OpenAI Whisper",
}


@dataclass(frozen=True)
class ModelDefinition:
    id: str
    engine: str
    size: str
    label: str
    repo_id: str
    local_dir: str
    files: tuple[str, ...] | None
    min_ram_gb: float
    min_vram_gb: float
    disk_gb: float
    expected_sha256: dict[str, str] | None = None

    def to_dict(self) -> dict[str, Any]:
        row = asdict(self)
        row["files"] = list(self.files) if self.files else None
        return row


SIZE_ESTIMATES: dict[str, dict[str, Any]] = {
    "tiny": {
        "ram_gb": 1.0,
        "vram_gb": 1.0,
        "disk_gb": 0.2,
        "latency": "very low",
        "quality": "basic",
    },
    "base": {
        "ram_gb": 1.5,
        "vram_gb": 1.2,
        "disk_gb": 0.4,
        "latency": "low",
        "quality": "good for commands",
    },
    "small": {
        "ram_gb": 3.0,
        "vram_gb": 2.2,
        "disk_gb": 1.2,
        "latency": "medium-low",
        "quality": "good",
    },
    "medium": {
        "ram_gb": 6.0,
        "vram_gb": 5.0,
        "disk_gb": 3.0,
        "latency": "medium",
        "quality": "high",
    },
    "large-v3": {
        "ram_gb": 12.0,
        "vram_gb": 9.5,
        "disk_gb": 6.5,
        "latency": "high",
        "quality": "best",
    },
}


def _fw_repo(size: str) -> str:
    return f"Systran/faster-whisper-{size}"


def _openai_repo(size: str) -> str:
    return f"openai/whisper-{size}"


def _ggml_file(size: str) -> str:
    return f"ggml-{size}.bin"


def build_catalog() -> dict[str, ModelDefinition]:
    rows: dict[str, ModelDefinition] = {}
    for size in MODEL_SIZES:
        est = SIZE_ESTIMATES[size]
        rows[f"faster-whisper:{size}"] = ModelDefinition(
            id=f"faster-whisper:{size}",
            engine="faster-whisper",
            size=size,
            label=f"faster-whisper {size}",
            repo_id=_fw_repo(size),
            local_dir=f"faster-whisper/{size}",
            files=None,
            min_ram_gb=float(est["ram_gb"]),
            min_vram_gb=float(est["vram_gb"]),
            disk_gb=float(est["disk_gb"]),
        )
        rows[f"openai-whisper:{size}"] = ModelDefinition(
            id=f"openai-whisper:{size}",
            engine="openai-whisper",
            size=size,
            label=f"OpenAI Whisper {size}",
            repo_id=_openai_repo(size),
            local_dir=f"whisper/{size}",
            files=None,
            min_ram_gb=float(est["ram_gb"]) + 0.5,
            min_vram_gb=float(est["vram_gb"]),
            disk_gb=float(est["disk_gb"]),
        )
        rows[f"whisper.cpp:{size}"] = ModelDefinition(
            id=f"whisper.cpp:{size}",
            engine="whisper.cpp",
            size=size,
            label=f"whisper.cpp {size}",
            repo_id="ggerganov/whisper.cpp",
            local_dir=f"gguf/{size}",
            files=(_ggml_file(size),),
            min_ram_gb=max(1.0, float(est["ram_gb"]) * 0.65),
            min_vram_gb=0.0,
            disk_gb=max(0.15, float(est["disk_gb"]) * 0.7),
        )
    return rows


MODEL_CATALOG = build_catalog()


def model_estimate(engine: str, size: str, device: str, mode: str) -> dict[str, Any]:
    base = dict(SIZE_ESTIMATES.get(size, SIZE_ESTIMATES["base"]))
    multiplier = 1.0
    if engine == "whisper.cpp":
        multiplier *= 0.75
    elif engine == "openai-whisper":
        multiplier *= 1.15
    if device == "cpu":
        multiplier *= 1.35
    if mode == "low_latency":
        base["latency"] = "lowest available"
        base["quality"] = "reduced" if size in {"tiny", "base"} else base["quality"]
    elif mode == "high_accuracy":
        base["latency"] = "higher"
        base["quality"] = "maximum for selected model"
    base["ram_gb"] = round(float(base["ram_gb"]) * multiplier, 1)
    base["vram_gb"] = 0.0 if device == "cpu" else round(float(base["vram_gb"]), 1)
    base["realtime_factor"] = realtime_factor(engine, size, device, mode)
    return base


def realtime_factor(engine: str, size: str, device: str, mode: str) -> str:
    score = {"tiny": 1, "base": 2, "small": 3, "medium": 4, "large-v3": 5}.get(size, 2)
    if device == "cuda":
        score -= 2
    if engine == "whisper.cpp" and device == "cpu":
        score -= 1
    if mode == "low_latency":
        score -= 1
    if mode == "high_accuracy":
        score += 1
    if score <= 1:
        return "excellent"
    if score <= 3:
        return "good"
    if score == 4:
        return "usable"
    return "slow"

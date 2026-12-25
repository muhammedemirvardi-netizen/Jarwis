"""Ultimate readiness audit for JARWIS OMEGA.

This module keeps the audit lightweight and side-effect free: it does not start
downloads, kill processes, modify services, or call paid AI endpoints.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from model_router import AUTO_MODEL, display_strategy, gemini_candidates


CRITICAL_MODULES = (
    "fastapi",
    "uvicorn",
    "websockets",
    "psutil",
    "PyQt6",
    "PyQt6.QtWebEngineWidgets",
    "win32com.client",
    "qrcode",
    "cryptography.fernet",
    "PIL",
)

OPTIONAL_MODULES = (
    "faster_whisper",
    "whisper",
    "sounddevice",
    "onnxruntime",
    "av",
    "ctranslate2",
    "tokenizers",
    "huggingface_hub",
)


def build_ultimate_status(
    *,
    base_dir: str | Path,
    data_root: Path | None,
    settings: dict[str, Any] | None,
    automation_templates: list[dict[str, Any]],
    self_test: dict[str, Any],
    full_capacity: dict[str, Any],
    control_center: dict[str, Any],
) -> dict[str, Any]:
    """Return a product-level readiness report for UI and diagnostics."""
    root = Path(base_dir)
    settings = settings or {}
    ai = settings.get("ai") if isinstance(settings.get("ai"), dict) else {}
    features = settings.get("features") if isinstance(settings.get("features"), dict) else {}
    ui = settings.get("ui") if isinstance(settings.get("ui"), dict) else {}

    module_rows = _module_rows()
    package_rows = _package_rows(root)
    mobile = _mobile_native_status(root)
    templates = _template_status(automation_templates)
    model = _model_status(ai)
    stt = (full_capacity.get("stt") or {}) if isinstance(full_capacity, dict) else {}
    voice = (full_capacity.get("voice") or {}) if isinstance(full_capacity, dict) else {}
    self_tests = self_test.get("tests", []) if isinstance(self_test, dict) else []
    frozen_runtime = bool(getattr(sys, "frozen", False))
    packaged_ready = bool(package_rows["installer"]["exists"] or (frozen_runtime and package_rows["portable"]["exists"]))
    mobile_ready = bool(mobile["android_project"] or mobile.get("packaged_mobile_bridge"))

    checks = [
        _check("desktop_core", bool(self_test.get("success") is not False), "Desktop çekirdek ve API yüzeyi"),
        _check("packaged_installer", packaged_ready, "Self-installing EXE hazır" if package_rows["installer"]["exists"] else "Paketli runtime hazır"),
        _check("model_router", bool(model["candidates"]), "Akıllı model yönlendirme hazır"),
        _check("automation_depth", templates["count"] >= 20, f"{templates['count']} otomasyon şablonu"),
        _check("screen_pilot", _test_ok(self_tests, "screen") or bool(features.get("screen_pilot_enabled", True)), "Ekran pilot altyapısı"),
        _check("voice_tts", bool(voice.get("available")), "Windows TTS motoru"),
        _check("stt_runtime", bool(stt.get("service_loaded") or stt.get("installed_model_count")), "Yerel STT motoru"),
        _check("mobile_native", mobile_ready, "Android Studio native proje" if mobile["android_project"] else "Paketli mobil köprü"),
        _check("mobile_bridge", _test_ok(self_tests, "mobile_bridge"), "PIN/QR mobil köprü"),
        _check("guardian", _test_ok(self_tests, "guardian") or bool(full_capacity.get("full_capacity_ready")), "Guardian optimizasyon"),
        _check(
            "dependency_imports",
            all(row["ok"] for row in module_rows["critical"]) and bool(module_rows.get("pip_check", {}).get("ok")),
            "Kritik Python modülleri ve pip uyumluluğu",
        ),
    ]

    score = round(sum(1 for item in checks if item["ok"]) / max(len(checks), 1) * 100)
    next_actions = _next_actions(checks, module_rows, package_rows, mobile, templates)

    return {
        "success": True,
        "generated_at": time.time(),
        "score": score,
        "level": _level(score),
        "summary": f"JARWIS ürün hazırlığı %{score}: {sum(1 for item in checks if item['ok'])}/{len(checks)} ana kontrol hazır.",
        "checks": checks,
        "model": model,
        "dependencies": module_rows,
        "packages": package_rows,
        "mobile": mobile,
        "automation_templates": templates,
        "settings": {
            "language": ui.get("language", "tr"),
            "theme": ui.get("theme", "dark"),
            "owner_mode_enabled": bool(features.get("owner_mode_enabled", True)),
            "screen_pilot_enabled": bool(features.get("screen_pilot_enabled", True)),
            "auto_install_recommended_stt": bool(features.get("auto_install_recommended_stt", True)),
        },
        "control_center_cards": len(control_center.get("cards", []) if isinstance(control_center, dict) else []),
        "next_actions": next_actions,
    }


def _module_rows() -> dict[str, Any]:
    return {
        "critical": [_module_status(name) for name in CRITICAL_MODULES],
        "optional": [_module_status(name) for name in OPTIONAL_MODULES],
        "pip_check": _pip_check(),
    }


def _module_status(name: str) -> dict[str, Any]:
    ok = importlib.util.find_spec(name.split(".", 1)[0]) is not None
    return {"name": name, "ok": bool(ok)}


def _pip_check() -> dict[str, Any]:
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "check"],
            capture_output=True,
            text=True,
            timeout=18,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        output = (proc.stdout or proc.stderr or "").strip()
        return {"ok": proc.returncode == 0, "output": output[:2000]}
    except Exception as exc:
        return {"ok": False, "output": f"{type(exc).__name__}: {exc}"}


def _package_rows(root: Path) -> dict[str, Any]:
    if getattr(sys, "frozen", False):
        portable = Path(sys.executable)
        installer_candidates = [
            root / "release" / "JarwisOmega_Setup.exe",
            root.parent / "release" / "JarwisOmega_Setup.exe",
            Path.cwd() / "release" / "JarwisOmega_Setup.exe",
        ]
        installer = next((path for path in installer_candidates if path.exists()), portable)
    else:
        installer = root / "release" / "JarwisOmega_Setup.exe"
        portable = root / "dist_portable" / "JarwisOmega" / "JarwisOmega.exe"
    return {
        "installer": _file_status(installer),
        "portable": _file_status(portable),
    }


def _file_status(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "exists": False, "size_mb": 0, "modified_at": None}
    stat = path.stat()
    return {
        "path": str(path),
        "exists": True,
        "size_mb": round(stat.st_size / (1024 * 1024), 1),
        "modified_at": stat.st_mtime,
    }


def _mobile_native_status(root: Path) -> dict[str, Any]:
    mobile_root = root / "mobile_app"
    required = [
        "settings.gradle.kts",
        "build.gradle.kts",
        "app/build.gradle.kts",
        "app/src/main/AndroidManifest.xml",
        "app/src/main/java/com/jarwis/omega/MainActivity.kt",
    ]
    missing = [name for name in required if not (mobile_root / name).exists()]
    packaged_mobile_bridge = bool(getattr(sys, "frozen", False) and (root / "mobile.html").exists() and (root / "mobile.js").exists())
    return {
        "root": str(mobile_root),
        "android_project": not missing,
        "packaged_mobile_bridge": packaged_mobile_bridge,
        "missing": missing,
        "open_in_android_studio": str(mobile_root),
        "bridge_contract": str(mobile_root / "API_CONTRACT.md"),
    }


def _template_status(templates: list[dict[str, Any]]) -> dict[str, Any]:
    categories: dict[str, int] = {}
    ids = []
    for template in templates:
        category = str(template.get("category") or "genel")
        categories[category] = categories.get(category, 0) + 1
        ids.append(str(template.get("id") or ""))
    return {"count": len(templates), "categories": categories, "ids": ids}


def _model_status(ai: dict[str, Any]) -> dict[str, Any]:
    configured = str(ai.get("model") or AUTO_MODEL)
    custom = str(ai.get("custom_model") or "")
    candidates = gemini_candidates(configured, custom, "ultimate audit", "günlük kullanım kod analiz ekran pilot", "power")
    return {
        "provider": str(ai.get("provider") or "gemini"),
        "configured": configured,
        "strategy": display_strategy(configured),
        "candidates": candidates[:10],
        "api_key_saved": bool(ai.get("api_key_saved") or ai.get("api_key")),
    }


def _check(check_id: str, ok: bool, label: str) -> dict[str, Any]:
    return {"id": check_id, "ok": bool(ok), "label": label}


def _test_ok(tests: list[dict[str, Any]], name_part: str) -> bool:
    needle = name_part.lower()
    return any(needle in str(row.get("name") or "").lower() and bool(row.get("success")) for row in tests)


def _level(score: int) -> str:
    if score >= 90:
        return "ultimate"
    if score >= 75:
        return "advanced"
    if score >= 55:
        return "usable"
    return "setup_needed"


def _next_actions(
    checks: list[dict[str, Any]],
    modules: dict[str, Any],
    packages: dict[str, Any],
    mobile: dict[str, Any],
    templates: dict[str, Any],
) -> list[str]:
    actions: list[str] = []
    failed = {row["id"] for row in checks if not row["ok"]}
    if "dependency_imports" in failed or not modules.get("pip_check", {}).get("ok"):
        actions.append("Bağımlılıkları izole venv/lock ile sabitle ve pip check çıktısını sıfırla.")
    if "packaged_installer" in failed or not packages.get("installer", {}).get("exists"):
        actions.append("PyInstaller + setup build hattını tekrar çalıştır.")
    if "mobile_native" in failed or not mobile.get("android_project"):
        actions.append("mobile_app klasörünü Android Studio native projeye tamamla.")
    if "automation_depth" in failed or templates.get("count", 0) < 20:
        actions.append("Otomasyon şablon kütüphanesini en az 20 üretim şablonuna çıkar.")
    if "voice_tts" in failed:
        actions.append("Windows Türkçe SAPI/Neural ses paketini kur ve varsayılan JARWIS sesi seç.")
    if "stt_runtime" in failed:
        actions.append("Önerilen offline STT modelini kur ve canlı STT runtime yükle.")
    if not actions:
        actions.append("Sıradaki seviye: gerçek kullanıcı senaryoları için uzun süreli soak test ve imzalı installer.")
    return actions[:6]

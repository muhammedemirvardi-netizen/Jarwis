"""Smoke tests for the standalone JARWIS OMEGA workspace."""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def ok(message: str) -> None:
    print(f"[OK] {message}")


def fail(message: str) -> None:
    print(f"[FAIL] {message}")
    raise SystemExit(1)


def check_file(path: Path, label: str) -> None:
    if not path.exists():
        fail(f"{label} missing: {path}")
    ok(f"{label}: {path.name}")


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_assets() -> None:
    for name in (
        "main.py",
        "main_link.py",
        "jarwis_core.py",
        "jarwis_voice.py",
        "screen_pilot.py",
        "whatsapp_automation.py",
        "app_adapters.py",
        "automation_builder_v2.py",
        "browser_task_agent.py",
        "freeze_rescue.py",
        "knowledge_base.py",
        "living_jarvis.py",
        "live_expansion.py",
        "owner_helper.py",
        "pc_health.py",
        "plugin_registry.py",
        "process_dependency_map.py",
        "rollback_manager.py",
        "smart_file_cleaner.py",
        "startup_optimizer.py",
        "task_chain_manager.py",
        "capability_hub.py",
        "ultimate_status.py",
        "index.html",
        "index.css",
        "app.js",
        "mobile.html",
        "mobile.css",
        "mobile.js",
        "jarwis_logo.svg",
        "jarwis_logo.png",
        "jarwis_logo.ico",
        "hologram_globe.webm",
        "hologram_globe_mini.gif",
        "requirements.txt",
        "requirements-stt.txt",
        "version.py",
        "stt/service.py",
        "stt/hardware.py",
        "stt/recommendation.py",
        "stt/downloads.py",
        "stt/realtime.py",
        "mobile_app/settings.gradle.kts",
        "mobile_app/build.gradle.kts",
        "mobile_app/app/build.gradle.kts",
        "mobile_app/app/src/main/AndroidManifest.xml",
        "mobile_app/app/src/main/java/com/jarwis/omega/MainActivity.kt",
    ):
        check_file(ROOT / name, name)


def check_build_assets(required: bool) -> None:
    build_root = next(
        (
            candidate
            for candidate in (
                ROOT / "dist_portable_local_v4" / "JarwisOmega",
                ROOT / "dist_portable_local" / "JarwisOmega",
                ROOT / "dist_portable" / "JarwisOmega",
                ROOT / "dist_ready" / "JarwisOmega",
                ROOT / "dist_fixed" / "JarwisOmega",
                ROOT / "dist" / "JarwisOmega",
            )
            if candidate.exists()
        ),
        ROOT / "dist_portable" / "JarwisOmega",
    )
    exe = build_root / "JarwisOmega.exe"
    internal = build_root / "_internal"
    if not exe.exists() or not internal.exists():
        if required:
            fail("PyInstaller build output is missing")
        print("[WARN] PyInstaller build output is missing; skipping build asset check")
        return

    check_file(exe, "JarwisOmega.exe")
    asset_names = (
        "index.html",
        "index.css",
        "app.js",
        "mobile.html",
        "mobile.css",
        "mobile.js",
        "jarwis_logo.svg",
        "jarwis_logo.png",
        "jarwis_logo.ico",
        "hologram_globe.webm",
        "hologram_globe_mini.gif",
    )
    missing = [name for name in asset_names if not (internal / name).exists()]
    if missing:
        message = f"PyInstaller build output is incomplete; missing: {', '.join(missing)}"
        if required:
            fail(message)
        print(f"[WARN] {message}")
        return
    stale = [name for name in asset_names if file_hash(ROOT / name) != file_hash(internal / name)]
    if stale:
        message = f"PyInstaller build output has stale assets: {', '.join(stale)}"
        if required:
            fail(message)
        print(f"[WARN] {message}")
    for name in asset_names:
        check_file(internal / name, f"build asset {name}")


def check_api() -> None:
    sys.path.insert(0, str(ROOT))
    try:
        from fastapi.testclient import TestClient
        import main_link
    except Exception as exc:  # pragma: no cover - smoke script output matters
        fail(f"Could not import API app: {exc}")

    client = TestClient(main_link.app)
    lite = client.get("/music/youtube-lite?query=Jarwis")
    if lite.status_code != 200:
        fail(f"/music/youtube-lite returned HTTP {lite.status_code}")
    ok("/music/youtube-lite -> 200")

    for path in (
        "/api/health",
        "/api/version",
        "/api/capabilities",
        "/api/capability/overview",
        "/api/capability/self-test",
        "/api/ultimate/status",
        "/api/model/router/status?task_type=power&prompt=kod%20analizi",
        "/api/full-capacity/status",
        "/api/control-center",
        "/api/live-expansion",
        "/api/live-expansion/performance-policy",
        "/api/showcase/features",
        "/api/showcase/quality-check",
        "/mobile",
        "/mobile.css",
        "/mobile.js",
        "/jarwis_logo.svg",
        "/jarwis_logo.png",
        "/jarwis_logo.ico",
        "/hologram_globe_mini.gif",
        "/api/self-test/full",
        "/api/usage/overview",
        "/api/usage/summary",
        "/api/security/overview",
        "/api/owner-mode/status",
        "/api/owner-helper/status",
        "/api/living/status",
        "/api/living/events",
        "/api/rollback",
        "/api/pc/health",
        "/api/process/dependency-map?limit=20",
        "/api/files/cleaner/scan?limit=5&duplicates=false",
        "/api/files/cleaner/unused?days=20&min_size_mb=50&limit=5",
        "/api/files/cleaner/unused-report?days=20&min_mb=50&limit=5",
        "/api/files/cleaner/quarantine",
        "/api/knowledge/stats",
        "/api/startup/items",
        "/api/freeze/scan",
        "/api/plugins",
        "/api/integrations/whatsapp/status",
        "/api/integrations/steam/status",
        "/api/integrations/spotify/status",
        "/api/screen-pilot/status",
        "/api/files/insights?path=.&limit=5",
        "/api/automation/templates",
        "/api/devices",
        "/api/mobile/templates",
        "/api/profile",
        "/api/memory",
        "/api/briefing/daily",
        "/api/tasks",
        "/api/projects",
        "/api/realtime/weather?location=Istanbul",
        "/api/realtime/traffic?location=Istanbul",
        "/api/realtime/crypto?symbols=bitcoin",
        "/api/realtime/stock?symbol=AAPL",
        "/api/realtime/news?query=teknoloji&limit=3",
        "/api/realtime/sports?league=nba",
        "/api/integrations/status",
        "/api/wellness/summary",
        "/api/wellness/breathing?mode=box",
        "/api/media/recommend?kind=music&mood=focus",
        "/api/media/game-strategy?game=Valorant",
        "/api/media/trivia",
        "/api/settings",
        "/api/chat/history",
        "/api/system/status",
        "/api/system/action-log",
        "/api/guardian/status",
        "/api/system/schedule",
        "/api/ram/status",
        "/api/temp/status",
        "/api/game/status",
        "/api/game/benchmark",
        "/api/game/sessions",
        "/api/automation/status",
        "/api/voice/status",
        "/api/stt/overview",
        "/api/stt/hardware",
        "/api/stt/recommendation",
        "/api/stt/catalog",
        "/api/stt/models",
        "/api/stt/settings",
        "/api/stt/runtime/status",
        "/api/stt/realtime/status",
    ):
        response = client.get(path)
        if response.status_code != 200:
            fail(f"{path} returned HTTP {response.status_code}")
        ok(f"{path} -> 200")

    showcase = client.get("/api/showcase/quality-check")
    payload = showcase.json()
    if int(payload.get("total") or 0) != 60:
        fail(f"/api/showcase/quality-check expected 60 features, got {payload.get('total')}")
    ok("/api/showcase/quality-check -> 60 features")

    post_checks = (
        ("/api/productivity/meeting-summary", {"transcript": "Karar: paket hazir. Aksiyon: test calisacak."}),
        ("/api/productivity/email-draft", {"to": "ekip", "subject": "Durum", "bullets": ["Smoke test temiz"]}),
        ("/api/productivity/code-debug", {"error": "PermissionError: access is denied"}),
        ("/api/productivity/file-analyze", {"path": str(ROOT / "README.md")}),
        ("/api/integrations/telegram/send", {"text": "smoke"}),
        ("/api/integrations/whatsapp/link", {"phone": "+905551112233", "text": "smoke"}),
        ("/api/integrations/whatsapp/send", {"phone": "+905551112233", "text": "smoke", "dry_run": True}),
        ("/api/automation/build", {"text": "VS Code açılınca focus başlat ve 45 dakika alarm kur", "install": False}),
        ("/api/living/policy", {"enabled": True, "poll_sec": 10}),
        ("/api/files/cleaner/temp", {"dry_run": True, "max_files": 20}),
        ("/api/knowledge/index", {"reset": False, "roots": [str(ROOT)]}),
        ("/api/knowledge/query", {"question": "Jarwis API endpoint", "limit": 3}),
        ("/api/browser-task/run", {"text": "YouTube Jarwis müzik 144p", "dry_run": True}),
        ("/api/task-chain/plan", {"text": "bilgisayarım yavaş dosyaları tara"}),
        ("/api/task-chain/simulate", {"text": "startup analiz et"}),
        ("/api/wellness/log/water", {"ml": 250, "__test": True}),
        ("/api/speech/tone", {"text": "Durum iyi ama biraz stres var."}),
        ("/api/media/story", {"prompt": "Jarvis smoke test", "genre": "sci-fi"}),
        ("/api/full-capacity/apply", {"dry_run": True, "download_stt_model": False, "enable_autostart": False}),
        ("/api/live-expansion/apply-all", {"dry_run": True}),
        ("/api/live-expansion/performance-policy", {"keep_list": ["Discord.exe"], "kill_list": [], "priority_targets": ["OneDrive.exe"], "dry_run": True}),
        ("/api/game/benchmark", {"game": "Smoke Test", "before_fps": 60, "after_fps": 66, "framegen_enabled": False, "dry_run": True}),
    )
    for path, payload in post_checks:
        response = client.post(path, json=payload)
        if response.status_code != 200:
            fail(f"{path} returned HTTP {response.status_code}: {response.text[:300]}")
        ok(f"{path} -> 200")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--require-build", action="store_true")
    args = parser.parse_args()

    os.chdir(ROOT)
    check_assets()
    check_build_assets(required=args.require_build)
    check_api()
    ok("Smoke test completed")


if __name__ == "__main__":
    main()

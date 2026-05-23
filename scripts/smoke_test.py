"""Smoke tests for the standalone JARWIS OMEGA workspace."""

from __future__ import annotations

import argparse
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


def check_assets() -> None:
    for name in (
        "main.py",
        "main_link.py",
        "jarwis_core.py",
        "jarwis_voice.py",
        "index.html",
        "index.css",
        "app.js",
        "hologram_globe.webm",
        "requirements.txt",
        "version.py",
    ):
        check_file(ROOT / name, name)


def check_build_assets(required: bool) -> None:
    build_root = next(
        (
            candidate
            for candidate in (
                ROOT / "dist_ready" / "JarwisOmega",
                ROOT / "dist_fixed" / "JarwisOmega",
                ROOT / "dist" / "JarwisOmega",
            )
            if candidate.exists()
        ),
        ROOT / "dist_ready" / "JarwisOmega",
    )
    exe = build_root / "JarwisOmega.exe"
    internal = build_root / "_internal"
    if not exe.exists() or not internal.exists():
        if required:
            fail("PyInstaller build output is missing")
        print("[WARN] PyInstaller build output is missing; skipping build asset check")
        return

    check_file(exe, "JarwisOmega.exe")
    missing = [name for name in ("index.html", "index.css", "app.js", "hologram_globe.webm") if not (internal / name).exists()]
    if missing:
        message = f"PyInstaller build output is incomplete; missing: {', '.join(missing)}"
        if required:
            fail(message)
        print(f"[WARN] {message}")
        return
    for name in ("index.html", "index.css", "app.js", "hologram_globe.webm"):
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
        "/api/settings",
        "/api/system/status",
        "/api/system/action-log",
        "/api/guardian/status",
        "/api/system/schedule",
        "/api/ram/status",
        "/api/temp/status",
        "/api/game/status",
        "/api/automation/status",
        "/api/voice/status",
    ):
        response = client.get(path)
        if response.status_code != 200:
            fail(f"{path} returned HTTP {response.status_code}")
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

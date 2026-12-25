"""Comprehensive safe feature tests for JARWIS OMEGA.

This test intentionally avoids destructive or account-dependent actions such as
shutdown, shell execution, service changes, firewall blocking, real Telegram
delivery, STT model downloads, and microphone capture. It validates those
surfaces through status/configuration/dry-run paths where available.
"""

from __future__ import annotations

import argparse
import base64
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DATA_FILES = (
    "automations.json",
    "blocked_ips.json",
    "capability_hub.json",
    "chat_history.json",
    "guardian_state.json",
    "mobile_devices.json",
    "performance_state.json",
    "scheduled_tasks.json",
    "settings.json",
    "stt_settings.json",
)


class Reporter:
    def __init__(self) -> None:
        self.ok = 0
        self.failures: list[str] = []
        self.skips: list[str] = []

    def pass_(self, name: str) -> None:
        self.ok += 1
        print(f"[OK] {name}")

    def fail(self, name: str, detail: str) -> None:
        self.failures.append(f"{name}: {detail}")
        print(f"[FAIL] {name}: {detail}")

    def skip(self, name: str, reason: str) -> None:
        self.skips.append(f"{name}: {reason}")
        print(f"[SKIP] {name}: {reason}")

    def finish(self) -> None:
        print(f"[SUMMARY] passed={self.ok} skipped={len(self.skips)} failed={len(self.failures)}")
        if self.failures:
            raise SystemExit(1)


def file_hash(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class StateBackup:
    def __init__(self, main_link: Any) -> None:
        self.main_link = main_link
        self.data_dir = Path(main_link.data_dir()) if getattr(main_link, "MODULES_LOADED", False) else ROOT / "data"
        self.files: dict[Path, bytes | None] = {}
        self.automation_profiles: list[dict[str, Any]] | None = None
        self.automation_rules: list[dict[str, Any]] | None = None
        self.scheduled_tasks: list[dict[str, Any]] | None = None
        self.scheduled_events: list[dict[str, Any]] | None = None
        self.guardian_state: dict[str, Any] | None = None

    def __enter__(self) -> "StateBackup":
        for name in DATA_FILES:
            path = self.data_dir / name
            self.files[path] = path.read_bytes() if path.exists() else None
        automation = getattr(self.main_link, "automation_engine", None)
        if automation:
            self.automation_profiles = json.loads(json.dumps(automation.profiles))
            self.automation_rules = json.loads(json.dumps(automation.rules))
        scheduler = getattr(self.main_link, "scheduled_actions", None)
        if scheduler:
            self.scheduled_tasks = json.loads(json.dumps(scheduler.tasks))
            self.scheduled_events = json.loads(json.dumps(scheduler.events))
        guardian = getattr(self.main_link, "system_guardian", None)
        if guardian:
            self.guardian_state = json.loads(json.dumps(guardian.state))
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        for path, content in self.files.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
        automation = getattr(self.main_link, "automation_engine", None)
        if automation and self.automation_profiles is not None and self.automation_rules is not None:
            automation.profiles = self.automation_profiles
            automation.rules = self.automation_rules
            automation._save()
        scheduler = getattr(self.main_link, "scheduled_actions", None)
        if scheduler and self.scheduled_tasks is not None and self.scheduled_events is not None:
            scheduler.tasks = self.scheduled_tasks
            scheduler.events = self.scheduled_events
            scheduler._save()
        guardian = getattr(self.main_link, "system_guardian", None)
        if guardian and self.guardian_state is not None:
            guardian.state = self.guardian_state
            guardian._save(force=True)


class LocalWebhook:
    def __init__(self) -> None:
        self.received: list[dict[str, Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except Exception:
                    payload = {"raw": raw.decode("utf-8", errors="replace")}
                outer.received.append(payload)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')

            def log_message(self, *_args: Any) -> None:
                return

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> "LocalWebhook":
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.server.shutdown()
        self.thread.join(timeout=2)

    @property
    def url(self) -> str:
        host, port = self.server.server_address
        return f"http://{host}:{port}/hook"


def check_response(reporter: Reporter, name: str, response: Any, statuses: set[int] | None = None) -> dict[str, Any]:
    statuses = statuses or {200}
    if response.status_code not in statuses:
        reporter.fail(name, f"HTTP {response.status_code} {response.text[:300]}")
        return {}
    try:
        payload = response.json()
    except Exception:
        payload = {}
    reporter.pass_(name)
    return payload


def write_sample_xlsx(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>",
        )
        archive.writestr(
            "xl/workbook.xml",
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets><sheet name="Sheet1" sheetId="1"/></sheets></workbook>',
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1"><c r="A1"><v>10</v></c><c r="B1"><v>20</v></c></row>'
            '<row r="2"><c r="A2"><v>30</v></c><c r="B2"><v>40</v></c></row>'
            "</sheetData></worksheet>",
        )


def test_build_assets(reporter: Reporter) -> None:
    build_root = ROOT / "dist_portable" / "JarwisOmega"
    exe = build_root / "JarwisOmega.exe"
    internal = build_root / "_internal"
    if not exe.exists() or not internal.exists():
        reporter.fail("portable build", "dist_portable/JarwisOmega is missing")
        return
    reporter.pass_("portable exe exists")
    for name in ("index.html", "index.css", "app.js", "mobile.html", "mobile.css", "mobile.js", "hologram_globe.webm", "hologram_globe_mini.gif"):
        source = ROOT / name
        bundled = internal / name
        if not bundled.exists():
            reporter.fail(f"bundled {name}", "missing")
            continue
        if file_hash(source) != file_hash(bundled):
            reporter.fail(f"bundled {name}", "stale")
            continue
        reporter.pass_(f"bundled {name}")


def test_static_and_api(client: Any, reporter: Reporter, external: bool) -> None:
    get_paths = [
        "/",
        "/index.css",
        "/app.js",
        "/mobile",
        "/mobile.css",
        "/mobile.js",
        "/hologram_globe.webm",
        "/hologram_globe.mp4",
        "/hologram_globe_mini.gif",
        "/music/youtube-lite?query=Jarwis",
        "/api/health",
        "/api/version",
        "/api/capabilities",
        "/api/capability/overview",
        "/api/capability/self-test",
        "/api/ultimate/status",
        "/api/model/router/status?task_type=vision&prompt=ekrana%20bak",
        "/api/full-capacity/status",
        "/api/control-center",
        "/api/self-test/full",
        "/api/usage/overview",
        "/api/usage/summary",
        "/api/security/overview",
        "/api/files/insights?path=.&limit=8",
        "/api/files/cleaner/unused-report?days=20&min_mb=50&limit=5",
        "/api/automation/templates",
        "/api/devices",
        "/api/mobile/templates",
        "/api/profile",
        "/api/memory",
        "/api/briefing/daily",
        "/api/tasks",
        "/api/projects",
        "/api/settings",
        "/api/chat/history",
        "/api/system/status",
        "/api/system/snapshot",
        "/api/system/action-log",
        "/api/system/processes?limit=8",
        "/api/system/services",
        "/api/system/power",
        "/api/system/disk",
        "/api/system/schedule",
        "/api/ram/status",
        "/api/temp/status",
        "/api/network/wifi",
        "/api/network/ip",
        "/api/network/ping?host=1.1.1.1",
        "/api/game/status",
        "/api/performance/turbo/status",
        "/api/automation/profiles",
        "/api/automation/rules",
        "/api/automation/status",
        "/api/guardian/status",
        "/api/firewall/connections",
        "/api/voice/status",
        "/api/stt/overview",
        "/api/stt/hardware",
        "/api/stt/recommendation",
        "/api/stt/catalog",
        "/api/stt/models",
        "/api/stt/downloads",
        "/api/stt/settings",
        "/api/stt/runtime/status",
        "/api/stt/realtime/status",
        "/api/integrations/status",
        "/api/wellness/summary",
        "/api/wellness/breathing?mode=box",
        "/api/media/recommend?kind=music&mood=focus",
        "/api/media/game-strategy?game=Valorant",
        "/api/media/trivia",
    ]
    if external:
        get_paths.extend(
            [
                "/api/realtime/weather?location=Istanbul",
                "/api/realtime/traffic?location=Istanbul",
                "/api/realtime/crypto?symbols=bitcoin",
                "/api/realtime/stock?symbol=AAPL",
                "/api/realtime/news?query=teknoloji&limit=3",
                "/api/realtime/sports?league=nba",
            ]
        )
    else:
        reporter.skip("external realtime data", "run with --external to call weather/market/news/sports providers")

    for path in get_paths:
        response = client.get(path)
        check_response(reporter, f"GET {path}", response)


def test_post_flows(client: Any, reporter: Reporter) -> None:
    check_response(reporter, "POST /api/profile", client.post("/api/profile", json={"preferred_name": "Kanka Test"}))
    check_response(reporter, "POST /api/memory", client.post("/api/memory", json={"content": "comprehensive test memory", "tags": ["test"], "source": "test"}))
    check_response(reporter, "POST /api/habits/event", client.post("/api/habits/event", json={"name": "test", "value": 1, "unit": "count"}))

    task = check_response(reporter, "POST /api/tasks", client.post("/api/tasks", json={"title": "Comprehensive test task", "priority": "low"}))
    task_id = task.get("task", {}).get("id")
    if task_id:
        check_response(reporter, "PATCH /api/tasks/{id}", client.patch(f"/api/tasks/{task_id}", json={"status": "done"}))
    else:
        reporter.fail("PATCH /api/tasks/{id}", "task id missing")

    check_response(reporter, "POST /api/projects", client.post("/api/projects", json={"name": "Comprehensive Test Project"}))
    check_response(reporter, "POST /api/chat/history", client.post("/api/chat/history", json={"sessions": [], "active_chat_id": ""}))

    profile = {
        "id": "comprehensive-test-profile",
        "name": "Comprehensive Test Profile",
        "process_names": ["ComprehensiveTest.exe"],
        "on_start": [{"type": "notify", "message": "test"}],
        "on_stop": [],
    }
    check_response(reporter, "POST /api/automation/profile", client.post("/api/automation/profile", json=profile))
    check_response(reporter, "POST /api/automation/profile/enabled", client.post("/api/automation/profile/comprehensive-test-profile/enabled", json={"enabled": False}))
    check_response(reporter, "DELETE /api/automation/profile", client.delete("/api/automation/profile/comprehensive-test-profile"))
    rule = {
        "id": "comprehensive-test-rule",
        "name": "Comprehensive Test Rule",
        "when": {"type": "cpu_above", "percent": 101},
        "actions": [{"type": "notify", "message": "impossible cpu test"}],
        "cooldown_sec": 9999,
    }
    check_response(reporter, "POST /api/automation/rule", client.post("/api/automation/rule", json=rule))
    check_response(reporter, "POST /api/automation/template install", client.post("/api/automation/templates/code-focus/install"))

    check_response(reporter, "POST /api/system/schedule notify", client.post("/api/system/schedule", json={"action": "notify", "delay_sec": 999999, "params": {"message": "test"}}))
    check_response(reporter, "POST /api/stt/settings", client.post("/api/stt/settings", json={"language": "tr", "transcription_mode": "balanced"}))
    check_response(reporter, "POST /api/stt/recommendation/apply", client.post("/api/stt/recommendation/apply", json={"mode": "balanced"}))
    check_response(reporter, "POST /api/stt/runtime/unload", client.post("/api/stt/runtime/unload"))
    check_response(reporter, "POST /api/stt/realtime/stop", client.post("/api/stt/realtime/stop"))

    check_response(reporter, "POST /api/productivity/meeting-summary", client.post("/api/productivity/meeting-summary", json={"transcript": "Karar: test tamam. Aksiyon: paket kontrol edilecek."}))
    check_response(reporter, "POST /api/productivity/email-draft", client.post("/api/productivity/email-draft", json={"to": "ekip", "subject": "Test", "bullets": ["API tamam"]}))
    check_response(reporter, "POST /api/productivity/code-debug", client.post("/api/productivity/code-debug", json={"error": "TimeoutError"}))

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        samples = {
            "txt": tmp_path / "sample.txt",
            "csv": tmp_path / "sample.csv",
            "json": tmp_path / "sample.json",
            "xlsx": tmp_path / "sample.xlsx",
            "pdf": tmp_path / "sample.pdf",
        }
        samples["txt"].write_text("hello\njarwis\n", encoding="utf-8")
        with samples["csv"].open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["a", "b"])
            writer.writerow([1, 2])
        samples["json"].write_text(json.dumps({"ok": True}), encoding="utf-8")
        write_sample_xlsx(samples["xlsx"])
        samples["pdf"].write_bytes(b"%PDF-1.1\n1 0 obj <<>> endobj\ntrailer <<>>\n%%EOF")
        for kind, path in samples.items():
            check_response(reporter, f"POST /api/productivity/file-analyze {kind}", client.post("/api/productivity/file-analyze", json={"path": str(path)}))

    with LocalWebhook() as webhook:
        check_response(reporter, "POST /api/integrations/webhook/test", client.post("/api/integrations/webhook/test", json={"url": webhook.url, "payload": {"test": True}}))
        if webhook.received:
            reporter.pass_("local webhook received payload")
        else:
            reporter.fail("local webhook received payload", "no payload")

    telegram = check_response(reporter, "POST /api/integrations/telegram/send", client.post("/api/integrations/telegram/send", json={"text": "test"}))
    if telegram.get("setup_required"):
        reporter.skip("real Telegram delivery", "bot token and chat_id are not configured")
    check_response(reporter, "POST /api/integrations/whatsapp/link", client.post("/api/integrations/whatsapp/link", json={"phone": "+905551112233", "text": "test"}))
    check_response(reporter, "POST /api/integrations/config", client.post("/api/integrations/config", json={"marketplace": {"enabled": True, "seller_mode": "test"}}))

    for kind, payload in (
        ("water", {"ml": 250, "__test": True}),
        ("exercise", {"minutes": 5, "__test": True}),
        ("sleep", {"hours": 7, "__test": True}),
        ("meal", {"calories": 500, "__test": True}),
    ):
        check_response(reporter, f"POST /api/wellness/log/{kind}", client.post(f"/api/wellness/log/{kind}", json=payload))
    check_response(reporter, "POST /api/speech/tone", client.post("/api/speech/tone", json={"text": "Bugun iyi ama stresli."}))
    check_response(reporter, "POST /api/media/story", client.post("/api/media/story", json={"prompt": "Jarvis test", "genre": "sci-fi"}))
    full_capacity = check_response(
        reporter,
        "POST /api/full-capacity/apply dry-run",
        client.post("/api/full-capacity/apply", json={"dry_run": True, "download_stt_model": False, "enable_autostart": False}),
    )
    if full_capacity.get("status", {}).get("full_capacity_ready") is not None:
        reporter.pass_("full capacity status computed")
    else:
        reporter.fail("full capacity status computed", "missing status")


def test_mobile_bridge(client: Any, reporter: Reporter) -> None:
    start = check_response(
        reporter,
        "POST /api/devices/pair/start",
        client.post("/api/devices/pair/start", json={"label": "Comprehensive Mobile Test"}),
    )
    pairing_id = start.get("pairing_id")
    pin = start.get("pin")
    if not pairing_id or not pin:
        reporter.fail("mobile pairing payload", "pairing_id or pin missing")
        return
    reporter.pass_("mobile pairing payload")

    confirmed = check_response(
        reporter,
        "POST /api/devices/pair/confirm",
        client.post(
            "/api/devices/pair/confirm",
            json={
                "pairing_id": pairing_id,
                "pin": pin,
                "device_name": "Comprehensive Phone",
                "platform": "test",
                "capabilities": ["commands", "events", "clipboard", "file_upload", "websocket"],
            },
        ),
    )
    device_id = confirmed.get("device_id")
    secret = confirmed.get("secret")
    if not device_id or not secret:
        reporter.fail("mobile device credentials", "device_id or secret missing")
        return
    reporter.pass_("mobile device credentials")

    devices = check_response(reporter, "GET /api/devices after pair", client.get("/api/devices"))
    if any(row.get("id") == device_id for row in devices.get("devices", [])):
        reporter.pass_("paired mobile device listed")
    else:
        reporter.fail("paired mobile device listed", "device id not found")

    query = f"?device_id={device_id}&secret={secret}"
    control = check_response(reporter, "GET /api/mobile/control-center", client.get(f"/api/mobile/control-center{query}"))
    if control.get("cards"):
        reporter.pass_("mobile control-center cards")
    else:
        reporter.fail("mobile control-center cards", "cards missing")

    templates = check_response(reporter, "GET /api/mobile/templates depth", client.get("/api/mobile/templates"))
    if len(templates.get("templates", [])) >= 4:
        reporter.pass_("mobile templates available")
    else:
        reporter.fail("mobile templates available", "expected at least 4 templates")

    auth = {"device_id": device_id, "secret": secret}
    check_response(
        reporter,
        "POST /api/mobile/templates install",
        client.post("/api/mobile/templates/nfc-focus-mode/install", json=auth),
    )
    event = check_response(
        reporter,
        "POST /api/mobile/event",
        client.post("/api/mobile/event", json={**auth, "type": "nfc", "payload": {"tag": "focus"}}),
    )
    if isinstance(event.get("automations"), list):
        reporter.pass_("mobile event automation result")
    else:
        reporter.fail("mobile event automation result", "automations list missing")

    command = check_response(
        reporter,
        "POST /api/mobile/command",
        client.post("/api/mobile/command", json={**auth, "action": "control_center", "params": {}}),
    )
    if command.get("result", {}).get("cards"):
        reporter.pass_("mobile command control-center result")
    else:
        reporter.fail("mobile command control-center result", "cards missing")

    clipboard = check_response(
        reporter,
        "POST /api/mobile/clipboard",
        client.post("/api/mobile/clipboard", json={**auth, "text": "comprehensive clipboard"}),
    )
    if clipboard.get("clipboard", {}).get("text") == "comprehensive clipboard":
        reporter.pass_("mobile clipboard persisted")
    else:
        reporter.fail("mobile clipboard persisted", "text mismatch")

    upload = check_response(
        reporter,
        "POST /api/mobile/file",
        client.post(
            "/api/mobile/file",
            json={
                **auth,
                "filename": "mobile-test.txt",
                "content_b64": base64.b64encode(b"jarwis mobile upload").decode("ascii"),
            },
        ),
    )
    upload_path_raw = upload.get("file", {}).get("path") or ""
    upload_path = Path(upload_path_raw) if upload_path_raw else None
    if upload_path and upload_path.is_file() and upload_path.read_bytes() == b"jarwis mobile upload":
        reporter.pass_("mobile file upload persisted")
        upload_path.unlink(missing_ok=True)
        for parent in (upload_path.parent, upload_path.parent.parent):
            try:
                parent.rmdir()
            except OSError:
                pass
    else:
        reporter.fail("mobile file upload persisted", "uploaded file missing or content mismatch")

    pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII="
    screen = check_response(
        reporter,
        "POST /api/mobile/screen/analyze",
        client.post(
            "/api/mobile/screen/analyze",
            json={
                **auth,
                "prompt": "Bu test ekraninda ne var?",
                "image_mime": "image/png",
                "screenshot_b64": pixel,
            },
        ),
    )
    if isinstance(screen.get("actions"), list):
        reporter.pass_("mobile screen analysis action schema")
    else:
        reporter.fail("mobile screen analysis action schema", "actions list missing")

    try:
        with client.websocket_connect(f"/ws/device/{device_id}?secret={secret}") as ws:
            hello = ws.receive_json()
            ws.send_json({"type": "ping"})
            pong = ws.receive_json()
            if hello.get("type") == "hello" and pong.get("type") == "pong":
                reporter.pass_("WS /ws/device/{device_id}")
            else:
                reporter.fail("WS /ws/device/{device_id}", f"unexpected messages: {hello} {pong}")
    except Exception as exc:
        reporter.fail("WS /ws/device/{device_id}", str(exc))

    check_response(reporter, "DELETE /api/devices/{id}", client.delete(f"/api/devices/{device_id}"))


def test_voice_and_stt_depth(client: Any, reporter: Reporter) -> None:
    voice_status = check_response(reporter, "GET /api/voice/status depth", client.get("/api/voice/status"))
    if voice_status.get("available"):
        response = client.post("/api/voice/speak", json={"text": "Jarvis test", "rate": -1})
        if response.status_code == 200 and response.headers.get("content-type", "").startswith("audio/"):
            reporter.pass_("POST /api/voice/speak wav")
        else:
            reporter.fail("POST /api/voice/speak wav", f"HTTP {response.status_code} {response.text[:200]}")
    else:
        reporter.skip("voice synthesis", "local Windows SAPI voice engine is not available")
    if voice_status.get("recognition_available"):
        reporter.skip("microphone listen", "manual microphone input is required")
    else:
        reporter.skip("microphone listen", "Windows speech recognition is not available")

    models = check_response(reporter, "GET /api/stt/models depth", client.get("/api/stt/models"))
    installed = [model for model in models.get("models", []) if model.get("installed")]
    if installed:
        active_model = installed[0].get("id")
        check_response(
            reporter,
            "POST /api/stt/settings installed model",
            client.post(
                "/api/stt/settings",
                json={
                    "selected_model": active_model,
                    "preferred_engine": str(active_model).split(":", 1)[0],
                    "compute_device": "cpu",
                    "transcription_mode": "low_latency",
                    "language": "tr",
                },
            ),
        )
        load = check_response(reporter, "POST /api/stt/runtime/load", client.post("/api/stt/runtime/load"), statuses={200})
        if load.get("runtime", {}).get("loaded"):
            reporter.pass_("local STT runtime loaded")
            check_response(reporter, "POST /api/stt/runtime/unload after load", client.post("/api/stt/runtime/unload"))
        else:
            reporter.fail("local STT runtime loaded", str(load.get("runtime", {})))
    else:
        reporter.skip("local STT runtime load", "no STT model is installed; download is intentionally not started during tests")
    reporter.skip("STT model download", "large external download; use UI model download button for manual test")


def test_websockets(client: Any, reporter: Reporter) -> None:
    try:
        with client.websocket_connect("/ws/telemetry") as ws:
            payload = json.loads(ws.receive_text())
            if "ram_percent" in payload and "cpu_percent" in payload:
                reporter.pass_("WS /ws/telemetry")
            else:
                reporter.fail("WS /ws/telemetry", "telemetry keys missing")
    except Exception as exc:
        reporter.fail("WS /ws/telemetry", str(exc))

    try:
        with client.websocket_connect("/ws/stt/realtime") as ws:
            ws.send_json({"command": "status"})
            payload = ws.receive_json()
            if payload.get("type") in {"status", "error"}:
                reporter.pass_("WS /ws/stt/realtime status")
            else:
                reporter.fail("WS /ws/stt/realtime status", str(payload))
    except Exception as exc:
        reporter.fail("WS /ws/stt/realtime status", str(exc))


def test_packaged_exe(reporter: Reporter) -> None:
    exe = ROOT / "dist_portable" / "JarwisOmega" / "JarwisOmega.exe"
    if not exe.exists():
        reporter.fail("packaged exe launch", "exe missing")
        return
    proc = subprocess.Popen([str(exe)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ok = False
        for _ in range(28):
            time.sleep(0.5)
            try:
                import urllib.request

                with urllib.request.urlopen("http://127.0.0.1:8888/api/health", timeout=2) as response:
                    ok = response.status == 200
                    if ok:
                        break
            except Exception:
                pass
        if ok:
            reporter.pass_("packaged exe launch and health")
        else:
            reporter.fail("packaged exe launch and health", "health endpoint did not respond")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--external", action="store_true", help="call live weather/market/news/sports providers")
    parser.add_argument("--require-build", action="store_true", help="verify dist_portable bundled assets")
    parser.add_argument("--launch-exe", action="store_true", help="launch packaged exe and verify health endpoint")
    args = parser.parse_args()

    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    import main_link

    reporter = Reporter()
    if args.require_build:
        test_build_assets(reporter)

    with StateBackup(main_link):
        client = TestClient(main_link.app)
        test_static_and_api(client, reporter, external=args.external)
        test_post_flows(client, reporter)
        test_mobile_bridge(client, reporter)
        test_voice_and_stt_depth(client, reporter)
        test_websockets(client, reporter)

    if args.launch_exe:
        test_packaged_exe(reporter)

    reporter.skip("destructive system actions", "shutdown/restart/sleep/shell/service/firewall/power-plan/autostart/temp-delete are not executed by safe test")
    reporter.finish()


if __name__ == "__main__":
    main()

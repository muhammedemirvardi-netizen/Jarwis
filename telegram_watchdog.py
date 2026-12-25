"""Lightweight background watchdog that launches CALISTIR.bat via Telegram.

Behavior:
- While Jarwis is running (GET /api/health returns ok=true on ports 8888-8891),
  this watchdog stays completely idle and never calls Telegram getUpdates,
  preventing any 409 Conflict with Jarwis's own TelegramBridge.
- Only when Jarwis is NOT running does it poll Telegram getUpdates using the
  saved bot token and allowed_chat_ids.
- When an authorized user sends any Telegram message, it launches CALISTIR.bat,
  replies immediately, and yields Telegram polling back to Jarwis as it boots.
"""

from __future__ import annotations

import ctypes
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parent
CALISTIR_BAT = APP_ROOT / "CALISTIR.bat"
HEALTH_PORTS = (8888, 8889, 8890, 8891)
IDLE_CHECK_SEC = 3.0
POLL_TIMEOUT_SEC = 15
BOOT_WAIT_SEC = 75.0
MAX_LOG_BYTES = 512 * 1024
MUTEX_NAME = "Local\\JarwisTelegramWatchdog"

if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

import jarwis_core  # noqa: E402
import settings_store  # noqa: E402


def _data_dir() -> Path:
    return jarwis_core.data_dir()


def _log_path() -> Path:
    return _data_dir() / "telegram_watchdog.log"


def log(msg: str) -> None:
    try:
        path = _log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > MAX_LOG_BYTES:
            try:
                old = path.read_text(encoding="utf-8", errors="ignore")
                path.write_text(old[-MAX_LOG_BYTES // 2 :], encoding="utf-8")
            except OSError:
                pass
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with path.open("a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {msg}\n")
    except OSError:
        pass


def acquire_single_instance_mutex() -> Any:
    """Return mutex handle if this is the only watchdog instance, else None."""
    if os.name != "nt":
        return True
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        return None
    # ERROR_ALREADY_EXISTS == 183
    if kernel32.GetLastError() == 183:
        kernel32.CloseHandle(handle)
        return None
    return handle


def load_bridge_config() -> dict[str, Any]:
    cfg_path = _data_dir() / "telegram_bridge.json"
    if not cfg_path.exists():
        return {}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def load_bot_token() -> str:
    token = (os.environ.get("JARWIS_TELEGRAM_BOT_TOKEN") or "").strip()
    if token:
        return token
    try:
        return (settings_store.load_secret("telegram_bot_token") or "").strip()
    except Exception as exc:
        log(f"Token read error: {exc}")
        return ""


def _port_open(port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def is_jarwis_running() -> bool:
    for port in HEALTH_PORTS:
        if not _port_open(port):
            continue
        url = f"http://127.0.0.1:{port}/api/health"
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status != 200:
                    continue
                payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if isinstance(payload, dict) and payload.get("ok"):
                    return True
        except Exception:
            continue
    return False


def _tg_request(token: str, method: str, params: dict[str, Any] | None = None, timeout: float = 20.0) -> tuple[int, dict[str, Any]]:
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = None
    if params is not None:
        data = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            return resp.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", errors="ignore")
            parsed = json.loads(body) if body else {}
        except Exception:
            parsed = {}
        return exc.code, parsed
    except Exception as exc:
        return 0, {"description": str(exc)}


def send_message(token: str, chat_id: str, text: str) -> None:
    _tg_request(token, "sendMessage", {"chat_id": chat_id, "text": text}, timeout=10.0)


def extract_update_info(update: dict[str, Any]) -> tuple[str, str]:
    """Return (chat_id, text) from a Telegram update dict."""
    msg = update.get("message") or update.get("edited_message")
    if isinstance(msg, dict):
        chat = msg.get("chat") or {}
        return str(chat.get("id") or ""), str(msg.get("text") or "").strip()
    cb = update.get("callback_query")
    if isinstance(cb, dict):
        msg = cb.get("message") or {}
        chat = msg.get("chat") or {}
        return str(chat.get("id") or ""), str(cb.get("data") or "").strip()
    return "", ""


def launch_jarwis() -> bool:
    if not CALISTIR_BAT.exists():
        log(f"CALISTIR.bat not found: {CALISTIR_BAT}")
        return False
    creationflags = 0
    if os.name == "nt":
        # CREATE_NO_WINDOW | DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        creationflags = 0x08000000 | 0x00000008 | 0x00000200
    try:
        subprocess.Popen(
            ["cmd.exe", "/c", str(CALISTIR_BAT)],
            cwd=str(APP_ROOT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
            close_fds=True,
        )
        log("Launched CALISTIR.bat")
        return True
    except Exception as exc:
        log(f"Failed to launch CALISTIR.bat: {exc}")
        return False


def wait_for_jarwis(timeout: float = BOOT_WAIT_SEC) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        time.sleep(2.0)
        if is_jarwis_running():
            log("Jarwis is now online.")
            return True
    log("Timed out waiting for Jarwis health endpoint.")
    return False


def run_forever() -> int:
    mutex = acquire_single_instance_mutex()
    if not mutex:
        return 0

    log("Watchdog started.")
    offset: int | None = None
    last_error_log = 0.0

    while True:
        try:
            # 1) Never poll Telegram while Jarwis is running.
            if is_jarwis_running():
                time.sleep(IDLE_CHECK_SEC)
                continue

            cfg = load_bridge_config()
            if not cfg.get("enabled", False):
                time.sleep(5.0)
                continue

            allowed_ids = {str(x).strip() for x in (cfg.get("allowed_chat_ids") or []) if str(x).strip()}
            if not allowed_ids:
                time.sleep(5.0)
                continue

            token = load_bot_token()
            if not token:
                now = time.monotonic()
                if now - last_error_log > 60.0:
                    log("No Telegram bot token found; waiting.")
                    last_error_log = now
                time.sleep(10.0)
                continue

            # 2) Long-poll Telegram only while Jarwis is offline.
            params: dict[str, Any] = {
                "timeout": POLL_TIMEOUT_SEC,
                "allowed_updates": json.dumps(["message", "edited_message", "callback_query"]),
            }
            if offset is not None:
                params["offset"] = offset

            status, data = _tg_request(token, "getUpdates", params, timeout=POLL_TIMEOUT_SEC + 8.0)
            if status == 409:
                # Jarwis is likely starting up and already polling getUpdates.
                log("409 Conflict from Telegram; yielding to active poller.")
                time.sleep(5.0)
                continue
            if status != 200 or not data.get("ok"):
                now = time.monotonic()
                if now - last_error_log > 30.0:
                    log(f"getUpdates failed (status={status}): {data.get('description', '')}")
                    last_error_log = now
                time.sleep(4.0)
                continue

            updates = data.get("result") or []
            triggered_chat_id = ""
            triggered_text = ""

            for upd in updates:
                if not isinstance(upd, dict):
                    continue
                upd_id = upd.get("update_id")
                if isinstance(upd_id, int):
                    offset = upd_id + 1
                chat_id, text = extract_update_info(upd)
                if chat_id in allowed_ids:
                    triggered_chat_id = chat_id
                    triggered_text = text

            if not triggered_chat_id:
                continue

            # Confirm offset immediately so we never double-launch on the same message.
            if offset is not None:
                _tg_request(token, "getUpdates", {"offset": offset, "timeout": 0}, timeout=8.0)

            # Re-check right before launching in case Jarwis started mid-poll.
            if is_jarwis_running():
                continue

            log(f"Authorized message received from {triggered_chat_id}: {triggered_text[:80]!r}")
            send_message(
                token,
                triggered_chat_id,
                "Jarwis kapalıydı, CALISTIR.bat ile şimdi başlatıyorum...",
            )
            if not launch_jarwis():
                send_message(
                    token,
                    triggered_chat_id,
                    "CALISTIR.bat başlatılamadı. telegram_watchdog.log dosyasına bakabilirsin.",
                )
                time.sleep(5.0)
                continue

            # Wait silently while Jarwis boots so we don't collide with its getUpdates.
            online = wait_for_jarwis(BOOT_WAIT_SEC)
            if not online:
                send_message(
                    token,
                    triggered_chat_id,
                    "CALISTIR.bat çalıştırıldı ama Jarwis 75 sn içinde hazır yanıtı vermedi.",
                )

        except Exception as exc:
            now = time.monotonic()
            if now - last_error_log > 30.0:
                log(f"Watchdog loop error: {exc}")
                last_error_log = now
            time.sleep(5.0)


if __name__ == "__main__":
    raise SystemExit(run_forever())

"""Minimal Wake-on-LAN Telegram relay for an always-on LAN device (e.g. Android Termux / Raspberry Pi).

Run this on a device that stays powered on in the same local network as the PC.
Zero external dependencies (uses Python standard library only).

Usage:
    set/export WOL_BOT_TOKEN="YOUR_TELEGRAM_BOT_TOKEN"
    python wol_telegram_relay.py
"""

from __future__ import annotations

import json
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

TARGET_MAC = (os.environ.get("WOL_TARGET_MAC") or "XX:XX:XX:XX:XX:XX").strip()
BROADCAST_IPS = tuple(
    ip.strip() for ip in (os.environ.get("WOL_BROADCAST_IPS") or "192.168.1.255,255.255.255.255").split(",") if ip.strip()
)
WOL_PORTS = (9, 7)
ALLOWED_CHAT_IDS = {
    cid.strip() for cid in (os.environ.get("WOL_ALLOWED_CHAT_IDS") or "YOUR_TELEGRAM_CHAT_ID").split(",") if cid.strip()
}
BOT_TOKEN = (os.environ.get("WOL_BOT_TOKEN") or "").strip()
TRIGGER_WORDS = ("pc yi aç", "pcyi aç", "pc aç", "bilgisayarı aç", "/pcac", "/wake")


def send_wol(mac: str = TARGET_MAC) -> None:
    clean = mac.replace(":", "").replace("-", "").strip()
    if len(clean) != 12:
        raise ValueError(f"Invalid MAC address: {mac}")
    payload = b"\xff" * 6 + bytes.fromhex(clean) * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for ip in BROADCAST_IPS:
            for port in WOL_PORTS:
                try:
                    sock.sendto(payload, (ip, port))
                except OSError:
                    pass


def tg_call(token: str, method: str, params: dict | None = None, timeout: float = 25.0) -> tuple[int, dict]:
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = urllib.parse.urlencode(params).encode("utf-8") if params else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", errors="ignore"))
    except urllib.error.HTTPError as exc:
        return exc.code, {}
    except Exception:
        return 0, {}


def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("WOL_BOT_TOKEN env var is required.")
    offset = None
    print(f"WoL Telegram relay started for MAC {TARGET_MAC}")
    while True:
        params: dict = {"timeout": 20, "allowed_updates": json.dumps(["message"])}
        if offset is not None:
            params["offset"] = offset
        status, data = tg_call(BOT_TOKEN, "getUpdates", params, timeout=28.0)
        if status != 200 or not data.get("ok"):
            time.sleep(3.0)
            continue
        for upd in data.get("result") or []:
            offset = upd["update_id"] + 1
            msg = upd.get("message") or {}
            chat_id = str((msg.get("chat") or {}).get("id") or "")
            text = (msg.get("text") or "").strip().lower()
            if chat_id not in ALLOWED_CHAT_IDS:
                continue
            if any(w in text for w in TRIGGER_WORDS):
                send_wol()
                tg_call(
                    BOT_TOKEN,
                    "sendMessage",
                    {"chat_id": chat_id, "text": f"⚡ Sihirli paket gönderildi ({TARGET_MAC}), PC açılıyor..."},
                    timeout=10.0,
                )


if __name__ == "__main__":
    main()

"""Best-effort WhatsApp Desktop/Web automation for Owner Mode commands."""

from __future__ import annotations

import re
import time
import urllib.parse
import webbrowser
from dataclasses import dataclass
from typing import Any

import psutil

try:
    import win32com.client
    import win32gui
except Exception:  # pragma: no cover - optional on non-Windows test hosts
    win32com = None
    win32gui = None


SW_SHOWMINNOACTIVE = 7


@dataclass(frozen=True)
class WhatsAppTarget:
    """Normalized WhatsApp recipient target."""

    phone: str = ""
    contact: str = ""


class WhatsAppAutomation:
    """Send or prepare WhatsApp messages through Desktop first, Web fallback second."""

    def status(self) -> dict[str, Any]:
        """Return local WhatsApp availability hints."""
        processes = self._whatsapp_processes()
        return {
            "desktop_running": bool(processes),
            "processes": processes[:8],
            "web_fallback": True,
            "background_mode": "best_effort",
        }

    def send_message(
        self,
        phone: str = "",
        contact: str = "",
        text: str = "",
        *,
        prefer_desktop: bool = True,
        background: bool = True,
        auto_send: bool = True,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Open a WhatsApp conversation and optionally press Enter to send."""
        target = WhatsAppTarget(phone=_clean_phone(phone), contact=str(contact or "").strip())
        message = str(text or "").strip()
        if not message:
            raise ValueError("text is required")
        if not target.phone and not target.contact:
            raise ValueError("phone or contact is required")

        desktop_uri = _desktop_uri(target, message)
        web_url = _web_url(target, message)
        if dry_run:
            return {
                "success": True,
                "dry_run": True,
                "desktop_uri": desktop_uri,
                "web_url": web_url,
                "auto_send": bool(auto_send),
            }

        previous_hwnd = _foreground_window()
        open_result = self._open_desktop(desktop_uri, background=background) if prefer_desktop else {"success": False}
        mode = "desktop" if open_result.get("success") else "web"
        if not open_result.get("success"):
            webbrowser.open(web_url, new=0, autoraise=not background)
            open_result = {"success": True, "url": web_url, "mode": "web"}

        send_result = {"attempted": False, "sent": False}
        if auto_send:
            send_result = _send_enter_to_whatsapp(timeout_sec=4.5)
            _restore_window(previous_hwnd)

        return {
            "success": bool(open_result.get("success")),
            "mode": mode,
            "background_requested": bool(background),
            "auto_send": bool(auto_send),
            "open": open_result,
            "send": send_result,
            "focus_restored": bool(previous_hwnd),
            "note": "Windows input APIs may briefly activate WhatsApp; JARWIS restores the previous window immediately after sending.",
        }

    def _open_desktop(self, uri: str, *, background: bool) -> dict[str, Any]:
        if win32com is None:
            return {"success": False, "error": "win32com_unavailable"}
        try:
            shell = win32com.client.Dispatch("Shell.Application")
            shell.ShellExecute(uri, "", "", "open", SW_SHOWMINNOACTIVE if background else 1)
            return {"success": True, "uri": uri, "mode": "desktop_uri"}
        except Exception as exc:
            return {"success": False, "error": type(exc).__name__}

    def _whatsapp_processes(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for proc in psutil.process_iter(["pid", "name", "exe"]):
            try:
                name = str(proc.info.get("name") or "")
                exe = str(proc.info.get("exe") or "")
                if "whatsapp" not in f"{name} {exe}".lower():
                    continue
                rows.append({"pid": proc.info.get("pid"), "name": name, "exe": exe})
            except Exception:
                continue
        return rows


def _clean_phone(phone: str) -> str:
    cleaned = re.sub(r"[^0-9+]", "", str(phone or ""))
    if cleaned.startswith("+"):
        return cleaned[1:]
    return cleaned


def _desktop_uri(target: WhatsAppTarget, text: str) -> str:
    query = urllib.parse.urlencode({"phone": target.phone, "text": text}) if target.phone else urllib.parse.urlencode({"text": text})
    return f"whatsapp://send?{query}"


def _web_url(target: WhatsAppTarget, text: str) -> str:
    if target.phone:
        return "https://wa.me/" + target.phone + "?text=" + urllib.parse.quote(text)
    query = urllib.parse.urlencode({"text": text})
    return f"https://web.whatsapp.com/send?{query}"


def _foreground_window() -> int:
    if win32gui is None:
        return 0
    try:
        return int(win32gui.GetForegroundWindow())
    except Exception:
        return 0


def _restore_window(hwnd: int) -> None:
    if not hwnd or win32gui is None:
        return
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass


def _send_enter_to_whatsapp(timeout_sec: float = 4.5) -> dict[str, Any]:
    if win32com is None:
        return {"attempted": False, "sent": False, "error": "win32com_unavailable"}
    shell = win32com.client.Dispatch("WScript.Shell")
    deadline = time.time() + max(0.5, timeout_sec)
    activated = False
    while time.time() < deadline:
        for title in ("WhatsApp", "WhatsApp Beta", "WhatsApp Web"):
            try:
                if shell.AppActivate(title):
                    activated = True
                    time.sleep(0.35)
                    shell.SendKeys("{ENTER}")
                    return {"attempted": True, "sent": True, "activated": title}
            except Exception:
                continue
        time.sleep(0.25)
    return {"attempted": True, "sent": False, "activated": activated, "error": "whatsapp_window_not_ready"}

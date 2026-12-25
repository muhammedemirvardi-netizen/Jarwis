"""Deterministic zero-LLM quick automations for JARWIS.

Handles instant repeatable tasks without waiting for an AI reasoning turn:
1. Saved/auto-learned YouTube Mix & music playback ("mix'imi aç", "şarkıyı aç",
   "bana şarkı aç", "playlist'imi aç"):
   - First checks explicitly saved mix URL in data/quick_automations.json
   - Next checks last opened YouTube watch/mix URL recorded by JARWIS
   - Next reads a temporary read-only copy of Opera GX / Chrome / Edge History
     for the most recent YouTube Mix (list=RD...) or video (watch?v=...) URL
   - Opens it directly in the browser in milliseconds.
2. Fast deterministic messaging automation ("Ahmet'e WhatsApp'tan nasılsın yaz",
   "Mehmet'e mesaj gönder yarın görüşürüz", "Ayşe'ye Telegram'dan selam at"):
   - If the contact has a saved phone number, opens whatsapp://send?phone=... directly
   - Otherwise opens WhatsApp Desktop (or Web), focuses search (Ctrl+F), pastes the
     contact name (Unicode-safe for Turkish characters), selects the top chat
     (Down + Enter), pastes the message into the input box, and optionally sends it
     when the user says "gönder" / "yolla" / "at".
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import unicodedata
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any

import jarwis_core

_TR_TRANS = str.maketrans({
    "ç": "c",
    "ğ": "g",
    "ı": "i",
    "İ": "i",
    "ö": "o",
    "ş": "s",
    "ü": "u",
    "â": "a",
    "î": "i",
    "û": "u",
})

MIX_TRIGGER_RE = re.compile(
    r"\b("
    r"mix(?:'?i|i)?m?i?\s*ac|"
    r"miks(?:'?i|i)?m?i?\s*ac|"
    r"karisik\s*listem?i?\s*ac|"
    r"playlist(?:'?i|i)?m?i?\s*ac|"
    r"calma\s*listem?i?\s*ac|"
    r"sarkiyi\s*ac|"
    r"sarki\s*ac|"
    r"bana\s*(?:bir\s*)?sarki\s*ac|"
    r"muzigi\s*ac|"
    r"muzigimi\s*ac|"
    r"muzik\s*ac|"
    r"son\s*(?:actigim\s*)?(?:sarkiyi|muzigi|mixi|videoyu)\s*ac"
    r")\b",
    re.IGNORECASE,
)

# Examples:
#   "Ahmet'e WhatsApp'tan nasılsın yaz"
#   "Mehmet'e mesaj gönder yarın görüşürüz"
#   "Ayşe'ye mesaj at: selam"
#   "Halil'e Telegram'dan iyi akşamlar yaz"
#   "WhatsApp'tan Ahmet'e selam gönder"
_PLATFORM_WORDS = {
    "whatsapp": ("whatsapp", "whatsap", "wp", "watsap", "vatsap"),
    "telegram": ("telegram", "tg"),
    "discord": ("discord", "dc"),
}

_SEND_VERBS = {"gonder", "yolla", "at", "ilet"}
_WRITE_VERBS = {"yaz", "de", "soyle", "ileti"}


def _norm(text: str) -> str:
    lowered = unicodedata.normalize("NFKC", text or "").lower().translate(_TR_TRANS)
    lowered = re.sub(r"[^a-z0-9\s:'\-_/.]", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def _strip_tr_dative(name: str) -> str:
    """Strip Turkish dative suffix (-'e/-'a/-'ye/-'ya) from a contact name."""
    cleaned = name.strip(" \t\r\n,.;:!?\"'")
    # Explicit apostrophe form: "Ahmet'e", "Ayşe'ye", "Halil’e"
    cleaned = re.sub(r"['’](?:y?[ae]|n?[ae])$", "", cleaned, flags=re.IGNORECASE).strip()
    if cleaned and cleaned != name.strip(" \t\r\n,.;:!?\"'"):
        return cleaned
    # No-apostrophe fallback only if word ends cleanly with ye/ya/e/a and is long enough
    words = cleaned.split()
    if not words:
        return ""
    last = words[-1]
    low = _norm(last)
    if len(low) >= 5 and low.endswith(("ye", "ya")) and low not in {"maya", "kaya", "arya"}:
        words[-1] = last[:-2]
    elif len(low) >= 5 and low.endswith(("e", "a")) and low not in {"mustafa", "emre", "ayse", "fatma", "zehra", "sema", "ece", "eda", "tuba", "mert"}:
        # Leave ambiguous common names untouched when there is no apostrophe
        pass
    return " ".join(words).strip()


def _detect_platform(text_norm: str) -> tuple[str, str]:
    """Return (canonical_platform, matched_token) or ('whatsapp', '') default."""
    for platform, aliases in _PLATFORM_WORDS.items():
        for alias in aliases:
            m = re.search(rf"\b{re.escape(alias)}(?:'?(?:tan|ten|dan|ten|ta|te|da|de|a|e))?\b", text_norm)
            if m:
                return platform, m.group(0)
    return "whatsapp", ""


def parse_message_command(raw_text: str) -> dict[str, Any] | None:
    """Parse a natural Turkish messaging command into {platform, contact, text, auto_send}.

    Returns None if the text is not a messaging command.
    """
    raw = str(raw_text or "").strip()
    if not raw or len(raw) < 6:
        return None
    low = raw.translate(str.maketrans({"’": "'"}))
    norm = _norm(low)

    # Must clearly look like a messaging request
    has_msg_keyword = bool(re.search(r"\b(mesaj|yaz|gonder|yolla|at|de|soyle)\b", norm))
    if not has_msg_keyword:
        return None
    has_platform = any(
        re.search(rf"\b{re.escape(a)}(?:'?(?:tan|ten|dan|den|ta|te|da|de))?\b", norm)
        for aliases in _PLATFORM_WORDS.values()
        for a in aliases
    )
    if not has_platform and "mesaj" not in norm:
        return None

    platform, _ = _detect_platform(norm)

    # Remove common conversational lead-ins
    work = re.sub(
        r"^(?:kanka|jarwis|jarvis|hey\s+jarwis|hey\s+jarvis|lutfen|lütfen|hemen|şimdi|simdi|bana)\s+",
        "",
        low,
        flags=re.IGNORECASE,
    ).strip()

    # Pattern A: "<platform>'tan <contact>'e [mesaj] <text> <verb>"
    # Pattern B: "<contact>'e [<platform>'tan] [mesaj] <text> <verb>"
    work_no_plat = re.sub(
        r"\b(?:whatsapp|whatsap|wp|watsap|vatsap|telegram|tg|discord|dc)(?:['’](?:tan|ten|dan|den|ta|te|da|de))?\s*",
        " ",
        work,
        flags=re.IGNORECASE,
    )
    work_no_plat = re.sub(r"\s+", " ", work_no_plat).strip()

    contact = ""
    msg_text = ""
    verb = ""

    # Strongest pattern: colon-delimited body: "Ahmet'e mesaj gönder: nasılsın"
    m_colon = re.match(
        r"^(.+?)(?:['’](?:y?[ae]))\s+(?:bir\s+)?(?:mesaj\s+)?(g[öo]nder|yolla|at|yaz|de|s[öo]yle)\s*[:\-]\s*(.+)$",
        work_no_plat,
        flags=re.IGNORECASE,
    )
    if m_colon:
        contact = _strip_tr_dative(m_colon.group(1))
        verb = _norm(m_colon.group(2))
        msg_text = m_colon.group(3).strip()
    else:
        # Pattern: "<contact>'e [mesaj] <body> <verb>"
        m_end = re.match(
            r"^([A-Za-zÇĞİÖŞÜçğıöşü0-9 ]{2,40}?)(?:['’](?:y?[ae]))\s+(?:bir\s+)?(?:mesaj\s+(?:olarak\s+)?)?(.+?)\s+(g[öo]nder|yolla|at|yaz|de|s[öo]yle|diye\s+yaz|diye\s+g[öo]nder|diye\s+at)\.?$",
            work_no_plat,
            flags=re.IGNORECASE,
        )
        if m_end:
            contact = _strip_tr_dative(m_end.group(1))
            msg_text = m_end.group(2).strip(" \"'“”:")
            verb = _norm(m_end.group(3).replace("diye ", ""))
        else:
            # Pattern: "<contact>'e mesaj <verb> <body>"
            m_mid = re.match(
                r"^([A-Za-zÇĞİÖŞÜçğıöşü0-9 ]{2,40}?)(?:['’](?:y?[ae]))\s+(?:bir\s+)?mesaj\s+(g[öo]nder|yolla|at|yaz)\s+(.+)$",
                work_no_plat,
                flags=re.IGNORECASE,
            )
            if m_mid:
                contact = _strip_tr_dative(m_mid.group(1))
                verb = _norm(m_mid.group(2))
                msg_text = m_mid.group(3).strip(" \"'“”:")
            else:
                # Pattern without apostrophe: "Ahmet mesaj gönder nasılsın"
                m_plain = re.match(
                    r"^([A-Za-zÇĞİÖŞÜçğıöşü0-9 ]{2,35}?)\s+(?:bir\s+)?mesaj\s+(g[öo]nder|yolla|at|yaz)\s+(.+)$",
                    work_no_plat,
                    flags=re.IGNORECASE,
                )
                if m_plain:
                    contact = _strip_tr_dative(m_plain.group(1))
                    verb = _norm(m_plain.group(2))
                    msg_text = m_plain.group(3).strip(" \"'“”:")

    if not contact or not msg_text:
        return None
    if _norm(contact) in {"bana", "kendime", "ekrana", "buraya", "arama", "mesaj"}:
        return None

    # Clean stray trailing "diye"
    msg_text = re.sub(r"\s+diye$", "", msg_text, flags=re.IGNORECASE).strip()
    auto_send = verb in _SEND_VERBS and verb not in _WRITE_VERBS
    return {
        "platform": platform,
        "contact": contact,
        "text": msg_text,
        "auto_send": auto_send,
    }


def _browser_history_paths() -> list[Path]:
    local = Path(os.environ.get("LOCALAPPDATA") or "")
    roaming = Path(os.environ.get("APPDATA") or "")
    candidates = [
        roaming / "Opera Software" / "Opera GX Stable" / "Default" / "History",
        roaming / "Opera Software" / "Opera GX Stable" / "History",
        local / "Google" / "Chrome" / "User Data" / "Default" / "History",
        local / "Microsoft" / "Edge" / "User Data" / "Default" / "History",
        local / "BraveSoftware" / "Brave-Browser" / "User Data" / "Default" / "History",
    ]
    return [p for p in candidates if p.exists()]


def find_latest_youtube_mix_from_history() -> tuple[str, str]:
    """Read a temp copy of local browser History DBs for the latest YouTube Mix or song URL.

    Returns (url, title). Prioritizes Mix URLs (list=RD...) over regular playlists/videos.
    """
    best_mix: tuple[int, str, str] | None = None
    best_video: tuple[int, str, str] | None = None

    for hist_path in _browser_history_paths():
        tmp_path = ""
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".sqlite") as tf:
                tmp_path = tf.name
            shutil.copy2(hist_path, tmp_path)
            conn = sqlite3.connect(f"file:{tmp_path}?mode=ro", uri=True, timeout=1.5)
            try:
                cur = conn.execute(
                    "SELECT url, title, last_visit_time FROM urls "
                    "WHERE url LIKE '%youtube.com/watch%' OR url LIKE '%music.youtube.com/watch%' "
                    "OR url LIKE '%youtube.com/playlist%' "
                    "ORDER BY last_visit_time DESC LIMIT 40"
                )
                for url, title, ts in cur.fetchall():
                    u = str(url or "").strip()
                    t = str(title or "").strip()
                    visit_ts = int(ts or 0)
                    if not u:
                        continue
                    if "list=RD" in u or "list=PL" in u:
                        if best_mix is None or visit_ts > best_mix[0]:
                            best_mix = (visit_ts, u, t)
                    elif best_video is None or visit_ts > best_video[0]:
                        best_video = (visit_ts, u, t)
            finally:
                conn.close()
        except Exception:
            continue
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    if best_mix is not None:
        return best_mix[1], best_mix[2]
    if best_video is not None:
        return best_video[1], best_video[2]
    return "", ""


def _set_clipboard_text(text: str) -> bool:
    if os.name != "nt":
        return False
    try:
        import win32clipboard  # type: ignore
        import win32con  # type: ignore

        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, str(text))
        finally:
            win32clipboard.CloseClipboard()
        return True
    except Exception:
        return False


def _send_vk(vk: int, ctrl: bool = False, alt: bool = False, shift: bool = False) -> None:
    if os.name != "nt":
        return
    u = ctypes.windll.user32
    KEYEVENTF_KEYUP = 0x0002
    VK_CONTROL = 0x11
    VK_MENU = 0x12
    VK_SHIFT = 0x10
    if ctrl:
        u.keybd_event(VK_CONTROL, 0, 0, 0)
    if alt:
        u.keybd_event(VK_MENU, 0, 0, 0)
    if shift:
        u.keybd_event(VK_SHIFT, 0, 0, 0)
    u.keybd_event(vk, 0, 0, 0)
    time.sleep(0.02)
    u.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    if shift:
        u.keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0)
    if alt:
        u.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    if ctrl:
        u.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)


def _paste_text_and_wait(text: str, delay_sec: float = 0.08) -> None:
    if _set_clipboard_text(text):
        _send_vk(0x56, ctrl=True)  # Ctrl+V
        time.sleep(delay_sec)


def _focus_window_by_title(keywords: tuple[str, ...], timeout_sec: float = 4.0) -> bool:
    if os.name != "nt":
        return False
    try:
        import win32gui  # type: ignore
        import win32con  # type: ignore
    except Exception:
        return False

    low_keys = tuple(k.lower() for k in keywords)
    deadline = time.monotonic() + max(0.4, timeout_sec)
    while time.monotonic() < deadline:
        found: list[int] = []

        def _enum(hwnd: int, _extra: Any) -> None:
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = (win32gui.GetWindowText(hwnd) or "").lower()
            if title and any(k in title for k in low_keys):
                found.append(hwnd)

        try:
            win32gui.EnumWindows(_enum, None)
        except Exception:
            pass
        if found:
            hwnd = found[0]
            try:
                if win32gui.IsIconic(hwnd):
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
                return True
            except Exception:
                pass
        time.sleep(0.15)
    return False


class QuickAutomationManager:
    """Stores personal Mix link, last played YouTube link, and favorite contacts."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (jarwis_core.data_dir() / "quick_automations.json")
        self._lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        default: dict[str, Any] = {
            "saved_mix_url": "",
            "saved_mix_title": "",
            "last_youtube_url": "",
            "last_youtube_title": "",
            "contacts": {},
        }
        if not self._path.exists():
            return default
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                default.update(data)
                if not isinstance(default.get("contacts"), dict):
                    default["contacts"] = {}
        except Exception:
            pass
        return default

    def _save(self, data: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._load()

    def record_youtube_url(self, url: str, title: str = "") -> None:
        u = str(url or "").strip()
        if not u or ("youtube.com/watch" not in u and "music.youtube.com/watch" not in u and "youtube.com/playlist" not in u):
            return
        with self._lock:
            data = self._load()
            data["last_youtube_url"] = u
            if title:
                data["last_youtube_title"] = str(title)[:120]
            if "list=RD" in u or "list=PL" in u:
                data["saved_mix_url"] = u
                if title:
                    data["saved_mix_title"] = str(title)[:120]
            self._save(data)

    def set_mix_url(self, url: str, title: str = "") -> dict[str, Any]:
        u = str(url or "").strip()
        if not u.startswith(("http://", "https://")):
            raise ValueError("Geçerli bir YouTube linki gir (https://...).")
        with self._lock:
            data = self._load()
            data["saved_mix_url"] = u
            data["saved_mix_title"] = str(title or "Kayıtlı Mix")[:120]
            self._save(data)
            return data

    def save_contact(self, name: str, phone: str) -> dict[str, Any]:
        clean_name = str(name or "").strip()
        clean_phone = re.sub(r"[^0-9]", "", str(phone or ""))
        if not clean_name or len(clean_phone) < 10:
            raise ValueError("Kişi adı ve en az 10 haneli telefon numarası gerekli.")
        with self._lock:
            data = self._load()
            data["contacts"][_norm(clean_name)] = {"name": clean_name, "phone": clean_phone}
            self._save(data)
            return data

    def delete_contact(self, name: str) -> bool:
        key = _norm(name)
        with self._lock:
            data = self._load()
            if key not in data["contacts"]:
                return False
            del data["contacts"][key]
            self._save(data)
            return True

    def open_saved_mix(self) -> dict[str, Any]:
        with self._lock:
            data = self._load()
        url = str(data.get("saved_mix_url") or "").strip()
        title = str(data.get("saved_mix_title") or "").strip()
        source = "saved_mix"

        if not url:
            hist_url, hist_title = find_latest_youtube_mix_from_history()
            if hist_url:
                url = hist_url
                title = hist_title
                source = "browser_history"
                self.record_youtube_url(hist_url, hist_title)

        if not url and data.get("last_youtube_url"):
            url = str(data["last_youtube_url"])
            title = str(data.get("last_youtube_title") or "")
            source = "last_youtube"

        if not url:
            url = "https://www.youtube.com/results?search_query=mix"
            title = "YouTube Mix"
            source = "fallback_search"

        webbrowser.open(url)
        label = f" ({title[:48]})" if title else ""
        return {
            "matched": True,
            "success": True,
            "kind": "open_mix",
            "source": source,
            "url": url,
            "title": title,
            "message": f"Mix doğrudan YouTube'da açıldı{label}.",
        }

    def send_quick_message(self, cmd: dict[str, Any]) -> dict[str, Any]:
        platform = str(cmd.get("platform") or "whatsapp").lower()
        contact = str(cmd.get("contact") or "").strip()
        text = str(cmd.get("text") or "").strip()
        auto_send = bool(cmd.get("auto_send", False))
        if not contact or not text:
            return {"matched": False, "success": False, "error": "Kişi veya mesaj boş."}

        with self._lock:
            contacts = self._load().get("contacts") or {}
        saved = contacts.get(_norm(contact))
        saved_phone = str(saved.get("phone") or "") if isinstance(saved, dict) else ""

        # Fast-path 1: Saved WhatsApp phone number -> instant deep link!
        if platform == "whatsapp" and saved_phone:
            from whatsapp_automation import WhatsAppAutomation

            res = WhatsAppAutomation().send_message(
                phone=saved_phone,
                text=text,
                prefer_desktop=True,
                background=False,
                auto_send=auto_send,
            )
            return {
                "matched": True,
                "success": bool(res.get("success")),
                "kind": "quick_message",
                "platform": "whatsapp",
                "contact": contact,
                "auto_send": auto_send,
                "method": "direct_phone_uri",
                "message": (
                    f"{contact} kişisine WhatsApp mesajı gönderildi."
                    if auto_send
                    else f"{contact} sohbeti açıldı ve mesaj yazıldı."
                ),
            }

        # Fast-path 2: Deterministic UI search + top chat + paste (no LLM!)
        if platform == "whatsapp":
            try:
                webbrowser.open("whatsapp://")
            except Exception:
                pass
            focused = _focus_window_by_title(("whatsapp",), timeout_sec=2.0)
            if not focused:
                webbrowser.open("https://web.whatsapp.com/")
                focused = _focus_window_by_title(("whatsapp",), timeout_sec=5.0)
            if not focused:
                return {
                    "matched": True,
                    "success": False,
                    "kind": "quick_message",
                    "platform": "whatsapp",
                    "message": "WhatsApp penceresi bulunamadı; açılınca tekrar dene.",
                }
            time.sleep(0.25)
            # Focus search bar in WhatsApp Desktop (Ctrl+F) / clear previous search
            _send_vk(0x46, ctrl=True)
            time.sleep(0.18)
            _send_vk(0x41, ctrl=True)  # Ctrl+A
            _send_vk(0x08)  # Backspace
            time.sleep(0.06)
            _paste_text_and_wait(contact, delay_sec=0.45)
            # Pick the top matching chat
            _send_vk(0x28)  # Arrow Down
            time.sleep(0.10)
            _send_vk(0x0D)  # Enter
            time.sleep(0.35)
            # Paste message text into input box
            _paste_text_and_wait(text, delay_sec=0.10)
            if auto_send:
                _send_vk(0x0D)  # Enter to send
            return {
                "matched": True,
                "success": True,
                "kind": "quick_message",
                "platform": "whatsapp",
                "contact": contact,
                "auto_send": auto_send,
                "method": "ui_search_paste",
                "message": (
                    f"WhatsApp'ta {contact} açıldı ve mesaj gönderildi."
                    if auto_send
                    else f"WhatsApp'ta {contact} açıldı ve mesaj yazma kutusuna yazıldı."
                ),
            }

        if platform == "telegram":
            focused = _focus_window_by_title(("telegram",), timeout_sec=1.5)
            if not focused:
                webbrowser.open("tg://")
                focused = _focus_window_by_title(("telegram",), timeout_sec=3.5)
            if not focused:
                return {
                    "matched": True,
                    "success": False,
                    "kind": "quick_message",
                    "platform": "telegram",
                    "message": "Telegram uygulaması bulunamadı.",
                }
            time.sleep(0.20)
            _send_vk(0x46, ctrl=True)  # Ctrl+F search
            time.sleep(0.12)
            _send_vk(0x41, ctrl=True)
            _send_vk(0x08)
            _paste_text_and_wait(contact, delay_sec=0.40)
            _send_vk(0x28)  # Down
            time.sleep(0.08)
            _send_vk(0x0D)  # Enter
            time.sleep(0.30)
            _paste_text_and_wait(text, delay_sec=0.10)
            if auto_send:
                _send_vk(0x0D)
            return {
                "matched": True,
                "success": True,
                "kind": "quick_message",
                "platform": "telegram",
                "contact": contact,
                "auto_send": auto_send,
                "method": "ui_search_paste",
                "message": (
                    f"Telegram'da {contact} açıldı ve mesaj gönderildi."
                    if auto_send
                    else f"Telegram'da {contact} açıldı ve mesaj yazıldı."
                ),
            }

        if platform == "discord":
            focused = _focus_window_by_title(("discord",), timeout_sec=1.5)
            if not focused:
                webbrowser.open("discord://")
                focused = _focus_window_by_title(("discord",), timeout_sec=3.5)
            if not focused:
                return {
                    "matched": True,
                    "success": False,
                    "kind": "quick_message",
                    "platform": "discord",
                    "message": "Discord uygulaması bulunamadı.",
                }
            time.sleep(0.20)
            _send_vk(0x4B, ctrl=True)  # Ctrl+K quick switcher
            time.sleep(0.18)
            _paste_text_and_wait(contact, delay_sec=0.35)
            _send_vk(0x0D)  # Enter
            time.sleep(0.30)
            _paste_text_and_wait(text, delay_sec=0.10)
            if auto_send:
                _send_vk(0x0D)
            return {
                "matched": True,
                "success": True,
                "kind": "quick_message",
                "platform": "discord",
                "contact": contact,
                "auto_send": auto_send,
                "method": "ui_quick_switcher",
                "message": (
                    f"Discord'da {contact} açıldı ve mesaj gönderildi."
                    if auto_send
                    else f"Discord'da {contact} açıldı ve mesaj yazıldı."
                ),
            }

        return {"matched": False, "success": False, "error": f"Desteklenmeyen platform: {platform}"}

    def try_handle_text(self, text: str) -> dict[str, Any] | None:
        """Match and execute a deterministic quick automation if applicable."""
        raw = str(text or "").strip()
        if not raw:
            return None
        norm = _norm(raw)

        # 1) Saved/recent YouTube Mix trigger
        if MIX_TRIGGER_RE.search(norm):
            return self.open_saved_mix()

        # 2) Messaging automation trigger
        msg_cmd = parse_message_command(raw)
        if msg_cmd is not None:
            return self.send_quick_message(msg_cmd)

        return None

"""Telegram Bot remote-control bridge for JARWIS OMEGA.

Runs a zero-dependency Telegram Bot API long-polling loop inside the JARWIS
backend so the owner can reach JARWIS from anywhere via Telegram, chat in
natural language, inspect live PC telemetry/screenshots, and execute any
JARWIS system, app, shell, or Screen Pilot action remotely.
"""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from ai_client import generate_text, generate_vision
from jarwis_core import data_dir
from settings_store import load_secret, load_settings, save_secret
try:
    import skydive_overlay
except Exception:
    skydive_overlay = None  # type: ignore[assignment]

try:
    import requests
    _TG_SESSION: requests.Session | None = requests.Session()
    _LOCAL_SESSION: requests.Session | None = requests.Session()
except Exception:
    requests = None  # type: ignore[assignment]
    _TG_SESSION = None
    _LOCAL_SESSION = None


SECRET_KEY_TOKEN = "telegram_bot_token"
PAIR_CODE_TTL_SEC = 900
MAX_HISTORY_PER_CHAT = 14
MAX_TELEGRAM_TEXT = 3900

TELEGRAM_COMMANDS: dict[str, dict[str, str]] = {
    "ram.force_clean": {"endpoint": "/api/ram/force_clean", "risk": "medium", "label": "RAM temizliği"},
    "ram.clean_standby": {"endpoint": "/api/ram/clean_standby", "risk": "low", "label": "Standby RAM temizliği"},
    "temp.clean_all": {"endpoint": "/api/temp/clean", "risk": "medium", "label": "Temp dosyaları temizliği"},
    "network.apply_qos": {"endpoint": "/api/network/qos/apply", "risk": "medium", "label": "Ağ önceliği uygula"},
    "network.remove_qos": {"endpoint": "/api/network/qos/remove", "risk": "low", "label": "Ağ önceliğini kaldır"},
    "network.enable_killswitch": {"endpoint": "/api/network/killswitch/enable", "risk": "high", "label": "Ağ kill switch aç"},
    "network.disable_killswitch": {"endpoint": "/api/network/killswitch/disable", "risk": "medium", "label": "Ağ kill switch kapat"},
    "firewall.block_ip": {"endpoint": "/api/firewall/block", "risk": "high", "label": "IP engelle"},
    "firewall.unblock_ip": {"endpoint": "/api/firewall/unblock", "risk": "medium", "label": "IP engelini kaldır"},
    "game.optimize_now": {"endpoint": "/api/game/optimize", "risk": "medium", "label": "Oyun optimizasyonu"},
    "game.restore_balanced": {"endpoint": "/api/game/restore", "risk": "low", "label": "Dengeli moda geri dön"},
    "game.launch_framegen": {"endpoint": "/api/game/framegen/launch", "risk": "medium", "label": "Frame generation başlat"},
    "performance.turbo_on": {"endpoint": "/api/performance/turbo/apply", "risk": "medium", "label": "FPS Turbo aç"},
    "performance.turbo_off": {"endpoint": "/api/performance/turbo/restore", "risk": "low", "label": "FPS Turbo kapat"},
    "automation.add_profile": {"endpoint": "/api/automation/profile", "risk": "high", "label": "Otomasyon profili ekle"},
    "automation.add_rule": {"endpoint": "/api/automation/rule", "risk": "high", "label": "Otomasyon kuralı ekle"},
    "system.set_priority": {"endpoint": "/api/system/process/priority", "risk": "medium", "label": "Süreç önceliği değiştir"},
    "system.kill_process": {"endpoint": "/api/system/process/kill", "risk": "high", "label": "Süreç kapat"},
    "system.service_control": {"endpoint": "/api/system/service", "risk": "high", "label": "Windows servisi değiştir"},
    "system.set_power": {"endpoint": "/api/system/power", "risk": "medium", "label": "Güç planı değiştir"},
    "system.autostart": {"endpoint": "/api/system/autostart", "risk": "high", "label": "Windows başlangıcı değiştir"},
    "system.schedule": {"endpoint": "/api/system/schedule", "risk": "high", "label": "Zamanlanmış sistem aksiyonu"},
    "system.run_shell": {"endpoint": "/api/system/shell", "risk": "critical", "label": "CMD/PowerShell komutu çalıştır"},
    "guardian.apply_now": {"endpoint": "/api/guardian/apply", "risk": "medium", "label": "Guardian optimizasyonu"},
    "guardian.policy": {"endpoint": "/api/guardian/policy", "risk": "medium", "label": "Guardian politikası"},
    "profile.update": {"endpoint": "/api/profile", "risk": "low", "label": "Profil güncelle"},
    "memory.add": {"endpoint": "/api/memory", "risk": "low", "label": "Hafızaya ekle"},
    "tasks.create": {"endpoint": "/api/tasks", "risk": "low", "label": "Görev oluştur"},
    "projects.create": {"endpoint": "/api/projects", "risk": "low", "label": "Proje oluştur"},
    "wellness.log_water": {"endpoint": "/api/wellness/log/water", "risk": "low", "label": "Su kaydı ekle"},
    "wellness.log_exercise": {"endpoint": "/api/wellness/log/exercise", "risk": "low", "label": "Egzersiz kaydı ekle"},
    "wellness.log_sleep": {"endpoint": "/api/wellness/log/sleep", "risk": "low", "label": "Uyku kaydı ekle"},
    "wellness.log_meal": {"endpoint": "/api/wellness/log/meal", "risk": "low", "label": "Öğün kaydı ekle"},
    "integrations.whatsapp_send": {"endpoint": "/api/integrations/whatsapp/send", "risk": "high", "label": "WhatsApp mesaj otomasyonu"},
    "integrations.open_app": {"endpoint": "/api/integrations/open-app", "risk": "medium", "label": "Uygulama aç"},
    "downloads.start": {"endpoint": "/api/downloads", "risk": "low", "label": "Dosya indir"},
    "screen.capture": {"endpoint": "/api/screen-pilot/capture", "risk": "low", "label": "Ekran görüntüsü al"},
    "screen.action": {"endpoint": "direct", "risk": "low", "label": "Hızlı klavye/fare kontrolü"},
    "screen.pilot": {"endpoint": "/api/screen-pilot/loop", "risk": "medium", "label": "Ekran Pilotu ile UI kontrolü"},
}


TELEGRAM_SYSTEM_PROMPT = """Sen JARWIS OMEGA'sın; kullanıcının Windows bilgisayarında çalışan kişisel yapay zeka asistanısın ve şu anda kullanıcıyla Telegram üzerinden uzaktan iletişim kuruyorsun.
Kullanıcıya samimi, zeki ve enerjik Türkçe ile yanıt ver ("Kanka" hitabını doğal şekilde kullan).

Kullanıcı uzaktan PC'sinde herhangi bir işlem istediğinde, yanıtının EN SONUNA tek bir ```json ... ``` bloğu ekle.
Bu JSON bloğu yerel JARWIS sunucusunda otomatik olarak çalıştırılacak ve sonucu + işlem SONRASI ekran görüntüsü Telegram'a gönderilecektir.
Eğer sadece sohbet/bilgi sorusu ise JSON bloğu ekleme.

Desteklenen komutlar ("module" ve "action" alanları):
- screen.action {"type": "key", "key": "media_play_pause | f | k | j | l | m | c | t | esc | f11 | space | volume_up | volume_down | volume_mute | media_next | media_prev"} -> ANINDA tuş/medya/tam ekran kontrolü! (Video durdur/oynat, ses aç/kıs, tam ekran yap/çık için PowerShell YERİNE BUNU kullan!)
- screen.action {"type": "hotkey", "keys": ["ctrl", "w"]} -> Kısayol çalıştır (ctrl+w sekme kapat, ctrl+t yeni sekme, ctrl+l adres çubuğu, alt+f4 pencere kapat, win+d masaüstü, ctrl+r yenile)
- screen.action {"type": "scroll", "amount": -4} -> Ekranı kaydır
- screen.action {"type": "type", "text": "metin"} -> Odaklı kutuya yaz
- screen.pilot {"prompt": "ekranda yapılacak adım"} -> Karmaşık görsel UI kontrolü (ör. YouTube'da video aç, ekranda butona tıkla)
- integrations.open_app {"name": "spotify | steam | chrome | opera gx | discord | notepad | calc | ..."} -> Uygulama aç/öne getir
- screen.capture {} -> PC ekranının o anki görüntüsünü alıp Telegram'a fotoğraf olarak gönder
- ram.force_clean {} -> RAM ve standby bellek temizle
- ram.clean_standby {} -> Sadece standby bellek temizle
- temp.clean_all {} -> Geçici (Temp) dosyaları temizle
- system.run_shell {"command": "powershell komutu", "shell": "powershell"} -> Windows'ta herhangi bir PowerShell/CMD komutu çalıştır
- system.kill_process {"name": "notepad.exe"} veya {"pid": 1234} -> Süreç kapat
- system.set_power {"plan": "balanced | high_performance | power_saver"} veya {"action": "lock | sleep | shutdown | restart"} -> Güç/oturum yönetimi
- system.schedule {"action": "notify | open_url | lock | sleep | shutdown", "delay_sec": 60, "params": {...}} -> Zamanlanmış işlem
- integrations.whatsapp_send {"contact": "İsim", "text": "Mesaj"} -> WhatsApp mesajı gönder
- game.optimize_now {} / game.restore_balanced {} -> Oyun optimizasyonu
- performance.turbo_on {} / performance.turbo_off {} -> FPS Turbo modu
- network.apply_qos {} / network.enable_killswitch {} / network.disable_killswitch {} -> Ağ yönetimi
- firewall.block_ip {"ip": "1.2.3.4"} / firewall.unblock_ip {"ip": "1.2.3.4"} -> Güvenlik duvarı
- tasks.create {"title": "...", "priority": "normal|high"} -> Görev ekle
- memory.add {"text": "..."} -> Kalıcı hafızaya not ekle
- downloads.start {"url": "https://..."} -> Dosya indir

JSON biçimi:
```json
{
  "jarwis_command": {
    "module": "system",
    "action": "run_shell",
    "params": {
      "command": "Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 8 Name, @{N='MB';E={[math]::Round($_.WorkingSet64/1MB,1)}}"
    }
  }
}
```
Birden fazla adım gerekiyorsa `"jarwis_commands": [ ... ]` listesi de kullanabilirsin.
Önemli: Bir komut çalıştıracaksan kullanıcıya "yaptım/tamamlandı" diye kesin konuşma; "Hemen çalıştırıyorum kanka, sonucu iletiyorum..." de çünkü komutun gerçek çıktısı hemen ardından Telegram'a gönderilecek."""


def _tg_api_url(token: str, method: str) -> str:
    return f"https://api.telegram.org/bot{urllib.parse.quote(token.strip(), safe=':')}/{method}"


def _tg_post_json(token: str, method: str, payload: dict[str, Any], timeout: int = 35) -> dict[str, Any]:
    url = _tg_api_url(token, method)
    if _TG_SESSION is not None:
        resp = _TG_SESSION.post(url, json=payload, timeout=timeout)
        if resp.status_code >= 400:
            raise urllib.error.HTTPError(url, resp.status_code, resp.reason or "", resp.headers, None)
        data = resp.json()
    else:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=raw,
            method="POST",
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    if not data.get("ok"):
        raise RuntimeError(data.get("description") or f"Telegram API error on {method}")
    return data


def _tg_download_file(token: str, file_id: str, timeout: int = 25) -> bytes:
    info = _tg_post_json(token, "getFile", {"file_id": file_id}, timeout=timeout)
    file_path = str((info.get("result") or {}).get("file_path") or "")
    if not file_path:
        raise RuntimeError("Telegram file_path alınamadı")
    file_url = f"https://api.telegram.org/file/bot{urllib.parse.quote(token.strip(), safe=':')}/{file_path.lstrip('/')}"
    if _TG_SESSION is not None:
        resp = _TG_SESSION.get(file_url, timeout=timeout)
        resp.raise_for_status()
        return resp.content
    with urllib.request.urlopen(file_url, timeout=timeout) as resp:
        return resp.read()


def _tg_post_video(
    token: str,
    chat_id: str,
    video_path: str,
    caption: str = "",
    timeout: int = 45,
) -> dict[str, Any]:
    url = _tg_api_url(token, "sendVideo")
    data: dict[str, str] = {"chat_id": str(chat_id), "supports_streaming": "true"}
    if caption:
        data["caption"] = caption[:1000]
    with open(video_path, "rb") as vf:
        if _TG_SESSION is not None:
            resp = _TG_SESSION.post(
                url,
                data=data,
                files={"video": ("screen.mp4", vf, "video/mp4")},
                timeout=timeout,
            )
            return resp.json()
        import requests as _req  # type: ignore

        resp = _req.post(
            url,
            data=data,
            files={"video": ("screen.mp4", vf, "video/mp4")},
            timeout=timeout,
        )
        return resp.json()


def _transcribe_telegram_voice_locally(audio_bytes: bytes, suffix: str = ".ogg") -> str:
    """Transcribe Telegram voice/audio notes offline using faster-whisper + PyAV compat patch."""
    import tempfile
    import os as _os

    try:
        import av  # type: ignore

        _orig_open = av.open
        if not getattr(_orig_open, "_jarwis_metadata_patched", False):
            def _compat_open(*args: Any, **kwargs: Any) -> Any:
                kwargs.pop("metadata_errors", None)
                return _orig_open(*args, **kwargs)

            _compat_open._jarwis_metadata_patched = True  # type: ignore[attr-defined]
            av.open = _compat_open
    except Exception:
        pass

    from faster_whisper import WhisperModel

    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tf:
            tf.write(audio_bytes)
            tmp_path = tf.name
        model = WhisperModel("tiny", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(tmp_path, language="tr", beam_size=1, vad_filter=True)
        return " ".join(s.text.strip() for s in segments if s.text).strip()
    finally:
        if tmp_path:
            try:
                _os.unlink(tmp_path)
            except OSError:
                pass


def _tg_post_photo(
    token: str,
    chat_id: str,
    image_bytes: bytes,
    caption: str = "",
    filename: str = "screen.png",
    timeout: int = 30,
) -> dict[str, Any]:
    boundary = f"----JarwisTgBoundary{uuid.uuid4().hex}"
    parts: list[bytes] = []

    def add_field(name: str, value: str) -> None:
        parts.append(f"--{boundary}\r\n".encode("utf-8"))
        parts.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        parts.append(f"{value}\r\n".encode("utf-8"))

    add_field("chat_id", str(chat_id))
    if caption:
        add_field("caption", caption[:1024])

    parts.append(f"--{boundary}\r\n".encode("utf-8"))
    parts.append(
        f'Content-Disposition: form-data; name="photo"; filename="{filename}"\r\n'
        f"Content-Type: image/png\r\n\r\n".encode("utf-8")
    )
    parts.append(image_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))

    body = b"".join(parts)
    url = _tg_api_url(token, "sendPhoto")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    if not data.get("ok"):
        raise RuntimeError(data.get("description") or "Telegram sendPhoto error")
    return data


def _extract_commands(text: str) -> tuple[str, list[dict[str, Any]]]:
    """Extract jarwis_command or jarwis_commands JSON block and return (clean_text, commands)."""
    source = str(text or "")
    commands: list[dict[str, Any]] = []
    cleaned = source

    fenced = list(re.finditer(r"```json\s*([\s\S]*?)```", source, flags=re.IGNORECASE))
    if fenced:
        last = fenced[-1]
        try:
            parsed = json.loads(last.group(1))
            if isinstance(parsed, dict):
                if isinstance(parsed.get("jarwis_command"), dict):
                    commands.append(parsed["jarwis_command"])
                elif isinstance(parsed.get("jarwis_commands"), list):
                    commands.extend(c for c in parsed["jarwis_commands"] if isinstance(c, dict))
                if commands:
                    cleaned = (source[: last.start()] + source[last.end() :]).strip()
        except json.JSONDecodeError:
            pass

    if not commands and ('"jarwis_command"' in source or '"jarwis_commands"' in source):
        idx = max(source.rfind('"jarwis_command"'), source.rfind('"jarwis_commands"'))
        for start in range(idx, -1, -1):
            if source[start] != "{":
                continue
            depth = 0
            in_str = False
            esc = False
            for i in range(start, len(source)):
                ch = source[i]
                if esc:
                    esc = False
                    continue
                if ch == "\\":
                    esc = True
                    continue
                if ch == '"':
                    in_str = not in_str
                    continue
                if in_str:
                    continue
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidate = source[start : i + 1]
                        try:
                            parsed = json.loads(candidate)
                            if isinstance(parsed, dict):
                                if isinstance(parsed.get("jarwis_command"), dict):
                                    commands.append(parsed["jarwis_command"])
                                elif isinstance(parsed.get("jarwis_commands"), list):
                                    commands.extend(c for c in parsed["jarwis_commands"] if isinstance(c, dict))
                                if commands:
                                    cleaned = (source[:start] + source[i + 1 :]).strip()
                        except json.JSONDecodeError:
                            pass
                        break
            if commands:
                break

    return cleaned.strip(), commands


class TelegramBridge:
    """Background Telegram Bot polling bridge with pairing and full PC control."""

    def __init__(self, local_base_url: str = "http://127.0.0.1:8888", state_dir: Path | None = None) -> None:
        self.local_base_url = local_base_url.rstrip("/")
        self.state_dir = Path(state_dir) if state_dir else data_dir()
        self.state_path = self.state_dir / "telegram_bridge.json"
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._offset = 0
        self._bot_info: dict[str, Any] = {}
        self._last_error = ""
        self._last_poll_at = 0.0
        self._running = False
        self._histories: dict[str, deque[dict[str, str]]] = {}
        self._pending_confirmations: dict[str, dict[str, Any]] = {}
        self._unauthorized_cooldown: dict[str, float] = {}
        self._ensure_state()

    def _default_state(self) -> dict[str, Any]:
        return {
            "enabled": False,
            "allowed_chat_ids": [],
            "paired_chats": {},
            "pair_code": "",
            "pair_code_expires_at": 0.0,
            "notify_on_startup": False,
        }

    def _ensure_state(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        if not self.state_path.exists():
            self._save_state(self._default_state())

    def _load_state(self) -> dict[str, Any]:
        try:
            if self.state_path.exists():
                raw = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    merged = self._default_state()
                    merged.update(raw)
                    return merged
        except (OSError, json.JSONDecodeError):
            pass
        return self._default_state()

    def _save_state(self, state: dict[str, Any]) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_token(self) -> str:
        token = load_secret(SECRET_KEY_TOKEN) or os.environ.get("JARWIS_TELEGRAM_BOT_TOKEN", "")
        return str(token or "").strip()

    def status(self) -> dict[str, Any]:
        with self._lock:
            state = self._load_state()
            token = self.get_token()
            pair_code = str(state.get("pair_code") or "")
            expires_at = float(state.get("pair_code_expires_at") or 0.0)
            if pair_code and time.time() > expires_at:
                pair_code = ""
                expires_at = 0.0
            return {
                "enabled": bool(state.get("enabled")),
                "running": bool(self._running and self._thread and self._thread.is_alive()),
                "token_saved": bool(token),
                "bot_username": str(self._bot_info.get("username") or ""),
                "bot_name": str(self._bot_info.get("first_name") or ""),
                "allowed_chat_ids": list(state.get("allowed_chat_ids") or []),
                "paired_chats": state.get("paired_chats") or {},
                "pair_code": pair_code,
                "pair_code_expires_in_sec": max(0, int(expires_at - time.time())) if pair_code else 0,
                "notify_on_startup": bool(state.get("notify_on_startup")),
                "last_error": self._last_error,
                "last_poll_at": self._last_poll_at,
            }

    def configure(
        self,
        *,
        token: str | None = None,
        enabled: bool | None = None,
        allowed_chat_ids: list[str] | None = None,
        notify_on_startup: bool | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            state = self._load_state()
            if token is not None:
                clean_token = str(token).strip()
                if clean_token:
                    save_secret(SECRET_KEY_TOKEN, clean_token)
                elif token == "":
                    save_secret(SECRET_KEY_TOKEN, "")
            if enabled is not None:
                state["enabled"] = bool(enabled)
            if allowed_chat_ids is not None:
                cleaned = [str(cid).strip() for cid in allowed_chat_ids if str(cid).strip()]
                state["allowed_chat_ids"] = list(dict.fromkeys(cleaned))
            if notify_on_startup is not None:
                state["notify_on_startup"] = bool(notify_on_startup)
            self._save_state(state)

        if state.get("enabled") and self.get_token():
            self.start()
        elif not state.get("enabled"):
            self.stop()
        return self.status()

    def generate_pair_code(self) -> dict[str, Any]:
        code = f"{secrets.randbelow(900000) + 100000}"
        with self._lock:
            state = self._load_state()
            state["pair_code"] = code
            state["pair_code_expires_at"] = time.time() + PAIR_CODE_TTL_SEC
            self._save_state(state)
        return self.status()

    def unpair_chat(self, chat_id: str) -> dict[str, Any]:
        target = str(chat_id or "").strip()
        with self._lock:
            state = self._load_state()
            state["allowed_chat_ids"] = [c for c in state.get("allowed_chat_ids", []) if str(c) != target]
            paired = state.get("paired_chats") or {}
            paired.pop(target, None)
            state["paired_chats"] = paired
            self._save_state(state)
        return self.status()

    def start(self) -> bool:
        token = self.get_token()
        state = self._load_state()
        if not state.get("enabled") or not token:
            return False
        if self._thread and self._thread.is_alive():
            return True
        self._stop_event.clear()
        self._last_error = ""
        self._thread = threading.Thread(target=self._poll_loop, name="JarwisTelegramBridge", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop_event.set()
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def send_text(self, chat_id: str, text: str, reply_markup: dict[str, Any] | None = None) -> None:
        token = self.get_token()
        if not token or not chat_id:
            return
        content = str(text or "").strip() or "(boş yanıt)"
        chunks = [content[i : i + MAX_TELEGRAM_TEXT] for i in range(0, len(content), MAX_TELEGRAM_TEXT)]
        for idx, chunk in enumerate(chunks):
            payload: dict[str, Any] = {"chat_id": str(chat_id), "text": chunk}
            if reply_markup and idx == len(chunks) - 1:
                payload["reply_markup"] = reply_markup
            try:
                _tg_post_json(token, "sendMessage", payload, timeout=20)
            except Exception as exc:
                self._last_error = str(exc)

    def _send_chat_action(self, chat_id: str, action: str = "typing") -> None:
        token = self.get_token()
        if not token:
            return
        try:
            _tg_post_json(token, "sendChatAction", {"chat_id": str(chat_id), "action": action}, timeout=8)
        except Exception:
            pass

    def _poll_loop(self) -> None:
        token = self.get_token()
        try:
            me = _tg_post_json(token, "getMe", {}, timeout=15)
            self._bot_info = me.get("result") or {}
            self._running = True
            self._last_error = ""
            state = self._load_state()
            if state.get("notify_on_startup"):
                for cid in state.get("allowed_chat_ids") or []:
                    self.send_text(str(cid), "🟢 JARWIS OMEGA aktif kanka! Telegram üzerinden emrindeyim.")
        except Exception as exc:
            self._last_error = f"Bot bağlantısı başarısız: {exc}"
            self._running = False
            return

        backoff = 2.0
        while not self._stop_event.is_set():
            token = self.get_token()
            state = self._load_state()
            if not token or not state.get("enabled"):
                break
            try:
                resp = _tg_post_json(
                    token,
                    "getUpdates",
                    {
                        "offset": self._offset,
                        "timeout": 25,
                        "allowed_updates": ["message", "callback_query"],
                    },
                    timeout=35,
                )
                self._last_poll_at = time.time()
                self._last_error = ""
                backoff = 2.0
                for update in resp.get("result") or []:
                    uid = int(update.get("update_id") or 0)
                    if uid >= self._offset:
                        self._offset = uid + 1
                    self._handle_update(update)
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
                self._last_error = f"Telegram HTTP {exc.code}: {body[:200]}"
                if exc.code in (401, 404):
                    break
                self._stop_event.wait(backoff)
                backoff = min(backoff * 1.5, 30.0)
            except Exception as exc:
                self._last_error = str(exc)[:240]
                self._stop_event.wait(backoff)
                backoff = min(backoff * 1.5, 30.0)

        self._running = False

    def _is_authorized(self, chat_id: str) -> bool:
        state = self._load_state()
        allowed = {str(c) for c in (state.get("allowed_chat_ids") or [])}
        env_chat = str(os.environ.get("JARWIS_TELEGRAM_CHAT_ID") or "").strip()
        if env_chat:
            allowed.add(env_chat)
        return str(chat_id) in allowed

    def _try_pair(self, chat_id: str, code: str, sender: dict[str, Any]) -> bool:
        clean_code = str(code or "").strip()
        if not clean_code:
            return False
        with self._lock:
            state = self._load_state()
            expected = str(state.get("pair_code") or "").strip()
            expires_at = float(state.get("pair_code_expires_at") or 0.0)
            if not expected or time.time() > expires_at or not secrets.compare_digest(clean_code, expected):
                return False
            allowed = [str(c) for c in (state.get("allowed_chat_ids") or [])]
            if chat_id not in allowed:
                allowed.append(chat_id)
            state["allowed_chat_ids"] = allowed
            paired = state.get("paired_chats") or {}
            paired[chat_id] = {
                "username": str(sender.get("username") or ""),
                "first_name": str(sender.get("first_name") or ""),
                "paired_at": time.time(),
            }
            state["paired_chats"] = paired
            state["pair_code"] = ""
            state["pair_code_expires_at"] = 0.0
            self._save_state(state)
            return True

    def _handle_update(self, update: dict[str, Any]) -> None:
        if "callback_query" in update:
            self._handle_callback(update["callback_query"])
            return
        msg = update.get("message")
        if not isinstance(msg, dict):
            return
        chat = msg.get("chat") or {}
        chat_id = str(chat.get("id") or "")
        if not chat_id:
            return
        sender = msg.get("from") or {}
        photos = msg.get("photo") if isinstance(msg.get("photo"), list) else []
        voice = msg.get("voice") if isinstance(msg.get("voice"), dict) else None
        audio = msg.get("audio") if isinstance(msg.get("audio"), dict) else None
        text = str(msg.get("text") or msg.get("caption") or "").strip()
        if not text and not photos and not voice and not audio:
            if self._is_authorized(chat_id):
                self.send_text(chat_id, "Kanka yazılı mesaj, sesli mesaj, komut (/help) veya görsel gönderebilirsin.")
            return

        # Pairing command works before authorization
        pair_match = re.match(r"^/(?:start|pair)(?:\s+(\S+))?$", text, flags=re.IGNORECASE)
        if not self._is_authorized(chat_id):
            if pair_match and pair_match.group(1):
                if self._try_pair(chat_id, pair_match.group(1), sender):
                    self.send_text(
                        chat_id,
                        "✅ Eşleştirme başarılı kanka! Artık bu Telegram sohbetinden JARWIS'e istediğin her şeyi yaptırabilirsin.\n"
                        "Komutları görmek için /help yaz veya direkt sohbet et.",
                    )
                    return
                self.send_text(chat_id, "❌ Eşleştirme kodu geçersiz veya süresi dolmuş.")
                return
            now = time.monotonic()
            if now - self._unauthorized_cooldown.get(chat_id, 0.0) > 10.0:
                self._unauthorized_cooldown[chat_id] = now
                self.send_text(
                    chat_id,
                    f"🔒 Bu sohbet henüz JARWIS ile eşleştirilmedi.\n"
                    f"Chat ID'n: {chat_id}\n\n"
                    f"JARWIS Ayarlar > Telegram panelinden 'Kod Üret'e basıp burada `/pair KOD` yaz.",
                )
            return

        # Authorized user: handle in worker thread so polling stays responsive
        if voice or audio:
            media = voice or audio
            file_id = str(media.get("file_id") or "") if isinstance(media, dict) else ""
            suffix = ".ogg" if voice else ".mp3"
            if file_id:
                threading.Thread(
                    target=self._process_authorized_voice,
                    args=(chat_id, file_id, suffix),
                    daemon=True,
                ).start()
                return

        if photos:
            best_photo = max(photos, key=lambda p: int(p.get("file_size") or 0) if isinstance(p, dict) else 0)
            file_id = str(best_photo.get("file_id") or "") if isinstance(best_photo, dict) else ""
            if file_id:
                threading.Thread(
                    target=self._process_authorized_photo,
                    args=(chat_id, file_id, text),
                    daemon=True,
                ).start()
                return

        threading.Thread(
            target=self._process_authorized_message,
            args=(chat_id, text),
            daemon=True,
        ).start()

    def _handle_callback(self, query: dict[str, Any]) -> None:
        qid = str(query.get("id") or "")
        data = str(query.get("data") or "")
        msg = query.get("message") or {}
        chat_id = str((msg.get("chat") or {}).get("id") or "")
        token = self.get_token()
        if qid and token:
            try:
                _tg_post_json(token, "answerCallbackQuery", {"callback_query_id": qid}, timeout=8)
            except Exception:
                pass
        if not chat_id or not self._is_authorized(chat_id):
            return
        if ":" not in data:
            return
        decision, action_id = data.split(":", 1)
        pending = self._pending_confirmations.pop(action_id, None)
        if not pending or pending.get("chat_id") != chat_id:
            self.send_text(chat_id, "⚠️ Bu onay isteğinin süresi dolmuş.")
            return
        if decision != "approve":
            self.send_text(chat_id, "↩️ İşlem iptal edildi kanka.")
            return
        cmd = pending["cmd"]
        threading.Thread(
            target=self._execute_and_report,
            args=(chat_id, [cmd], True),
            daemon=True,
        ).start()

    def _process_authorized_message(self, chat_id: str, text: str) -> None:
        lower = text.lower().strip()
        if lower in ("/start", "/help", "/yardim"):
            self.send_text(
                chat_id,
                "🤖 **JARWIS OMEGA Uzaktan Kontrol**\n\n"
                "Bana normal mesaj yazarak bilgisayarda istediğin her şeyi yaptırabilirsin:\n"
                "• \"RAM'i temizle\"\n"
                "• \"Spotify'ı aç\"\n"
                "• \"Masaüstündeki dosyaları listele\"\n"
                "• \"YouTube'da lofi müzik aç\"\n"
                "• \"Bilgisayarı 10 dakika sonra kilitle\"\n\n"
                "⚡ **Hızlı Komutlar:**\n"
                "/status — PC canlı durum & kaynak kullanımı\n"
                "/ss — Anlık ekran görüntüsü al\n"
                "/video [saniye] — Kısa ekran videosu kaydet ve gönder (ör. /video 4)\n"
                "/macro <ad> — Kayıtlı sesli rutini çalıştır\n"
                "/mix [url] — Kayıtlı Mix'i aç veya URL kaydet\n"
                "/screen <komut> — Ekran Pilotu ile UI kontrolü\n"
                "/cmd <komut> — PowerShell komutu çalıştır\n"
                "/ram — Hızlı RAM temizliği\n"
                "/temp — Hızlı Temp temizliği\n"
                "/clear — Sohbet geçmişini sıfırla\n"
                "🎤 Sesli mesaj atarak da doğrudan komut verebilirsin!",
            )
            return

        if lower == "/clear":
            self._histories.pop(chat_id, None)
            self.send_text(chat_id, "🧹 Telegram sohbet geçmişi temizlendi kanka.")
            return

        if lower == "/status":
            self._send_chat_action(chat_id, "typing")
            self.send_text(chat_id, self._format_status_report())
            return

        if lower in ("/ss", "/ekran", "/screenshot"):
            self._send_screenshot(chat_id, caption="📸 Anlık PC ekran görüntüsü")
            return

        if lower == "/video" or lower.startswith("/video ") or any(p in lower for p in ("ekran videosu", "ekran kaydi", "ekran kaydı")):
            dur = 4
            parts = lower.split()
            if len(parts) >= 2 and parts[1].isdigit():
                dur = max(2, min(10, int(parts[1])))
            self._send_screen_video(chat_id, duration_sec=dur)
            return

        if lower.startswith("/duzen ") or lower.startswith("/preset "):
            preset_name = text.split(None, 1)[1].strip()
            try:
                from jarwis_workspace import apply_preset

                res = apply_preset(preset_name)
                self.send_text(chat_id, f"🪟 {res.get('message', res.get('error', 'Tamam'))}")
                self._send_screenshot(chat_id, caption="📸 Pencere düzeni")
            except Exception as exc:
                self.send_text(chat_id, f"⚠️ Düzen hatası: {exc}")
            return

        if lower == "/duzenle" or "indirilenleri düzenle" in lower or "indirilenleri duzenle" in lower:
            try:
                from jarwis_downloads_organizer import organize_folder

                res = organize_folder()
                self.send_text(chat_id, f"📂 {res.get('message', res.get('error', 'Tamam'))}")
            except Exception as exc:
                self.send_text(chat_id, f"⚠️ Düzenleme hatası: {exc}")
            return

        if lower == "/gunaydin" or lower == "/brifing":
            try:
                from jarwis_timers import build_morning_briefing

                res = build_morning_briefing()
                self.send_text(chat_id, f"☀️ {res.get('message', '')}")
            except Exception as exc:
                self.send_text(chat_id, f"⚠️ Brifing hatası: {exc}")
            return

        if lower == "/ozet" or "burada ne yazıyor" in lower:
            try:
                from jarwis_screen_intel import summarize_screen

                res = summarize_screen(self._screen_pilot)
                self.send_text(chat_id, f"📝 {res.get('summary') or res.get('error', '')}")
            except Exception as exc:
                self.send_text(chat_id, f"⚠️ Özet hatası: {exc}")
            return

        if lower == "/mix" or lower.startswith("/mix "):
            arg = text[4:].strip()
            try:
                from quick_automations import QuickAutomationManager

                qa = QuickAutomationManager()
                if arg.startswith(("http://", "https://")):
                    qa.set_mix_url(arg, "Telegram Kayıtlı Mix")
                    self.send_text(chat_id, f"✅ Mix linkin kaydedildi:\n{arg}")
                else:
                    res = qa.open_saved_mix()
                    self.send_text(chat_id, f"🎵 {res.get('message', 'Mix açıldı.')}")
                    self._send_screenshot(chat_id, caption="📸 YouTube Mix")
            except Exception as exc:
                self.send_text(chat_id, f"⚠️ Mix hatası: {exc}")
            return

        if lower.startswith("/macro "):
            macro_q = text[7:].strip()
            self._run_voice_macro(chat_id, macro_q)
            return

        # Fast-path deterministic automations (saved YouTube Mix, quick WhatsApp/Telegram/Discord message)
        try:
            from quick_automations import QuickAutomationManager

            qa_res = QuickAutomationManager().try_handle_text(text)
            if qa_res is not None:
                self.send_text(chat_id, f"⚡ {qa_res.get('message', 'Otomasyon çalıştırıldı.')}")
                self._send_screenshot(chat_id, caption="📸 Otomasyon sonrası ekran")
                return
        except Exception:
            pass

        # Fast-path match for saved one-phrase Turkish routines
        try:
            from voice_macros import VoiceMacroManager

            matched_macro = VoiceMacroManager().match_text(text)
            if matched_macro is not None:
                res = VoiceMacroManager().run_macro(matched_macro, screen_pilot=self._screen_pilot)
                self.send_text(chat_id, f"⚡ **{matched_macro.get('name')}**: {res.get('message', 'Tamamlandı.')}")
                self._send_screenshot(chat_id, caption=f"📸 {matched_macro.get('name')} sonrası ekran")
                return
        except Exception:
            pass

        if lower == "/ram":
            self._execute_and_report(chat_id, [{"module": "ram", "action": "force_clean", "params": {}}])
            return

        if lower == "/temp":
            self._execute_and_report(chat_id, [{"module": "temp", "action": "clean_all", "params": {}}])
            return

        if lower.startswith("/cmd "):
            cmd_str = text[5:].strip()
            if not cmd_str:
                self.send_text(chat_id, "Kullanım: `/cmd Get-Date`")
                return
            self._execute_and_report(
                chat_id,
                [{"module": "system", "action": "run_shell", "params": {"command": cmd_str, "shell": "powershell"}}],
            )
            return

        if lower.startswith("/screen "):
            prompt = text[8:].strip()
            if not prompt:
                self.send_text(chat_id, "Kullanım: `/screen YouTube'da lofi aç`")
                return
            self._execute_and_report(
                chat_id,
                [{"module": "screen", "action": "pilot", "params": {"prompt": prompt}}],
            )
            return

        # Natural language AI turn
        self._send_chat_action(chat_id, "typing")
        try:
            reply_text = self._ask_ai(chat_id, text)
        except Exception as exc:
            self.send_text(chat_id, f"⚠️ AI yanıtı alınamadı: {exc}")
            return

        clean_reply, commands = _extract_commands(reply_text)
        if clean_reply:
            self.send_text(chat_id, clean_reply)

        if commands:
            self._execute_and_report(chat_id, commands)
        else:
            self._send_screenshot(chat_id, caption="📸 Anlık ekran")

    def _run_voice_macro(self, chat_id: str, query: str) -> None:
        try:
            from voice_macros import VoiceMacroManager

            res = VoiceMacroManager().run_macro(query, screen_pilot=self._screen_pilot)
            if res.get("success"):
                self.send_text(chat_id, f"⚡ {res.get('message', 'Rutin çalıştırıldı.')}")
                self._send_screenshot(chat_id, caption="📸 Rutin sonrası ekran")
            else:
                self.send_text(chat_id, f"⚠️ {res.get('error', 'Rutin bulunamadı.')}")
        except Exception as exc:
            self.send_text(chat_id, f"⚠️ Rutin çalıştırılamadı: {exc}")

    def _process_authorized_voice(self, chat_id: str, file_id: str, suffix: str = ".ogg") -> None:
        self._send_chat_action(chat_id, "typing")
        try:
            audio_bytes = _tg_download_file(self.get_token(), file_id, timeout=30)
            transcript = _transcribe_telegram_voice_locally(audio_bytes, suffix=suffix)
            if not transcript:
                self.send_text(chat_id, "🎤 Ses anlaşılamadı kanka, biraz daha net tekrar gönderir misin?")
                return
            self.send_text(chat_id, f"🎤 Anlaşılan: \"{transcript}\"")
            self._process_authorized_message(chat_id, transcript)
        except Exception as exc:
            self.send_text(chat_id, f"⚠️ Sesli mesaj işlenemedi: {exc}")

    def _send_screen_video(self, chat_id: str, duration_sec: int = 4) -> None:
        import tempfile
        import os as _os

        self._send_chat_action(chat_id, "upload_video")
        tmp_path = ""
        try:
            import cv2  # type: ignore
            import numpy as np  # type: ignore

            fps = 6.0
            total_frames = max(6, int(duration_sec * fps))
            interval = 1.0 / fps
            frames: list[Any] = []
            for _ in range(total_frames):
                t0 = time.monotonic()
                raw = b""
                if self._screen_pilot is not None and hasattr(self._screen_pilot, "capture_bytes"):
                    snap = self._screen_pilot.capture_bytes(0, 960, 62)
                    raw = snap.get("raw_bytes") or b""
                if raw:
                    arr = np.frombuffer(raw, dtype=np.uint8)
                    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                    if img is not None:
                        frames.append(img)
                rem = interval - (time.monotonic() - t0)
                if rem > 0:
                    time.sleep(rem)
            if not frames:
                self.send_text(chat_id, "⚠️ Ekran videosu kaydedilemedi.")
                return
            h, w = frames[0].shape[:2]
            with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4") as tf:
                tmp_path = tf.name
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(tmp_path, fourcc, fps, (w, h))
            for fr in frames:
                if fr.shape[:2] != (h, w):
                    fr = cv2.resize(fr, (w, h))
                writer.write(fr)
            writer.release()
            _tg_post_video(self.get_token(), chat_id, tmp_path, caption=f"🎥 {duration_sec} sn ekran kaydı")
        except Exception as exc:
            self.send_text(chat_id, f"⚠️ Ekran videosu gönderilemedi: {exc}")
        finally:
            if tmp_path:
                try:
                    _os.unlink(tmp_path)
                except OSError:
                    pass

    def _process_authorized_photo(self, chat_id: str, file_id: str, caption: str) -> None:
        self._send_chat_action(chat_id, "typing")
        try:
            image_bytes = _tg_download_file(self.get_token(), file_id)
            prompt = caption or "Kanka bu görseli incele, ne gördüğünü ve gerekiyorsa ne yapabileceğimizi özetle."
            reply_text = generate_vision(TELEGRAM_SYSTEM_PROMPT, prompt, image_bytes, mime_type="image/jpeg", timeout=45)
        except Exception as exc:
            self.send_text(chat_id, f"⚠️ Görsel analiz edilemedi: {exc}")
            return
        clean_reply, commands = _extract_commands(reply_text)
        if clean_reply:
            self.send_text(chat_id, clean_reply)
        if commands:
            self._execute_and_report(chat_id, commands)
        else:
            self._send_screenshot(chat_id, caption="📸 Anlık ekran")

    def _ask_ai(self, chat_id: str, user_text: str) -> str:
        history = self._histories.setdefault(chat_id, deque(maxlen=MAX_HISTORY_PER_CHAT))
        snapshot = self._local_get("/api/system/snapshot", timeout=2)
        telemetry_line = ""
        if isinstance(snapshot, dict) and not snapshot.get("error"):
            telemetry_line = f"[SYSTEM_TELEMETRY: {json.dumps(snapshot, ensure_ascii=False)[:900]}]\n"

        history_lines = []
        for item in history:
            role_label = "Kullanıcı" if item["role"] == "user" else "JARWIS"
            history_lines.append(f"{role_label}: {item['content']}")
        conv_block = "\n".join(history_lines)
        full_prompt = (
            f"{telemetry_line}"
            + (f"Önceki sohbet:\n{conv_block}\n\n" if conv_block else "")
            + f"Kullanıcı (Telegram): {user_text}"
        )

        reply = generate_text(TELEGRAM_SYSTEM_PROMPT, full_prompt, timeout=60, task_type="telegram_remote")
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": reply})
        return reply

    def _should_confirm(self, risk: str) -> bool:
        if risk not in ("high", "critical"):
            return False
        settings = load_settings(include_secrets=False)
        features = settings.get("features", {}) if isinstance(settings, dict) else {}
        owner_mode = bool(features.get("owner_mode_enabled", True))
        confirm_high = bool(features.get("confirm_high_risk_actions", False))
        return (not owner_mode) and confirm_high

    def _execute_and_report(self, chat_id: str, commands: list[dict[str, Any]], confirmed: bool = False) -> None:
        for cmd in commands:
            module = str(cmd.get("module") or "").strip()
            action = str(cmd.get("action") or "").strip()
            key = f"{module}.{action}"
            params = cmd.get("params") if isinstance(cmd.get("params"), dict) else {}
            if key in {"screen.key", "screen.hotkey", "screen.type", "screen.scroll", "screen.click"}:
                params = {"type": action, **params}
                key = "screen.action"
            meta = TELEGRAM_COMMANDS.get(key)
            if not meta:
                self.send_text(chat_id, f"⚠️ Bilinmeyen komut: `{key}`")
                continue

            if not confirmed and self._should_confirm(meta["risk"]):
                action_id = uuid.uuid4().hex[:10]
                self._pending_confirmations[action_id] = {"chat_id": chat_id, "cmd": cmd, "created_at": time.time()}
                detail = json.dumps(params, ensure_ascii=False)[:400]
                self.send_text(
                    chat_id,
                    f"⚠️ **Onay Gerekli ({meta['label']})**\nKomut: `{key}`\nParametreler: `{detail}`",
                    reply_markup={
                        "inline_keyboard": [
                            [
                                {"text": "✅ Onayla", "callback_data": f"approve:{action_id}"},
                                {"text": "❌ İptal", "callback_data": f"cancel:{action_id}"},
                            ]
                        ]
                    },
                )
                continue

            if key == "screen.capture":
                self._send_screenshot(chat_id, caption="📸 PC ekran görüntüsü")
                continue

            if key == "screen.action":
                try:
                    from screen_pilot import execute_pc_actions, normalize_pc_actions, virtual_screen_bbox

                    bbox = virtual_screen_bbox()
                    screen = {"left": bbox[0], "top": bbox[1], "width": bbox[2] - bbox[0], "height": bbox[3] - bbox[1]}
                    raw_act = dict(params)
                    if not raw_act.get("type"):
                        raw_act["type"] = "key" if raw_act.get("key") else "hotkey" if raw_act.get("keys") else "click" if raw_act.get("target_text") else "type" if raw_act.get("text") else "scroll" if "amount" in raw_act else "none"
                    _idx = None
                    _pre_thumb = None
                    try:
                        from screen_indexer import get_screen_indexer

                        _idx = get_screen_indexer()
                        _pre_thumb = _idx.capture_thumb()
                    except Exception:
                        pass
                    # 3-tier instant local resolution if target_text click is requested from Telegram
                    if raw_act.get("type") in {"click", "double_click", "right_click"} and raw_act.get("target_text") and _idx is not None:
                        tgt = str(raw_act["target_text"]).strip()
                        hit = _idx.resolve_target(tgt) or _idx.scan_ocr_region_live(tgt)
                        if hit and hit.get("point") is not None:
                            raw_act["x"], raw_act["y"] = hit["point"]
                    if skydive_overlay is not None:
                        skydive_overlay.clear_takeover()
                        skydive_overlay.set_hud_status(f"Jarvis şu an bilgisayarını kullanıyor · {raw_act.get('key') or raw_act.get('target_text') or raw_act.get('type')}", "acting")
                    actions = normalize_pc_actions([raw_act], screen)
                    if not actions:
                        self.send_text(chat_id, f"⚠️ Geçersiz ekran komutu: `{params}`")
                        if skydive_overlay is not None:
                            skydive_overlay.set_hud_status("Jarvis şu an bilgisayarını kullanıyor", "idle")
                        continue
                    executed = execute_pc_actions(actions, screen)
                    ok_flag = bool(executed and executed[0].get("success"))
                    if skydive_overlay is not None:
                        skydive_overlay.set_hud_status("Jarvis şu an bilgisayarını kullanıyor", "verified" if ok_flag else "idle")
                    self.send_text(chat_id, f"{'✅' if ok_flag else '⚠️'} Kısayol/işlem {'uygulandı' if ok_flag else 'başarısız'}: `{raw_act.get('key') or raw_act.get('keys') or raw_act.get('target_text') or raw_act.get('type')}`")
                    if _idx is not None:
                        _idx.wait_for_screen_change(_pre_thumb, max_wait_sec=0.55)
                    else:
                        time.sleep(0.25)
                    self._send_screenshot(chat_id, caption="📸 İşlem sonrası ekran")
                except Exception as exc:
                    if skydive_overlay is not None:
                        skydive_overlay.set_hud_status("Jarvis şu an bilgisayarını kullanıyor", "idle")
                    self.send_text(chat_id, f"⚠️ Ekran aksiyonu başarısız: {exc}")
                continue

            if key == "screen.pilot":
                self._send_chat_action(chat_id, "typing")
                prompt = str(params.get("prompt") or params.get("text") or "").strip()
                _idx = None
                _pre_thumb = None
                try:
                    from screen_indexer import get_screen_indexer

                    _idx = get_screen_indexer()
                    _pre_thumb = _idx.capture_thumb()
                except Exception:
                    pass
                if skydive_overlay is not None:
                    skydive_overlay.clear_takeover()
                    skydive_overlay.set_hud_status(f"Jarvis şu an bilgisayarını kullanıyor · {prompt[:30]}", "acting")
                res = self._local_post(
                    "/api/screen-pilot/loop",
                    {"prompt": prompt, "cycles": 6, "interval_sec": 0.25, "verify_each_action": True, "execute": True},
                    timeout=90,
                )
                ok_flag = bool(res.get("success")) and not res.get("error")
                if skydive_overlay is not None:
                    skydive_overlay.set_hud_status("Jarvis şu an bilgisayarını kullanıyor", "verified" if ok_flag else "idle")
                summary = res.get("answer") or res.get("message") or res.get("error") or ("Tamamlandı" if ok_flag else "İşlem doğrulanamadı")
                self.send_text(chat_id, f"{'✅' if ok_flag else '⚠️'} Ekran Pilotu: {summary}")
                if _idx is not None:
                    _idx.wait_for_screen_change(_pre_thumb, max_wait_sec=0.55)
                else:
                    time.sleep(0.25)
                self._send_screenshot(chat_id, caption="📸 İşlem sonrası ekran")
                continue

            self._send_chat_action(chat_id, "typing")
            payload = dict(params)
            if key == "system.run_shell":
                payload["allow_dangerous"] = True
            elif key == "automation.add_profile" and isinstance(params.get("profile"), dict):
                payload = params["profile"]
            elif key == "automation.add_rule" and isinstance(params.get("rule"), dict):
                payload = params["rule"]

            if skydive_overlay is not None:
                skydive_overlay.clear_takeover()
                skydive_overlay.set_hud_status(f"Jarvis şu an bilgisayarını kullanıyor · {meta['label']}", "acting")
            res = self._local_post(meta["endpoint"], payload, timeout=90)
            ok_flag = bool(res.get("success", True)) and not res.get("blocked") and str(res.get("status") or "").lower() not in ("error", "failed")
            if skydive_overlay is not None:
                skydive_overlay.set_hud_status("Jarvis şu an bilgisayarını kullanıyor", "verified" if ok_flag else "idle")
            self.send_text(chat_id, self._format_command_result(key, meta, res))
            time.sleep(0.45)
            self._send_screenshot(chat_id, caption="📸 İşlem sonrası ekran")

    def _format_command_result(self, key: str, meta: dict[str, str], data: dict[str, Any]) -> str:
        ok_flag = bool(data.get("success", True)) and not data.get("blocked") and str(data.get("status") or "").lower() not in ("error", "failed")
        if key == "system.run_shell":
            stdout = str(data.get("stdout") or "").strip()
            stderr = str(data.get("stderr") or "").strip()
            lines = [f"{'✅' if ok_flag else '⚠️'} PowerShell ({data.get('duration_ms', '-')} ms, kod: {data.get('code', '-')})"]
            if stdout:
                lines.append(f"Çıktı:\n{stdout[:3000]}")
            if stderr:
                lines.append(f"Hata:\n{stderr[:1200]}")
            if not stdout and not stderr:
                lines.append(data.get("error") or data.get("reason") or "Komut çıktı üretmedi.")
            return "\n\n".join(lines)

        if key == "ram.force_clean":
            detail = data.get("detail") if isinstance(data.get("detail"), dict) else data
            freed = detail.get("freed_mb") or detail.get("mb_freed") or data.get("freed_mb")
            return f"{'✅' if ok_flag else '⚠️'} RAM temizliği tamamlandı." + (f" ({freed} MB boşaltıldı)" if freed is not None else "")

        if key == "temp.clean_all":
            freed = data.get("mb_freed") or data.get("freed_mb")
            return f"{'✅' if ok_flag else '⚠️'} Temp temizliği tamamlandı." + (f" ({freed} MB temizlendi)" if freed is not None else "")

        if not ok_flag:
            err_msg = data.get("reason") or data.get("message") or data.get("detail") or data.get("error") or "Bilinmeyen hata"
            return f"⚠️ {meta['label']} başarısız: {err_msg}"

        msg = data.get("message") or data.get("status") or "Tamamlandı"
        return f"✅ {meta['label']}: {msg}"

    def _send_screenshot(self, chat_id: str, caption: str = "") -> None:
        self._send_chat_action(chat_id, "upload_photo")
        image_bytes = b""
        # Fast direct capture via ScreenPilot (avoids HTTP + base64 overhead).
        try:
            from screen_pilot import ScreenPilot

            snap = ScreenPilot().capture_bytes(delay_sec=0.0, max_dim=1280, quality=74)
            if snap.get("success") and snap.get("raw_bytes"):
                image_bytes = bytes(snap["raw_bytes"])
        except Exception:
            image_bytes = b""

        if not image_bytes:
            res = self._local_post("/api/screen-pilot/capture", {"include_image": True, "delay_sec": 0}, timeout=20)
            b64 = str(res.get("image_b64") or "")
            if not b64:
                self.send_text(chat_id, f"⚠️ Ekran görüntüsü alınamadı: {res.get('error') or 'Ekran Pilotu kapalı olabilir.'}")
                return
            try:
                image_bytes = base64.b64decode(b64)
            except Exception as exc:
                self.send_text(chat_id, f"⚠️ Ekran görüntüsü çözülemedi: {exc}")
                return

        try:
            _tg_post_photo(self.get_token(), chat_id, image_bytes, caption=caption)
        except Exception as exc:
            self.send_text(chat_id, f"⚠️ Ekran görüntüsü gönderilemedi: {exc}")

    def _format_status_report(self) -> str:
        snap = self._local_get("/api/system/snapshot")
        health = self._local_get("/api/pc/health")
        if not isinstance(snap, dict) or snap.get("error"):
            return f"⚠️ Sistem durumu alınamadı: {snap.get('error') if isinstance(snap, dict) else 'hata'}"
        ram = snap.get("ram") if isinstance(snap.get("ram"), dict) else {}
        cpu = snap.get("cpu") if isinstance(snap.get("cpu"), dict) else {}
        disk = snap.get("disk") if isinstance(snap.get("disk"), dict) else {}
        lines = ["💻 **PC Canlı Durum**"]
        if cpu:
            lines.append(f"• CPU: %{cpu.get('percent', snap.get('cpu_percent', '-'))}")
        elif "cpu_percent" in snap:
            lines.append(f"• CPU: %{snap.get('cpu_percent')}")
        if ram:
            lines.append(f"• RAM: %{ram.get('percent', '-')} ({ram.get('used_gb', '-')} / {ram.get('total_gb', '-')} GB)")
        elif "ram_percent" in snap:
            lines.append(f"• RAM: %{snap.get('ram_percent')}")
        if disk:
            lines.append(f"• Disk: %{disk.get('percent', '-')} ({disk.get('free_gb', '-')} GB boş)")
        if isinstance(health, dict) and health.get("score") is not None:
            lines.append(f"• Sağlık Skoru: {health.get('score')}/100")
        return "\n".join(lines)

    def _local_get(self, path: str, timeout: int = 10) -> dict[str, Any]:
        url = f"{self.local_base_url}{path}"
        try:
            if _LOCAL_SESSION is not None:
                resp = _LOCAL_SESSION.get(url, timeout=timeout)
                return resp.json()
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def _local_post(self, path: str, payload: dict[str, Any], timeout: int = 30) -> dict[str, Any]:
        url = f"{self.local_base_url}{path}"
        try:
            if _LOCAL_SESSION is not None:
                resp = _LOCAL_SESSION.post(url, json=payload, timeout=timeout)
                try:
                    data = resp.json()
                except Exception:
                    data = {"error": f"HTTP {resp.status_code}: {resp.text[:200]}"}
                if resp.status_code >= 400 and isinstance(data, dict):
                    return {"success": False, **data}
                return data if isinstance(data, dict) else {"success": True, "data": data}
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=raw,
                method="POST",
                headers={"Content-Type": "application/json; charset=utf-8"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
            try:
                parsed = json.loads(body)
                if isinstance(parsed, dict):
                    return {"success": False, **parsed}
            except Exception:
                pass
            return {"success": False, "error": f"HTTP {exc.code}: {body[:200]}"}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

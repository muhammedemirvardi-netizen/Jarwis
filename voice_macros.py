"""Persistent voice command macros (one-phrase routines) for JARWIS.

Users can trigger rich multi-step routines with a single Turkish phrase
(e.g. "oyun zamanı", "ders çalışıyorum", "yayın modunu aç", "gece modu").
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
import unicodedata
import uuid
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


def _norm(text: str) -> str:
    lowered = unicodedata.normalize("NFKC", text or "").lower().translate(_TR_TRANS)
    lowered = re.sub(r"[^a-z0-9\s]", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


DEFAULT_MACROS: list[dict[str, Any]] = [
    {
        "id": "oyun_zamani",
        "name": "Oyun Zamanı",
        "triggers": ["oyun zamani", "oyun modu", "oyuna giriyorum", "oyun ac"],
        "enabled": True,
        "actions": [
            {"type": "ram_clean"},
            {"type": "power_plan", "value": "SCHEME_MIN"},
            {"type": "open_app", "value": "steam"},
            {"type": "open_app", "value": "discord"},
            {"type": "notify", "value": "Oyun zamanı hazır: RAM temizlendi, yüksek performans açıldı."},
        ],
    },
    {
        "id": "ders_calisiyorum",
        "name": "Ders Çalışıyorum",
        "triggers": ["ders calisiyorum", "ders modu", "calisma modu", "odak modu"],
        "enabled": True,
        "actions": [
            {"type": "ram_clean"},
            {"type": "power_plan", "value": "SCHEME_BALANCED"},
            {"type": "open_url", "value": "https://www.youtube.com/results?search_query=lofi+study+music"},
            {"type": "notify", "value": "Ders modu aktif: odak müziği açılıyor."},
        ],
    },
    {
        "id": "yayin_modu",
        "name": "Yayın Modu",
        "triggers": ["yayin modunu ac", "yayin modu", "yayina basliyorum"],
        "enabled": True,
        "actions": [
            {"type": "ram_clean"},
            {"type": "power_plan", "value": "SCHEME_MIN"},
            {"type": "open_app", "value": "obs"},
            {"type": "open_app", "value": "discord"},
            {"type": "notify", "value": "Yayın modu hazır."},
        ],
    },
    {
        "id": "gece_modu",
        "name": "Gece Modu",
        "triggers": ["gece modu", "gece moduna gec", "uyku oncesi"],
        "enabled": True,
        "actions": [
            {"type": "power_plan", "value": "SCHEME_MAX"},
            {"type": "volume", "value": "down_4"},
            {"type": "notify", "value": "Gece modu aktif: güç tasarrufu ve düşük ses ayarlandı."},
        ],
    },
]


class VoiceMacroManager:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (jarwis_core.data_dir() / "voice_macros.json")
        self._lock = threading.Lock()
        self._ensure_seeded()

    def _ensure_seeded(self) -> None:
        with self._lock:
            if not self._path.exists():
                self._save_unlocked(DEFAULT_MACROS)

    def _load_unlocked(self) -> list[dict[str, Any]]:
        if not self._path.exists():
            return [dict(m) for m in DEFAULT_MACROS]
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [m for m in data if isinstance(m, dict)]
        except Exception:
            pass
        return [dict(m) for m in DEFAULT_MACROS]

    def _save_unlocked(self, macros: list[dict[str, Any]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(macros, ensure_ascii=False, indent=2), encoding="utf-8")

    def list_macros(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._load_unlocked()

    def upsert_macro(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = str(payload.get("name") or "").strip()[:80]
        if not name:
            raise ValueError("Makro adı gerekli.")
        raw_triggers = payload.get("triggers")
        if isinstance(raw_triggers, str):
            triggers = [t.strip() for t in raw_triggers.split(",") if t.strip()]
        elif isinstance(raw_triggers, list):
            triggers = [str(t).strip() for t in raw_triggers if str(t).strip()]
        else:
            triggers = [name]
        norm_triggers = list(dict.fromkeys(_norm(t) for t in triggers if _norm(t)))
        if not norm_triggers:
            norm_triggers = [_norm(name)]

        actions_in = payload.get("actions") if isinstance(payload.get("actions"), list) else []
        clean_actions: list[dict[str, Any]] = []
        for a in actions_in[:16]:
            if not isinstance(a, dict):
                continue
            atype = str(a.get("type") or "").strip().lower()
            if atype not in {
                "open_app", "open_url", "power_plan", "ram_clean",
                "volume", "key", "hotkey", "wait", "notify", "shell",
            }:
                continue
            item: dict[str, Any] = {"type": atype}
            if "value" in a:
                item["value"] = a["value"]
            if "keys" in a and isinstance(a["keys"], list):
                item["keys"] = [str(k) for k in a["keys"]]
            clean_actions.append(item)

        if not clean_actions:
            raise ValueError("En az bir geçerli aksiyon ekle.")

        macro_id = str(payload.get("id") or "").strip() or f"macro_{uuid.uuid4().hex[:8]}"
        macro = {
            "id": macro_id,
            "name": name,
            "triggers": norm_triggers,
            "enabled": bool(payload.get("enabled", True)),
            "actions": clean_actions,
        }
        with self._lock:
            macros = self._load_unlocked()
            for idx, existing in enumerate(macros):
                if existing.get("id") == macro_id:
                    macros[idx] = macro
                    break
            else:
                macros.append(macro)
            self._save_unlocked(macros)
        return macro

    def delete_macro(self, macro_id: str) -> bool:
        target = str(macro_id or "").strip()
        if not target:
            return False
        with self._lock:
            macros = self._load_unlocked()
            filtered = [m for m in macros if m.get("id") != target]
            if len(filtered) == len(macros):
                return False
            self._save_unlocked(filtered)
            return True

    def match_text(self, text: str) -> dict[str, Any] | None:
        """Find an enabled macro matching a spoken/written Turkish phrase."""
        norm_in = _norm(text)
        if not norm_in:
            return None
        best_macro: dict[str, Any] | None = None
        best_len = 0
        for macro in self.list_macros():
            if not macro.get("enabled", True):
                continue
            for trig in macro.get("triggers") or []:
                nt = _norm(str(trig))
                if not nt:
                    continue
                if norm_in == nt or re.search(rf"\b{re.escape(nt)}\b", norm_in):
                    if len(nt) > best_len:
                        best_len = len(nt)
                        best_macro = macro
        return best_macro

    def run_macro(
        self,
        macro_or_id: dict[str, Any] | str,
        *,
        screen_pilot: Any = None,
    ) -> dict[str, Any]:
        macro: dict[str, Any] | None
        if isinstance(macro_or_id, dict):
            macro = macro_or_id
        else:
            key = str(macro_or_id or "").strip()
            macro = next(
                (m for m in self.list_macros() if m.get("id") == key or _norm(str(m.get("name") or "")) == _norm(key)),
                None,
            )
            if macro is None:
                macro = self.match_text(key)
        if macro is None:
            return {"success": False, "error": f"Makro bulunamadı: {macro_or_id}"}

        results: list[dict[str, Any]] = []
        messages: list[str] = []
        for action in macro.get("actions") or []:
            atype = str(action.get("type") or "").strip().lower()
            val = action.get("value")
            step_ok = False
            detail = ""
            try:
                if atype == "ram_clean":
                    mgr = jarwis_core.RAMManager()
                    step_ok = bool(mgr.clean_standby(exclude_names={"llama-server.exe"}))
                    detail = str(getattr(mgr, "last_result", ""))
                elif atype == "power_plan":
                    from system_ops import set_power_plan

                    plan = str(val or "SCHEME_BALANCED")
                    res = set_power_plan(plan)
                    step_ok = bool(res.get("success"))
                    detail = str(res.get("message") or res.get("error") or plan)
                elif atype == "open_app":
                    from app_adapters import open_application

                    res = open_application(str(val or ""))
                    step_ok = bool(res.get("success"))
                    detail = str(res.get("message") or res.get("error") or val)
                elif atype == "open_url":
                    url = str(val or "").strip()
                    if url.startswith(("http://", "https://")):
                        webbrowser.open(url)
                        step_ok = True
                        detail = url
                    else:
                        detail = "invalid_url"
                elif atype == "volume":
                    sval = str(val or "").lower().strip()
                    if sval == "mute":
                        _press_key("volume_mute", screen_pilot)
                    elif sval.startswith("down_"):
                        count = max(1, min(15, int(sval.split("_", 1)[1])))
                        for _ in range(count):
                            _press_key("volume_down", screen_pilot)
                    elif sval.startswith("up_"):
                        count = max(1, min(15, int(sval.split("_", 1)[1])))
                        for _ in range(count):
                            _press_key("volume_up", screen_pilot)
                    step_ok = True
                    detail = sval
                elif atype == "key":
                    _press_key(str(val or ""), screen_pilot)
                    step_ok = True
                    detail = str(val or "")
                elif atype == "hotkey":
                    keys = action.get("keys") if isinstance(action.get("keys"), list) else []
                    if screen_pilot is not None and keys:
                        screen_pilot.execute_actions([{"type": "hotkey", "keys": keys}])
                        step_ok = True
                        detail = "+".join(str(k) for k in keys)
                elif atype == "wait":
                    ms = max(50, min(5000, int(val or 300)))
                    time.sleep(ms / 1000.0)
                    step_ok = True
                    detail = f"{ms}ms"
                elif atype == "notify":
                    msg = str(val or "").strip()
                    if msg:
                        messages.append(msg)
                    step_ok = True
                    detail = msg
                elif atype == "shell" and os.name == "nt":
                    cmd = str(val or "").strip()
                    if cmd:
                        subprocess.Popen(
                            ["powershell", "-NoProfile", "-Command", cmd],
                            creationflags=0x08000000,
                        )
                        step_ok = True
                        detail = cmd[:80]
            except Exception as exc:
                detail = str(exc)[:180]
            results.append({"type": atype, "success": step_ok, "detail": detail})

        return {
            "success": any(r["success"] for r in results) if results else True,
            "macro_id": macro.get("id"),
            "name": macro.get("name"),
            "steps": results,
            "message": " · ".join(messages) if messages else f"'{macro.get('name')}' rutini çalıştırıldı.",
        }


def _press_key(key: str, screen_pilot: Any = None) -> None:
    if screen_pilot is not None:
        try:
            screen_pilot.execute_actions([{"type": "key", "key": key}])
            return
        except Exception:
            pass
    if os.name == "nt":
        import ctypes

        vk_map = {
            "volume_mute": 0xAD,
            "volume_down": 0xAE,
            "volume_up": 0xAF,
            "media_play_pause": 0xB3,
        }
        vk = vk_map.get(key.lower())
        if vk:
            ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
            ctypes.windll.user32.keybd_event(vk, 0, 2, 0)

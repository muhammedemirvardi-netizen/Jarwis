"""Self-learning zero-LLM shortcuts ('Bunu Hatırla').

Examples:
    "Jarwis buna 'okul' de" -> saves active URL / folder / app
    "okul aç" -> launches immediately without waiting for AI
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import unicodedata
import webbrowser
from pathlib import Path
from typing import Any

import jarwis_core

_TR_TRANS = str.maketrans({
    "ç": "c", "ğ": "g", "ı": "i", "İ": "i", "ö": "o", "ş": "s", "ü": "u",
    "â": "a", "î": "i", "û": "u",
})

REMEMBER_RE = re.compile(
    r"\bbuna\s+['\"“”‘’]?([a-zA-ZçğıöşüÇĞİÖŞÜ0-9 _\-]{2,32})['\"“”‘’]?\s+de\b",
    re.IGNORECASE,
)


def _norm(text: str) -> str:
    lowered = unicodedata.normalize("NFKC", text or "").lower().translate(_TR_TRANS)
    lowered = re.sub(r"[^a-z0-9\s]", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


class AliasManager:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (jarwis_core.data_dir() / "learned_aliases.json")
        self._lock = threading.Lock()

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self._path.exists():
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def list_aliases(self) -> list[dict[str, Any]]:
        with self._lock:
            return [{"key": k, **v} for k, v in self._load().items()]

    def learn(self, name: str, target: str, kind: str = "auto") -> dict[str, Any]:
        key = _norm(name)
        clean_target = str(target or "").strip()
        if not key or not clean_target:
            raise ValueError("Kısayol adı ve hedef (URL / klasör / uygulama) gerekli.")
        if kind == "auto":
            if clean_target.startswith(("http://", "https://")):
                kind = "url"
            elif os.path.exists(clean_target):
                kind = "path"
            else:
                kind = "app"
        entry = {"name": name.strip(), "target": clean_target, "kind": kind}
        with self._lock:
            data = self._load()
            data[key] = entry
            self._save(data)
        return {"key": key, **entry}

    def delete(self, name: str) -> bool:
        key = _norm(name)
        with self._lock:
            data = self._load()
            if key not in data:
                return False
            del data[key]
            self._save(data)
            return True

    def launch(self, name: str) -> dict[str, Any]:
        key = _norm(name)
        with self._lock:
            entry = self._load().get(key)
        if not entry:
            return {"success": False, "matched": False, "error": f"'{name}' kısayolu bulunamadı."}
        target = str(entry.get("target") or "")
        kind = str(entry.get("kind") or "auto")
        try:
            if kind == "url" or target.startswith(("http://", "https://")):
                webbrowser.open(target)
            elif kind == "path" and os.path.exists(target):
                if os.name == "nt":
                    os.startfile(target)  # type: ignore[attr-defined]
                else:
                    subprocess.Popen(["xdg-open", target])
            else:
                from app_adapters import open_application

                res = open_application(target)
                return {
                    "success": bool(res.get("success")),
                    "matched": True,
                    "name": entry.get("name"),
                    "target": target,
                    "message": f"'{entry.get('name')}' açıldı.",
                }
            return {
                "success": True,
                "matched": True,
                "name": entry.get("name"),
                "target": target,
                "message": f"'{entry.get('name')}' açıldı.",
            }
        except Exception as exc:
            return {"success": False, "matched": True, "error": str(exc)[:200]}

    def match_launch(self, text: str) -> dict[str, Any] | None:
        norm = _norm(text)
        if not norm:
            return None
        with self._lock:
            aliases = self._load()
        for key, entry in aliases.items():
            if norm in (key, f"{key} ac", f"{key} i ac", f"{key} baslat", f"{key} goster"):
                return self.launch(key)
        return None

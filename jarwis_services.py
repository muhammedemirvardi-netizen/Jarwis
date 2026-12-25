"""User-scoped service helpers for JARWIS settings-adjacent features."""

from __future__ import annotations

import base64
import io
import json
import time
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from jarwis_core import data_dir, load_json, save_json


BACKUP_FILES = (
    "tasks.json",
    "projects.json",
    "memory_notes.json",
    "automation_rules.json",
    "chat_history.json",
    "user_profile.json",
    "wellness_log.json",
)

I18N_DEFAULTS: dict[str, dict[str, str]] = {
    "tr": {
        "security.api_keys_encrypted": "API anahtarlarınız yerel olarak saklanır ve şifrelenir. Seçtiğiniz yapay zeka sağlayıcısı dışında hiçbir sunucuya gönderilmez.",
        "security.decrypt_failed": "Yapılandırma çözülemedi. Lütfen API anahtarlarınızı tekrar girin.",
        "stt.offline_notice": "Konuşma tanıma tamamen cihazınızda çevrimdışı çalışır. Hiçbir ses sunucuya gönderilmez.",
        "updates.none": "JARWIS güncel.",
        "updates.available": "Yeni sürüm mevcut.",
        "focus.started": "Odak Modu başladı.",
        "clipboard.empty": "Pano boş.",
        "usage.loading": "Kullanım verileri yükleniyor.",
        "scratch.saved_memory": "Hafızaya kaydedildi.",
        "prompts.saved": "İstem kaydedildi.",
    },
    "en": {
        "security.api_keys_encrypted": "Your API keys are stored locally and encrypted. They are never sent to any server other than the AI provider you select.",
        "security.decrypt_failed": "Config could not be decrypted. Please re-enter your API keys.",
        "stt.offline_notice": "Speech recognition runs fully offline on your device. No audio is sent to any server.",
        "updates.none": "JARWIS is up to date.",
        "updates.available": "A new version is available.",
        "focus.started": "Focus Mode started.",
        "clipboard.empty": "Clipboard is empty.",
        "usage.loading": "Usage data is loading.",
        "scratch.saved_memory": "Saved to memory.",
        "prompts.saved": "Prompt saved.",
    },
    "de": {
        "security.api_keys_encrypted": "Ihre API-Schlüssel werden lokal gespeichert und verschlüsselt. Sie werden nur an den ausgewählten KI-Anbieter gesendet.",
        "security.decrypt_failed": "Die Konfiguration konnte nicht entschlüsselt werden. Bitte geben Sie Ihre API-Schlüssel erneut ein.",
        "stt.offline_notice": "Die Spracherkennung läuft vollständig offline auf Ihrem Gerät. Es wird kein Audio an einen Server gesendet.",
    },
    "es": {
        "security.api_keys_encrypted": "Tus claves API se guardan localmente y cifradas. Nunca se envían a ningún servidor que no sea el proveedor de IA seleccionado.",
        "security.decrypt_failed": "No se pudo descifrar la configuración. Vuelve a introducir tus claves API.",
        "stt.offline_notice": "El reconocimiento de voz funciona completamente sin conexión en tu dispositivo. No se envía audio a ningún servidor.",
    },
    "fr": {
        "security.api_keys_encrypted": "Vos clés API sont stockées localement et chiffrées. Elles ne sont jamais envoyées à un serveur autre que le fournisseur d'IA sélectionné.",
        "security.decrypt_failed": "La configuration n'a pas pu être déchiffrée. Veuillez saisir à nouveau vos clés API.",
        "stt.offline_notice": "La reconnaissance vocale fonctionne entièrement hors ligne sur votre appareil. Aucun audio n'est envoyé à un serveur.",
    },
    "ru": {
        "security.api_keys_encrypted": "Ваши API-ключи хранятся локально и зашифрованы. Они отправляются только выбранному поставщику ИИ.",
        "security.decrypt_failed": "Не удалось расшифровать конфигурацию. Введите API-ключи заново.",
        "stt.offline_notice": "Распознавание речи полностью работает офлайн на вашем устройстве. Аудио не отправляется на серверы.",
    },
    "ar": {
        "security.api_keys_encrypted": "يتم حفظ مفاتيح API محليا وبشكل مشفر. لا ترسل إلى أي خادم غير مزود الذكاء الاصطناعي الذي تختاره.",
        "security.decrypt_failed": "تعذر فك تشفير الإعدادات. يرجى إدخال مفاتيح API من جديد.",
        "stt.offline_notice": "يعمل التعرف على الكلام بالكامل دون اتصال على جهازك. لا يتم إرسال أي صوت إلى الخوادم.",
    },
}

I18N_UI_CACHE_FILE = "i18n_ui_cache.json"


def ok(data: Any = None, message: str = "") -> dict[str, Any]:
    """Return a consistent success payload for new endpoints."""
    return {"status": "success", "data": data, "message": message}


def err(message: str, data: Any = None) -> dict[str, Any]:
    """Return a consistent error payload for new endpoints."""
    return {"status": "error", "data": data, "message": message}


def utc_ts() -> str:
    """Return an ISO-like local timestamp for user-facing logs."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


class ActionLog:
    """Append-only user action history with bounded JSON storage."""

    def __init__(self, path: Path | None = None, max_entries: int = 500) -> None:
        self.path = path or data_dir() / "action_log.json"
        self.max_entries = max_entries
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def add(self, action_type: str, description: str, result: str = "success", triggered_by: str = "system") -> dict[str, Any]:
        """Record a significant JARWIS action and prune old entries."""
        entry = {
            "timestamp": utc_ts(),
            "action_type": str(action_type or "system"),
            "description": str(description or "")[:1000],
            "result": str(result or "success"),
            "triggered_by": str(triggered_by or "system"),
        }
        entries = self.list(limit=self.max_entries)["items"]
        entries.append(entry)
        save_json(self.path, entries[-self.max_entries :])
        return entry

    def list(self, limit: int = 500, kind: str = "all") -> dict[str, Any]:
        """List newest-first action log entries."""
        entries = load_json(self.path, [])
        if not isinstance(entries, list):
            entries = []
        if kind and kind != "all":
            if kind == "errors":
                entries = [item for item in entries if str(item.get("result")) in {"fail", "error"}]
            else:
                entries = [item for item in entries if str(item.get("action_type")) == kind]
        rows = list(reversed(entries))[: max(1, min(int(limit or 500), self.max_entries))]
        return {"count": len(rows), "items": rows}

    def clear(self) -> dict[str, Any]:
        """Clear the visible action history."""
        save_json(self.path, [])
        return {"cleared": True}


class NotificationCenter:
    """Small user-facing notification inbox."""

    def __init__(self, path: Path | None = None, max_entries: int = 50) -> None:
        self.path = path or data_dir() / "notifications.json"
        self.max_entries = max_entries
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def push(self, message: str, action_type: str = "system", payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Push a notification highlight."""
        entry = {
            "id": f"ntf_{int(time.time() * 1000)}",
            "timestamp": utc_ts(),
            "message": str(message or "")[:500],
            "action_type": str(action_type or "system"),
            "read": False,
            "payload": payload or {},
        }
        items = self._load()
        items.insert(0, entry)
        save_json(self.path, items[: self.max_entries])
        return entry

    def list(self) -> dict[str, Any]:
        """List notifications newest-first."""
        items = self._load()
        return {"count": len(items), "unread": sum(1 for item in items if not item.get("read")), "items": items}

    def dismiss(self, notification_id: str) -> dict[str, Any]:
        """Mark one notification as read/dismissed."""
        changed = False
        items = self._load()
        for item in items:
            if str(item.get("id")) == str(notification_id):
                item["read"] = True
                changed = True
        save_json(self.path, items)
        return {"dismissed": changed}

    def clear(self) -> dict[str, Any]:
        """Remove all notification entries."""
        save_json(self.path, [])
        return {"cleared": True}

    def _load(self) -> list[dict[str, Any]]:
        items = load_json(self.path, [])
        return items if isinstance(items, list) else []


class BackupManager:
    """Create, restore, and rotate user-scoped data backups."""

    def __init__(self, user_root: Path | None = None) -> None:
        self.user_root = user_root or data_dir()
        self.backup_root = self.user_root.parent / "backups"
        self.backup_root.mkdir(parents=True, exist_ok=True)

    def export_zip(self, destination: Path | None = None) -> dict[str, Any]:
        """Export user data files to a timestamped ZIP without secrets."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = destination or self.backup_root / f"jarwis_backup_{timestamp}.zip"
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps({"created_at": utc_ts(), "files": list(BACKUP_FILES)}, indent=2))
            for filename in BACKUP_FILES:
                archive.writestr(filename, self._backup_payload(filename))
        metadata = self._metadata()
        metadata["last_backup_at"] = utc_ts()
        metadata["last_backup_path"] = str(target)
        save_json(self._metadata_path(), metadata)
        self.rotate_auto_backups()
        return {"path": str(target), "filename": target.name, "size_bytes": target.stat().st_size, "created_at": metadata["last_backup_at"]}

    def import_zip_bytes(self, encoded_zip: str) -> dict[str, Any]:
        """Restore supported files from a base64-encoded backup ZIP."""
        raw = base64.b64decode(str(encoded_zip or "").encode("ascii"))
        restored: list[str] = []
        with zipfile.ZipFile(io.BytesIO(raw), "r") as archive:
            for name in archive.namelist():
                filename = Path(name).name
                if filename not in BACKUP_FILES:
                    continue
                target = self.user_root / filename
                target.write_bytes(archive.read(name))
                restored.append(filename)
        metadata = self._metadata()
        metadata["last_restore_at"] = utc_ts()
        metadata["last_restore_files"] = restored
        save_json(self._metadata_path(), metadata)
        return {"restored": restored, "restored_at": metadata["last_restore_at"]}

    def maybe_auto_backup(self, interval_days: int = 7) -> dict[str, Any]:
        """Create an automatic backup when the configured interval has elapsed."""
        metadata = self._metadata()
        last = _parse_time(metadata.get("last_auto_backup_at"))
        if last and time.time() - last < interval_days * 86400:
            return {"created": False, "reason": "interval_not_elapsed", "last_auto_backup_at": metadata.get("last_auto_backup_at")}
        result = self.export_zip()
        metadata = self._metadata()
        metadata["last_auto_backup_at"] = result["created_at"]
        save_json(self._metadata_path(), metadata)
        self.rotate_auto_backups()
        return {"created": True, **result}

    def rotate_auto_backups(self, keep: int = 3) -> None:
        """Keep the newest backup files and remove older auto backups."""
        backups = sorted(self.backup_root.glob("jarwis_backup_*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in backups[max(1, keep) :]:
            try:
                path.unlink()
            except OSError:
                pass

    def status(self) -> dict[str, Any]:
        """Return backup folder and last-run metadata."""
        metadata = self._metadata()
        backups = sorted(self.backup_root.glob("jarwis_backup_*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
        return {
            **metadata,
            "backup_dir": str(self.backup_root),
            "backup_count": len(backups),
            "recent": [{"name": p.name, "path": str(p), "size_bytes": p.stat().st_size} for p in backups[:3]],
        }

    def _metadata_path(self) -> Path:
        return self.user_root / "backup_state.json"

    def _metadata(self) -> dict[str, Any]:
        data = load_json(self._metadata_path(), {})
        return data if isinstance(data, dict) else {}

    def _backup_payload(self, filename: str) -> str:
        source = self.user_root / filename
        if source.exists():
            return source.read_text(encoding="utf-8", errors="replace")
        capability = load_json(self.user_root / "capability_hub.json", {})
        automations = load_json(self.user_root / "automations.json", {})
        mapping = {
            "tasks.json": capability.get("tasks", []) if isinstance(capability, dict) else [],
            "projects.json": capability.get("projects", []) if isinstance(capability, dict) else [],
            "memory_notes.json": capability.get("memory", []) if isinstance(capability, dict) else [],
            "user_profile.json": capability.get("profile", {}) if isinstance(capability, dict) else {},
            "wellness_log.json": capability.get("wellness", {}) if isinstance(capability, dict) else {},
            "automation_rules.json": automations if isinstance(automations, dict) else {},
        }
        return json.dumps(mapping.get(filename, {}), ensure_ascii=False, indent=2)


class UpdateManager:
    """Lightweight manifest-based update checker."""

    def __init__(self, current_version: str, manifest_url: str) -> None:
        self.current_version = str(current_version or "0")
        self.manifest_url = str(manifest_url or "").strip()

    def check(self) -> dict[str, Any]:
        """Fetch and compare an update manifest."""
        if not self.manifest_url:
            return {"available": False, "error": "manifest_url_missing", "current_version": self.current_version}
        request = urllib.request.Request(self.manifest_url, headers={"User-Agent": "JARWIS-OMEGA/update-check"})
        with urllib.request.urlopen(request, timeout=5) as response:
            manifest = json.loads(response.read().decode("utf-8", errors="replace"))
        latest = str(manifest.get("latest_version") or "")
        available = _version_tuple(latest) > _version_tuple(self.current_version)
        return {
            "available": available,
            "current_version": self.current_version,
            "latest_version": latest,
            "download_url": str(manifest.get("download_url") or ""),
            "changelog": str(manifest.get("changelog") or ""),
            "manifest_url": self.manifest_url,
        }


def load_i18n() -> dict[str, dict[str, str]]:
    """Load or initialize the simple translation dictionary."""
    path = data_dir() / "i18n.json"
    if not path.exists():
        save_json(path, I18N_DEFAULTS)
        return I18N_DEFAULTS
    loaded = load_json(path, I18N_DEFAULTS)
    if not isinstance(loaded, dict):
        return I18N_DEFAULTS
    merged = dict(I18N_DEFAULTS)
    for lang, values in loaded.items():
        if isinstance(values, dict):
            merged.setdefault(lang, {}).update({str(k): str(v) for k, v in values.items()})
    merged.setdefault("tr", {}).update(I18N_DEFAULTS["tr"])
    return merged


def t(key: str, lang: str = "tr") -> str:
    """Translate a key using the user-scoped i18n dictionary."""
    table = load_i18n()
    return table.get(lang, {}).get(key) or table.get("en", {}).get(key) or str(key)


def load_i18n_ui_cache() -> dict[str, dict[str, str]]:
    """Load cached exact UI-string translations created for selectable languages."""
    loaded = load_json(data_dir() / I18N_UI_CACHE_FILE, {})
    if not isinstance(loaded, dict):
        return {}
    cache: dict[str, dict[str, str]] = {}
    for language, translations in loaded.items():
        if isinstance(translations, dict):
            cache[str(language)] = {str(k): str(v) for k, v in translations.items() if str(k).strip()}
    return cache


def save_i18n_ui_pack(language: str, translations: dict[str, Any]) -> dict[str, str]:
    """Persist a bounded translation pack for exact UI strings."""
    lang = str(language or "").strip()[:16]
    if not lang:
        return {}
    cache = load_i18n_ui_cache()
    current = cache.setdefault(lang, {})
    for source, target in (translations or {}).items():
        source_text = str(source or "").strip()
        target_text = str(target or "").strip()
        if not source_text or not target_text:
            continue
        current[source_text[:300]] = target_text[:500]
    if len(current) > 800:
        cache[lang] = dict(list(current.items())[-800:])
    save_json(data_dir() / I18N_UI_CACHE_FILE, cache)
    return cache.get(lang, {})


def _version_tuple(version: str) -> tuple[int, ...]:
    parts = []
    for part in str(version or "").replace("-", ".").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        parts.append(int(digits or 0))
    return tuple(parts or [0])


def _parse_time(value: Any) -> float:
    if not value:
        return 0.0
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except ValueError:
        return 0.0

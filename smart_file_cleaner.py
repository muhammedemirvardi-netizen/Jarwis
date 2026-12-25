"""Safe file cleaner, duplicate scanner, and quarantine restore tools."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from jarwis_core import data_dir, load_json, save_json


SCAN_EXTENSIONS = {".zip", ".rar", ".7z", ".iso", ".mp4", ".mkv", ".mov", ".tmp", ".log", ".dmp", ".msi", ".exe"}
TEXT_PREVIEW_EXTENSIONS = {".txt", ".log", ".md"}
MAX_HASH_MB = 256
MAX_SCAN_FILES = 3500
DEFAULT_UNUSED_DAYS = 20
DEFAULT_UNUSED_MIN_MB = 50
CRITICAL_UNUSED_SIZE_MB = 1024
MAX_UNUSED_SCAN_FILES = 12000
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".flv", ".m4v"}
ARCHIVE_EXTENSIONS = {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"}
INSTALLER_EXTENSIONS = {".exe", ".msi", ".iso", ".dmg", ".pkg", ".deb", ".rpm"}
DATA_BACKUP_EXTENSIONS = {".bak", ".backup", ".db", ".sqlite", ".sqlite3", ".vhd", ".vhdx", ".ova", ".ovf"}
UNUSED_EXTENSIONS = VIDEO_EXTENSIONS | ARCHIVE_EXTENSIONS | INSTALLER_EXTENSIONS | DATA_BACKUP_EXTENSIONS | {".tmp", ".log", ".dmp"}
CRITICAL_UNUSED_EXTENSIONS = ARCHIVE_EXTENSIONS | INSTALLER_EXTENSIONS | DATA_BACKUP_EXTENSIONS
SKIP_SCAN_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "appdata",
    "windows",
    "program files",
    "program files (x86)",
    "$recycle.bin",
    "system volume information",
}


class SmartFileCleaner:
    """Find large, duplicate, and temporary files without deleting by default."""

    def __init__(self) -> None:
        self.root = data_dir()
        self.quarantine_dir = self.root / "file_quarantine"
        self.quarantine_index = self.root / "file_quarantine.json"
        self.root.mkdir(parents=True, exist_ok=True)

    def scan(self, root: str = "", limit: int = 60, include_duplicates: bool = True) -> dict[str, Any]:
        """Scan a safe user directory for cleanup candidates."""
        scan_root = self._safe_root(root)
        files: list[dict[str, Any]] = []
        duplicate_candidates: dict[tuple[int, str], list[Path]] = {}
        scanned = 0
        for path in _iter_files(scan_root):
            scanned += 1
            if scanned > MAX_SCAN_FILES:
                break
            try:
                stat = path.stat()
            except OSError:
                continue
            suffix = path.suffix.lower()
            size_mb = stat.st_size / (1024 * 1024)
            candidate_score = 0
            reasons: list[str] = []
            if size_mb >= 100:
                candidate_score += 4
                reasons.append("large")
            if suffix in SCAN_EXTENSIONS:
                candidate_score += 2
                reasons.append(f"extension:{suffix or 'none'}")
            if time.time() - stat.st_mtime > 60 * 60 * 24 * 60 and size_mb >= 20:
                candidate_score += 1
                reasons.append("old")
            if candidate_score:
                files.append(_file_row(path, stat.st_size, stat.st_mtime, candidate_score, reasons))
            if include_duplicates and stat.st_size > 0 and size_mb <= MAX_HASH_MB:
                duplicate_candidates.setdefault((stat.st_size, suffix), []).append(path)

        duplicates = self._duplicates(duplicate_candidates) if include_duplicates else []
        files.sort(key=lambda item: (item["score"], item["size_mb"]), reverse=True)
        return {
            "success": True,
            "root": str(scan_root),
            "scanned": scanned,
            "scan_limit": MAX_SCAN_FILES,
            "large_or_risky": files[: max(1, min(int(limit or 60), 200))],
            "duplicates": duplicates[:50],
            "temp": self.temp_summary(),
            "quarantine": self.quarantine_list(limit=20),
            "safe_note": "Scan dosya silmez. Apply islemi dosyalari once JARWIS quarantine klasorune tasir.",
        }

    def scan_unused(
        self,
        roots: list[str] | str | None = None,
        days_unused: int = DEFAULT_UNUSED_DAYS,
        min_size_mb: float = DEFAULT_UNUSED_MIN_MB,
        limit: int = 80,
        include_empty: bool = True,
    ) -> dict[str, Any]:
        """Find old large files and empty files in user-owned safe folders."""
        days = _bounded_int(days_unused, DEFAULT_UNUSED_DAYS, 1, 3650)
        min_mb = _bounded_float(min_size_mb, DEFAULT_UNUSED_MIN_MB, 1.0, 102400.0)
        row_limit = _bounded_int(limit, 80, 1, 300)
        scan_roots = self._safe_roots(roots)
        now_ts = time.time()
        cutoff = now_ts - (days * 86400)
        candidates: list[dict[str, Any]] = []
        empty_files: list[dict[str, Any]] = []
        scanned = 0
        errors = 0
        max_per_root = max(300, MAX_UNUSED_SCAN_FILES // max(len(scan_roots), 1))

        for root in scan_roots:
            for path in _iter_user_files(root, max_files=max_per_root):
                scanned += 1
                if scanned > MAX_UNUSED_SCAN_FILES:
                    break
                try:
                    stat = path.stat()
                except OSError:
                    errors += 1
                    continue
                last_used = max(float(stat.st_atime or 0), float(stat.st_mtime or 0))
                if last_used > cutoff:
                    continue
                if include_empty and stat.st_size == 0:
                    empty_files.append(_empty_file_row(path, stat, now_ts))
                    continue
                size_mb = stat.st_size / (1024 * 1024)
                if size_mb < min_mb:
                    continue
                candidates.append(_unused_file_row(path, stat, now_ts, min_mb))
            if scanned > MAX_UNUSED_SCAN_FILES:
                break

        candidates.sort(key=lambda item: (item["requires_confirmation"], item["size_mb"], item["days_unused"]), reverse=True)
        empty_files.sort(key=lambda item: item["days_unused"], reverse=True)
        limited_candidates = candidates[:row_limit]
        limited_empty = empty_files[:row_limit]
        total_mb = round(sum(float(item.get("size_mb") or 0) for item in candidates), 2)
        critical_count = sum(1 for item in candidates if item.get("requires_confirmation"))
        return {
            "success": True,
            "roots": [str(root) for root in scan_roots],
            "scanned": scanned,
            "scan_limit": MAX_UNUSED_SCAN_FILES,
            "days_unused": days,
            "min_size_mb": min_mb,
            "candidates": limited_candidates,
            "empty_files": limited_empty,
            "summary": {
                "candidate_count": len(candidates),
                "returned_candidates": len(limited_candidates),
                "critical_count": critical_count,
                "empty_count": len(empty_files),
                "returned_empty": len(limited_empty),
                "total_candidate_size_mb": total_mb,
                "errors": errors,
            },
            "safe_note": "Bu endpoint dosya silmez. Kritik/buyuk dosyalar sadece kullanici onayiyla karantinaya tasinmalidir.",
        }

    def write_unused_report(
        self,
        roots: list[str] | str | None = None,
        days_unused: int = DEFAULT_UNUSED_DAYS,
        min_size_mb: float = DEFAULT_UNUSED_MIN_MB,
        limit: int = 120,
        include_empty: bool = True,
        target_path: str = "",
    ) -> dict[str, Any]:
        """Write an unused-file report to a safe user-visible text file."""
        scan = self.scan_unused(
            roots=roots,
            days_unused=days_unused,
            min_size_mb=min_size_mb,
            limit=limit,
            include_empty=include_empty,
        )
        target = self._safe_report_path(target_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        content = _format_unused_report(scan)
        target.write_text(content, encoding="utf-8")
        return {
            "success": True,
            "report": {
                "path": str(target),
                "filename": target.name,
                "size_bytes": target.stat().st_size,
                "line_count": content.count("\n") + 1,
            },
            "scan": scan,
        }

    def temp_summary(self) -> dict[str, Any]:
        """Return current temp folder size summary."""
        roots = [Path(tempfile.gettempdir())]
        total = 0
        count = 0
        for root in roots:
            for path in _iter_files(root, max_files=1400):
                try:
                    total += path.stat().st_size
                    count += 1
                except OSError:
                    continue
        return {"roots": [str(item) for item in roots], "files": count, "size_mb": round(total / (1024 * 1024), 2)}

    def quarantine(self, paths: list[str], dry_run: bool = True) -> dict[str, Any]:
        """Move selected files to quarantine, or simulate the move."""
        rows = []
        index = self._load_index()
        self.quarantine_dir.mkdir(parents=True, exist_ok=True)
        for raw in paths[:80]:
            path = self._safe_file(raw)
            if not path:
                rows.append({"path": raw, "success": False, "error": "unsafe_or_missing"})
                continue
            target = self.quarantine_dir / f"{int(time.time() * 1000)}_{path.name}"
            row = {"path": str(path), "target": str(target), "success": True, "dry_run": bool(dry_run)}
            if not dry_run:
                try:
                    shutil.move(str(path), str(target))
                    index.insert(0, {"id": f"q_{int(time.time() * 1000)}", "original": str(path), "quarantine": str(target), "timestamp": time.time()})
                except Exception as exc:
                    row.update({"success": False, "error": type(exc).__name__})
            rows.append(row)
        if not dry_run:
            save_json(self.quarantine_index, index[:300])
        return {"success": all(row.get("success") for row in rows), "items": rows}

    def clean_temp(self, dry_run: bool = True, max_files: int = 500) -> dict[str, Any]:
        """Delete safe temp files only from the OS temp directory."""
        deleted = []
        failed = []
        total = 0
        for path in _iter_files(Path(tempfile.gettempdir()), max_files=max_files):
            try:
                size = path.stat().st_size
                if time.time() - path.stat().st_mtime < 3600:
                    continue
                total += size
                if not dry_run:
                    path.unlink(missing_ok=True)
                deleted.append({"path": str(path), "size_mb": round(size / (1024 * 1024), 3), "dry_run": bool(dry_run)})
            except Exception as exc:
                failed.append({"path": str(path), "error": type(exc).__name__})
        return {"success": True, "dry_run": bool(dry_run), "freed_mb": round(total / (1024 * 1024), 2), "deleted": deleted[:120], "failed": failed[:40]}

    def quarantine_list(self, limit: int = 50) -> dict[str, Any]:
        """Return quarantined files newest first."""
        items = self._load_index()
        return {"count": len(items), "items": items[: max(1, min(int(limit or 50), 200))]}

    def restore(self, item_id: str) -> dict[str, Any]:
        """Restore one quarantined file to its original path."""
        items = self._load_index()
        for item in items:
            if str(item.get("id")) != str(item_id):
                continue
            source = Path(str(item.get("quarantine") or ""))
            target = Path(str(item.get("original") or ""))
            if not source.exists():
                return {"success": False, "error": "quarantine_file_missing"}
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(target))
            item["restored_at"] = time.time()
            save_json(self.quarantine_index, items)
            return {"success": True, "restored": item}
        return {"success": False, "error": "item_not_found"}

    def _duplicates(self, candidates: dict[tuple[int, str], list[Path]]) -> list[dict[str, Any]]:
        groups = []
        for (size, _suffix), paths in candidates.items():
            if len(paths) < 2:
                continue
            by_hash: dict[str, list[Path]] = {}
            for path in paths[:18]:
                digest = _hash_file(path)
                if digest:
                    by_hash.setdefault(digest, []).append(path)
            for digest, dupes in by_hash.items():
                if len(dupes) > 1:
                    groups.append({"hash": digest, "size_mb": round(size / (1024 * 1024), 2), "files": [str(item) for item in dupes]})
        groups.sort(key=lambda item: item["size_mb"], reverse=True)
        return groups

    def _safe_root(self, root: str) -> Path:
        allowed = self._allowed_roots()
        fallback = next((item for item in allowed if item.exists()), (Path.home() / "Downloads").resolve())
        path = Path(root).expanduser().resolve() if root else fallback
        if any(_path_under(path, item) for item in allowed):
            return path
        return fallback

    def _safe_roots(self, roots: list[str] | str | None) -> list[Path]:
        if isinstance(roots, str):
            raw_roots = [part.strip() for part in roots.split(",") if part.strip()]
        else:
            raw_roots = [str(item).strip() for item in (roots or []) if str(item).strip()]
        if not raw_roots:
            return _dedupe_existing(_default_user_roots(self.root))[:8]
        selected: list[Path] = []
        for raw in raw_roots[:8]:
            path = self._safe_root(raw)
            if path.exists() and path.is_dir():
                selected.append(path)
        return _dedupe_existing(selected) or _dedupe_existing(_default_user_roots(self.root))[:8]

    def _allowed_roots(self) -> list[Path]:
        return _dedupe_existing(_default_user_roots(self.root))

    def _safe_report_path(self, raw: str = "") -> Path:
        fallback_dir = _desktop_dir() or self.root
        fallback = fallback_dir / "Silinecek_Dosyalar.txt"
        if not str(raw or "").strip():
            return fallback
        try:
            path = Path(str(raw)).expanduser()
            if path.suffix.lower() != ".txt":
                path = path / "Silinecek_Dosyalar.txt" if path.is_dir() or not path.suffix else path.with_suffix(".txt")
            path = path.resolve()
        except Exception:
            return fallback
        if any(_path_under(path.parent, root) for root in self._allowed_roots()):
            return path
        return fallback

    def _safe_file(self, raw: str) -> Path | None:
        try:
            path = Path(raw).expanduser().resolve()
        except Exception:
            return None
        if not path.is_file():
            return None
        root = self._safe_root(str(path.parent))
        if root == path.parent or root in path.parents:
            return path
        return None

    def _load_index(self) -> list[dict[str, Any]]:
        data = load_json(self.quarantine_index, [])
        return data if isinstance(data, list) else []


def _iter_files(root: Path, max_files: int = MAX_SCAN_FILES):
    count = 0
    try:
        iterator = root.rglob("*")
    except Exception:
        return
    for path in iterator:
        if count >= max_files:
            break
        try:
            if not path.is_file():
                continue
        except OSError:
            continue
        count += 1
        yield path


def _iter_user_files(root: Path, max_files: int = MAX_UNUSED_SCAN_FILES):
    count = 0
    stack = [root]
    while stack and count < max_files:
        current = stack.pop()
        try:
            entries = list(current.iterdir())
        except OSError:
            continue
        for entry in entries:
            if count >= max_files:
                break
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir():
                    if entry.name.lower() in SKIP_SCAN_DIRS:
                        continue
                    stack.append(entry)
                    continue
                if not entry.is_file():
                    continue
            except OSError:
                continue
            count += 1
            yield entry


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return ""


def _file_row(path: Path, size: int, mtime: float, score: int, reasons: list[str]) -> dict[str, Any]:
    return {"path": str(path), "name": path.name, "size_mb": round(size / (1024 * 1024), 2), "modified_at": mtime, "score": score, "reasons": reasons}


def _bounded_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(float(value))
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(parsed, maximum))


def _bounded_float(value: Any, default: float, minimum: float, maximum: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(parsed, maximum))


def _desktop_dir() -> Path | None:
    shell_desktop = _shell_folder(0x10)
    candidates = [
        shell_desktop,
        Path(os.environ.get("OneDrive", "")) / "Desktop" if os.environ.get("OneDrive") else None,
        Path.home() / "OneDrive" / "Desktop",
        Path.home() / "Desktop",
    ]
    for candidate in candidates:
        if candidate and candidate.exists() and candidate.is_dir():
            return candidate.resolve()
    return None


def _shell_folder(csidl: int) -> Path | None:
    if os.name != "nt":
        return None
    try:
        import ctypes

        buffer = ctypes.create_unicode_buffer(260)
        result = ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buffer)
        if result == 0 and buffer.value:
            return Path(buffer.value).resolve()
    except Exception:
        return None
    return None


def _default_user_roots(app_root: Path) -> list[Path]:
    home = Path.home()
    candidates: list[Path | None] = [
        _desktop_dir(),
        Path(os.environ.get("OneDrive", "")) / "Desktop" if os.environ.get("OneDrive") else None,
        home / "OneDrive" / "Desktop",
        home / "Desktop",
        home / "Downloads",
        home / "Videos",
        home / "Pictures",
        home / "Documents",
        app_root,
    ]
    return _dedupe_existing([item for item in candidates if item])


def _dedupe_existing(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    result: list[Path] = []
    for path in paths:
        try:
            resolved = path.expanduser().resolve()
        except Exception:
            continue
        key = str(resolved).lower()
        if key in seen or not resolved.exists() or not resolved.is_dir():
            continue
        seen.add(key)
        result.append(resolved)
    return result


def _path_under(path: Path, root: Path) -> bool:
    try:
        resolved = path.expanduser().resolve()
        root_resolved = root.expanduser().resolve()
    except Exception:
        return False
    return resolved == root_resolved or root_resolved in resolved.parents


def _unused_file_row(path: Path, stat: os.stat_result, now_ts: float, min_mb: float) -> dict[str, Any]:
    suffix = path.suffix.lower()
    size_mb = round(stat.st_size / (1024 * 1024), 2)
    last_used = max(float(stat.st_atime or 0), float(stat.st_mtime or 0))
    days_unused = int(max(now_ts - last_used, 0) // 86400)
    critical_reasons: list[str] = []
    if size_mb >= CRITICAL_UNUSED_SIZE_MB:
        critical_reasons.append("very_large")
    if suffix in CRITICAL_UNUSED_EXTENSIONS:
        critical_reasons.append("installer_archive_or_backup")
    normalized_parts = {part.lower().replace("\u00fc", "u") for part in path.parts}
    if normalized_parts.intersection({"desktop", "documents", "masaustu"}):
        critical_reasons.append("user_workspace")
    category = _unused_category(suffix)
    reasons = [f"unused_{days_unused}d", f"large_over_{min_mb:g}mb", category]
    return {
        "path": str(path),
        "name": path.name,
        "size_mb": size_mb,
        "extension": suffix or "[no-ext]",
        "category": category,
        "last_accessed_at": stat.st_atime,
        "modified_at": stat.st_mtime,
        "last_used_at": last_used,
        "days_unused": days_unused,
        "requires_confirmation": bool(critical_reasons),
        "critical_reasons": critical_reasons,
        "reasons": reasons,
    }


def _empty_file_row(path: Path, stat: os.stat_result, now_ts: float) -> dict[str, Any]:
    last_used = max(float(stat.st_atime or 0), float(stat.st_mtime or 0))
    return {
        "path": str(path),
        "name": path.name,
        "extension": path.suffix.lower() or "[no-ext]",
        "modified_at": stat.st_mtime,
        "last_accessed_at": stat.st_atime,
        "last_used_at": last_used,
        "days_unused": int(max(now_ts - last_used, 0) // 86400),
    }


def _unused_category(suffix: str) -> str:
    if suffix in VIDEO_EXTENSIONS:
        return "video"
    if suffix in ARCHIVE_EXTENSIONS:
        return "archive"
    if suffix in INSTALLER_EXTENSIONS:
        return "installer"
    if suffix in DATA_BACKUP_EXTENSIONS:
        return "backup_or_data"
    if suffix in {".tmp", ".log", ".dmp"}:
        return "temporary_or_log"
    if suffix in UNUSED_EXTENSIONS:
        return "cleanup_candidate"
    return "large_file"


def _format_unused_report(scan: dict[str, Any]) -> str:
    summary = scan.get("summary", {}) if isinstance(scan.get("summary"), dict) else {}
    candidates = scan.get("candidates", []) if isinstance(scan.get("candidates"), list) else []
    empty_files = scan.get("empty_files", []) if isinstance(scan.get("empty_files"), list) else []
    critical = [item for item in candidates if item.get("requires_confirmation")]
    normal = [item for item in candidates if not item.get("requires_confirmation")]
    lines = [
        "JARWIS UNUSED FILE REPORT",
        f"Created: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Days unused threshold: {scan.get('days_unused')}",
        f"Minimum large-file size: {scan.get('min_size_mb')} MB",
        f"Scanned files: {scan.get('scanned')} / {scan.get('scan_limit')}",
        f"Candidate files: {summary.get('candidate_count', 0)} ({summary.get('total_candidate_size_mb', 0)} MB)",
        f"Ask-first critical files: {summary.get('critical_count', 0)}",
        f"Empty files: {summary.get('empty_count', 0)}",
        "",
        "Roots:",
    ]
    lines.extend(f"- {root}" for root in scan.get("roots", []))
    lines.extend(["", "ASK FIRST / CRITICAL LARGE FILES:"])
    if critical:
        lines.extend(_report_file_line(item, "ASK") for item in critical)
    else:
        lines.append("- None")
    lines.extend(["", "OTHER UNUSED LARGE FILES:"])
    if normal:
        lines.extend(_report_file_line(item, "OK") for item in normal)
    else:
        lines.append("- None")
    lines.extend(["", "EMPTY FILES:"])
    if empty_files:
        lines.extend(f"- EMPTY | {item.get('days_unused')}d | {item.get('path')}" for item in empty_files)
    else:
        lines.append("- None")
    lines.extend([
        "",
        "No files were deleted by this report.",
        "Move selected files to JARWIS quarantine only after explicit user approval.",
    ])
    return "\n".join(lines) + "\n"


def _report_file_line(item: dict[str, Any], label: str) -> str:
    critical = ",".join(item.get("critical_reasons", []) or [])
    suffix = f" | {critical}" if critical else ""
    return f"- {label} | {item.get('size_mb')} MB | {item.get('days_unused')}d | {item.get('category')} | {item.get('path')}{suffix}"

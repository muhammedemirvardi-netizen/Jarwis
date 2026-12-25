"""Downloads folder organizer & stale installer scanner."""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

CATEGORY_MAP = {
    "Arsivler": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"},
    "Kurulumlar": {".exe", ".msi", ".msix", ".bat", ".cmd"},
    "Belgeler": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv", ".md"},
    "Resimler": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".ico"},
    "Videolar": {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv"},
    "Sesler": {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".opus"},
    "Kod": {".py", ".js", ".ts", ".json", ".html", ".css", ".cpp", ".c", ".cs", ".java"},
}


def default_downloads_dir() -> Path:
    return Path.home() / "Downloads"


def organize_folder(target_dir: Path | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    folder = Path(target_dir) if target_dir else default_downloads_dir()
    if not folder.exists() or not folder.is_dir():
        return {"success": False, "error": f"Klasör bulunamadı: {folder}"}

    moved: list[dict[str, str]] = []
    skipped = 0
    for item in folder.iterdir():
        if not item.is_file():
            continue
        ext = item.suffix.lower()
        dest_cat = ""
        for cat, exts in CATEGORY_MAP.items():
            if ext in exts:
                dest_cat = cat
                break
        if not dest_cat:
            skipped += 1
            continue
        dest_dir = folder / dest_cat
        dest_path = dest_dir / item.name
        if not dry_run:
            dest_dir.mkdir(parents=True, exist_ok=True)
            counter = 1
            while dest_path.exists():
                dest_path = dest_dir / f"{item.stem}_{counter}{item.suffix}"
                counter += 1
            shutil.move(str(item), str(dest_path))
        moved.append({"file": item.name, "category": dest_cat, "to": str(dest_path)})

    return {
        "success": True,
        "folder": str(folder),
        "dry_run": dry_run,
        "moved_count": len(moved),
        "skipped_count": skipped,
        "moved": moved[:100],
        "message": f"{len(moved)} dosya alt klasörlere {'ayrılacak' if dry_run else 'ayrıldı'}.",
    }


def scan_stale_installers(
    target_dir: Path | None = None,
    *,
    min_days: int = 14,
    min_mb: float = 20.0,
) -> dict[str, Any]:
    folder = Path(target_dir) if target_dir else default_downloads_dir()
    if not folder.exists():
        return {"success": False, "items": [], "error": "Klasör bulunamadı."}
    now = time.time()
    cutoff = now - (max(1, min_days) * 86400)
    min_bytes = int(max(1.0, min_mb) * 1024 * 1024)
    items: list[dict[str, Any]] = []
    for p in folder.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in {".exe", ".msi", ".msix", ".zip", ".rar", ".7z"}:
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        if st.st_size >= min_bytes and st.st_mtime <= cutoff:
            items.append({
                "path": str(p),
                "name": p.name,
                "size_mb": round(st.st_size / (1024 * 1024), 1),
                "age_days": int((now - st.st_mtime) / 86400),
            })
    items.sort(key=lambda x: x["size_mb"], reverse=True)
    return {
        "success": True,
        "folder": str(folder),
        "count": len(items),
        "total_mb": round(sum(x["size_mb"] for x in items), 1),
        "items": items[:50],
    }

"""Local file knowledge base for fast offline search."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from jarwis_core import data_dir, load_json, save_json


INDEX_EXTENSIONS = {".txt", ".md", ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".csv", ".html", ".css", ".log"}
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_INDEX_FILES = 900


class KnowledgeBase:
    """Index local text/code files and answer by ranked snippets."""

    def __init__(self) -> None:
        self.path = data_dir() / "knowledge_index.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def index(self, roots: list[str] | None = None, reset: bool = False) -> dict[str, Any]:
        """Index safe user folders."""
        safe_roots = self._safe_roots(roots)
        existing = [] if reset else self._load()
        by_path = {row.get("path"): row for row in existing if row.get("path")}
        added = 0
        skipped = 0
        for root in safe_roots:
            for path in root.rglob("*"):
                if added >= MAX_INDEX_FILES:
                    break
                try:
                    if not path.is_file() or path.suffix.lower() not in INDEX_EXTENSIONS or path.stat().st_size > MAX_FILE_BYTES:
                        continue
                    stat = path.stat()
                except OSError:
                    skipped += 1
                    continue
                key = str(path)
                if by_path.get(key, {}).get("mtime") == stat.st_mtime and by_path.get(key, {}).get("size") == stat.st_size:
                    continue
                text = _read_text(path)
                if not text.strip():
                    skipped += 1
                    continue
                by_path[key] = {
                    "path": key,
                    "name": path.name,
                    "extension": path.suffix.lower(),
                    "mtime": stat.st_mtime,
                    "size": stat.st_size,
                    "indexed_at": time.time(),
                    "preview": _squeeze(text)[:500],
                    "terms": _term_counts(text),
                }
                added += 1
        rows = sorted(by_path.values(), key=lambda item: item.get("indexed_at", 0), reverse=True)[:MAX_INDEX_FILES]
        save_json(self.path, rows)
        return {"success": True, "indexed_files": len(rows), "added_or_updated": added, "skipped": skipped, "roots": [str(root) for root in safe_roots]}

    def query(self, question: str, limit: int = 8) -> dict[str, Any]:
        """Return ranked file snippets for a question."""
        question = str(question or "").strip()
        if not question:
            raise ValueError("question is required")
        terms = _terms(question)
        rows = []
        for item in self._load():
            score = sum(float((item.get("terms") or {}).get(term, 0)) for term in terms)
            if score <= 0:
                continue
            rows.append({
                "score": round(score, 3),
                "path": item.get("path"),
                "name": item.get("name"),
                "extension": item.get("extension"),
                "preview": item.get("preview"),
            })
        rows.sort(key=lambda item: item["score"], reverse=True)
        hits = rows[: max(1, min(int(limit or 8), 20))]
        return {
            "success": True,
            "question": question,
            "hits": hits,
            "answer": _answer(question, hits),
            "indexed_files": len(self._load()),
        }

    def stats(self) -> dict[str, Any]:
        """Return index statistics."""
        rows = self._load()
        ext: dict[str, int] = {}
        for row in rows:
            key = str(row.get("extension") or "other")
            ext[key] = ext.get(key, 0) + 1
        return {"success": True, "indexed_files": len(rows), "extensions": ext, "path": str(self.path)}

    def _safe_roots(self, roots: list[str] | None) -> list[Path]:
        home = Path.home().resolve()
        allowed = [home / "Desktop", home / "Documents", home / "Downloads", data_dir().resolve()]
        if not roots:
            return [path for path in allowed[:2] if path.exists()]
        result = []
        for raw in roots[:6]:
            try:
                path = Path(raw).expanduser().resolve()
            except Exception:
                continue
            if any(path == item.resolve() or item.resolve() in path.parents for item in allowed):
                result.append(path)
        return result or [path for path in allowed[:2] if path.exists()]

    def _load(self) -> list[dict[str, Any]]:
        data = load_json(self.path, [])
        return data if isinstance(data, list) else []


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def _terms(text: str) -> list[str]:
    return [token for token in re.findall(r"[a-zA-Z0-9_ğüşöçıİĞÜŞÖÇ]{3,}", text.lower()) if token not in {"icin", "with", "from", "this", "that", "olan", "bir"}]


def _term_counts(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for term in _terms(text):
        counts[term] = min(999, counts.get(term, 0) + 1)
    return counts


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _answer(question: str, hits: list[dict[str, Any]]) -> str:
    if not hits:
        return "Bilgi kasasinda buna uygun dosya bulunamadi. Once ilgili klasoru indeksle."
    names = ", ".join(str(hit.get("name") or "") for hit in hits[:3])
    return f"Bu soruyla en alakali dosyalar: {names}. Ilk sonuclardaki preview alanlari kontrol icin hazir."

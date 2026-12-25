"""Browser and media task adapter for common user commands."""

from __future__ import annotations

import re
import urllib.parse
import webbrowser
from typing import Any

from jarwis_core import build_music_url, open_url_background


class BrowserTaskAgent:
    """Convert simple browser/media intents into deterministic browser actions."""

    def run(self, text: str, background: bool = True, dry_run: bool = False) -> dict[str, Any]:
        """Run or simulate a browser task."""
        text = str(text or "").strip()
        if not text:
            raise ValueError("text is required")
        url = self.resolve_url(text)
        action = {"type": "open_url", "url": url, "background": bool(background), "dry_run": bool(dry_run)}
        if dry_run:
            return {"success": True, "action": action, "message": f"Would open {url}"}
        opened = open_url_background(url) if background else {"success": webbrowser.open(url), "mode": "foreground", "url": url}
        return {"success": bool(opened.get("success", True)), "action": action, "open_result": opened}

    def resolve_url(self, text: str) -> str:
        """Resolve a Turkish/English browser command to a URL."""
        raw = str(text or "").strip()
        lowered = raw.lower()
        direct = re.search(r"https?://\S+", raw)
        if direct:
            return direct.group(0)
        domain_match = re.search(r"\b([a-z0-9-]+(?:\.[a-z]{2,})+)\b", lowered)
        if domain_match and not any(k in lowered for k in ("youtube", "spotify", "google")):
            domain = domain_match.group(1)
            extra = re.sub(re.escape(domain), " ", raw, flags=re.I)
            extra = re.sub(r"\b(sitesine|sitesini|siteyi|gir|aç|ac|ara|search|bul|izle|indir|oyun|film|üzerinden|dan|den|ta|te)\b", " ", extra, flags=re.I)
            extra = re.sub(r"\s+", " ", extra).strip(" .,:;'\"")
            if extra:
                return f"https://{domain}/?s={urllib.parse.quote(extra)}"
            return f"https://{domain}/"
        if "youtube" in lowered or "şarkı" in lowered or "sarki" in lowered or "müzik" in lowered or "muzik" in lowered:
            query = _strip_command(raw)
            low_bandwidth = "144" in lowered or "düşük" in lowered or "dusuk" in lowered or "lite" in lowered
            return build_music_url("youtube", query, low_bandwidth, "")
        if "spotify" in lowered:
            query = _strip_command(raw)
            return "spotify:search:" + urllib.parse.quote(query)
        if "google" in lowered or "ara" in lowered or "search" in lowered:
            query = _strip_command(raw)
            return "https://www.google.com/search?q=" + urllib.parse.quote(query)
        return "https://www.google.com/search?q=" + urllib.parse.quote(raw)


def _strip_command(text: str) -> str:
    cleaned = re.sub(r"\b(youtube|spotify|google|ara|search|aç|ac|çal|cal|oynat|144p|lite|düşük|dusuk|kalite)\b", " ", text, flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,:;")
    return cleaned or text

"""Natural-language automation builder for JARWIS."""

from __future__ import annotations

import re
import time
from typing import Any


PROCESS_ALIASES = {
    "valorant": ["VALORANT-Win64-Shipping.exe", "RiotClientServices.exe"],
    "lol": ["LeagueClient.exe", "League of Legends.exe"],
    "league of legends": ["LeagueClient.exe", "League of Legends.exe"],
    "vscode": ["Code.exe"],
    "vs code": ["Code.exe"],
    "visual studio code": ["Code.exe"],
    "photoshop": ["Photoshop.exe"],
    "roblox": ["RobloxPlayerBeta.exe"],
    "obs": ["obs64.exe"],
    "steam": ["steam.exe"],
    "spotify": ["Spotify.exe"],
}


class AutomationBuilderV2:
    """Turn Turkish natural-language automation requests into profile payloads."""

    def build(self, text: str) -> dict[str, Any]:
        """Build a profile from a user automation sentence."""
        prompt = str(text or "").strip()
        if not prompt:
            raise ValueError("text is required")
        process_names = _extract_processes(prompt)
        actions = _extract_actions(prompt)
        if not actions:
            actions.append({"type": "notify", "message": "Otomasyon tetiklendi kanka."})
        profile_name = _profile_name(prompt, process_names)
        profile = {
            "id": _slug(profile_name),
            "name": profile_name,
            "enabled": True,
            "process_names": process_names or ["Code.exe"],
            "on_start": actions,
            "on_stop": [],
        }
        if any(action.get("type") == "open_music" and action.get("stop_on_exit", True) for action in actions):
            profile["on_stop"].append({"type": "stop_music"})
        return {
            "success": True,
            "text": prompt,
            "profile": profile,
            "confidence": 0.74 if process_names else 0.45,
            "summary": f"{profile_name}: {len(actions)} aksiyon, {len(profile['process_names'])} process.",
        }


def _extract_processes(text: str) -> list[str]:
    lowered = text.lower()
    processes: list[str] = []
    for alias, names in PROCESS_ALIASES.items():
        if alias in lowered:
            processes.extend(names)
    explicit = re.findall(r"([A-Za-z0-9_. -]+\.exe)", text, flags=re.I)
    processes.extend(item.strip() for item in explicit)
    return _unique(processes)


def _extract_actions(text: str) -> list[dict[str, Any]]:
    lowered = text.lower()
    actions: list[dict[str, Any]] = []
    if any(word in lowered for word in ("performans", "turbo", "fps", "oyun modu", "tam kapasite")):
        actions.append({"type": "optimize_game_mode"})
    if "ram" in lowered or "bellek" in lowered:
        actions.append({"type": "set_process_priority", "name": "explorer.exe", "level": "below"})
    if any(word in lowered for word in ("focus", "odak", "pomodoro")):
        actions.append({"type": "start_focus_session", "work_minutes": 25, "break_minutes": 5, "cycles": 4, "block_sites": True})
    query = _extract_music_query(text)
    if query:
        provider = "spotify" if "spotify" in lowered else ("youtube_music" if "youtube music" in lowered or "youtube müzik" in lowered else "youtube")
        actions.append({"type": "open_music", "provider": provider, "query": query, "low_bandwidth": "144" in lowered or "lite" in lowered, "background": True})
    alarm = re.search(r"(\d{1,3})\s*(?:dk|dakika|minute|min)", lowered)
    if alarm:
        minutes = max(1, min(int(alarm.group(1)), 240))
        actions.append({"type": "set_alarm", "minutes": minutes, "message": f"{minutes} dakika doldu kanka."})
    url = re.search(r"https?://\S+", text)
    if url:
        actions.append({"type": "open_url", "url": url.group(0), "background": True})
    if "bildir" in lowered or "hatırlat" in lowered or "hatirlat" in lowered:
        actions.append({"type": "notify", "message": "Otomasyon hatırlatması hazır kanka."})
    return actions


def _extract_music_query(text: str) -> str:
    patterns = [
        r"(?:spotify|youtube(?: müzik| music)?)(?:'dan|'den|dan|den)?\s+(.+?)(?:\s+(?:çal|ac|aç|oynat)|$)",
        r"(.+?)\s+(?:şarkısını|sarkisini|müziğini|muzigini)\s+(?:çal|aç|oynat)",
        r"(?:şunu|bunu)\s+(?:çal|aç|oynat)\s*[:：]?\s*(.+)$",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            query = re.sub(r"\b(istiyorum|lütfen|lutfen|kanka)\b", "", match.group(1), flags=re.I).strip(" .,!?:;")
            if query:
                return query[:160]
    return ""


def _profile_name(text: str, processes: list[str]) -> str:
    if processes:
        return f"{processes[0].replace('.exe', '')} Otomasyonu"
    return f"Jarwis Otomasyon {int(time.time())}"


def _slug(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return value or f"automation-{int(time.time())}"


def _unique(items: list[str]) -> list[str]:
    seen = set()
    out = []
    for item in items:
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out

"""Process dependency and application family mapping."""

from __future__ import annotations

from typing import Any

import psutil


APP_GROUP_HINTS = {
    "riot": ("riot", "valorant", "vgc", "vanguard"),
    "steam": ("steam", "steamwebhelper"),
    "discord": ("discord",),
    "chrome": ("chrome",),
    "adobe": ("adobe", "creative cloud", "photoshop", "acrobat"),
    "microsoft": ("onedrive", "teams", "office", "edge", "code"),
    "spotify": ("spotify",),
}


class ProcessDependencyMap:
    """Build a local parent-child process map plus app-family grouping."""

    def map(self, limit: int = 220) -> dict[str, Any]:
        """Return process dependency graph rows."""
        processes = []
        by_pid: dict[int, dict[str, Any]] = {}
        for proc in psutil.process_iter(["pid", "ppid", "name", "exe", "username", "status", "memory_info"]):
            try:
                info = proc.info
                row = {
                    "pid": int(info.get("pid") or 0),
                    "ppid": int(info.get("ppid") or 0),
                    "name": str(info.get("name") or ""),
                    "exe": str(info.get("exe") or ""),
                    "username": str(info.get("username") or ""),
                    "status": str(info.get("status") or ""),
                    "memory_mb": round((getattr(info.get("memory_info"), "rss", 0) or 0) / (1024 * 1024), 1),
                }
                row["group"] = _group_for(row["name"], row["exe"])
                processes.append(row)
                by_pid[row["pid"]] = row
            except Exception:
                continue
        for row in processes:
            row["parent_name"] = by_pid.get(row["ppid"], {}).get("name", "")
            row["children"] = [child["pid"] for child in processes if child["ppid"] == row["pid"]][:30]
        groups: dict[str, dict[str, Any]] = {}
        for row in processes:
            group = row["group"]
            bucket = groups.setdefault(group, {"group": group, "count": 0, "memory_mb": 0.0, "processes": []})
            bucket["count"] += 1
            bucket["memory_mb"] = round(bucket["memory_mb"] + row["memory_mb"], 1)
            if len(bucket["processes"]) < 12:
                bucket["processes"].append({"pid": row["pid"], "name": row["name"], "memory_mb": row["memory_mb"]})
        top_groups = sorted(groups.values(), key=lambda item: item["memory_mb"], reverse=True)
        processes.sort(key=lambda item: item["memory_mb"], reverse=True)
        return {"success": True, "processes": processes[: max(1, min(int(limit or 220), 500))], "groups": top_groups}


def _group_for(name: str, exe: str) -> str:
    haystack = f"{name} {exe}".lower()
    for group, hints in APP_GROUP_HINTS.items():
        if any(hint in haystack for hint in hints):
            return group
    return "other"

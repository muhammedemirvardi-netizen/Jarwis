"""
Standalone JARWIS system core.

This module intentionally lives inside the Jarwis-Api project so the app does
not depend on a sibling "Jarwis_PC" folder. The operations here are conservative:
they prefer process priority, temp cleanup, telemetry, firewall wrappers, game
detection, and user-defined automations over unsafe hardware tuning.
"""

from __future__ import annotations

import ctypes
import ipaddress
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any

import psutil

if IS_WINDOWS := (sys.platform == "win32"):
    import winreg


APP_NAME = "JarwisOmega"
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0


DEFAULT_GAMES: dict[str, list[str]] = {
    "Valorant": ["VALORANT-Win64-Shipping.exe", "RiotClientServices.exe"],
    "League of Legends": ["League of Legends.exe", "LeagueClientUx.exe"],
    "Counter-Strike 2": ["cs2.exe"],
    "Roblox": ["RobloxPlayerBeta.exe", "RobloxPlayerLauncher.exe"],
    "Fortnite": ["FortniteClient-Win64-Shipping.exe"],
    "Minecraft": ["Minecraft.Windows.exe", "javaw.exe"],
    "GTA V": ["GTA5.exe"],
    "Apex Legends": ["r5apex.exe"],
    "PUBG": ["TslGame.exe"],
    "Steam Game": ["steam.exe"],
}

BACKGROUND_PRIORITY_TARGETS = {
    "OneDrive.exe",
    "GoogleDriveFS.exe",
    "SearchIndexer.exe",
    "Widgets.exe",
    "PhoneExperienceHost.exe",
    "YourPhone.exe",
    "ms-teams.exe",
    "Teams.exe",
    "Dropbox.exe",
    "AdobeCollabSync.exe",
    "GameBar.exe",
    "GameBarFTServer.exe",
    "Cortana.exe",
    "Copilot.exe",
    "Microsoft.Photos.exe",
    "RuntimeBroker.exe",
    "msedgewebview2.exe",
}

SAFE_SERVICE_TRIM_ON_GAME = {
    "DiagTrack",
    "SysMain",
    "WSearch",
    "WerSvc",
    "DoSvc",
}

ULTIMATE_PERFORMANCE_GUID = "e9a42b02-d5df-448d-aa00-03f14749eb61"
PERFORMANCE_STATE_FILE = "performance_state.json"
PROCESS_SCAN_INTERVAL_SEC = 2
GUARDIAN_STATE_FILE = "guardian_state.json"
GUARDIAN_SCAN_INTERVAL_SEC = 15
GUARDIAN_OPTIMIZE_INTERVAL_SEC = 300
GUARDIAN_USAGE_LIMIT = 160
SCHEDULED_TASKS_FILE = "scheduled_tasks.json"

GUARDIAN_POLICY_DEFAULTS = {
    "enabled": True,
    "always_performance": True,
    "trim_safe_services": True,
    "lower_background_processes": True,
    "cpu_guard": True,
    "cpu_guard_threshold": 35,
    "cpu_hog_min_percent": 8,
    "close_safe_cpu_hogs": True,
    "learn_usage_patterns": True,
    "battery_health_guard": True,
    "battery_limit_percent": 80,
}

PROCESS_LEARNING_NOISE = {
    "system",
    "registry",
    "idle",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "winlogon.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "fontdrvhost.exe",
    "dwm.exe",
    "conhost.exe",
    "wudfhost.exe",
    "dllhost.exe",
    "audiodg.exe",
    "spoolsv.exe",
}

SHELL_DENY_HINTS = (
    "format ",
    "diskpart",
    "bcdedit",
    "bootrec",
    "mbr2gpt",
    "reg delete",
    "sc delete",
    "net user",
    "takeown ",
    "icacls ",
    "cipher /w",
    "remove-item",
    "rm -rf",
    "del /s",
    "rd /s",
    "rmdir /s",
)

SAFE_CPU_CLOSE_TARGETS = {
    "Widgets.exe",
    "PhoneExperienceHost.exe",
    "YourPhone.exe",
    "Copilot.exe",
    "Microsoft.Photos.exe",
    "GameBar.exe",
    "GameBarFTServer.exe",
}

CPU_GUARD_PROTECTED_NAMES = {
    "System",
    "Registry",
    "Idle",
    "csrss.exe",
    "wininit.exe",
    "winlogon.exe",
    "services.exe",
    "lsass.exe",
    "dwm.exe",
    "explorer.exe",
    "JarwisOmega.exe",
    "python.exe",
    "pythonw.exe",
}

DEFAULT_AUTOMATION_PROFILES = [
    {
        "id": "valorant-default",
        "name": "Valorant FPS Mode",
        "enabled": True,
        "process_names": DEFAULT_GAMES["Valorant"],
        "on_start": [{"type": "optimize_game_mode"}],
        "on_stop": [{"type": "restore_balanced"}],
    },
    {
        "id": "lol-default",
        "name": "League FPS Mode",
        "enabled": True,
        "process_names": DEFAULT_GAMES["League of Legends"],
        "on_start": [{"type": "optimize_game_mode"}],
        "on_stop": [{"type": "restore_balanced"}],
    },
    {
        "id": "roblox-default",
        "name": "Roblox FPS Mode",
        "enabled": True,
        "process_names": DEFAULT_GAMES["Roblox"],
        "on_start": [{"type": "optimize_game_mode"}],
        "on_stop": [{"type": "restore_balanced"}],
    },
]

MUSIC_PROVIDERS = {"youtube", "youtube_music", "spotify"}


def data_dir() -> Path:
    """Return a writable, app-owned data directory."""
    local = Path(__file__).resolve().parent / "data"
    try:
        local.mkdir(exist_ok=True)
        probe = local / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return local
    except OSError:
        base = os.environ.get("APPDATA") or str(Path.home())
        fallback = Path(base) / APP_NAME
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def load_json(path: Path, default: Any) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    return default


def save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def run_quiet(args: list[str], timeout: int = 12) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )


class RAMManager:
    def __init__(self) -> None:
        self.last_result: dict[str, Any] = {}

    def start(self) -> None:
        return None

    def get_status(self) -> dict[str, Any]:
        mem = psutil.virtual_memory()
        return {
            "used_percent": round(mem.percent, 1),
            "available_gb": round(mem.available / (1024**3), 2),
            "total_gb": round(mem.total / (1024**3), 2),
            "last_result": self.last_result,
        }

    def clean_standby(self) -> bool:
        return self.force_clean()

    def force_clean(self) -> bool:
        before = psutil.virtual_memory().available
        trimmed = 0
        failed = 0

        if IS_WINDOWS:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            open_process = kernel32.OpenProcess
            open_process.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
            open_process.restype = ctypes.c_void_p
            close_handle = kernel32.CloseHandle
            empty_working_set = psapi.EmptyWorkingSet
            empty_working_set.argtypes = [ctypes.c_void_p]
            empty_working_set.restype = ctypes.c_int
            process_query = 0x0400
            process_set_quota = 0x0100

            for proc in psutil.process_iter(["pid", "name"]):
                pid = proc.info.get("pid") or 0
                if pid <= 4:
                    continue
                handle = None
                try:
                    handle = open_process(process_query | process_set_quota, 0, int(pid))
                    if handle and empty_working_set(handle):
                        trimmed += 1
                    else:
                        failed += 1
                except Exception:
                    failed += 1
                finally:
                    if handle:
                        close_handle(handle)

        after = psutil.virtual_memory().available
        self.last_result = {
            "trimmed_processes": trimmed,
            "failed_processes": failed,
            "available_before_gb": round(before / (1024**3), 2),
            "available_after_gb": round(after / (1024**3), 2),
        }
        return True if trimmed or not IS_WINDOWS else False


class TempCleaner:
    def __init__(self) -> None:
        self.last_cleaned_mb = 0.0

    def _temp_paths(self) -> list[Path]:
        paths = []
        for key in ("TEMP", "TMP"):
            val = os.environ.get(key)
            if val:
                paths.append(Path(val))
        if IS_WINDOWS:
            system_root = os.environ.get("SystemRoot", r"C:\Windows")
            paths.append(Path(system_root) / "Temp")
        unique = []
        seen = set()
        for path in paths:
            try:
                resolved = path.resolve()
            except OSError:
                resolved = path
            if str(resolved).lower() not in seen:
                seen.add(str(resolved).lower())
                unique.append(resolved)
        return unique

    def get_temp_size(self) -> float:
        total = 0
        for path in self._temp_paths():
            if not path.exists():
                continue
            for item in path.rglob("*"):
                try:
                    if item.is_file():
                        total += item.stat().st_size
                except OSError:
                    continue
        return round(total / (1024 * 1024), 1)

    def get_status(self) -> dict[str, Any]:
        return {
            "last_cleaned_mb": self.last_cleaned_mb,
            "current_temp_mb": self.get_temp_size(),
            "paths": [str(p) for p in self._temp_paths()],
        }

    def clean_all(self) -> float:
        before = self.get_temp_size()
        for path in self._temp_paths():
            if not path.exists() or not path.is_dir():
                continue
            for item in path.iterdir():
                try:
                    if item.is_dir():
                        shutil.rmtree(item, ignore_errors=True)
                    else:
                        item.unlink(missing_ok=True)
                except OSError:
                    continue
        after = self.get_temp_size()
        self.last_cleaned_mb = max(round(before - after, 1), 0.0)
        return self.last_cleaned_mb


class WifiOptimizer:
    def get_signal_strength(self) -> int:
        if not IS_WINDOWS:
            return 0
        try:
            out = run_quiet(["netsh", "wlan", "show", "interfaces"], timeout=8).stdout
        except Exception:
            return 0
        for line in out.splitlines():
            normalized = line.lower()
            if "signal" in normalized or "sinyal" in normalized:
                match = re.search(r"(\d{1,3})\s*%", line)
                if match:
                    return min(int(match.group(1)), 100)
        return 0

    def scan_channels(self) -> str:
        if not IS_WINDOWS:
            return ""
        try:
            return run_quiet(["netsh", "wlan", "show", "networks", "mode=bssid"], timeout=12).stdout
        except Exception:
            return ""


class ServiceOptimizer:
    def __init__(self) -> None:
        self.last_result: dict[str, Any] = {}
        self.enabled = IS_WINDOWS

    def trim_safe_services(self) -> dict[str, Any]:
        if not IS_WINDOWS:
            self.last_result = {"success": False, "reason": "windows_only"}
            return self.last_result

        stopped = []
        failed = []
        for service in sorted(SAFE_SERVICE_TRIM_ON_GAME):
            try:
                result = run_quiet(["sc", "stop", service], timeout=8)
                text = (result.stdout + result.stderr).lower()
                if result.returncode == 0 or "service has not been started" in text:
                    stopped.append(service)
                else:
                    failed.append({"service": service, "code": result.returncode})
            except Exception as exc:
                failed.append({"service": service, "error": type(exc).__name__})

        self.last_result = {
            "success": True,
            "stopped_or_idle": stopped,
            "failed": failed,
            "timestamp": time.time(),
        }
        return self.last_result


class BandwidthPrioritizer:
    def __init__(self) -> None:
        self.last_result: dict[str, Any] = {}

    def apply(self) -> bool:
        lowered = set_background_priorities()
        flushed_dns = False
        if IS_WINDOWS:
            try:
                run_quiet(["ipconfig", "/flushdns"], timeout=8)
                flushed_dns = True
            except Exception:
                flushed_dns = False
        self.last_result = {
            "success": True,
            "background_processes_lowered": lowered,
            "dns_flushed": flushed_dns,
        }
        return True

    def remove(self) -> bool:
        self.last_result = {"success": True, "mode": "balanced"}
        return True


class LeakPreventer:
    def __init__(self) -> None:
        self.active = False

    def enable_kill_switch(self) -> bool:
        self.active = True
        return True

    def disable_kill_switch(self) -> bool:
        self.active = False
        return True

    def check_ip_leak(self) -> str:
        return "unknown"


class DPIFirewall:
    def __init__(self) -> None:
        self.blocked: set[str] = set(load_json(data_dir() / "blocked_ips.json", []))

    def start(self) -> None:
        return None

    def get_status(self) -> dict[str, Any]:
        return {
            "blocked_ips": len(self.blocked),
            "connections_tracked": len(self.get_active_connections()),
        }

    def get_active_connections(self) -> list[dict[str, Any]]:
        rows = []
        try:
            conns = psutil.net_connections(kind="inet")
        except Exception:
            return rows
        for conn in conns[:80]:
            proc_name = ""
            if conn.pid:
                try:
                    proc_name = psutil.Process(conn.pid).name()
                except Exception:
                    proc_name = ""
            rows.append(
                {
                    "local": endpoint_to_text(conn.laddr),
                    "remote": endpoint_to_text(conn.raddr),
                    "status": conn.status,
                    "pid": conn.pid,
                    "process": proc_name,
                }
            )
        return rows

    def _block_ip(self, ip: str) -> bool:
        return self.block_ip(ip)

    def block_ip(self, ip: str) -> bool:
        target = str(ipaddress.ip_address(ip))
        self.blocked.add(target)
        save_json(data_dir() / "blocked_ips.json", sorted(self.blocked))
        if IS_WINDOWS:
            rule = f"JarwisOmega Block {target}"
            try:
                run_quiet(
                    [
                        "netsh",
                        "advfirewall",
                        "firewall",
                        "add",
                        "rule",
                        f"name={rule}",
                        "dir=out",
                        "action=block",
                        f"remoteip={target}",
                    ],
                    timeout=10,
                )
                run_quiet(
                    [
                        "netsh",
                        "advfirewall",
                        "firewall",
                        "add",
                        "rule",
                        f"name={rule} In",
                        "dir=in",
                        "action=block",
                        f"remoteip={target}",
                    ],
                    timeout=10,
                )
            except Exception:
                return False
        return True

    def unblock_ip(self, ip: str) -> bool:
        target = str(ipaddress.ip_address(ip))
        self.blocked.discard(target)
        save_json(data_dir() / "blocked_ips.json", sorted(self.blocked))
        if IS_WINDOWS:
            for suffix in ("", " In"):
                try:
                    run_quiet(
                        [
                            "netsh",
                            "advfirewall",
                            "firewall",
                            "delete",
                            "rule",
                            f"name=JarwisOmega Block {target}{suffix}",
                        ],
                        timeout=8,
                    )
                except Exception:
                    pass
        return True


class AutomationEngine:
    def __init__(self, scheduler: Any | None = None) -> None:
        self.scheduler = scheduler
        self.path = data_dir() / "automations.json"
        payload = load_json(self.path, {"profiles": DEFAULT_AUTOMATION_PROFILES, "rules": []})
        self.profiles: list[dict[str, Any]] = payload.get("profiles", DEFAULT_AUTOMATION_PROFILES)
        self.rules: list[dict[str, Any]] = payload.get("rules", [])
        self.last_events: list[dict[str, Any]] = []
        self.media_sessions: dict[str, list[int]] = {}
        self._last_rule_runs: dict[str, float] = {}
        self._save()

    def _save(self) -> None:
        save_json(self.path, {"profiles": self.profiles, "rules": self.rules})

    def list_profiles(self) -> list[dict[str, Any]]:
        return self.profiles

    def list_rules(self) -> list[dict[str, Any]]:
        return self.rules

    def delete_profile(self, profile_id: str) -> dict[str, Any]:
        before = len(self.profiles)
        self.profiles = [p for p in self.profiles if str(p.get("id")) != str(profile_id)]
        removed = before - len(self.profiles)
        self._save()
        self.stop_media_session(str(profile_id))
        return {"success": bool(removed), "removed": removed, "id": profile_id}

    def set_profile_enabled(self, profile_id: str, enabled: bool) -> dict[str, Any]:
        for profile in self.profiles:
            if str(profile.get("id")) == str(profile_id):
                profile["enabled"] = bool(enabled)
                self._save()
                if not enabled:
                    self.stop_media_session(str(profile_id))
                return {"success": True, "profile": profile}
        return {"success": False, "error": "profile_not_found", "id": profile_id}

    def add_or_update_profile(self, profile: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(profile, dict):
            raise ValueError("profile must be an object")
        profile_id = str(profile.get("id") or slugify(profile.get("name") or "profile"))
        name = str(profile.get("name") or profile_id)
        process_names = profile.get("process_names") or []
        if isinstance(process_names, str):
            process_names = [process_names]
        if not process_names:
            raise ValueError("process_names is required")

        normalized = {
            "id": profile_id,
            "name": name,
            "enabled": bool(profile.get("enabled", True)),
            "process_names": [str(p) for p in process_names],
            "on_start": normalize_actions(profile.get("on_start", [])),
            "on_stop": normalize_actions(profile.get("on_stop", [])),
        }
        if any(action.get("type") == "open_music" and action.get("stop_on_exit", True) for action in normalized["on_start"]):
            if not any(action.get("type") == "stop_music" for action in normalized["on_stop"]):
                normalized["on_stop"].append({"type": "stop_music"})

        self.profiles = [p for p in self.profiles if p.get("id") != profile_id]
        self.profiles.append(normalized)
        self._save()
        return normalized

    def add_or_update_rule(self, rule: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(rule, dict):
            raise ValueError("rule must be an object")
        rule_id = str(rule.get("id") or slugify(rule.get("name") or "rule"))
        normalized = {
            "id": rule_id,
            "name": str(rule.get("name") or rule_id),
            "enabled": bool(rule.get("enabled", True)),
            "cooldown_sec": int(rule.get("cooldown_sec", 60)),
            "when": rule.get("when") or {},
            "actions": normalize_actions(rule.get("actions", [])),
        }
        if not normalized["when"]:
            raise ValueError("rule.when is required")
        if not normalized["actions"]:
            raise ValueError("rule.actions is required")
        self.rules = [r for r in self.rules if r.get("id") != rule_id]
        self.rules.append(normalized)
        self._save()
        return normalized

    def match_profile(self, process_name: str) -> dict[str, Any] | None:
        lowered = process_name.lower()
        for profile in self.profiles:
            if not profile.get("enabled", True):
                continue
            for name in profile.get("process_names", []):
                if lowered == str(name).lower():
                    return profile
        return None

    def run_actions(self, profile: dict[str, Any], event: str) -> list[dict[str, Any]]:
        results = []
        for action in profile.get(event, []):
            results.append(self.execute_action(action, profile, event))
        self.last_events = (results + self.last_events)[:20]
        return results

    def register_media_session(self, profile: dict[str, Any], open_result: dict[str, Any]) -> None:
        pid = int(open_result.get("pid") or 0)
        if not pid:
            return
        key = str(profile.get("id") or profile.get("name") or "media")
        self.media_sessions.setdefault(key, [])
        if pid not in self.media_sessions[key]:
            self.media_sessions[key].append(pid)

    def stop_media_session(self, profile_id: str) -> dict[str, Any]:
        pids = self.media_sessions.pop(str(profile_id), [])
        stopped = []
        for pid in pids:
            try:
                proc = psutil.Process(int(pid))
                proc.terminate()
                stopped.append({"pid": pid, "terminated": True})
            except Exception as exc:
                stopped.append({"pid": pid, "error": type(exc).__name__})
        return {"success": True, "stopped": stopped}

    def execute_action(self, action: dict[str, Any], profile: dict[str, Any], event: str) -> dict[str, Any]:
        kind = action.get("type")
        result = {
            "profile": profile.get("name"),
            "event": event,
            "type": kind,
            "success": True,
            "timestamp": time.time(),
        }
        try:
            if kind == "open_url":
                url = str(action.get("url") or "")
                if not (url.startswith("http://") or url.startswith("https://")):
                    raise ValueError("open_url requires http(s) url")
                webbrowser.open(url)
                result["url"] = url
            elif kind == "open_music":
                query = str(action.get("query") or "").strip()
                provider = str(action.get("provider") or "youtube").strip()
                low_bandwidth = bool(action.get("low_bandwidth", False))
                base_url = str(action.get("base_url") or "").strip()
                background = bool(action.get("background", True))
                if not query:
                    raise ValueError("open_music requires query")
                url = build_music_url(provider, query, low_bandwidth, base_url)
                open_result = open_url_background(url) if background else {"success": webbrowser.open(url), "mode": "foreground", "url": url}
                if action.get("stop_on_exit", True):
                    self.register_media_session(profile, open_result)
                result.update({
                    "provider": provider,
                    "query": query,
                    "low_bandwidth": low_bandwidth,
                    "background": background,
                    "stop_on_exit": bool(action.get("stop_on_exit", True)),
                    "url": url,
                    "open_result": open_result,
                })
            elif kind == "stop_music":
                key = str(profile.get("id") or profile.get("name") or "media")
                result["media"] = self.stop_media_session(key)
            elif kind == "schedule_action":
                if not self.scheduler:
                    raise RuntimeError("scheduler is not available")
                task = self.scheduler.schedule(
                    action=str(action.get("action") or "notify"),
                    delay_sec=float(action.get("delay_sec") or 0),
                    run_at=action.get("run_at"),
                    params=action.get("params") or {},
                )
                result["task"] = task
            elif kind == "set_alarm":
                if not self.scheduler:
                    raise RuntimeError("scheduler is not available")
                minutes = float(action.get("minutes") or 0)
                delay_sec = float(action.get("delay_sec") or minutes * 60)
                message = str(action.get("message") or "Alarm süresi doldu kanka.")
                task = self.scheduler.schedule("notify", delay_sec=delay_sec, params={"message": message})
                result["task"] = task
            elif kind == "launch_lossless_scaling":
                webbrowser.open("steam://run/993090")
                result["message"] = "Lossless Scaling launch requested through Steam"
            elif kind == "run_program":
                path = str(action.get("path") or "")
                if not path:
                    raise ValueError("run_program requires path")
                subprocess.Popen([path], cwd=str(Path(path).parent), creationflags=CREATE_NO_WINDOW)
                result["path"] = path
            elif kind == "set_process_priority":
                name = str(action.get("name") or "")
                level = str(action.get("level") or "below")
                changed = set_named_process_priority(name, level)
                result["changed"] = changed
            elif kind == "kill_process":
                name = str(action.get("name") or "")
                killed = kill_named_process(name)
                result["killed"] = killed
            elif kind == "stop_service":
                service = str(action.get("service") or "")
                result["service_result"] = service_control(service, "stop")
            elif kind == "start_service":
                service = str(action.get("service") or "")
                result["service_result"] = service_control(service, "start")
            elif kind == "optimize_game_mode":
                boosted = []
                for process_name in profile.get("process_names", []):
                    boosted.extend(set_named_process_priority(str(process_name), "high"))
                result["background_lowered"] = set_background_priorities()
                result["processes_boosted"] = boosted
                result["power"] = set_ultimate_performance(None)
                result["message"] = "safe FPS optimization applied"
            elif kind == "restore_balanced":
                result["power"] = set_power_plan("SCHEME_BALANCED")
                result["message"] = "balanced mode requested"
            elif kind == "notify":
                message = str(action.get("message") or kind)
                result["message"] = message
                result["notification"] = deliver_notification(message)
            else:
                result["success"] = False
                result["error"] = f"unsupported action: {kind}"
        except Exception as exc:
            result["success"] = False
            result["error"] = str(exc)
        return result

    def evaluate_rules(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        fired = []
        now_ts = time.time()
        for rule in self.rules:
            if not rule.get("enabled", True):
                continue
            rule_id = str(rule.get("id"))
            cooldown = int(rule.get("cooldown_sec", 60))
            if now_ts - self._last_rule_runs.get(rule_id, 0) < cooldown:
                continue
            if not condition_matches(rule.get("when") or {}, context):
                continue
            self._last_rule_runs[rule_id] = now_ts
            profile = {"name": rule.get("name")}
            results = [self.execute_action(action, profile, "rule") for action in rule.get("actions", [])]
            self.last_events = (results + self.last_events)[:20]
            fired.extend(results)
        return fired


class GameOptimizer:
    def __init__(self, automation: AutomationEngine, service_optimizer: ServiceOptimizer) -> None:
        self.automation = automation
        self.service_optimizer = service_optimizer
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.active_processes: dict[str, dict[str, Any]] = {}
        self.last_optimization: dict[str, Any] = {}
        self._previous_power_scheme: str | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="jarwis-process-monitor")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                status = self.scan_once()
                context = build_automation_context(status)
                self.automation.evaluate_rules(context)
            except Exception:
                pass
            self._stop.wait(PROCESS_SCAN_INTERVAL_SEC)

    def scan_once(self) -> dict[str, Any]:
        found: dict[str, dict[str, Any]] = {}
        for proc in psutil.process_iter(["pid", "name", "exe"]):
            name = proc.info.get("name") or ""
            if not name:
                continue
            profile = self.automation.match_profile(name) or profile_from_defaults(name)
            if profile:
                found[name.lower()] = {
                    "pid": proc.info.get("pid"),
                    "name": name,
                    "profile": profile,
                }

        previous = set(self.active_processes)
        current = set(found)

        for key in current - previous:
            info = found[key]
            self.automation.run_actions(info["profile"], "on_start")

        for key in previous - current:
            old = self.active_processes.get(key)
            if old:
                self.automation.run_actions(old["profile"], "on_stop")

        self.active_processes = found
        return self.status()

    def apply_game_mode(self, game_info: dict[str, Any] | None = None) -> dict[str, Any]:
        high = []
        target_names = []
        if game_info:
            target_names = [game_info["name"]]
        else:
            target_names = [g["name"] for g in self.active_processes.values()]

        for proc in psutil.process_iter(["pid", "name"]):
            name = proc.info.get("name") or ""
            if name in target_names:
                try:
                    set_process_priority(proc, "high")
                    high.append(name)
                except Exception:
                    pass

        lowered = set_background_priorities()
        power = set_ultimate_performance(self)
        services = self.service_optimizer.trim_safe_services() if IS_WINDOWS else {}
        self.last_optimization = {
            "success": True,
            "games_boosted": sorted(set(high)),
            "background_lowered": lowered,
            "power": power,
            "services": services,
            "timestamp": time.time(),
        }
        return self.last_optimization

    def restore_balanced(self) -> dict[str, Any]:
        if not IS_WINDOWS:
            return {"success": False, "reason": "windows_only"}
        target = self._previous_power_scheme or "SCHEME_BALANCED"
        try:
            run_quiet(["powercfg", "/setactive", target], timeout=8)
            return {"success": True, "scheme": target}
        except Exception as exc:
            return {"success": False, "error": type(exc).__name__}

    def status(self) -> dict[str, Any]:
        processes = [
            {
                "pid": info.get("pid"),
                "name": info.get("name"),
                "profile": info["profile"].get("name"),
                "is_game": is_default_game_process(str(info.get("name") or "")),
            }
            for info in self.active_processes.values()
        ]
        return {
            "active": bool(processes),
            "game_active": any(item["is_game"] for item in processes),
            "monitor": "process",
            "poll_interval_sec": PROCESS_SCAN_INTERVAL_SEC,
            "active_processes": processes,
            "active_games": [item for item in processes if item["is_game"]],
            "last_optimization": self.last_optimization,
            "automation_events": self.automation.last_events[:5],
        }


class PerformanceTurboManager:
    """Aggressive but reversible Windows gaming optimization layer."""

    def __init__(
        self,
        ram_manager: RAMManager,
        temp_cleaner: TempCleaner,
        service_optimizer: ServiceOptimizer,
        game_optimizer: GameOptimizer,
    ) -> None:
        self.ram_manager = ram_manager
        self.temp_cleaner = temp_cleaner
        self.service_optimizer = service_optimizer
        self.game_optimizer = game_optimizer
        self.state_path = data_dir() / PERFORMANCE_STATE_FILE
        self.state = load_json(self.state_path, {"active": False, "history": []})

    def status(self) -> dict[str, Any]:
        return {
            "active": bool(self.state.get("active", False)),
            "admin": is_admin(),
            "power_scheme": active_power_scheme_guid(),
            "last_result": self.state.get("last_result", {}),
            "history": self.state.get("history", [])[:8],
        }

    def apply(self, level: str = "aggressive") -> dict[str, Any]:
        started = time.time()
        result: dict[str, Any] = {
            "success": True,
            "level": level,
            "admin": is_admin(),
            "steps": [],
            "warnings": [],
            "timestamp": started,
        }

        result["steps"].append({"name": "power", "result": set_ultimate_performance(self.game_optimizer)})
        result["steps"].append({"name": "game_mode_registry", "result": apply_current_user_game_tweaks()})
        result["steps"].append({"name": "mmcss_registry", "result": apply_machine_gaming_tweaks()})

        lowered = set_background_priorities()
        result["steps"].append({"name": "background_priority", "result": {"lowered": lowered}})

        service_result = self.service_optimizer.trim_safe_services()
        result["steps"].append({"name": "services", "result": service_result})

        try:
            ram_ok = self.ram_manager.force_clean()
            result["steps"].append({"name": "ram_trim", "result": {"success": ram_ok, **self.ram_manager.last_result}})
        except Exception as exc:
            result["warnings"].append(f"ram_trim:{type(exc).__name__}")

        try:
            freed = self.temp_cleaner.clean_all()
            result["steps"].append({"name": "temp_clean", "result": {"success": True, "mb_freed": freed}})
        except Exception as exc:
            result["warnings"].append(f"temp_clean:{type(exc).__name__}")

        try:
            game_result = self.game_optimizer.apply_game_mode()
            result["steps"].append({"name": "game_boost", "result": game_result})
        except Exception as exc:
            result["warnings"].append(f"game_boost:{type(exc).__name__}")

        result["estimate"] = estimate_fps_gain(result)
        result["duration_ms"] = int((time.time() - started) * 1000)
        self.state["active"] = True
        self.state["last_result"] = result
        self.state["history"] = ([result] + self.state.get("history", []))[:12]
        save_json(self.state_path, self.state)
        return result

    def restore(self) -> dict[str, Any]:
        result = {
            "success": True,
            "timestamp": time.time(),
            "power": self.game_optimizer.restore_balanced(),
            "note": "Registry tweaks that need restart remain until Windows/session refresh.",
        }
        self.state["active"] = False
        self.state["last_restore"] = result
        save_json(self.state_path, self.state)
        return result


class SystemGuardian:
    """Always-on conservative optimizer and usage learner."""

    def __init__(self, service_optimizer: ServiceOptimizer, temp_cleaner: TempCleaner | None = None) -> None:
        self.service_optimizer = service_optimizer
        self.temp_cleaner = temp_cleaner
        self.state_path = data_dir() / GUARDIAN_STATE_FILE
        payload = load_json(self.state_path, {})
        policy = dict(GUARDIAN_POLICY_DEFAULTS)
        policy.update(payload.get("policy", {}))
        self.state: dict[str, Any] = {
            "policy": policy,
            "usage": payload.get("usage", {}),
            "events": payload.get("events", [])[:30],
            "last_optimization": payload.get("last_optimization", {}),
            "battery": payload.get("battery"),
            "started_at": payload.get("started_at") or time.time(),
            "last_scan": payload.get("last_scan"),
        }
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._known_pids: set[int] = set()
        self._last_save = 0.0
        self._last_battery_alert = 0.0
        self._optimized_this_session = False

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="jarwis-guardian")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.scan_once()
            except Exception as exc:
                self._event("guardian_error", f"Guardian hata verdi: {type(exc).__name__}", {"error": str(exc)})
            self._stop.wait(GUARDIAN_SCAN_INTERVAL_SEC)

    def apply_policy(self, patch: dict[str, Any]) -> dict[str, Any]:
        policy = self.state["policy"]
        for key in GUARDIAN_POLICY_DEFAULTS:
            if key not in patch:
                continue
            if key in {"battery_limit_percent", "cpu_guard_threshold"}:
                policy[key] = max(10, min(100, int(patch[key])))
            elif key == "cpu_hog_min_percent":
                policy[key] = max(1, min(95, int(patch[key])))
            else:
                policy[key] = bool(patch[key])
        self._save(force=True)
        return self.status()

    def scan_once(self) -> dict[str, Any]:
        policy = self.state["policy"]
        now_ts = time.time()
        if policy.get("learn_usage_patterns", True):
            self._learn_usage(now_ts)

        if policy.get("cpu_guard", True):
            self.state["last_cpu_guard"] = self._run_cpu_guard()

        self.state["battery"] = self._battery_health_status(now_ts)

        last_opt = float((self.state.get("last_optimization") or {}).get("timestamp") or 0)
        if policy.get("enabled", True) and (not self._optimized_this_session or now_ts - last_opt >= GUARDIAN_OPTIMIZE_INTERVAL_SEC):
            self.apply_now(reason="scheduled")

        self.state["last_scan"] = now_ts
        self._save()
        return self.status()

    def apply_now(self, reason: str = "manual") -> dict[str, Any]:
        policy = self.state["policy"]
        steps: list[dict[str, Any]] = []

        if policy.get("always_performance", True):
            steps.append({"name": "power", "result": set_ultimate_performance(self)})
        if policy.get("lower_background_processes", True):
            steps.append({"name": "background_priority", "result": set_background_priorities()})
        if policy.get("trim_safe_services", True):
            steps.append({"name": "safe_services", "result": self.service_optimizer.trim_safe_services()})
        if policy.get("cpu_guard", True):
            steps.append({"name": "cpu_guard", "result": self._run_cpu_guard()})

        result = {
            "success": True,
            "reason": reason,
            "steps": steps,
            "timestamp": time.time(),
        }
        self._optimized_this_session = True
        self.state["last_optimization"] = result
        self._event("guardian_optimization", "Sistem performans modu tazelendi.", {"reason": reason})
        self._save(force=True)
        return result

    def _run_cpu_guard(self) -> dict[str, Any]:
        policy = self.state["policy"]
        threshold = float(policy.get("cpu_guard_threshold", 35))
        min_hog = float(policy.get("cpu_hog_min_percent", 8))
        system_cpu = psutil.cpu_percent(interval=0.15)
        result: dict[str, Any] = {
            "success": True,
            "system_cpu": round(system_cpu, 1),
            "threshold": threshold,
            "min_hog_percent": min_hog,
            "throttled": [],
            "closed": [],
            "top_hogs": [],
            "timestamp": time.time(),
        }
        if system_cpu < threshold:
            return result

        samples = sample_process_cpu(min_hog=min_hog, limit=12)
        result["top_hogs"] = [
            {"pid": item["pid"], "name": item["name"], "cpu": item["cpu"]}
            for item in samples
        ]

        background_names = {name.lower() for name in BACKGROUND_PRIORITY_TARGETS}
        close_names = {name.lower() for name in SAFE_CPU_CLOSE_TARGETS}
        protected = {name.lower() for name in CPU_GUARD_PROTECTED_NAMES}
        current_pid = os.getpid()

        for item in samples:
            proc = item.get("process")
            name = str(item.get("name") or "")
            lowered = name.lower()
            pid = int(item.get("pid") or 0)
            if not proc or not pid or pid == current_pid or lowered in protected:
                continue
            if lowered in background_names:
                try:
                    set_process_priority(proc, "below")
                    result["throttled"].append({"pid": pid, "name": name, "cpu": item.get("cpu")})
                except Exception:
                    pass
            if policy.get("close_safe_cpu_hogs", True) and lowered in close_names:
                try:
                    proc.terminate()
                    result["closed"].append({"pid": pid, "name": name, "cpu": item.get("cpu")})
                except Exception:
                    pass

        if result["throttled"] or result["closed"]:
            self._event(
                "cpu_guard",
                "CPU yiyen güvenli arka plan işlemleri kısıldı.",
                {"throttled": result["throttled"], "closed": result["closed"], "system_cpu": result["system_cpu"]},
            )
        return result

    def _learn_usage(self, now_ts: float) -> None:
        usage: dict[str, Any] = self.state.setdefault("usage", {})
        active_pids: set[int] = set()
        hour = f"{time.localtime(now_ts).tm_hour:02d}"

        for proc in psutil.process_iter(["pid", "name", "exe"]):
            pid = int(proc.info.get("pid") or 0)
            name = str(proc.info.get("name") or "").strip()
            if not pid or not should_learn_process(name):
                continue
            active_pids.add(pid)
            key = name.lower()
            row = usage.setdefault(
                key,
                {
                    "name": name,
                    "first_seen": now_ts,
                    "last_seen": now_ts,
                    "launch_count": 0,
                    "hours": {},
                },
            )
            row["name"] = name
            row["last_seen"] = now_ts
            row["last_pid"] = pid
            if pid not in self._known_pids:
                row["launch_count"] = int(row.get("launch_count") or 0) + 1
                hours = row.setdefault("hours", {})
                hours[hour] = int(hours.get(hour) or 0) + 1

        self._known_pids = active_pids
        if len(usage) > GUARDIAN_USAGE_LIMIT:
            keep = sorted(usage.items(), key=lambda item: item[1].get("last_seen", 0), reverse=True)[:GUARDIAN_USAGE_LIMIT]
            self.state["usage"] = dict(keep)

    def _battery_health_status(self, now_ts: float) -> dict[str, Any] | None:
        battery = battery_snapshot()
        if not battery:
            return None
        limit = int(self.state["policy"].get("battery_limit_percent", 80))
        battery.update({
            "health_guard": bool(self.state["policy"].get("battery_health_guard", True)),
            "limit_percent": limit,
            "charge_control_supported": False,
            "charge_control_reason": "Windows tek başına her laptopta şarjı fiziksel kesemez; üretici BIOS/Vantage/MyASUS/Dell Power Manager desteği gerekir.",
        })
        if (
            battery["health_guard"]
            and battery.get("plugged")
            and float(battery.get("percent") or 0) >= limit
            and now_ts - self._last_battery_alert > 900
        ):
            self._last_battery_alert = now_ts
            self._event(
                "battery_health_advice",
                f"Pil %{limit} üstünde ve şarj takılı. Pil sağlığı için üretici limit modu açılmalı veya adaptör çıkarılmalı.",
                {"battery": battery},
            )
        return battery

    def _event(self, event_type: str, message: str, payload: dict[str, Any] | None = None) -> None:
        event = {
            "type": event_type,
            "message": message,
            "payload": payload or {},
            "timestamp": time.time(),
        }
        self.state["events"] = [event] + self.state.get("events", [])[:29]

    def _save(self, force: bool = False) -> None:
        now_ts = time.time()
        if not force and now_ts - self._last_save < 60:
            return
        self._last_save = now_ts
        save_json(self.state_path, self.state)

    def status(self) -> dict[str, Any]:
        usage = sorted(
            self.state.get("usage", {}).values(),
            key=lambda row: (row.get("launch_count", 0), row.get("last_seen", 0)),
            reverse=True,
        )[:12]
        return {
            "active": bool(self.state["policy"].get("enabled", True)),
            "monitor": "guardian",
            "scan_interval_sec": GUARDIAN_SCAN_INTERVAL_SEC,
            "optimize_interval_sec": GUARDIAN_OPTIMIZE_INTERVAL_SEC,
            "policy": self.state.get("policy", {}),
            "last_optimization": self.state.get("last_optimization", {}),
            "last_cpu_guard": self.state.get("last_cpu_guard", {}),
            "battery": self.state.get("battery"),
            "usage_top": usage,
            "events": self.state.get("events", [])[:10],
            "started_at": self.state.get("started_at"),
            "last_scan": self.state.get("last_scan"),
        }


class ScheduledActionManager:
    def __init__(self) -> None:
        self.path = data_dir() / SCHEDULED_TASKS_FILE
        payload = load_json(self.path, {"tasks": [], "events": []})
        self.tasks: list[dict[str, Any]] = payload.get("tasks", [])
        self.events: list[dict[str, Any]] = payload.get("events", [])[:30]
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="jarwis-scheduler")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def schedule(self, action: str, delay_sec: float = 0, run_at: float | None = None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        action = str(action or "").strip()
        if action not in {"shutdown", "restart", "lock", "sleep", "open_url", "open_music", "run_shell", "notify", "cancel_shutdown"}:
            raise ValueError("unsupported scheduled action")
        run_time = float(run_at) if run_at else time.time() + max(float(delay_sec or 0), 0)
        task = {
            "id": f"task-{int(time.time() * 1000)}",
            "action": action,
            "params": params or {},
            "run_at": run_time,
            "status": "pending",
            "created_at": time.time(),
        }
        with self._lock:
            self.tasks.append(task)
            self._save()
        return task

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "active": True,
                "pending": [t for t in self.tasks if t.get("status") == "pending"],
                "history": [t for t in self.tasks if t.get("status") != "pending"][-20:],
                "events": self.events[:10],
            }

    def _loop(self) -> None:
        while not self._stop.is_set():
            due: list[dict[str, Any]] = []
            now_ts = time.time()
            with self._lock:
                for task in self.tasks:
                    if task.get("status") == "pending" and float(task.get("run_at") or 0) <= now_ts:
                        task["status"] = "running"
                        due.append(task)
                if due:
                    self._save()
            for task in due:
                self._run_task(task)
            self._stop.wait(1)

    def _run_task(self, task: dict[str, Any]) -> None:
        try:
            result = execute_scheduled_action(task.get("action", ""), task.get("params") or {})
            task["status"] = "done" if result.get("success", True) else "failed"
            task["result"] = result
        except Exception as exc:
            task["status"] = "failed"
            task["result"] = {"success": False, "error": str(exc)}
        task["finished_at"] = time.time()
        self.events = [{
            "type": "scheduled_action",
            "task_id": task.get("id"),
            "action": task.get("action"),
            "status": task.get("status"),
            "timestamp": time.time(),
        }] + self.events[:29]
        with self._lock:
            self._save()

    def _save(self) -> None:
        self.tasks = self.tasks[-80:]
        save_json(self.path, {"tasks": self.tasks, "events": self.events[:30]})


def should_learn_process(name: str) -> bool:
    lowered = (name or "").strip().lower()
    return bool(lowered and lowered not in PROCESS_LEARNING_NOISE and lowered.endswith(".exe"))


def execute_scheduled_action(action: str, params: dict[str, Any]) -> dict[str, Any]:
    if action == "shutdown":
        return shutdown_windows(restart=False)
    if action == "restart":
        return shutdown_windows(restart=True)
    if action == "cancel_shutdown":
        return cancel_shutdown()
    if action == "lock":
        return lock_workstation()
    if action == "sleep":
        return sleep_windows()
    if action == "open_url":
        url = str(params.get("url") or "")
        if not (url.startswith("http://") or url.startswith("https://")):
            raise ValueError("open_url requires http(s) url")
        background = bool(params.get("background", False))
        opened = open_url_background(url) if background else {"success": webbrowser.open(url), "mode": "foreground", "url": url}
        return {"success": True, "url": url, "open_result": opened}
    if action == "open_music":
        query = str(params.get("query") or "").strip()
        if not query:
            raise ValueError("open_music requires query")
        url = build_music_url(
            str(params.get("provider") or "youtube"),
            query,
            bool(params.get("low_bandwidth", True)),
            str(params.get("base_url") or ""),
        )
        opened = open_url_background(url) if bool(params.get("background", True)) else {"success": webbrowser.open(url), "mode": "foreground", "url": url}
        return {"success": True, "url": url, "query": query, "open_result": opened}
    if action == "run_shell":
        return run_shell_command(
            str(params.get("command") or ""),
            shell=str(params.get("shell") or "powershell"),
            timeout=int(params.get("timeout") or 30),
            allow_dangerous=bool(params.get("allow_dangerous", False)),
        )
    if action == "notify":
        message = str(params.get("message") or "Hatırlatma")
        return {"success": True, "message": message, "notification": deliver_notification(message)}
    raise ValueError("unsupported scheduled action")


def deliver_notification(message: str) -> dict[str, Any]:
    message = str(message or "").strip()
    if not message:
        return {"success": False, "reason": "empty_message"}
    if not IS_WINDOWS:
        return {"success": True, "message": message, "mode": "event_only"}
    try:
        import pythoncom
        import win32com.client

        def _speak() -> None:
            pythoncom.CoInitialize()
            try:
                speaker = win32com.client.Dispatch("SAPI.SpVoice")
                speaker.Speak(message, 1)
            finally:
                pythoncom.CoUninitialize()

        threading.Thread(target=_speak, daemon=True, name="jarwis-notify-voice").start()
        return {"success": True, "mode": "sapi_voice"}
    except Exception as exc:
        return {"success": False, "mode": "event_only", "error": type(exc).__name__}


def shutdown_windows(restart: bool = False) -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"success": False, "reason": "windows_only"}
    args = ["shutdown", "/r" if restart else "/s", "/t", "0"]
    result = run_quiet(args, timeout=8)
    return {"success": result.returncode == 0, "code": result.returncode, "stderr": result.stderr[-500:]}


def cancel_shutdown() -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"success": False, "reason": "windows_only"}
    result = run_quiet(["shutdown", "/a"], timeout=8)
    return {"success": result.returncode == 0, "code": result.returncode, "stderr": result.stderr[-500:]}


def lock_workstation() -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"success": False, "reason": "windows_only"}
    try:
        ctypes.windll.user32.LockWorkStation()
        return {"success": True}
    except Exception as exc:
        return {"success": False, "error": type(exc).__name__}


def sleep_windows() -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"success": False, "reason": "windows_only"}
    result = run_quiet(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], timeout=8)
    return {"success": result.returncode == 0, "code": result.returncode, "stderr": result.stderr[-500:]}


def shell_command_is_dangerous(command: str) -> bool:
    lowered = f" {command.lower()} "
    return any(hint in lowered for hint in SHELL_DENY_HINTS)


def run_shell_command(command: str, shell: str = "powershell", timeout: int = 30, allow_dangerous: bool = False) -> dict[str, Any]:
    command = str(command or "").strip()
    if not command:
        raise ValueError("command is required")
    if len(command) > 3000:
        raise ValueError("command is too long")
    if shell_command_is_dangerous(command) and not allow_dangerous:
        return {
            "success": False,
            "blocked": True,
            "reason": "dangerous_command_requires_explicit_allow",
        }

    shell = (shell or "powershell").strip().lower()
    if shell in {"cmd", "cmd.exe"}:
        args = ["cmd", "/d", "/s", "/c", command]
        shell_name = "cmd"
    else:
        args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command]
        shell_name = "powershell"

    started = time.time()
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(1, min(int(timeout or 30), 120)),
            creationflags=CREATE_NO_WINDOW,
        )
        return {
            "success": result.returncode == 0,
            "shell": shell_name,
            "code": result.returncode,
            "stdout": result.stdout[-4000:],
            "stderr": result.stderr[-4000:],
            "duration_ms": round((time.time() - started) * 1000, 1),
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "shell": shell_name, "error": "timeout"}


def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def registry_set(root: Any, path: str, name: str, value: Any, value_type: Any) -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"success": False, "reason": "windows_only"}
    try:
        key = winreg.CreateKeyEx(root, path, 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, name, 0, value_type, value)
        winreg.CloseKey(key)
        return {"success": True, "path": path, "name": name, "value": value}
    except PermissionError:
        return {"success": False, "path": path, "name": name, "error": "permission_denied"}
    except Exception as exc:
        return {"success": False, "path": path, "name": name, "error": type(exc).__name__}


def apply_current_user_game_tweaks() -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"success": False, "reason": "windows_only"}
    writes = [
        registry_set(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\GameBar", "AutoGameModeEnabled", 1, winreg.REG_DWORD),
        registry_set(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\GameBar", "AllowAutoGameMode", 1, winreg.REG_DWORD),
        registry_set(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\GameBar", "ShowStartupPanel", 0, winreg.REG_DWORD),
        registry_set(winreg.HKEY_CURRENT_USER, r"System\GameConfigStore", "GameDVR_Enabled", 0, winreg.REG_DWORD),
        registry_set(winreg.HKEY_CURRENT_USER, r"System\GameConfigStore", "GameDVR_FSEBehaviorMode", 2, winreg.REG_DWORD),
        registry_set(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled", 0, winreg.REG_DWORD),
    ]
    return {"success": any(w.get("success") for w in writes), "writes": writes}


def apply_machine_gaming_tweaks() -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"success": False, "reason": "windows_only"}
    writes = [
        registry_set(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile",
            "NetworkThrottlingIndex",
            0xFFFFFFFF,
            winreg.REG_DWORD,
        ),
        registry_set(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile",
            "SystemResponsiveness",
            0,
            winreg.REG_DWORD,
        ),
        registry_set(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games",
            "GPU Priority",
            8,
            winreg.REG_DWORD,
        ),
        registry_set(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games",
            "Priority",
            6,
            winreg.REG_DWORD,
        ),
        registry_set(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games",
            "Scheduling Category",
            "High",
            winreg.REG_SZ,
        ),
        registry_set(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games",
            "SFIO Priority",
            "High",
            winreg.REG_SZ,
        ),
        registry_set(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\Power\PowerThrottling",
            "PowerThrottlingOff",
            1,
            winreg.REG_DWORD,
        ),
        registry_set(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
            "HwSchMode",
            2,
            winreg.REG_DWORD,
        ),
        registry_set(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\GameDVR",
            "AllowGameDVR",
            0,
            winreg.REG_DWORD,
        ),
    ]
    return {
        "success": any(w.get("success") for w in writes),
        "admin": is_admin(),
        "writes": writes,
        "note": "Some registry changes may require restart or sign-out.",
    }


def estimate_fps_gain(result: dict[str, Any]) -> dict[str, Any]:
    points = 0
    for step in result.get("steps", []):
        name = step.get("name")
        payload = step.get("result", {})
        if name == "power" and payload.get("success"):
            points += 3
        elif name == "background_priority" and payload.get("lowered"):
            points += min(len(payload["lowered"]), 8)
        elif name == "services" and payload.get("stopped_or_idle"):
            points += min(len(payload["stopped_or_idle"]) * 2, 10)
        elif name == "ram_trim" and payload.get("success"):
            points += 4
        elif name == "temp_clean" and payload.get("mb_freed", 0) > 200:
            points += 2
        elif name == "mmcss_registry" and payload.get("success"):
            points += 6

    if points <= 5:
        real = "0-5 FPS"
    elif points <= 15:
        real = "5-15 FPS"
    elif points <= 25:
        real = "10-25 FPS"
    else:
        real = "15-35 FPS on overloaded/CPU-bound systems"
    return {
        "real_render_gain": real,
        "frame_generation_feel": "1.5x-2x perceived smoothness if Lossless Scaling/LSFG is enabled",
        "score": points,
        "honest_note": "Actual FPS depends on hardware, game engine, thermals, and whether the game is CPU-bound or GPU-bound.",
    }


def sample_process_cpu(min_hog: float = 0.0, limit: int = 120, sample_interval: float = 0.18) -> list[dict[str, Any]]:
    candidates = []
    for proc in psutil.process_iter(["pid", "name", "exe", "username", "memory_percent", "status"]):
        try:
            proc.cpu_percent(interval=None)
            candidates.append(proc)
        except Exception:
            continue
    time.sleep(max(0.05, min(sample_interval, 0.5)))

    rows = []
    for proc in candidates:
        try:
            cpu = proc.cpu_percent(interval=None)
            mem = proc.info.get("memory_percent") or 0.0
            if cpu < min_hog and mem <= 1:
                continue
            rows.append({
                "pid": proc.info.get("pid"),
                "name": proc.info.get("name") or "",
                "exe": proc.info.get("exe") or "",
                "user": proc.info.get("username") or "",
                "status": proc.info.get("status") or "",
                "cpu": round(cpu, 1),
                "mem_percent": round(mem, 2),
                "process": proc,
            })
        except Exception:
            continue

    rows.sort(key=lambda p: (p["cpu"], p["mem_percent"]), reverse=True)
    return rows[:limit]


def strip_process_handles(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{key: value for key, value in row.items() if key != "process"} for row in rows]


def top_processes(limit: int = 6) -> list[dict[str, Any]]:
    return strip_process_handles(sample_process_cpu(min_hog=0.1, limit=limit))


def list_processes(limit: int = 120) -> list[dict[str, Any]]:
    return strip_process_handles(sample_process_cpu(min_hog=0.0, limit=limit))


def set_named_process_priority(name: str, level: str) -> list[dict[str, Any]]:
    changed = []
    if not name:
        return changed
    for proc in psutil.process_iter(["pid", "name"]):
        if (proc.info.get("name") or "").lower() != name.lower():
            continue
        try:
            set_process_priority(proc, level)
            changed.append({"pid": proc.info.get("pid"), "name": proc.info.get("name"), "level": level})
        except Exception as exc:
            changed.append({"pid": proc.info.get("pid"), "name": proc.info.get("name"), "error": type(exc).__name__})
    return changed


def kill_named_process(name: str) -> list[dict[str, Any]]:
    killed = []
    if not name:
        return killed
    for proc in psutil.process_iter(["pid", "name"]):
        if (proc.info.get("name") or "").lower() != name.lower():
            continue
        try:
            proc.terminate()
            killed.append({"pid": proc.info.get("pid"), "name": proc.info.get("name"), "terminated": True})
        except Exception as exc:
            killed.append({"pid": proc.info.get("pid"), "name": proc.info.get("name"), "error": type(exc).__name__})
    return killed


def list_services() -> list[dict[str, Any]]:
    if not IS_WINDOWS:
        return []
    rows = []
    try:
        for svc in psutil.win_service_iter():
            try:
                item = svc.as_dict()
                rows.append(
                    {
                        "name": item.get("name"),
                        "display_name": item.get("display_name"),
                        "status": item.get("status"),
                        "start_type": item.get("start_type"),
                    }
                )
            except Exception:
                continue
    except Exception:
        return []
    rows.sort(key=lambda x: (x.get("status") != "running", str(x.get("display_name") or x.get("name"))))
    return rows


def service_control(service: str, action: str) -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"success": False, "reason": "windows_only"}
    if not service:
        return {"success": False, "error": "service_required"}
    if action not in {"start", "stop"}:
        return {"success": False, "error": "invalid_action"}
    try:
        result = run_quiet(["sc", action, service], timeout=10)
        return {
            "success": result.returncode == 0,
            "service": service,
            "action": action,
            "code": result.returncode,
            "output": (result.stdout + result.stderr)[-800:],
        }
    except Exception as exc:
        return {"success": False, "service": service, "action": action, "error": type(exc).__name__}


def list_power_plans() -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"active": None, "plans": []}
    active = active_power_scheme_guid()
    plans = []
    try:
        result = run_quiet(["powercfg", "/list"], timeout=8)
        for line in result.stdout.splitlines():
            match = re.search(r"([0-9a-fA-F-]{36})\s+\((.*?)\)", line)
            if match:
                plans.append({"guid": match.group(1), "name": match.group(2), "active": match.group(1).lower() == (active or "").lower()})
    except Exception:
        pass
    return {"active": active, "plans": plans}


def set_power_plan(guid_or_alias: str) -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"success": False, "reason": "windows_only"}
    target = guid_or_alias or "SCHEME_BALANCED"
    try:
        result = run_quiet(["powercfg", "/setactive", target], timeout=8)
        return {"success": result.returncode == 0, "target": target, "code": result.returncode}
    except Exception as exc:
        return {"success": False, "target": target, "error": type(exc).__name__}


def network_ping(host: str = "1.1.1.1") -> dict[str, Any]:
    host = host or "1.1.1.1"
    args = ["ping", "-n", "4", host] if IS_WINDOWS else ["ping", "-c", "4", host]
    try:
        result = run_quiet(args, timeout=12)
        text = result.stdout + result.stderr
        times = [int(x) for x in re.findall(r"(?:time|süre)[=<]\s*(\d+)\s*ms", text, flags=re.I)]
        return {
            "success": result.returncode == 0,
            "host": host,
            "avg_ms": round(sum(times) / len(times), 1) if times else None,
            "samples": times,
            "output": text[-1200:],
        }
    except Exception as exc:
        return {"success": False, "host": host, "error": type(exc).__name__}


def disk_snapshot() -> dict[str, Any]:
    partitions = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
            partitions.append(
                {
                    "device": part.device,
                    "mountpoint": part.mountpoint,
                    "fstype": part.fstype,
                    "percent": usage.percent,
                    "free_gb": round(usage.free / (1024**3), 1),
                    "total_gb": round(usage.total / (1024**3), 1),
                }
            )
        except Exception:
            continue
    return {"partitions": partitions}


def system_snapshot() -> dict[str, Any]:
    return {
        "admin": is_admin(),
        "platform": platform.platform(),
        "boot_time": psutil.boot_time(),
        "cpu_percent": psutil.cpu_percent(interval=0.15),
        "cpu_count": psutil.cpu_count(logical=True),
        "memory": {
            "percent": psutil.virtual_memory().percent,
            "available_gb": round(psutil.virtual_memory().available / (1024**3), 2),
            "total_gb": round(psutil.virtual_memory().total / (1024**3), 2),
        },
        "battery": battery_snapshot(),
        "disk": disk_snapshot(),
        "power": list_power_plans(),
        "top_processes": top_processes(10),
        "autostart": get_autostart_status(),
    }


def battery_snapshot() -> dict[str, Any] | None:
    try:
        b = psutil.sensors_battery()
        if not b:
            return None
        return {"percent": b.percent, "plugged": b.power_plugged, "secs_left": b.secsleft}
    except Exception:
        return None


def get_autostart_status() -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"enabled": False, "reason": "windows_only"}
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run")
        value, _ = winreg.QueryValueEx(key, APP_NAME)
        winreg.CloseKey(key)
        return {"enabled": True, "command": value}
    except FileNotFoundError:
        return {"enabled": False}
    except Exception as exc:
        return {"enabled": False, "error": type(exc).__name__}


def set_autostart(enabled: bool, command: str = "") -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"success": False, "reason": "windows_only"}
    try:
        key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
        if enabled:
            cmd = command or f'"{sys.executable}"'
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
            winreg.CloseKey(key)
            return {"success": True, "enabled": True, "command": cmd}
        try:
            winreg.DeleteValue(key, APP_NAME)
        except FileNotFoundError:
            pass
        winreg.CloseKey(key)
        return {"success": True, "enabled": False}
    except Exception as exc:
        return {"success": False, "enabled": enabled, "error": type(exc).__name__}


def build_automation_context(game_status: dict[str, Any] | None = None) -> dict[str, Any]:
    mem = psutil.virtual_memory()
    status = game_status or {}
    active_processes = {p.info.get("name", "").lower() for p in psutil.process_iter(["name"]) if p.info.get("name")}
    return {
        "ram_percent": mem.percent,
        "cpu_percent": psutil.cpu_percent(interval=None),
        "game": {
            "active": bool(status.get("game_active")),
            "active_games": status.get("active_games", []),
        },
        "automation": status,
        "active_processes": active_processes,
        "turbo_active": bool(status.get("last_optimization")),
    }


def condition_matches(condition: dict[str, Any], context: dict[str, Any]) -> bool:
    kind = condition.get("type")
    if kind == "process_running":
        name = str(condition.get("name") or "").lower()
        return bool(name and name in context.get("active_processes", set()))
    if kind == "process_not_running":
        name = str(condition.get("name") or "").lower()
        return bool(name and name not in context.get("active_processes", set()))
    if kind == "ram_above":
        return float(context.get("ram_percent", 0)) >= float(condition.get("percent", 85))
    if kind == "cpu_above":
        return float(context.get("cpu_percent", 0)) >= float(condition.get("percent", 90))
    if kind == "game_active":
        return bool(context.get("game", {}).get("active"))
    if kind == "automation_active":
        return bool(context.get("automation", {}).get("active"))
    return False


def endpoint_to_text(endpoint: Any) -> str:
    if not endpoint:
        return ""
    try:
        return f"{endpoint.ip}:{endpoint.port}"
    except AttributeError:
        try:
            return f"{endpoint[0]}:{endpoint[1]}"
        except Exception:
            return str(endpoint)


def set_process_priority(proc: psutil.Process, level: str) -> None:
    if not IS_WINDOWS:
        return
    priority_map = {
        "below": psutil.BELOW_NORMAL_PRIORITY_CLASS,
        "normal": psutil.NORMAL_PRIORITY_CLASS,
        "high": psutil.HIGH_PRIORITY_CLASS,
    }
    proc.nice(priority_map[level])


def set_background_priorities() -> list[str]:
    lowered = []
    if not IS_WINDOWS:
        return lowered
    for proc in psutil.process_iter(["pid", "name"]):
        name = proc.info.get("name") or ""
        if name not in BACKGROUND_PRIORITY_TARGETS:
            continue
        try:
            set_process_priority(proc, "below")
            lowered.append(name)
        except Exception:
            continue
    return sorted(set(lowered))


def active_power_scheme_guid() -> str | None:
    if not IS_WINDOWS:
        return None
    try:
        result = run_quiet(["powercfg", "/getactivescheme"], timeout=8)
        match = re.search(r"([0-9a-fA-F-]{36})", result.stdout)
        return match.group(1) if match else None
    except Exception:
        return None


def set_high_performance(owner: Any | None = None) -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"success": False, "reason": "windows_only"}
    previous = active_power_scheme_guid()
    if owner is not None and previous and getattr(owner, "_previous_power_scheme", None) is None:
        owner._previous_power_scheme = previous
    try:
        result = run_quiet(["powercfg", "/setactive", "SCHEME_MIN"], timeout=8)
        return {"success": result.returncode == 0, "previous_scheme": previous, "mode": "high_performance"}
    except Exception as exc:
        return {"success": False, "error": type(exc).__name__, "previous_scheme": previous}


def set_ultimate_performance(owner: Any | None = None) -> dict[str, Any]:
    if not IS_WINDOWS:
        return {"success": False, "reason": "windows_only"}
    previous = active_power_scheme_guid()
    if owner is not None and previous and getattr(owner, "_previous_power_scheme", None) is None:
        owner._previous_power_scheme = previous

    attempts = []
    for scheme in (ULTIMATE_PERFORMANCE_GUID, "SCHEME_MIN"):
        try:
            result = run_quiet(["powercfg", "/setactive", scheme], timeout=8)
            attempts.append({"scheme": scheme, "code": result.returncode})
            if result.returncode == 0:
                return {
                    "success": True,
                    "previous_scheme": previous,
                    "mode": "ultimate_performance" if scheme == ULTIMATE_PERFORMANCE_GUID else "high_performance",
                    "attempts": attempts,
                }
        except Exception as exc:
            attempts.append({"scheme": scheme, "error": type(exc).__name__})

    try:
        duplicate = run_quiet(["powercfg", "/duplicatescheme", ULTIMATE_PERFORMANCE_GUID], timeout=10)
        match = re.search(r"([0-9a-fA-F-]{36})", duplicate.stdout + duplicate.stderr)
        if match:
            new_guid = match.group(1)
            result = run_quiet(["powercfg", "/setactive", new_guid], timeout=8)
            attempts.append({"scheme": new_guid, "code": result.returncode})
            if result.returncode == 0:
                return {
                    "success": True,
                    "previous_scheme": previous,
                    "mode": "ultimate_performance_created",
                    "attempts": attempts,
                }
    except Exception as exc:
        attempts.append({"scheme": "duplicate_ultimate", "error": type(exc).__name__})

    return {"success": False, "previous_scheme": previous, "attempts": attempts}


def is_default_game_process(process_name: str) -> bool:
    lowered = process_name.lower()
    return any(lowered == name.lower() for names in DEFAULT_GAMES.values() for name in names)


def profile_from_defaults(process_name: str) -> dict[str, Any] | None:
    lowered = process_name.lower()
    for game_name, names in DEFAULT_GAMES.items():
        if any(lowered == name.lower() for name in names):
            return {
                "id": slugify(game_name),
                "name": f"{game_name} FPS Mode",
                "enabled": True,
                "process_names": names,
                "on_start": [{"type": "optimize_game_mode"}],
                "on_stop": [{"type": "restore_balanced"}],
            }
    return None


def normalize_actions(actions: Any) -> list[dict[str, Any]]:
    if not isinstance(actions, list):
        return []
    normalized = []
    for action in actions:
        if isinstance(action, dict) and action.get("type"):
            normalized.append(action)
    return normalized


def build_music_url(provider: str, query: str, low_bandwidth: bool = False, base_url: str = "") -> str:
    provider = (provider or "youtube").strip().lower()
    if provider not in MUSIC_PROVIDERS:
        provider = "youtube"
    q = urllib.parse.quote_plus(query.strip())
    if provider == "spotify":
        return f"https://open.spotify.com/search/{q}"
    if provider == "youtube_music":
        return f"https://music.youtube.com/search?q={q}"
    base = (base_url or "http://127.0.0.1:8888").rstrip("/")
    return f"{base}/music/youtube-lite?query={q}&low=1" if low_bandwidth else f"{base}/music/youtube-lite?query={q}"


def browser_candidates() -> list[Path]:
    if not IS_WINDOWS:
        return []
    roots = [
        os.environ.get("ProgramFiles(x86)", ""),
        os.environ.get("ProgramFiles", ""),
        os.environ.get("LocalAppData", ""),
    ]
    rels = [
        r"Microsoft\Edge\Application\msedge.exe",
        r"Google\Chrome\Application\chrome.exe",
        r"BraveSoftware\Brave-Browser\Application\brave.exe",
    ]
    candidates = []
    for root in roots:
        if not root:
            continue
        for rel in rels:
            path = Path(root) / rel
            if path.exists():
                candidates.append(path)
    return candidates


def open_url_background(url: str) -> dict[str, Any]:
    if not (url.startswith("http://") or url.startswith("https://")):
        webbrowser.open(url)
        return {"success": True, "mode": "foreground-fallback", "url": url}
    if IS_WINDOWS:
        for browser in browser_candidates():
            try:
                proc = subprocess.Popen(
                    [
                        str(browser),
                        "--new-window",
                        f"--app={url}",
                        "--window-size=360,120",
                        "--window-position=-32000,-32000",
                        "--autoplay-policy=no-user-gesture-required",
                        "--disable-features=PreloadMediaEngagementData,MediaEngagementBypassAutoplayPolicies",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW,
                )
                return {"success": True, "mode": "background-browser", "browser": browser.name, "pid": proc.pid, "url": url}
            except Exception:
                continue
    webbrowser.open(url)
    return {"success": True, "mode": "foreground-fallback", "url": url}


def slugify(text: Any) -> str:
    raw = str(text or "profile").strip().lower()
    raw = re.sub(r"[^a-z0-9]+", "-", raw)
    return raw.strip("-") or "profile"


def runtime_summary() -> dict[str, Any]:
    return {
        "standalone_core": True,
        "platform": platform.platform(),
        "data_dir": str(data_dir()),
        "windows": IS_WINDOWS,
    }


def automation_capabilities() -> dict[str, Any]:
    return {
        "profile_triggers": [
            "process_start",
            "process_stop",
        ],
        "rule_triggers": [
            "process_running",
            "process_not_running",
            "ram_above",
            "cpu_above",
            "game_active",
            "automation_active",
        ],
        "actions": [
            {"type": "open_music", "params": ["provider", "query", "low_bandwidth", "background", "stop_on_exit"]},
            {"type": "stop_music", "params": []},
            {"type": "set_alarm", "params": ["minutes", "delay_sec", "message"]},
            {"type": "schedule_action", "params": ["action", "delay_sec", "run_at", "params"]},
            {"type": "open_url", "params": ["url"]},
            {"type": "run_program", "params": ["path"]},
            {"type": "set_process_priority", "params": ["name", "level"]},
            {"type": "kill_process", "params": ["name"]},
            {"type": "stop_service", "params": ["service"]},
            {"type": "start_service", "params": ["service"]},
            {"type": "optimize_game_mode", "params": []},
            {"type": "restore_balanced", "params": []},
            {"type": "launch_lossless_scaling", "params": []},
            {"type": "notify", "params": ["message"]},
        ],
        "scheduled_actions": [
            "shutdown",
            "restart",
            "lock",
            "sleep",
            "open_url",
            "open_music",
            "run_shell",
            "notify",
            "cancel_shutdown",
        ],
    }

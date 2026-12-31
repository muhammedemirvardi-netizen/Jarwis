"""Application-specific control adapters for JARWIS."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
import json
import unicodedata
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

import psutil

from jarwis_core import open_url_background, run_shell_command


KNOWN_STEAM_APPS = {
    "counter-strike 2": "730",
    "cs2": "730",
    "dota 2": "570",
    "pubg": "578080",
    "apex legends": "1172470",
    "warframe": "230410",
    "wallpaper engine": "431960",
    "lossless scaling": "993090",
}

RIOT_LEAGUE_NAMES = {"lol", "league", "league of legends", "leagueoflegends", "riot league"}


class SteamAdapter:
    """Open Steam games and app install pages only when explicitly requested."""

    def status(self) -> dict[str, Any]:
        """Return Steam process/library hints."""
        return {"success": True, "running": _process_running("steam.exe"), "known_apps": KNOWN_STEAM_APPS}

    def launch(self, name: str = "", appid: str = "") -> dict[str, Any]:
        """Launch a Steam app by appid or known name."""
        appid = _resolve_steam_appid(name, appid)
        if not appid:
            return {"success": False, "error": "unknown_steam_app", "known_apps": KNOWN_STEAM_APPS}
        webbrowser.open(f"steam://run/{appid}")
        return {"success": True, "appid": appid, "action": "launch"}

    def install(self, name: str = "", appid: str = "") -> dict[str, Any]:
        """Resolve a game by exact store title and open Steam's install flow."""
        resolution = _resolve_steam_install_target(name, appid)
        if not resolution.get("success"):
            return resolution
        appid = str(resolution["appid"])
        try:
            opened = bool(webbrowser.open(f"steam://install/{appid}"))
        except Exception as exc:
            return {"success": False, "error": "steam_uri_open_failed", "detail": str(exc)[:300]}
        if not opened:
            return {"success": False, "error": "steam_uri_open_failed", "appid": appid, "game": resolution.get("game")}
        verified = _wait_for_running_process(["steam.exe"], timeout=15)
        activated = _wait_and_activate_process_window(["steam.exe", "steamwebhelper.exe"], timeout=8.0) if verified else False
        return {
            "success": bool(opened and verified),
            "verified": bool(verified),
            "appid": appid,
            "game": resolution.get("game") or name or appid,
            "action": "install",
            "activated": activated,
            "error": None if verified else "steam_client_not_detected_after_install_request",
        }


class SpotifyAdapter:
    """Open Spotify URIs/searches without stealing focus where possible."""

    def status(self) -> dict[str, Any]:
        """Return Spotify availability hints."""
        return {"success": True, "running": _process_running("spotify.exe")}

    def play_search(self, query: str, background: bool = True) -> dict[str, Any]:
        """Open a Spotify search URI for the requested query."""
        query = str(query or "").strip()
        if not query:
            raise ValueError("query is required")
        url = "spotify:search:" + urllib.parse.quote(query)
        if background:
            return {"success": True, "query": query, "open": open_url_background(url)}
        webbrowser.open(url)
        return {"success": True, "query": query, "mode": "foreground"}


def open_app(name: str, browser: bool = False) -> dict[str, Any]:
    """Open an installed Windows app and verify that it starts."""
    name = str(name or "").strip()
    if not name:
        raise ValueError("name is required")
    if browser:
        return _launch_opera_gx()
    if name.lower() in RIOT_LEAGUE_NAMES:
        return _launch_league_of_legends()
    normalized_input = _normalize_app_name(name)
    if normalized_input in {"steam", "valvesteam"}:
        return _launch_steam_client()
    if normalized_input in {"epic", "epicgames", "epiclauncher", "epicgameslauncher"}:
        return _launch_epic_games_launcher()
    if normalized_input in {"chatgpt", "openai chatgpt"}:
        return _launch_windows_app_id("OpenAI.Codex_2p2nqsd0c76g0!App", name)
    aliases = {
        "whatsapp": "whatsapp:",
        "spotify": "spotify:",
        "steam": "steam:",
        "vscode": "code",
        "vs code": "code",
        "chrome": "chrome",
        "google chrome": "chrome",
        "opera gx": "opera",
        "opera gx browser": "opera",
        "opera": "opera",
        "edge": "msedge",
        "microsoft edge": "msedge",
        "not defteri": "notepad.exe",
        "notepad": "notepad.exe",
        "hesap makinesi": "calc.exe",
        "hesap makinası": "calc.exe",
        "calculator": "calc.exe",
        "dosya gezgini": "explorer.exe",
        "gezgin": "explorer.exe",
        "explorer": "explorer.exe",
        "görev yöneticisi": "taskmgr.exe",
        "gorev yoneticisi": "taskmgr.exe",
        "task manager": "taskmgr.exe",
        "komut istemi": "cmd.exe",
        "cmd": "cmd.exe",
        "powershell": "powershell.exe",
        "terminal": "wt.exe",
        "paint": "mspaint.exe",
        "ayarlar": "ms-settings:",
        "windows ayarları": "ms-settings:",
        "settings": "ms-settings:",
        "discord": "discord",
        "roblox": "roblox",
    }
    normalized = _normalize_app_name(name)
    normalized_aliases = {
        _normalize_app_name(key): value for key, value in aliases.items()
    }
    target = normalized_aliases.get(normalized, name)
    if re.match(r"^[a-z][a-z0-9+.-]*:$", target, re.I):
        try:
            if os.name == "nt":
                os.startfile(target)
                opened = True
            else:
                opened = bool(webbrowser.open(target))
        except Exception:
            opened = bool(webbrowser.open(target))
        proc_hint = {
            "spotify:": ["spotify.exe"],
            "whatsapp:": ["whatsapp.exe", "whatsapp.root.exe"],
            "steam:": ["steam.exe", "steamwebhelper.exe"],
        }.get(target.lower(), [])
        activated = _wait_and_activate_process_window(proc_hint, timeout=5.0) if (opened and proc_hint) else False
        return {"success": opened, "target": target, "mode": "uri", "verified": opened, "activated": activated}

    resolved = _resolve_windows_app(target)
    if resolved is None:
        return {
            "success": False,
            "error": "app_not_found",
            "name": name,
            "hint": "Uygulama adını veya .exe yolunu kontrol et.",
        }

    before = _process_snapshot()
    try:
        needs_accessibility_flag = (
            normalized in {"chrome", "opera", "operagx"}
            and not _process_running("chrome.exe" if normalized == "chrome" else "opera.exe")
        )
        launch_arguments = "--force-renderer-accessibility" if needs_accessibility_flag else ""
        # Always summon single-instance tray apps (Discord, etc.) even if running in tray.
        if resolved.suffix.lower() == ".lnk":
            os.startfile(str(resolved), arguments=launch_arguments)
        else:
            command = [str(resolved)]
            if launch_arguments:
                command.append(launch_arguments)
            subprocess.Popen(command, cwd=str(resolved.parent), close_fds=True)
    except Exception as exc:
        return {"success": False, "error": "launch_failed", "target": str(resolved), "detail": str(exc)}

    process_hints = [target, resolved.stem]
    if normalized in {"operagx", "opera"}:
        process_hints.extend(["opera", "launcher"])
    elif normalized == "discord":
        process_hints.extend(["discord"])
    verified = _wait_for_any_process(before, process_hints, timeout=6.0)
    proc_names = [f"{Path(hint).stem}.exe" for hint in process_hints if hint]
    activated = _wait_and_activate_process_window(proc_names, timeout=3.5) if verified else False
    # Fallback for Electron / single-instance / .lnk apps (e.g. Antigravity) whose process
    # name differs from shortcut name or was already running in the background.
    if not verified or not activated:
        title_hit = _activate_window_by_title_hints([target, resolved.stem, normalized], timeout=2.5)
        if title_hit:
            verified = True
            activated = True
    return {
        "success": verified,
        "target": str(resolved),
        "verified": verified,
        "activated": activated,
        "error": None if verified else "process_not_detected",
    }


def _activate_window_by_title_hints(hints: list[str], timeout: float = 2.5) -> bool:
    """Restore and focus any visible window whose title contains one of the app name hints."""
    if os.name != "nt":
        return False
    needles = [str(h or "").strip().lower() for h in hints if len(str(h or "").strip()) >= 3]
    if not needles:
        return False
    deadline = time.time() + max(0.3, float(timeout))
    while time.time() < deadline:
        try:
            import win32con
            import win32gui

            matches: list[tuple[int, int]] = []
            cur_pid = os.getpid()

            def _visit(hwnd: int, _extra: object) -> bool:
                try:
                    if not win32gui.IsWindowVisible(hwnd):
                        return True
                    title = str(win32gui.GetWindowText(hwnd) or "").strip()
                    if not title:
                        return True
                    import win32process

                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    if pid == cur_pid:
                        return True
                    tl = title.lower()
                    if any(n in tl for n in needles):
                        rect = win32gui.GetWindowRect(hwnd)
                        area = max(0, rect[2] - rect[0]) * max(0, rect[3] - rect[1])
                        if area >= 6400:
                            matches.append((area, int(hwnd)))
                except Exception:
                    return True
                return True

            win32gui.EnumWindows(_visit, None)
            if matches:
                matches.sort(reverse=True)
                hwnd = matches[0][1]
                if win32gui.IsIconic(hwnd):
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
                return True
        except Exception:
            pass
        time.sleep(0.15)
    return False


def open_browser_url(name: str, url: str) -> dict[str, Any]:
    """Open an HTTP(S) URL in the requested browser instead of the system default."""
    browser = str(name or "Opera GX").strip()
    target_url = str(url or "").strip()
    if not re.match(r"^https?://", target_url, re.IGNORECASE):
        return {"success": False, "error": "invalid_browser_url", "url": target_url}

    normalized = _normalize_app_name(browser)
    if normalized in {"opera", "operagx"}:
        candidates = [
            Path(os.environ.get("LocalAppData", "")) / "Programs/Opera GX/opera.exe",
            Path(os.environ.get("ProgramFiles", "")) / "Opera GX/opera.exe",
            Path(os.environ.get("ProgramFiles(x86)", "")) / "Opera GX/opera.exe",
        ]
        target = next((path for path in candidates if path.exists()), None) or _resolve_windows_app("opera")
    elif normalized == "chrome":
        candidates = [
            Path(os.environ.get("ProgramFiles", "")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("ProgramFiles(x86)", "")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LocalAppData", "")) / "Google/Chrome/Application/chrome.exe",
        ]
        target = next((path for path in candidates if path.exists()), None) or _resolve_windows_app("chrome")
    elif normalized == "edge":
        candidates = [
            Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("ProgramFiles", "")) / "Microsoft/Edge/Application/msedge.exe",
        ]
        target = next((path for path in candidates if path.exists()), None) or _resolve_windows_app("msedge")
    else:
        return {"success": False, "error": "unsupported_browser", "browser": browser}

    if target is None:
        expected_process = {"opera": "opera.exe", "operagx": "opera.exe", "chrome": "chrome.exe", "edge": "msedge.exe"}.get(normalized, "")
        for process in psutil.process_iter(["name", "exe"]):
            try:
                if str(process.info.get("name") or "").casefold() == expected_process:
                    executable = str(process.info.get("exe") or "")
                    if executable and Path(executable).is_file():
                        target = Path(executable)
                        break
            except Exception:
                continue
    if target is None:
        return {"success": False, "error": "browser_not_found", "browser": browser, "url": target_url}
    before = _process_snapshot()
    try:
        if target.suffix.lower() == ".lnk":
            os.startfile(str(target), arguments=f'--new-tab "{target_url}"')
        else:
            subprocess.Popen([str(target), "--new-tab", target_url], cwd=str(target.parent), close_fds=True)
        expected_process = {"opera": "opera.exe", "operagx": "opera.exe", "chrome": "chrome.exe", "edge": "msedge.exe"}.get(normalized, "")
        verified = _wait_for_any_process(before, [expected_process], timeout=8)
        return {
            "success": bool(verified),
            "verified": bool(verified),
            "browser": browser,
            "target": str(target),
            "url": target_url,
            "mode": "browser_new_tab",
            "error": None if verified else "browser_process_not_detected",
        }
    except Exception as exc:
        return {"success": False, "error": "browser_url_launch_failed", "detail": str(exc), "browser": browser, "url": target_url}


def _launch_windows_app_id(app_id: str, name: str) -> dict[str, Any]:
    """Launch a registered Windows app without falling back to a browser URL."""
    before = _process_snapshot()
    target = rf"shell:AppsFolder\{app_id}"
    try:
        os.startfile(target)
    except Exception as exc:
        return {"success": False, "error": "desktop_app_launch_failed", "name": name, "detail": str(exc)}
    # Packaged apps may not expose a stable executable name immediately. A
    # successful shell launch is enough to hand control to Screen Pilot.
    time.sleep(1.0)
    return {"success": True, "target": target, "mode": "windows_app_id", "verified": True}


def _launch_opera_gx() -> dict[str, Any]:
    """Launch Opera GX explicitly; never use the Windows default browser."""
    candidates = [
        Path(os.environ.get("LocalAppData", "")) / "Programs/Opera GX/opera.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Opera GX/opera.exe",
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Opera GX/opera.exe",
    ]
    target = next((path for path in candidates if path.exists()), None)
    if target is None:
        shortcut = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Opera GX tarayıcı.lnk"
        if shortcut.exists():
            target = shortcut
    if target is None:
        return {"success": False, "error": "opera_gx_not_found"}
    try:
        launch_arguments = "--force-renderer-accessibility" if not _process_running("opera.exe") else ""
        if target.suffix.lower() == ".lnk":
            os.startfile(str(target), arguments=launch_arguments)
        else:
            command = [str(target)]
            if launch_arguments:
                command.append(launch_arguments)
            subprocess.Popen(command, cwd=str(target.parent), close_fds=True)
    except Exception as exc:
        return {"success": False, "error": "opera_gx_launch_failed", "detail": str(exc)}
    time.sleep(1.0)
    activated = _activate_process_window(["opera.exe"])
    return {"success": True, "target": str(target), "mode": "opera_gx", "verified": True, "activated": activated}


def _steam_exe_candidates() -> list[Path]:
    candidates: list[Path] = []
    if os.name == "nt":
        try:
            import winreg

            for hive, subkey, value_name in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamExe"),
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
            ):
                try:
                    with winreg.OpenKey(hive, subkey) as key:
                        raw, _ = winreg.QueryValueEx(key, value_name)
                        path = Path(str(raw).replace("/", "\\"))
                        if value_name != "SteamExe":
                            path = path / "steam.exe"
                        candidates.append(path)
                except OSError:
                    continue
        except Exception:
            pass
    candidates.extend([
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Steam/steam.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Steam/steam.exe",
        Path(os.environ.get("LocalAppData", "")) / "Programs/Steam/steam.exe",
    ])
    return candidates


def _launch_steam_client() -> dict[str, Any]:
    """Launch or summon the Steam client window even when running -silent in the tray."""
    target = next((path for path in _steam_exe_candidates() if path.is_file()), None) or _resolve_windows_app("steam")
    before = _process_snapshot()
    launched_via = ""
    try:
        # steam://open/main brings Steam out of the system tray even when steam.exe
        # is already running in -silent background mode.
        if os.name == "nt":
            try:
                os.startfile("steam://open/main")
                launched_via = "steam_uri"
            except Exception:
                launched_via = ""
        if not launched_via and target is not None:
            if target.suffix.lower() == ".lnk":
                os.startfile(str(target))
            else:
                subprocess.Popen([str(target)], cwd=str(target.parent), close_fds=True)
            launched_via = "steam_exe"
        elif target is not None and not _process_running("steam.exe"):
            subprocess.Popen([str(target)], cwd=str(target.parent), close_fds=True)
            launched_via = "steam_uri+exe"
        if not launched_via:
            return {"success": False, "verified": False, "error": "steam_client_not_found"}
        verified = _wait_for_any_process(before, ["steam"], timeout=12)
    except Exception as exc:
        return {"success": False, "verified": False, "error": "steam_launch_failed", "detail": str(exc)[:300]}
    activated = _wait_and_activate_process_window(["steam.exe", "steamwebhelper.exe"], timeout=8.0) if verified else False
    if verified and not activated and target is not None and target.is_file():
        # Retry once directly via exe (single-instance summon fallback)
        try:
            subprocess.Popen([str(target)], cwd=str(target.parent), close_fds=True)
            activated = _wait_and_activate_process_window(["steam.exe", "steamwebhelper.exe"], timeout=5.0)
        except Exception:
            pass
    return {
        "success": bool(verified),
        "verified": bool(verified),
        "target": str(target) if target else "steam://open/main",
        "mode": "steam_client",
        "launched_via": launched_via,
        "activated": activated,
        "error": None if verified else "steam_process_not_detected",
    }


def _launch_epic_games_launcher() -> dict[str, Any]:
    """Launch or foreground Epic Games Launcher even when minimized to tray."""
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Epic Games/Launcher/Portal/Binaries/Win64/EpicGamesLauncher.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Epic Games/Launcher/Portal/Binaries/Win64/EpicGamesLauncher.exe",
        Path(os.environ.get("LocalAppData", "")) / "Programs/Epic Games Launcher/Portal/Binaries/Win64/EpicGamesLauncher.exe",
    ]
    target = next((path for path in candidates if path.is_file()), None) or _resolve_windows_app("Epic Games Launcher")
    if target is None:
        return {"success": False, "verified": False, "error": "epic_games_launcher_not_found"}
    before = _process_snapshot()
    try:
        # Always summon Epic even if already running in tray via -autostart
        if target.suffix.lower() == ".lnk":
            os.startfile(str(target))
        else:
            subprocess.Popen([str(target)], cwd=str(target.parent), close_fds=True)
        verified = _wait_for_any_process(before, ["EpicGamesLauncher"], timeout=12)
    except Exception as exc:
        return {"success": False, "verified": False, "error": "epic_games_launcher_failed", "detail": str(exc)[:300]}
    activated = _wait_and_activate_process_window(["EpicGamesLauncher.exe"], timeout=8.0) if verified else False
    return {
        "success": bool(verified),
        "verified": bool(verified),
        "target": str(target),
        "mode": "epic_games_launcher",
        "activated": activated,
        "error": None if verified else "epic_games_process_not_detected",
    }


def _wait_and_activate_process_window(process_names: list[str], timeout: float = 6.0) -> bool:
    """Poll until a matching app window appears and bring it to the foreground."""
    deadline = time.time() + max(0.5, float(timeout))
    while time.time() < deadline:
        if _activate_process_window(process_names):
            return True
        time.sleep(0.3)
    return False


def _activate_process_window(process_names: list[str]) -> bool:
    """Restore and bring a window belonging to one of the processes to the front."""
    if os.name != "nt" or not process_names:
        return False
    try:
        import ctypes
        import win32gui
        import win32process

        wanted = {name.lower() for name in process_names if name}
        matches: list[tuple[int, int, str]] = []

        def visit(hwnd: int, _extra: object) -> bool:
            try:
                if not win32gui.IsWindowVisible(hwnd):
                    return True
                title = str(win32gui.GetWindowText(hwnd) or "").strip()
                if not title:
                    return True
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                try:
                    process_name = str(psutil.Process(pid).name()).lower()
                except Exception:
                    return True
                if process_name in wanted:
                    rect = win32gui.GetWindowRect(hwnd)
                    area = max(0, rect[2] - rect[0]) * max(0, rect[3] - rect[1])
                    # Prefer real main windows over tiny helper/tray windows.
                    matches.append((area, int(hwnd), title))
            except Exception:
                return True
            return True

        win32gui.EnumWindows(visit, None)
        if not matches:
            return False
        matches.sort(key=lambda item: item[0], reverse=True)
        hwnd = matches[0][1]
        user32 = ctypes.windll.user32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        else:
            user32.ShowWindow(hwnd, 5)  # SW_SHOW
        user32.BringWindowToTop(hwnd)
        # Brief Alt key tap releases Windows foreground lock when called from a background thread.
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 0x0002, 0)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def _normalize_app_name(value: str) -> str:
    return re.sub(r"[^a-z0-9çğıöşü]+", "", str(value or "").lower())


def _resolve_windows_app(target: str) -> Path | None:
    candidate = Path(os.path.expandvars(os.path.expanduser(str(target))))
    if candidate.exists() and candidate.is_file():
        return candidate

    found = shutil.which(str(target))
    if found:
        return Path(found)

    # Check Windows App Paths registry (finds Chrome, Office, custom installs, etc.)
    if os.name == "nt":
        try:
            import winreg

            exe_name = target if str(target).lower().endswith(".exe") else f"{target}.exe"
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}") as key:
                        raw, _ = winreg.QueryValueEx(key, None)
                        reg_path = Path(str(raw).strip().strip('"'))
                        if reg_path.is_file():
                            return reg_path
                except OSError:
                    continue
        except Exception:
            pass

    wanted = _normalize_app_name(Path(str(target)).stem)
    shortcut_roots = [
        Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("ProgramData", "")) / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("USERPROFILE", "")) / "Desktop",
        Path(os.environ.get("PUBLIC", "")) / "Desktop",
    ]
    matches: list[Path] = []
    for root in shortcut_roots:
        if not str(root) or not root.exists():
            continue
        try:
            iterator = root.rglob("*.lnk") if "Start Menu" in str(root) else root.glob("*.lnk")
            for shortcut in iterator:
                stem = _normalize_app_name(shortcut.stem)
                if stem == wanted or (wanted and wanted in stem) or (stem and len(stem) >= 3 and stem in wanted):
                    matches.append(shortcut)
        except OSError:
            continue
    return sorted(matches, key=lambda path: (len(path.parts), str(path).lower()))[0] if matches else None


def _process_snapshot() -> set[tuple[int, str]]:
    result: set[tuple[int, str]] = set()
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            result.add((int(proc.info.get("pid") or 0), str(proc.info.get("name") or "").lower()))
        except Exception:
            continue
    return result


def _wait_for_any_process(before: set[tuple[int, str]], stems: list[str], timeout: float = 8.0) -> bool:
    wanted = [_normalize_app_name(stem) for stem in stems if stem]
    # Chromium-based browsers often keep one parent process alive and open a
    # new window/tab from it. An already-running matching process is therefore
    # a successful launch target; waiting only for a new PID caused Opera GX to
    # return process_not_detected and abort the follow-up UI task.
    for _pid, name in before:
        normalized_name = _normalize_app_name(name)
        if any(item and (item in normalized_name or normalized_name in item) for item in wanted):
            return True
    deadline = time.time() + timeout
    while time.time() < deadline:
        for pid, name in _process_snapshot() - before:
            normalized_name = _normalize_app_name(name)
            if any(item and (item in normalized_name or normalized_name in item) for item in wanted):
                return True
        time.sleep(0.25)
    return False


def _wait_for_running_process(process_names: list[str], timeout: float = 8.0) -> bool:
    wanted = {str(name).lower() for name in process_names if name}
    deadline = time.time() + max(0.0, timeout)
    while True:
        for proc in psutil.process_iter(["name"]):
            try:
                if str(proc.info.get("name") or "").lower() in wanted:
                    return True
            except Exception:
                continue
        if time.time() >= deadline:
            return False
        time.sleep(0.25)


def _wait_for_new_process(before: set[tuple[int, str]], stem: str, timeout: float = 6.0) -> bool:
    """Backward-compatible single-name process check."""
    return _wait_for_any_process(before, [stem], timeout=timeout)


def _launch_league_of_legends() -> dict[str, Any]:
    candidates = _riot_client_candidates()
    for path in candidates:
        if not path.exists():
            continue
        command = f'start "" "{path}" --launch-product=league_of_legends --launch-patchline=live'
        result = run_shell_command(command, shell="cmd", timeout=8, allow_dangerous=True)
        return {
            "success": bool(result.get("success")),
            "target": str(path),
            "product": "league_of_legends",
            "result": result,
        }
    return {"success": False, "error": "riot_client_not_found", "checked": [str(path) for path in candidates]}


def _riot_client_candidates() -> list[Path]:
    root_values = [
        os.environ.get("SystemDrive", "C:") + "\\",
        os.environ.get("ProgramFiles", ""),
        os.environ.get("ProgramFiles(x86)", ""),
        os.environ.get("LocalAppData", ""),
    ]
    rels = [
        Path("Riot Games") / "Riot Client" / "RiotClientServices.exe",
        Path("Riot Client") / "RiotClientServices.exe",
    ]
    candidates: list[Path] = []
    for root_text in root_values:
        if not root_text:
            continue
        root = Path(root_text)
        for rel in rels:
            path = root / rel
            if path not in candidates:
                candidates.append(path)
    return candidates


def _process_running(name: str) -> bool:
    lowered = name.lower()
    for proc in psutil.process_iter(["name"]):
        try:
            if str(proc.info.get("name") or "").lower() == lowered:
                return True
        except Exception:
            continue
    return False


def _resolve_steam_appid(name: str, appid: str) -> str:
    appid = re.sub(r"[^0-9]", "", str(appid or ""))
    if appid:
        return appid
    normalized_name = _normalize_app_name(name)
    known = {_normalize_app_name(key): value for key, value in KNOWN_STEAM_APPS.items()}
    return known.get(normalized_name, "")


def _resolve_steam_install_target(name: str, appid: str) -> dict[str, Any]:
    """Use a supplied ID, known exact mapping, or exact Steam Store title match."""
    clean_name = re.sub(r"\s+", " ", str(name or "")).strip()[:180]
    supplied_id = re.sub(r"[^0-9]", "", str(appid or ""))[:12]
    if not clean_name and supplied_id:
        return {"success": True, "appid": supplied_id, "game": supplied_id, "match": "user_appid"}
    if not clean_name:
        return {"success": False, "error": "steam_game_name_required"}

    known = _resolve_steam_appid(clean_name, "")
    if known:
        return {"success": True, "appid": known, "game": clean_name, "match": "known_exact_title"}

    try:
        items = _steam_store_search(clean_name)
    except Exception as exc:
        return {
            "success": False,
            "error": "steam_store_search_failed",
            "game": clean_name,
            "detail": str(exc)[:240],
        }

    wanted = _normalize_steam_title(clean_name)
    exact = {
        str(item.get("id")): item
        for item in items
        if isinstance(item, dict)
        and str(item.get("type") or "app").lower() == "app"
        and str(item.get("id") or "").isdigit()
        and _normalize_steam_title(str(item.get("name") or "")) == wanted
    }
    if len(exact) == 1:
        match = next(iter(exact.values()))
        return {"success": True, "appid": str(match["id"]), "game": str(match.get("name") or clean_name), "match": "exact_store_title"}
    if len(exact) > 1:
        return {
            "success": False,
            "error": "steam_title_ambiguous",
            "game": clean_name,
            "candidates": [{"name": str(item.get("name") or ""), "appid": str(item.get("id") or "")} for item in exact.values()],
        }

    suggestions = [
        {"name": str(item.get("name") or ""), "appid": str(item.get("id") or "")}
        for item in items[:5]
        if isinstance(item, dict) and str(item.get("id") or "").isdigit()
    ]
    return {
        "success": False,
        "error": "steam_exact_title_not_found",
        "game": clean_name,
        "candidates": suggestions,
        "message": "Tam oyun adı eşleşmedi; yanlış oyunu açmamak için Steam kurulumu başlatılmadı.",
    }


def _steam_store_search(name: str) -> list[dict[str, Any]]:
    query = urllib.parse.urlencode({"term": name, "l": "english", "cc": "us"})
    request = urllib.request.Request(
        f"https://store.steampowered.com/api/storesearch/?{query}",
        headers={"User-Agent": "JARWIS/1.0 Steam title lookup"},
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    items = payload.get("items", []) if isinstance(payload, dict) else []
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _normalize_steam_title(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or "").casefold())
    return "".join(char for char in normalized if char.isalnum())

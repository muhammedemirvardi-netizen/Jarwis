"""
JARWIS OMEGA desktop shell.
Tek sunucu yolu: arka plan thread (CMD/subprocess yok).
"""

import sys
import os
import re
import atexit
import math
import time
import threading
import urllib.request
import urllib.error
import urllib.parse
import socket
import json
import ctypes
from ctypes import wintypes

try:
    from version import APP_NAME, APP_VERSION
except Exception:
    APP_NAME = "JARWIS"
    APP_VERSION = "1.2"

# Ensure localhost never routes through a system proxy on cold PC boot
_existing_no_proxy = os.environ.get("NO_PROXY", "")
if "127.0.0.1" not in _existing_no_proxy:
    os.environ["NO_PROXY"] = (f"{_existing_no_proxy},127.0.0.1,localhost" if _existing_no_proxy else "127.0.0.1,localhost")
os.environ.setdefault("no_proxy", os.environ["NO_PROXY"])
_qt_flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
if "--proxy-bypass-list" not in _qt_flags:
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{_qt_flags} --proxy-bypass-list=127.0.0.1;localhost".strip()
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

SERVER_READY_TIMEOUT = 25
_server_thread = None
BIND_HOST = "0.0.0.0"
LINK_HOST = "127.0.0.1"
LINK_PORT = 8888
LOCAL_URL = f"http://{LINK_HOST}:{LINK_PORT}/"
HOTKEY_ID = 0x4A57
WM_HOTKEY = 0x0312
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_ALT = 0x0001
MOD_WIN = 0x0008
VK_J = 0x4A
ERROR_ALREADY_EXISTS = 183
SW_RESTORE = 9
SW_SHOW = 5
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_SHOWWINDOW = 0x0040
HWND_TOP = 0
_instance_mutex_handle = None
HOTKEY_ACTION_IDS = {
    "show_hide_app": 0x4A57,
    "open_chat": 0x4A58,
    "start_voice_input": 0x4A59,
    "open_control_center": 0x4A5A,
    "toggle_guardian": 0x4A5B,
    "quick_ram_clean": 0x4A5C,
    "open_clipboard": 0x4A5D,
    "quick_note": 0x4A5E,
}
HOTKEY_FALLBACKS = {
    "show_hide_app": ("Ctrl+Shift+J", "Ctrl+Alt+J", "Ctrl+Win+J", "Alt+Shift+J"),
    "open_clipboard": ("Ctrl+Shift+V", "Ctrl+Alt+V", "Ctrl+Win+V"),
    "quick_note": ("Ctrl+Shift+N", "Ctrl+Alt+N", "Ctrl+Win+N"),
}


def _single_instance_name():
    user = os.environ.get("USERNAME") or os.environ.get("USER") or "default"
    safe_user = "".join(ch if ch.isalnum() else "_" for ch in user)[:48]
    return f"Local\\JarwisOmega_{safe_user}"


def _bring_existing_window_to_front() -> bool:
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    current_pid = kernel32.GetCurrentProcessId()
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def enum_proc(hwnd, _lparam):
        try:
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == current_pid:
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)
            title = buffer.value or ""
            if "JARWIS OMEGA" in title or APP_NAME in title:
                found.append(hwnd)
        except Exception:
            return True
        return True

    user32.EnumWindows(enum_proc, 0)
    if not found:
        _debug_log("H9", "main.py:_bring_existing_window_to_front", "window_not_found", {})
        return False
    hwnd = found[0]
    try:
        # Hidden-to-tray PyQt windows are not visible, but EnumWindows can still find them.
        # Showing the HWND here makes a second EXE launch behave like "open JARWIS".
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.ShowWindow(hwnd, SW_SHOW)
        user32.SetWindowPos(hwnd, HWND_TOP, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        _debug_log("H9", "main.py:_bring_existing_window_to_front", "window_revealed", {"hwnd": int(hwnd)})
        return True
    except Exception as exc:
        _debug_log("H9", "main.py:_bring_existing_window_to_front", "reveal_failed", {"error": type(exc).__name__})
        return False


def _acquire_single_instance() -> bool:
    global _instance_mutex_handle
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.windll.kernel32
    _instance_mutex_handle = kernel32.CreateMutexW(None, False, _single_instance_name())
    if not _instance_mutex_handle:
        return True
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        _debug_log("H9", "main.py:_acquire_single_instance", "duplicate_instance", {})
        _bring_existing_window_to_front()
        return False
    return True


def _release_single_instance():
    global _instance_mutex_handle
    if sys.platform != "win32" or not _instance_mutex_handle:
        return
    try:
        ctypes.windll.kernel32.CloseHandle(_instance_mutex_handle)
    except Exception:
        pass
    _instance_mutex_handle = None


def _ensure_installed_autostart():
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    try:
        from jarwis_core import get_autostart_status, set_autostart

        command = f'"{sys.executable}"'
        status = get_autostart_status()
        if not status.get("enabled"):
            _debug_log("H9", "main.py:_ensure_installed_autostart", "disabled_respected", {})
            return
        if str(status.get("command") or "") != command:
            result = set_autostart(True, command)
            _debug_log("H9", "main.py:_ensure_installed_autostart", "updated", {"success": result.get("success")})
    except Exception as exc:
        _debug_log("H9", "main.py:_ensure_installed_autostart", "failed", {"error": type(exc).__name__})


def _log_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _app_data_dir():
    try:
        from jarwis_core import data_dir

        return str(data_dir())
    except Exception:
        path = os.path.join(_log_dir(), "data")
        os.makedirs(path, exist_ok=True)
        return path


def _resource_path(name):
    candidates = []
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
        candidates.extend([
            os.path.join(exe_dir, name),
            os.path.join(exe_dir, "_internal", name),
            os.path.join(getattr(sys, "_MEIPASS", exe_dir), name),
        ])
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates.extend([os.path.join(base_dir, name), os.path.join(base_dir, "_internal", name)])
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    return candidates[0] if candidates else name


def _debug_log(hypothesis_id, location, message, data=None, run_id="run1"):
    # #region agent log
    try:
        import json
        payload = {
            "sessionId": "2a695b",
            "hypothesisId": hypothesis_id,
            "location": location,
            "message": message,
            "data": data or {},
            "timestamp": int(time.time() * 1000),
            "runId": run_id,
        }
        line = json.dumps(payload, ensure_ascii=False) + "\n"
        for path in (
            os.path.join(_log_dir(), "debug-2a695b.log"),
            os.path.normpath(os.path.join(_log_dir(), "..", "..", "debug-2a695b.log")),
        ):
            try:
                with open(path, "a", encoding="utf-8") as f:
                    f.write(line)
                    break
            except OSError:
                continue
    except Exception:
        pass
    # #endregion


def _health_url(port=None):
    return f"http://{LINK_HOST}:{port or LINK_PORT}/api/health"


def _root_url(port=None):
    return f"http://{LINK_HOST}:{port or LINK_PORT}/"


def _jarwis_health_ok(port) -> bool:
    try:
        with _DIRECT_OPENER.open(_health_url(port), timeout=1.5) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8"))
            return bool(data.get("ok") and data.get("standalone"))
    except Exception:
        return False


def _port_open(port) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.5)
    try:
        return sock.connect_ex((LINK_HOST, port)) == 0
    finally:
        sock.close()


def choose_link_port():
    for port in (8888, 8889, 8890, 8891):
        if not _port_open(port):
            return port
        if _jarwis_health_ok(port):
            return port
    return 8888


def wait_for_server(timeout=SERVER_READY_TIMEOUT) -> bool:
    probe = _health_url()
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(probe, timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if resp.status == 200 and data.get("ok"):
                    _debug_log("H4", "main.py:wait_for_server", "ok", {})
                    return True
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as e:
            _debug_log("H3", "main.py:wait_for_server", "probe_fail", {"err": type(e).__name__})
            time.sleep(0.35)
    _debug_log("H4", "main.py:wait_for_server", "timeout", {"t": timeout})
    return False


def _run_server_thread():
    _debug_log("H1", "main.py:_run_server_thread", "enter", {"frozen": getattr(sys, "frozen", False)})
    try:
        from main_link import run_server
        run_server(host=BIND_HOST, port=LINK_PORT)
    except Exception as e:
        _debug_log("H2", "main.py:_run_server_thread", "crash", {"error": str(e)})
        with open(os.path.join(_log_dir(), "uvicorn_error.log"), "w", encoding="utf-8") as f:
            import traceback
            f.write(traceback.format_exc())


def start_server():
    """Local-Link — daemon thread; main_link import sadece thread içinde."""
    global _server_thread
    _debug_log("H1", "main.py:start_server", "called", {"frozen": getattr(sys, "frozen", False)})
    if _server_thread is not None and _server_thread.is_alive():
        _debug_log("H1", "main.py:start_server", "already_running", {})
        return
    _server_thread = threading.Thread(
        target=_run_server_thread,
        daemon=True,
        name="jarwis-link",
    )
    _server_thread.start()
    _debug_log("H1", "main.py:start_server", "thread_started", {"alive": _server_thread.is_alive()})


def stop_server():
    pass  # daemon thread; process exit stops uvicorn


def _load_hotkey_config():
    try:
        from settings_store import load_settings

        return (load_settings().get("hotkeys") or {})
    except Exception:
        return {"show_hide_app": "Ctrl+Shift+J"}


def _parse_hotkey_combo(combo):
    modifiers = 0
    key_code = 0
    for part in str(combo or "").split("+"):
        token = part.strip()
        lower = token.lower()
        if lower == "ctrl":
            modifiers |= MOD_CONTROL
        elif lower == "shift":
            modifiers |= MOD_SHIFT
        elif lower == "alt":
            modifiers |= MOD_ALT
        elif lower in {"meta", "win", "windows"}:
            modifiers |= MOD_WIN
        elif len(token) == 1:
            key_code = ord(token.upper())
        elif token.startswith("F") and token[1:].isdigit():
            number = int(token[1:])
            if 1 <= number <= 24:
                key_code = 0x70 + number - 1
    return modifiers, key_code


def start_global_hotkey(callback, action_callbacks=None):
    if sys.platform != "win32":
        return None

    def _loop():
        user32 = ctypes.windll.user32
        actions = action_callbacks or {"show_hide_app": callback}
        registered_ids = []
        attempted_combos: set[tuple[int, int]] = set()

        def register_action(action: str, combo: str) -> bool:
            hotkey_id = HOTKEY_ACTION_IDS.get(action)
            if not hotkey_id:
                return False
            candidates = []
            if combo:
                candidates.append(str(combo))
            candidates.extend(candidate for candidate in HOTKEY_FALLBACKS.get(action, ()) if candidate not in candidates)
            for candidate in candidates:
                modifiers, key_code = _parse_hotkey_combo(candidate)
                signature = (modifiers, key_code)
                if not key_code or signature in attempted_combos:
                    continue
                attempted_combos.add(signature)
                if user32.RegisterHotKey(None, hotkey_id, modifiers, key_code):
                    registered_ids.append(hotkey_id)
                    _debug_log(
                        "H7",
                        "main.py:start_global_hotkey",
                        "registered",
                        {"action": action, "hotkey": candidate, "fallback": candidate != combo},
                    )
                    return True
                _debug_log("H7", "main.py:start_global_hotkey", "register_failed", {"action": action, "hotkey": candidate})
            return False

        configured_hotkeys = _load_hotkey_config()
        for action, combo in configured_hotkeys.items():
            if action not in actions:
                continue
            register_action(action, str(combo or ""))

        if "show_hide_app" in actions and HOTKEY_ACTION_IDS["show_hide_app"] not in registered_ids:
            register_action("show_hide_app", str(configured_hotkeys.get("show_hide_app") or "Ctrl+Shift+J"))

        if not registered_ids:
            modifiers, key_code = _parse_hotkey_combo("Ctrl+Alt+J")
            if not user32.RegisterHotKey(None, HOTKEY_ID, modifiers, key_code):
                _debug_log("H7", "main.py:start_global_hotkey", "register_failed", {"hotkey": "Ctrl+Alt+J"})
                return
            registered_ids.append(HOTKEY_ID)
            _debug_log("H7", "main.py:start_global_hotkey", "registered", {"action": "show_hide_app", "hotkey": "Ctrl+Alt+J", "fallback": True})
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                if msg.message == WM_HOTKEY:
                    action = next((name for name, hid in HOTKEY_ACTION_IDS.items() if hid == msg.wParam), "show_hide_app")
                    handler = actions.get(action) or (callback if action == "show_hide_app" else None)
                    if handler:
                        handler()
        finally:
            for hotkey_id in registered_ids:
                user32.UnregisterHotKey(None, hotkey_id)

    thread = threading.Thread(target=_loop, daemon=True, name="jarwis-hotkey")
    thread.start()
    return thread


def start_wake_word_listener(callback):
    if sys.platform != "win32":
        return None

    wake_patterns = (
        re.compile(r"\b(?:jarvis|jarwis|jervis|cervis|carvis|cerwis)\b", re.IGNORECASE),
        re.compile(
            r"\b(?:chat\s*g\s*p\s*t|chatgpt|chat\s*c\s*p\s*t|chat\s*ci\s*pi\s*ti|chat\s*cipiti|chat\s*cepiti|"
            r"çet\s*g\s*p\s*t|cet\s*g\s*p\s*t|çet\s*c\s*p\s*t|cet\s*c\s*p\s*t|"
            r"çet\s*ci\s*pi\s*ti|cet\s*ci\s*pi\s*ti|çet\s*cipiti|cet\s*cipiti|"
            r"çet\s*cepiti|cet\s*cepiti|jet\s*g\s*p\s*t|jet\s*ci\s*pi\s*ti|jet\s*cipiti)\b",
            re.IGNORECASE,
        ),
    )

    def _extract_wake_phrase(text):
        for pattern in wake_patterns:
            match = pattern.search(text)
            if match:
                return text[match.end():].strip(" \t\r\n,.;:!?-")
        return None

    def _whisper_loop():
        try:
            import numpy as np
            import sounddevice as sd
            from faster_whisper import WhisperModel
        except Exception as exc:
            _debug_log("H8", "main.py:start_wake_word_listener", "whisper_unavailable", {"error": type(exc).__name__})
            return False

        try:
            model = WhisperModel("tiny", device="cpu", compute_type="int8")
            _debug_log("H8", "main.py:start_wake_word_listener", "whisper_listening", {"model": "tiny"})
        except Exception as exc:
            _debug_log("H8", "main.py:start_wake_word_listener", "whisper_load_failed", {"error": type(exc).__name__})
            return False

        sample_rate = 16000
        chunk_samples = int(sample_rate * 2.0)
        last_wake_at = 0.0
        awaiting_command_until = 0.0

        def _live_agent_owns_mic():
            """Yield the microphone completely whenever Gemini Live is active or connecting."""
            ml = sys.modules.get("main_link")
            if ml is None:
                return False
            agent = getattr(ml, "gemini_live_agent", None)
            if agent is None:
                return False
            try:
                st = agent.status()
                return bool(st.get("active")) or str(st.get("state") or "") in {"connecting", "reconnecting"}
            except Exception:
                return False

        while True:
            try:
                if _live_agent_owns_mic():
                    time.sleep(0.8)
                    continue
                audio = sd.rec(chunk_samples, samplerate=sample_rate, channels=1, dtype="float32")
                sd.wait()
                if _live_agent_owns_mic():
                    continue
                samples = audio.reshape(-1)
                rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
                if rms < 0.012:
                    continue
                segments, _ = model.transcribe(samples, language="tr", vad_filter=True, beam_size=1)
                text = " ".join(seg.text for seg in segments).strip().lower()
                if not text:
                    continue
                now = time.time()
                phrase = _extract_wake_phrase(text)
                if phrase is not None:
                    if now - last_wake_at < 1.5:
                        continue
                    last_wake_at = now
                    awaiting_command_until = now + 8.0 if not phrase else 0.0
                    callback(str(phrase or "").strip())
                    continue
                if awaiting_command_until and now <= awaiting_command_until:
                    awaiting_command_until = 0.0
                    callback(text.strip(" \t\r\n,.;:!?-"))
            except Exception as exc:
                _debug_log("H8", "main.py:start_wake_word_listener", "whisper_loop_err", {"error": type(exc).__name__})
                time.sleep(1.0)
        return True

    def _loop():
        if _whisper_loop():
            return
        try:
            import pythoncom
            import win32com.client
        except Exception as exc:
            _debug_log("H8", "main.py:start_wake_word_listener", "pywin32_missing", {"error": type(exc).__name__})
            return

        pythoncom.CoInitialize()
        try:
            class WakeEvents:
                last_wake_at = 0.0
                awaiting_command_until = 0.0

                @staticmethod
                def _wake(phrase=""):
                    callback(str(phrase or "").strip())

                @staticmethod
                def _extract_wake_phrase(text):
                    for pattern in wake_patterns:
                        match = pattern.search(text)
                        if match:
                            return text[match.end():].strip(" \t\r\n,.;:!?-")
                    return None

                def OnRecognition(self, StreamNumber, StreamPosition, RecognitionType, Result):
                    try:
                        text = str(Result.PhraseInfo.GetText() or "").lower()
                    except Exception:
                        text = ""
                    if not text:
                        return
                    now = time.time()
                    phrase = WakeEvents._extract_wake_phrase(text)
                    if phrase is not None:
                        if now - WakeEvents.last_wake_at < 1.5:
                            return
                        WakeEvents.last_wake_at = now
                        WakeEvents.awaiting_command_until = now + 8.0 if not phrase else 0.0
                        WakeEvents._wake(phrase)
                        return
                    if WakeEvents.awaiting_command_until and now <= WakeEvents.awaiting_command_until:
                        WakeEvents.awaiting_command_until = 0.0
                        WakeEvents._wake(text.strip(" \t\r\n,.;:!?-"))

            context = win32com.client.DispatchWithEvents("SAPI.SpSharedRecoContext", WakeEvents)
            grammar = context.CreateGrammar()
            grammar.DictationLoad()
            grammar.DictationSetState(1)
            _debug_log("H8", "main.py:start_wake_word_listener", "listening", {"wake_words": ["jarvis", "jarwis", "chatgpt"]})
            while True:
                pythoncom.PumpWaitingMessages()
                time.sleep(0.1)
        except Exception as exc:
            _debug_log("H8", "main.py:start_wake_word_listener", "failed", {"error": type(exc).__name__})
        finally:
            pythoncom.CoUninitialize()

    thread = threading.Thread(target=_loop, daemon=True, name="jarwis-wake-word")
    thread.start()
    return thread


atexit.register(stop_server)
atexit.register(_release_single_instance)


_QT_DLL_HANDLES = []


def _prepare_qt_dll_search():
    """Register the bundled Qt directory before loading PyQt6 extension modules."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    bundle_root = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    qt_bin = os.path.join(bundle_root, "PyQt6", "Qt6", "bin")
    if not os.path.isdir(qt_bin):
        _debug_log("H10", "main.py:_prepare_qt_dll_search", "qt_bin_missing", {"path": qt_bin})
        return
    try:
        _QT_DLL_HANDLES.append(os.add_dll_directory(qt_bin))
        _debug_log("H10", "main.py:_prepare_qt_dll_search", "qt_bin_registered", {"path": qt_bin})
    except OSError as exc:
        _debug_log("H10", "main.py:_prepare_qt_dll_search", "qt_bin_register_failed", {"error": str(exc)})


def _speak_welcome_greeting():
    if sys.platform != "win32":
        return

    def _run():
        try:
            import winsound
            from jarwis_voice import JarwisVoiceEngine

            wav_path = JarwisVoiceEngine().synthesize("Hoş geldiniz efendim")
            winsound.PlaySound(str(wav_path), winsound.SND_FILENAME)
        except Exception as exc:
            _debug_log("H11", "main.py:_speak_welcome_greeting", "failed", {"error": type(exc).__name__})

    threading.Thread(target=_run, daemon=True, name="jarwis-welcome-voice").start()


def _local_model_health_ok(port: int = 8080) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.5) as resp:
            return resp.status == 200
    except Exception:
        return False


def _start_local_model_and_schedule_ram_cleanup():
    """Auto-start Gemma 4 llama-server on boot and clean RAM 30s after it is ready."""
    if sys.platform != "win32":
        return

    def _worker():
        import gc
        import subprocess

        llama_dir = os.path.join(os.path.expanduser("~"), "Desktop", "llama-b12110-bin-win-cuda-13.4-x64")
        server_exe = os.path.join(llama_dir, "llama-server.exe")
        model_file = "gemma-4-26B-A4B-it-UD-IQ4_XS.gguf"
        mmproj_file = "mmproj-F16.gguf"
        model_path = os.path.join(llama_dir, model_file)
        mmproj_path = os.path.join(llama_dir, mmproj_file)
        port = 8080

        if not _port_open(port):
            if os.path.isfile(server_exe) and os.path.isfile(model_path):
                try:
                    startupinfo = subprocess.STARTUPINFO()
                    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    startupinfo.wShowWindow = 0
                    cmd = [
                        server_exe,
                        "-m",
                        model_file,
                    ]
                    if os.path.isfile(mmproj_path):
                        cmd.extend(["--mmproj", mmproj_file, "--no-mmproj-offload"])
                    cmd.extend([
                        "-ngl",
                        "99",
                        "-ncmoe",
                        "5",
                        "-fa",
                        "on",
                        "-ctk",
                        "q8_0",
                        "-ctv",
                        "q8_0",
                        "-c",
                        "16384",
                        "-np",
                        "1",
                        "--no-warmup",
                        "--media-path",
                        ".",
                        "--port",
                        str(port),
                    ])
                    subprocess.Popen(
                        cmd,
                        cwd=llama_dir,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=0x08000000,
                        startupinfo=startupinfo,
                    )
                    _debug_log("H12", "main.py:_start_local_model", "launched", {"model": model_file, "port": port})
                except Exception as exc:
                    _debug_log("H12", "main.py:_start_local_model", "launch_failed", {"error": str(exc)})
                    return
            else:
                _debug_log("H12", "main.py:_start_local_model", "missing_files", {"server": os.path.isfile(server_exe), "model": os.path.isfile(model_path)})
                return

        deadline = time.time() + 180
        ready = False
        while time.time() < deadline:
            if _local_model_health_ok(port):
                ready = True
                break
            time.sleep(2.0)

        if not ready:
            _debug_log("H12", "main.py:_start_local_model", "health_timeout", {"port": port})
            return

        _debug_log("H12", "main.py:_start_local_model", "model_ready_waiting_30s", {"port": port})
        time.sleep(30.0)
        try:
            gc.collect()
            from jarwis_core import RAMManager

            ram_mgr = RAMManager()
            ok = ram_mgr.clean_standby(exclude_names={"llama-server.exe"})
            _debug_log("H12", "main.py:post_model_ram_cleanup", "done", {"ok": ok, "detail": ram_mgr.last_result})
        except Exception as exc:
            _debug_log("H12", "main.py:post_model_ram_cleanup", "failed", {"error": str(exc)})

    threading.Thread(target=_worker, daemon=True, name="jarwis-local-model-boot").start()


def _clean_ram_on_startup():
    """Run an immediate non-blocking RAM cleanup as soon as Jarwis starts."""
    if sys.platform != "win32":
        return

    def _run():
        import gc

        try:
            gc.collect()
            from jarwis_core import RAMManager

            ram_mgr = RAMManager()
            ok = ram_mgr.clean_standby(exclude_names={"llama-server.exe"})
            _debug_log("H12", "main.py:startup_ram_cleanup", "done", {"ok": ok, "detail": ram_mgr.last_result})
        except Exception as exc:
            _debug_log("H12", "main.py:startup_ram_cleanup", "failed", {"error": str(exc)})

    threading.Thread(target=_run, daemon=True, name="jarwis-startup-ram-clean").start()


def main():
    global LINK_PORT, LOCAL_URL
    _debug_log("H4", "main.py:main", "entry", {"argv": sys.argv[:3]})
    if not _acquire_single_instance():
        return
    _clean_ram_on_startup()
    _ensure_installed_autostart()
    LINK_PORT = choose_link_port()
    LOCAL_URL = _root_url()
    _debug_log("H4", "main.py:main", "port_selected", {"port": LINK_PORT, "url": LOCAL_URL})
    if not _jarwis_health_ok(LINK_PORT):
        start_server()
    else:
        _debug_log("H4", "main.py:main", "using_existing_link", {"port": LINK_PORT})

    # Warm heavy imports in parallel while PyQt6 initializes
    def _preimport_live_deps():
        for mod in ("google.genai", "sounddevice", "screen_indexer"):
            try:
                __import__(mod)
            except Exception:
                pass

    threading.Thread(target=_preimport_live_deps, daemon=True, name="jarwis-preimport").start()

    _prepare_qt_dll_search()
    from PyQt6.QtWidgets import QApplication, QLabel, QMainWindow, QVBoxLayout, QWidget, QSystemTrayIcon, QMenu, QStyle
    from PyQt6.QtCore import (
        QEasingCurve,
        QEvent,
        QParallelAnimationGroup,
        QPoint,
        QPropertyAnimation,
        QRect,
        QRectF,
        QUrl,
        QTimer,
        Qt,
        pyqtSignal,
    )
    from PyQt6.QtGui import QAction, QBrush, QColor, QConicalGradient, QIcon, QMovie, QPainter, QPainterPath, QPen, QRadialGradient, QRegion
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings

    class MiniGlobe(QWidget):
        clicked = pyqtSignal()
        dismissed = pyqtSignal()

        def __init__(self):
            super().__init__(None)
            self.setWindowTitle(f"{APP_NAME} Mini Hologram")
            self._movie = None
            self._movie_label = None
            self.resize(156, 156)
            self.setMinimumSize(120, 120)
            self.setMaximumSize(280, 280)
            self.setWindowFlags(
                Qt.WindowType.Tool
                | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.NoDropShadowWindowHint
            )
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.setStyleSheet("background: transparent; border: none;")
            self.setMouseTracking(True)
            self._dragging = False
            self._animating = False
            self._press_global = QPoint()
            self._press_window_pos = QPoint()
            self._press_time = 0.0
            self._last_global = QPoint()
            self._last_time = 0.0
            self._drag_threshold = 12
            self._dismiss_velocity = 1250
            self._edge_dismiss_margin = 18
            self._animation_group = None
            self._state = "idle"
            self._angle = 0.0
            self._pulse = 0.0
            self._land_wraps = (-100.0, 0.0, 100.0)
            self._continents = (
                ((11, 29), (22, 20), (33, 27), (29, 39), (35, 50), (28, 59), (31, 73), (22, 85), (15, 69), (8, 54), (13, 42)),
                ((42, 25), (57, 23), (65, 33), (57, 44), (63, 57), (56, 77), (46, 85), (39, 67), (43, 52), (35, 43), (38, 32)),
                ((62, 28), (79, 20), (93, 31), (91, 45), (80, 51), (89, 62), (76, 68), (64, 57), (57, 42)),
                ((79, 74), (91, 72), (96, 82), (88, 89), (77, 85)),
            )

        def _setup_video_surface(self):
            if self._movie_label is not None:
                return
            gif_path = _resource_path("hologram_globe_mini.gif")
            if not os.path.exists(gif_path):
                return
            movie = QMovie(gif_path)
            if not movie.isValid():
                return
            movie.setCacheMode(QMovie.CacheMode.CacheAll)
            label = QLabel(self)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            label.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            label.setScaledContents(True)
            label.setStyleSheet("background: transparent; border: none;")
            label.setGeometry(self.rect())
            label.setMovie(movie)
            label.show()
            self._movie = movie
            self._movie_label = label

        def resizeEvent(self, event):
            super().resizeEvent(event)
            if self._movie_label is not None:
                self._movie_label.setGeometry(self.rect())
            self._apply_round_mask()

        def _apply_round_mask(self):
            size = min(max(self.width(), 1), max(self.height(), 1))
            x = max((self.width() - size) // 2, 0)
            y = max((self.height() - size) // 2, 0)
            self.setMask(QRegion(x, y, size, size, QRegion.RegionType.Ellipse))

        def _tick(self):
            speed = 2.8 if self._state == "thinking" else 1.4 if self._state == "active" else 0.9
            self._angle = (self._angle + speed) % 360
            self._pulse = (self._pulse + 0.045) % (math.pi * 2)
            self.update()

        def _state_color(self) -> QColor:
            if self._state == "active":
                return QColor(250, 204, 21)
            if self._state == "thinking":
                return QColor(251, 146, 60)
            return QColor(34, 211, 238)

        def _with_alpha(self, color: QColor, alpha: int) -> QColor:
            clone = QColor(color)
            clone.setAlpha(max(0, min(alpha, 255)))
            return clone

        def _draw_land_path(self, painter: QPainter, sphere: QRectF, points, drift: float):
            path = QPainterPath()
            for index, (nx, ny) in enumerate(points):
                x = sphere.left() + ((nx + drift) / 100.0) * sphere.width()
                y = sphere.top() + (ny / 100.0) * sphere.height()
                if index == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            path.closeSubpath()
            painter.drawPath(path)

        def _draw_rotating_land(self, painter: QPainter, sphere: QRectF, color: QColor):
            clip = QPainterPath()
            clip.addEllipse(sphere)
            painter.save()
            painter.setClipPath(clip)
            painter.setPen(Qt.PenStyle.NoPen)

            drift = -((self._angle * 0.28) % 100.0)
            painter.setBrush(self._with_alpha(QColor(14, 116, 144), 100))
            for continent in self._continents:
                for wrap in self._land_wraps:
                    self._draw_land_path(painter, sphere, continent, drift + wrap + 2.5)
            painter.setBrush(self._with_alpha(color, 132))
            for continent in self._continents:
                for wrap in self._land_wraps:
                    self._draw_land_path(painter, sphere, continent, drift + wrap)
            painter.restore()

        def _draw_globe_grid(self, painter: QPainter, sphere: QRectF, color: QColor):
            clip = QPainterPath()
            clip.addEllipse(sphere)
            painter.save()
            painter.setClipPath(clip)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(self._with_alpha(QColor(230, 253, 255), 94), 0.8))

            for offset in (-0.48, -0.24, 0.0, 0.24, 0.48):
                width = sphere.width() * (0.92 - abs(offset) * 0.28)
                height = sphere.height() * (0.11 + (1.0 - abs(offset)) * 0.16)
                x = sphere.center().x() - width / 2
                y = sphere.center().y() + sphere.height() * offset * 0.5 - height / 2
                painter.drawArc(QRectF(x, y, width, height), 0, 360 * 16)

            painter.setPen(QPen(self._with_alpha(color, 82), 0.75))
            for offset in (-0.48, -0.24, 0.24, 0.48):
                width = sphere.width() * (0.28 + abs(offset) * 0.26)
                x = sphere.center().x() + sphere.width() * offset * 0.42 - width / 2
                painter.drawArc(QRectF(x, sphere.top() + 6, width, sphere.height() - 12), 90 * 16, 180 * 16)
            painter.drawLine(int(sphere.center().x()), int(sphere.top() + 5), int(sphere.center().x()), int(sphere.bottom() - 5))
            painter.restore()

        def paintEvent(self, _event):
            if self._movie is not None and self._movie.isValid():
                return
            side = min(self.width(), self.height())
            pad = max(6, int(side * 0.04))
            cx = self.width() / 2
            cy = self.height() / 2
            color = self._state_color()

            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(Qt.PenStyle.NoPen)

            glow = QRadialGradient(cx, cy, side * 0.52)
            glow.setColorAt(0.0, self._with_alpha(color, 68))
            glow.setColorAt(0.55, self._with_alpha(color, 20))
            glow.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setBrush(glow)
            painter.drawEllipse(pad, pad, side - pad * 2, side - pad * 2)

            outer = QRectF(pad + 8, pad + 8, side - (pad + 8) * 2, side - (pad + 8) * 2)
            inner = outer.adjusted(15, 15, -15, -15)
            accent = QConicalGradient(cx, cy, -self._angle)
            accent.setColorAt(0.0, self._with_alpha(color, 18))
            accent.setColorAt(0.16, self._with_alpha(color, 175))
            accent.setColorAt(0.32, self._with_alpha(QColor(139, 92, 246), 70))
            accent.setColorAt(1.0, self._with_alpha(color, 18))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QBrush(accent), 1.25))
            painter.drawEllipse(outer)
            painter.setPen(QPen(self._with_alpha(QColor(139, 92, 246), 82), 0.95))
            painter.drawEllipse(inner)

            sphere_size = int(side * 0.66)
            sphere = QRectF(cx - sphere_size / 2, cy - sphere_size / 2, sphere_size, sphere_size)
            sphere_grad = QRadialGradient(cx - sphere_size * 0.16, cy - sphere_size * 0.18, sphere_size * 0.68)
            sphere_grad.setColorAt(0.0, QColor(235, 254, 255, 232))
            sphere_grad.setColorAt(0.24, self._with_alpha(color, 198))
            sphere_grad.setColorAt(0.62, QColor(8, 47, 73, 226))
            sphere_grad.setColorAt(1.0, QColor(2, 6, 23, 245))
            painter.setBrush(sphere_grad)
            painter.setPen(QPen(self._with_alpha(color, 185), 1.1))
            painter.drawEllipse(sphere)

            self._draw_rotating_land(painter, sphere, color)
            self._draw_globe_grid(painter, sphere, color)

            rim = QRadialGradient(cx, cy, sphere_size * 0.56)
            rim.setColorAt(0.62, QColor(0, 0, 0, 0))
            rim.setColorAt(0.86, self._with_alpha(color, 36))
            rim.setColorAt(1.0, self._with_alpha(QColor(2, 6, 23), 145))
            painter.setBrush(rim)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(sphere)

            highlight = QRadialGradient(cx - sphere_size * 0.22, cy - sphere_size * 0.22, sphere_size * 0.42)
            highlight.setColorAt(0.0, QColor(255, 255, 255, 72))
            highlight.setColorAt(0.58, QColor(255, 255, 255, 12))
            highlight.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.setBrush(highlight)
            painter.drawEllipse(sphere.adjusted(8, 8, -8, -8))

            painter.setPen(QPen(self._with_alpha(color, 150), 1.1))
            arc_rect = outer.adjusted(8, 8, -8, -8)
            painter.drawArc(arc_rect, int(self._angle * 16), 85 * 16)
            painter.drawArc(arc_rect, int((self._angle + 185) * 16), 55 * 16)

            dot_angle = math.radians(self._angle)
            dot_radius = outer.width() / 2
            dot_x = cx + math.cos(dot_angle) * dot_radius
            dot_y = cy + math.sin(dot_angle) * dot_radius
            dot_size = 5.6 + math.sin(self._pulse) * 0.9
            painter.setBrush(self._with_alpha(color, 225))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(int(dot_x - dot_size / 2), int(dot_y - dot_size / 2), int(dot_size), int(dot_size))

        def _stop_animation(self):
            group = self._animation_group
            self._animation_group = None
            if group is not None:
                try:
                    group.finished.disconnect()
                except Exception:
                    pass
                try:
                    group.stop()
                except Exception:
                    pass
                try:
                    group.deleteLater()
                except Exception:
                    pass
            self._animating = False
            self._dragging = False

        def _reset_to_bottom_left(self):
            screen = QApplication.primaryScreen()
            geo = screen.availableGeometry() if screen else self.frameGeometry()
            margin = 18
            self.resize(156, 156)
            self._apply_round_mask()
            self.move(geo.left() + margin, geo.bottom() - self.height() - margin)

        def force_hide(self):
            self._stop_animation()
            if self._movie is not None and self._movie.isValid():
                self._movie.stop()
            self.setWindowOpacity(1.0)
            self._reset_to_bottom_left()
            self.hide()

        def show_bottom_left(self):
            self._stop_animation()
            self._reset_to_bottom_left()
            self.setWindowOpacity(1.0)
            if self._movie_label is None:
                self._setup_video_surface()
            self.set_state("idle")
            self.show()
            self.raise_()
            if self._movie is not None and self._movie.isValid():
                self._movie.start()
                self._movie_label.raise_()

        def set_state(self, state):
            allowed = {"idle", "active", "thinking", "speaking"}
            safe = state if state in allowed else "idle"
            self._state = safe
            if self._movie is not None and self._movie.isValid():
                speed = 128 if safe == "thinking" else 112 if safe in {"active", "speaking"} else 100
                self._movie.setSpeed(speed)
            self.update()

        def activate(self):
            self._play_activate_animation()

        def hideEvent(self, event):
            if self._movie is not None and self._movie.isValid():
                self._movie.stop()
            super().hideEvent(event)

        def showEvent(self, event):
            if self._movie is not None and self._movie.isValid():
                self._movie.start()
            super().showEvent(event)

        def mousePressEvent(self, event):
            if self._animating:
                event.accept()
                return
            if event.button() == Qt.MouseButton.RightButton:
                self._play_dismiss_animation(QPoint(1, 0))
                event.accept()
                return
            if event.button() != Qt.MouseButton.LeftButton:
                event.ignore()
                return
            self._dragging = False
            self._press_global = event.globalPosition().toPoint()
            self._press_window_pos = self.pos()
            self._press_time = time.monotonic()
            self._last_global = self._press_global
            self._last_time = self._press_time
            event.accept()

        def mouseMoveEvent(self, event):
            if self._animating or not (event.buttons() & Qt.MouseButton.LeftButton):
                event.ignore()
                return
            now = time.monotonic()
            current = event.globalPosition().toPoint()
            delta = current - self._press_global
            if not self._dragging and delta.manhattanLength() >= self._drag_threshold:
                self._dragging = True
            if self._dragging:
                self.move(self._press_window_pos + delta)
                self._last_global = current
                self._last_time = now
            event.accept()

        def mouseReleaseEvent(self, event):
            if self._animating or event.button() != Qt.MouseButton.LeftButton:
                event.ignore()
                return
            current = event.globalPosition().toPoint()
            elapsed = max(time.monotonic() - self._press_time, 0.001)
            total_delta = current - self._press_global
            velocity = total_delta.manhattanLength() / elapsed
            if self._dragging:
                if velocity >= self._dismiss_velocity or self._is_near_screen_edge():
                    direction = total_delta if total_delta.manhattanLength() else self._nearest_edge_vector()
                    self._play_dismiss_animation(direction)
                else:
                    self._snap_inside_screen()
                event.accept()
                return
            self._play_activate_animation()
            event.accept()

        def _is_near_screen_edge(self):
            screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
            if not screen:
                return False
            geo = screen.availableGeometry()
            frame = self.frameGeometry()
            return (
                frame.left() <= geo.left() + self._edge_dismiss_margin
                or frame.right() >= geo.right() - self._edge_dismiss_margin
                or frame.top() <= geo.top() + self._edge_dismiss_margin
                or frame.bottom() >= geo.bottom() - self._edge_dismiss_margin
            )

        def _nearest_edge_vector(self):
            screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
            if not screen:
                return QPoint(1, 0)
            geo = screen.availableGeometry()
            center = self.frameGeometry().center()
            distances = [
                (abs(center.x() - geo.left()), QPoint(-1, 0)),
                (abs(center.x() - geo.right()), QPoint(1, 0)),
                (abs(center.y() - geo.top()), QPoint(0, -1)),
                (abs(center.y() - geo.bottom()), QPoint(0, 1)),
            ]
            return min(distances, key=lambda item: item[0])[1]

        def _snap_inside_screen(self):
            screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
            if not screen:
                return
            geo = screen.availableGeometry()
            margin = 10
            x = min(max(self.x(), geo.left() + margin), geo.right() - self.width() - margin)
            y = min(max(self.y(), geo.top() + margin), geo.bottom() - self.height() - margin)
            self.move(x, y)

        def _expand_rect(self, amount):
            rect = self.geometry()
            return QRect(
                rect.x() - amount,
                rect.y() - amount,
                rect.width() + amount * 2,
                rect.height() + amount * 2,
            )

        def _play_activate_animation(self):
            if self._animating:
                return
            self._animating = True
            group = QParallelAnimationGroup(self)
            grow = QPropertyAnimation(self, b"geometry", group)
            grow.setDuration(260)
            grow.setStartValue(self.geometry())
            grow.setEndValue(self._expand_rect(54))
            grow.setEasingCurve(QEasingCurve.Type.OutCubic)
            fade = QPropertyAnimation(self, b"windowOpacity", group)
            fade.setDuration(260)
            fade.setStartValue(1.0)
            fade.setEndValue(0.0)
            fade.setEasingCurve(QEasingCurve.Type.OutCubic)
            group.addAnimation(grow)
            group.addAnimation(fade)

            def finish():
                self.force_hide()
                self.clicked.emit()

            group.finished.connect(finish)
            self._animation_group = group
            group.start()

        def _play_dismiss_animation(self, direction):
            if self._animating:
                return
            self._animating = True
            dx = direction.x()
            dy = direction.y()
            if abs(dx) + abs(dy) == 0:
                dx = 1
            scale = 230 / max(abs(dx), abs(dy), 1)
            end_rect = self.geometry().translated(int(dx * scale), int(dy * scale))
            group = QParallelAnimationGroup(self)
            fly = QPropertyAnimation(self, b"geometry", group)
            fly.setDuration(260)
            fly.setStartValue(self.geometry())
            fly.setEndValue(end_rect)
            fly.setEasingCurve(QEasingCurve.Type.InCubic)
            fade = QPropertyAnimation(self, b"windowOpacity", group)
            fade.setDuration(240)
            fade.setStartValue(1.0)
            fade.setEndValue(0.0)
            fade.setEasingCurve(QEasingCurve.Type.InCubic)
            group.addAnimation(fly)
            group.addAnimation(fade)

            def finish():
                self._animating = False
                self.hide()
                self.setWindowOpacity(1.0)
                self.dismissed.emit()

            group.finished.connect(finish)
            self._animation_group = group
            group.start()

    class JarwisWebPage(QWebEnginePage):
        shell_event = pyqtSignal(str, dict)

        def acceptNavigationRequest(self, url, nav_type, is_main_frame):
            if url.scheme() != "jarwis-shell":
                return super().acceptNavigationRequest(url, nav_type, is_main_frame)
            action = (url.host() or url.path().strip("/")).strip()
            payload: dict[str, object] = {}
            try:
                query = urllib.parse.parse_qs(url.query())
                raw = (query.get("payload") or ["{}"])[0]
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    payload = parsed
            except Exception:
                payload = {}
            self.shell_event.emit(action, payload)
            return False

    class JarwisApp(QMainWindow):
        reveal_requested = pyqtSignal()
        wake_phrase_requested = pyqtSignal(str)
        clipboard_requested = pyqtSignal()
        scratch_requested = pyqtSignal()

        def __init__(self):
            super().__init__()
            self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
            self.setWindowIcon(QIcon(_resource_path("jarwis_logo.ico")))
            self.resize(1280, 800)
            self.setStyleSheet("background-color: #020617;")
            self._allow_quit = False
            self._tray_notice_shown = False
            self.mini_globe = MiniGlobe()
            self.mini_globe.clicked.connect(self.reveal)
            self.reveal_requested.connect(self.reveal)
            self.wake_phrase_requested.connect(self.handle_wake_phrase)
            self.clipboard_requested.connect(self.open_clipboard_panel)
            self.scratch_requested.connect(self.open_scratchpad)

            central = QWidget()
            self.setCentralWidget(central)
            layout = QVBoxLayout(central)
            layout.setContentsMargins(0, 0, 0, 0)

            profile = QWebEngineProfile.defaultProfile()
            profile_dir = os.path.join(_app_data_dir(), "web_profile")
            cache_dir = os.path.join(_app_data_dir(), "web_cache")
            os.makedirs(profile_dir, exist_ok=True)
            os.makedirs(cache_dir, exist_ok=True)
            try:
                profile.setPersistentStoragePath(profile_dir)
                profile.setCachePath(cache_dir)
                profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
            except Exception:
                pass
            settings = profile.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
            settings.setAttribute(
                QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True,
            )

            self.browser = QWebEngineView()
            self.web_page = JarwisWebPage(profile, self.browser)
            self.web_page.shell_event.connect(self.handle_shell_event)
            self.browser.setPage(self.web_page)
            self.browser.page().featurePermissionRequested.connect(self.handle_feature_permission)
            layout.addWidget(self.browser)
            self._load_retries = 0
            self._ui_loaded = False
            self.browser.loadFinished.connect(self._on_load_finished)
            if _jarwis_health_ok(LINK_PORT):
                self.browser.setUrl(QUrl(LOCAL_URL))
            else:
                self.browser.setHtml(
                    """<!doctype html><html><head><meta charset="utf-8"><style>
                    body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
                    background:#070b14;color:#8ee8ff;font-family:'Segoe UI',sans-serif;text-align:center;}
                    .ring{width:54px;height:54px;margin:0 auto 18px;border:3px solid rgba(142,232,255,.18);
                    border-top-color:#38d6ff;border-radius:50%;animation:s .9s linear infinite;}
                    @keyframes s{to{transform:rotate(360deg)}}
                    small{display:block;margin-top:8px;color:#6c879f;font-size:12px;}
                    </style></head><body><div><div class="ring"></div>
                    <div style="font-size:18px;letter-spacing:2px;">JARWIS BAŞLATILIYOR</div>
                    <small>Yerel sunucu hazırlanıyor...</small></div></body></html>"""
                )
            self._setup_tray()

        def _on_load_finished(self, ok: bool):
            current = self.browser.url().toString()
            if ok and current.startswith("http"):
                self._ui_loaded = True
                self._load_retries = 0
                return
            if not self._ui_loaded and not ok and current.startswith("http") and self._load_retries < 8:
                self._load_retries += 1
                QTimer.singleShot(1500, lambda: self.browser.setUrl(QUrl(LOCAL_URL)))

        def handle_feature_permission(self, security_origin, feature):
            audio_features = {
                QWebEnginePage.Feature.MediaAudioCapture,
                QWebEnginePage.Feature.MediaAudioVideoCapture,
            }
            if feature in audio_features:
                self.browser.page().setFeaturePermission(
                    security_origin,
                    feature,
                    QWebEnginePage.PermissionPolicy.PermissionGrantedByUser,
                )

        def _setup_tray(self):
            self.tray = None
            if not QSystemTrayIcon.isSystemTrayAvailable():
                return
            icon = QIcon(_resource_path("jarwis_logo.ico"))
            if icon.isNull():
                icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
            menu = QMenu(self)
            show_action = QAction("JARWIS'i Göster", self)
            quit_action = QAction("Çıkış", self)
            show_action.triggered.connect(self.reveal)
            quit_action.triggered.connect(self.quit_from_tray)
            menu.addAction(show_action)
            menu.addSeparator()
            menu.addAction(quit_action)
            self.tray = QSystemTrayIcon(icon, self)
            self.tray.setToolTip(f"{APP_NAME} v{APP_VERSION} - Ctrl+Shift+J")
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(lambda reason: self.reveal() if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None)
            self.tray.show()

        def reveal(self):
            self._restoring = True
            self.mini_globe.force_hide()
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
            self.showNormal()
            self.raise_()
            self.activateWindow()
            QTimer.singleShot(250, lambda: setattr(self, "_restoring", False))

        def enter_background(self):
            if self._allow_quit:
                return
            self.hide()
            self.mini_globe.show_bottom_left()

        def reveal_from_wake(self):
            self.mini_globe.set_state("active")
            if self.mini_globe.isVisible():
                self.mini_globe.activate()
                return
            self.reveal()

        def handle_shell_event(self, action, payload):
            if action == "wake":
                self.mini_globe.set_state("active")
                return
            if action == "stage":
                self.mini_globe.set_state(str((payload or {}).get("state") or "idle"))

        def handle_wake_phrase(self, phrase):
            self.mini_globe.set_state("active")
            payload = json.dumps(str(phrase or ""))
            script = f"window.jarwisHandleWakePhrase && window.jarwisHandleWakePhrase({payload});"
            QTimer.singleShot(200, lambda: self.browser.page().runJavaScript(script))

        def open_clipboard_panel(self):
            self.reveal()
            QTimer.singleShot(250, lambda: self.browser.page().runJavaScript("window.openClipboardPanel && window.openClipboardPanel();"))

        def open_scratchpad(self):
            self.reveal()
            QTimer.singleShot(250, lambda: self.browser.page().runJavaScript("window.openScratchPad && window.openScratchPad();"))

        def quit_from_tray(self):
            self._allow_quit = True
            self.mini_globe.force_hide()
            QApplication.quit()

        def changeEvent(self, event):
            if event.type() == QEvent.Type.WindowStateChange and self.isMinimized() and not getattr(self, "_restoring", False):
                QTimer.singleShot(0, self.enter_background)
            super().changeEvent(event)

        def closeEvent(self, event):
            if self._allow_quit or not getattr(self, "tray", None):
                self.mini_globe.force_hide()
                event.accept()
                return
            event.ignore()
            self.enter_background()
            if not self._tray_notice_shown and self.tray:
                self._tray_notice_shown = True
                self.tray.showMessage(
                    APP_NAME,
                    "JARWIS arka planda çalışıyor. Ctrl+Shift+J ile geri çağırabilirsin.",
                    QSystemTrayIcon.MessageIcon.Information,
                    3500,
                )

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setQuitOnLastWindowClosed(False)

    window = JarwisApp()
    window.show()
    try:
        from skydive_overlay import install_skydive_overlay

        install_skydive_overlay()
    except Exception as exc:
        _debug_log("SKYDIVE", "main.py:install_skydive_overlay", "failed", {"error": str(exc)})
    _speak_welcome_greeting()
    start_global_hotkey(
        window.reveal_requested.emit,
        {
            "show_hide_app": window.reveal_requested.emit,
            "open_clipboard": window.clipboard_requested.emit,
            "quick_note": window.scratch_requested.emit,
        },
    )
    start_wake_word_listener(window.wake_phrase_requested.emit)

    def _poll_backend_ready(attempts_left: int = 180):
        if getattr(window, "_ui_loaded", False):
            return
        if _jarwis_health_ok(LINK_PORT):
            window.browser.setUrl(QUrl(LOCAL_URL))
            return
        if attempts_left > 0:
            QTimer.singleShot(400, lambda: _poll_backend_ready(attempts_left - 1))

    if not getattr(window, "_ui_loaded", False):
        QTimer.singleShot(400, lambda: _poll_backend_ready(180))

    sys.exit(app.exec())


# PyInstaller: main_link paketlensin (thread içi import için)
if False:  # noqa: E701
    import main_link  # type: ignore

if __name__ == "__main__":
    main()

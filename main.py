"""
JARWIS OMEGA desktop shell.
Tek sunucu yolu: arka plan thread (CMD/subprocess yok).
"""

import sys
import os
import atexit
import time
import threading
import urllib.request
import urllib.error
import socket
import json
import ctypes
from ctypes import wintypes

try:
    from version import APP_NAME, APP_VERSION
except Exception:
    APP_NAME = "JARWIS OMEGA"
    APP_VERSION = "7.0"

SERVER_READY_TIMEOUT = 25
_server_thread = None
LINK_HOST = "127.0.0.1"
LINK_PORT = 8888
LOCAL_URL = f"http://{LINK_HOST}:{LINK_PORT}/"
HOTKEY_ID = 0x4A57
WM_HOTKEY = 0x0312
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
VK_J = 0x4A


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
        with urllib.request.urlopen(_health_url(port), timeout=1.5) as resp:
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
        if _jarwis_health_ok(port):
            return port
        if not _port_open(port):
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
        run_server(host=LINK_HOST, port=LINK_PORT)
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


def start_global_hotkey(callback):
    if sys.platform != "win32":
        return None

    def _loop():
        user32 = ctypes.windll.user32
        registered = user32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_SHIFT, VK_J)
        if not registered:
            _debug_log("H7", "main.py:start_global_hotkey", "register_failed", {})
            return
        _debug_log("H7", "main.py:start_global_hotkey", "registered", {"hotkey": "Ctrl+Shift+J"})
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    callback()
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)

    thread = threading.Thread(target=_loop, daemon=True, name="jarwis-hotkey")
    thread.start()
    return thread


def start_wake_word_listener(callback):
    if sys.platform != "win32":
        return None

    def _loop():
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
                    lowered = text.lower()
                    for word in ("jarvis", "jarwis", "carvis", "cervis"):
                        idx = lowered.find(word)
                        if idx >= 0:
                            return text[idx + len(word):].strip(" \t\r\n,.;:!?-")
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
            _debug_log("H8", "main.py:start_wake_word_listener", "listening", {"wake_words": ["jarvis", "jarwis"]})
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


def main():
    global LINK_PORT, LOCAL_URL
    _debug_log("H4", "main.py:main", "entry", {"argv": sys.argv[:3]})
    LINK_PORT = choose_link_port()
    LOCAL_URL = _root_url()
    _debug_log("H4", "main.py:main", "port_selected", {"port": LINK_PORT, "url": LOCAL_URL})
    if not _jarwis_health_ok(LINK_PORT):
        start_server()
    else:
        _debug_log("H4", "main.py:main", "using_existing_link", {"port": LINK_PORT})
    time.sleep(0.5)
    ready = wait_for_server()
    _debug_log("H4", "main.py:main", "after_wait", {"ready": ready, "thread_alive": _server_thread.is_alive() if _server_thread else False})

    if not ready:
        err_log = os.path.join(_log_dir(), "uvicorn_error.log")
        print(f"[JARWIS] Local-Link hazır değil. Log: {err_log}")

    from PyQt6.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget, QSystemTrayIcon, QMenu, QStyle
    from PyQt6.QtCore import QUrl, QTimer, pyqtSignal
    from PyQt6.QtGui import QAction
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings

    class JarwisApp(QMainWindow):
        reveal_requested = pyqtSignal()
        wake_phrase_requested = pyqtSignal(str)

        def __init__(self):
            super().__init__()
            self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
            self.resize(1280, 800)
            self.setStyleSheet("background-color: #020617;")
            self._allow_quit = False
            self._tray_notice_shown = False
            self.reveal_requested.connect(self.reveal)
            self.wake_phrase_requested.connect(self.handle_wake_phrase)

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
            self.browser.page().featurePermissionRequested.connect(self.handle_feature_permission)
            layout.addWidget(self.browser)
            self.browser.setUrl(QUrl(LOCAL_URL))
            self._setup_tray()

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
            if self.isMinimized():
                self.showNormal()
            else:
                self.show()
            self.raise_()
            self.activateWindow()

        def handle_wake_phrase(self, phrase):
            self.reveal()
            payload = json.dumps(str(phrase or ""))
            script = f"window.jarwisHandleWakePhrase && window.jarwisHandleWakePhrase({payload});"
            QTimer.singleShot(250, lambda: self.browser.page().runJavaScript(script))

        def quit_from_tray(self):
            self._allow_quit = True
            QApplication.quit()

        def closeEvent(self, event):
            if self._allow_quit or not getattr(self, "tray", None):
                event.accept()
                return
            event.ignore()
            self.hide()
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
    start_global_hotkey(window.reveal_requested.emit)
    start_wake_word_listener(window.wake_phrase_requested.emit)

    if not wait_for_server(timeout=5):
        QTimer.singleShot(2000, lambda: window.browser.setUrl(QUrl(LOCAL_URL)))

    sys.exit(app.exec())


# PyInstaller: main_link paketlensin (thread içi import için)
if False:  # noqa: E701
    import main_link  # type: ignore

if __name__ == "__main__":
    main()

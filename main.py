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


def _log_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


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

    from PyQt6.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget
    from PyQt6.QtCore import QUrl, QTimer
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings

    class JarwisApp(QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
            self.resize(1280, 800)
            self.setStyleSheet("background-color: #020617;")

            central = QWidget()
            self.setCentralWidget(central)
            layout = QVBoxLayout(central)
            layout.setContentsMargins(0, 0, 0, 0)

            profile = QWebEngineProfile.defaultProfile()
            settings = profile.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
            settings.setAttribute(
                QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True,
            )

            self.browser = QWebEngineView()
            layout.addWidget(self.browser)
            self.browser.setUrl(QUrl(LOCAL_URL))

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)

    window = JarwisApp()
    window.show()

    if not wait_for_server(timeout=5):
        QTimer.singleShot(2000, lambda: window.browser.setUrl(QUrl(LOCAL_URL)))

    sys.exit(app.exec())


# PyInstaller: main_link paketlensin (thread içi import için)
if False:  # noqa: E701
    import main_link  # type: ignore

if __name__ == "__main__":
    main()

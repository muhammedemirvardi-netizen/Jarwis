# DEPRECATED: Ana uygulama main.py (Web HUD). Bu dosya paketlenmez.

import os
import json
import threading
from datetime import datetime

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton,
    QLabel, QFrame, QScrollArea, QSizePolicy, QListWidget, QComboBox, QDialog, QFormLayout, QDialogButtonBox, QTextEdit
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QSize
from PyQt6.QtGui import QColor, QFont, QCursor, QPainter, QRadialGradient

from api_engine import APIEngine
from system_ops import SystemOps

# ─── Theme Colors ────────────────────────────────────────────────────────────
class Theme:
    BG_VOID = "#020617"
    BG_CARD = "#0f172a"
    BG_TERTIARY = "#1e293b"
    BORDER = "#1e293b"
    ACCENT_CYAN = "#06b6d4"
    ACCENT_VIOLET = "#8b5cf6"
    ACCENT_AMBER = "#f59e0b"
    ACCENT_EMERALD = "#10b981"
    ACCENT_ROSE = "#f43f5e"
    TEXT_PRIMARY = "#f8fafc"
    TEXT_MUTED = "#64748b"

# ─── Settings Dialog ─────────────────────────────────────────────────────────
class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("API Ayarları")
        self.setFixedSize(400, 300)
        self.setStyleSheet(f"background-color: {Theme.BG_CARD}; color: {Theme.TEXT_PRIMARY};")
        
        layout = QFormLayout(self)
        
        self.provider_combo = QComboBox()
        self.provider_combo.addItems(["gemini", "openai", "anthropic"])
        
        self.model_combo = QComboBox()
        self.model_combo.addItems(["gemini-3.1-pro", "gemini-3.0-flash", "gemini-2.0-flash", "gemini-1.5-pro", "gemini-1.5-flash", "gpt-4o", "claude-3-5-sonnet-20241022"])
        
        self.api_key_input = QLineEdit()
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        
        layout.addRow("Sağlayıcı:", self.provider_combo)
        layout.addRow("Model:", self.model_combo)
        layout.addRow("API Anahtarı:", self.api_key_input)
        
        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addRow(button_box)
        
    def get_data(self):
        return {
            "provider": self.provider_combo.currentText(),
            "model": self.model_combo.currentText(),
            "api_key": self.api_key_input.text()
        }

# ─── Main Window ─────────────────────────────────────────────────────────────
class JarwisWindow(QWidget):
    token_signal = pyqtSignal(str)
    done_signal = pyqtSignal(str)
    error_signal = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("JARWIS OMEGA v7.0 - Native")
        self.resize(1100, 800)
        self.setStyleSheet(f"background-color: {Theme.BG_VOID}; color: {Theme.TEXT_PRIMARY}; font-family: 'Segoe UI', Arial;")
        
        self.api = APIEngine()
        self.sys_ops = SystemOps()
        self.history = []
        self._current_bubble = None
        
        self.api.system_prompt = (
            "Sen JARWIS'sin - OMEGA v7.0. Kullanıcının yerel masaüstü asistanısın.\n"
            "Kullanıcıya 'Kanka' diye hitap et. Zeki ve koruyucusundur.\n"
            "Gerektiğinde sistem aksiyonları için yanıtının sonuna şu formatta JSON ekle:\n"
            "```json\n"
            '{"jarwis_command": {"module": "ram|temp|network|firewall", "action": "force_clean|clean_all|...", "params": {}}}\n'
            "```"
        )

        self._setup_ui()
        self._setup_signals()
        
        # Telemetry timer
        self.tel_timer = QTimer()
        self.tel_timer.timeout.connect(self._update_telemetry)
        self.tel_timer.start(5000)
        self._update_telemetry()
        
        self._add_ai_message("Sistem devrede kanka. API ayarlarını yapılandırmayı unutma (Sağ üst ⚙️). Ne yapmamı istersin?")

    def _setup_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        
        # Sidebar
        sidebar = QFrame()
        sidebar.setFixedWidth(240)
        sidebar.setStyleSheet(f"background-color: {Theme.BG_CARD}; border-right: 1px solid {Theme.BORDER};")
        sb_layout = QVBoxLayout(sidebar)
        
        title = QLabel("🤖 JARWIS\nOMEGA v7.0")
        title.setStyleSheet(f"color: {Theme.ACCENT_CYAN}; font-size: 18px; font-weight: bold; padding: 10px;")
        sb_layout.addWidget(title)
        
        self.lbl_telemetry = QLabel("Sistem Verisi Yükleniyor...")
        self.lbl_telemetry.setStyleSheet("font-size: 12px; color: #94a3b8;")
        sb_layout.addWidget(self.lbl_telemetry)
        
        sb_layout.addStretch()
        
        btn_settings = QPushButton("⚙️ API Ayarları")
        btn_settings.setStyleSheet(f"background-color: {Theme.BG_TERTIARY}; padding: 10px; border-radius: 5px;")
        btn_settings.clicked.connect(self._open_settings)
        sb_layout.addWidget(btn_settings)
        
        main_layout.addWidget(sidebar)
        
        # Chat Area
        chat_frame = QFrame()
        chat_layout = QVBoxLayout(chat_frame)
        
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        
        self.chat_container = QWidget()
        self.chat_container.setStyleSheet("background: transparent;")
        self.chat_layout = QVBoxLayout(self.chat_container)
        self.chat_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll_area.setWidget(self.chat_container)
        
        chat_layout.addWidget(self.scroll_area)
        
        # Input Area
        input_layout = QHBoxLayout()
        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("Mesajını yaz kanka...")
        self.input_field.setStyleSheet(f"background-color: {Theme.BG_TERTIARY}; padding: 12px; border-radius: 20px; border: 1px solid {Theme.BORDER}; font-size: 14px;")
        self.input_field.returnPressed.connect(self._send_message)
        
        self.btn_send = QPushButton("➤")
        self.btn_send.setFixedSize(45, 45)
        self.btn_send.setStyleSheet(f"background-color: {Theme.ACCENT_CYAN}; color: {Theme.BG_VOID}; border-radius: 22px; font-size: 18px; font-weight: bold;")
        self.btn_send.clicked.connect(self._send_message)
        
        input_layout.addWidget(self.input_field)
        input_layout.addWidget(self.btn_send)
        
        chat_layout.addLayout(input_layout)
        main_layout.addWidget(chat_frame)

    def _setup_signals(self):
        self.token_signal.connect(self._on_token)
        self.done_signal.connect(self._on_done)
        self.error_signal.connect(self._on_error)

    def _update_telemetry(self):
        tel = self.sys_ops.get_telemetry()
        if "error" in tel:
            self.lbl_telemetry.setText(f"Hata: {tel['error']}")
        else:
            text = (
                f"RAM: {tel.get('ram_percent', 0)}%\n"
                f"Boş Disk: {tel.get('disk_free_gb', 0)} GB\n"
                f"Temp: {tel.get('temp_mb', 0)} MB\n"
                f"Ağ Bağlantısı: {tel.get('active_conns', 0)}\n"
                f"Engelli IP: {tel.get('blocked_ips', 0)}"
            )
            self.lbl_telemetry.setText(text)

    def _open_settings(self):
        dlg = SettingsDialog(self)
        if dlg.exec():
            data = dlg.get_data()
            self.api.provider = data["provider"]
            self.api.model = data["model"]
            self.api.api_key = data["api_key"]
            self._add_ai_message(f"✅ Ayarlar güncellendi: {self.api.provider} - {self.api.model}")

    def _add_user_message(self, text):
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(f"background-color: {Theme.BG_TERTIARY}; padding: 12px 16px; border-radius: 14px; border-top-right-radius: 4px; margin: 5px;")
        
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(lbl)
        self.chat_layout.addLayout(row)
        self._scroll_bottom()

    def _add_ai_message(self, text=""):
        self._current_bubble = QLabel(text)
        self._current_bubble.setWordWrap(True)
        self._current_bubble.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._current_bubble.setStyleSheet(f"background-color: rgba(6,182,212,0.1); border: 1px solid rgba(6,182,212,0.2); padding: 12px 16px; border-radius: 14px; border-top-left-radius: 4px; margin: 5px;")
        
        row = QHBoxLayout()
        row.addWidget(self._current_bubble)
        row.addStretch()
        self.chat_layout.addLayout(row)
        self._scroll_bottom()

    def _scroll_bottom(self):
        QTimer.singleShot(100, lambda: self.scroll_area.verticalScrollBar().setValue(
            self.scroll_area.verticalScrollBar().maximum()))

    def _send_message(self):
        text = self.input_field.text().strip()
        if not text:
            return
        
        if not self.api.api_key:
            self._add_ai_message("⚠️ Lütfen sağ üstten API ayarlarını yap kanka.")
            return

        self.input_field.clear()
        self._add_user_message(text)
        self.history.append({"role": "user", "content": text})
        
        self.btn_send.setEnabled(False)
        self._add_ai_message("")
        
        # Inject telemetry implicitly
        tel = self.sys_ops.get_telemetry()
        self.api.system_prompt += f"\n[SYSTEM_TELEMETRY: {json.dumps(tel)}]"
        
        self.api.generate_stream(
            self.history,
            on_token=lambda t: self.token_signal.emit(t),
            on_done=lambda full: self.done_signal.emit(full),
            on_error=lambda err: self.error_signal.emit(err)
        )

    def _on_token(self, token):
        if self._current_bubble:
            current = self._current_bubble.text()
            self._current_bubble.setText(current + token)
            self._scroll_bottom()

    def _on_done(self, full_text):
        self.history.append({"role": "assistant", "content": full_text})
        self.btn_send.setEnabled(True)
        self.api.system_prompt = self.api.system_prompt.split("\n[SYSTEM_TELEMETRY:")[0] # Clean telemetry for next run
        
        # Check for commands
        cmd = self._extract_command(full_text)
        if cmd:
            res = self.sys_ops.execute(cmd)
            self._add_ai_message(f"⚙️ Sistem: {res}")
            
    def _on_error(self, err):
        self.btn_send.setEnabled(True)
        if self._current_bubble:
            self._current_bubble.setText(f"❌ Hata: {err}")
            
    def _extract_command(self, text):
        import re
        match = re.search(r"```json\s*(.*?)\s*```", text, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group(1))
                return data.get("jarwis_command")
            except:
                pass
        return None

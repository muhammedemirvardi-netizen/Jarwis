"""Click-through desktop aurora overlay, virtual AI cursor, and takeover guard for JARWIS.

While Live computer-use mode is active, renders a fluid 60 FPS visual layer:
- Rich multi-layer flowing aurora gradient glow around all four screen edges
  (reacts to Jarvis's mood AND live voice amplitude while speaking)
- Luminous corner flares & brief full-border energy surges on each action
- Sleek frosted-glass top-center HUD pill ("Jarvis şu an bilgisayarını kullanıyor")
  with pulsing orb and real-time voice equalizer bars
- Smooth animated Jarvis virtual cursor with fading motion comet trail
- Dual-ring click ripples, targeting crosshairs, and target-box flashes
- Glowing bounding-box highlights with corner brackets, bouncing arrows, and labels
- Instant human-in-the-loop takeover detection (mouse grab OR Esc key)

Strictly click-through, never steals focus, and uses Windows WDA_EXCLUDEFROMCAPTURE
so screenshots captured for Gemini remain 100% unobstructed.
"""

from __future__ import annotations

import ctypes
import math
import queue
import sys
import threading
import time
from typing import Any


IS_WINDOWS = sys.platform == "win32"

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011
VK_ESCAPE = 0x1B

DEFAULT_HUD_TITLE = "Jarvis şu an bilgisayarını kullanıyor"

_EVENT_QUEUE: "queue.Queue[dict[str, Any]]" = queue.Queue(maxsize=512)
_STATE_LOCK = threading.Lock()
_SESSION_ACTIVE = False
_TAKEOVER_ACTIVE = False
_TAKEOVER_AT = 0.0
_AGENT_CURSOR_POS: tuple[int, int] | None = None
_AGENT_CURSOR_AT = 0.0
_AGENT_ESCAPE_UNTIL = 0.0
_AUDIO_LEVEL = 0.0
_AUDIO_LEVEL_AT = 0.0
_OVERLAY_INSTANCE: Any = None


def _get_cursor_pos() -> tuple[int, int] | None:
    if not IS_WINDOWS:
        return None
    try:
        class _POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        pt = _POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
    except Exception:
        pass
    return None


def _escape_pressed() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000)
    except Exception:
        return False


def _enqueue(event: dict[str, Any]) -> None:
    try:
        _EVENT_QUEUE.put_nowait(event)
    except queue.Full:
        try:
            _EVENT_QUEUE.get_nowait()
        except queue.Empty:
            pass
        try:
            _EVENT_QUEUE.put_nowait(event)
        except queue.Full:
            pass


# ─── Public Thread-Safe API (callable from any backend/worker thread) ─────────


def set_session_active(active: bool, label: str = "") -> None:
    """Show or hide the glowing screen frame & floating HUD pill."""
    global _SESSION_ACTIVE, _TAKEOVER_ACTIVE, _AUDIO_LEVEL, _AGENT_CURSOR_POS
    with _STATE_LOCK:
        _SESSION_ACTIVE = bool(active)
        if not active:
            _TAKEOVER_ACTIVE = False
            _AUDIO_LEVEL = 0.0
            _AGENT_CURSOR_POS = None
    _enqueue({
        "type": "session",
        "active": bool(active),
        "label": str(label or (DEFAULT_HUD_TITLE if active else ""))[:100],
    })


def set_hud_status(label: str, mood: str = "idle") -> None:
    """Update the floating HUD pill text and aurora mood (idle/speaking/acting/verified/highlight/paused)."""
    _enqueue({
        "type": "status",
        "label": str(label or DEFAULT_HUD_TITLE)[:110],
        "mood": str(mood or "idle"),
    })


def set_island_state(mode: str, label: str = "") -> None:
    """Update the minimal top-center Dynamic Island pill without glowing screen edges.

    Supported modes: hidden, listening, speaking, sleeping, deaf, acting, suggestion.
    """
    safe_mode = str(mode or "hidden").strip().lower()
    if safe_mode not in {"hidden", "listening", "speaking", "sleeping", "deaf", "acting", "suggestion"}:
        safe_mode = "hidden"
    _enqueue({
        "type": "island",
        "mode": safe_mode,
        "label": str(label or "")[:72],
    })


def set_cyber_hud(enabled: bool) -> None:
    """Toggle semi-transparent corner Hologram/Cyber HUD telemetry panels (Ctrl+Shift+H)."""
    _enqueue({"type": "cyber_hud", "enabled": bool(enabled)})


def set_subtitle_band(text: str, duration_sec: float = 5.0) -> None:
    """Show a cinematic bottom-center live subtitle / translation caption strip."""
    _enqueue({
        "type": "subtitle",
        "text": str(text or "").strip()[:220],
        "duration": max(1.0, min(float(duration_sec or 5.0), 20.0)),
    })


def show_numbered_step(x: int, y: int, step_num: int, label: str = "", color: str = "cyan", duration_sec: float = 8.0) -> None:
    """Draw a glowing numbered step badge (1, 2, 3...) + label at screen coordinate (x, y)."""
    _enqueue({
        "type": "step_badge",
        "x": int(x),
        "y": int(y),
        "step": max(1, min(int(step_num or 1), 99)),
        "label": str(label or "")[:80],
        "color": str(color or "cyan"),
        "duration": max(2.0, min(float(duration_sec or 8.0), 25.0)),
        "ts": time.monotonic(),
    })


def set_audio_level(level: float) -> None:
    """Push normalized live speech amplitude (0.0..1.0) so the edge aurora pulses with voice."""
    global _AUDIO_LEVEL, _AUDIO_LEVEL_AT
    clamped = max(0.0, min(float(level or 0.0), 1.0))
    now = time.monotonic()
    with _STATE_LOCK:
        _AUDIO_LEVEL = clamped
        _AUDIO_LEVEL_AT = now
    _enqueue({"type": "audio_level", "level": clamped, "ts": now})


def trigger_action_flash(color: str = "amber", strength: float = 1.0) -> None:
    """Pulse a brief bright wave around the entire screen border on each desktop action."""
    _enqueue({
        "type": "flash",
        "color": str(color or "amber"),
        "strength": max(0.2, min(float(strength or 1.0), 1.5)),
        "ts": time.monotonic(),
    })


def animate_cursor_to(x: int, y: int, duration_ms: int = 150, color: str = "cyan") -> None:
    """Smoothly glide the glowing virtual Jarvis cursor to physical screen point (x, y)."""
    _enqueue({
        "type": "cursor_move",
        "x": int(x),
        "y": int(y),
        "duration": max(0.05, min(float(duration_ms or 150) / 1000.0, 0.45)),
        "color": str(color or "cyan"),
        "ts": time.monotonic(),
    })


def show_click_ripple(
    x: int,
    y: int,
    label: str = "",
    color: str = "cyan",
    box: tuple[int, int, int, int] | None = None,
) -> None:
    """Display an animated dual-ring ripple + crosshair + optional target box flash at (x, y)."""
    _enqueue({
        "type": "click",
        "x": int(x),
        "y": int(y),
        "label": str(label or "")[:64],
        "color": str(color or "cyan"),
        "box": list(box) if box and len(box) == 4 else None,
        "ts": time.monotonic(),
    })
    trigger_action_flash(color=color, strength=0.9)


def show_highlight(
    bounds: tuple[int, int, int, int],
    label: str = "",
    duration_sec: float = 6.5,
    color: str = "violet",
    arrow: bool = True,
) -> None:
    """Draw a glowing bounding box + callout label + optional bouncing arrow without clicking."""
    if len(bounds) != 4:
        return
    left, top, right, bottom = (int(v) for v in bounds)
    if right <= left or bottom <= top:
        return
    _enqueue({
        "type": "highlight",
        "bounds": [left, top, right, bottom],
        "label": str(label or "")[:120],
        "duration": max(1.5, min(float(duration_sec or 6.5), 20.0)),
        "color": str(color or "violet"),
        "arrow": bool(arrow),
        "ts": time.monotonic(),
    })
    trigger_action_flash(color=color, strength=0.75)


def clear_highlights() -> None:
    """Clear all active highlights/callouts immediately."""
    _enqueue({"type": "clear_highlights"})


def mark_agent_cursor(x: int, y: int) -> None:
    """Record where Jarwis moved the cursor so our own motion never trips takeover guard."""
    global _AGENT_CURSOR_POS, _AGENT_CURSOR_AT
    with _STATE_LOCK:
        _AGENT_CURSOR_POS = (int(x), int(y))
        _AGENT_CURSOR_AT = time.monotonic()


def mark_agent_escape(duration_sec: float = 0.6) -> None:
    """Ignore synthetic ESC sent by Jarvis (e.g., exiting fullscreen video)."""
    global _AGENT_ESCAPE_UNTIL
    with _STATE_LOCK:
        _AGENT_ESCAPE_UNTIL = max(_AGENT_ESCAPE_UNTIL, time.monotonic() + max(0.1, float(duration_sec)))


def clear_takeover() -> None:
    """Resume automated control after the user gives a fresh command."""
    global _TAKEOVER_ACTIVE, _AGENT_CURSOR_POS, _AGENT_CURSOR_AT
    with _STATE_LOCK:
        was_paused = _TAKEOVER_ACTIVE
        _TAKEOVER_ACTIVE = False
        _AGENT_CURSOR_POS = None
        _AGENT_CURSOR_AT = 0.0
    if was_paused and _SESSION_ACTIVE:
        set_hud_status(DEFAULT_HUD_TITLE, "idle")


def trigger_takeover(reason: str = "Duraklatıldı · Kontrol sende") -> None:
    """Pause automated desktop actions immediately and show a visual takeover badge."""
    global _TAKEOVER_ACTIVE, _TAKEOVER_AT
    with _STATE_LOCK:
        if _TAKEOVER_ACTIVE:
            return
        _TAKEOVER_ACTIVE = True
        _TAKEOVER_AT = time.monotonic()
    set_hud_status(reason, "paused")
    trigger_action_flash(color="rose", strength=1.1)


def is_takeover_active(threshold_px: int = 58) -> bool:
    """Return True if the user pressed Esc or moved the mouse during recent automation."""
    with _STATE_LOCK:
        if _TAKEOVER_ACTIVE:
            return True
        active = _SESSION_ACTIVE
        cursor_pos = _AGENT_CURSOR_POS
        cursor_at = _AGENT_CURSOR_AT

    if not active:
        return False

    with _STATE_LOCK:
        ignore_esc = time.monotonic() < _AGENT_ESCAPE_UNTIL
    if not ignore_esc and _escape_pressed():
        trigger_takeover("Duraklatıldı · ESC ile kontrol sende")
        return True

    if cursor_pos is None:
        return False
    age = time.monotonic() - cursor_at
    if age < 0.10 or age > 4.0:
        return False

    pos = _get_cursor_pos()
    if pos is None:
        return False
    dist = math.hypot(pos[0] - cursor_pos[0], pos[1] - cursor_pos[1])
    if dist >= float(threshold_px):
        trigger_takeover("Duraklatıldı · Fare ile kontrol sende")
        return True
    return False


# ─── PyQt6 Overlay Window (created once on the Qt main thread) ────────────────


def install_jarvis_overlay() -> Any:
    """Create and register the click-through aurora overlay on the active Qt main thread."""
    global _OVERLAY_INSTANCE
    if not IS_WINDOWS or _OVERLAY_INSTANCE is not None:
        return _OVERLAY_INSTANCE

    from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
    from PyQt6.QtGui import (
        QColor,
        QConicalGradient,
        QFont,
        QLinearGradient,
        QPainter,
        QPainterPath,
        QPen,
        QRadialGradient,
    )
    from PyQt6.QtWidgets import QApplication, QWidget

    def _palette(name: str) -> QColor:
        mapping = {
            "cyan": QColor(34, 211, 238),
            "blue": QColor(59, 130, 246),
            "amber": QColor(251, 191, 36),
            "orange": QColor(249, 115, 22),
            "emerald": QColor(52, 211, 153),
            "rose": QColor(251, 113, 133),
            "violet": QColor(167, 139, 250),
            "magenta": QColor(232, 121, 249),
        }
        return mapping.get(name, mapping["cyan"])

    def _mood_colors(mood: str) -> tuple[QColor, QColor, QColor]:
        """Return (primary, secondary, tertiary) vibrant aurora colors for each mood."""
        if mood == "acting":
            return QColor(251, 191, 36), QColor(249, 115, 22), QColor(56, 189, 248)
        if mood == "speaking":
            return QColor(34, 211, 238), QColor(129, 140, 248), QColor(52, 211, 153)
        if mood == "verified":
            return QColor(52, 211, 153), QColor(34, 211, 238), QColor(96, 165, 250)
        if mood == "highlight":
            return QColor(167, 139, 250), QColor(232, 121, 249), QColor(34, 211, 238)
        if mood == "paused":
            return QColor(251, 113, 133), QColor(244, 63, 94), QColor(251, 146, 60)
        # Default active/listening aurora: vivid cyan -> electric blue -> violet
        return QColor(34, 211, 238), QColor(59, 130, 246), QColor(167, 139, 250)

    def _blend_color(c1: QColor, c2: QColor, t: float) -> QColor:
        t = max(0.0, min(1.0, t))
        return QColor(
            int(c1.red() + (c2.red() - c1.red()) * t),
            int(c1.green() + (c2.green() - c1.green()) * t),
            int(c1.blue() + (c2.blue() - c1.blue()) * t),
            int(c1.alpha() + (c2.alpha() - c1.alpha()) * t),
        )

    class JarvisAuraOverlayWindow(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("JarwisDesktopAuraOverlay")
            flags = (
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
                | Qt.WindowType.WindowTransparentForInput
                | Qt.WindowType.WindowDoesNotAcceptFocus
            )
            self.setWindowFlags(flags)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

            self._session_active = False
            self._hud_label = DEFAULT_HUD_TITLE
            self._hud_mood = "idle"
            self._island_mode = "hidden"
            self._island_label = ""
            self._island_until = 0.0
            self._cyber_hud = False
            self._subtitle_text = ""
            self._subtitle_until = 0.0
            self._step_badges: list[dict[str, Any]] = []
            self._hud_stats_ts = 0.0
            self._hud_cpu = 0.0
            self._hud_ram = 0.0
            self._aura_opacity = 0.0
            self._action_linger_until = 0.0
            self._clicks: list[dict[str, Any]] = []
            self._highlights: list[dict[str, Any]] = []
            self._phase = 0.0
            self._last_tick = time.monotonic()

            # Audio-reactive energy smoothing
            self._audio_target = 0.0
            self._audio_smooth = 0.0
            self._audio_last_at = 0.0

            # Full-border surge flash on click/action
            self._flash_at = -10.0
            self._flash_color = QColor(34, 211, 238)
            self._flash_strength = 0.0

            # Smooth virtual Jarvis cursor + comet trail
            self._cursor_pos: tuple[float, float] | None = None
            self._cursor_start: tuple[float, float] | None = None
            self._cursor_target: tuple[float, float] | None = None
            self._cursor_anim_start = 0.0
            self._cursor_anim_dur = 0.14
            self._cursor_color = QColor(34, 211, 238)
            self._cursor_last_active = -10.0
            self._cursor_trail: list[tuple[float, float, float]] = []

            self._native_applied = False
            self._sync_geometry()

            # Fast 25ms event drain so ripples/HUD react instantaneously
            self._poll_timer = QTimer(self)
            self._poll_timer.setInterval(25)
            self._poll_timer.timeout.connect(self._drain_events)
            self._poll_timer.start()

            # 60 FPS animation loop runs ONLY while active or FX are animating
            self._anim_timer = QTimer(self)
            self._anim_timer.setInterval(16)
            self._anim_timer.timeout.connect(self._tick)

        def _sync_geometry(self) -> None:
            app = QApplication.instance()
            if app is None:
                return
            screens = app.screens()
            if screens:
                union_rect = QRect()
                for scr in screens:
                    union_rect = union_rect.united(scr.geometry())
                if union_rect.width() > 0 and union_rect.height() > 0:
                    if self.geometry() != union_rect:
                        self.setGeometry(union_rect)
                    return
            primary = app.primaryScreen()
            if primary is not None:
                vrect = primary.virtualGeometry()
                if vrect.width() > 0 and vrect.height() > 0 and self.geometry() != vrect:
                    self.setGeometry(vrect)

        def _apply_native_flags(self) -> None:
            if self._native_applied or not IS_WINDOWS:
                return
            try:
                hwnd = int(self.winId())
                user32 = ctypes.windll.user32
                ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                user32.SetWindowLongW(
                    hwnd,
                    GWL_EXSTYLE,
                    ex_style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
                )
                if hasattr(user32, "SetWindowDisplayAffinity"):
                    user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
                self._native_applied = True
            except Exception:
                pass

        def _ensure_running(self) -> None:
            self._sync_geometry()
            if not self.isVisible():
                self.show()
                self._apply_native_flags()
            if not self._anim_timer.isActive():
                self._last_tick = time.monotonic()
                self._anim_timer.start()

        def _drain_events(self) -> None:
            changed = False
            while True:
                try:
                    ev = _EVENT_QUEUE.get_nowait()
                except queue.Empty:
                    break
                etype = ev.get("type")
                if etype == "session":
                    self._session_active = bool(ev.get("active"))
                    if ev.get("label"):
                        self._hud_label = str(ev["label"])
                    if self._session_active:
                        self._hud_mood = "idle"
                        self._aura_opacity = 0.0
                        self._action_linger_until = 0.0
                        if self._island_mode == "hidden":
                            self._island_mode = "listening"
                    else:
                        self._clicks.clear()
                        self._highlights.clear()
                        self._cursor_trail.clear()
                        self._cursor_pos = None
                        self._cursor_target = None
                        self._audio_target = 0.0
                        self._audio_smooth = 0.0
                        self._aura_opacity = 0.0
                        self._action_linger_until = 0.0
                        self._island_mode = "hidden"
                    changed = True
                elif etype == "cyber_hud":
                    self._cyber_hud = bool(ev.get("enabled"))
                    changed = True
                elif etype == "subtitle":
                    self._subtitle_text = str(ev.get("text") or "")
                    self._subtitle_until = time.monotonic() + float(ev.get("duration") or 5.0) if self._subtitle_text else 0.0
                    changed = True
                elif etype == "step_badge":
                    self._step_badges.append(ev)
                    self._step_badges = self._step_badges[-12:]
                    changed = True
                elif etype == "island":
                    new_imode = str(ev.get("mode") or "hidden")
                    self._island_mode = new_imode
                    self._island_label = str(ev.get("label") or "")
                    if new_imode == "suggestion":
                        self._island_until = time.monotonic() + 8.0
                    else:
                        self._island_until = 0.0
                    changed = True
                elif etype == "status":
                    if ev.get("label"):
                        self._hud_label = str(ev["label"])
                    if ev.get("mood"):
                        new_mood = str(ev["mood"])
                        self._hud_mood = new_mood
                        now = time.monotonic()
                        if new_mood in {"acting", "highlight", "paused"}:
                            self._action_linger_until = max(self._action_linger_until, now + 0.8)
                        elif new_mood == "verified":
                            self._action_linger_until = max(self._action_linger_until, now + 1.1)
                    changed = True
                elif etype == "audio_level":
                    self._audio_target = float(ev.get("level") or 0.0)
                    self._audio_last_at = float(ev.get("ts") or time.monotonic())
                elif etype == "flash":
                    now = float(ev.get("ts") or time.monotonic())
                    self._flash_at = now
                    self._flash_color = _palette(str(ev.get("color") or "amber"))
                    self._flash_strength = float(ev.get("strength") or 1.0)
                    self._action_linger_until = max(self._action_linger_until, now + 0.9)
                    changed = True
                elif etype == "cursor_move":
                    now = time.monotonic()
                    tx, ty = float(ev["x"]), float(ev["y"])
                    if self._cursor_pos is None:
                        start_pt = _get_cursor_pos()
                        self._cursor_pos = (float(start_pt[0]), float(start_pt[1])) if start_pt else (tx - 60.0, ty + 40.0)
                    self._cursor_start = self._cursor_pos
                    self._cursor_target = (tx, ty)
                    self._cursor_anim_start = now
                    self._cursor_anim_dur = float(ev.get("duration") or 0.14)
                    self._cursor_color = _palette(str(ev.get("color") or "cyan"))
                    self._cursor_last_active = now
                    self._action_linger_until = max(self._action_linger_until, now + 1.2)
                    changed = True
                elif etype == "click":
                    now = time.monotonic()
                    self._clicks.append(ev)
                    if len(self._clicks) > 10:
                        self._clicks = self._clicks[-10:]
                    # Snap virtual cursor cleanly onto click point
                    cx, cy = float(ev["x"]), float(ev["y"])
                    self._cursor_pos = (cx, cy)
                    self._cursor_target = (cx, cy)
                    self._cursor_last_active = now
                    self._cursor_trail.append((cx, cy, now))
                    self._action_linger_until = max(self._action_linger_until, now + 1.35)
                    changed = True
                elif etype == "highlight":
                    now = time.monotonic()
                    self._highlights.append(ev)
                    if len(self._highlights) > 6:
                        self._highlights = self._highlights[-6:]
                    self._action_linger_until = max(self._action_linger_until, now + float(ev.get("duration") or 6.5))
                    changed = True
                elif etype == "clear_highlights":
                    self._highlights.clear()
                    changed = True

            island_visible = (
                self._island_mode != "hidden"
                and (self._island_until <= 0.0 or time.monotonic() < self._island_until)
            )
            sub_visible = bool(self._subtitle_text) and time.monotonic() < self._subtitle_until
            has_visual = (
                self._hud_mood in {"acting", "highlight", "paused"}
                or self._aura_opacity > 0.01
                or bool(self._clicks)
                or bool(self._highlights)
                or bool(self._step_badges)
                or self._cyber_hud
                or sub_visible
                or island_visible
                or time.monotonic() < self._action_linger_until
            )
            if changed:
                if has_visual:
                    self._ensure_running()
                    self.update()
                else:
                    self._anim_timer.stop()
                    self.hide()

        def _tick(self) -> None:
            now = time.monotonic()
            dt = max(0.004, min(0.05, now - self._last_tick))
            self._last_tick = now

            # Smooth audio energy decay so glow never flickers abruptly
            if now - self._audio_last_at > 0.25:
                self._audio_target *= 0.78
            speed_factor = 1.0 + (0.95 if self._hud_mood == "acting" else 0.45 if self._hud_mood == "speaking" else 0.0)
            self._audio_smooth += (self._audio_target - self._audio_smooth) * min(1.0, dt * 14.0)
            self._phase += dt * (2.6 * speed_factor + self._audio_smooth * 2.2)

            # Advance smooth virtual cursor flight (ease-out cubic)
            if self._cursor_target is not None and self._cursor_start is not None:
                elapsed = now - self._cursor_anim_start
                t = max(0.0, min(1.0, elapsed / max(0.04, self._cursor_anim_dur)))
                ease = 1.0 - (1.0 - t) ** 3
                nx = self._cursor_start[0] + (self._cursor_target[0] - self._cursor_start[0]) * ease
                ny = self._cursor_start[1] + (self._cursor_target[1] - self._cursor_start[1]) * ease
                self._cursor_pos = (nx, ny)
                self._cursor_trail.append((nx, ny, now))
                if t >= 1.0:
                    self._cursor_start = None

            self._cursor_trail = [pt for pt in self._cursor_trail if (now - pt[2]) < 0.32]
            if len(self._cursor_trail) > 22:
                self._cursor_trail = self._cursor_trail[-22:]

            # Show the screen-edge aurora glow ONLY when Jarvis is actively using the computer.
            # Keep it steadily visible during multi-step tasks (45s safety ceiling instead of 4s).
            if self._hud_mood == "acting" and now >= (self._action_linger_until + 45.0):
                self._hud_mood = "idle"
            using_computer = (
                self._hud_mood in {"acting", "highlight", "paused"}
                or bool(self._highlights)
                or now < self._action_linger_until
            )
            target_aura = 1.0 if using_computer else 0.0
            fade_rate = 10.0 if target_aura > self._aura_opacity else 4.2
            self._aura_opacity += (target_aura - self._aura_opacity) * min(1.0, dt * fade_rate)
            if abs(target_aura - self._aura_opacity) < 0.01:
                self._aura_opacity = target_aura

            self._clicks = [c for c in self._clicks if (now - float(c.get("ts", now))) < 1.15]
            self._highlights = [
                h for h in self._highlights if (now - float(h.get("ts", now))) < float(h.get("duration", 6.5))
            ]

            if self._island_mode == "suggestion" and self._island_until > 0.0 and now >= self._island_until:
                self._island_mode = "listening" if self._session_active else "hidden"
                self._island_label = ""
                self._island_until = 0.0
            if self._cyber_hud and (now - self._hud_stats_ts) >= 1.2:
                self._hud_stats_ts = now
                try:
                    import psutil

                    self._hud_cpu = float(psutil.cpu_percent(interval=None))
                    self._hud_ram = float(psutil.virtual_memory().percent)
                except Exception:
                    pass
            self._step_badges = [b for b in self._step_badges if (now - float(b.get("ts", now))) < float(b.get("duration", 8.0))]
            sub_visible = bool(self._subtitle_text) and now < self._subtitle_until
            island_visible = self._island_mode != "hidden"
            cursor_visible = self._cursor_pos is not None and (now - self._cursor_last_active) < 2.2
            if not using_computer and not island_visible and not self._cyber_hud and not sub_visible and not self._step_badges and self._aura_opacity <= 0.01 and not self._clicks and not self._highlights and not cursor_visible:
                self._anim_timer.stop()
                self.hide()
                return
            self.update()

        def _to_local(self, px: float, py: float) -> tuple[float, float]:
            geo = self.geometry()
            return float(px - geo.left()), float(py - geo.top())

        def paintEvent(self, _event: Any) -> None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            now = time.monotonic()
            w = float(self.width())
            h = float(self.height())

            primary, secondary, tertiary = _mood_colors(self._hud_mood)
            energy = self._audio_smooth
            pulse = 0.5 + 0.5 * math.sin(self._phase * 1.15)
            flash_age = now - self._flash_at
            flash = max(0.0, (1.0 - flash_age / 0.55) * self._flash_strength) if 0.0 <= flash_age < 0.55 else 0.0

            # 1) Aurora edge glow + HUD pill appear ONLY while Jarvis is actively using the PC.
            if self._aura_opacity > 0.01:
                painter.save()
                painter.setOpacity(max(0.0, min(1.0, self._aura_opacity)))
                self._draw_aurora_frame(painter, w, h, primary, secondary, tertiary, pulse, energy, flash)
                self._draw_hud_pill(painter, w, primary, secondary, pulse, energy)
                painter.restore()

            # 2) Persistent glowing highlight boxes + callout pills + arrows
            for hl in self._highlights:
                self._draw_highlight(painter, hl, now)

            # 3) Animated click ripples & targeting crosshairs
            for ck in self._clicks:
                self._draw_click_ripple(painter, ck, now)

            # 4) Smooth virtual Jarvis cursor + fading comet trail
            if self._cursor_pos is not None and (now - self._cursor_last_active) < 2.2:
                self._draw_virtual_cursor(painter, now)

            # 5) Minimal Dynamic Island pill (top-center) shown only when full aurora HUD is hidden
            if self._aura_opacity <= 0.15 and self._island_mode != "hidden":
                self._draw_island_pill(painter, w, pulse, energy)

            # 6) Numbered 1-2-3 guidance step badges
            for badge in self._step_badges:
                self._draw_step_badge(painter, badge, now)

            # 7) Semi-transparent corner Cyber/Hologram HUD panels
            if self._cyber_hud:
                self._draw_cyber_hud(painter, w, h, pulse)

            # 8) Bottom-center cinematic live subtitle / translation band
            if self._subtitle_text and now < self._subtitle_until:
                self._draw_subtitle_band(painter, w, h)

            painter.end()

        def _draw_step_badge(self, painter: QPainter, badge: dict[str, Any], now: float) -> None:
            age = now - float(badge.get("ts", now))
            dur = float(badge.get("duration", 8.0))
            alpha = max(0.0, min(1.0, min(age / 0.18, (dur - age) / 0.4)))
            col = _palette(str(badge.get("color") or "cyan"))
            lx, ly = self._to_local(float(badge["x"]), float(badge["y"]))
            painter.save()
            painter.setOpacity(alpha)
            painter.setBrush(col)
            painter.setPen(QPen(QColor(255, 255, 255, 240), 2.0))
            painter.drawEllipse(QPointF(lx, ly), 15.0, 15.0)
            painter.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
            painter.setPen(QColor(6, 12, 24))
            painter.drawText(QRectF(lx - 15, ly - 15, 30, 30), Qt.AlignmentFlag.AlignCenter, str(badge.get("step", 1)))
            lbl = str(badge.get("label") or "").strip()
            if lbl:
                painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
                fm = painter.fontMetrics()
                lw = fm.horizontalAdvance(lbl) + 18
                painter.setBrush(QColor(8, 14, 28, 225))
                painter.setPen(QPen(col, 1.2))
                painter.drawRoundedRect(QRectF(lx + 20, ly - 13, lw, 26), 7, 7)
                painter.setPen(QColor(240, 248, 255))
                painter.drawText(QRectF(lx + 29, ly - 13, lw - 18, 26), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, lbl)
            painter.restore()

        def _draw_cyber_hud(self, painter: QPainter, w: float, h: float, pulse: float) -> None:
            import datetime as _dt

            cyan = QColor(34, 211, 238, int(175 + 45 * pulse))
            panel_bg = QColor(6, 13, 28, 155)
            # Top-right compact telemetry card
            card_w, card_h = 196.0, 86.0
            rx, ry = w - card_w - 20.0, 22.0
            painter.setBrush(panel_bg)
            painter.setPen(QPen(cyan, 1.3))
            painter.drawRoundedRect(QRectF(rx, ry, card_w, card_h), 12.0, 12.0)
            painter.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
            painter.setPen(QColor(125, 232, 255, 240))
            painter.drawText(QRectF(rx + 12, ry + 8, card_w - 24, 18), Qt.AlignmentFlag.AlignLeft, f"JARWIS HUD  {_dt.datetime.now().strftime('%H:%M:%S')}")
            painter.setFont(QFont("Consolas", 9))
            painter.setPen(QColor(235, 245, 255, 230))
            painter.drawText(QRectF(rx + 12, ry + 32, card_w - 24, 18), Qt.AlignmentFlag.AlignLeft, f"CPU: {self._hud_cpu:5.1f}%")
            painter.drawText(QRectF(rx + 12, ry + 54, card_w - 24, 18), Qt.AlignmentFlag.AlignLeft, f"RAM: {self._hud_ram:5.1f}%")
            # Mini progress bars
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(34, 211, 238, 60))
            painter.drawRoundedRect(QRectF(rx + 100, ry + 36, 80, 7), 3, 3)
            painter.drawRoundedRect(QRectF(rx + 100, ry + 58, 80, 7), 3, 3)
            painter.setBrush(QColor(34, 211, 238, 220))
            painter.drawRoundedRect(QRectF(rx + 100, ry + 36, 80 * min(1.0, self._hud_cpu / 100.0), 7), 3, 3)
            painter.setBrush(QColor(168, 85, 247, 220))
            painter.drawRoundedRect(QRectF(rx + 100, ry + 58, 80 * min(1.0, self._hud_ram / 100.0), 7), 3, 3)

        def _draw_subtitle_band(self, painter: QPainter, w: float, h: float) -> None:
            font = QFont("Segoe UI", 13, QFont.Weight.DemiBold)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = min(w - 120.0, fm.horizontalAdvance(self._subtitle_text) + 44.0)
            bw = max(220.0, tw)
            bh = 44.0
            bx = (w - bw) * 0.5
            by = h - 98.0
            painter.setBrush(QColor(5, 9, 18, 205))
            painter.setPen(QPen(QColor(56, 189, 248, 150), 1.3))
            painter.drawRoundedRect(QRectF(bx, by, bw, bh), 12.0, 12.0)
            painter.setPen(QColor(245, 250, 255, 248))
            painter.drawText(QRectF(bx + 18, by, bw - 36, bh), Qt.AlignmentFlag.AlignCenter, self._subtitle_text)

        def _draw_island_pill(
            self,
            painter: QPainter,
            w: float,
            pulse: float,
            energy: float,
        ) -> None:
            mode = self._island_mode
            mode_meta = {
                "listening": ("Dinliyor", QColor(56, 189, 248)),
                "speaking": ("Konuşuyor", QColor(168, 85, 247)),
                "sleeping": ("Uyku Modu", QColor(100, 116, 139)),
                "deaf": ("Sağır Mod", QColor(244, 63, 94)),
                "acting": ("Çalışıyor", QColor(34, 211, 238)),
                "suggestion": ("Öneri Var", QColor(251, 191, 36)),
            }
            default_label, dot_col = mode_meta.get(mode, ("Hazır", QColor(56, 189, 248)))
            text = self._island_label.strip() or default_label
            font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(text)
            pill_w = max(116.0, min(320.0, tw + 46.0))
            pill_h = 30.0
            px = (w - pill_w) * 0.5
            py = 10.0

            painter.setBrush(QColor(8, 12, 22, 225))
            border = QColor(dot_col)
            border.setAlpha(int(120 + 60 * pulse))
            painter.setPen(QPen(border, 1.3))
            painter.drawRoundedRect(QRectF(px, py, pill_w, pill_h), pill_h * 0.5, pill_h * 0.5)

            dot_r = 4.0 + (1.4 * energy if mode in {"speaking", "listening"} else 0.7 * pulse)
            painter.setBrush(dot_col)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(px + 15.0, py + pill_h * 0.5), dot_r, dot_r)

            painter.setPen(QColor(235, 244, 255, 245))
            painter.drawText(
                QRectF(px + 28.0, py, pill_w - 38.0, pill_h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                text,
            )

        def _draw_aurora_frame(
            self,
            painter: QPainter,
            w: float,
            h: float,
            c1: QColor,
            c2: QColor,
            c3: QColor,
            pulse: float,
            energy: float,
            flash: float,
        ) -> None:
            # Blend brief surge color when Jarvis executes an action
            if flash > 0.01:
                c1 = _blend_color(c1, self._flash_color, min(0.7, flash))

            # Depth of inward feathered glow grows smoothly when acting or speaking
            mood_boost = 1.32 if self._hud_mood == "acting" else 1.18 if self._hud_mood == "speaking" else 1.0
            glow_depth = (42.0 + 18.0 * pulse + 34.0 * energy + 30.0 * flash) * mood_boost
            edge_alpha = min(215, int((92 + 46 * pulse + 68 * energy + 75 * flash) * mood_boost))
            mid_alpha = min(135, int((36 + 22 * pulse + 38 * energy + 44 * flash) * mood_boost))

            # Flowing phase-shifted edge colors
            top_a = _blend_color(c1, c2, 0.5 + 0.5 * math.sin(self._phase * 0.65))
            top_b = _blend_color(c2, c3, 0.5 + 0.5 * math.cos(self._phase * 0.58))
            bot_a = _blend_color(c3, c1, 0.5 + 0.5 * math.sin(self._phase * 0.52 + 1.8))
            bot_b = _blend_color(c2, c1, 0.5 + 0.5 * math.cos(self._phase * 0.62 + 2.4))

            painter.setPen(Qt.PenStyle.NoPen)

            # Top feathered edge aura
            g_top = QLinearGradient(0.0, 0.0, 0.0, glow_depth)
            col_top = QColor(top_a); col_top.setAlpha(edge_alpha)
            col_top_m = QColor(top_b); col_top_m.setAlpha(mid_alpha)
            col_zero = QColor(top_b); col_zero.setAlpha(0)
            g_top.setColorAt(0.0, col_top)
            g_top.setColorAt(0.32, col_top_m)
            g_top.setColorAt(1.0, col_zero)
            painter.setBrush(g_top)
            painter.drawRect(QRectF(0.0, 0.0, w, glow_depth))

            # Bottom feathered edge aura
            g_bot = QLinearGradient(0.0, h, 0.0, h - glow_depth)
            col_bot = QColor(bot_a); col_bot.setAlpha(edge_alpha)
            col_bot_m = QColor(bot_b); col_bot_m.setAlpha(mid_alpha)
            col_bot_z = QColor(bot_b); col_bot_z.setAlpha(0)
            g_bot.setColorAt(0.0, col_bot)
            g_bot.setColorAt(0.32, col_bot_m)
            g_bot.setColorAt(1.0, col_bot_z)
            painter.setBrush(g_bot)
            painter.drawRect(QRectF(0.0, h - glow_depth, w, glow_depth))

            # Left feathered edge aura
            g_left = QLinearGradient(0.0, 0.0, glow_depth, 0.0)
            col_l = QColor(top_b); col_l.setAlpha(edge_alpha)
            col_l_m = QColor(bot_a); col_l_m.setAlpha(mid_alpha)
            col_l_z = QColor(bot_a); col_l_z.setAlpha(0)
            g_left.setColorAt(0.0, col_l)
            g_left.setColorAt(0.32, col_l_m)
            g_left.setColorAt(1.0, col_l_z)
            painter.setBrush(g_left)
            painter.drawRect(QRectF(0.0, 0.0, glow_depth, h))

            # Right feathered edge aura
            g_right = QLinearGradient(w, 0.0, w - glow_depth, 0.0)
            col_r = QColor(bot_b); col_r.setAlpha(edge_alpha)
            col_r_m = QColor(top_a); col_r_m.setAlpha(mid_alpha)
            col_r_z = QColor(top_a); col_r_z.setAlpha(0)
            g_right.setColorAt(0.0, col_r)
            g_right.setColorAt(0.32, col_r_m)
            g_right.setColorAt(1.0, col_r_z)
            painter.setBrush(g_right)
            painter.drawRect(QRectF(w - glow_depth, 0.0, glow_depth, h))

            # Lush radial corner flares for unmistakable depth
            corner_r = 165.0 + 45.0 * pulse + 70.0 * energy + 65.0 * flash
            corner_alpha = min(170, int((78 + 38 * pulse + 54 * energy + 60 * flash) * mood_boost))
            for (cx, cy, cc) in (
                (0.0, 0.0, top_a),
                (w, 0.0, top_b),
                (0.0, h, bot_a),
                (w, h, bot_b),
            ):
                rg = QRadialGradient(QPointF(cx, cy), corner_r)
                ca = QColor(cc); ca.setAlpha(corner_alpha)
                cz = QColor(cc); cz.setAlpha(0)
                rg.setColorAt(0.0, ca)
                rg.setColorAt(0.45, QColor(cc.red(), cc.green(), cc.blue(), int(corner_alpha * 0.28)))
                rg.setColorAt(1.0, cz)
                painter.setBrush(rg)
                painter.drawEllipse(QPointF(cx, cy), corner_r, corner_r)

            # Rotating sweeping conical neon perimeter border
            conical = QConicalGradient(QPointF(w / 2.0, h / 2.0), (self._phase * 42.0) % 360.0)
            conical.setColorAt(0.00, QColor(c1.red(), c1.green(), c1.blue(), 255))
            conical.setColorAt(0.22, QColor(c2.red(), c2.green(), c2.blue(), 245))
            conical.setColorAt(0.48, QColor(c3.red(), c3.green(), c3.blue(), 255))
            conical.setColorAt(0.75, QColor(c2.red(), c2.green(), c2.blue(), 240))
            conical.setColorAt(1.00, QColor(c1.red(), c1.green(), c1.blue(), 255))

            painter.setBrush(Qt.BrushStyle.NoBrush)
            # Soft glowing thick perimeter ring
            outer_pen = QPen(conical, 10.0 + 4.0 * energy + 5.0 * flash)
            painter.setOpacity(min(0.85, (0.42 + 0.16 * pulse + 0.24 * energy + 0.28 * flash) * self._aura_opacity))
            painter.setPen(outer_pen)
            painter.drawRoundedRect(QRectF(4.0, 4.0, w - 8.0, h - 8.0), 14.0, 14.0)

            # Crisp bright neon inner hairline
            painter.setOpacity(min(1.0, (0.88 + 0.12 * pulse) * self._aura_opacity))
            inner_pen = QPen(conical, 3.2 + 1.4 * energy + 1.8 * flash)
            painter.setPen(inner_pen)
            painter.drawRoundedRect(QRectF(1.6, 1.6, w - 3.2, h - 3.2), 12.0, 12.0)
            painter.setOpacity(self._aura_opacity)

        def _draw_hud_pill(
            self,
            painter: QPainter,
            width: float,
            primary: QColor,
            secondary: QColor,
            pulse: float,
            energy: float,
        ) -> None:
            font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
            painter.setFont(font)
            text = self._hud_label or DEFAULT_HUD_TITLE
            metrics = painter.fontMetrics()
            tw = metrics.horizontalAdvance(text)

            show_hint = self._hud_mood in {"acting", "paused"}
            hint_text = "  ·  ESC: devral" if self._hud_mood == "acting" else ("  ·  Konuşarak devam et" if self._hud_mood == "paused" else "")
            hint_font = QFont("Segoe UI", 8, QFont.Weight.Normal)
            hw = 0
            if show_hint and hint_text:
                painter.setFont(hint_font)
                hw = painter.fontMetrics().horizontalAdvance(hint_text)
                painter.setFont(font)

            bars_w = 24.0
            pill_w = min(width - 40.0, tw + hw + bars_w + 50.0)
            pill_h = 34.0
            px = (width - pill_w) / 2.0
            py = 14.0
            rect = QRectF(px, py, pill_w, pill_h)

            # Subtle outer halo behind pill
            halo = QColor(primary)
            halo.setAlpha(int(55 + 45 * pulse + 60 * energy))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(halo, 6.0))
            painter.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), 17.0, 17.0)

            # Frosted dark glass fill
            bg = QColor(7, 13, 28, 228)
            border_grad = QLinearGradient(px, py, px + pill_w, py + pill_h)
            b1 = QColor(primary); b1.setAlpha(215)
            b2 = QColor(secondary); b2.setAlpha(185)
            border_grad.setColorAt(0.0, b1)
            border_grad.setColorAt(1.0, b2)
            painter.setBrush(bg)
            painter.setPen(QPen(border_grad, 1.5))
            painter.drawRoundedRect(rect, 17.0, 17.0)

            # Pulsing glowing status orb
            orb_x = px + 16.0
            orb_y = py + pill_h / 2.0
            orb_glow = QRadialGradient(QPointF(orb_x, orb_y), 9.0)
            og1 = QColor(primary); og1.setAlpha(int(180 + 70 * pulse))
            og2 = QColor(primary); og2.setAlpha(0)
            orb_glow.setColorAt(0.0, og1)
            orb_glow.setColorAt(1.0, og2)
            painter.setBrush(orb_glow)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(orb_x, orb_y), 9.0, 9.0)

            painter.setBrush(QColor(255, 255, 255, 240))
            painter.drawEllipse(QPointF(orb_x, orb_y), 3.6, 3.6)

            # Animated mini voice equalizer bars on the right side of the pill
            bx_start = px + pill_w - bars_w - 14.0
            for idx in range(5):
                wave = 0.5 + 0.5 * math.sin(self._phase * 2.8 + idx * 0.9)
                amp = (
                    (0.25 + 0.75 * energy * wave)
                    if self._hud_mood == "speaking" or energy > 0.08
                    else (0.35 + 0.65 * wave if self._hud_mood == "acting" else 0.18 + 0.25 * wave)
                )
                bh = max(4.0, min(18.0, 4.0 + amp * 14.0))
                bx = bx_start + idx * 4.8
                by = orb_y - bh / 2.0
                bar_col = _blend_color(primary, secondary, idx / 4.0)
                bar_col.setAlpha(225)
                painter.setBrush(bar_col)
                painter.drawRoundedRect(QRectF(bx, by, 2.8, bh), 1.4, 1.4)

            # Crisp primary text
            text_x = px + 30.0
            painter.setFont(font)
            painter.setPen(QColor(242, 248, 255))
            painter.drawText(
                QRectF(text_x, py, tw + 6.0, pill_h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                text,
            )
            if show_hint and hint_text:
                painter.setFont(hint_font)
                painter.setPen(QColor(186, 204, 224, 195))
                painter.drawText(
                    QRectF(text_x + tw + 2.0, py, hw + 6.0, pill_h),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    hint_text,
                )

        def _draw_virtual_cursor(self, painter: QPainter, now: float) -> None:
            if self._cursor_pos is None:
                return
            idle_age = now - self._cursor_last_active
            fade = max(0.0, min(1.0, 1.0 - max(0.0, idle_age - 1.4) / 0.8))
            if fade <= 0.02:
                return

            # Fading comet trail dots
            n = len(self._cursor_trail)
            for idx, (tx, ty, ts) in enumerate(self._cursor_trail):
                tage = now - ts
                tf = max(0.0, 1.0 - tage / 0.32) * fade * ((idx + 1) / max(1, n))
                if tf <= 0.04:
                    continue
                lx, ly = self._to_local(tx, ty)
                r = 2.0 + 4.5 * tf
                col = QColor(self._cursor_color)
                col.setAlpha(int(145 * tf))
                painter.setBrush(col)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QPointF(lx, ly), r, r)

            cx, cy = self._to_local(self._cursor_pos[0], self._cursor_pos[1])
            # Soft glow behind cursor tip
            cg = QRadialGradient(QPointF(cx + 4, cy + 5), 20.0)
            cg.setColorAt(0.0, QColor(self._cursor_color.red(), self._cursor_color.green(), self._cursor_color.blue(), int(125 * fade)))
            cg.setColorAt(1.0, QColor(self._cursor_color.red(), self._cursor_color.green(), self._cursor_color.blue(), 0))
            painter.setBrush(cg)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(cx + 4, cy + 5), 20.0, 20.0)

            # Crisp sleek pointer shape
            arrow = QPainterPath()
            arrow.moveTo(cx, cy)
            arrow.lineTo(cx, cy + 20.0)
            arrow.lineTo(cx + 5.6, cy + 15.2)
            arrow.lineTo(cx + 12.6, cy + 15.0)
            arrow.closeSubpath()

            painter.setBrush(QColor(12, 22, 42, int(238 * fade)))
            bpen = QPen(QColor(self._cursor_color.red(), self._cursor_color.green(), self._cursor_color.blue(), int(250 * fade)), 2.1)
            bpen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(bpen)
            painter.drawPath(arrow)

        def _draw_highlight(self, painter: QPainter, hl: dict[str, Any], now: float) -> None:
            age = now - float(hl.get("ts", now))
            duration = float(hl.get("duration", 6.5))
            if age < 0 or age >= duration:
                return
            fade_in = min(1.0, age / 0.20)
            fade_out = min(1.0, (duration - age) / 0.55)
            alpha = max(0.0, min(fade_in, fade_out))
            pulse = 0.5 + 0.5 * math.sin(self._phase * 1.9)
            base_col = _palette(str(hl.get("color") or "violet"))

            left, top, right, bottom = hl["bounds"]
            lx, ly = self._to_local(left, top)
            rx, ry = self._to_local(right, bottom)
            pad = 7.0
            rect = QRectF(lx - pad, ly - pad, (rx - lx) + pad * 2.0, (ry - ly) + pad * 2.0)

            fill = QColor(base_col)
            fill.setAlpha(int((32 + 16 * pulse) * alpha))
            painter.setBrush(fill)
            border = QColor(base_col)
            border.setAlpha(int((200 + 55 * pulse) * alpha))
            painter.setPen(QPen(border, 2.8))
            painter.drawRoundedRect(rect, 11.0, 11.0)

            halo = QColor(base_col)
            halo.setAlpha(int((68 + 52 * pulse) * alpha))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(halo, 9.0))
            painter.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), 13.0, 13.0)

            blen = min(20.0, max(9.0, min(rect.width(), rect.height()) * 0.30))
            bracket = QColor(255, 255, 255, int(238 * alpha))
            painter.setPen(QPen(bracket, 2.8))
            x1, y1, x2, y2 = rect.left(), rect.top(), rect.right(), rect.bottom()
            for (cx, cy, dx, dy) in (
                (x1, y1, blen, blen),
                (x2, y1, -blen, blen),
                (x1, y2, blen, -blen),
                (x2, y2, -blen, -blen),
            ):
                painter.drawLine(QPointF(cx, cy), QPointF(cx + dx, cy))
                painter.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy))

            if hl.get("arrow"):
                bounce = math.sin(self._phase * 2.4) * 6.5
                tip_x = rect.center().x()
                tip_y = max(58.0, rect.top() - 8.0 - bounce)
                head_y = tip_y - 16.0
                arrow_col = QColor(base_col)
                arrow_col.setAlpha(int(245 * alpha))
                painter.setPen(QPen(arrow_col, 3.2))
                painter.drawLine(QPointF(tip_x, head_y - 18.0), QPointF(tip_x, tip_y))
                path = QPainterPath()
                path.moveTo(tip_x, tip_y + 2.0)
                path.lineTo(tip_x - 8.5, tip_y - 10.5)
                path.lineTo(tip_x + 8.5, tip_y - 10.5)
                path.closeSubpath()
                painter.setBrush(arrow_col)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawPath(path)

            label = str(hl.get("label") or "").strip()
            if label:
                font = QFont("Segoe UI", 9, QFont.Weight.Bold)
                painter.setFont(font)
                fm = painter.fontMetrics()
                lw = min(360.0, fm.horizontalAdvance(label) + 24.0)
                lh = 28.0
                bx = max(10.0, min(rect.center().x() - lw / 2.0, float(self.width()) - lw - 10.0))
                by = rect.top() - (lh + 48.0 if hl.get("arrow") else lh + 10.0)
                if by < 56.0:
                    by = rect.bottom() + 12.0
                brect = QRectF(bx, by, lw, lh)
                painter.setBrush(QColor(7, 13, 28, int(238 * alpha)))
                bpen = QColor(base_col)
                bpen.setAlpha(int(230 * alpha))
                painter.setPen(QPen(bpen, 1.5))
                painter.drawRoundedRect(brect, 9.0, 9.0)
                painter.setPen(QColor(244, 250, 255, int(252 * alpha)))
                painter.drawText(
                    brect.adjusted(10, 0, -10, 0),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignCenter,
                    label,
                )

        def _draw_click_ripple(self, painter: QPainter, ck: dict[str, Any], now: float) -> None:
            age = now - float(ck.get("ts", now))
            dur = 1.15
            if age < 0 or age >= dur:
                return
            t = age / dur
            ease = 1.0 - (1.0 - t) ** 3
            fade = max(0.0, 1.0 - t)
            base_col = _palette(str(ck.get("color") or "cyan"))

            cx, cy = self._to_local(ck["x"], ck["y"])

            box = ck.get("box")
            if box and len(box) == 4:
                bx1, by1 = self._to_local(box[0], box[1])
                bx2, by2 = self._to_local(box[2], box[3])
                bcol = QColor(base_col)
                bcol.setAlpha(int(205 * fade))
                painter.setBrush(QColor(base_col.red(), base_col.green(), base_col.blue(), int(42 * fade)))
                painter.setPen(QPen(bcol, 2.4))
                painter.drawRoundedRect(QRectF(bx1 - 4, by1 - 4, (bx2 - bx1) + 8, (by2 - by1) + 8), 9.0, 9.0)

            radius = 14.0 + 54.0 * ease
            grad = QRadialGradient(QPointF(cx, cy), radius)
            grad.setColorAt(0.0, QColor(base_col.red(), base_col.green(), base_col.blue(), int(150 * fade)))
            grad.setColorAt(1.0, QColor(base_col.red(), base_col.green(), base_col.blue(), 0))
            painter.setBrush(grad)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(cx, cy), radius, radius)

            # Outer shockwave ring
            ring = QColor(base_col)
            ring.setAlpha(int(250 * fade))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ring, 3.2 * (1.0 - 0.5 * t)))
            painter.drawEllipse(QPointF(cx, cy), 8.0 + 44.0 * ease, 8.0 + 44.0 * ease)

            # Delayed secondary echo ring
            if t > 0.14:
                t2 = (t - 0.14) / 0.86
                e2 = 1.0 - (1.0 - t2) ** 3
                r2 = QColor(255, 255, 255, int(190 * (1.0 - t2)))
                painter.setPen(QPen(r2, 1.8 * (1.0 - 0.4 * t2)))
                painter.drawEllipse(QPointF(cx, cy), 5.0 + 28.0 * e2, 5.0 + 28.0 * e2)

            dot = QColor(255, 255, 255, int(250 * fade))
            painter.setBrush(dot)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(cx, cy), 4.2, 4.2)

            painter.setPen(QPen(ring, 1.7))
            painter.drawLine(QPointF(cx - 14.0, cy), QPointF(cx - 5.5, cy))
            painter.drawLine(QPointF(cx + 5.5, cy), QPointF(cx + 14.0, cy))
            painter.drawLine(QPointF(cx, cy - 14.0), QPointF(cx, cy - 5.5))
            painter.drawLine(QPointF(cx, cy + 5.5), QPointF(cx, cy + 14.0))

            label = str(ck.get("label") or "").strip()
            if label and fade > 0.15:
                font = QFont("Segoe UI", 8, QFont.Weight.Bold)
                painter.setFont(font)
                fm = painter.fontMetrics()
                lw = min(240.0, fm.horizontalAdvance(label) + 18.0)
                lh = 23.0
                lx = max(10.0, min(cx + 18.0, float(self.width()) - lw - 10.0))
                ly = max(56.0, cy - 32.0)
                painter.setBrush(QColor(7, 13, 28, int(228 * fade)))
                painter.setPen(QPen(QColor(base_col.red(), base_col.green(), base_col.blue(), int(210 * fade)), 1.2))
                painter.drawRoundedRect(QRectF(lx, ly, lw, lh), 7.0, 7.0)
                painter.setPen(QColor(242, 249, 255, int(248 * fade)))
                painter.drawText(
                    QRectF(lx + 9.0, ly, lw - 18.0, lh),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    label,
                )

    _OVERLAY_INSTANCE = JarvisAuraOverlayWindow()
    return _OVERLAY_INSTANCE


# Backward-compatible alias
install_skydive_overlay = install_jarvis_overlay

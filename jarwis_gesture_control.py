"""Optional webcam hand-gesture controller (uses mediapipe + opencv when installed)."""

from __future__ import annotations

import threading
import time
from typing import Any


class GestureController:
    def __init__(self) -> None:
        self._running = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_gesture = ""
        self._last_ts = 0.0

    @staticmethod
    def available() -> bool:
        try:
            import mediapipe  # type: ignore  # noqa: F401
            import cv2  # type: ignore  # noqa: F401

            return True
        except Exception:
            return False

    def status(self) -> dict[str, Any]:
        return {
            "available": self.available(),
            "running": self._running,
            "last_gesture": self._last_gesture,
            "note": "mediapipe kurulu değil (pip install mediapipe)." if not self.available() else "Hazır",
        }

    def start(self) -> dict[str, Any]:
        if not self.available():
            return {"success": False, "available": False, "error": "mediapipe kurulu değil (pip install mediapipe)."}
        if self._running:
            return {"success": True, "running": True}
        self._stop.clear()
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="jarwis-gestures", daemon=True)
        self._thread.start()
        return {"success": True, "running": True}

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        self._running = False
        return {"success": True, "running": False}

    def _emit_key(self, vk: int, name: str) -> None:
        now = time.monotonic()
        if now - self._last_ts < 1.2:
            return
        self._last_ts = now
        self._last_gesture = name
        try:
            import ctypes

            ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
            ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
        except Exception:
            pass

    def _loop(self) -> None:
        import cv2  # type: ignore
        import mediapipe as mp  # type: ignore

        cap = cv2.VideoCapture(0)
        hands = mp.solutions.hands.Hands(max_num_hands=1, min_detection_confidence=0.7)
        try:
            while not self._stop.is_set() and cap.isOpened():
                ok, frame = cap.read()
                if not ok:
                    time.sleep(0.05)
                    continue
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                res = hands.process(rgb)
                if res.multi_hand_landmarks:
                    lm = res.multi_hand_landmarks[0].landmark
                    # Simple gesture heuristic: fingers up count
                    tips = (8, 12, 16, 20)
                    up = sum(1 for t in tips if lm[t].y < lm[t - 2].y)
                    if up == 4:
                        self._emit_key(0xB3, "play_pause")  # Media Play/Pause
                    elif up == 0:
                        self._emit_key(0xAE, "volume_down")  # Volume Down
                time.sleep(0.06)
        finally:
            cap.release()
            hands.close()
            self._running = False

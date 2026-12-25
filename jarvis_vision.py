"""Spatial Awareness, Fatigue/Mood Analysis & Gesture Control for J.A.R.V.I.S."""

from __future__ import annotations

import base64
import io
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from jarwis_core import data_dir, load_json, save_json

try:
    import cv2  # type: ignore
    HAS_CV2 = True
except Exception:
    cv2 = None
    HAS_CV2 = False

try:
    import mediapipe as mp  # type: ignore
    HAS_MEDIAPIPE = True
except Exception:
    mp = None
    HAS_MEDIAPIPE = False


GESTURE_ACTION_MAP: dict[str, dict[str, str]] = {
    "swipe_left": {"hud_action": "rotate_hologram_left", "label": "Hologramı Sola Döndür"},
    "swipe_right": {"hud_action": "rotate_hologram_right", "label": "Hologramı Sağa Döndür"},
    "palm_open": {"hud_action": "barge_in_stop", "label": "Konuşmayı Durdur / Bekle"},
    "fist": {"hud_action": "lock_focus", "label": "Odak Kilidi / Sustur"},
    "pinch": {"hud_action": "zoom_hologram", "label": "Hologram Yakınlaştır"},
    "thumbs_up": {"hud_action": "confirm_action", "label": "Öneriyi Onayla"},
    "peace": {"hud_action": "toggle_workshop", "label": "Atölye Modunu Aç/Kapat"},
}


class VisionAwarenessEngine:
    """Privacy-first room presence, fatigue/mood estimation, and gesture mapping."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or data_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.state_path = self.root / "jarvis_vision_state.json"

    def _load_state(self) -> dict[str, Any]:
        default = {
            "camera_enabled": False,
            "presence": "unknown",
            "last_seen_at": None,
            "away_since": None,
            "session_started_at": time.time(),
            "last_mood": "steady",
            "last_fatigue_score": 15,
            "gesture_history": [],
        }
        data = load_json(self.state_path, default)
        if not isinstance(data, dict):
            return default
        for k, v in default.items():
            data.setdefault(k, v)
        return data

    def _save_state(self, state: dict[str, Any]) -> None:
        state["gesture_history"] = (state.get("gesture_history") or [])[:40]
        save_json(self.state_path, state)

    def capabilities(self) -> dict[str, Any]:
        return {
            "opencv_available": HAS_CV2,
            "mediapipe_available": HAS_MEDIAPIPE,
            "supported_gestures": list(GESTURE_ACTION_MAP.keys()),
        }

    def configure(self, *, camera_enabled: bool | None = None) -> dict[str, Any]:
        state = self._load_state()
        if camera_enabled is not None:
            state["camera_enabled"] = bool(camera_enabled)
        self._save_state(state)
        return {"success": True, "camera_enabled": state["camera_enabled"]}

    def update_presence(
        self,
        present: bool,
        *,
        work_minutes: float | None = None,
        ambient_lux: float | None = None,
    ) -> dict[str, Any]:
        state = self._load_state()
        now = time.time()
        prev = state.get("presence")
        greeting = None
        away_minutes = 0.0

        if present:
            if prev == "away" and state.get("away_since"):
                away_minutes = round((now - float(state["away_since"])) / 60.0, 1)
                greeting = (
                    f"Hoş geldiniz efendim, {away_minutes} dakika yoktunuz. "
                    "Sistemleriniz stabil ve bekleyen güncellemeler hazır."
                )
            elif prev in {"unknown", None}:
                greeting = "Hoş geldiniz efendim. Oda farkındalığı aktif, hizmetinizdeyim."
                state["session_started_at"] = now
            state["presence"] = "present"
            state["last_seen_at"] = now
            state["away_since"] = None
        else:
            if prev != "away":
                state["away_since"] = now
            state["presence"] = "away"

        if work_minutes is None:
            work_minutes = max(0.0, (now - float(state.get("session_started_at") or now)) / 60.0)

        fatigue_score = min(100, int(10 + (float(work_minutes) * 0.45) + (15 if (ambient_lux is not None and ambient_lux < 40) else 0)))
        mood = "tired" if fatigue_score >= 70 else ("focused" if present and fatigue_score < 50 else "steady")
        recommendation = None
        if fatigue_score >= 70:
            recommendation = "Efendim uzun süredir aralıksız çalışıyorsunuz; mavi ışık filtresini açıp kısa bir kahve molası vermenizi öneririm."

        state["last_fatigue_score"] = fatigue_score
        state["last_mood"] = mood
        self._save_state(state)

        return {
            "success": True,
            "presence": state["presence"],
            "away_minutes": away_minutes,
            "greeting": greeting,
            "fatigue_score": fatigue_score,
            "mood": mood,
            "recommendation": recommendation,
        }

    def analyze_frame(self, *, image_base64: str | None = None, use_camera: bool = False) -> dict[str, Any]:
        state = self._load_state()
        if use_camera and not state.get("camera_enabled"):
            return {
                "success": False,
                "blocked": True,
                "reason": "Kamera gizlilik nedeniyle kapalı. Önce /api/jarvis/vision/config ile açın.",
            }

        brightness = None
        width = height = None
        source = "telemetry_fallback"

        if image_base64:
            raw = image_base64.split(",", 1)[-1]
            try:
                blob = base64.b64decode(raw)
                from PIL import Image, ImageStat
                img = Image.open(io.BytesIO(blob)).convert("L")
                width, height = img.size
                brightness = round(float(ImageStat.Stat(img).mean[0]), 2)
                source = "uploaded_frame"
            except Exception as exc:
                raise ValueError(f"invalid image_base64: {exc}")
        elif use_camera and HAS_CV2:
            cap = cv2.VideoCapture(0)
            try:
                ok_read, frame = cap.read()
                if ok_read and frame is not None:
                    height, width = frame.shape[:2]
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    brightness = round(float(gray.mean()), 2)
                    source = "live_camera"
            finally:
                cap.release()

        presence_res = self.update_presence(True, ambient_lux=brightness)
        return {
            "success": True,
            "source": source,
            "dimensions": {"width": width, "height": height} if width and height else None,
            "ambient_brightness": brightness,
            "ambient_condition": "low_light" if (brightness is not None and brightness < 55) else "normal",
            **presence_res,
        }

    def handle_gesture(self, gesture: str, *, confidence: float = 0.95) -> dict[str, Any]:
        g = str(gesture or "").strip().lower()
        if g not in GESTURE_ACTION_MAP:
            raise KeyError(f"unsupported gesture: {g}")

        mapping = GESTURE_ACTION_MAP[g]
        event = {
            "gesture": g,
            "confidence": round(max(0.0, min(1.0, float(confidence))), 3),
            "hud_action": mapping["hud_action"],
            "label": mapping["label"],
            "timestamp": time.time(),
        }
        state = self._load_state()
        state["gesture_history"].insert(0, event)
        self._save_state(state)
        return {"success": True, **event}

    def status(self) -> dict[str, Any]:
        state = self._load_state()
        return {
            "success": True,
            "camera_enabled": state.get("camera_enabled", False),
            "presence": state.get("presence", "unknown"),
            "last_mood": state.get("last_mood", "steady"),
            "last_fatigue_score": state.get("last_fatigue_score", 15),
            "recent_gestures": (state.get("gesture_history") or [])[:5],
            "capabilities": self.capabilities(),
        }


vision_engine = VisionAwarenessEngine()
router = APIRouter(prefix="/api/jarvis/vision", tags=["jarvis-vision"])


@router.get("/status")
async def api_vision_status():
    return vision_engine.status()


@router.post("/config")
async def api_vision_config(request: Request):
    body = await request.json()
    return vision_engine.configure(camera_enabled=body.get("camera_enabled"))


@router.post("/presence")
async def api_vision_presence(request: Request):
    body = await request.json()
    return vision_engine.update_presence(
        present=bool(body.get("present", True)),
        work_minutes=body.get("work_minutes"),
        ambient_lux=body.get("ambient_lux"),
    )


@router.post("/analyze-frame")
async def api_vision_analyze(request: Request):
    body = await request.json() if await request.body() else {}
    try:
        return vision_engine.analyze_frame(
            image_base64=body.get("image_base64"),
            use_camera=bool(body.get("use_camera", False)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/gesture")
async def api_vision_gesture(request: Request):
    body = await request.json()
    try:
        return vision_engine.handle_gesture(
            gesture=str(body.get("gesture") or ""),
            confidence=float(body.get("confidence") if body.get("confidence") is not None else 0.95),
        )
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

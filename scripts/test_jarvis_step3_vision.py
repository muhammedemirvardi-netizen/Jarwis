"""Step 3 Test Suite: Spatial Awareness, Fatigue/Mood & Gesture Control."""

from __future__ import annotations

import base64
import io
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jarvis_vision import VisionAwarenessEngine
import main_link


def _sample_png_b64() -> str:
    img = Image.new("RGB", (32, 32), color=(30, 30, 30))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class TestJarvisVision(unittest.TestCase):
    def test_unit_presence_fatigue_frame_and_gestures(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = VisionAwarenessEngine(root=Path(tmp))

            # Privacy gate test
            blocked = eng.analyze_frame(use_camera=True)
            self.assertFalse(blocked["success"])
            self.assertTrue(blocked["blocked"])

            # Away -> Present welcome greeting
            eng.update_presence(False)
            back = eng.update_presence(True, work_minutes=210, ambient_lux=20)
            self.assertTrue(back["success"])
            self.assertIn("Hoş geldiniz efendim", back["greeting"])
            self.assertGreaterEqual(back["fatigue_score"], 70)
            self.assertEqual(back["mood"], "tired")
            self.assertIsNotNone(back["recommendation"])

            # Frame analysis
            frame_res = eng.analyze_frame(image_base64=_sample_png_b64())
            self.assertTrue(frame_res["success"])
            self.assertEqual(frame_res["source"], "uploaded_frame")
            self.assertEqual(frame_res["dimensions"], {"width": 32, "height": 32})
            self.assertEqual(frame_res["ambient_condition"], "low_light")

            # Gesture mapping
            g = eng.handle_gesture("swipe_left", confidence=0.98)
            self.assertEqual(g["hud_action"], "rotate_hologram_left")

    def test_api_vision_endpoints(self):
        client = TestClient(main_link.app)
        st = client.get("/api/jarvis/vision/status")
        self.assertEqual(st.status_code, 200)
        self.assertTrue(st.json()["success"])

        cfg = client.post("/api/jarvis/vision/config", json={"camera_enabled": False})
        self.assertEqual(cfg.status_code, 200)
        self.assertFalse(cfg.json()["camera_enabled"])

        pres = client.post("/api/jarvis/vision/presence", json={"present": True, "work_minutes": 45})
        self.assertEqual(pres.status_code, 200)
        self.assertEqual(pres.json()["presence"], "present")

        frm = client.post("/api/jarvis/vision/analyze-frame", json={"image_base64": _sample_png_b64()})
        self.assertEqual(frm.status_code, 200)
        self.assertTrue(frm.json()["success"])

        ges = client.post("/api/jarvis/vision/gesture", json={"gesture": "palm_open", "confidence": 0.91})
        self.assertEqual(ges.status_code, 200)
        self.assertEqual(ges.json()["hud_action"], "barge_in_stop")


if __name__ == "__main__":
    unittest.main(verbosity=2)

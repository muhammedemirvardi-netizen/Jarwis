"""Step 6 Test Suite: Hologram HUD Aggregator, Command Router & Static Assets."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import main_link


class TestJarvisHud(unittest.TestCase):
    def test_hud_state_commands_and_assets(self):
        client = TestClient(main_link.app)

        # Static HUD assets & index.html integration
        html = client.get("/")
        self.assertEqual(html.status_code, 200)
        self.assertIn("jarvis-hud-overlay", html.text)
        self.assertIn("/jarvis_hud.css", html.text)
        self.assertIn("/jarvis_hud.js", html.text)

        self.assertEqual(client.get("/jarvis_hud.css").status_code, 200)
        self.assertEqual(client.get("/jarvis_hud.js").status_code, 200)

        # Aggregated HUD state
        state = client.get("/api/jarvis/hud/state")
        self.assertEqual(state.status_code, 200)
        body = state.json()
        self.assertTrue(body["success"])
        for key in ("protocol", "radar", "vision", "memory", "iot", "dialogue"):
            self.assertIn(key, body)

        # Natural-language HUD commands
        for cmd, expected_sub in (
            ("brifing ver", "memory"),
            ("savaş protokolü başlat", "protocols"),
            ("odayı loş yap", "iot"),
            ("radar tara", "radar"),
            ("barge", "workshop.barge_in"),
        ):
            res = client.post("/api/jarvis/hud/command", json={"command": cmd})
            self.assertEqual(res.status_code, 200)
            payload = res.json()
            self.assertTrue(payload["success"])
            self.assertEqual(payload["subsystem"], expected_sub)


if __name__ == "__main__":
    unittest.main(verbosity=2)

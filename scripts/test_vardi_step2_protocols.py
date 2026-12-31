"""Step 2 Test Suite: Proactive Self-Healing, Security Radar & Protocols."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vardi_protocols import VardiProtocolManager
import main_link


class TestVardiProtocols(unittest.TestCase):
    def test_unit_self_heal_radar_and_protocols(self):
        with tempfile.TemporaryDirectory() as tmp:
            mgr = VardiProtocolManager(root=Path(tmp))

            heal = mgr.self_heal(dry_run=True)
            self.assertTrue(heal["success"])
            self.assertIn("ram_percent", heal)
            self.assertIn("cpu_percent", heal)

            radar = mgr.scan_radar(strict=True)
            self.assertTrue(radar["success"])
            self.assertIn(radar["radar_status"], {"CLEAR", "ELEVATED", "ALERT"})
            self.assertGreaterEqual(len(radar["drives"]), 1)

            res = mgr.activate_protocol("combat", dry_run=False)
            self.assertTrue(res["success"])
            self.assertEqual(res["active_protocol"], "combat")
            self.assertTrue(mgr.status()["dnd_enabled"])

            stealth = mgr.activate_protocol("stealth", dry_run=False)
            self.assertEqual(stealth["active_protocol"], "stealth")
            self.assertTrue(mgr.status()["privacy_shield"])

    def test_api_protocols_endpoints(self):
        client = TestClient(main_link.app)
        self.assertEqual(client.get("/api/vardi/protocols/status").status_code, 200)
        lst = client.get("/api/vardi/protocols/list")
        self.assertEqual(lst.status_code, 200)
        self.assertGreaterEqual(len(lst.json()["items"]), 5)

        act = client.post("/api/vardi/protocols/activate", json={"protocol": "workshop", "dry_run": True})
        self.assertEqual(act.status_code, 200)
        self.assertTrue(act.json()["success"])

        heal = client.post("/api/vardi/protocols/self-heal", json={"dry_run": True})
        self.assertEqual(heal.status_code, 200)
        self.assertTrue(heal.json()["success"])

        radar = client.get("/api/vardi/protocols/radar?strict=false")
        self.assertEqual(radar.status_code, 200)
        self.assertTrue(radar.json()["success"])

        bad = client.post("/api/vardi/protocols/activate", json={"protocol": "nonexistent"})
        self.assertEqual(bad.status_code, 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)

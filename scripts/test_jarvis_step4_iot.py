"""Step 4 Test Suite: Smart Home IoT, Wake-on-LAN & Seamless Handoff."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jarvis_iot import JarvisIoTHub, build_wol_packet
import main_link


class TestJarvisIoT(unittest.TestCase):
    def test_unit_iot_wol_and_handoff(self):
        pkt = build_wol_packet("AA:BB:CC:DD:EE:FF")
        self.assertEqual(len(pkt), 102)
        self.assertEqual(pkt[:6], b"\xff" * 6)

        with tempfile.TemporaryDirectory() as tmp:
            hub = JarvisIoTHub(root=Path(tmp))
            dev = hub.control_device("light.workshop_main", state_val="on", brightness=30)
            self.assertTrue(dev["success"])
            self.assertEqual(dev["device"]["brightness"], 30)

            scene = hub.run_scene("dim_room")
            self.assertTrue(scene["success"])
            self.assertIn("loş moda", scene["voice_ack"].lower())

            ho = hub.create_handoff(
                source_device="mobile",
                target_device="desktop",
                context_title="Jarwis-Api Geliştirme",
                workspace_path="c:/Users/User/Desktop/Jarwis-Api",
                eta_minutes=10,
                wake_mac="AA:BB:CC:DD:EE:FF",
                dry_run_wol=True,
            )
            self.assertTrue(ho["success"])
            self.assertEqual(ho["handoff"]["wol"]["packet_bytes"], 102)

    def test_api_iot_endpoints(self):
        client = TestClient(main_link.app)
        self.assertEqual(client.get("/api/jarvis/iot/status").status_code, 200)

        cfg = client.post("/api/jarvis/iot/ha/config", json={"enabled": False, "url": "http://homeassistant.local:8123"})
        self.assertEqual(cfg.status_code, 200)

        ctrl = client.post("/api/jarvis/iot/device/control", json={"entity_id": "climate.workshop_ac", "state": "cool", "temperature": 21})
        self.assertEqual(ctrl.status_code, 200)
        self.assertEqual(ctrl.json()["device"]["temperature"], 21.0)

        scn = client.post("/api/jarvis/iot/scene", json={"scene": "workshop_bright"})
        self.assertEqual(scn.status_code, 200)

        wol = client.post("/api/jarvis/iot/wol", json={"mac_address": "11-22-33-44-55-66", "dry_run": True})
        self.assertEqual(wol.status_code, 200)
        self.assertEqual(wol.json()["packet_bytes"], 102)

        ho = client.post("/api/jarvis/iot/handoff", json={"source_device": "mobile", "target_device": "desktop", "context_title": "Test Oturumu"})
        self.assertEqual(ho.status_code, 200)
        self.assertTrue(ho.json()["success"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

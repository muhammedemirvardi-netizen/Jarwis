"""Step 5 Test Suite: Workshop Co-Pilot, Deep Research & Barge-in."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jarvis_workshop import WorkshopCopilotEngine
import main_link


SAMPLE_BUGGY_CODE = """
def run_loop():
    while True:
        x = eval("1+1")
"""


class TestJarvisWorkshop(unittest.TestCase):
    def test_unit_inspect_research_and_barge_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = WorkshopCopilotEngine(root=Path(tmp))

            insp = eng.inspect_code(SAMPLE_BUGGY_CODE, filename="worker.py")
            self.assertTrue(insp["success"])
            self.assertGreaterEqual(insp["issue_count"], 2)
            types = {f["type"] for f in insp["findings"]}
            self.assertIn("infinite_loop_risk", types)
            self.assertIn("unsafe_execution", types)

            res = eng.deep_research("jarvis memory protocol", include_web=False, workspace_root=ROOT)
            self.assertTrue(res["success"])
            self.assertEqual(len(res["report"]["bullets"]), 5)

            spk = eng.start_speech("Sistem taraması başlatıldı.", urgency="critical")
            self.assertEqual(spk["tone"]["id"], "crisis_urgent")
            self.assertTrue(eng.dialogue_state["speaking"])

            stop = eng.barge_in("orayı geç, sadece sonucu söyle")
            self.assertTrue(stop["interrupted"])
            self.assertFalse(eng.dialogue_state["speaking"])

    def test_api_workshop_endpoints(self):
        client = TestClient(main_link.app)
        self.assertEqual(client.get("/api/jarvis/workshop/status").status_code, 200)

        insp = client.post("/api/jarvis/workshop/inspect-code", json={"code": SAMPLE_BUGGY_CODE, "filename": "test.py"})
        self.assertEqual(insp.status_code, 200)
        self.assertGreaterEqual(insp.json()["issue_count"], 2)

        res = client.post("/api/jarvis/workshop/research", json={"topic": "hologram", "include_web": False})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()["report"]["bullets"]), 5)

        spk = client.post("/api/jarvis/workshop/dialogue/speak", json={"text": "Rapor okunuyor", "context": "workshop"})
        self.assertEqual(spk.status_code, 200)
        self.assertEqual(spk.json()["tone"]["id"], "workshop_analytical")

        bi = client.post("/api/jarvis/workshop/dialogue/barge-in", json={"new_command": "dur"})
        self.assertEqual(bi.status_code, 200)
        self.assertTrue(bi.json()["interrupted"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Step 1 Test Suite: Episodic Memory & Digital Twin Engine."""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jarvis_memory import EpisodicMemoryEngine
import main_link


class TestJarvisMemory(unittest.TestCase):
    def test_unit_episodic_recall_and_linking(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = EpisodicMemoryEngine(root=Path(tmp))
            now = time.time()
            ep1 = engine.record_episode(
                title="Python asyncio hatası çözüldü",
                content="FastAPI arka plan görevindeki event loop hatasını asyncio.to_thread ile çözdük.",
                app="vscode",
                context_type="code",
                tags=["python", "asyncio", "bugfix"],
                people=["Ahmet"],
                importance=5,
                timestamp=now - 3600,
            )
            ep2 = engine.record_episode(
                title="Ahmet'e WhatsApp mesajı",
                content="Ahmet'e yarın Python projesinin demosunu göndereceğime söz verdim.",
                app="whatsapp",
                context_type="promise",
                tags=["söz", "demo", "python"],
                people=["Ahmet"],
                importance=4,
                timestamp=now - 1800,
            )
            engine.record_episode(
                title="Müzik dinleme",
                content="Spotify lo-fi playlist açıldı.",
                app="spotify",
                context_type="media",
                tags=["music"],
                importance=1,
            )

            res = engine.recall("python hatası nasıl çözüldü", limit=3)
            self.assertGreaterEqual(res["count"], 1)
            self.assertEqual(res["items"][0]["id"], ep1["id"])

            res_ahmet = engine.recall("Ahmet'e ne söz verdim", person="Ahmet")
            self.assertEqual(res_ahmet["items"][0]["id"], ep2["id"])

            rel = engine.related_episodes(ep1["id"])
            self.assertTrue(any(item["id"] == ep2["id"] for item in rel["items"]))

            engine.record_habit_event("coding", app="vscode", focus_score=0.95, mood="focused")
            engine.record_habit_event("coding", app="vscode", focus_score=0.9, mood="focused")
            twin = engine.digital_twin_profile()
            self.assertEqual(twin["dominant_mood"], "focused")
            self.assertEqual(twin["top_apps"][0]["app"], "vscode")

            briefing = engine.generate_briefing()
            self.assertTrue(briefing["success"])
            self.assertIn("efendim", briefing["spoken_summary"].lower())

    def test_api_memory_endpoints(self):
        client = TestClient(main_link.app)
        st = client.get("/api/jarvis/memory/status")
        self.assertEqual(st.status_code, 200)
        self.assertTrue(st.json()["success"])

        rec = client.post("/api/jarvis/memory/episodes", json={
            "title": "Test Epizodu",
            "content": "Jarvis Step 1 bellek testi çalıştırıldı.",
            "app": "vscode",
            "context_type": "code",
            "tags": ["test", "jarvis"],
            "people": ["Tony"],
            "importance": 4,
        })
        self.assertEqual(rec.status_code, 200)
        ep_id = rec.json()["episode"]["id"]

        recall = client.post("/api/jarvis/memory/recall", json={"query": "bellek testi"})
        self.assertEqual(recall.status_code, 200)
        self.assertGreaterEqual(recall.json()["count"], 1)

        rel = client.get(f"/api/jarvis/memory/episodes/{ep_id}/related")
        self.assertEqual(rel.status_code, 200)

        hab = client.post("/api/jarvis/memory/habits/record", json={
            "activity": "engineering",
            "app": "vscode",
            "focus_score": 0.92,
            "mood": "focused",
        })
        self.assertEqual(hab.status_code, 200)

        twin = client.get("/api/jarvis/memory/twin")
        self.assertEqual(twin.status_code, 200)
        self.assertTrue(twin.json()["success"])

        brief = client.get("/api/jarvis/memory/briefing")
        self.assertEqual(brief.status_code, 200)
        self.assertTrue(brief.json()["success"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

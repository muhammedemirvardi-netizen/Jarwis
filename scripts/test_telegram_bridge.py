"""Tests for TelegramBridge and main_link Telegram API endpoints."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import model_router
import telegram_bridge
from telegram_bridge import TelegramBridge, _extract_commands


class TestExtractCommands(unittest.TestCase):
    def test_single_fenced_command(self):
        raw = 'Hemen RAM\'i temizliyorum kanka!\n```json\n{"jarwis_command": {"module": "ram", "action": "force_clean", "params": {}}}\n```'
        clean, cmds = _extract_commands(raw)
        self.assertEqual(clean, "Hemen RAM'i temizliyorum kanka!")
        self.assertEqual(len(cmds), 1)
        self.assertEqual(cmds[0]["module"], "ram")
        self.assertEqual(cmds[0]["action"], "force_clean")

    def test_multi_commands(self):
        raw = 'İkisini de yapıyorum.\n```json\n{"jarwis_commands": [{"module": "ram", "action": "force_clean"}, {"module": "temp", "action": "clean_all"}]}\n```'
        clean, cmds = _extract_commands(raw)
        self.assertEqual(clean, "İkisini de yapıyorum.")
        self.assertEqual(len(cmds), 2)

    def test_no_command(self):
        clean, cmds = _extract_commands("Selam kanka, nasılsın?")
        self.assertEqual(clean, "Selam kanka, nasılsın?")
        self.assertEqual(cmds, [])


class TestTelegramBridge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bridge = TelegramBridge(local_base_url="http://127.0.0.1:8888", state_dir=Path(self.tmp.name))

    def tearDown(self):
        self.bridge.stop()
        self.tmp.cleanup()

    def test_pairing_and_authorization(self):
        st = self.bridge.generate_pair_code()
        code = st["pair_code"]
        self.assertEqual(len(code), 6)
        self.assertFalse(self.bridge._is_authorized("12345"))

        # Wrong code fails
        self.assertFalse(self.bridge._try_pair("12345", "000000", {"username": "tester"}))
        self.assertFalse(self.bridge._is_authorized("12345"))

        # Valid code succeeds
        self.assertTrue(self.bridge._try_pair("12345", code, {"username": "tester", "first_name": "Ali"}))
        self.assertTrue(self.bridge._is_authorized("12345"))

        # Code is consumed
        self.assertEqual(self.bridge.status()["pair_code"], "")

        # Unpair removes authorization
        self.bridge.unpair_chat("12345")
        self.assertFalse(self.bridge._is_authorized("12345"))

    def test_unauthorized_message_blocked(self):
        sent = []
        self.bridge.send_text = lambda cid, txt, **kw: sent.append((cid, txt))
        self.bridge._handle_update({"message": {"chat": {"id": 999}, "from": {"username": "stranger"}, "text": "/ram"}})
        self.assertEqual(len(sent), 1)
        self.assertIn("eşleştirilmedi", sent[0][1])

    def test_authorized_ai_command_dispatch(self):
        st = self.bridge.generate_pair_code()
        self.bridge._try_pair("555", st["pair_code"], {"username": "owner"})

        sent = []
        posted = []
        self.bridge.send_text = lambda cid, txt, **kw: sent.append((cid, txt))
        self.bridge._send_chat_action = lambda cid, act="typing": None
        self.bridge._local_get = lambda path, timeout=10: {"ram_percent": 50}

        def fake_post(path, payload, timeout=30):
            posted.append((path, payload))
            return {"success": True, "stdout": "C:\\Users\\Owner", "stderr": "", "code": 0, "duration_ms": 12}

        self.bridge._local_post = fake_post

        ai_reply = (
            "Hemen bakıyorum kanka!\n"
            '```json\n{"jarwis_command": {"module": "system", "action": "run_shell", "params": {"command": "pwd"}}}\n```'
        )
        with patch("telegram_bridge.generate_text", return_value=ai_reply):
            self.bridge._process_authorized_message("555", "hangi klasördeyiz?")

        self.assertEqual(len(posted), 1)
        self.assertEqual(posted[0][0], "/api/system/shell")
        self.assertTrue(posted[0][1]["allow_dangerous"])
        self.assertTrue(any("C:\\Users\\Owner" in msg for _, msg in sent))

    def test_authorized_photo_vision_and_command(self):
        st = self.bridge.generate_pair_code()
        self.bridge._try_pair("555", st["pair_code"], {"username": "owner"})
        sent = []
        self.bridge.send_text = lambda cid, txt, **kw: sent.append((cid, txt))
        self.bridge._send_chat_action = lambda cid, act="typing": None

        with (
            patch("telegram_bridge._tg_download_file", return_value=b"\xff\xd8\xff\xe0fakejpeg"),
            patch("telegram_bridge.generate_vision", return_value="Ekranda bir hata penceresi var kanka."),
        ):
            self.bridge._process_authorized_photo("555", "file_123", "bu ne?")

        self.assertTrue(any("hata penceresi" in msg for _, msg in sent))


class TestModelRouterAndVisionSpeed(unittest.TestCase):
    def setUp(self):
        model_router.reset_model_health()

    def tearDown(self):
        model_router.reset_model_health()

    def test_health_cache_reorders_candidates(self):
        initial = model_router.gemini_candidates("auto-smart", "", "", "ekran görüntüsü", "vision")
        first = initial[0]
        second = initial[1]

        model_router.mark_model_failed(first, 404)
        model_router.mark_model_succeeded(second, "vision")

        updated = model_router.gemini_candidates("auto-smart", "", "", "ekran görüntüsü", "vision")
        self.assertEqual(updated[0], second)
        self.assertEqual(updated[-1], first)

    def test_screen_pilot_fast_capture(self):
        from PIL import Image
        from screen_pilot import ScreenPilot

        sp = ScreenPilot()
        fake_img = Image.new("RGB", (1920, 1080), color=(30, 40, 50))
        with patch("screen_pilot.ImageGrab.grab", return_value=fake_img):
            cap = sp.capture(delay_sec=0)
        self.assertTrue(cap.get("success"))
        self.assertEqual(cap.get("image_mime"), "image/jpeg")
        self.assertEqual(cap.get("width"), 1440)
        self.assertEqual(cap.get("height"), 810)
        self.assertGreater(cap.get("bytes", 0), 0)


class TestMainLinkTelegramEndpoints(unittest.TestCase):
    def test_endpoints(self):
        from fastapi.testclient import TestClient
        import main_link

        with TestClient(main_link.app) as client:
            r = client.get("/api/integrations/telegram/status")
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.json().get("available"))

            r_pair = client.post("/api/integrations/telegram/pair")
            self.assertEqual(r_pair.status_code, 200)
            self.assertEqual(len(r_pair.json().get("pair_code", "")), 6)


if __name__ == "__main__":
    unittest.main()

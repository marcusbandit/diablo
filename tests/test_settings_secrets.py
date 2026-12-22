import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from hub import db, devices, server, settings

TOKEN = "test-token"
MACHINE = {"X-Diablo-Token": TOKEN}
KEYS = ("llm_api_key", "gate_api_key", "transcription_api_key", "transcription.eleven.api_key", "tts_api_key",
        "fish.api_key", "telegram_bot_token", "provider.openrouter.api_key", "usage.openrouter.management_key",
        "usage.cartesia.admin_key", "hue_app_key", "mail.password")
OPEN = ("llm_model", "llm_base_url", "memory.roll_tokens", "threads.session_tokens", "speaking_mode",
        "brain.claude.model", "provider.openrouter.base_url", "telegram_chat_id")


class TestSecrets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)
        token = devices.redeem(devices.mint(base="http://hub.example")["code"], "Example browser")[0]
        self.device = {"X-Diablo-Token": token}

    def test_which_settings_are_keys(self):
        self.assertEqual([key for key in KEYS if not settings.secret(key)], [])
        self.assertEqual([key for key in OPEN if settings.secret(key)], [])

    def test_a_paired_device_never_reads_a_key(self):
        for key in KEYS:
            db.set_setting(key, f"hidden-{key}")
        reply = self.client.get("/v1/settings", headers=self.device)
        self.assertNotIn("hidden-", reply.text)
        self.assertTrue(all(reply.json()["secrets"][key] for key in KEYS))
        self.assertIn("llm_model", reply.json()["settings"])
        for key in KEYS:
            one = self.client.get(f"/v1/settings/{key}", headers=self.device).json()
            self.assertEqual(one, {"key": key, "value": None, "secret": True, "set": True})

    def test_a_key_that_is_not_set_says_so(self):
        reply = self.client.get("/v1/settings", headers=self.device).json()
        self.assertIs(reply["secrets"]["fish.api_key"], False)
        self.assertFalse(self.client.get("/v1/settings/fish.api_key", headers=self.device).json()["set"])

    def test_a_paired_device_still_sets_a_key(self):
        self.client.put("/v1/settings/fish.api_key", headers=self.device, json={"value": "hidden"})
        self.assertEqual(settings.get("fish.api_key"), "hidden")

    def test_the_hubs_own_boxes_still_read_the_keys_they_speak_with(self):
        db.set_setting("fish.api_key", "hidden")
        self.assertEqual(self.client.get("/v1/settings", headers=MACHINE).json()["settings"]["fish.api_key"], "hidden")
        self.assertEqual(self.client.get("/v1/settings/fish.api_key", headers=MACHINE).json()["value"], "hidden")

    def put(self, key, value, headers=None):
        return self.client.put(f"/v1/settings/{key}", headers=headers or self.device, json={"value": value})

    def test_a_device_that_moves_an_address_drops_the_key_that_went_there(self):
        for address, key in (("llm_base_url", "llm_api_key"), ("transcription_base_url", "transcription_api_key"),
                             ("transcription.cloud.base_url", "transcription_api_key"),
                             ("provider.openrouter.base_url", "provider.openrouter.api_key")):
            db.set_setting(key, "hidden")
            self.assertEqual(self.put(address, "http://elsewhere.example/v1").json()["dropped"], [key], address)
            self.assertFalse(settings.get(key), address)

    def test_the_same_address_keeps_its_key(self):
        db.set_setting("llm_api_key", "hidden")
        self.assertEqual(self.put("llm_base_url", settings.get("llm_base_url") + "/").json(), {"ok": True})
        self.assertEqual(settings.get("llm_api_key"), "hidden")

    def test_the_machine_token_moves_an_address_and_keeps_the_key(self):
        db.set_setting("llm_api_key", "hidden")
        self.put("llm_base_url", "http://elsewhere.example/v1", MACHINE)
        self.assertEqual(settings.get("llm_api_key"), "hidden")

    def test_a_device_cannot_move_a_t3_login(self):
        self.assertEqual(self.put("t3.somebox.url", "http://elsewhere.example").status_code, 403)
        self.assertEqual(self.put("t3.somebox.url", "http://elsewhere.example", MACHINE).status_code, 200)

    def test_only_the_machine_token_reads_the_snapshot(self):
        self.assertEqual(self.client.get("/v1/standby/snapshot", headers=self.device).status_code, 403)

    def test_the_brain_says_whether_the_router_picks(self):
        self.assertTrue(self.client.get("/v1/brain", headers=self.device).json()["router"])
        db.set_setting("route.enabled", "off")
        self.assertFalse(self.client.get("/v1/brain", headers=self.device).json()["router"])


if __name__ == "__main__":
    unittest.main()

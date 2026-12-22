import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx
from fastapi.testclient import TestClient

from hub import brainlist, components, db, devices, keys, llm, server, settings, settingsinfo, sttbackends, usage

TOKEN = "test-token"
KEY = "made-up-key-1"


class Service:
    """Every provider at once: takes the keys in good, and keeps what it was asked."""

    def __init__(self, *good):
        self.good, self.asked, self.down, self.body = good, [], False, ""

    def get(self, url, headers=None, params=None, timeout=None):
        if self.down:
            raise httpx.ConnectError(f"no route with {headers}")
        sent = " ".join((headers or {}).values())
        self.asked.append((url, sent))
        good = any(key in sent for key in self.good)
        return httpx.Response(200 if good else 401, request=httpx.Request("GET", url), json={"data": [], "error": self.body})


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        components.forget()
        self.addCleanup(components.forget)
        self.service = Service(KEY)
        config = mock.Mock(return_value={"hub_token": TOKEN})
        for target, name, value in ((server, "get_config", config), (devices, "get_config", config),
                                    (httpx, "get", self.service.get), (usage, "reread", mock.Mock())):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def call(self, method, path, status=200, **body):
        answer = self.client.request(method, path, headers={"X-Diablo-Token": TOKEN}, **({"json": body} if body else {}))
        self.assertEqual(answer.status_code, status, answer.text)
        return answer.json()

    def key(self, sid):
        return next(row for row in self.call("GET", "/v1/keys")["keys"] if row["id"] == sid)


class TestKeys(Case):
    def test_a_good_key_is_stored_and_never_answered(self):
        answer = self.call("PUT", "/v1/keys/openai", key=f"  {KEY}\n")
        self.assertEqual(settings.get("provider.openai.api_key"), KEY)
        self.assertNotIn(KEY, json.dumps(answer))
        self.assertTrue(self.key("openai")["set"])

    def test_a_refused_key_leaves_the_old_one(self):
        self.call("PUT", "/v1/keys/openai", key=KEY)
        answer = self.call("PUT", "/v1/keys/openai", 400, key="made-up-key-2")
        self.assertNotIn("made-up-key-2", json.dumps(answer))
        self.assertEqual(settings.get("provider.openai.api_key"), KEY)

    def test_a_service_that_is_down_stores_nothing_and_leaks_nothing(self):
        self.service.down = True
        answer = self.call("PUT", "/v1/keys/fish", 502, key=KEY)
        self.assertNotIn(KEY, json.dumps(answer))
        self.assertEqual(settings.get("fish.api_key"), "")

    def test_every_service_checks_before_it_stores(self):
        for service in keys.services():
            with self.subTest(service.id):
                self.call("PUT", f"/v1/keys/{service.id}", 400, key="made-up-key-2")
                self.assertFalse(settings.get(service.key))
                self.call("PUT", f"/v1/keys/{service.id}", key=KEY)
                self.assertEqual(settings.get(service.key), KEY)
                self.assertIn(KEY, self.service.asked[-1][1])

    def test_openrouter_is_checked_where_only_a_good_key_answers(self):
        self.call("PUT", "/v1/keys/openrouter", key=KEY)
        self.assertTrue(self.service.asked[-1][0].endswith("/key"))

    def test_a_cartesia_key_also_picks_cartesia(self):
        self.call("PUT", "/v1/keys/cartesia", key=KEY)
        self.assertEqual(settings.get("tts_provider"), "cartesia")
        self.call("DELETE", "/v1/keys/cartesia")
        self.assertEqual((settings.get("tts_provider"), settings.get("tts_api_key")), ("none", ""))

    def test_a_new_address_never_gets_the_old_key(self):
        settings.set_setting("llm_api_key", KEY)
        self.call("PUT", "/v1/keys/default", 400, address="https://models.example.com/v1")
        self.assertNotIn(KEY, self.service.asked[-1][1])
        self.assertEqual(settings.get("llm_api_key"), KEY)
        self.service.good = ("made-up-key-2",)
        self.call("PUT", "/v1/keys/default", address="https://models.example.com/v1", key="made-up-key-2")
        self.assertEqual(settings.get("llm_api_key"), "made-up-key-2")
        self.assertEqual(settings.get("llm_base_url"), "https://models.example.com/v1")

    def test_the_old_key_is_gone_before_the_address_moves(self):
        settings.set_setting("llm_api_key", KEY)
        order = []
        real = settings.set_setting
        with mock.patch.object(settings, "set_setting", lambda key, value: (order.append((key, value)), real(key, value))):
            keys._write({"llm_base_url": "https://models.example.com/v1", "llm_api_key": "made-up-key-2"})
        self.assertLess(order.index(("llm_api_key", "")), order.index(("llm_base_url", "https://models.example.com/v1")))

    def test_a_server_of_his_own_comes_and_goes(self):
        self.call("PUT", "/v1/keys/workshop", 404, key=KEY)
        self.call("PUT", "/v1/keys/workshop", address="http://models.example.com:8000/v1/", key=KEY)
        row = self.key("workshop")
        self.assertEqual((row["address"], row["can_remove"]), ("http://models.example.com:8000/v1", True))
        self.assertIn("workshop", [row.id for row in brainlist.providers()])
        self.call("DELETE", "/v1/keys/workshop")
        self.assertNotIn("workshop", [row.id for row in brainlist.providers()])
        self.assertEqual(settings.get("provider.workshop.api_key"), "")

    def test_a_new_server_never_takes_the_place_of_another(self):
        self.call("PUT", "/v1/keys/default", key=KEY)
        self.service.good = ("",)
        self.call("PUT", "/v1/keys/3090-box", address="http://models.example.com:8000/v1", new=True)
        before = settings.get_all()
        for taken in ("default", "ollama", "openai", "claude", "fish", "3090-box"):
            self.call("PUT", f"/v1/keys/{taken}", 409, address="http://other.example.com/v1", new=True)
        self.assertEqual(settings.get_all(), before)
        self.call("DELETE", "/v1/keys/3090-box")
        self.call("PUT", "/v1/keys/3090-box", address="http://models.example.com:8000/v1", new=True)

    def test_a_server_that_needs_no_key(self):
        self.service.good = ("",)
        self.call("PUT", "/v1/keys/workshop", address="http://models.example.com:8000/v1")
        self.call("PUT", "/v1/keys/workshop", address="http://models.example.com:8000/v1")
        self.assertTrue(self.key("workshop")["keyless"])
        self.assertEqual(llm.resolve_brain("workshop|example")[:2], ("http://models.example.com:8000/v1", ""))
        with self.assertRaises(llm.LLMError):
            llm.resolve_brain("openai|example")

    def test_addresses_that_are_none(self):
        for address in ("models.example.com", "file:///etc/hosts", "https://me:secret@example.com", "https://example.com/?a=1",
                        "https://:hush@example.com/v1", "http://[bad", "https://example.com/v1?", "http://example.com:port/v1"):
            with self.subTest(address):
                self.call("PUT", "/v1/keys/workshop", 400, address=address, key=KEY)
        self.call("PUT", "/v1/keys/openai", 400, address="https://models.example.com/v1", key=KEY)
        self.call("PUT", "/v1/keys/fish", 400, address="https://models.example.com/v1", key=KEY)
        self.assertEqual(self.service.asked, [])

    def test_what_answers_him_keeps_its_key(self):
        settings.set_setting("brain.backend", "api")
        settings.set_setting("brain.api.provider", "openai")
        settings.set_setting("provider.openai.api_key", KEY)
        self.call("DELETE", "/v1/keys/openai", 409)
        self.assertEqual(settings.get("provider.openai.api_key"), KEY)

    def test_a_body_that_cannot_be_read_is_not_repeated(self):
        for body in ({"json": {"key": [KEY]}}, {"content": json.dumps({"key": KEY})}):
            answer = self.client.put("/v1/keys/openai", headers={"X-Diablo-Token": TOKEN, "Content-Type": "text/plain"} if "content" in body
                                     else {"X-Diablo-Token": TOKEN}, **body)
            self.assertEqual(answer.status_code, 422)
            self.assertNotIn(KEY, answer.text)

    def test_a_transcription_key_is_checked_where_it_is_used(self):
        settings.set_setting("transcription.cloud.base_url", "https://stt.example.com/v1")
        settings.set_setting("transcription.cloud.api_key", "made-up-key-2")
        self.call("PUT", "/v1/keys/transcription", key=KEY)
        self.assertEqual(self.service.asked[-1][0], "https://stt.example.com/v1/models")
        self.assertEqual(self.key("transcription")["name"], "stt.example.com")
        self.assertEqual(sttbackends.backend("cloud")["api_key"], KEY)

    def test_a_key_is_not_stored_when_its_address_moved_during_the_check(self):
        real = self.service.get

        def slow(url, **kwargs):
            settings.moved_by_device("transcription_base_url", "https://elsewhere.example.com/v1")
            return real(url, **kwargs)

        with mock.patch.object(httpx, "get", slow):
            self.call("PUT", "/v1/keys/transcription", 409, key=KEY)
        self.assertFalse(settings.get("transcription_api_key"))

    def test_the_openai_voice_keeps_its_key_apart_from_cartesia(self):
        settings.set_setting("tts_provider", "openai")
        self.call("PUT", "/v1/keys/cartesia", key=KEY)
        self.assertEqual((self.key("cartesia")["name"], settings.get("tts_provider")), ("OpenAI voice", "openai"))
        self.assertTrue(self.service.asked[-1][0].startswith("https://api.openai.com/"))
        self.call("DELETE", "/v1/keys/cartesia")
        self.assertEqual((self.key("cartesia")["name"], settings.get("tts_provider")), ("Cartesia", "none"))

    def test_two_providers_never_share_an_address(self):
        self.call("PUT", "/v1/keys/workshop", 409, address=settings.get("llm_base_url"), key=KEY)
        self.assertFalse(settings.get("provider.workshop.base_url"))

    def test_a_server_something_points_at(self):
        self.call("PUT", "/v1/keys/workshop", address="http://models.example.com:8000/v1", key=KEY)
        settings.set_setting("brain.api.provider", "workshop")
        settings.set_setting("brain.fallback", "workshop|example")
        self.call("DELETE", "/v1/keys/workshop", 409)
        settings.set_setting("brain.fallback", "off")
        self.call("DELETE", "/v1/keys/workshop")
        self.assertEqual(llm.provider(), llm.DEFAULT_PROVIDER)

    def test_only_with_a_token(self):
        for method, path in (("GET", "/v1/keys"), ("PUT", "/v1/keys/fish"), ("DELETE", "/v1/keys/fish"),
                             ("GET", "/v1/settings-info"), ("PUT", "/v1/settings-info/voice.intro")):
            self.assertEqual(self.client.request(method, path, json={"value": "on"}).status_code, 403)


class TestSettings(Case):
    def row(self, key, query=""):
        return next(row for row in self.call("GET", "/v1/settings-info" + query)["settings"] if row["key"] == key)

    def test_the_rows_come_as_they_are_stored(self):
        rows = self.call("GET", "/v1/settings-info")
        self.assertEqual({row["group"] for row in rows["settings"]}, {group["id"] for group in rows["groups"]})
        self.assertIs(self.row("ears.barge")["value"], True)
        self.assertIs(self.row("autoship.enabled")["value"], True)
        self.assertEqual(self.row("ears.silence_s")["high"], 10)

    def test_every_setting_is_described_and_no_key_is_shown(self):
        settings.set_setting("fish.api_key", KEY)
        answer = self.call("GET", "/v1/settings-info?all=true")
        self.assertNotIn(KEY, json.dumps(answer))
        self.assertLessEqual(set(settings.DEFAULTS), {row["key"] for row in answer["settings"]})
        fish = self.row("fish.api_key", "?all=true")
        self.assertEqual((fish["secret"], fish["set"], "value" in fish), (True, True, False))
        self.assertEqual(self.row("brain.claude.effort", "?all=true")["type"], "choice")

    def test_every_default_is_a_value_its_row_takes(self):
        for row in settingsinfo.ROWS:
            with self.subTest(row.key):
                settingsinfo.checked(row.key, settings.DEFAULTS.get(row.key, "on"))

    def test_a_switch_is_stored_as_on_or_off(self):
        self.assertIs(self.call("PUT", "/v1/settings-info/ears.barge", value="0")["value"], False)
        self.assertEqual(settings.get("ears.barge"), "off")

    def test_values_a_row_does_not_take(self):
        for key, value in (("voice.intro", "maybe"), ("ears.silence_s", "60"), ("ears.silence_s", "nan"),
                           ("proactive.daily_cap", "two"), ("proactive.daily_cap", "2.5"),
                           ("proactive.night", "25:00-09:00"), ("tts.order", "fish")):
            with self.subTest(f"{key} {value}"):
                self.call("PUT", f"/v1/settings-info/{key}", 400, value=value)
        self.call("PUT", "/v1/settings-info/fish.api_key", 404, value=KEY)

    def test_a_voice_with_no_key_is_not_ready(self):
        ready = {option["label"]: option["ready"] for option in self.row("transcription.backends")["options"]}
        self.assertEqual(ready, {"On your computer": False, "Groq": False, "ElevenLabs": False})
        settings.set_setting("transcription.local.api_key", KEY)
        settings.set_setting("transcription.local.base_url", "http://models.example.com:9000/v1")
        settings.set_setting("transcription.cloud.api_key", KEY)
        ready = {option["label"]: option["ready"] for option in self.row("transcription.backends")["options"]}
        self.assertEqual(ready, {"On your computer": True, "Groq": True, "ElevenLabs": False})


if __name__ == "__main__":
    unittest.main()

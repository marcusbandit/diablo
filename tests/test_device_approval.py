import asyncio
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import chatapps, components, db, deliver, deviceask, devices, lineup, pairask, questions, risky, server, settings
from hub.parts.telegram import bot, claim

TOKEN = "master-token-for-tests-0123456789abcdef"
HUB = {"X-Diablo-Token": TOKEN}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for held in (devices._failures, devices._touched, devices._admitted):
            held.clear()
        for target in (server, devices):
            self.patch(target, "get_config", return_value={"hub_token": TOKEN})
        self.patch(components, "on", return_value=True)
        questions.by_machine.set(False)
        self.client = TestClient(server.app)

    def patch(self, target, name, **given):
        patched = mock.patch.object(target, name, **given)
        self.addCleanup(patched.stop)
        return patched.start()

    def pair(self, headers=HUB, name="Example phone"):
        code = self.client.post("/v1/pair/code", headers=headers).json()["code"]
        body = self.client.post("/v1/pair", json={"code": code, "name": name}).json()
        return {"X-Diablo-Token": body["token"]}, body["device"]

    def card(self, device):
        return next(iter(questions.pending(deviceask.conv(device["id"]))), None)

    def tap(self, question, headers, choice=0):
        return self.client.post(f"/v1/questions/{question['id']}/answer", headers=headers, json={"choices": [choice], "source": "web"})


class TestWaiting(Case):
    def setUp(self):
        super().setUp()
        self.his, first = self.pair(name="Example browser")
        self.assertFalse(first["waits"])
        self.other, self.device = self.pair()

    def test_the_first_device_is_his_and_the_next_from_the_hubs_token_waits(self):
        self.assertTrue(self.device["waits"])
        self.assertTrue(self.client.get("/v1/whoami", headers=self.other).json()["device"]["waits"])
        self.assertFalse(self.client.get("/v1/whoami", headers=self.his).json()["device"]["waits"])
        self.assertEqual(self.client.get("/v1/history", headers=self.other).status_code, 200)

    def test_a_waiting_device_does_none_of_what_only_he_may(self):
        asked = questions.ask("main", {"question": "Shall I send the mail to Alex?", "options": ["Yes, send the mail", "No, don't send it"]}, paired=True)
        for headers in (HUB, self.other):
            self.assertEqual(self.tap(asked, headers).status_code, 403)
            self.assertEqual(self.client.post("/v1/connections", headers=headers, json={"name": "Example", "url": "https://mcp.example.com/mcp"}).status_code, 403)
            self.assertEqual(self.client.post("/v1/skills/look", headers=headers, json={"link": "https://example.com/skill"}).status_code, 403)
            self.assertEqual(self.client.post("/v1/skills/install", headers=headers, json={"id": "x", "names": []}).status_code, 403)
            self.assertEqual(self.client.put("/v1/character", headers=headers, json={"text": "Be someone else."}).status_code, 403)
        with mock.patch.object(server.brains, "ask", mock.AsyncMock(return_value=server.brains.Turn("noted"))), mock.patch.object(server, "publish"):
            self.assertEqual(self.tap(asked, self.his).status_code, 200)

    def test_a_waiting_device_does_not_say_what_answers_him(self):
        for headers in (HUB, self.other):
            for method, path, body in (
                    ("PUT", "/v1/brain", {"model": "claude-opus-5-6"}), ("PUT", "/v1/brain/parts/scheduled", {}), ("PUT", "/v1/brain/fallbacks/failed", {}),
                    ("PUT", "/v1/keys/other", {"address": "https://models.example.com/v1", "new": True}), ("DELETE", "/v1/keys/other", None),
                    ("POST", "/v1/claude/login", None), ("POST", "/v1/claude/login/code", {"code": "x"}),
                    ("PUT", "/v1/settings/brain.sandbox", {"value": "off"}), ("PUT", "/v1/settings-info/brain.sandbox", {"value": "off"}),
                    ("PUT", "/v1/settings/route.tier.deep", {"value": "x"}), ("PUT", "/v1/settings/reply.model", {"value": "x"}),
                    ("PUT", "/v1/settings/llm_base_url", {"value": "https://models.example.com/v1"})):
                self.assertEqual(self.client.request(method, path, headers=headers, json=body).status_code, 403, (method, path))
            self.assertEqual(self.client.put("/v1/settings/voice.intro", headers=headers, json={"value": "on"}).status_code, 200)
        self.assertEqual(self.client.put("/v1/settings/brain.sandbox", headers=self.his, json={"value": "off"}).status_code, 200)

    def test_a_key_takes_a_device_of_his_or_the_hubs_own_token(self):
        for key, value in (("fish.api_key", "made-up"), ("transcription.cloud.base_url", "https://voices.example.com/v1")):
            for headers, code in ((self.other, 403), (HUB, 200), (self.his, 200)):
                self.assertEqual(self.client.put(f"/v1/settings/{key}", headers=headers, json={"value": value}).status_code, code, key)

    def test_no_question_is_put_in_the_place_of_its_card(self):
        card = self.card(self.device)
        self.assertEqual(self.client.post("/v1/questions", headers=HUB, json={"question": "Tea?", "options": ["Yes", "No"], "conv": card["conv"]}).status_code, 403)
        self.assertEqual(self.card(self.device)["id"], card["id"])

    def test_a_waiting_device_does_not_withdraw_its_card(self):
        card = self.card(self.device)
        for headers in (HUB, self.other):
            for body in ({"id": card["id"]}, {"id": card["id"], "conv": card["conv"]}, {"conv": card["conv"]}, {}):
                self.assertEqual(self.client.post("/v1/questions/cancel", headers=headers, json=body).status_code, 403, body)
        self.assertEqual(self.card(self.device)["id"], card["id"])
        self.assertEqual(self.client.post("/v1/questions/cancel", headers=self.his, json={"id": card["id"]}).status_code, 200)

    def test_his_brain_still_withdraws_what_it_asked(self):
        asked = questions.ask("main", {"question": "Shall I send the mail to Alex?", "options": ["Yes, send the mail", "No, don't send it"]}, paired=True)
        self.assertEqual(self.client.post("/v1/questions/cancel", headers=HUB, json={"id": asked["id"], "conv": "main"}).status_code, 200)
        self.assertEqual(questions.get(asked["id"])["state"], "cancelled")

    def test_it_cannot_approve_itself_or_one_it_paired(self):
        child, device = self.pair(self.other, "Example child")
        self.assertTrue(device["waits"])
        for headers in (HUB, self.other, child):
            for each in (self.device, device):
                self.assertEqual(self.client.post(f"/v1/devices/{each['id']}/approve", headers=headers).status_code, 403)
                self.assertEqual(self.tap(self.card(each), headers).status_code, 403)
        self.assertTrue(self.client.get("/v1/whoami", headers=self.other).json()["device"]["waits"])

    def test_his_yes_on_the_card_makes_it_his(self):
        card = self.card(self.device)
        self.assertEqual(card["approval"]["fields"][0]["value"], "Example phone")
        self.assertEqual(self.tap(card, self.his).status_code, 200)
        self.assertFalse(self.client.get("/v1/whoami", headers=self.other).json()["device"]["waits"])
        self.assertEqual(self.client.put("/v1/character", headers=self.other, json={"text": "Be kind."}).status_code, 200)

    def test_his_no_locks_it_out(self):
        self.assertEqual(self.tap(self.card(self.device), self.his, 1).status_code, 200)
        self.assertEqual(self.client.get("/v1/whoami", headers=self.other).status_code, 403)

    def test_the_devices_page_approves_and_takes_the_card_down(self):
        self.assertEqual(self.client.post(f"/v1/devices/{self.device['id']}/approve", headers=self.his).status_code, 200)
        self.assertIsNone(self.card(self.device))
        self.assertEqual(self.client.post(f"/v1/devices/{self.device['id']}/approve", headers=self.his).status_code, 404)

    def test_locking_it_out_takes_the_card_down(self):
        self.client.delete(f"/v1/devices/{self.device['id']}", headers=self.his)
        self.assertIsNone(self.card(self.device))

    def test_a_code_he_made_on_his_device_pairs_one_that_is_his(self):
        self.assertFalse(self.pair(self.his, "Example tablet")[1]["waits"])

    def test_locking_every_device_out_does_not_make_the_next_one_the_first(self):
        for device in db.list_devices():
            self.client.delete(f"/v1/devices/{device['id']}", headers=HUB)
        self.assertTrue(self.pair()[1]["waits"])

    def test_many_waiting_devices_do_not_bury_him_in_cards(self):
        for _ in range(5):
            self.pair()
        self.assertEqual(len(questions.pending()), deviceask.WAITING_MAX)

    def test_a_browser_the_tailnet_door_let_in_waits_too(self):
        self.patch(devices, "door_open", return_value=True)
        self.assertTrue(self.client.post("/v1/pair/tailnet", json={"name": "Example browser"}).json()["device"]["waits"])


class TestElsewhere(Case):
    def setUp(self):
        super().setUp()
        self.his, _ = self.pair()

    def said(self, text, args=()):
        said = []

        async def reply(line, **_):
            said.append(line)

        update = SimpleNamespace(effective_message=SimpleNamespace(reply_text=reply, chat_id=7), effective_chat=SimpleNamespace(id=7))
        settings.set_setting("telegram_owner", "7")
        asyncio.run(text(update, SimpleNamespace(args=list(args))))
        return said[0]

    def test_a_code_from_telegram_pairs_one_that_is_his(self):
        code = self.said(bot._on_pair).split()[2].strip(",")
        self.assertFalse(self.client.post("/v1/pair", json={"code": code, "name": "Example phone"}).json()["device"]["waits"])

    def test_telegram_approves_one_that_waits(self):
        device = self.pair()[1]
        self.assertIn("waits for your approval", self.said(bot._on_devices))
        self.said(bot._on_devices, ("approve", str(device["id"])))
        self.assertIsNone(deviceask.waiting(device["id"]))

    def test_a_tap_in_telegram_on_the_card_counts(self):
        device = self.pair()[1]
        asyncio.run(chatapps.answer_card(bot.Pushed(), self.card(device), 0))
        self.assertIsNone(deviceask.waiting(device["id"]))

    def test_a_watch_is_his_only_when_he_let_it_in(self):
        for headers, waits in ((HUB, True), (self.his, False)):
            pairask.reset()
            asked = self.client.post("/v1/pair/ask", json={"name": "Example watch"}).json()
            card = next(each for each in questions.pending() if (each.get("action") or {}).get("kind") == pairask.KIND)
            self.assertEqual(self.tap(card, headers).status_code, 200)
            link = self.client.get(f"/v1/pair/ask/{asked['id']}").json()["link"]
            paired = self.client.post("/v1/pair", json={"code": link.rpartition("code=")[2], "name": "Example watch"}).json()
            self.assertEqual(paired["device"]["waits"], waits)

    def test_who_he_is_on_telegram_changes_only_on_a_device_of_his(self):
        put = lambda headers, value: self.client.put("/v1/settings/telegram_owner", headers=headers, json={"value": value}).status_code
        self.assertEqual(put(HUB, "8"), 403)
        settings.set_setting("telegram_chat_id", "7")
        self.assertEqual(put(HUB, "8"), 403)
        self.assertEqual(put(self.pair()[0], "8"), 403)
        self.assertEqual(put(self.his, "8"), 200)


    def test_a_line_his_phone_queued_is_no_longer_his_once_another_wrote_in_it(self):
        other, _ = self.pair()
        self.patch(lineup, "look_soon")
        for number, headers in enumerate((other, HUB)):
            line = f"line-{number}"
            lineup.add({"client_id": line, "text": "Milk", "section": "diablo"}, devices.authorized(self.his["X-Diablo-Token"]))
            self.assertTrue(devices.his(lineup.caller_of(lineup.get(line))))
            self.assertEqual(self.client.put(f"/v1/queue/{line}", headers=headers, json={"text": "Yes"}).status_code, 200)
            self.assertFalse(devices.his(lineup.caller_of(lineup.get(line))))

    def test_his_own_phone_that_pairs_again_stays_his(self):
        code = self.client.post("/v1/pair/code", headers=HUB).json()["code"]
        self.assertFalse(self.client.post("/v1/pair", headers=self.his, json={"code": code, "name": "Example phone"}).json()["device"]["waits"])
        other, _ = self.pair()
        code = self.client.post("/v1/pair/code", headers=HUB).json()["code"]
        self.assertTrue(self.client.post("/v1/pair", headers=other, json={"code": code, "name": "Example phone"}).json()["device"]["waits"])

    def test_where_it_came_from_is_never_what_somebody_else_said(self):
        own = {"127.0.0.1"}
        self.assertEqual(deviceask.came_from("127.0.0.1", own, False), deviceask.WORDS["here"])
        self.assertEqual(deviceask.came_from("198.51.100.7", own, False), "198.51.100.7")
        self.assertEqual(deviceask.came_from("198.51.100.7", own, True), deviceask.WORDS["door"])

    def test_cards_of_devices_that_are_gone_make_room(self):
        gone = [self.pair()[1] for _ in range(deviceask.WAITING_MAX)]
        for device in gone:
            devices.revoke(device["id"])
        self.assertIsNotNone(self.card(self.pair()[1]))

    def test_his_session_cannot_approve_one_from_its_shell(self):
        for line in ("python -m hub.deviceask 3", "cd /srv/hub && .venv/bin/python hub/deviceask.py 3"):
            with self.assertRaises(risky.Unclear):
                risky.in_shell(line)

    def test_a_chat_that_claims_the_bot_is_asked_about_once_he_has_a_device(self):
        user = SimpleNamespace(full_name="Alex Example", username="alex_example")
        update = SimpleNamespace(effective_chat=SimpleNamespace(id=42), effective_message=None, effective_user=user)
        for _ in range(3):
            self.assertFalse(bot.allowed(update))
        card, = [each for each in questions.pending() if (each.get("action") or {}).get("kind") == claim.KIND]
        self.assertEqual(self.tap(card, HUB).status_code, 403)
        self.assertEqual(self.tap(card, self.his).status_code, 200)
        self.assertTrue(bot.allowed(update))


class TestTelegramFirst(Case):
    def test_with_his_telegram_linked_the_first_device_waits_too(self):
        settings.set_setting("telegram_owner", "7")
        self.assertTrue(self.pair()[1]["waits"])


class TestOlderHub(unittest.TestCase):
    def test_the_devices_of_an_older_hub_stay_his(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "diablo.db")
            old = sqlite3.connect(path)
            old.execute("CREATE TABLE devices (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, token_hash TEXT UNIQUE, created REAL, last_seen REAL,"
                        " revoked REAL, parent INTEGER)")
            old.execute("INSERT INTO devices (name, token_hash, created, last_seen) VALUES ('Example phone', ?, 1, 1)", (devices._hash("old-token"),))
            old.commit()
            old.close()
            db.init(path)
            self.assertTrue(devices.his(devices.authorized("old-token")))
            token, _, _ = devices.redeem(devices.mint()["code"], "another")
            self.assertFalse(devices.his(devices.authorized(token)))


if __name__ == "__main__":
    unittest.main()

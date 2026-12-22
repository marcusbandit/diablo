"""Web addresses that start a standing order (hub/parts/orders/hooks.py): who may call one, what it starts, and what it never does."""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import components, db, devices, server, settings
from hub.parts.connections import keyring
from hub.parts.orders import authority, hookroutes, hooks, orders, store
from hub.parts.reminders import schedules
from tests.test_orders import HEADERS, TOKEN, Case

KEY = "a-key-for-signing-calls"


class Hooked(Case):
    def setUp(self):
        super().setUp()
        hooks._called.clear()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        keys = mock.patch.dict(os.environ, {"DIABLO_CONNECTION_KEYS": str(Path(folder.name) / "keys" / "connections.json")})
        keys.start()
        self.addCleanup(keys.stop)
        self.patch(components, "main_hub", lambda: True)
        self.patch(devices, "get_config", lambda: {"hub_token": TOKEN})
        self.patch(devices, "https_url", lambda: "https://hub.example.com")
        self.client = TestClient(server.app)
        code = devices.mint()["code"]
        self.paired = {"X-Diablo-Token": self.client.post("/v1/pair", json={"code": code, "name": "Alex phone"}).json()["token"]}
        self.hook = self.made("Doorbell")
        self.path = self.address(self.hook["id"])

    def made(self, name):
        return self.client.post("/v1/hooks", json={"name": name}, headers=self.paired).json()["hook"]

    def address(self, number):
        found = self.client.get(f"/v1/hooks/{number}/address", headers=self.paired).json()["address"]
        self.assertTrue(found.startswith("https://hub.example.com/h/"))
        return found.removeprefix("https://hub.example.com")

    def bell(self, **more):
        return self.order(kind="web.hook", text="Tell me who is there", filters={"hook": "Doorbell"}, may=[], **more)

    def call(self, body=None, status=200, path=None, **headers):
        raw = body if isinstance(body, bytes) else json.dumps(body if body is not None else {"title": "Somebody is at the door"}).encode()
        answer = self.client.post(path or self.path, content=raw, headers={"content-type": "application/json", **headers})
        self.assertEqual(answer.status_code, status, answer.text)
        return answer

    def states(self, number=1):
        return [call["state"] for call in hooks.public(hooks.the(number))["calls"]]

    def sign(self, raw, key=KEY):
        return hmac.new(key.encode(), raw, hashlib.sha256).hexdigest()


class Calling(Hooked):
    def wait(self):
        """The runs a call started go on the loop of the test client; the row is there before it answers."""
        return schedules.history(-1)

    def test_a_call_starts_the_order_that_waits_on_it_with_its_name_as_the_cause(self):
        self.bell()
        self.assertEqual(self.call().json(), {"ok": True})
        self.assertEqual([run["because"] for run in self.wait()], ["Doorbell: Somebody is at the door"])
        self.assertEqual(self.states(), ["taken"])

    def test_it_needs_no_token_and_gives_nothing_away(self):
        self.bell()
        self.call(path="/h/not-an-address", status=404)
        self.assertEqual(self.client.get(self.path).status_code, 405)
        shown = self.client.get("/v1/hooks", headers=self.paired).text
        self.assertNotIn(self.path.removeprefix("/h/"), shown)
        with db.read() as conn:
            self.assertNotIn(self.path.removeprefix("/h/"), str([tuple(row) for row in conn.execute("SELECT * FROM order_hooks")]))
        self.assertNotIn(self.path.removeprefix("/h/"), json.dumps(settings.get_all()))
        self.assertTrue(keyring.leaks({"text": f"it is {self.path}"}))

    def test_another_address_starts_nothing(self):
        self.bell()
        other = self.made("Oven")
        self.call(path=self.address(other["id"]))
        self.assertEqual(self.wait(), [])
        self.assertEqual(self.states(other["id"]), ["unused"])

    def test_the_same_call_again_is_one_event(self):
        self.bell()
        self.call()
        self.call()
        self.call({"title": "One"}, **{"x-github-delivery": "7"})
        self.call({"title": "Two"}, **{"x-github-delivery": "7"})
        self.assertEqual(len(self.wait()), 2)

    def test_any_body_is_data(self):
        self.bell()
        for body in (b"", b"plain words", b"[1, 2]", b"\xff\xfe", b"[" * 5000):
            self.call(body)
        self.call(b"who=postman&door=front", **{"content-type": "application/x-www-form-urlencoded"})
        self.assertIn("Doorbell: postman", [run["because"] for run in self.wait()])

    def test_a_cut_emoji_and_a_deep_nest_are_only_odd_words(self):
        self.call(b'{"title": "bell \\ud83d"}')
        self.bell()
        self.call(b'{"title": "bell \\ud83d", "n": 2}')
        self.assertEqual([run["because"] for run in self.wait()], ["Doorbell: bell ?"])
        with mock.patch.object(hooks.finding, "text", side_effect=[RecursionError, "deep"]):
            self.call({"title": "Deep"})
        self.assertEqual(self.states()[0], "taken")

    def test_calls_past_the_cap_leave_nothing_behind(self):
        self.bell(cap=1)
        for number in range(6):
            self.call({"number": number})
        with db.read() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM order_seen").fetchone()[0], 0)

    def test_too_much_is_turned_away(self):
        self.bell()
        self.call(b"x" * (hooks.BODY_BYTES + 1), status=413)
        for number in range(hooks.A_MINUTE):
            self.call({"number": number})
        self.call(status=429)
        self.assertEqual((self.states()[0], len(hooks.public(hooks.the(1))["calls"])), ("busy", hooks.CALLS_SHOWN))
        self.assertIn("large", [row["state"] for row in self.rows()])

    def rows(self):
        with db.read() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM order_calls")]

    def test_bodies_that_never_end_hold_up_only_their_own_address(self):
        self.made("Oven")
        hookroutes.reading[1] = hooks.READS_AT_ONCE
        self.addCleanup(hookroutes.reading.clear)
        self.call(status=429)
        self.assertEqual(self.states(), ["busy"])
        self.call(path=self.address(2))
        self.assertEqual(dict(hookroutes.reading), {1: hooks.READS_AT_ONCE})

    def test_guessing_is_slowed_down(self):
        for number in range(hooks.STRANGERS):
            self.call(path=f"/h/guess-{number}", status=404)
        self.call(path="/h/one-more", status=429)
        self.call()

    def test_a_deleted_address_is_gone(self):
        self.bell()
        self.assertEqual(self.client.delete("/v1/hooks/1", headers=self.paired).status_code, 200)
        self.call(status=404)
        self.assertEqual((hooks.kept(1), self.wait()), ({}, []))


class Signing(Hooked):
    def setUp(self):
        super().setUp()
        self.client.put("/v1/hooks/1/key", json={"key": KEY}, headers=self.paired)
        self.raw = json.dumps({"title": "Somebody is at the door"}).encode()

    def test_a_bad_signature_is_a_401_and_starts_nothing(self):
        self.bell()
        self.call(self.raw, status=401)
        self.call(self.raw, status=401, **{"x-hub-signature-256": f"sha256={self.sign(self.raw, 'another key')}"})
        self.call(self.raw + b" ", status=401, **{"x-signature": self.sign(self.raw)})
        self.assertEqual((schedules.history(-1), self.states()), ([], ["signature"]))

    def test_bad_ones_never_keep_a_good_one_out(self):
        for _ in range(hooks.A_MINUTE + 1):
            self.call(self.raw, status=401)
        self.call(self.raw, **{"x-signature": self.sign(self.raw)})
        self.call(path=self.address(self.made("Oven")["id"]))

    def test_old_ones_sent_again_never_keep_a_new_one_out(self):
        for number in range(hooks.A_MINUTE + 1):
            self.call(self.raw, **{"x-signature": self.sign(self.raw), "x-request-id": str(number)})
        self.call(self.raw, status=429, **{"x-signature": self.sign(self.raw), "x-request-id": "once more"})
        self.call(b"new", **{"x-signature": self.sign(b"new")})

    def test_a_body_is_known_for_good_and_at_every_address_with_that_key(self):
        self.bell()
        other = self.made("Oven")
        self.client.put(f"/v1/hooks/{other['id']}/key", json={"key": KEY}, headers=self.paired)
        self.order(kind="web.hook", text="Look at the oven", filters={"hook": "Oven"})
        self.call(self.raw, **{"x-signature": self.sign(self.raw), "x-request-id": "1"})
        store.prune(time.time() + 10 * store.KEEP_S)
        self.call(self.raw, **{"x-signature": self.sign(self.raw), "x-request-id": "2"})
        self.call(self.raw, path=self.address(other["id"]), **{"x-signature": self.sign(self.raw)})
        self.assertEqual([store.get(number)["newest"]["proven"] for number in (1, 2)], [False, False])

    def test_an_old_body_with_the_number_of_a_new_call_does_not_swallow_it(self):
        self.bell()
        for raw, number in ((self.raw, "7"), (self.raw, "8"), (b"new", "8")):
            self.call(raw, **{"x-signature": self.sign(raw), "idempotency-key": number})
        self.assertEqual((len(schedules.history(-1)), store.get(1)["newest"]["proven"]), (3, True))

    def test_bad_ones_in_turn_leave_the_good_ones_in_the_list(self):
        self.call(self.raw, **{"x-signature": self.sign(self.raw)})
        for _ in range(5):
            self.call(self.raw, status=401)
            self.call(b"x" * (hooks.BODY_BYTES + 1), status=413)
        self.assertEqual(sorted(self.states()), ["large", "signature", "unused"])

    def test_one_that_half_failed_starts_no_order_twice(self):
        self.bell()
        tell = hooks.happened.tell

        async def half(event):
            await tell(event)
            return False
        good = {"x-signature": self.sign(self.raw)}
        with mock.patch.object(hooks.happened, "tell", half):
            self.call(self.raw, status=503, **good)
        self.call(self.raw, **good)
        self.assertEqual((len(schedules.history(-1)), store.get(1)["newest"]["proven"]), (1, True))

    def test_one_sent_again_is_not_vouched_for(self):
        self.bell()
        proven = []
        for number in range(3):
            self.call(self.raw, **{"x-signature": self.sign(self.raw), "x-request-id": str(number)})
            proven.append(store.get(1)["newest"]["proven"])
        self.assertEqual((proven, len(schedules.history(-1))), ([True, False, False], 3))

    def test_a_call_on_its_way_while_the_address_goes_is_nothing(self):
        self.bell()
        hook = hooks.the(1)
        hooks.delete(1)
        self.assertEqual(asyncio.run(hooks.take(hook, self.raw, {})), "gone")
        self.assertEqual(schedules.history(-1), [])

    def test_no_setting_reads_or_changes_a_key(self):
        for token in (HEADERS, self.paired):
            self.assertNotIn(KEY, self.client.get("/v1/settings", headers=token).text)
        self.client.put("/v1/settings/orders.hook.1.key", json={"value": "mine"}, headers=HEADERS)
        self.call(self.raw, status=401, **{"x-signature": self.sign(self.raw, "mine")})

    def test_a_good_one_starts_it_and_counts_as_proven(self):
        self.order(kind="web.hook", text="Look into it", filters={"hook": "Doorbell"}, may=[{"do": "start_work", "to": "kettle"}])
        self.call(self.raw, **{"x-hub-signature-256": f"sha256={self.sign(self.raw)}"})
        event = store.get(1)["newest"]
        self.assertTrue(event["proven"])
        self.assertTrue(authority.may_start(store.get(1), event, "kettle"))
        self.assertFalse(authority.may_start(store.get(1), {**event, "proven": False}, "kettle"))

    def test_the_test_is_signed_too(self):
        self.bell()
        answer = self.client.post("/v1/hooks/1/test", headers=self.paired)
        self.assertEqual((answer.json(), len(schedules.history(-1))), ({"state": "taken"}, 1))


class Tending(Hooked):
    def test_only_a_device_of_his_makes_or_changes_one(self):
        new = self.client.post("/v1/pair", json={"code": devices.mint()["code"], "name": "Another phone"}).json()["token"]
        for method, path in (("POST", "/v1/hooks"), ("GET", "/v1/hooks/1/address"), ("PUT", "/v1/hooks/1/key"), ("POST", "/v1/hooks/1/test"), ("DELETE", "/v1/hooks/1")):
            with self.subTest(path):
                self.assertEqual(self.client.request(method, path, json={"name": "Oven", "key": ""}, headers=HEADERS).status_code, 403)
                self.assertEqual(self.client.request(method, path, json={"name": "Oven", "key": ""}).status_code, 403)
                self.assertEqual(self.client.request(method, path, json={"name": "Oven", "key": ""}, headers={"X-Diablo-Token": new}).status_code, 403)

    def test_names_are_told_apart(self):
        self.assertEqual(self.client.post("/v1/hooks", json={"name": "doorbell"}, headers=self.paired).status_code, 409)
        self.assertEqual(self.client.post("/v1/hooks", json={"name": "  "}, headers=self.paired).status_code, 400)
        with self.assertRaises(schedules.Problem):
            self.order(kind="web.hook", filters={"hook": "Window"}, may=[])

    def test_an_order_can_choose_from_the_addresses(self):
        field = next(each for each in orders.triggers() if each["kind"] == "web.hook")["fields"][0]
        self.assertEqual(field["options"], [["Doorbell", "Doorbell"]])

    def test_the_log_of_requests_never_holds_an_address(self):
        record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("198.51.100.7:1", "POST", self.path, "1.1", 200), None)
        self.assertTrue(hookroutes.Unsaid().filter(record))
        self.assertNotIn(self.path, record.getMessage())
        secret = self.path.removeprefix("/h/")
        for path in (f"//h/{secret}", f"/%68/{secret}", f"/h%2F{secret}"):
            record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "%s", (path,), None)
            hookroutes.Unsaid().filter(record)
            self.assertNotIn(secret, record.getMessage())

    def test_a_name_never_reads_as_an_address_at_another(self):
        self.assertEqual(self.made("me@ci")["name"], "me ci")


del Case

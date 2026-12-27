"""A part that is off: every route of it gives the same reply, and it takes no part in a turn."""

import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import components, db, deliver, devices, parts, questions, server, settings

REAL_COMPONENTS = True
TOKEN = "test-token"
ROUTED = [part for part in parts.PARTS if part.routes or part.open_routes]


def called(path):
    """A path as somebody calls it: a word in place of every name in it."""
    return re.sub(r"\{(\w+)(:\w+)?\}", "1", path)


def routes(part):
    """(method, path) of each of its routes, as somebody calls them."""
    routers = [part.load(ref) for ref in (part.routes, part.open_routes) if ref]
    return [(method, called(route.path)) for router in routers for route in router.routes
            for method in sorted(route.methods - {"HEAD"})]


class TestOff(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "hub.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app, headers={"X-Diablo-Token": TOKEN})

    def switch(self, part_id, to="off"):
        db.set_setting(f"components.{part_id}", to)
        components.forget()

    def test_every_route_of_every_part_says_it_is_off(self):
        self.assertGreater(len(ROUTED), 10)
        for part in ROUTED:
            self.switch(part.id)
            for method, path in routes(part):
                if path in map(called, part.kept):
                    continue
                with self.subTest(part=part.id, route=f"{method} {path}"):
                    reply = self.client.request(method, path)
                    self.assertEqual(reply.status_code, 404)
                    self.assertEqual(reply.headers["X-Diablo-Off"], part.id)
                    self.assertEqual(reply.json(), {"detail": f"{part.title} is switched off on this hub (setting components.{part.id})."})
            self.switch(part.id, "on")

    def test_a_stranger_learns_nothing_of_what_is_off(self):
        self.switch("meals")
        reply = self.client.get("/v1/meals", headers={"X-Diablo-Token": "wrong"})
        self.assertEqual((reply.status_code, "X-Diablo-Off" in reply.headers), (403, False))

    def test_one_that_is_on_answers(self):
        self.assertEqual(self.client.get("/v1/meals").status_code, 200)

    def test_what_sets_a_part_up_answers_before_it_is_on(self):
        self.assertFalse(components.on("phone"))
        self.assertIn("not set up", self.client.get("/v1/phone/commands").json()["detail"])
        self.assertEqual(self.client.post("/v1/phone/report", json={"battery": 50}).status_code, 200)
        self.assertTrue(components.on("phone"))
        self.assertEqual(self.client.get("/v1/phone/commands").status_code, 200)

    def test_the_paths_that_set_a_part_up_are_its_own(self):
        for part in parts.PARTS:
            self.assertLessEqual({*part.setup, *part.kept}, {route.path for ref in (part.routes, part.open_routes) if ref for route in part.load(ref).routes}, part.id)

    def test_a_standby_answers_from_its_copy(self):
        self.switch("meals")
        with mock.patch("hub.duty.is_standby", return_value=True), mock.patch("hub.duty.allowed", return_value=True):
            self.assertEqual(self.client.get("/v1/meals").status_code, 200)

    def test_it_takes_no_part_in_a_turn(self):
        hue = components.BY_ID["hue"]
        room = hue.load(hue.hooks["room now"])
        with mock.patch.dict(settings.DEFAULTS, {"hue_bridge_ip": "198.51.100.7", "hue_app_key": "key"}):
            components.forget()
            self.assertIn(room, parts.hooks("room now"))
            self.switch("hue")
            self.assertNotIn(room, parts.hooks("room now"))

    def test_no_line_of_his_reaches_it(self):
        before = parts.replies()
        self.switch("workout")
        workout = components.BY_ID["workout"]
        gone = [workout.load(reply.run) for reply in workout.replies]
        self.assertTrue(gone)
        self.assertEqual(parts.replies(), [run for run in before if run not in gone])

    def test_no_part_is_asked_while_the_hub_loads(self):
        """What is asked then is answered before the settings can be read, and stays that way until the next start."""
        asked = ("from hub import components, parts; import sys; found = []; parts.running = lambda part: bool(found.append(part)) or True; "
                 "import hub.agent, hub.mcp_server, hub.server; sys.exit(', '.join(sorted(set(found))) or 0)")
        done = subprocess.run([sys.executable, "-c", asked], capture_output=True, text=True, cwd=Path(__file__).resolve().parent.parent)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])

    def test_the_models_of_his_wake_word_reach_the_hub_before_a_phone_does(self):
        self.assertFalse(components.on("phone"))
        with mock.patch("hub.parts.phone.wakepack.put", return_value={"name": "diablo.onnx"}) as put:
            self.client.put("/v1/wake/diablo.onnx", content=b"model")
        self.assertTrue(put.called)

    def test_the_standby_hands_over_what_it_kept_of_a_part_that_is_off(self):
        self.switch("artifacts")
        self.assertEqual(self.client.post("/v1/artifacts/take", json={"artifact": {}}).status_code, 400)

    def test_a_card_waits_for_the_part_that_carries_it_out(self):
        card = deliver.choice("act-1", "Mail", "Shall I send the mail to Alex?", ("Send", "No, don't send it"), {"kind": "mail", "id": 7})
        self.switch("mail")
        reply = self.client.post(f"/v1/questions/{card['id']}/answer", json={"choices": [0]})
        self.assertEqual((reply.status_code, reply.json()["detail"]), (409, components.off_reason("mail")))
        self.assertEqual(questions.get(card["id"])["state"], "pending")

    def test_what_it_watched_is_still_watched(self):
        self.switch("t3")
        t3 = components.BY_ID["t3"]
        for name in ("watch", "watches", "card held", "let go"):
            self.assertIn(t3.load(t3.hooks[name]), parts.hooks(name), name)

    def test_a_standby_stands_in_for_what_only_the_main_hub_has(self):
        self.assertFalse(components.running("phone"))
        with mock.patch("hub.duty.is_standby", return_value=True):
            self.assertTrue(components.running("phone"))
            self.switch("phone")
            self.assertFalse(components.running("phone"))
            self.assertTrue(components.running("parcels"))
            self.switch("mail")
            self.assertFalse(components.running("parcels"))

    def test_settings_that_cannot_be_read_turn_nothing_on_or_off(self):
        self.switch("meals")
        self.client.post("/v1/phone/report", json={"battery": 50})
        before = components.states()
        with mock.patch.object(db, "get_setting", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertIs(components.states(fresh=True), before)
        real = db.get_setting
        for lost in ("telegram_bot_token", "fish.api_key"):
            with mock.patch.object(db, "get_setting", side_effect=lambda key: real(key) if key != lost else 1 / 0):
                self.assertIs(components.states(fresh=True), before, lost)
        self.assertEqual((components.on("phone"), components.on("meals")), (True, False))

    def test_what_it_stored_stays_right(self):
        health = components.BY_ID["health"]
        self.switch("health")
        self.assertIn(health.load(health.hooks["rows replaced"]), parts.hooks("rows replaced"))


if __name__ == "__main__":
    unittest.main()

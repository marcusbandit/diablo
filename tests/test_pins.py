import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, devices, events, sections, server, settings

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


class TestPins(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.sent = []
        publish = mock.patch.object(events, "publish", side_effect=self.sent.append)
        publish.start()
        self.addCleanup(publish.stop)
        self.client = TestClient(server.app)
        self.first = db.add_message("web", "user", "The code for the gate is on the note", {"section": "diablo"})
        self.second = db.add_message("telegram", "assistant", "Table for two at noon", {"persona": "milim"})
        self.sent.clear()

    def pin(self, message_id):
        return self.client.put(f"/v1/pins/{message_id}", headers=HEADERS)

    def pins(self, **params):
        return self.client.get("/v1/pins", params=params, headers=HEADERS).json()["pins"]

    def test_a_token_is_needed(self):
        for call in (self.client.get("/v1/pins"), self.client.put(f"/v1/pins/{self.first}"), self.client.delete(f"/v1/pins/{self.first}")):
            self.assertEqual(call.status_code, 403)
        self.assertEqual(self.pins(), [])

    def test_the_newest_pin_comes_first_whatever_the_message_age(self):
        self.assertEqual(self.pin(self.second).json(), {"id": self.second, "pinned": True})
        self.pin(self.first)
        found = self.pins()
        self.assertEqual([p["id"] for p in found], [self.first, self.second])
        self.assertEqual((found[1]["section"], found[1]["persona"], found[1]["text"]), ("diablo", "milim", "Table for two at noon"))

    def test_pinning_twice_keeps_the_first_time_and_tells_nobody_again(self):
        self.pin(self.first)
        since = self.pins()[0]["pinned"]
        self.pin(self.first)
        self.assertEqual(self.pins()[0]["pinned"], since)
        self.assertEqual(self.sent, [{"kind": "pins", "id": self.first, "on": True}])

    def test_unpinning_takes_the_pin_and_keeps_the_message(self):
        self.pin(self.first)
        self.assertEqual(self.client.delete(f"/v1/pins/{self.first}", headers=HEADERS).json(), {"id": self.first, "pinned": False})
        self.assertEqual(self.pins(), [])
        self.assertIsNotNone(db.get_message(self.first))
        self.assertEqual(self.client.delete(f"/v1/pins/{self.first}", headers=HEADERS).status_code, 200)

    def test_a_message_no_room_shows_cannot_be_pinned(self):
        elsewhere = db.add_message("api", "assistant", "An old web chat", {"chat": "c1"})
        for message_id in (elsewhere, 10_000_000):
            self.assertEqual(self.pin(message_id).status_code, 404)
        self.assertEqual(self.pins(), [])

    def test_a_room_lists_its_own(self):
        other = db.add_message("web", "user", "Twenty push-ups", {"section": "workout"})
        self.pin(self.first)
        self.pin(other)
        self.assertEqual([p["id"] for p in self.pins(section="workout")], [other])

    def test_a_withdrawn_message_is_left_out(self):
        old = db.add_message("web", "user", "At noon", {"section": "diablo", "superseded_by": self.first})
        self.pin(old)
        self.pin(self.first)
        self.assertEqual([p["id"] for p in self.pins()], [self.first])

    def test_a_deleted_room_hides_its_pins_until_it_is_back(self):
        self.pin(self.first)
        with mock.patch.object(sections, "live", return_value=None):
            self.assertEqual(self.pins(), [])
        self.assertEqual(len(self.pins()), 1)

    def test_a_broken_setting_reads_as_no_pins(self):
        for value in ("[1]", "nonsense", '{"x": 1, "4": "y"}'):
            settings.set_setting("chat.pins", value)
            self.assertEqual(self.pins(), [])


if __name__ == "__main__":
    unittest.main()

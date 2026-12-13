import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, devices, events, server

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


class TestReadMarks(unittest.TestCase):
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
        self.ids = [db.add_message("phone", "assistant", f"line {n}", {"section": "diablo"}) for n in range(3)]
        self.sent.clear()

    def read(self, message_id, section="diablo"):
        return self.client.post("/v1/read", json={"section": section, "id": message_id}, headers=HEADERS)

    def marks(self):
        return self.client.get("/v1/read", headers=HEADERS).json()["read"]

    def test_nothing_is_read_at_first(self):
        self.assertEqual(self.marks(), {})

    def test_reading_moves_forward_and_tells_the_other_devices(self):
        self.assertEqual(self.read(self.ids[1]).json(), {"section": "diablo", "id": self.ids[1]})
        self.assertEqual(self.marks(), {"diablo": self.ids[1]})
        self.assertEqual(self.sent, [{"kind": "read", "section": "diablo", "id": self.ids[1]}])

    def test_an_older_position_changes_nothing_and_stays_quiet(self):
        self.read(self.ids[2])
        self.sent.clear()
        self.assertEqual(self.read(self.ids[0]).json()["id"], self.ids[2])
        self.assertEqual(self.sent, [])

    def test_it_never_passes_the_newest_message(self):
        self.assertEqual(self.read(10_000_000).json()["id"], self.ids[2])

    def test_sections_keep_their_own(self):
        self.read(self.ids[0])
        self.read(self.ids[1], "workout")
        self.assertEqual(self.marks(), {"diablo": self.ids[0], "workout": self.ids[1]})

    def test_bad_input_and_strangers_are_refused(self):
        self.assertEqual(self.read(self.ids[0], "nowhere").status_code, 404)
        self.assertEqual(self.read(-1).status_code, 422)
        self.assertEqual(self.client.get("/v1/read").status_code, 403)
        self.assertEqual(self.client.post("/v1/read", json={"section": "diablo", "id": 1}).status_code, 403)

    def test_a_broken_store_starts_over(self):
        db.set_setting("chat.read", "not json")
        self.assertEqual(self.marks(), {})


if __name__ == "__main__":
    unittest.main()

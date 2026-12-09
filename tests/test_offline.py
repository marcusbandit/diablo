import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import charter, db, devices, offline, server, skillbook, standby

TOKEN = "test-token"


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for module in (server, standby, devices):
            patch = mock.patch.object(module, "get_config", side_effect=lambda: {"hub_token": TOKEN})
            patch.start()
            self.addCleanup(patch.stop)
        for target, value in ((skillbook, "listing"), (offline.persona, "persona_text"), (charter, "own_words")):
            patch = mock.patch.object(target, value, return_value=[] if value == "listing" else "")
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)


class TestSnapshot(Case):
    def test_he_keeps_his_character_and_the_facts_he_was_told(self):
        db.state_fact("Alex Example likes his tea without sugar", ["food"])
        db.add_fact("Alex Example has a cat named Pixel", ["learned"])
        got = offline.snapshot(host="box-one", now=1_700_000_000)
        self.assertIn(charter.OPENING, got["prompt"])
        self.assertIn("# Your character", got["prompt"])
        self.assertIn("on box-one, because the hub could not be reached", got["prompt"])
        told = got["prompt"].index("without sugar")
        heard = got["prompt"].index("named Pixel")
        self.assertLess(told, heard)
        self.assertEqual((got["facts"], got["persona"], got["version"]), (2, "diablo", 1))
        self.assertIn("named Pixel", got["local"])
        self.assertNotIn("# Offline", got["local"])

    def test_the_local_part_carries_no_conversation(self):
        db.add_message("desktop", "user", "Alex Example asked about the fleet rollout", None)
        db.add_message("desktop", "assistant", "The rollout is on the third box", None)
        got = offline.snapshot(now=__import__("time").time())
        self.assertIn("fleet rollout", got["prompt"])
        self.assertNotIn("fleet rollout", got["local"])

    def test_nothing_that_looks_secret_goes_in(self):
        db.state_fact("The door code is 4512 and the wifi password is hunter2", ["home"])
        db.state_fact("His api key for the weather is abcdef0123456789abcdef0123456789", ["keys"])
        db.state_fact("Alex Example runs on Sundays", ["sport"])
        db.state_fact("Alex Example likes to pin the tab and keep his notes at https://example.com/a/very/long/path/to/notes", ["web"])
        got = offline.snapshot()
        self.assertNotIn("hunter2", got["prompt"])
        self.assertNotIn("abcdef0123456789", got["prompt"])
        self.assertIn("runs on Sundays", got["prompt"])
        self.assertIn("pin the tab", got["prompt"])
        self.assertEqual(got["facts"], 2)

    def test_facts_give_way_to_the_budget_newest_kept(self):
        for n in range(400):
            db.add_fact(f"Alex Example fact number {n} " + "and so on " * 8, ["learned"])
        got = offline.snapshot(chars=6000)
        self.assertLessEqual(got["chars"], 6000)
        self.assertLessEqual(len(got["local"]), 6000)
        self.assertIn("fact number 399", got["prompt"])
        self.assertEqual(got["facts"], got["prompt"].count("Alex Example fact number"))
        self.assertNotIn("fact number 0 ", got["prompt"])

    def test_the_budget_holds_even_when_the_conversation_is_long(self):
        db.state_fact("Alex Example runs on Sundays", ["sport"])
        with mock.patch.object(offline, "conversation", return_value="# The conversation so far\n\n" + "word " * 3000):
            got = offline.snapshot(chars=offline.MIN_CHARS)
        self.assertLessEqual(got["chars"], offline.MIN_CHARS)
        self.assertNotIn("word word", got["prompt"])

    def test_her_own_facts_stay_hers(self):
        db.state_fact("Milim promised a song on Fridays", ["persona/milim"])
        db.state_fact("Alex Example lives in Sometown", ["home"])
        self.assertNotIn("song on Fridays", offline.snapshot()["prompt"])
        mine = offline.snapshot("milim")
        self.assertIn("song on Fridays", mine["prompt"])
        self.assertIn(charter.MILIM_OPENING, mine["prompt"])


class TestEndpoint(Case):
    def test_only_the_machine_token_reads_it(self):
        self.assertEqual(self.client.get("/v1/offline").status_code, 403)
        device = mock.patch.object(server.devices, "authorized", return_value={"id": 3, "name": "phone"})
        with device:
            self.assertEqual(self.client.get("/v1/offline", headers={"X-Diablo-Token": "x"}).status_code, 403)
        got = self.client.get("/v1/offline?host=box-one", headers={"X-Diablo-Token": TOKEN})
        self.assertEqual(got.status_code, 200)
        self.assertIn("box-one", got.json()["prompt"])


if __name__ == "__main__":
    unittest.main()

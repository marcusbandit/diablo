import sys
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, devices, hisline, pairask, questions, server

TOKEN = "master-token-for-tests-0123456789abcdef"
HEADERS = {"X-Diablo-Token": TOKEN}


async def _allowed(question, origin):
    return True


class PairAskCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        devices._failures.clear()
        pairask.reset()
        self.addCleanup(pairask.reset)
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN, "hub_url": "http://100.64.0.1:8755"})
            config.start()
            self.addCleanup(config.stop)
        for patch in (mock.patch.object(hisline, "may_answer", _allowed),
                      mock.patch.dict("os.environ", {"DIABLO_HUB_URL": ""})):
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def ask(self, name="Pixel Watch"):
        return self.client.post("/v1/pair/ask", json={"name": name})

    def asked(self):
        response = self.ask()
        self.assertEqual(response.status_code, 200)
        return response.json()

    def question(self):
        found = [q for q in questions.pending() if (q.get("action") or {}).get("kind") == "pair_ask"]
        self.assertEqual(len(found), 1)
        return found[0]

    def state(self, ask_id):
        response = self.client.get(f"/v1/pair/ask/{ask_id}")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def tap(self, question, choice):
        response = self.client.post(f"/v1/questions/{question['id']}/answer", headers=HEADERS,
                                    json={"choices": [choice], "source": "phone"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()


class TestAsk(PairAskCase):
    def test_ask_needs_no_token_and_gives_a_match_number(self):
        out = self.asked()
        self.assertGreaterEqual(len(out["id"]), 30)
        self.assertRegex(out["match"], r"^\d{4}$")
        self.assertEqual(out["ttl"], devices.CODE_TTL_S)
        self.assertAlmostEqual(out["expires_at"], time.time() + devices.CODE_TTL_S, delta=5)
        self.assertEqual(self.state(out["id"]), {"state": "waiting"})

    def test_ask_puts_a_question_with_the_action(self):
        out = self.asked()
        question = self.question()
        self.assertEqual(question["header"], "Pair a watch")
        self.assertEqual(question["question"], f"Pair the Pixel Watch showing {out['match']}?")
        self.assertEqual([o["label"] for o in question["options"]], ["Yes, pair the watch", "No, don't pair the watch"])
        self.assertEqual(question["recommended"], 0)
        self.assertFalse(question["allow_text"])
        self.assertTrue(question["conv"].startswith("pair-ask-"))
        self.assertEqual(question["action"]["kind"], "pair_ask")
        self.assertEqual(question["action"]["decisions"], ["pair", "deny"])
        self.assertNotEqual(question["action"]["ask"], out["id"])
        self.assertNotIn(out["id"], str(question))
        self.assertAlmostEqual(question["expires"], out["expires_at"], delta=1)
        listed = self.client.get("/v1/questions", headers=HEADERS).json()["questions"]
        self.assertIn(question["id"], [q["id"] for q in listed])

    def test_a_second_ask_does_not_supersede_the_first(self):
        self.asked()
        self.asked()
        found = [q for q in questions.pending() if (q.get("action") or {}).get("kind") == "pair_ask"]
        self.assertEqual(len(found), 2)

    def test_ask_works_with_no_body_and_cleans_the_name(self):
        self.assertEqual(self.client.post("/v1/pair/ask").status_code, 200)
        self.assertEqual(self.question()["question"].split(" showing ")[0], "Pair the watch")
        pairask.reset()
        for q in questions.pending():
            questions.cancel(question_id=q["id"])
        self.ask("  Galaxy\n  Watch " + "x" * 100)
        name = self.question()["question"].split(" showing ")[0].removeprefix("Pair the ")
        self.assertTrue(name.startswith("Galaxy Watch x"))
        self.assertEqual(len(name), pairask.NAME_CHARS)


class TestAnswer(PairAskCase):
    def test_a_failed_mint_puts_the_question_back(self):
        out = self.asked()
        question = self.question()
        client = TestClient(server.app, raise_server_exceptions=False)
        with mock.patch.object(devices, "mint", side_effect=RuntimeError("database is locked")):
            response = client.post(f"/v1/questions/{question['id']}/answer", headers=HEADERS,
                                   json={"choices": [0], "source": "phone"})
        self.assertGreaterEqual(response.status_code, 500)
        self.assertEqual(self.state(out["id"]), {"state": "waiting"})
        self.assertEqual(self.question()["id"], question["id"])
        reply = self.tap(self.question(), 0)
        self.assertEqual(reply["reply"], "Paired. The watch is connecting.")
        self.assertEqual(self.state(out["id"])["state"], "approved")

    def test_approve_gives_a_link_that_pairs(self):
        out = self.asked()
        reply = self.tap(self.question(), 0)
        self.assertEqual(reply["reply"], "Paired. The watch is connecting.")
        seen = self.state(out["id"])
        self.assertEqual(seen["state"], "approved")
        self.assertTrue(seen["link"].startswith("diablo://pair?"))
        self.assertEqual(self.state(out["id"])["link"], seen["link"])
        code = urllib.parse.parse_qs(urllib.parse.urlparse(seen["link"]).query)["code"][0]
        paired = self.client.post("/v1/pair", json={"code": code, "name": "Pixel Watch"})
        self.assertEqual(paired.status_code, 200)
        self.assertEqual(self.state(out["id"]), {"state": "approved"})

    def test_deny(self):
        out = self.asked()
        reply = self.tap(self.question(), 1)
        self.assertEqual(reply["reply"], "Left the watch unpaired.")
        self.assertEqual(self.state(out["id"]), {"state": "denied"})

    def test_a_lost_request_refuses_with_a_plain_line(self):
        self.asked()
        question = self.question()
        pairask.reset()
        reply = self.tap(question, 0)
        self.assertIn("restarted", reply["reply"])

    def test_a_request_expires(self):
        out = self.asked()
        later = time.time() + devices.CODE_TTL_S + 1
        self.assertEqual(pairask.status(out["id"], now=later), {"state": "expired"})
        with self.assertRaises(LookupError):
            pairask.decide(self.question()["action"]["ask"], "pair", now=later)

    def test_an_approved_code_that_ran_out_reads_expired(self):
        out = self.asked()
        self.tap(self.question(), 0)
        with mock.patch.object(devices.time, "time", return_value=time.time() + devices.CODE_TTL_S + 5):
            self.assertEqual(pairask.status(out["id"]), {"state": "expired"})

    def test_unknown_id(self):
        self.assertEqual(self.state("not-a-real-id"), {"state": "unknown"})


class TestLimits(PairAskCase):
    def test_at_most_three_wait_at_once(self):
        for _ in range(pairask.WAITING_MAX):
            self.asked()
        response = self.ask()
        self.assertEqual(response.status_code, 429)
        self.assertIn("waiting", response.json()["detail"])

    def test_at_most_ten_an_hour(self):
        for _ in range(pairask.PER_HOUR):
            out = self.asked()
            question = [q for q in questions.pending() if (q.get("action") or {}).get("kind") == "pair_ask"][0]
            self.tap(question, 1)
            self.assertEqual(self.state(out["id"])["state"], "denied")
        response = self.ask()
        self.assertEqual(response.status_code, 429)
        self.assertIn("hour", response.json()["detail"])


if __name__ == "__main__":
    unittest.main()

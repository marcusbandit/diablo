"""His words while he is still speaking: hub/livewords.py and the events the screens follow."""

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import brains, db, devices, events, livewords, server
from hub.parts.practice import practice

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


class Words(unittest.TestCase):
    def setUp(self):
        self.sent = []
        patch = mock.patch.object(events, "publish", lambda event: self.sent.append(json.loads(json.dumps(event))))
        patch.start()
        self.addCleanup(patch.stop)
        for held in (livewords._live, livewords._closed):
            held.clear()
            self.addCleanup(held.clear)

    def states(self):
        return [(e["id"], e["state"], e["text"]) for e in self.sent if e["kind"] == livewords.KIND]


class TestUtterance(Words):
    def test_the_words_grow_and_the_final_takes_their_place(self):
        self.assertTrue(livewords.take("a", "turn on", 1, "diablo", now=10))
        self.assertTrue(livewords.take("a", "turn on the lamp", 2, "diablo", now=11))
        livewords.final("a", "Turn on the lamp.", now=12)
        self.assertEqual(self.states(), [("a", "live", "turn on"), ("a", "live", "turn on the lamp"),
                                         ("a", "final", "Turn on the lamp.")])
        self.assertEqual({e["since"] for e in self.sent}, {10})

    def test_late_words_after_the_final_are_ignored(self):
        livewords.take("a", "turn on", 1, "diablo", now=10)
        livewords.final("a", "Turn on the lamp.", now=11)
        self.assertFalse(livewords.take("a", "turn on the", 2, "diablo", now=11.1))
        livewords.stored("a")
        self.assertFalse(livewords.take("a", "turn on the", 3, "diablo", now=11.2))
        self.assertEqual([state for _, state, _ in self.states()], ["live", "final"])
        self.assertEqual(livewords.snapshot(now=11.3), [])

    def test_the_final_goes_to_the_one_the_request_is_for(self):
        livewords.take("a", "mill him turn on", 1, "diablo", now=10)
        livewords.final("a", "Milim, turn on.", "milim", now=11)
        self.assertEqual([e["persona"] for e in self.sent], ["diablo", "milim"])

    def test_words_that_come_first_after_the_final_make_no_bubble(self):
        livewords.final("a", "Turn on the lamp.", now=11)
        self.assertFalse(livewords.take("a", "turn on", 1, "diablo", now=11.1))
        livewords.settle("a")
        self.assertEqual(self.states(), [])

    def test_an_older_post_never_takes_words_back(self):
        livewords.take("a", "turn on the", 5, "diablo", now=10)
        self.assertFalse(livewords.take("a", "turn on", 4, "diablo", now=10.1))
        self.assertEqual(livewords.snapshot(now=10.2)[0]["text"], "turn on the")

    def test_a_cancelled_one_goes_away_and_stays_away(self):
        livewords.take("a", "never", 1, "milim", now=10)
        livewords.drop("a")
        self.assertFalse(livewords.take("a", "never mind", 2, "milim", now=10.1))
        self.assertEqual([state for _, state, _ in self.states()], ["live", "gone"])

    def test_dropping_one_that_never_showed_says_nothing(self):
        livewords.drop("a")
        livewords.settle("b")
        self.assertEqual(self.sent, [])

    def test_words_nobody_follows_up_expire(self):
        livewords.take("a", "turn on", 1, "diablo", now=10)
        self.assertEqual(len(livewords.snapshot(now=10 + livewords.LIVE_TTL_S)), 1)
        self.assertEqual(livewords.snapshot(now=11 + livewords.LIVE_TTL_S), [])
        self.assertEqual(self.sent[0]["ttl_s"], livewords.LIVE_TTL_S)

    def test_an_utterance_that_went_quiet_may_go_on(self):
        livewords.take("a", "turn on", 1, "diablo", now=10)
        self.assertTrue(livewords.take("a", "turn on the lamp", 2, "diablo", now=60))

    def test_an_expired_final_takes_no_more_words(self):
        livewords.take("a", "turn on", 1, "diablo", now=10)
        livewords.final("a", "Turn on.", now=10)
        self.assertFalse(livewords.take("a", "turn on the", 2, "diablo", now=100))

    def test_practice_words_that_end_up_in_the_chat_stay_up(self):
        livewords.take("a", "what time is it", 1, "diablo", livewords.PRACTICE, now=10)
        livewords.final("a", "What time is it?", now=11)
        livewords.stored("a")
        self.assertEqual([state for _, state, _ in self.states()], ["live", "final"])

    def test_words_nothing_came_of_stay_and_are_given_to_be_kept_once(self):
        livewords.take("a", "the kettle is", 1, "milim", livewords.PRACTICE, now=10)
        kept = livewords.leave("a", "The kettle is on.", now=11)
        self.assertEqual((kept["text"], kept["persona"], kept["section"]), ("The kettle is on.", "milim", livewords.PRACTICE))
        self.assertIsNone(livewords.leave("a", "The kettle is on.", now=12))
        self.assertEqual(self.states(), [("a", "live", "the kettle is"), ("a", "final", "The kettle is on.")])

    def test_words_the_hub_forgot_are_kept_from_what_the_ears_send(self):
        self.assertIsNone(livewords.leave("a"))
        self.assertEqual(livewords.leave("b", "the kettle", "diablo", livewords.CHAT, now=9)["text"], "the kettle")


class TestHub(Words):
    def setUp(self):
        super().setUp()
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        db.listeners.append(livewords.message_added)
        self.addCleanup(db.listeners.remove, livewords.message_added)
        self.client = TestClient(server.app)

    def say(self, text, seq=1, **more):
        return self.client.post("/v1/ears/words", headers=HEADERS, json={"id": "ears-1", "text": text, "seq": seq, **more})

    def chat(self, **turn):
        made = brains.Turn(text="Done, sir.")
        with mock.patch.object(brains, "ask", mock.AsyncMock(return_value=made, **turn)) as ask:
            response = self.client.post("/v1/chat", headers=HEADERS, json={
                "text": "Turn on the lamp.", "client_id": "ears-1", "source": "voice"})
        return response, ask

    def test_only_the_hub_token_sends_words(self):
        _, token = devices.create("phone") if hasattr(devices, "create") else (None, "nope")
        self.assertEqual(self.client.post("/v1/ears/words", headers={"X-Diablo-Token": str(token)},
                                          json={"id": "a"}).status_code, 403)

    def test_a_live_reading_is_not_stored_and_never_reaches_the_brain(self):
        self.assertTrue(self.say("tern on the lamb").json()["taken"])
        self.assertEqual(db.get_messages(10), [])
        response, ask = self.chat()
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("lamb", str(ask.call_args))
        self.assertNotIn("lamb", str(db.get_messages(10)))
        self.assertEqual(self.states(), [("ears-1", "live", "tern on the lamb"), ("ears-1", "final", "Turn on the lamp.")])
        self.assertFalse(self.say("late", 9).json()["taken"])

    def test_a_turn_that_failed_keeps_what_he_said(self):
        self.say("turn on")
        with mock.patch.object(server, "chat_turn", mock.AsyncMock(side_effect=RuntimeError)):
            with self.assertRaises(RuntimeError):
                self.chat()
        self.assertNotIn("gone", [state for _, state, _ in self.states()])
        kept = db.get_messages(10)
        self.assertEqual([(m["role"], m["text"], m["meta"]["client_id"]) for m in kept], [("user", "Turn on the lamp.", "ears-1")])
        response, _ = self.chat()
        self.assertEqual(response.status_code, 200)
        self.assertEqual([m["role"] for m in db.get_messages(10)], ["user", "assistant"])

    def test_words_no_request_came_of_are_kept(self):
        self.say("turn on")
        self.say("turn on the", over=True)
        self.assertEqual(self.states()[-1], ("ears-1", "final", "turn on the"))
        self.assertFalse(self.say("turn on the", 3).json()["taken"])
        self.assertEqual([(m["role"], m["text"]) for m in db.get_messages(10)], [("user", "turn on the")])

    def test_words_in_practice_are_kept_among_its_lines(self):
        practice.start("diablo", 1_800_000_000.0)
        self.say("the umbrella", section="practice")
        self.say("the umbrella maybe", over=True, section="practice")
        self.assertEqual(db.get_messages(10), [])
        mine = [line for line in practice.view()["session"]["lines"] if line["role"] == "user"]
        self.assertEqual([(line["text"], line["client_id"]) for line in mine], [("the umbrella maybe", "ears-1")])

    def test_an_answer_that_came_as_practice_ended_is_kept(self):
        self.say("the umbrella", section="practice")
        response = self.client.post("/v1/chat", headers=HEADERS, json={
            "text": "The umbrella.", "client_id": "ears-1", "source": "voice", "practice": "a-question-that-is-gone"})
        self.assertEqual(response.json()["verdict"], "ended")
        self.assertEqual([(m["role"], m["text"]) for m in db.get_messages(10)], [("user", "The umbrella.")])

    def test_words_that_cannot_be_kept_never_block_the_next_try(self):
        self.say("turn on")
        with mock.patch.object(server, "keep_said", side_effect=OSError("disk full")), \
                mock.patch.object(server, "chat_turn", mock.AsyncMock(side_effect=RuntimeError)):
            with self.assertRaises(RuntimeError):
                self.chat()
        self.assertEqual(self.chat()[0].status_code, 200)

    def test_only_noise_goes_away(self):
        self.say("turn on")
        self.say("turn on", over=True, noise=True)
        self.assertEqual([state for _, state, _ in self.states()], ["live", "gone"])
        self.assertEqual(db.get_messages(10), [])

    def test_a_screen_that_connects_mid_sentence_gets_the_words_so_far(self):
        self.say("turn on the")

        async def first_two():
            response = await server.event_stream(token=TOKEN, ping=None, x_diablo_token=None)
            parts = response.body_iterator
            return [await parts.__anext__(), await parts.__anext__()]

        import asyncio
        opened, words = asyncio.run(first_two())
        self.assertIn("retry", str(opened))
        self.assertIn("turn on the", str(words))


if __name__ == "__main__":
    unittest.main()

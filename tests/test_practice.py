import asyncio
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import answers, coach, db, devices, events, practice, practice_words, proactive, server, settings, standby

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
NOW = 1_800_000_000
DAY = 86400


def said(kind, right=False, say=""):
    return mock.AsyncMock(return_value=json.dumps({"kind": kind, "right": right, "say": say}))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for patch in (mock.patch.object(events, "publish"), mock.patch.object(practice, "ready")):
            patch.start()
            self.addCleanup(patch.stop)
        self.rng = random.Random(4)
        self.no_model = mock.AsyncMock(side_effect=AssertionError("no model may be asked"))

    @property
    def state(self):
        return practice._open()[1]

    def open(self, line, kind=answers.MEAN, persona="diablo"):
        """A session whose open question is this line."""
        if self.state is None:
            practice.start(persona, NOW, self.rng)
        session, state = practice._open()
        source = practice_words.BY_LINE.get(line) or next(item for item in practice_words.PROMPTS if item["line"] == line)
        item = practice._item(source, kind, (source["words"] or [{"word": ""}])[0]["word"])
        practice._ask(state, item, practice._question(item, state, self.rng), NOW, self.rng)
        db.coach_save(session, state["persona"], state)
        return item

    def take(self, text, ask=None, at=NOW + 5, **more):
        return asyncio.run(practice.take(text, now=at, rng=self.rng, ask=ask or self.no_model, **more))

    def card(self, word, how=coach.HEARD):
        return coach.cards()[how].get(word)


class SessionCase(Base):
    def test_starting_turns_it_on_and_asks_the_first_question(self):
        out = practice.start("milim", NOW, self.rng)
        self.assertTrue(coach.coaching())
        self.assertTrue(out["reply"].endswith("?"))
        self.assertEqual(out["persona"], "milim")
        self.assertEqual(out["coach"]["kind"], answers.MEAN)

    def test_a_clear_answer_needs_no_model_and_the_next_question_was_ready(self):
        self.open("天気")
        ahead = practice.public(self.state)["ahead"]
        out = self.take("It means weather.")
        self.assertEqual((out["verdict"], out["say"]), (answers.RIGHT, ahead))
        self.assertEqual(self.card("天気")["right_count"], 1)
        self.assertNotEqual(out["coach"]["line"], "天気")
        self.assertEqual(self.state["right"], 1)

    def test_a_near_synonym_goes_to_haiku(self):
        self.open("天気")
        ask = said("answer", right=True)
        out = self.take("how it is outside, sunny or not", ask)
        ask.assert_awaited_once()
        self.assertIn("Right answers: weather", ask.await_args.args[0])
        self.assertEqual(out["verdict"], answers.RIGHT)
        self.assertEqual((practice.MODEL, practice.EFFORT), ("claude-haiku-5-5", "medium"))

    def test_a_wrong_answer_gets_a_hint_then_the_answer_and_comes_back(self):
        self.open("天気")
        out = self.take("the train", said("answer", say="Look up at the sky."))
        self.assertIn("Look up at the sky.", out["reply"])
        self.assertNotIn("weather", out["reply"].lower())
        self.assertEqual((out["coach"]["line"], self.card("天気")["wrong_count"]), ("天気", 1))
        out = self.take("the bus", said("answer"))
        self.assertIn("weather", out["reply"].lower())
        self.assertEqual(self.card("天気")["wrong_count"], 1)
        seen = []
        for _ in range(5):
            seen.append(self.state["item"]["line"])
            self.take(self.state["item"]["accept"][0])
        self.assertIn("天気", seen)

    def test_i_do_not_know_tells_it_at_once(self):
        self.open("天気")
        out = self.take("I don't know.")
        self.assertEqual(out["verdict"], answers.GIVE_UP)
        self.assertIn("weather", out["reply"].lower())
        self.assertNotEqual(out["coach"]["line"], "天気")

    def test_thinking_aloud_says_nothing_marks_nothing_and_keeps_the_question(self):
        item = self.open("天気")
        for text in ("天気", "Tenki, tenki", "tenk", "Um."):
            out = self.take(text)
            self.assertEqual((out["reply"], out["quiet"], out["coach"]["id"]), ("", True, item["id"]), text)
        self.assertIsNone(self.card("天気"))
        self.assertEqual(self.take("Tenki... weather!")["verdict"], answers.RIGHT)

    def test_a_hint_comes_without_a_verdict_or_a_reading_in_brackets(self):
        for kind, raw, want in (("answer", "Close, but think of a furry pet.", "Think of a furry pet."),
                                ("hint", "Not quite. Hmm, look up.", "Look up."), ("answer", "Not far from a train.", "Not far from a train."),
                                ("explain", "No, it is neutral.", "No, it is neutral."),
                                ("explain", "That was 天気 (てんき) in kana.", "That was 天気 in kana.")):
            self.assertEqual(practice._hinted(kind, raw), want)

    def test_judging_may_start_while_the_ears_still_listen(self):
        item = self.open("天気")

        async def both():
            ask = said("answer", say="Look up.")
            started = practice.peek(item["id"], "the train", ask)
            out = await practice.take("the train", now=NOW + 5, rng=self.rng, ask=self.no_model)
            return started, out, ask.await_count, practice.peek(item["id"], "weather", ask), practice.peek("old", "the train", ask)

        started, out, asked, clear, old = asyncio.run(both())
        self.assertEqual((started, out["verdict"], asked, clear, old), (True, "wrong", 1, False, False))

    def test_haiku_may_call_it_thinking_too(self):
        self.open("天気")
        out = self.take("now what was that one again hmm", said("thinking"))
        self.assertEqual((out["reply"], self.card("天気")), ("", None))

    def test_saying_it_in_japanese_is_the_answer(self):
        self.open("駅", answers.SAY)
        self.assertEqual(self.take("えき")["verdict"], answers.RIGHT)
        self.assertEqual(self.card("駅", coach.SAID)["right_count"], 1)
        self.assertIsNone(self.card("駅"))

    def test_a_likely_mishearing_says_the_right_form_once_and_is_no_miss(self):
        self.open("友達", answers.SAY)
        out = self.take("tomotaki")
        self.assertEqual(out["verdict"], answers.CLOSE)
        self.assertIn("友達", out["reply"])
        self.assertIsNone(self.card("友達", coach.SAID))
        self.assertNotEqual(out["coach"]["line"], "友達")

    def test_a_small_question_in_japanese(self):
        self.open("元気ですか", answers.REPLY)
        self.assertEqual(self.take("はい、元気です")["verdict"], answers.RIGHT)

    def test_a_model_that_fails_marks_nothing(self):
        item = self.open("天気")
        out = self.take("the train", mock.AsyncMock(side_effect=RuntimeError("down")))
        self.assertEqual((out["verdict"], out["coach"]["id"], self.card("天気")), ("misheard", item["id"], None))

    def test_orders_and_other_questions_are_not_practice(self):
        item = self.open("天気")
        for text in ("Turn off the lights in the kitchen, please.", "Diablo, what time is it", "How many new mails do I have today?"):
            self.assertIsNone(self.take(text), text)
        self.assertIsNone(self.take("my shoes are wet again", said("other")))
        self.assertEqual(self.state["item"]["id"], item["id"])

    def test_a_name_before_an_answer_is_dropped(self):
        self.open("天気")
        self.assertEqual(self.take("Diablo, weather")["verdict"], answers.RIGHT)

    def test_the_same_line_sent_twice_is_taken_once(self):
        self.open("天気")
        first = self.take("weather", client_id="a1")
        self.assertEqual(self.take("weather", client_id="a1"), first)
        self.assertEqual(self.state["right"], 1)

    def test_two_at_once_with_one_id_count_once(self):
        self.open("猫")
        slow = said("answer", say="Think smaller.")

        async def both():
            return await asyncio.gather(*(practice.take("a dog", client_id="c9", now=NOW + 5, rng=self.rng, ask=slow) for _ in range(2)))

        first, second = asyncio.run(both())
        self.assertEqual(first["verdict"], second["verdict"])
        self.assertEqual(self.card("猫")["wrong_count"], 1)

    def test_practice_left_alone_is_not_brought_back(self):
        self.open("猫")
        self.assertTrue(practice.needed(NOW + 60))
        self.assertFalse(practice.needed(NOW + practice.PAUSE_RESUME_S + 60))

    def test_silence_asks_once_more_then_waits(self):
        item = self.open("天気")
        self.assertIn("天気", practice.silence(item["id"], NOW + 20, self.rng)["reply"])
        out = practice.silence(item["id"], NOW + 40, self.rng)
        self.assertEqual((out["reply"], out["coach"]["status"]), ("", practice.PAUSED))
        self.assertFalse(practice.tidy(NOW + 60))
        self.assertTrue(practice.tidy(NOW + 60 + practice.PAUSE_END_S))
        self.assertFalse(coach.coaching())

    def test_stopping_leaves_one_line_in_the_main_conversation(self):
        self.open("天気")
        self.take("weather")
        self.take("I don't know")
        self.assertEqual(db.messages_since(0), [])
        out = self.take("That's enough for today.", at=NOW + 130)
        self.assertIsNone(out["coach"])
        kept = db.messages_since(0)
        self.assertEqual(len(kept), 1)
        self.assertIn("1 right and 1 missed", kept[0]["text"])
        self.assertEqual(kept[0]["meta"]["kind"], "coach")
        self.assertFalse(coach.coaching())
        self.assertIsNone(self.state)

    def test_stopping_before_an_answer_leaves_nothing(self):
        self.open("天気")
        self.take("stop")
        self.assertEqual(db.messages_since(0), [])

    def test_feedback_does_not_repeat_itself(self):
        practice.start("diablo", NOW, self.rng)
        praise = [self.take(self.state["item"]["accept"][0], at=NOW + n)["say"][0] for n in range(1, 8)]
        stems = [line.replace(".", "").split(",")[0] for line in praise]
        self.assertGreaterEqual(len(set(praise)), 6, stems)

    def test_due_words_come_before_new_ones_and_new_ones_are_paced(self):
        for word in ("天気", "水", "猫", "犬", "駅", "お茶"):
            coach.mark(word, True, how=coach.HEARD, now=NOW - 3 * DAY)
        practice.start("diablo", NOW, self.rng)
        new = []
        for n in range(8):
            new.append(bool(self.state["item"]["new"]))
            self.take(self.state["item"]["accept"][0], at=NOW + n)
        self.assertTrue(1 <= sum(new) <= 5, new)

    def test_a_word_from_before_the_bank_can_still_be_asked(self):
        coach.mark("眠い", False, "ねむい", "sleepy, tired", now=NOW - 3 * DAY)
        made = practice._of_card(coach.cards()[coach.HEARD]["眠い"])
        self.assertEqual((made["reading"], made["accept"]), ("ねむい", ["sleepy", "tired"]))

    def test_practice_counts_as_talk_for_unprompted_lines(self):
        self.open("天気")
        self.take("weather", at=NOW + 5)
        self.assertEqual(proactive.talk(NOW + 65, 3600)["last_turn_s"], 60)

    def test_what_starts_it(self):
        for text in ("coach mode on", "Let's practise Japanese", "Milim, start Japanese practice please", "turn on the Japanese coach"):
            self.assertTrue(practice.starts(text), text)
        for text in ("coach", "what is coach mode", "turn coach mode off", "practice makes perfect", "book a coach to town"):
            self.assertFalse(practice.starts(text), text)

    def test_the_lines_haiku_writes_are_checked(self):
        rows = [{"line": "傘", "reading": "かさ", "meaning": "umbrella", "accept": ["an umbrella"],
                 "words": [{"word": "傘", "reading": "かさ", "meaning": "umbrella"}]},
                {"line": "kasa", "reading": "kasa", "meaning": "umbrella", "words": [{"word": "kasa", "reading": "kasa", "meaning": "x"}]},
                {"line": "水", "reading": "みず", "meaning": "water", "words": [{"word": "水", "reading": "みず", "meaning": "water"}]}]
        self.assertEqual([item["line"] for item in practice.written("Here: " + json.dumps(rows), {"水"})], ["傘"])
        self.assertEqual(practice.written("sorry", set()), [])


class ServerCase(Base):
    def setUp(self):
        super().setUp()
        for target in (server, devices, standby):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)
        self.brain = mock.AsyncMock(return_value=server.brains.Turn(text="It is four o'clock.", backend="claude"))
        for patch in (mock.patch.object(server.brains, "ask", self.brain), mock.patch.object(server, "publish")):
            patch.start()
            self.addCleanup(patch.stop)

    def chat(self, text, **more):
        response = self.client.post("/v1/chat", headers=HEADERS, json={"text": text, "source": "voice", "host": "box", **more})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def now_open(self, line, kind=answers.MEAN):
        with mock.patch(f"{__name__}.NOW", server.time.time()):
            return self.open(line, kind)

    def test_asking_for_practice_starts_it_without_the_brain(self):
        out = self.chat("Let's practise Japanese", persona="milim")
        self.brain.assert_not_awaited()
        self.assertEqual((out["backend"], out["persona"]), ("coach", "milim"))
        self.assertTrue(out["coach"]["id"])
        self.assertEqual(db.messages_since(0), [])

    def test_an_answer_stays_out_of_the_main_conversation(self):
        item = self.now_open("天気")
        out = self.chat("weather", practice=item["id"])
        self.assertEqual(out["verdict"], "right")
        self.brain.assert_not_awaited()
        self.assertEqual(db.messages_since(0), [])
        self.assertIn("weather", [line["text"] for line in self.client.get("/v1/coach", headers=HEADERS).json()["session"]["lines"]])

    def test_an_order_gets_the_brain_and_then_the_question_again(self):
        item = self.now_open("天気")
        out = self.chat("Turn off the kitchen lights, please", practice=item["id"])
        self.brain.assert_awaited_once()
        self.assertEqual(out["reply"], "It is four o'clock.")
        self.assertEqual(out["coach"]["id"], item["id"])
        self.assertIn("天気", " ".join(out["say_parts"]))
        self.assertEqual([m["role"] for m in db.messages_since(0)], ["user", "assistant"])

    def test_a_phone_hears_the_question_at_the_end_of_the_reply(self):
        self.now_open("天気")
        out = self.chat("Diablo, what time is it", source="phone", persona="diablo", input="voice")
        self.assertTrue(out["reply"].startswith("It is four o'clock."))
        self.assertIn("天気", out["reply"])
        self.assertNotIn("天気", db.messages_since(0)[-1]["text"])

    def test_a_typed_line_is_never_taken_for_an_answer(self):
        self.now_open("天気")
        out = self.chat("weather", source="app")
        self.brain.assert_awaited_once()
        self.assertNotIn("coach", out)

    def test_an_answer_to_the_brains_own_question_is_not_practice(self):
        item = self.now_open("はい")
        self.brain.return_value = server.brains.Turn(text="Shall I do the hall too?", backend="claude")
        out = self.chat("Turn off the kitchen lights, please", practice=item["id"])
        self.assertEqual((out["later"], out["coach"]["id"]), (True, item["id"]))
        self.chat("yes")
        self.assertEqual(self.brain.await_count, 2)

    def test_a_phone_sends_a_persona_with_every_answer_and_still_practises(self):
        self.now_open("猫")
        with mock.patch.object(practice, "decide", said("answer")) as judge:
            judge.return_value = {"kind": "answer", "right": False, "say": "Think smaller."}
            out = self.chat("a dog", source="phone", persona="diablo", input="voice")
        self.assertEqual(out["verdict"], "wrong")
        self.brain.assert_not_awaited()

    def test_an_answer_to_a_question_that_moved_on_is_dropped(self):
        old = self.now_open("猫")
        new = self.now_open("おやすみ")
        out = self.chat("cat", practice=old["id"])
        self.assertEqual((out["verdict"], out["coach"]["id"]), ("stale", new["id"]))
        self.assertTrue(out["say_parts"])
        self.assertIsNone(self.card("おやすみ"))

    def test_stop_ends_it_even_for_a_question_that_moved_on(self):
        old = self.now_open("猫")
        self.now_open("おやすみ")
        self.assertIsNone(self.chat("stop", practice=old["id"])["coach"])
        self.assertFalse(coach.coaching())

    def test_an_answer_after_it_was_switched_off_goes_nowhere(self):
        item = self.now_open("猫")
        self.client.put("/v1/settings/japanese.coach", headers=HEADERS, json={"value": "off"})
        out = self.chat("cat", practice=item["id"])
        self.assertEqual((out["verdict"], out["coach"]), ("ended", None))
        self.assertEqual(db.messages_since(0), [])
        self.chat("Turn off the kitchen lights, please", practice=item["id"])
        self.brain.assert_awaited_once()

    def test_stop_sent_twice_is_one_stop(self):
        self.now_open("猫")
        first = self.chat("stop", source="phone", input="voice", client_id="c1")
        self.assertEqual(self.chat("stop", source="phone", input="voice", client_id="c1")["reply"], first["reply"])
        self.brain.assert_not_awaited()

    def test_the_standby_never_asks(self):
        settings.set_setting("japanese.coach", "on")
        with mock.patch.object(standby, "is_standby", return_value=True):
            out = asyncio.run(server.practice_after({"reply": "Done.", "backend": "claude"}, server.ChatIn(text="x", source="voice"),
                                                    "voice", {"id": server.sections.MAIN_ID}))
        self.assertNotIn("coach", out)

    def test_the_switch_starts_and_ends_it(self):
        self.client.put("/v1/settings/japanese.coach", headers=HEADERS, json={"value": "on"})
        view = self.client.get("/v1/coach", headers=HEADERS).json()
        self.assertEqual(view["session"]["status"], "asking")
        self.assertNotIn("accept", view["session"]["item"])
        self.client.put("/v1/settings/japanese.coach", headers=HEADERS, json={"value": "off"})
        self.assertIsNone(self.client.get("/v1/coach", headers=HEADERS).json()["session"])

    def test_the_page_answers_and_the_screen_never_shows_the_answer(self):
        item = self.now_open("駅", answers.SAY)
        view = self.client.get("/v1/coach", headers=HEADERS).json()["session"]["item"]
        self.assertEqual((view["line"], view["reading"], view["meaning"]), ("", "", "station"))
        out = self.client.post("/v1/coach/answer", headers=HEADERS, json={"text": "えき", "item": item["id"]}).json()
        self.assertEqual(out["verdict"], "right")
        out = self.client.post("/v1/coach/stop", headers=HEADERS, json={}).json()
        self.assertIsNone(out["coach"])


if __name__ == "__main__":
    unittest.main()

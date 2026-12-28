import asyncio
import json
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import answers, db, devices, duty, events, server, settings
from hub.parts.desktop import proactive
from hub.parts.practice import asking, coach, green, practice, practice_aids, practice_lines, practice_scenes, practice_words, teaching, tutor
from hub.parts.practice import said as practicesaid
from hub.parts.practice import pitch
from hub.parts.practice import store as practicestore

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
        practicestore.coach_save(session, state["persona"], state)
        return item

    def take(self, text, ask=None, at=NOW + 5, **more):
        return asyncio.run(practice.take(text, now=at, rng=self.rng, ask=ask or self.no_model, **more))

    def card(self, word, how=coach.HEARD):
        return coach.cards()[how].get(word)


class SessionCase(Base):
    def test_starting_turns_it_on_and_asks_the_first_question(self):
        out = practice.start("milim", NOW, self.rng)
        self.assertTrue(coach.coaching())
        self.assertIn(out["coach"]["line"], out["reply"])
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

    def test_a_near_synonym_goes_to_the_judge(self):
        self.open("天気")
        ask = said("answer", right=True)
        out = self.take("how it is outside, sunny or not", ask)
        ask.assert_awaited_once()
        self.assertIn("Right answers: weather", ask.await_args.args[0])
        self.assertEqual(out["verdict"], answers.RIGHT)
        self.assertEqual((practice.MODEL, practice.EFFORT), ("claude-opus-5-6", "medium"))

    def test_a_wrong_answer_gets_a_hint_then_the_answer_and_comes_back(self):
        self.open("天気")
        out = self.take("the train", said("answer", say="Think of a word for the sky you would say."))
        self.assertNotIn("sky", out["reply"])
        self.assertIn("starts with W.", out["reply"])
        self.assertRegex(out["say"][-1], "天気.*English")
        self.assertNotIn("weather", out["reply"].lower())
        self.assertEqual((out["coach"]["line"], self.card("天気")["wrong_count"]), ("天気", 1))
        out = self.take("the bus", said("answer"))
        self.assertIn("weather", out["reply"].lower())
        self.assertEqual(self.card("天気")["wrong_count"], 1)
        seen = []
        for turn in range(8):
            seen.append(self.state["item"]["line"])
            self.take(self.state["item"]["accept"][0], at=NOW + 20 + 13 * turn)
        self.assertIn("天気", seen)

    def test_i_do_not_know_twice_tells_it(self):
        item = self.open("天気")
        out = self.take("I don't know.")
        self.assertEqual((out["verdict"], out["coach"]["id"]), (answers.GIVE_UP, item["id"]))
        self.assertNotIn("weather", out["reply"].lower())
        out = self.take("I don't know.")
        self.assertIn("weather", out["reply"].lower())
        self.assertNotEqual(out["coach"]["line"], "天気")

    def test_a_repeat_to_a_meaning_question_is_told_the_english_is_wanted(self):
        for text in ("天気", "Tenki, tenki", "Tenki, Diablo.", "天気 shall I say it again?"):
            item = self.open("天気")
            out = self.take(text)
            self.assertEqual((out["verdict"], out["coach"]["id"]), (answers.ECHO, item["id"]), text)
            self.assertRegex(out["reply"], "(?i)english", text)
            self.assertNotIn("weather", out["reply"].lower())
            self.assertNotIn("starts with", out["reply"])
        self.assertIsNone(self.card("天気"))
        self.assertEqual(self.take("Tenki... weather!")["verdict"], answers.RIGHT)

    def test_a_second_repeat_gets_the_answer_and_marks_no_miss(self):
        self.open("天気")
        self.take("天気")
        out = self.take("Tenki.")
        self.assertIn("weather", out["reply"].lower())
        self.assertNotEqual(out["coach"]["line"], "天気")
        self.assertEqual((self.card("天気"), self.state["missed"]), (None, 0))
        self.assertIn("天気", [back["item"]["line"] for back in self.state["again"]])

    def test_a_miss_and_a_repeat_are_two_tries(self):
        for first, second in (("the train", "天気"), ("天気", "the train")):
            self.open("天気")
            self.take(first, said("answer"))
            self.assertNotEqual(self.take(second, said("answer"))["coach"]["line"], "天気")

    def test_every_line_of_his_gets_something_said_and_no_word_goes_on_for_long(self):
        ways = {"a hum": ("Um.", None), "a moment": ("let me think", None), "aloud": ("now what was that one again hmm", said("thinking")),
                "a hint": ("a hint please", None), "no model": ("the train", mock.AsyncMock(side_effect=RuntimeError("down")))}
        for name, (text, ask) in ways.items():
            item = self.open("天気")
            for tries in range(1, practice.ROUNDS + 1):
                out = self.take(text, ask)
                self.assertTrue(out["reply"], name)
                if out["coach"]["id"] != item["id"]:
                    break
            self.assertNotEqual(out["coach"]["id"], item["id"], name)
            self.assertIn("weather", out["reply"].lower())

    def test_every_question_says_which_language_it_wants(self):
        for kind, wanted in ((answers.MEAN, "(?i)english"), (answers.SAY, "Japanese"), (answers.REPLY, "Japanese"),
                             (answers.SAY_AFTER, "(?i)say|after me")):
            for group in (practice_lines.ASK, practice_lines.IN_A_LINE, practice_lines.AGAIN, practice_lines.REPEATED, practice_lines.STILL):
                for line in (line.replace("{meaning}", "dog") for line in group.get(kind, ())):
                    self.assertRegex(line, wanted)
                    if kind == answers.MEAN:
                        self.assertNotRegex(line, r"(?i)\bsay\b|japanese|repeat")
                    else:
                        self.assertNotRegex(line, "(?i)english|mean")

    def test_every_word_is_asked_in_a_scene_that_never_answers_itself(self):
        meanings = {word["word"]: word["meaning"] for item in practice_words.BANK for word in item["words"]}
        for line, scenes in practice_scenes.SCENES.items():
            source = practice_words.BY_LINE.get(line) or {"line": line, "reading": line, "meaning": meanings.get(line, ""), "accept": [], "level": 0, "words": []}
            for kind in (answers.SAY, answers.MEAN):
                with self.subTest(line=line, kind=kind):
                    item = practice._item(source, kind, line)
                    scene = teaching.scene(item)
                    asked = practice._plainly(scene, item, {"phrases": []}, self.rng)
                    self.assertTrue(tutor.opens(asked, item), asked)
                    self.assertTrue(answers.wants_meaning(asked) if kind == answers.MEAN else "Japanese" in asked, asked)
                    self.assertEqual(tutor.usable(scene, tutor.ASK_WORDS), scene)
                    self.assertEqual(bool(answers.SCRIPT.search(scene)), kind == answers.MEAN)
        for line in (*practice_aids.AIDS, *practice_words.BY_LINE):
            self.assertEqual(line in practice_scenes.SCENES, asking.asked_for(line) and asking.alone(line), line)

    def test_a_word_with_no_scene_is_asked_in_its_sentence(self):
        practicestore.coach_aids_add({"肉": {"sentence": "肉を食べます", "meaning": "I eat meat", "tip": "肉 sounds like a neat coo."}}, NOW)
        source = practice._of_card({"word": "肉", "reading": "にく", "meaning": "meat"})
        self.open("天気")
        for kind, wanted in ((answers.SAY, "I eat meat"), (answers.MEAN, "肉を食べます")):
            question = practice._question(practice._item(source, kind, "肉"), self.state, self.rng)
            self.assertIn(wanted, question)

    def test_a_question_asked_again_stays_as_it_was_unless_he_asks_for_another(self):
        for line, kind in (("水", answers.SAY), ("水", answers.MEAN)):
            self.open(line, kind)
            self.assertEqual(practice._again(self.state, self.rng), self.state["question"])
            self.assertNotEqual(practice._again(self.state, self.rng, other=True), self.state["question"])
        for line in practice_lines.ECHOED:
            self.assertRegex(line, "(?i)english")

    def test_a_question_after_a_right_answer_gets_a_short_answer(self):
        self.open("犬", answers.SAY_AFTER)
        ask = said("explain", say="Yes, 犬 is the kanji for dog.")
        out = self.take("イヌ Also, is that the kanji for a dog?", ask)
        self.assertEqual((out["verdict"], out["say"][1], len(out["say"])), (answers.RIGHT, "Yes, 犬 is the kanji for dog.", 3))
        self.assertIn("on his screen is 「犬」", ask.await_args.args[0])
        self.assertNotIn("イヌ", ask.await_args.args[0])
        self.open("犬", answers.SAY_AFTER)
        out = self.take("イヌ Also, is that the kanji for a dog?", mock.AsyncMock(side_effect=RuntimeError("down")))
        self.assertEqual((out["verdict"], len(out["say"])), (answers.RIGHT, 3))

    def test_an_order_or_a_stop_after_the_answer_still_counts_both(self):
        for text, ask in (("Dog. Can you turn off the lights?", None), ("Dog. What was the score last night?", said("other"))):
            self.open("犬")
            before = self.state["right"]
            self.assertIsNone(self.take(text, ask), text)
            self.assertEqual(self.state["right"], before + 1)
            self.assertNotEqual(self.state["item"]["line"], "犬")
        item = self.open("犬")
        for _ in range(2):
            self.assertIsNone(self.take("Dog. Turn off the lights.", client_id="p1", item_id=item["id"]))
        self.assertEqual(self.state["right"], before + 2)
        self.open("犬")
        self.assertIsNone(self.take("Dog. Can we stop the practice?")["coach"])
        self.assertFalse(coach.coaching())

    def test_a_question_with_the_second_miss_is_answered_too(self):
        self.open("犬")
        self.take("the cat", said("answer"))
        out = self.take("the cow. Is that the kanji for cow?", said("answer", say="No, that one is 牛."))
        self.assertEqual((len(out["say"]), out["say"][-2]), (5, "No, that one is 牛."))

    def test_no_reply_sends_him_back_to_the_japanese(self):
        for say, kept in (("The tool mishears you; say the Japanese word again.", False), ("Try saying 天気 slowly.", False),
                          ("People say it every morning.", True), ("Just say what it means.", True),
                          ("It's a polite way to say thanks.", True), ("You can say it to friends.", True), ("Now you say it.", False),
                          ("You should say it again.", False), ("Let's say it together.", False), ("Say it in Japanese, not English.", False)):
            self.open("天気")
            out = self.take("it wrote another thing", said("explain", say=say))
            self.assertEqual((say in out["reply"], out["verdict"]), (kept, "explain"), say)
            self.assertRegex(out["reply"], "English")

    def test_a_call_that_fails_at_once_is_made_once_more(self):
        self.open("天気")
        ask = mock.AsyncMock(side_effect=[RuntimeError("down"), json.dumps({"kind": "answer", "right": True, "say": ""})])
        self.assertEqual(self.take("how it is outside", ask)["verdict"], answers.RIGHT)

    def test_an_english_word_is_his_answer_when_the_judge_hears_a_repeat(self):
        item = self.open("食べる")
        out = self.take("table", said("repeat"))
        self.assertEqual((out["verdict"], out["coach"]["id"]), ("wrong", item["id"]))
        self.assertIn("Table is ", out["reply"])

    def test_stuck_on_one_word(self):
        """こんにちは after three words to say after the coach, and the English
        was never asked for, one line got a hint at the Japanese, and two got nothing."""
        item = self.open("こんにちは", persona="milim")
        self.assertIn("こんにちは", self.state["question"])
        out = self.take("こんにちは ここに行っても こんにちは shall I say it again?")
        self.assertEqual((out["verdict"], out["coach"]["id"]), (answers.ECHO, item["id"]))
        self.assertRegex(out["reply"], "(?i)english")
        out = practice.silence(item["id"], NOW + 20, self.rng)
        self.assertIn(self.state["question"], out["reply"])
        out = self.take("I don't know, I said it and it wrote something else, so what is it", said("thinking"))
        self.assertRegex(out["reply"], "(?i)english")
        out = self.take("こんにちは")
        self.assertIn("hello", out["reply"].lower())
        self.assertNotEqual(out["coach"]["id"], item["id"])
        self.assertIsNone(self.card("こんにちは"))
        item = self.open("こんにちは", persona="milim")
        self.assertTrue(self.take("こんにちわ こんにちは Milim.")["reply"])
        self.assertIn("hello", self.take("こんにちは")["reply"].lower())

    def test_talk_with_no_words_in_it_is_not_silence(self):
        item = self.open("天気")
        out = practice.silence(item["id"], NOW + 5, self.rng, spoke=True)
        self.assertEqual((out["verdict"], len(out["say"]), out["coach"]["status"]), ("misheard", 2, practice.ASKING))

    def test_his_question_is_answered_without_a_reading_in_brackets(self):
        for raw, want in (("no, it is neutral.", "No, it is neutral."), ("That was 天気 (てんき) in kana.", "That was 天気 in kana."), ("", "")):
            self.assertEqual(practice._bare(raw), want)

    def test_judging_may_start_while_the_ears_still_listen(self):
        item = self.open("天気")

        async def both():
            ask = said("answer", say="Look up.")
            started = practice.peek(item["id"], "the train", ask)
            out = await practice.take("the train", now=NOW + 5, rng=self.rng, ask=self.no_model)
            return started, out, ask.await_count, practice.peek(item["id"], "weather", ask), practice.peek("old", "the train", ask)

        started, out, asked, clear, old = asyncio.run(both())
        self.assertEqual((started, out["verdict"], asked, clear, old), (True, "wrong", 1, False, False))

    def test_the_judge_may_call_it_thinking_too(self):
        self.open("天気")
        out = self.take("now what was that one again hmm", said("thinking"))
        self.assertEqual((out["verdict"], self.card("天気")), ("thinking", None))
        self.assertRegex(out["reply"], "English")

    def test_saying_it_in_japanese_is_the_answer(self):
        self.open("駅", answers.SAY)
        self.assertEqual(self.take("えき")["verdict"], answers.RIGHT)
        self.assertEqual(self.card("駅", coach.SAID)["right_count"], 1)
        self.assertIsNone(self.card("駅"))

    def test_a_likely_mishearing_says_the_right_form_once_and_is_no_miss(self):
        self.open("友達", answers.SAY)
        self.assertEqual(self.take("tomotaki")["verdict"], practice.UNCLEAR)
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
        self.take("tell me")
        self.assertEqual(db.messages_since(0), [])
        out = self.take("That's enough for today.", at=NOW + 130)
        self.assertIsNone(out["coach"])
        kept = db.messages_since(0)
        self.assertEqual(len(kept), 1)
        self.assertIn("You remembered: 天気. To practise more: ", kept[0]["text"])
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

    def test_the_lines_opus_writes_are_checked(self):
        rows = [{"line": "傘", "reading": "かさ", "meaning": "umbrella", "accept": ["an umbrella"],
                 "words": [{"word": "傘", "reading": "かさ", "meaning": "umbrella"}]},
                {"line": "kasa", "reading": "kasa", "meaning": "umbrella", "words": [{"word": "kasa", "reading": "kasa", "meaning": "x"}]},
                {"line": "水", "reading": "みず", "meaning": "water", "words": [{"word": "水", "reading": "みず", "meaning": "water"}]}]
        self.assertEqual([item["line"] for item in practice.written("Here: " + json.dumps(rows), {"水"})], ["傘"])
        self.assertEqual(practice.written("sorry", set()), [])


class GuessCase(Base):
    """He is asked whether he knows a word, then for a guess, and only then told what it means."""

    def meet(self, line, colour=green.NEW, kind=answers.MEAN):
        """A session that asks about the word of this line, which he has in this colour."""
        self.open(line, kind)
        session, state = practice._open()
        item = practice._coloured(state["item"], colour)
        practice._ask(state, item, practice._question(item, state, self.rng), NOW, self.rng)
        practicestore.coach_save(session, state["persona"], state)
        return item

    def tries(self, word):
        return [(one["how"], bool(one["right"])) for one in practicestore.japanese_history()["tries"] if one["word"] == word]

    def test_a_new_word_is_asked_about_and_never_told(self):
        for turn in range(12):
            practice.start("milim" if turn % 2 else "diablo", NOW, self.rng)
            item = self.state["item"]
            self.assertTrue(item["new"])
            self.assertEqual((item["kind"], item["colour"]), (answers.MEAN, green.NEW))
            self.assertIn(item["line"], self.state["question"])
            view = practice.view()["session"]
            self.assertEqual(view["item"]["meaning"], "")
            shown = " ".join([view["item"]["question"], *(line["text"] for line in view["lines"])]).lower()
            for meaning in {item["meaning"], *item["accept"]}:
                self.assertNotRegex(shown, rf"\b{re.escape(meaning.lower())}\b")
            practice.stop(NOW)

    def test_he_knows_it(self):
        for text in ("weather", "Yes, weather.", "Yeah, it means weather."):
            self.meet("天気", green.RED)
            before = self.card("天気")["right_count"] if self.card("天気") else 0
            out = self.take(text)
            self.assertEqual(out["verdict"], answers.RIGHT, text)
            self.assertEqual(self.card("天気")["right_count"], before + 1)
        self.assertEqual(set(self.tries("天気")), {("heard", True)})

    def test_a_yes_alone_is_asked_for_the_meaning(self):
        for text in ("Yes.", "Yeah, I do", "I think so"):
            item = self.meet("天気")
            out = self.take(text)
            self.assertEqual((out["verdict"], out["coach"]["id"]), (answers.KNOWS, item["id"]), text)
            self.assertRegex(out["reply"], "(?i)what (does|is)")
            self.assertNotIn("weather", out["reply"].lower())
            self.assertEqual(self.take("weather")["verdict"], answers.RIGHT)

    def test_a_no_gets_a_guess_and_a_right_guess_is_no_proof(self):
        for text in ("No.", "I don't know.", "nope", "No idea"):
            db.init(str(Path(self.tmp.name) / f"{len(text)}.db"))
            item = self.meet("天気")
            out = self.take(text)
            self.assertEqual((out["verdict"], out["coach"]["id"]), (answers.GIVE_UP, item["id"]), text)
            self.assertRegex(out["reply"], "(?i)guess")
            self.assertNotIn("weather", out["reply"].lower())
            self.assertEqual((self.card("天気"), self.state["missed"]), (None, 0))
            out = self.take("weather")
            self.assertEqual(out["verdict"], answers.RIGHT)
            self.assertEqual(self.tries("天気"), [("guess", True)])
            card = self.card("天気")
            self.assertEqual((card["colour"], card["box"]), (green.RED, 0))
            self.assertTrue(NOW < card["due"] <= NOW + DAY)
            self.assertIn("天気", [back["item"]["line"] for back in self.state["again"]])

    def test_a_no_and_a_wrong_guess_gets_what_it_means(self):
        self.meet("天気")
        self.take("no")
        out = self.take("the train", said("answer"))
        self.assertRegex(out["say"][0], "(?i)not|but.*天気.*weather")
        self.assertIn("weather", out["say"][0])
        self.assertNotEqual(out["coach"]["line"], "天気")
        self.assertEqual((self.tries("天気"), self.state["missed"]), ([("heard", False)], 1))
        self.assertEqual((out["was"]["colour"], out["was"]["right"]), (green.RED, False))

    def test_a_no_with_the_guess_in_one_breath(self):
        self.meet("天気")
        self.assertEqual(self.take("No, but maybe weather?")["verdict"], answers.RIGHT)
        self.assertEqual(self.tries("天気"), [("guess", True)])
        self.meet("犬")
        out = self.take("No, is it a cat?", said("answer"))
        self.assertIn("dog", out["say"][0].lower())

    def test_not_wanting_to_guess_is_told_and_goes_on(self):
        for text, ask in (("I don't know.", None), ("no", None), ("I don't want to guess", None), ("just tell me", None),
                          ("ah come on I have nothing here", said("tell"))):
            db.init(str(Path(self.tmp.name) / f"{len(text)}-tell.db"))
            item = self.meet("天気")
            self.take("No.")
            out = self.take(text, ask)
            self.assertIn("weather", out["reply"].lower(), text)
            self.assertNotEqual(out["coach"]["id"], item["id"], text)

    def test_asking_to_be_told_skips_the_guess(self):
        for text in ("Just tell me.", "No, tell me what it means", "pass", "what does it mean"):
            item = self.meet("天気")
            out = self.take(text)
            self.assertIn("weather", out["reply"].lower(), text)
            self.assertNotEqual(out["coach"]["id"], item["id"], text)

    def test_a_polite_no_gets_the_guess_too(self):
        for text in ("No, sorry.", "Nope, sorry sir", "No, Diablo"):
            self.meet("天気")
            out = self.take(text)
            self.assertEqual(out["verdict"], answers.GIVE_UP, text)
            self.assertRegex(out["reply"], "(?i)guess")

    def test_a_meaning_that_opens_with_a_no_is_no_guess(self):
        source = {"line": "肉を食べません", "reading": "にくをたべません", "meaning": "I don't eat meat", "level": 1, "accept": ["I don't eat meat"],
                  "words": [{"word": "肉", "reading": "にく", "meaning": "meat"}]}
        practice.start("diablo", NOW, self.rng)
        session, state = practice._open()
        practice._ask(state, practice._item(source, answers.MEAN, "肉", colour=green.RED), "?", NOW, self.rng)
        practicestore.coach_save(session, state["persona"], state)
        self.assertEqual(self.take("I don't eat meat.")["verdict"], answers.RIGHT)
        self.assertEqual(self.tries("肉"), [("heard", True)])

    def test_saying_it_after_a_no_moves_no_colour(self):
        self.meet("駅", green.YELLOW, answers.SAY)
        self.take("I don't know")
        self.assertEqual(self.take("えき")["verdict"], answers.RIGHT)
        self.assertEqual(self.tries("駅"), [("echo", True)])
        self.assertIn("駅", [back["item"]["line"] for back in self.state["again"]])

    def test_the_question_is_not_worded_the_same_twice_in_a_row(self):
        recent = []
        said = []
        for _ in range(40):
            said.append(practice_lines.vary(practice_lines.ASK[answers.MEAN], recent, self.rng, line="犬"))
            for other in (practice_lines.BACK, practice_lines.NOT_QUITE):
                practice_lines.vary(other, recent, self.rng, line="犬", meaning="dog")
        self.assertFalse([one for one, after in zip(said, said[1:]) if one == after])

    def test_a_yes_every_time_does_not_go_on_for_ever(self):
        item = self.meet("天気")
        for _ in range(practice.ROUNDS + 1):
            out = self.take("Yes.")
        self.assertNotEqual(out["coach"]["id"], item["id"])

    def test_a_word_that_means_yes_or_no_is_asked_plainly(self):
        for line, meaning in (("はい", "yes"), ("いいえ", "no")):
            item = self.meet(line)
            self.assertFalse(item["if_known"])
            self.assertNotRegex(self.state["question"], "(?i)do you know|any idea")
            self.assertEqual(self.take(meaning)["verdict"], answers.RIGHT)

    def test_saying_it_in_japanese_is_tried_before_it_is_told(self):
        for line, kind in (("駅", answers.SAY), ("元気ですか", answers.REPLY)):
            item = self.meet(line, green.YELLOW, kind)
            out = self.take("I don't know.")
            self.assertEqual(out["coach"]["id"], item["id"])
            self.assertNotIn(item["accept"][0], out["say"][0])
            self.assertNotIn("駅", out["reply"])
            out = self.take("I don't know.")
            self.assertNotEqual(out["coach"]["id"], item["id"])
            self.assertIn(item["answer"] or line, out["reply"])

    def test_a_word_to_say_is_first_asked_for_from_the_english(self):
        coach.mark("駅", True, now=NOW - 3 * DAY)
        coach.mark("駅", True, now=NOW - 2 * DAY)
        with mock.patch.object(coach, "due_cards", side_effect=lambda now, how, held: [] if how == coach.HEARD else
                               [card for card in held[how].values()]):
            practice.start("diablo", NOW, self.rng)
            self.state["item"]
            kinds = {self.kind_of("駅") for _ in range(40)} - {None, answers.MEAN}
            self.assertEqual(kinds, {answers.SAY})
            coach.mark("駅", False, how=coach.SAID, now=NOW - DAY)
            kinds = {self.kind_of("駅") for _ in range(40)} - {None, answers.MEAN}
            self.assertEqual(kinds, {answers.SAY_AFTER})
            coach.mark("駅", True, how=coach.SAID, now=NOW - DAY + 60)
            kinds = {self.kind_of("駅") for _ in range(40)} - {None, answers.MEAN}
            self.assertEqual(kinds, {answers.SAY})

    def kind_of(self, word):
        item = practice.choose(json.loads(json.dumps(self.state)), NOW, self.rng)
        return item["kind"] if item["target"] == word else None

    def test_the_colour_is_shown_but_never_said_or_the_answer(self):
        for colour in green.COLOURS:
            self.meet("天気", colour)
            self.assertNotRegex(self.state["question"], rf"(?i)\b{colour}\b")
            self.assertEqual(practice.view()["session"]["item"]["colour"], colour)
            self.assertEqual(practice.public(self.state)["colour"], colour)
        for line, colour in (("新しい", green.NEW),):
            self.meet(line, colour)
            self.assertEqual((practice.view()["session"]["item"]["colour"], practice.public(self.state)["colour"]), ("", ""))

    def test_an_answer_changes_the_colour(self):
        coach.mark("天気", False, now=NOW - 2 * DAY)
        self.assertEqual(coach.colour_of("天気"), green.RED)
        coach.mark("天気", True, now=NOW - DAY)
        item = self.meet("天気", coach.colour_of("天気"))
        out = self.take("weather")
        self.assertEqual((item["colour"], out["was"]["colour"]), (green.RED, coach.colour_of("天気")))
        self.assertEqual(out["was"]["colour"], green.YELLOW)
        self.assertEqual(practice.view()["session"]["was"], out["was"])
        self.meet("天気", green.YELLOW)
        out = self.take("the train", said("answer"))
        self.assertEqual(out["was"]["colour"], green.RED)

    def test_a_question_made_ready_shows_the_colour_the_word_has_now(self):
        self.meet("天気", green.YELLOW)
        session, state = practice._open()
        source = practice_words.BY_LINE["天気"]
        state["plan"]["item"] = practice._item(source, answers.MEAN, "天気", colour=green.YELLOW)
        practicestore.coach_save(session, state["persona"], state)
        out = self.take("the train", said("answer"))
        self.assertEqual(out["coach"]["colour"], green.RED)

    def test_the_list_keeps_an_earlier_answer_to_the_open_line_to_itself(self):
        self.meet("天気")
        self.take("the train", said("answer"))
        self.meet("天気", green.RED)
        told = " ".join(line["text"] for line in practice.view()["session"]["lines"])
        self.assertNotIn("weather", told.lower())
        self.meet("犬")
        self.assertIn("weather", " ".join(line["text"] for line in practice.view()["session"]["lines"]).lower())
        reply = self.meet("元気ですか", green.RED, answers.REPLY)
        asked = {"role": "assistant", "text": "元気ですか?", "meta": {"result": {"coach": {"id": reply["id"], "line": reply["line"]}, "say": ["元気ですか?"]}}}
        told = {"role": "assistant", "text": "You'd say 元気です. 犬?", "meta": {"result": {
            "coach": {"id": "next", "line": "犬"}, "say": ["You'd say 元気です.", "犬?"], "was": {"id": reply["id"], "line": reply["answer"]}}}}
        self.assertEqual([text for _, text in practice._told([asked, told], dict(reply, id="again"))], ["犬?"])

    def test_the_new_lines_are_calm_and_ask_for_the_english(self):
        spoken = [*practice_lines.ASK[answers.MEAN], *practice_lines.GO_ON, *practice_lines.NOT_QUITE, *sum(practice_lines.GUESS.values(), ()),
                  *practice_lines.MOVE_ON, *sum(practice_lines.OWN_LINE.values(), ()), *sum(practice_lines.IN_A_LINE.values(), ())]
        for line in spoken:
            self.assertNotIn("!", line)
            self.assertNotRegex(line, "(?i)card|box|schedule")
        for line in (*practice_lines.ASK[answers.MEAN], *practice_lines.GO_ON, *practice_lines.GUESS[answers.MEAN]):
            self.assertRegex(line, "(?i)mean|english")
            self.assertNotIn("{meaning}", line)

    def test_the_pitch_is_shown_only_once_the_japanese_may_be(self):
        steps = [{"moras": [["え", 1], ["き", 0]], "drop": False}]
        with mock.patch.object(pitch, "of", side_effect=lambda line, reading: steps if line == "駅" else None):
            self.meet("駅", green.YELLOW, answers.SAY)
            self.assertIsNone(practice.view()["session"]["item"]["pitch"])
            self.assertIsNone(practice.public(self.state)["pitch"])
            self.assertEqual(self.take("えき")["was"]["pitch"], steps)
            self.meet("駅", green.YELLOW)
            self.assertEqual(practice.view()["session"]["item"]["pitch"], steps)
            self.meet("天気")
            self.assertIsNone(practice.view()["session"]["item"]["pitch"])


class ServerCase(Base):
    def setUp(self):
        super().setUp()
        for target in (server, devices, duty):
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
        lines = self.client.get("/v1/coach", headers=HEADERS).json()["session"]["lines"]
        self.assertIn("weather", [line["text"] for line in lines])
        self.assertEqual({line["role"]: line["persona"] for line in lines}, {"user": "", "assistant": "diablo"})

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
        with mock.patch.object(duty, "is_standby", return_value=True):
            out = asyncio.run(practicesaid.follow({"reply": "Done.", "backend": "claude"}, "voice", {"id": server.sections.MAIN_ID}, True))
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


class SessionTypeCase(Base):
    def learn_words(self, words, at=NOW):
        """Make words yellow by marking them right twice on separate days."""
        for word in words:
            coach.mark(word, True, now=at)
            coach.mark(word, True, now=at + 86400)

    def test_session_type_is_in_start_result(self):
        out = practice.start("diablo", NOW, self.rng)
        self.assertIn("session_type", out["coach"])
        self.assertEqual(out["coach"]["session_type"], coach.LEARNING)

    def test_session_type_announced_for_speaking(self):
        # Learn enough words to enable speaking sessions
        self.learn_words(["水", "猫", "犬", "天気", "はい", "いいえ", "ありがとう", "すみません", "日本"])
        out = practice.start("diablo", NOW + 2 * 86400, self.rng, session_type=coach.SPEAKING)
        self.assertEqual(out["coach"]["session_type"], coach.SPEAKING)
        # The announcement should mention speaking or saying words
        self.assertTrue("speak" in out["reply"].lower() or "say" in out["reply"].lower())

    def test_session_type_in_state(self):
        practice.start("diablo", NOW, self.rng, session_type=coach.LEARNING)
        self.assertEqual(self.state["session_type"], coach.LEARNING)
        practice.stop(NOW + 100, self.rng)
        self.learn_words(["水", "猫", "犬", "天気", "はい", "いいえ", "ありがとう", "すみません", "日本"])
        practice.start("diablo", NOW + 3 * 86400, self.rng, session_type=coach.SPEAKING)
        self.assertEqual(self.state["session_type"], coach.SPEAKING)

    def test_speaking_session_favors_say_questions(self):
        # Learn enough words
        words = ["水", "猫", "犬", "天気", "はい", "いいえ", "ありがとう", "すみません", "日本", "友達"]
        self.learn_words(words)
        # Start a speaking session
        practice.start("diablo", NOW + 3 * 86400, self.rng, session_type=coach.SPEAKING)
        # Count question types over several questions
        say_count, mean_count = 0, 0
        for _ in range(20):
            if self.state["item"]["kind"] in (answers.SAY, answers.SAY_AFTER, answers.REPLY):
                say_count += 1
            else:
                mean_count += 1
            self.take(self.state["item"]["accept"][0])
        # In a speaking session, most questions should be speaking
        self.assertGreater(say_count, mean_count)

    def test_learning_session_still_has_speaking(self):
        # Learn some words
        words = ["水", "猫", "犬"]
        self.learn_words(words)
        # Also give them a heard box of at least 2 so they qualify for speaking
        for word in words:
            coach.mark(word, True, now=NOW + 2 * 86400)
        # Start a learning session
        practice.start("diablo", NOW + 3 * 86400, self.rng, session_type=coach.LEARNING)
        # Count question types
        say_count = 0
        for _ in range(30):
            if self.state["item"]["kind"] in (answers.SAY, answers.SAY_AFTER, answers.REPLY):
                say_count += 1
            self.take(self.state["item"]["accept"][0])
        # Learning sessions still have some speaking questions
        self.assertGreater(say_count, 0)

    def test_view_includes_session_type(self):
        practice.start("diablo", NOW, self.rng, session_type=coach.LEARNING)
        view = practice.view()
        self.assertEqual(view["session"]["session_type"], coach.LEARNING)


if __name__ == "__main__":
    unittest.main()

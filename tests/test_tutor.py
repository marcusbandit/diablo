"""Japanese practice talks like a tutor (#656): what he says in a sentence, in a joke or in anger is answered, and
what was only misheard never counts against him."""

import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.tutor import __main__ as evaluate
from evals.tutor.lines import LINES
from hub import answers, japanesefirst, server, settings
from hub.parts.practice import coach, green, practice, practice_aids, teaching, tutor
from hub.parts.practice import store as practicestore
from tests.test_practice import HEADERS, NOW, Base, ServerCase

THREE = {"line": "三つ", "reading": "みっつ", "meaning": "three", "level": 0, "accept": ["three", "three things"],
         "words": [{"word": "三つ", "reading": "みっつ", "meaning": "three"}]}


def reply(answer, say="I see.", ask="", used=(), missed=(), moves=None, heard=""):
    moves = answer in ("right", "wrong") if moves is None else moves
    return json.dumps({"heard": heard, "answer": answer, "used": list(used), "missed": list(missed), "next": moves, "say": say, "ask": ask}, ensure_ascii=False)


class Case(Base):
    def setUp(self):
        super().setUp()
        settings.set_setting("llm_api_key", "k")
        practice._early.clear()
        practice._ahead.update(plan="", task=None)
        self.addCleanup(practice._ahead.update, plan="", task=None)
        self.model = mock.AsyncMock(side_effect=AssertionError("no model may be asked"))
        patch = mock.patch.object(tutor, "_ask", self.model)
        patch.start()
        self.addCleanup(patch.stop)

    def asks(self, source, kind=answers.SAY):
        source = practice.practice_words.BY_LINE[source] if isinstance(source, str) else source
        if self.state is None:
            practice.start("milim", NOW, self.rng)
        session, state = practice._open()
        item = practice._item(source, kind, source["words"][0]["word"], colour=coach.colour_of(source["words"][0]["word"]))
        practice._ask(state, item, practice._question(item, state, self.rng), NOW, self.rng)
        practicestore.coach_save(session, state["persona"], state)
        return item

    def he_says(self, *heard, at=NOW + 5, **more):
        """His line as several recognisers wrote it, with what the model answers to it."""
        if more:
            self.model.side_effect = None
            self.model.return_value = reply(**more)
        return asyncio.run(practice.take(heard[0], now=at, rng=self.rng, heard=heard, item_id=self.state["item"]["id"]))

    def asked_of_the_model(self):
        return self.model.await_args.args[1]

    def tries(self, word):
        return [(one["how"], bool(one["right"])) for one in practicestore.japanese_history()["tries"] if one["word"] == word]


class SentenceCase(Case):
    def test_a_word_used_in_a_sentence_is_stronger_proof_than_the_word(self):
        coach.mark("お茶", True, "おちゃ", "tea", now=NOW - 3 * 86400)
        self.asks(THREE)
        out = self.he_says("三つお茶ください", answer="right", say="Three teas, coming up.", used=["三つ", "お茶"])
        self.assertEqual((out["verdict"], out["say"][0]), ("right", "Three teas, coming up."))
        self.assertEqual((self.tries("三つ"), self.tries("お茶")[-1]), ([("used", True)], ("used", True)))
        self.assertEqual(self.card("三つ", coach.SAID)["box"], 2)
        coach.mark("駅", True, "えき", "station", coach.SAID, NOW)
        self.assertEqual(self.card("駅", coach.SAID)["box"], 1)
        self.assertEqual((coach.colour_of("三つ"), coach.colour_of("駅")), (green.YELLOW, green.RED))

    def test_green_still_takes_its_separate_days(self):
        for n in range(3):
            coach.mark("駅", True, "えき", "station", green.USED, NOW + n * 60)
        self.assertEqual(coach.colour_of("駅"), green.YELLOW)

    def test_a_negated_or_inflected_word_is_the_word(self):
        for line, said in (("大きい", "その犬は大きくないです"), ("寒い", "昨日は寒かったけど元気"), ("行く", "学校に行きました")):
            with self.subTest(said=said):
                self.asks(line)
                self.he_says(said, answer="right", used=[line])
                self.assertEqual(self.tries(line), [("used", True)])

    def test_his_own_sentence_with_the_word_counts_even_when_the_model_disagrees_with_it(self):
        self.asks("大きい")
        out = self.he_says("この犬は大きくないです", answer="wrong", say="Not big, you say.", missed=["大きい"])
        self.assertEqual((out["verdict"], self.tries("大きい"), self.state["missed"]), ("right", [("used", True)], 0))

    def test_a_joke_with_the_word_in_it_is_played_along_with(self):
        self.asks("大きい")
        out = self.he_says("ミリムは大きいじゃない", answer="right", say="Big enough to eat your lunch.", used=["大きい"])
        self.assertEqual((out["verdict"], out["say"][0]), ("right", "Big enough to eat your lunch."))

    def test_only_words_a_reading_holds_are_credited(self):
        for word, reading in (("猫", "ねこ"), ("水", "みず")):
            coach.mark(word, True, reading, "", now=NOW - 3 * 86400)
        self.asks("大きい")
        self.he_says("猫は大きいです", answer="right", used=["猫", "水", "大きい"])
        self.assertEqual((self.tries("猫")[-1], len(self.tries("水"))), (("used", True), 1))

    def test_a_word_from_the_question_is_only_said_back(self):
        coach.mark("猫", True, "ねこ", "cat", now=NOW - 3 * 86400)
        self.asks("大きい")
        session, state = practice._open()
        state["question"] = "A 猫 the size of a sofa walks by. Tell me it is big."
        practicestore.coach_save(session, state["persona"], state)
        self.he_says("猫は大きいです", answer="right", used=["猫", "大きい"])
        self.assertEqual(len(self.tries("猫")), 1)

    def test_another_word_for_the_same_is_right_and_marks_nothing(self):
        self.asks("おいしい")
        out = self.he_says("うまい", answer="right", used=["うまい"])
        self.assertEqual((out["verdict"], self.tries("おいしい"), self.state["missed"]), ("right", [], 0))


class HearingCase(Case):
    def test_a_probable_mishearing_is_never_a_miss(self):
        for heard in (("Mitts.", "ミツツ。", "ミッツー"), ("ミズ。", "みつ"), ("Mittens.",), ("光。", "ミッツ")):
            with self.subTest(heard=heard):
                self.asks(THREE)
                out = self.he_says(*heard, answer="wrong", say="Not that one.", moves=False)
                self.assertNotEqual(out["verdict"], "wrong")
                self.assertEqual((self.tries("三つ"), self.state["missed"]), ([], 0))

    def test_a_real_wrong_answer_is_still_a_miss(self):
        for line, heard in (("寒い", ("暑い", "あつい", "Atsui.")), ("安い", ("高いです。", "Takai.")), ("犬", ("猫。", "Neko.")),
                            (THREE, ("二つ。", "ふたつ")), ("雨", ("水", "みず"))):
            with self.subTest(heard=heard):
                word = self.asks(line)["target"]
                before = len(self.tries(word))
                out = self.he_says(*heard, answer="wrong", say="That is another one.", missed=[word])
                self.assertEqual((out["verdict"], self.tries(word)[before:]), ("wrong", [("said", False)]))

    def test_the_model_is_told_when_a_reading_comes_close(self):
        self.asks(THREE)
        self.he_says("みっちゅ", "Mitts.", answer="unclear", moves=False)
        self.assertIn("sounds close to 三つ", self.asked_of_the_model())
        self.assertIn("- Mitts.", self.asked_of_the_model())
        self.asks(THREE)
        self.he_says("二つ", "Futatsu.", answer="wrong")
        self.assertNotIn("sounds close", self.asked_of_the_model())

    def test_right_by_ear_alone_counts_but_records_nothing(self):
        self.asks(THREE)
        out = self.he_says("みっちゅ", "Mitts.", answer="right", say="三つ, yes.")
        self.assertIn("三つ", self.state["told"])
        self.assertEqual((out["verdict"], self.tries("三つ")), ("right", []))
        self.assertIn("三つ", [back["item"]["line"] for back in self.state["again"]])

    def test_he_is_never_asked_for_the_same_word_over_and_over(self):
        item = self.asks(THREE)
        out = self.he_says("ムツ?", answer="unclear", say="I nearly had that.", ask="Three buns, please. Which word is the three?", moves=False)
        self.assertEqual((out["verdict"], out["coach"]["id"]), ("unclear", item["id"]))
        out = self.he_says("ムズ", answer="unclear", say="Close enough for me.", moves=False)
        self.assertNotEqual(out["coach"]["id"], item["id"])
        self.assertIn("三つ", out["reply"])
        item = self.asks(THREE)
        self.he_says("ムツ?", answer="unclear", moves=False)
        self.he_says("ムズ", answer="unclear", moves=False)
        self.assertEqual(self.state["rest"], ["三つ"])
        for turn in range(12):
            self.assertNotEqual(practice.choose(self.state, NOW + 600 + turn, self.rng)["target"], "三つ")

    def test_the_readings_of_a_phone_clip_are_found_by_its_words(self):
        self.asks(THREE)
        practice.remember("Mitts.", ["Mitts.", "三つ"])
        self.model.side_effect = None
        self.model.return_value = reply("right")
        asyncio.run(practice.take("Mitts.", now=NOW + 5, rng=self.rng))
        self.assertIn("- 三つ", self.asked_of_the_model())
        self.assertEqual(self.tries("三つ"), [("said", True)])


    def test_two_recognisers_that_wrote_the_same_other_word_make_a_miss(self):
        self.asks("犬")
        self.he_says("机", "机", "Scooter.", answer="wrong", missed=["犬"])
        self.assertEqual(self.tries("犬"), [("said", False)])
        self.asks("暑い")
        self.he_says("浅い", "浅い", "Asai.", answer="wrong")
        self.assertEqual(self.tries("暑い"), [])

    def test_a_repeat_after_the_voice_is_never_a_miss_nor_a_line_of_his_own(self):
        self.asks("犬", answers.SAY_AFTER)
        out = self.he_says("猫", "ねこ", answer="wrong", missed=["犬"], moves=False)
        self.assertEqual((out["verdict"], self.tries("犬")), ("unclear", []))
        long = next(item for item in practice.practice_words.BANK if len(item["words"]) > 1)
        self.asks(long, answers.SAY_AFTER)
        self.assertEqual(self.he_says(long["line"])["verdict"], "right")
        self.assertEqual({how for how, _ in self.tries(long["words"][0]["word"])}, {"echo"})

    def test_the_readings_of_a_clip_serve_one_answer(self):
        practice.remember("猫", ["猫", "犬"])
        practice.remember("猫", ["猫"])
        self.assertEqual(practice._readings("猫", "猫"), ["猫"])


class PacingCase(Case):
    """The coach waits after hints and partial understanding instead of rushing to the next word."""

    def test_a_hint_stays_on_the_word_for_him_to_try_again(self):
        item = self.asks(THREE)
        out = self.he_says("Can I have a hint?", answer="none", say="It starts like meeting.", ask="Three of them. What is three?", moves=False)
        self.assertEqual(out["coach"]["id"], item["id"], "should stay on the same word after a hint")
        self.assertEqual(self.tries("三つ"), [], "a hint should not mark anything")

    def test_a_bad_hint_complaint_gives_a_better_hint_and_stays(self):
        item = self.asks(THREE)
        self.he_says("I don't remember.", answer="none", say="It starts like meeting.", moves=False)
        out = self.he_says("That was not a hint at all, give me something better.", answer="none",
                           say="Think of three little mittens. The word is close to that sound.", ask="Three things. What is three?", moves=False)
        self.assertEqual(out["coach"]["id"], item["id"], "should stay on the same word after hint complaint")
        self.assertEqual(self.tries("三つ"), [], "a complaint about a hint should not mark anything")

    def test_partial_understanding_stays_on_the_word(self):
        item = self.asks("お願いします")
        out = self.he_says("I get the します part, but what does お願い mean on its own?", answer="none",
                           say="お願い comes from 願う, to wish. Together, it is please.", ask="So what is she asking for?", moves=False)
        self.assertEqual(out["coach"]["id"], item["id"], "should stay on the word when he partially understands")

    def test_first_wrong_gives_a_hint_and_stays(self):
        item = self.asks(THREE)
        out = self.he_says("ふたつ", answer="wrong", say="Close, but that's two. Think of the number after.", moves=False)
        self.assertEqual(out["coach"]["id"], item["id"], "first wrong should stay on the word")
        self.assertEqual(self.state["missed"], 0, "first wrong should not count as missed yet")

    def test_second_wrong_reveals_and_moves_on(self):
        item = self.asks(THREE)
        self.he_says("ふたつ", answer="wrong", say="Not two. Think of one more.", moves=False)
        out = self.he_says("よっつ", answer="wrong", say="That's four. The word is 三つ, like meeting.", moves=True, missed=["三つ"])
        self.assertNotEqual(out["coach"]["id"], item["id"], "second wrong should move on")

    def test_just_tell_me_after_trying_reveals_and_moves_on(self):
        item = self.asks(THREE)
        self.he_says("I don't know.", answer="none", say="Have a guess.", moves=False)
        self.he_says("ふたつ", answer="wrong", say="Close, but that's two. Think of one more.", moves=False)
        out = self.he_says("Just tell me.", answer="none", say="It is 三つ, as in 三つください, three please.", moves=True, missed=["三つ"])
        self.assertNotEqual(out["coach"]["id"], item["id"], "should move on after he explicitly gives up")


class TalkCase(Case):
    def test_a_question_about_the_context_gets_a_scene_and_his_reply_is_a_reply_to_it(self):
        item = self.asks(THREE)
        out = self.he_says("For what exactly?", answer="none", say="Buns, at a bakery.", ask="The baker looks up. Ask for three buns.", moves=False)
        self.assertEqual((out["say"], out["coach"]["id"]), (["Buns, at a bakery.", "The baker looks up. Ask for three buns."], item["id"]))
        self.he_says("三つください", answer="right", used=["三つ"])
        prompt = self.asked_of_the_model()
        self.assertIn("The baker looks up. Ask for three buns.", prompt)
        self.assertIn("He: For what exactly?", prompt)
        self.assertEqual(self.tries("三つ"), [("used", True)])

    def test_a_complaint_is_answered_and_marks_nothing(self):
        self.asks(THREE)
        out = self.he_says("This is useless, I keep saying it and you never hear me.", answer="none", say="Then my ears are the trouble. It is 三つ.",
                           ask="A friend wants two.", moves=True)
        self.assertEqual((self.tries("三つ"), self.state["missed"]), ([], 0))
        self.assertIn("my ears", out["say"][0])

    def test_not_knowing_something_else_is_no_miss(self):
        for line in ("I have said it all evening and I don't know if the microphone is broken or you are.",
                     "I said it twice, no idea what else I can do for you, it is the same word every time you ask."):
            with self.subTest(line=line):
                self.asks(THREE)
                self.he_says(line, answer="none", say="My ears, not you. 三つ it is.", moves=True)
                self.assertEqual((self.tries("三つ"), self.state["missed"]), ([], 0))
                self.asks(THREE)
                self.he_says(line, answer="none", say="My ears, not you.", moves=False)
                self.assertFalse(self.state["item"].get("guessing"))
        self.assertFalse(answers.gives_up("I don't know how the microphone works", "三つ", []))
        for line, missed in (("I don't know.", []), ("No idea.", []), ("I give up because this is too hard", ["三つ"]),
                             ("I don't remember if it was futatsu or the other one", ["みっつ"])):
            self.assertTrue(answers.gives_up(line, "三つ", missed), line)

    def test_not_knowing_is_a_miss_once_he_is_told(self):
        item = self.asks(THREE)
        out = self.he_says("I don't remember.", answer="none", say="It starts like meeting.", ask="Three buns. What is the three?", moves=False)
        self.assertEqual((out["coach"]["id"], self.tries("三つ")), (item["id"], []))
        self.he_says("I really don't know.", answer="none", say="It is 三つ.", moves=True, missed=["三つ"])
        self.assertEqual(self.tries("三つ"), [("said", False)])
        self.assertIn("三つ", self.state["told"])

    def test_what_he_was_told_a_moment_ago_is_no_proof(self):
        self.asks(THREE)
        self.he_says("Just give me a sentence with it.", answer="none", say="三つください, three please.", ask="Now you. Three buns, please.", moves=False)
        self.he_says("三つください", at=NOW + 20, answer="right", used=["三つ"])
        self.assertEqual(self.tries("三つ"), [("told say", True)])

    def test_a_word_he_never_got_is_told_even_when_the_model_forgets(self):
        self.asks("寒い")
        out = self.he_says("暑い", answer="wrong", say="Other way round.", missed=["寒い"])
        self.assertIn("寒い", out["reply"])

    def test_no_word_goes_on_for_ever(self):
        item = self.asks(THREE)
        for turn in range(practice.TALKS):
            self.assertEqual(self.state["item"]["id"], item["id"])
            out = self.he_says(f"And what about number {turn}, tell me a story", answer="none", say="Well.", moves=False)
        self.assertNotEqual(out["coach"]["id"], item["id"])

    def test_the_question_that_follows_is_the_models_only_when_it_can_be_asked(self):
        self.asks(THREE)
        following = self.state["plan"]["item"]
        good = f"A friend says {following['line']}. What is she telling you?" if following["kind"] == answers.MEAN else "Go on, then."
        out = self.he_says("三つください", answer="right", ask=good)
        self.assertEqual(out["say"][-1], good)
        self.asks("大きい")
        session, state = practice._open()
        state["plan"]["item"] = practice._item(practice.practice_words.BY_LINE["水"], answers.SAY, "水")
        state["plan"]["question"] = "READY"
        practicestore.coach_save(session, state["persona"], state)
        out = self.he_says("犬は大きいです", answer="right", ask="水 is water. How do you say water?")
        self.assertEqual(out["say"][-1], "READY")


class WhoCase(Case):
    def test_a_plain_answer_needs_no_model(self):
        for line, kind, said in (("水", answers.SAY, "水です"), ("水", answers.MEAN, "It means water."), ("水", answers.SAY_AFTER, "みず")):
            with self.subTest(said=said):
                self.asks(line, kind)
                self.assertEqual(self.he_says(said)["verdict"], "right")

    def test_practice_ends_when_he_says_so_also_misheard(self):
        for said in ("stop", "End coach mode.", "Code mode end.", "couch mode off"):
            self.asks("水")
            self.assertEqual(self.he_says(said)["verdict"], answers.STOP)
            self.assertFalse(coach.coaching())
        self.asks("水")
        out = self.he_says("Honestly I think we have done plenty of this tonight", answer="stop")
        self.assertEqual((out["verdict"], coach.coaching()), (answers.STOP, False))

    def test_a_short_line_is_never_an_order_or_the_end(self):
        for answer in ("other", "stop"):
            item = self.asks("水")
            out = self.he_says("Got it?", answer=answer)
            self.assertEqual((out["verdict"], out["coach"]["id"], coach.coaching()), ("misheard", item["id"], True))
            self.asks("水")
            self.assertIsNotNone(self.he_says("電気を消してくださいね今すぐ", answer=answer))
            self.assertTrue(coach.coaching())

    def test_he_may_stop_in_his_own_words_while_japanese_is_asked_for(self):
        self.asks("犬")
        self.he_says("I think that will do for tonight, let us leave it there", "今夜はもう終わりにします", answer="stop")
        self.assertFalse(coach.coaching())

    def test_a_request_of_its_own_goes_to_the_main_brain_and_stays_unmarked(self):
        self.asks("水")
        self.assertIsNone(self.he_says("Could you look up how long the trip to the coast takes on Friday", answer="other"))
        self.assertEqual(self.tries("水"), [])

    def test_without_an_answer_of_the_model_practice_goes_on_by_rule(self):
        self.asks("水")
        self.model.side_effect = RuntimeError("down")
        judge = mock.Mock(ask=mock.AsyncMock(side_effect=RuntimeError("down")))
        with mock.patch.object(practice, "_model", return_value=judge):
            out = self.he_says("what a day this has been so far")
            self.assertEqual((out["verdict"], bool(out["reply"])), ("misheard", True))
            out = self.he_says("水をください")
        self.assertEqual((out["verdict"], self.tries("水")), ("right", [("used", True)]))

    def test_a_question_about_the_word_is_no_answer_without_the_model(self):
        self.asks("水", answers.SAY_AFTER)
        self.model.side_effect = RuntimeError("down")
        judge = mock.Mock(ask=mock.AsyncMock(return_value='{"kind": "explain", "right": false, "say": "It is water"}'))
        with mock.patch.object(practice, "_model", return_value=judge):
            out = self.he_says("what does 水 mean")
        self.assertEqual((out["verdict"], self.tries("水")), ("explain", []))

    def test_a_line_sent_while_the_tutor_thinks_does_not_lose_the_first(self):
        item = self.asks("大きい")

        async def slow(*_):
            await asyncio.sleep(0.05)
            return reply("right", used=["大きい"])

        async def turn():
            first = asyncio.create_task(practice.take("犬は大きいです", now=NOW + 5, rng=self.rng, item_id=item["id"]))
            await asyncio.sleep(0.02)
            practice.peek(item["id"], "猫は大きいです")
            return await first

        self.model.side_effect = slow
        self.assertEqual(asyncio.run(turn())["verdict"], "right")

    def test_a_key_goes_only_to_the_provider_it_is_for(self):
        self.assertTrue(tutor.ready())
        settings.set_setting("llm_base_url", "https://api.example.com/v1")
        self.assertFalse(tutor.ready())

    def test_the_turn_begun_while_he_spoke_is_the_one_that_is_used(self):
        item = self.asks("大きい")
        self.model.side_effect = None
        self.model.return_value = reply("right", used=["大きい"])

        async def turn():
            self.assertTrue(practice.peek(item["id"], "犬は大きいです"))
            self.assertTrue(practice.peek(item["id"], "犬は大きいです"))
            self.assertFalse(practice.peek(item["id"], "大きい"))
            return await practice.take("犬は大きいです", now=NOW + 5, rng=self.rng, item_id=item["id"])

        self.assertEqual(asyncio.run(turn())["verdict"], "right")
        self.model.assert_awaited_once()


class AheadCase(Case):
    def test_what_follows_a_right_answer_is_written_while_he_thinks(self):
        item = self.asks("水")
        following = self.state["plan"]["item"]
        ask = f"A friend says {following['line']}. What is she telling you?"
        self.model.side_effect = None
        self.model.return_value = json.dumps({"say": "Here is your glass.", "ask": ask}, ensure_ascii=False)

        async def wait():
            practice.ahead_soon()
            practice.ahead_soon()
            return await practice.ahead(item["id"])

        self.assertEqual(asyncio.run(wait())[0], "Here is your glass.")
        self.model.assert_awaited_once()
        self.assertEqual(self.he_says("みず")["say"][0], "Here is your glass.")

    def test_words_for_a_question_that_is_over_are_dropped(self):
        self.asks("水")
        session, state = practice._open()
        plan = state["plan"]["id"]
        self.he_says("みず")
        self.assertFalse(practice._ready_ahead(session, plan, {"say": "Late.", "ask": ""}))
        self.assertNotEqual(self.state["plan"]["right"], "Late.")


class WordsCase(unittest.TestCase):
    def test_a_line_is_fit_to_be_said(self):
        for given, wanted in (("Well done! That's *mizu* - water.", "Well done. That's みず, water."), ("**水** (mizu) it is", "水 it is"),
                              ("Two — as in 二つ", "Two, as in 二つ"), ("“Hello” there", "Hello there")):
            self.assertEqual(tutor.usable(given, 40), wanted)
        self.assertEqual(tutor.usable("One two three. Four five six. Seven eight.", 6), "One two three. Four five six.")

    def test_a_question_never_answers_itself(self):
        water = dict(line="水", reading="みず", meaning="water", target="水", accept=["水", "みず"], kind=answers.SAY)
        for question, good in (("You are thirsty. Ask for water.", True), ("Ask for 水.", False), ("It starts with みず, say it.", False), ("", False)):
            self.assertEqual(tutor.opens(question, water), good, question)
        water.update(kind=answers.MEAN, accept=["water"])
        for question, good in (("She points at the tap and says 水. What is she telling you?", True), ("What is she telling you?", False),
                               ("水 is water, right?", False)):
            self.assertEqual(tutor.opens(question, water), good, question)

    def test_an_answer_that_cannot_be_read_is_no_answer(self):
        for raw in ("", "sure thing", "[]", '{"answer": "maybe", "say": "x"}', '{"answer": "right", "say": ""}'):
            with self.assertRaises(ValueError):
                tutor.read(raw)

    def test_the_model_is_asked_once_more_after_an_error_at_once(self):
        ask = mock.AsyncMock(side_effect=[RuntimeError("down"), reply("right")])
        self.assertEqual(asyncio.run(tutor.turn("milim", "x", ask))["answer"], "right")
        ask = mock.AsyncMock(side_effect=RuntimeError("down"))
        self.assertIsNone(asyncio.run(tutor.turn("milim", "x", ask)))
        self.assertEqual(ask.await_count, 2)

    def test_both_personas_keep_their_manner(self):
        self.assertIn("butler", tutor.system("diablo"))
        self.assertIn("Never call him sir", tutor.system("milim"))

    def test_no_prompt_breaks_the_house_rules(self):
        for rules in (tutor.RULES, tutor.AHEAD, *tutor.MANNER.values()):
            self.assertNotRegex(rules, "[!–—]")


class SoundCase(unittest.TestCase):
    def test_close_is_told_from_another_word(self):
        for heard, wanted, near, other in (("ミッツー", "みっつ", True, False), ("二つ", "みっつ", False, True), ("暑い", "さむい", True, True),
                                           ("フタチお茶ください", "ふたつ", True, False), ("高い", "やすい", False, True), ("みっつ", "みっつ", True, False)):
            with self.subTest(heard=heard, wanted=wanted):
                self.assertEqual((answers.near(heard, [wanted]), answers.another(heard, [wanted])), (near, other))

    def test_readings_that_disagree_give_him_the_benefit_of_the_doubt(self):
        self.assertFalse(answers.clearly_other(["みっちゅ", "六つ", "Mitts."], ["三つ", "みっつ"]))
        self.assertTrue(answers.clearly_other(["六つ", "むっつ", "Moots."], ["三つ", "みっつ"]))
        self.assertFalse(answers.clearly_other(["三つ", "六つ", "むっつ"], ["三つ", "みっつ"]))

    def test_the_plain_number_is_no_other_word_for_what_is_counted(self):
        self.assertFalse(answers.clearly_other(["San.", "さん。", "さん"], ["三つ", "みっつ"]))
        self.assertTrue(answers.clearly_other(["Roku.", "六。", "ろく"], ["三つ", "みっつ"]))

    def test_the_reading_told_the_word_is_not_asked_when_another_word_was_heard(self):
        told = mock.Mock(return_value=("三つ", None))
        self.assertEqual(japanesefirst.pick("Moots.", [lambda: ("六つ", None), lambda: ("むっつ", None)], ["三つ", "みっつ"], biased=told), "六つ")
        told.assert_not_called()
        kept = []
        self.assertEqual(japanesefirst.pick("Mitts.", [lambda: ("みっちゅ", None)], ["三つ", "みっつ"], biased=told, kept=kept), "三つ")
        self.assertEqual(kept, ["三つ", "みっちゅ", "Mitts."])


class EvalCase(Case):
    """evals/tutor without a model: its lines can be asked, and code alone never marks a misheard one wrong."""

    def test_the_lines_are_sound(self):
        self.assertEqual(len({entry["title"] for entry in LINES}), len(LINES))
        for entry in LINES:
            with self.subTest(line=entry["title"]):
                self.assertLessEqual(set(entry["answer"]), set(tutor.ANSWERS))
                self.assertIn(entry["heard"][0], evaluate.told(entry))
                self.assertTrue(tutor.opens(entry["asked"], evaluate.item(entry["word"], entry["kind"])))

    def test_a_wrong_answer_is_another_word_and_a_misheard_one_is_not(self):
        for entry in LINES:
            if entry["kind"] == answers.SAY:
                with self.subTest(line=entry["title"]):
                    open_one = evaluate.item(entry["word"], entry["kind"])
                    self.assertEqual(answers.clearly_other(entry["heard"], open_one["accept"]), entry["title"].startswith("wrong")
                                     or entry["title"] in OTHER_WORDS)


OTHER_WORDS = ("the other word, heard badly", "another word for it")


class ServerTutorCase(ServerCase):
    def test_the_ears_send_every_reading_and_fetch_what_comes_next(self):
        practice.start("milim", server.time.time(), self.rng)
        item = self.state["item"]
        with mock.patch.object(practice, "take", mock.AsyncMock(return_value=None)) as take:
            self.client.post("/v1/coach/answer", headers=HEADERS, json={"text": "a", "heard": ["a", "b"], "item": item["id"]})
        self.assertEqual(take.await_args.kwargs["heard"], ["a", "b"])
        ahead = self.client.get("/v1/coach/ahead", headers=HEADERS, params={"item": item["id"]}).json()["ahead"]
        self.assertEqual(ahead, practice.public(self.state)["ahead"])
        self.assertEqual(self.client.get("/v1/coach/ahead", headers=HEADERS, params={"item": "gone"}).json()["ahead"], [])


if __name__ == "__main__":
    unittest.main()

"""What a practice session of 2026-12-14 got wrong, with invented lines: a long answer that was not understood, a miss
that counted as right, questions that did not say what they wanted, and a word that came back in the same scene."""

import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answers, furigana, settings
from hub.parts.practice import coach, green, practice, practice_lines, tutor
from hub.parts.practice import grammar, store as practicestore
from tests.test_practice import NOW
from tests.test_tutor import Case, reply

DAY = 86400
LONG = ("So 水 is the water, and ください is the polite bit at the end that asks for it, so water please, and the を is what I "
        "am guessing at, it points at what I want, and would it still work without it?")


class Talk(Case):
    def question(self, text):
        session, state = practice._open()
        state["question"] = text
        practicestore.coach_save(session, state["persona"], state)
        return text

    def lines(self):
        return practice.view()["session"]["lines"]


class LongAnswerCase(Talk):
    def test_a_long_answer_gets_more_time_than_a_word(self):
        self.assertEqual(tutor.within("water"), tutor.TURN_S + 1 / tutor.WORDS_A_S)
        self.assertEqual(tutor.within(LONG * 3), tutor.LONG_S)

    def test_an_answer_the_model_cannot_write_down_is_asked_for_again(self):
        ask = mock.AsyncMock(side_effect=["", reply("right", "Exactly, water.")])
        found = asyncio.run(tutor.turn("milim", "prompt", ask, said=LONG))
        self.assertEqual((found["answer"], ask.await_count), ("right", 2))

    def test_without_the_model_the_meaning_in_a_long_answer_still_counts(self):
        self.asks("水", answers.MEAN)
        with mock.patch.object(practice, "SLOW_S", -1.0):
            self.model.side_effect = RuntimeError("down")
            out = self.he_says(LONG)
        self.assertEqual(out["verdict"], answers.RIGHT)

    def test_a_line_nobody_understood_gets_the_same_question_word_for_word(self):
        self.asks("水", answers.MEAN)
        asked = self.question("The waiter holds up a jug and I nod, お水. What did I just say?")
        with mock.patch.object(practice, "SLOW_S", -1.0):
            self.model.side_effect = RuntimeError("down")
            out = self.he_says("the thing over there with the lid on it that he sells")
        self.assertEqual((out["verdict"], out["say"][-1], out["coach"]["question"]), ("misheard", asked, asked))

    def test_an_unclear_word_gets_the_same_question_too(self):
        self.asks("寒い", answers.SAY)
        asked = self.question("Your breath turns white at the bus stop. Tell me in Japanese that it is cold.")
        out = self.he_says("Some we", "サムイー", answer="unclear", say="I heard something like サム.", ask="Once more, how do you say cold in Japanese?")
        self.assertEqual(out["say"], ["I heard something like サム.", asked])


class CorrectedCase(Talk):
    def test_another_word_is_said_back_with_a_clue_and_he_tries_again(self):
        self.asks("食べる", answers.SAY)
        self.model.side_effect, self.model.return_value = None, reply("right", say="So close. It is 食べる, with a be.")
        out = asyncio.run(practice.take("I would say kaeru kaeranai, for eating", now=NOW + 5, rng=self.rng,
                                        heard=("I would say kaeru kaeranai, for eating", "帰る帰らない"), item_id=self.state["item"]["id"]))
        self.assertEqual((out["verdict"], out["coach"]["id"]), ("wrong", self.state["item"]["id"]))
        self.assertIn("帰る帰らない", out["say"][0])
        self.assertNotIn("食べる", " ".join(out["say"]))

    def test_a_word_he_was_given_is_no_right_answer_and_no_miss(self):
        for more in ({"say": "So close, one sound off."},):
            with self.subTest(**more):
                self.asks("食べる", answers.SAY)
                before = self.state["right"], self.state["missed"], self.tries("食べる")
                self.model.side_effect, self.model.return_value = None, json.dumps({**json.loads(reply("right", **more)), "corrected": "食べる" not in more["say"]})
                out = asyncio.run(practice.take("I would say kaeru kaeranai, for eating", now=NOW + 5, rng=self.rng, heard=("I would say kaeru kaeranai, for eating", "帰る帰らない"),
                                                item_id=self.state["item"]["id"]))
                self.assertEqual(out["verdict"], practice.CORRECTED)
                self.assertFalse(out["was"]["right"])
                self.assertEqual((self.state["right"], self.state["missed"], self.tries("食べる")), before)
                self.assertIn("食べる", [back["item"]["target"] for back in (*self.state["again"], *self.state["late"])] + [self.state["item"]["target"]])

    def test_a_word_he_said_himself_counts_whatever_else_he_said(self):
        self.asks("食べる", answers.SAY)
        out = self.he_says("Tomeru, no, taberu!", "止める、食べる", answer="right", say="食べる, there it is.", used=["食べる"])
        self.assertEqual((out["verdict"], self.state["right"]), (answers.RIGHT, 1))


class ObjectionCase(Talk):
    def test_being_told_it_is_wrong_asks_what_is(self):
        for text in ("No, that's not right.", "You got that wrong, listen.", "Wait, that is not what I said.", "Hey, you misheard me."):
            with self.subTest(text=text):
                item = self.asks("水", answers.MEAN)
                asked = self.state["question"]
                out = self.he_says(text)
                self.assertEqual((out["verdict"], out["coach"]["id"], out["coach"]["question"]), (practice.OBJECTION, item["id"], asked))
                self.assertIn(out["reply"], sum(practice_lines.WHAT_IS_WRONG.values(), ()))
        self.model.assert_not_awaited()

    def test_saying_what_is_wrong_goes_to_the_tutor(self):
        for text in ("No, that's wrong, I said going home.", "That is the wrong train.", "What is wrong with it?"):
            self.assertFalse(answers.objects(text), text)


class QuestionCase(Talk):
    def test_a_question_the_japanese_itself_answers_is_not_asked(self):
        item = self.asks("水", answers.MEAN)
        for question, good in (("The tap runs with 水 all day. So what runs?", False), ("I fill a glass and say 水. What is in the glass?", False),
                               ("I fill a glass and say 水. What does it mean?", True), ("She hands me a glass and says 水. What is she telling me?", True),
                               ("A child points at the pond and says 水. What is that in English?", True)):
            self.assertEqual(tutor.opens(question, item), good, question)

    def test_every_question_names_the_language_it_wants(self):
        for kind, wanted in ((answers.SAY, "Japanese"), (answers.MEAN, "English")):
            item = self.asks("お茶", kind)
            self.assertIn(wanted, practice._question(item, self.state, self.rng))


class HistoryCase(Talk):
    def test_the_tutor_knows_what_he_has_done_with_the_word(self):
        for days, right in ((3, False), (2, False), (1, True)):
            coach.mark("安い", right, "やすい", "cheap", now=NOW - days * DAY)
        told = practice._history(self.asks("安い", answers.MEAN), NOW)
        self.assertIn("It is red on his screen", told)
        self.assertIn("1 times right and 2 times wrong, the last time yesterday", told)
        self.assertNotIn("never", told)
        self.assertIn("never been asked", practice._history(self.asks("水", answers.MEAN), NOW))


class GrammarCase(Talk):
    def setUp(self):
        super().setUp()
        if not furigana.available():
            self.skipTest("no reader for Japanese here")

    def test_it_is_explained_then_hinted_at_then_left_alone(self):
        line = "庭で本を読みます"
        self.assertEqual(grammar.points(f"What does {line} mean?"), ["で", "を"])
        self.assertIn("explain で now", grammar.brief(line))
        grammar.note(told=["で", "を particle", "です"], now=NOW)
        self.assertIn("Explained before", grammar.brief(line))
        for days in (1, 2, 3):
            grammar.note(shown=["で"], now=NOW + days * DAY)
        self.assertEqual((grammar.standing("で"), grammar.standing("を")), (grammar.KNOWN, grammar.TOLD))
        self.assertIn("say nothing about them: で", grammar.brief(line))

    def test_the_wish_lasts_and_can_be_taken_back(self):
        self.assertTrue(grammar.on())
        self.asks("水", answers.MEAN)
        self.he_says("Please stop explaining the particles to me.", answer="none", say="As you like.")
        self.assertEqual((settings.get("japanese.grammar"), grammar.brief("庭で本を読みます")), ("off", ""))
        self.he_says("Could you explain the grammar every time, until I have it?", answer="none", say="Gladly.")
        self.assertTrue(grammar.on())
        for text, wish in (("The grammar in this one is odd.", None), ("I don't understand the grammar.", None), ("I always forget the particle.", None),
                           ("What happens without the particle?", None), ("I don't know what the particle does.", None), ("Not enough grammar.", None),
                           ("Don't explain the grammar.", False), ("Enough grammar.", False), ("You can stop going over the particles.", False),
                           ("Don't stop explaining the grammar.", True), ("From now on, explain the particles.", True)):
            with self.subTest(text):
                self.assertIs(answers.grammar_wish(text), wish)

    def test_the_tutor_is_told_and_what_it_explains_is_kept(self):
        self.asks("水", answers.MEAN)
        self.question("A thirsty hiker at the hut calls out 水をください. What does the hiker want?")
        self.model.side_effect, self.model.return_value = None, json.dumps({**json.loads(reply("right", "Water it is, and を marks what you ask for.")), "explained": ["を"]})
        asyncio.run(practice.take("You are after some of that water over there", now=NOW + 5, rng=self.rng, item_id=self.state["item"]["id"]))
        self.assertIn("explain を now", self.asked_of_the_model())
        self.assertEqual(grammar.standing("を"), grammar.TOLD)


class SpacingCase(Talk):
    def test_a_missed_word_waits_for_others_and_comes_in_another_scene(self):
        self.asks("お茶", answers.MEAN)
        first = self.state["question"]
        self.he_says("Just tell me.", answer="none", say="It means tea.", moves=True)
        seen, at = [], NOW + 10
        for _ in range(9):
            at += 40
            item = self.state["item"]
            if item["target"] == "お茶":
                self.assertNotEqual(self.state["question"], first)
                self.assertNotIn(first, self.state["question"])
                break
            seen.append(item["target"])
            self.he_says(item["accept"][0], at=at, answer="right", say="Yes.", moves=True)
        self.assertGreaterEqual(len(seen), practice.APART - 1)
        self.assertLess(len(seen), 9)

    def test_asked_again_the_question_is_set_in_another_scene_whatever_stands_behind_it(self):
        more = 0
        for source in practice.practice_words.BY_LINE.values():
            for kind in (answers.SAY, answers.MEAN):
                item = self.asks(source, kind)
                state = self.state
                known = [known for _, known in practice._ways(item, state, self.rng)]
                if len(known) > 1:
                    more += 1
                    again = practice._again(state, self.rng, other=True)
                    self.assertFalse([one for one in known if one in again and one in state["question"]], (item["line"], kind))
        self.assertGreater(more, 50)

    def test_three_others_come_between(self):
        self.asks("お茶", answers.MEAN)
        _, state = practice._open()
        state.update(count=5)
        practice._comes_back(state, NOW)
        state["again"] = state.pop("late")
        for count, back in ((8, False), (9, True)):
            chosen = practice.choose(dict(state, count=count, again=list(state["again"])), NOW + 100, self.rng)
            self.assertEqual(bool(chosen.get("back")), back, count)

    def test_a_word_that_will_not_stick_rests_until_the_next_session(self):
        item = self.asks("お茶", answers.MEAN)
        _, state = practice._open()
        state["times"]["お茶"] = practice.MOST
        practice._comes_back(state, NOW)
        self.assertEqual((state["late"], state["rest"]), ([], [item["target"]]))


class WordsStayCase(Talk):
    def test_what_he_said_is_on_screen_with_what_it_was_understood_as(self):
        self.asks("寒い", answers.SAY)
        out = self.he_says("Some we", "サムイー", answer="unclear", say="Once more?", heard="寒い")
        last = out["coach"]["last"]
        self.assertEqual((last["id"], last["text"], last["understood"], last["mark"]), (out["coach"]["id"], "Some we", "寒い", "unheard"))
        self.assertEqual(self.lines()[-2]["understood"], "寒い")

    def test_a_line_he_is_done_with_comes_with_all_there_is_to_know_of_it(self):
        self.asks({"line": "お茶を飲みます", "reading": "おちゃをのみます", "meaning": "I drink tea", "accept": ["i drink tea"], "level": 1,
                   "words": [{"word": "お茶", "reading": "おちゃ", "meaning": "tea"}]}, answers.MEAN)
        was = self.he_says("I drink tea", at=5)["was"]
        self.assertEqual((was["mark"], was["said"], was["meaning"]), ("right", "I drink tea", "I drink tea"))
        self.assertEqual(was["word"], {"word": "お茶", "reading": "おちゃ", "meaning": "tea"})
        self.assertEqual([one["word"] for one in was["small"]], ["を"])

    def test_the_answer_he_is_shown_comes_without_the_reading_of_the_question(self):
        item = {"id": "a", "kind": answers.REPLY, "line": "猫が好きですか", "reading": "ねこがすきですか", "answer": "はい、好きです", "meaning": "do you like cats",
                "target": "", "words": []}
        was = practice._was(item, practice._last("はい", "", answers.RIGHT))
        self.assertEqual((was["line"], was["reading"], was["small"]), ("はい、好きです", "", []))

    def test_the_same_words_in_another_spelling_are_no_other_words(self):
        self.assertEqual(practice._last("お金。", "おかね", "right")["understood"], "")
        self.assertEqual(practice._last("It's water.", "it's water", "right")["understood"], "")

    def test_a_line_for_a_question_that_is_over_is_kept(self):
        self.asks("水", answers.MEAN)
        asyncio.run(practice.take("that would be the kettle", now=NOW + 5, rng=self.rng, item_id="another"))
        self.assertEqual([(line["text"], line["verdict"]) for line in self.lines() if line["role"] == "user"], [("that would be the kettle", "late")])

    def test_his_words_about_the_open_word_stay_among_the_lines(self):
        self.asks("水", answers.MEAN)
        self.he_says("Is it milk?", answer="wrong", say="Not milk.", moves=False)
        self.asks("水", answers.MEAN)
        self.assertIn("Is it milk?", [line["text"] for line in self.lines()])

    def test_the_end_says_plainly_what_he_knew(self):
        for line in practice_lines.STUCK:
            self.assertNotIn("stuck", line.lower())


IKURA = {"line": "いくら", "reading": "いくら", "meaning": "how much", "accept": ["いくら"], "level": 1,
         "words": [{"word": "いくら", "reading": "いくら", "meaning": "how much"}]}


class AnotherWordIsNotRightCase(Talk):
    """#811: いらい for いくら was taken as いくら and marked right."""

    def test_a_word_with_a_mora_dropped_and_one_changed_is_not_close(self):
        self.assertEqual((answers.said_right("いらい", ["いくら"]), answers.near("いらい", ["いくら"])), ("", False))
        self.assertEqual(answers.said_right("いぐら", ["いくら"]), answers.CLOSE)
        self.assertEqual(answers.said_right("えち", ["駅"]), answers.CLOSE)

    def test_the_tutor_is_not_told_he_said_the_word(self):
        self.asks(IKURA, answers.SAY)
        self.he_says("以来", "いらい", answer="wrong", say="That is いらい, since.")
        self.assertNotIn("sounds close to", self.asked_of_the_model())

    def test_another_word_the_tutor_took_as_right_is_said_back_with_a_clue(self):
        for say in ("Yes, that is it.", "Yes, いくら."):
            with self.subTest(say=say):
                self.asks(IKURA, answers.SAY)
                _, before = practice._open()
                out = self.he_says("以来", "いらい", answer="right", say=say, heard="いくら", ask="And what is water?")
                _, state = practice._open()
                self.assertEqual(out["verdict"], "wrong")
                self.assertTrue(out["say"][0].startswith(tuple(one.split("{said}")[0] + "以来" for one in practice_lines.NOT_THAT_SAID)))
                self.assertIn("starts with い", out["say"][0])
                self.assertNotIn("いくら", " ".join(out["say"]))
                self.assertEqual(out["say"][1], before["question"])
                self.assertEqual((state["right"], state["item"]["target"]), (before["right"], "いくら"))
                self.assertEqual(out["coach"]["last"]["mark"], "wrong")

    def test_the_same_question_stands_until_he_asks_for_another(self):
        self.asks(IKURA, answers.SAY)
        _, before = practice._open()
        out = self.he_says("お金", answer="wrong", say="お金 is money. Think of a shop.", ask="At the market you point at apples. How do you ask the price?", moves=False)
        self.assertEqual(out["say"][-1], before["question"])
        out = self.he_says("Can you give me another example?", answer="none", say="Of course.", ask="At the market you point at apples. How do you ask the price?", moves=False)
        self.assertEqual(out["say"][-1], "At the market you point at apples. How do you ask the price?")

    def test_he_asks_for_another_example(self):
        for line in ("Can you give me another example?", "a different scene please", "Give me an example", "ask it another way"):
            self.assertTrue(answers.wants_other(line), line)
        for line in ("I don't know", "いらい", "that was a good example of nothing"):
            self.assertFalse(answers.wants_other(line), line)

    def test_a_sound_off_stays_right_and_he_hears_the_word(self):
        self.asks(IKURA, answers.SAY)
        out = self.he_says("いぐら", answer="right", say="Yes, that is it.", heard="いくら")
        self.assertEqual(out["verdict"], answers.RIGHT)
        self.assertIn("いくら", out["say"][0])

    def test_nothing_japanese_to_quote_is_asked_again(self):
        self.asks(IKURA, answers.SAY)
        out = self.he_says("Eerie.", answer="right", say="Yes.", heard="いくら")
        self.assertEqual(out["verdict"], practice.UNCLEAR)
        self.assertIn(out["say"][0], practice_lines.MISHEARD)

    def test_a_sound_off_with_a_polite_end_or_a_filler_is_still_close(self):
        for said in ("いぐらです", "えーと いぐら"):
            self.assertEqual(answers.said_right(said, ["いくら"]), answers.CLOSE, said)

    def test_morae_count_n_as_its_own(self):
        self.assertEqual(answers._morae("sensei"), ["se", "n", "se", "i"])
        self.assertEqual(answers._morae("konbanwa"), ["ko", "n", "ba", "n", "wa"])
        self.assertEqual(answers._morae("nyan"), ["nya", "n"])

    def test_the_misheard_word_is_no_word_for_the_same(self):
        for more in ({"heard": "いらい"}, {"used": ["以来"]}):
            with self.subTest(**more):
                self.asks(IKURA, answers.SAY)
                self.model.side_effect, self.model.return_value = None, json.dumps({**json.loads(reply("right", say="Yes.")), **more})
                out = asyncio.run(practice.take("以来", now=NOW + 5, rng=self.rng, heard=("以来", "いらい"), item_id=self.state["item"]["id"]))
                self.assertEqual(out["verdict"], "wrong")

    def test_a_repeat_after_the_voice_is_asked_again_never_a_miss(self):
        self.asks(IKURA, answers.SAY_AFTER)
        _, before = practice._open()
        out = self.he_says("以来", "いらい", answer="right", say="Yes.", heard="いくら")
        _, state = practice._open()
        self.assertEqual(out["verdict"], practice.UNCLEAR)
        self.assertEqual((state["missed"], state["item"]["tries"]), (before["missed"], before["item"]["tries"]))

    def test_the_word_said_back_after_a_sound_off_does_not_count_as_told(self):
        coach.mark("いくら", False, now=NOW - DAY)
        self.asks(IKURA, answers.SAY)
        out = self.he_says("いぐら", answer="right", say="Yes, that is it.", heard="いくら")
        _, state = practice._open()
        self.assertEqual(out["verdict"], answers.RIGHT)
        self.assertNotIn("いくら", state["told"])

    def test_an_english_mishearing_still_shows(self):
        self.assertEqual(practice._last("Wader.", "water", "right")["understood"], "water")

    def test_an_english_line_is_not_shown_as_understood_as_its_summary(self):
        self.assertEqual(practice._last("No, that was wrong, I said irai.", "He says the last answer was wrong", "explain")["understood"], "")


if __name__ == "__main__":
    unittest.main()

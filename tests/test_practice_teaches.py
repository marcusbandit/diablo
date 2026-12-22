"""Practice teaches the words he misses (#643): misses, sentences, spaced returns, misheard answers and endings."""

import asyncio
import json
import random
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answers, db
from hub.parts.practice import coach, green, practice, practice_aids, practice_lines, practice_words, teaching
from hub.parts.practice import store as practicestore
from tests.test_practice import DAY, NOW, Base, said

RED_WORDS = (("右", "みぎ", "right (direction)"), ("まっすぐ", "まっすぐ", "straight ahead"), ("おだいじに", "おだいじに", "get well soon, take care of yourself"),
             ("おつり", "おつり", "change (money back)"), ("ふくろ", "ふくろ", "bag"), ("おかいけい", "おかいけい", "the bill"),
             ("げんきん", "げんきん", "cash"), ("どこから", "どこから", "from where"), ("とても", "とても", "very"), ("いくら", "いくら", "how much (price)"))
ENDINGS = ("Oh come on, code mode end.", "Code mode end.", "Coach mode and.", "And coach mode.", "Couch mood off.", "Please end coach mode.",
           "I don't know, end coach mode.", "Okay I have had enough for now so could you please just end coach mode thank you.", "Stop the practice, please sir.",
           "コーチモードエンド", "コードモードエンド")

DASHES = chr(8211) + chr(8212)


class Case(Base):
    def red(self, *words, at=NOW - 2 * DAY):
        for n, (word, reading, meaning) in enumerate(words or RED_WORDS):
            coach.mark(word, False, reading, meaning, now=at - n)

    def ask(self, word, kind=answers.MEAN, at=NOW):
        """A session whose open question is this word of his."""
        if self.state is None:
            practice.start("diablo", at, self.rng)
        session, state = practice._open()
        source = practice_words.BY_LINE.get(word) or practice._of_card(dict(coach.cards()[coach.HEARD][word]))
        state["again"] = [back for back in state["again"] if back["item"]["target"] != word]
        practice._ask(state, practice._item(source, kind, word, colour=coach.colour_of(word)), "?", at, self.rng)
        practicestore.coach_save(session, state["persona"], state)
        return self.state["item"]

    def tries(self, word):
        return [(one["how"], bool(one["right"])) for one in practicestore.japanese_history()["tries"] if one["word"] == word]

    def back(self, word):
        return [back["at"] for back in self.state["again"] if back["item"]["target"] == word]


class MissCase(Case):
    def test_a_missed_word_gets_a_memory_aid_and_a_sentence(self):
        self.red()
        self.ask("まっすぐ")
        out = self.take("left", said("answer"))
        aid = practice_aids.AIDS["まっすぐ"]
        self.assertIn("straight ahead", out["say"][0])
        self.assertEqual(out["say"][1], aid["tip"])
        self.assertIn(aid["sentence"], out["say"][2])
        self.assertIn(aid["meaning"], out["say"][2])
        self.assertEqual(len(out["say"]), 4)

    def test_every_way_of_being_told_teaches_it(self):
        self.red()
        for word, text, kind in (("右", "Just tell me.", answers.MEAN), ("おつり", "Skip it.", answers.SAY), ("ふくろ", "I give up.", answers.SAY_AFTER)):
            with self.subTest(word=word):
                self.ask(word, kind)
                self.assertIn(practice_aids.AIDS[word]["tip"], self.take(text)["say"])

    def test_the_sentence_never_holds_the_word_asked_next(self):
        self.red(("ください", "ください", "please give me"), *RED_WORDS)
        self.ask("ふくろ")
        session, state = practice._open()
        state["plan"]["item"] = practice._item(practice_words.BY_LINE["水"] | {"line": "ください"}, answers.MEAN, "ください")
        practicestore.coach_save(session, state["persona"], state)
        out = self.take("just tell me")
        self.assertNotIn("ください", " ".join(out["say"][:-1]))
        self.assertIn("ふくろ", out["say"][2])

    def test_a_word_with_nothing_written_yet_still_gets_a_sentence(self):
        coach.mark("眠気", False, "ねむけ", "drowsiness", now=NOW - DAY)
        self.ask("眠気")
        out = self.take("just tell me")
        self.assertIn("先生は眠気と言いました", out["reply"])
        self.assertIn("drowsiness", out["reply"])


class SentenceCase(Case):
    def test_asking_for_a_sentence_gives_one_and_not_the_meaning(self):
        self.red()
        item = self.ask("おだいじに")
        self.take("答えじに Eh, no, I don't know.")
        for text in ("Can you use it in a sentence?", "Please use it in a Japanese sentence.", "Give me an example.", "Another example, please.", "example please"):
            out = self.take(text)
            self.assertEqual((out["verdict"], out["coach"]["id"]), (answers.SENTENCE, item["id"]), text)
            self.assertRegex(out["say"][0], "おだいじに.|.おだいじに")
            self.assertNotRegex(out["reply"].lower(), "can't|get well|take care")
        self.assertEqual(self.tries("おだいじに"), [("heard", False)])

    def test_the_judge_may_hear_the_request_too(self):
        self.red()
        self.ask("右")
        out = self.take("how would somebody say that in real life then", said("sentence"))
        self.assertEqual(out["verdict"], answers.SENTENCE)
        self.assertIn("右", out["say"][0])

    def test_a_word_he_is_to_say_is_not_in_the_sentence_he_gets(self):
        self.red()
        self.ask("右", answers.SAY)
        out = self.take("Use it in a sentence please.")
        self.assertNotIn("右", out["reply"])
        self.assertIn("the station is on the right", out["reply"].lower())

    def test_a_sentence_asked_for_after_the_answer(self):
        self.open("天気")
        out = self.take("Weather. Can you use it in a sentence?")
        self.assertEqual((out["verdict"], len(out["say"])), (answers.RIGHT, 3))
        self.assertIn("いい天気ですね", out["say"][1])

    def test_the_answer_counts_when_a_request_follows_it(self):
        for known in (True, False):
            item = {"kind": answers.MEAN, "line": "天気", "reading": "てんき", "accept": ["weather"], "if_known": known}
            for text in ("Weather. Can you use it in a sentence?", "Weather. End coach mode.", "Weather. Code mode end.", *(["Yes, weather. In a sentence please."] if known else [])):
                self.assertEqual(answers.judge(text, item)[0], answers.RIGHT, (known, text))
            self.assertEqual(answers.judge("I don't know, end coach mode.", item)[0], answers.STOP)
        self.red(("天気", "てんき", "weather"))
        self.assertTrue(self.ask("天気")["if_known"])
        out = self.take("Weather. Code mode end.")
        self.assertEqual((out["verdict"], self.tries("天気")[-1]), (answers.STOP, (coach.HEARD, True)))

    def test_a_sentence_after_a_near_miss_keeps_the_answer_back(self):
        self.red(("大丈夫", "だいじょうぶ", "it's okay"))
        self.ask("大丈夫", answers.SAY)
        out = self.take("daijoube. Example?")
        self.assertEqual(out["verdict"], "unclear")
        self.assertNotIn("大丈夫", out["reply"])

    def test_a_sentence_after_the_answer_does_not_hold_the_word_asked_next(self):
        self.red(("大丈夫", "だいじょうぶ", "it's okay"), ("いいえ", "いいえ", "no"))
        self.ask("いいえ")
        session, state = practice._open()
        state["plan"]["item"] = practice._item(practice_words.BY_LINE["大丈夫"], answers.MEAN, "大丈夫", colour=green.RED)
        practicestore.coach_save(session, state["persona"], state)
        self.assertNotIn("大丈夫", self.take("No. Can you use it in a sentence?")["say"][1])

    def test_a_request_about_something_else_is_no_sentence_request(self):
        for text in ("give me an example of a good email subject", "for example, weather", "what is the sentence for murder", "put the lamp in the right context",
                     "tell me the first sentence of my mail"):
            self.assertNotEqual(answers.control(text), answers.SENTENCE, text)
        for text in ("I don't know, can you use it in a sentence?", "Could I hear an example sentence with it please?", "What's an example?", "Do you have another sentence for this word?",
                     "Can you give me an example of how to use it?", "Can you use it in a sentence for me?", "use weather in a sentence", "What would be an example?"):
            self.assertEqual(answers.control(text), answers.SENTENCE, text)

    def test_a_sentence_holds_the_word_and_not_one_written_alike(self):
        for word in ("本", "車", "人", "家"):
            for sentence, _ in teaching.sentences(word)[1:]:
                item = next(item for item in coach.bank() if item["line"] == sentence)
                self.assertIn(word, [part["word"] for part in item["words"]])

    def test_a_small_question_has_a_sentence_and_a_close_line_of_its_own(self):
        prompt = practice_words.PROMPTS[0]
        for texts in ((prompt["answer"] + "。Can you use it in a sentence?",), ("hmm something", "hmm something")):
            self.open("天気")
            session, state = practice._open()
            practice._ask(state, practice._item(prompt, answers.REPLY), "?", NOW, self.rng)
            practicestore.coach_save(session, state["persona"], state)
            for text in texts:
                out = self.take(text, said("unclear"))
            if len(texts) == 1:
                self.assertIn(prompt["line"], " ".join(out["say"][:2]))
            else:
                self.assertIn(prompt["answer"], out["say"][0])
                self.assertNotIn(prompt["meaning"], out["say"][0])

    def test_a_word_that_means_example_is_still_answered(self):
        item = {"kind": answers.MEAN, "line": "例", "reading": "れい", "accept": ["example"]}
        self.assertEqual(answers.judge("An example.", item)[0], answers.RIGHT)


class SpacingCase(Case):
    def test_a_missed_word_comes_back_after_a_while_and_again_later(self):
        self.red()
        self.ask("右")
        self.take("just tell me", at=NOW + 5)
        told = NOW + 5
        self.assertEqual(self.back("右"), [told + practice.RETURN_S[0]])
        seen, at = [], told
        while len(seen) < 2 and at < told + 900:
            at += 12
            item = self.state["item"]
            if item["target"] == "右":
                seen.append(at - 12 - told)
            self.take(item["accept"][0], at=at)
        self.assertEqual(len(seen), 2)
        self.assertTrue(70 <= seen[0] <= 120, seen)
        self.assertTrue(370 <= seen[1] <= 480, seen)
        self.assertEqual(self.tries("右"), [("heard", False), ("heard", False), ("told", True), ("heard", True)])

    def test_right_a_moment_after_being_told_moves_nothing(self):
        coach.mark("右", True, "みぎ", "right (direction)", now=NOW - 3 * DAY)
        self.ask("右")
        self.take("just tell me", at=NOW + 5)
        before = coach.cards()[coach.HEARD]["右"]
        self.ask("右", at=NOW + 50)
        self.assertEqual(self.take("Right.", at=NOW + 55)["verdict"], answers.RIGHT)
        after = coach.cards()[coach.HEARD]["右"]
        self.assertEqual([after[key] for key in ("box", "due", "colour")], [before[key] for key in ("box", "due", "colour")])
        self.assertFalse(self.state["words"]["右"]["stuck"])
        self.ask("右", at=NOW + 240)
        self.take("Right.", at=NOW + 245)
        self.assertTrue(self.state["words"]["右"]["stuck"])
        self.assertEqual(self.tries("右")[-2:], [("told", True), ("heard", True)])

    def test_saying_it_right_after_it_was_told_moves_nothing_either(self):
        coach.mark("駅", False, how=coach.SAID, now=NOW - 2 * DAY)
        self.ask("駅", answers.SAY_AFTER)
        self.take("えき", at=NOW + 5)
        self.ask("駅", answers.SAY, at=NOW + 60)
        self.take("えき", at=NOW + 65)
        self.assertEqual(self.tries("駅"), [("said", False), ("echo", True), ("told say", True)])
        self.assertEqual(coach.colour_of("駅"), green.RED)

    def test_a_word_said_after_the_voice_comes_back_to_be_said_alone(self):
        self.red()
        self.ask("ふくろ", answers.SAY_AFTER)
        self.take("ふくろ")
        back = next(back for back in self.state["again"] if back["item"]["target"] == "ふくろ")
        self.assertEqual(back["item"]["kind"], answers.SAY)

    def test_not_knowing_a_word_he_was_just_told_gets_it_at_once(self):
        self.red()
        self.ask("おかいけい")
        self.assertRegex(self.take("no, I don't")["reply"], "(?i)guess")
        self.take("I don't know")
        self.ask("おかいけい", at=NOW + 60)
        self.assertIn("the bill", self.take("I don't know", at=NOW + 65)["say"][0])

    def test_a_new_session_remembers_what_was_told_in_the_last_minute(self):
        self.red()
        self.ask("右")
        self.take("just tell me")
        practice.stop(NOW + 10)
        self.ask("右", at=NOW + 30)
        self.take("right", at=NOW + 35)
        self.assertEqual(self.tries("右")[-1], ("told", True))

    def test_a_replay_of_the_tries_gives_the_same_cards(self):
        coach.mark("右", False, "みぎ", "right", now=NOW)
        coach.mark("右", True, how=green.TOLD, now=NOW + 60)
        coach.mark("右", True, how=green.TOLD_SAY, now=NOW + 70)
        rows = practicestore.japanese_history()
        played = {card["how"]: card for card in coach.from_tries(rows["words"][0], rows["tries"])}
        for kept in rows["cards"]:
            self.assertEqual({key: played[kept["how"]][key] for key in ("box", "due", "right_count", "wrong_count")},
                             {key: kept[key] for key in ("box", "due", "right_count", "wrong_count")})


class FewCase(Case):
    def test_five_red_words_at_a_time(self):
        self.red(*RED_WORDS)
        practice.start("diablo", NOW, self.rng)
        seen = set()
        for turn in range(14):
            item = self.state["item"]
            seen.add(item["target"])
            self.take("just tell me", at=NOW + 12 * (turn + 1))
        self.assertEqual(len(seen), coach.WORKING)

    def test_a_word_that_stuck_makes_room_for_the_next(self):
        self.red(*RED_WORDS)
        practice.start("diablo", NOW, self.rng)
        first = set(self.state["pool"])
        self.ask("右")
        self.take("right")
        self.take("just tell me", at=NOW + 10)
        self.assertEqual(len(self.state["pool"]), coach.WORKING)
        self.assertNotIn("右", self.state["pool"])
        self.assertTrue(first - {"右"} <= set(self.state["pool"]))

    def test_the_next_session_goes_on_with_the_same_words(self):
        self.red(*RED_WORDS)
        practice.start("diablo", NOW, self.rng)
        self.ask("右")
        self.take("just tell me")
        pool = set(self.state["pool"])
        practice.stop(NOW + 60)
        practice.start("diablo", NOW + DAY, self.rng)
        self.assertEqual(set(self.state["pool"]), pool)

    def test_new_words_wait_while_many_are_red(self):
        self.red(*((f"{word}{n}", "", f"{meaning} {n}") for n in range(2) for word, _, meaning in RED_WORDS))
        held = coach.cards()
        self.assertTrue(all(word in held[coach.HEARD] for word in coach.working(held, now=NOW)))
        self.assertEqual(len(coach.working({coach.HEARD: {}, coach.SAID: {}}, now=NOW)), coach.WORKING)

    def test_known_words_come_in_between(self):
        self.red(*RED_WORDS)
        for word in ("天気", "水", "猫", "犬"):
            for days in (6, 5):
                coach.mark(word, True, now=NOW - days * DAY)
        practice.start("diablo", NOW, self.rng)
        seen = []
        for turn in range(9):
            seen.append(self.state["item"]["target"])
            self.take(self.state["item"]["accept"][0], at=NOW + 12 * (turn + 1))
        self.assertTrue({"天気", "水", "猫", "犬"} & set(seen), seen)

    def test_a_session_opened_by_an_older_hub_goes_on(self):
        self.red()
        practice.start("diablo", NOW, self.rng)
        session, state = practice._open()
        for key in practice.LEARNING:
            del state[key]
        del state["plan"]["pool"]
        state["again"] = [{"item": dict(state["item"]), "at": 4}]
        practicestore.coach_save(session, state["persona"], state)
        self.assertTrue(self.take("just tell me")["reply"])
        self.assertTrue(self.take("just tell me", at=NOW + 10)["reply"])


class EndCase(Case):
    def test_the_end_names_what_stuck_and_what_did_not(self):
        self.red()
        for word in ("右", "まっすぐ", "おつり", "ふくろ"):
            self.ask(word)
            self.take("just tell me")
        self.ask("どこ")
        self.take("where")
        out = practice.stop(NOW + 60, self.rng)
        self.assertIn("どこ for where", out["reply"])
        self.assertIn("右 for right, まっすぐ for straight ahead, おつり for change and 1 more", out["reply"])
        self.assertNotRegex(out["reply"], r"\d+ (right|missed)")
        self.assertLess(out["reply"].index("どこ"), out["reply"].index("右"))
        self.assertIn("You remembered: どこ. To practise more: 右, まっすぐ, おつり, ふくろ.", db.messages_since(0)[0]["text"])

    def test_the_words_he_worked_on_are_named_first(self):
        for word in ("天気", "水", "猫", "犬", "駅"):
            for days in (6, 5):
                coach.mark(word, True, now=NOW - days * DAY)
        coach.mark("右", True, "みぎ", "right (direction)", now=NOW - DAY)
        for word in ("天気", "水", "猫", "犬", "駅", "右"):
            self.ask(word)
            self.take(self.state["item"]["accept"][0])
        self.assertEqual(coach.colour_of("右"), green.YELLOW)
        self.assertIn("右 for right, ", practice.summary(self.state, self.rng))
        self.assertIn("and 3 more", practice.summary(self.state, self.rng))

    def test_right_moments_after_it_was_told_did_not_stick(self):
        self.red()
        self.ask("右")
        self.take("just tell me")
        self.ask("右", at=NOW + 40)
        self.take("right", at=NOW + 45)
        self.assertEqual([word for word, _ in practice._standing(self.state)[1]], ["右"])


class EndingCase(Case):
    def test_a_misheard_ending_ends_it_and_is_never_graded(self):
        for text in ENDINGS:
            with self.subTest(text=text):
                self.open("天気")
                tries = len(practicestore.japanese_history()["tries"])
                out = self.take(text)
                self.assertEqual((out["verdict"], out["coach"]), (answers.STOP, None))
                self.assertEqual(len(practicestore.japanese_history()["tries"]), tries)
                self.assertFalse(coach.coaching())

    def test_other_lines_do_not_end_it(self):
        for text in ("why did you end coach mode", "don't stop the practice", "when does coach mode end", "It means the end.", "stop it", "leave",
                     "turn off the lights", "code", "my coach", "end the workout session", "coach mode on",
                     "remind me to finish my lesson tomorrow", "what time do I finish my training today", "how do I end coach mode", "when can I leave the session",
                     "Remind me to call mom and then finish the lesson.", "Set a timer for ten minutes and then end the session.",
                     "Tell Alex I would like to close the session"):
            self.assertNotEqual(answers.control(text), answers.STOP, text)

    def test_practice_by_any_name_ends(self):
        for text in ("okay so can we stop practicing now", "I think that was good, please end the lesson", "let's finish the session for today", "I want to stop the training",
                     "Stop the practice, I have to go.", "I have to go, stop the practice.", "Yes, stop the lesson.", "Thank you, end the lesson.",
                     "I think we should stop the practice.", "Stop this session right now.", "End the session, thank you very much."):
            self.assertEqual(answers.control(text), answers.STOP, text)

    def test_coach_mode_alone_is_not_graded(self):
        item = self.open("天気")
        out = self.take("Code mode.", said("answer"))
        self.assertEqual((out["verdict"], out["coach"]["id"], self.card("天気")), ("misheard", item["id"], None))


class UnclearCase(Case):
    def test_ready_for_right_is_asked_again(self):
        self.red()
        item = self.ask("右")
        self.take("Hint, hint, hint.", said("hint"))
        out = self.take("Ready.")
        self.assertEqual((out["verdict"], out["coach"]["id"]), (practice.UNCLEAR, item["id"]))
        self.assertNotRegex(out["reply"], r"(?i)\bright\b")
        self.assertEqual(self.take("Right.")["verdict"], answers.RIGHT)
        self.assertEqual(self.tries("右"), [("heard", False), ("heard", True)])

    def test_heard_wrong_twice_he_is_told_and_nothing_is_marked(self):
        self.red()
        self.ask("右")
        before = self.tries("右")
        self.take("Ready.")
        out = self.take("Ready.", said("answer"))
        self.assertEqual(out["verdict"], answers.CLOSE)
        self.assertIn("右, ", out["say"][0])
        self.assertIn("right", out["say"][0])
        self.assertEqual((self.tries("右"), self.state["missed"], self.state["right"]), (before, 0, 0))
        self.assertTrue(self.back("右"))

    def test_the_judge_calls_it_unclear_too(self):
        self.red()
        self.ask("おだいじに")
        out = self.take("get well some time now", said("unclear"))
        self.assertEqual(out["verdict"], practice.UNCLEAR)
        self.assertEqual(self.take("get well soon")["verdict"], answers.RIGHT)

    def test_a_word_that_only_looks_alike_is_still_wrong(self):
        for text, accepted in (("expensive", "inexpensive"), ("water", "weather"), ("today", "right away"), ("I understand", "I don't understand"),
                               ("it's hot", "it's cold"), ("no", "now"),
                               ("it's hot today", "it's cold today"), ("see you today", "see you tomorrow"), ("good evening", "good morning")):
            self.assertFalse(answers.sounds_like(text, [accepted]), text)
        for text, accepted in (("ready", "right"), ("back", "bag"), ("street ahead", "straight ahead"), ("care well soon", "get well soon")):
            self.assertTrue(answers.sounds_like(text, [accepted]), text)


class RepeatCase(Case):
    def test_a_word_to_repeat_comes_with_its_meaning_every_time(self):
        for group in (practice_lines.ASK, practice_lines.AGAIN, practice_lines.REPEATED, practice_lines.STILL):
            for line in group[answers.SAY_AFTER]:
                self.assertIn("{meaning}", line)
        for line in practice_lines.CLOSE:
            self.assertIn("{meaning}", line)

    def test_a_repeat_heard_as_another_word_is_never_wrong(self):
        self.red()
        item = self.ask("ふくろ", answers.SAY_AFTER)
        before = self.tries("ふくろ")
        out = self.take("ほら。")
        self.assertEqual((out["verdict"], out["coach"]["id"]), (practice.UNCLEAR, item["id"]))
        self.assertEqual(out["say"][-1], out["coach"]["question"])
        out = self.take("ころ？")
        self.assertEqual(out["verdict"], answers.CLOSE)
        self.assertIn("bag", out["say"][0])
        self.assertEqual((self.tries("ふくろ"), self.state["missed"]), (before, 0))


class AidsCase(Case):
    def test_every_shipped_word_has_one_that_fits_the_ear(self):
        words = {word["word"] for item in practice_words.BANK for word in item["words"]}
        self.assertFalse(words - set(practice_aids.AIDS))
        for word, aid in practice_aids.AIDS.items():
            with self.subTest(word=word):
                self.assertIn(word, aid["sentence"])
                self.assertNotEqual(word, aid["sentence"])
                self.assertTrue(teaching.JAPANESE.fullmatch(aid["sentence"]))
                self.assertLessEqual(len(aid["sentence"]), 16)
                self.assertLessEqual(len(aid["meaning"].split()), 9)
                self.assertIn(word, aid["tip"])
                self.assertLessEqual(len(aid["tip"].split()), 17)
                self.assertNotRegex(" ".join(aid.values()), "[!()\"" + DASHES + "]")
                self.assertNotRegex(aid["meaning"], "[.?]$")

    def test_opus_writes_the_missing_ones_and_bad_ones_are_dropped(self):
        rows = [{"word": "傘立て", "sentence": "傘立てはどこですか。", "translation": "Where is the umbrella stand.", "tip": "傘立て joins umbrella and stand!"},
                {"word": "入口", "sentence": "ここです", "translation": "it is here", "tip": "入口 joins enter and mouth."},
                {"word": "出口", "sentence": "出口はどこですか", "translation": "where is the exit", "tip": "出口 has the kanji for mouth."},
                {"word": "薬", "sentence": "薬を飲みます", "translation": "I take medicine", "tip": "薬 is 草 and something fun."},
                {"word": "別", "sentence": "別です", "translation": "separate", "tip": "別 is apart."}]
        got = teaching.written("Here: " + json.dumps(rows), {"傘立て", "入口", "出口", "薬"})
        self.assertEqual(got, {"傘立て": {"sentence": "傘立てはどこですか", "meaning": "Where is the umbrella stand", "tip": "傘立て joins umbrella and stand."}})
        self.assertEqual(teaching.written("sorry", {"入口"}), {})

    def test_the_writer_is_asked_once_for_a_word_and_again_only_after_a_failure(self):
        coach.mark("傘立て", False, "かさたて", "umbrella stand", now=NOW)
        with mock.patch.object(teaching, "_asked", set()):
            with self.assertRaises(RuntimeError):
                asyncio.run(practice.fill_aids(mock.AsyncMock(side_effect=RuntimeError("down")), NOW))
            ask = mock.AsyncMock(return_value="[]")
            self.assertEqual(asyncio.run(practice.fill_aids(ask, NOW)), 0)
            self.assertEqual(asyncio.run(practice.fill_aids(ask, NOW)), 0)
            ask.assert_awaited_once()
            self.assertEqual(json.loads(ask.await_args.args[0])[0], {"word": "傘立て", "reading": "かさたて", "meaning": "umbrella stand"})
        practicestore.coach_aids_add({"傘立て": {"sentence": "傘立てです", "meaning": "it is", "tip": "傘立て."}}, NOW)
        self.assertEqual(teaching.of("傘立て")["sentence"], "傘立てです")


class ReturnCase(Case):
    def ask_back(self, word, at):
        session, state = practice._open()
        item = next(back["item"] for back in state["again"] if back["item"]["target"] == word)
        state["again"] = [back for back in state["again"] if back["item"]["target"] != word]
        item = practice._coloured(dict(item, id="back", back=True, **practice.FRESH), coach.colour_of(word))
        practice._ask(state, item, practice._question(item, state, self.rng), at, self.rng)
        practicestore.coach_save(session, state["persona"], state)
        return self.state

    def test_a_returning_word_is_announced_and_praised_only_when_it_stuck(self):
        self.red()
        self.ask("右")
        self.take("left", said("answer"))
        state = self.ask_back("右", NOW + 60)
        self.assertIn("earlier", state["question"])
        self.assertFalse(state["plan"]["kept"])
        self.take("right", at=NOW + 63)
        state = self.ask_back("右", NOW + 260)
        self.assertTrue(state["plan"]["kept"])
        self.assertRegex(self.take("right", at=NOW + 263)["say"][0], "stuck|kept|stayed")

    def test_right_after_a_hint_did_not_stick(self):
        self.red()
        self.ask("右")
        self.take("left", said("answer"))
        self.ask_back("右", NOW + 300)
        self.take("give me a hint", at=NOW + 303)
        self.assertNotRegex(self.take("right", at=NOW + 306)["say"][0], "stuck|kept|stayed")
        self.assertFalse(self.state["words"]["右"]["stuck"])
        self.assertTrue(self.back("右"))

    def test_a_second_try_gets_the_plain_praise(self):
        for n in range(3):
            coach.mark("右", True, "みぎ", "right", now=NOW - (5 - n) * DAY)
        self.ask("右")
        session, state = practice._open()
        state["told"]["右"] = NOW - 400
        practice._ask(state, state["item"], "?", NOW, self.rng)
        practicestore.coach_save(session, state["persona"], state)
        self.take("left", said("answer"))
        self.assertNotRegex(self.take("right")["say"][0], "stuck|kept|stayed")

    def test_the_next_session_opens_with_what_did_not_stick(self):
        self.red()
        practice.start("diablo", NOW, self.rng)
        last = self.state["pool"][-1]
        self.ask(last)
        self.take("banana", said("answer"))
        practice.stop(NOW + 10)
        for seed in range(8):
            practice.start("diablo", NOW + 3600 + seed * 60, random.Random(seed))
            self.assertEqual(self.state["item"]["target"], last)
            session, state = practice._open()
            state["words"] = {last: {"meaning": "", "worked": True, "stuck": False}}
            practicestore.coach_save(session, state["persona"], state)
            practice.stop(NOW + 3610 + seed * 60)


class CalmCase(unittest.TestCase):
    def test_the_new_lines_are_calm(self):
        for line in (*practice_lines.EXAMPLE, *practice_lines.EXAMPLE_OPEN, *practice_lines.EXAMPLE_ENGLISH, *practice_lines.STUCK,
                     *practice_lines.NOT_YET, *practice_lines.CLOSE, *practice_lines.CLOSE_ANSWER, *practice_lines.BACK,
                     *practice_lines.KEPT_IT, *practice_lines.KEPT_IT_SAID, *sum(practice_lines.END.values(), ())):
            self.assertNotRegex(line, "[!" + DASHES + "]")
        for line in practice_lines.EXAMPLE_OPEN:
            self.assertNotIn("{translation}", line)


if __name__ == "__main__":
    unittest.main()

"""What he said in practice is kept whole, and an answer that reads like an order stays in practice (#1138)."""

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answers, heardas
from hub.parts.practice import practice, practice_words
from hub.parts.practice import store as practicestore
from tests.test_practice import HEADERS, NOW, ServerCase
from tests.test_tutor import Case

LONG = "これはトットの面倒ですかはい、トの面倒イ一つお茶ください。"
SHORT = "はい、お茶ください。"
KNOWN = ("くろ", "あつい", "さむい", "たかい", "やすい", "おばさん", "おばあさん", "うまい", "おいしい", "みず")
TEA = {"line": "お茶を飲みますか", "reading": "おちゃをのみますか", "meaning": "will you drink tea", "level": 1, "accept": ["will you drink tea"],
       "answer": "はい、お願いします", "answers": ["はい", "いいえ", "おねがいします"], "words": [{"word": "お茶", "reading": "おちゃ", "meaning": "tea"}]}
SHOP = "At the shop a friend says 水を買う. In English, what is he going to do?"


class HeardAsCase(unittest.TestCase):
    def test_a_line_is_never_shortened(self):
        self.assertEqual(heardas.faithful(SHORT, LONG), LONG)
        self.assertEqual(heardas.missing(SHORT, LONG), ["これはトットの面倒ですか", "トの面倒イ一つ"])

    def test_a_small_sound_is_mended(self):
        for transcript, meant in (("おまい。", "うまい"), ("おいし。", "おいしい"), ("さむ", "寒い"), ("ありがと", "ありがとう"), ("Umai.", "うまい"), ("Ni", "に"),
                                  ("Mitts.", "みっつ"), ("サムイー", "寒い"), ("おまいですね", "うまいですね"), ("きゃっこです", "けっこうです"),
                                  ("私は水がすきです", "わたしは水が好きです"), ("Kinou wa samukatta desu.", "昨日は寒かったです"), ("One more, おいし。", "One more, おいしい。")):
            self.assertEqual(heardas.faithful(meant, transcript, KNOWN), meant, transcript)

    def test_his_japanese_is_never_mended(self):
        for transcript, meant in (("私はパンが食べます", "私はパンを食べます"), ("昨日は寒いでした", "昨日は寒かったです"), ("駅で行きます", "駅に行きます"), ("水は飲みます", "水を飲みます"),
                                  ("食べて", "食べた"), ("飲むます", "飲みます"), ("寒いだ", "寒いです"), ("行きます", "行きました"), ("さむですね", "さむいですね"),
                                  ("あつい", "さむい"), ("おばさん", "おばあさん"), ("おばあさん", "おばさん"), ("だれ", "どれ"), ("Yotsu.", "みっつ"), ("この車はくろ", "この車はくろい"), ("Wader.", "Water.")):
            self.assertEqual(heardas.faithful(meant, transcript, KNOWN), transcript)

    def test_nothing_is_added_left_out_or_moved(self):
        for transcript, meant in (("水", "水ください"), ("一つお茶", "お茶"), ("寒いですか", "寒いです"), ("寒いです", "寒いですね"), ("お茶ください、はい", "はい、お茶ください"),
                                  ("One more, おいし。", "おいしい"), ("I think it is hot", "It is hot"), ("寒い", "")):
            self.assertEqual(heardas.faithful(meant, transcript, KNOWN), transcript)

    def test_another_go_at_the_same_word_is_not_missing(self):
        self.assertEqual(heardas.missing("うまい", "おまい、おまい、うまい"), [])
        self.assertEqual(heardas.missing("犬は大きいです", "犬は大きいです。"), [])
        self.assertEqual(heardas.missing("さむい", "サンドイッチ"), [])
        self.assertEqual(heardas.missing("木", "これはトットの面倒ですか、木"), ["これはトットの面倒ですか"])

    def test_a_part_has_to_stand_in_the_line_and_leave_something(self):
        self.assertEqual(heardas.written(["トットの面倒", "ねこの手", "はい"], LONG), ["トットの面倒"])
        self.assertEqual(heardas.written([LONG], LONG), [])


class Line(Case):
    def answer(self, said, **found):
        self.model.side_effect = None
        self.model.return_value = json.dumps({"heard": said, "used": [], "missed": [], "next": False, "say": "I see.", "ask": "", **found}, ensure_ascii=False)
        return self.he_says(said)

    def kept(self):
        return [row for row in practicestore.coach_lines(practice._open()[0], 6) if row["role"] == "user"][-1]["meta"].get("heard")

    def tea(self):
        self.asks("お茶")
        session, state = practice._open()
        item = practice._item(TEA, answers.REPLY, "お茶")
        practice._ask(state, item, "I pour you a cup and ask お茶を飲みますか, so what do you answer in Japanese?", NOW, self.rng)
        practicestore.coach_save(session, state["persona"], state)
        return self.state["item"]


class WholeLineCase(Line):
    def test_the_part_it_left_out_is_asked_for_and_the_rest_is_not_judged(self):
        item = self.tea()
        right = self.state["right"]
        out = self.answer(LONG, heard=SHORT, answer="right", next=True, say="はい、お茶ください says it well. Your cup is poured.")
        self.assertEqual((out["verdict"], out["coach"]["id"], self.state["right"]), ("unclear", item["id"], right))
        self.assertIn("これはトットの面倒ですか", out["reply"])
        self.assertNotIn("poured", out["reply"])
        self.assertNotIn("お茶を飲みますか", out["reply"])
        self.assertEqual((self.kept(), out["coach"]["last"]["understood"]), (LONG, ""))
        self.assertEqual(self.tries("お茶"), [])

    def test_the_coach_names_the_part_in_its_own_words(self):
        self.tea()
        say = "I got the tea, and lost トットの面倒. What was that part?"
        out = self.answer(LONG, heard=LONG, answer="unclear", garbled=["トットの面倒"], say=say)
        self.assertEqual((out["verdict"], out["reply"]), ("unclear", say))

    def test_the_second_time_it_is_left_there_and_nothing_is_marked(self):
        item = self.tea()
        self.answer(LONG, answer="unclear", garbled=["トットの面倒"], say="What was トットの面倒?")
        out = self.answer(LONG, answer="right", garbled=["トットの面倒"], say="Lovely.", next=True)
        self.assertNotEqual(out["coach"]["id"], item["id"])
        self.assertEqual((out["verdict"], self.state["missed"], self.tries("お茶")), ("unclear", 0, []))

    def test_a_part_is_asked_for_once_whatever_came_before(self):
        item = self.tea()
        self.answer("んんん", answer="unclear", say="What was that?")
        self.answer("ねこ", answer="wrong", say="That is a cat.")
        out = self.answer(LONG, answer="unclear", garbled=["トットの面倒"], say="Hm.")
        self.assertEqual(out["coach"]["id"], item["id"])
        self.assertIn("トットの面倒", out["reply"])
        self.assertEqual(len(out["say"]), 1)
        self.assertNotEqual(self.answer(LONG, answer="unclear", garbled=["トットの面倒"], say="Again?")["coach"]["id"], item["id"])

    def test_a_small_repair_is_shown(self):
        self.asks("おいしい")
        out = self.answer("おまい。", heard="うまい", answer="right", say="It is.", next=True)
        self.assertEqual((out["verdict"], self.kept(), out["coach"]["last"]["understood"]), ("right", "うまい", "うまい"))

    def test_a_grammar_mistake_stays_as_he_said_it(self):
        self.asks("寒い")
        out = self.answer("昨日は寒いでした", heard="昨日は寒かったです", answer="right", say="Yesterday it was cold, so 寒かったです.", next=True)
        self.assertEqual((self.kept(), out["coach"]["last"]["understood"]), ("昨日は寒いでした", ""))
        self.assertIn("寒かったです", out["reply"])


class EnglishAnswerCase(Line):
    """Asked what 聞く is in English he says ticket, and it reaches the hub as Ticket., Check it. and 聞く。"""

    def listens(self):
        store = practicestore.japanese_words("ja")
        item = practice._item({"line": "聞く", "reading": "きく", "meaning": "to listen", "level": 0, "accept": ["listen", "to listen", "hear", "to hear", "to ask", "ask"],
                               "words": [{"word": "聞く", "reading": "きく", "meaning": "to listen"}]}, answers.MEAN, "聞く")
        self.asks("水")
        session, state = practice._open()
        practice._ask(state, item, "He points at the speaker and says 聞く. What is he telling you, in English?", NOW, self.rng)
        practicestore.coach_save(session, state["persona"], state)
        words = [*store, {"word": "切符", "reading": "きっぷ", "meaning": "ticket"}]
        held = mock.patch.object(practice, "_known_words", return_value=words)
        held.start()
        self.addCleanup(held.stop)
        return self.state["item"]

    def test_it_is_judged_as_english_whatever_the_tutor_heard(self):
        for found in ({"answer": "none", "say": "That was the word itself, きく.", "used": ["聞く"]}, {"answer": "unclear", "say": "Was that きく?"}, {"answer": "right", "say": "Yes."}):
            with self.subTest(found["answer"]):
                item = self.listens()
                out = self.answer("Ticket.", **{"heard": "きく", **found})
                self.assertEqual((out["verdict"], out["coach"]["id"], self.state["item"]["tries"]), ("wrong", item["id"], 1))
                self.assertIn("切符", out["reply"])
                self.assertIn("Ticket", out["reply"])
                self.assertNotIn("きく", out["reply"])
                self.assertEqual((self.kept() or "Ticket.", out["coach"]["last"]["understood"]), ("Ticket.", ""))

    def test_the_tutors_own_words_stand_when_it_heard_english(self):
        self.listens()
        out = self.answer("Ticket.", answer="wrong", say="A ticket is 切符, another word. This one you do with music.")
        self.assertEqual(out["verdict"], "wrong")
        self.assertIn("This one you do with music.", out["reply"])

    def test_a_word_he_has_not_met_is_only_another_word(self):
        self.listens()
        out = self.answer("Check it.", heard="きく", answer="none", say="That was きく.")
        self.assertEqual(out["verdict"], "wrong")
        self.assertIn("Check it is a", out["reply"].replace("is another", "is a"))

    def test_the_asked_word_after_an_unclear_try_is_asked_about(self):
        item = self.listens()
        self.assertEqual(self.answer("Check it.", answer="unclear", say="I heard check it. Once more?")["verdict"], "unclear")
        calls = self.model.await_count
        out = self.he_says("聞く。")
        self.assertEqual((self.model.await_count, out["verdict"], out["coach"]["id"], self.state["item"]["tries"]), (calls, "misheard", item["id"], 0))
        self.assertIn("in English?", out["reply"])
        self.assertNotIn("listen", out["reply"])
        self.assertEqual(self.answer("Listen.", answer="right", next=True)["verdict"], "right")

    def test_a_loanword_that_is_the_answer_is_right_after_an_unclear_try(self):
        self.asks("水")
        session, state = practice._open()
        item = practice._item({"line": "寿司", "reading": "すし", "meaning": "sushi", "level": 0, "accept": ["sushi"], "words": [{"word": "寿司", "reading": "すし", "meaning": "sushi"}]},
                              answers.MEAN, "寿司")
        practice._ask(state, item, "He opens the box and says 寿司. What is in it, in English?", NOW, self.rng)
        practicestore.coach_save(session, state["persona"], state)
        self.answer("Shoes in.", answer="unclear", say="Once more?")
        self.assertEqual(self.he_says("Sushi.")["verdict"], "right")

    def test_a_part_of_the_line_is_no_other_word(self):
        item = {"kind": answers.MEAN, "line": "水を飲みます", "target": "飲む", "words": [{"word": "水"}, {"word": "飲む"}]}
        with mock.patch.object(practice, "_known_words", return_value=[{"word": "水", "meaning": "water"}, {"word": "切符", "meaning": "ticket"}]):
            self.assertEqual((practice._japanese_for("Water.", item), practice._japanese_for("A ticket.", item)), ("", "切符"))

    def test_the_asked_word_at_once_is_only_said_to_himself(self):
        self.listens()
        out = self.answer("聞く。", answer="none", say="That is the word. And in English?")
        self.assertEqual(out["verdict"], "explain")

    def test_remarks_and_right_answers_are_left_alone(self):
        for said, found, verdict in (("Listen.", {"answer": "right", "next": True}, "right"), ("Nice.", {"answer": "none"}, "explain"), ("Really?", {"answer": "none", "heard": "きく"}, "explain"),
                                     ("Thank you.", {"answer": "none", "heard": "きく"}, "explain"), ("Pay attention.", {"answer": "right", "heard": "きく", "next": True}, "right")):
            with self.subTest(said):
                self.listens()
                self.assertEqual(self.answer(said, **found)["verdict"], verdict)

    def test_it_is_judged_without_the_tutor_too(self):
        self.listens()

        async def repeated(*args, **more):
            return {"kind": "repeat", "right": False, "say": ""}

        self.model.side_effect = RuntimeError("away")
        with mock.patch.object(practice, "decide", side_effect=repeated):
            out = self.he_says("Ticket.")
        self.assertEqual(out["verdict"], "wrong")
        self.assertIn("切符", out["reply"])


class OrderLikeCase(Line):
    def buys(self):
        self.asks("水")
        session, state = practice._open()
        source = {"line": "買う", "reading": "かう", "meaning": "to buy", "level": 0, "accept": ["to buy", "buy", "purchase"], "words": [{"word": "買う", "reading": "かう", "meaning": "to buy"}]}
        item = practice._item(source, answers.MEAN, "買う")
        practice._ask(state, item, SHOP, NOW, self.rng)
        practicestore.coach_save(session, state["persona"], state)
        return self.state["item"]

    def test_the_answer_that_reads_like_an_order_is_right(self):
        for found in ({"answer": "right", "next": True, "say": "Yes, water."}, {"answer": "other"}):
            item = self.buys()
            nudged = practice.silence(item["id"], NOW + 20, self.rng)
            self.assertEqual((nudged["coach"]["id"], self.state["status"]), (item["id"], "asking"))
            out = self.answer("Buy some water.", **found)
            self.assertEqual((out["verdict"], self.tries("買う")[-1]), ("right", ("heard", True)))

    def test_other_answers_that_read_like_orders(self):
        for word, meaning, accept, question, said in (
                ("電話する", "to call", ["to call", "call"], "Your friend waves and says あとで電話する. What is she telling you, in English?", "Call me later."),
                ("帰る", "to go home", ["to go home", "go home", "return"], "It is late and he says 帰る. What does he mean, in English?", "Let's go home."),
                ("開ける", "to open", ["to open", "open"], "She points at the window and says 開ける. What is she going to do?", "Open the window.")):
            with self.subTest(said=said):
                self.asks("水")
                session, state = practice._open()
                item = practice._item({"line": word, "reading": word, "meaning": meaning, "level": 0, "accept": accept, "words": [{"word": word, "reading": word, "meaning": meaning}]},
                                      answers.MEAN, word)
                practice._ask(state, item, question, NOW, self.rng)
                practicestore.coach_save(session, state["persona"], state)
                self.assertFalse(practice.an_order(said, item))
                self.assertEqual(self.answer(said, answer="right", next=True)["verdict"], "right")

    def test_it_stays_when_no_tutor_answers(self):
        self.buys()

        async def other(*args, **more):
            return {"kind": "other", "right": False, "say": ""}

        self.model.side_effect = RuntimeError("away")
        with mock.patch.object(practice, "decide", side_effect=other):
            out = self.he_says("Buy some water.")
        self.assertEqual(out["verdict"], "right")

    def test_a_verb_of_two_letters_is_a_word_of_the_answer(self):
        item = {"kind": answers.MEAN, "accept": ["to go", "go"], "meaning": "to go"}
        self.assertFalse(practice.an_order("Go to the station and call me.", item))

    def test_a_question_of_his_own_is_none(self):
        item = {"kind": answers.MEAN, "accept": ["weather"], "meaning": "weather"}
        self.assertFalse(practice.fits("What's the weather?", item, "She looks up and says 天気. What is she talking about?"))
        self.assertTrue(practice.fits("The weather.", item, "She looks up and says 天気. What is she talking about?"))

    def test_an_answer_the_tutor_took_for_the_end_stays(self):
        self.buys()
        self.assertEqual(self.answer("Buy some water.", answer="stop")["verdict"], "right")
        self.assertNotEqual(self.state["status"], "ended")

    def test_small_words_alone_are_only_the_bare_answer(self):
        item = {"kind": answers.MEAN, "accept": ["to go", "go"], "meaning": "to go"}
        asked = "He puts on his coat and says 行く. What does it mean?"
        self.assertTrue(practice.fits("To go.", item, asked))
        for said in ("I want to go now please.", "Will you go and do it for me now?"):
            self.assertFalse(practice.fits(said, item, asked), said)
        station = {"kind": answers.MEAN, "accept": ["station"], "meaning": "station"}
        self.assertFalse(practice.fits("Where is the station?", station, "Where is he going when he says 駅?"))

    def test_a_name_takes_it_out(self):
        self.buys()
        self.assertIsNone(self.answer("Milim, buy some water.", answer="right"))

    def test_a_real_order_still_leaves_practice(self):
        for said in ("Turn on the kitchen lights.", "Remind me to feed the cat at six.", "Milim, play some music."):
            item = self.buys()
            self.assertIsNone(self.answer(said, answer="other"), said)
            self.assertEqual(self.state["item"]["id"], item["id"])
        self.buys()
        self.assertIsNone(self.answer("Buy two tickets for the concert on Friday.", answer="other"))


class OrderRouteCase(ServerCase):
    def say(self, text):
        return self.client.post("/v1/chat", headers=HEADERS, json={"text": text, "source": "voice", "persona": "milim", "practice": self.open, "heard": [text]}).json()

    def test_only_the_order_reaches_the_main_chat(self):
        practice.start("milim", NOW, self.rng)
        session, state = practice._open()
        item = practice._item(practice_words.BY_LINE["水"], answers.MEAN, "水")
        practice._ask(state, item, "He holds out an empty glass and says 水. What does he want, in English?", practice._now(None), self.rng)
        practicestore.coach_save(session, state["persona"], state)
        self.open = item["id"]
        self.assertIsNone(self.brain.await_args)
        out = self.say("Turn on the kitchen lights.")
        self.assertNotEqual(out.get("backend"), practice.KIND)
        self.assertEqual(self.brain.await_count, 1)
        out = self.say("Get him some water.")
        self.assertEqual((out.get("backend"), self.brain.await_count), (practice.KIND, 1))


if __name__ == "__main__":
    unittest.main()

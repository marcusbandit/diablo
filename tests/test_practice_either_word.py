"""Any word that answers a practice question is right, small words are asked in a sentence, and a question that made no
sense can be taken back (#1136)."""

import json
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answers, db
from hub.parts.practice import asking, coach, green, practice, practice_lines, practice_words, teaching, tutor
from hub.parts.practice import store as practicestore
from tests.test_practice import DAY, HEADERS, NOW, ServerCase
from tests.test_tutor import Case

TASTY = "You bite into a warm melon bread from the bakery and grin. Tell me in Japanese that it is tasty."
CURRY = "Your grandmother sets down her own curry and watches your face. What is the Japanese word for delicious?"
SCOLDED = ("Okay, that settles it. おいし just needs its last い, おいしい, delicious. But the word I asked for is the casual one you would "
           "shout over sizzling dumplings with a buddy.")
TAKES_BACK = r"(?i)\bbut\b|asked for|wanted|after me|again|casual|softer|warmer|last い|needs"
CASUAL = {"line": "うまい", "reading": "うまい", "meaning": "tasty", "level": 0, "accept": ["tasty", "also skilled"],
          "words": [{"word": "うまい", "reading": "うまい", "meaning": "tasty (casual), also skilled"}]}


class Coach(Case):
    def question(self, words):
        """Puts the open question in these words, as the tutor does."""
        session, state = practice._open()
        state["question"] = words
        practice._opened_to(state["item"], words)
        practicestore.coach_save(session, state["persona"], state)

    def next_is(self, source, kind):
        """Makes the question that was ready one for this line."""
        session, state = practice._open()
        source = practice_words.BY_LINE[source] if isinstance(source, str) else source
        state["plan"]["item"] = practice._item(source, kind, source["words"][0]["word"])
        state["plan"]["question"] = practice._question(state["plan"]["item"], state, self.rng)
        practicestore.coach_save(session, state["persona"], state)

    def met(self, *words, at=NOW - 9 * DAY, how=coach.SAID):
        for word, meaning in words:
            coach.mark(word, True, word, meaning, how, at)


class EitherWordCase(Coach):
    def test_the_clipped_word_is_right_and_nothing_is_taken_back(self):
        self.met(("うまい", "tasty (casual), also skilled"), ("おいしい", "delicious"))
        self.asks("おいしい")
        self.question(TASTY)
        self.next_is("おいしい", answers.SAY_AFTER)
        out = self.he_says("One more try and then I want a snack. おいし。", answer="right", say=SCOLDED, heard="おいし",
                           ask="おいしい, delicious. Say it after me, おいしい.")
        self.assertEqual((out["verdict"], out["say"][0]), ("right", "Okay, that settles it."))
        self.assertNotRegex(out["reply"], TAKES_BACK)
        self.assertNotIn("おいしい", out["reply"])
        self.assertEqual((self.state["right"], self.state["missed"], self.state["again"]), (1, 0, []))

    def test_a_question_left_open_from_before_takes_either_word_too(self):
        self.asks(CASUAL)
        session, state = practice._open()
        state["question"] = TASTY
        state["item"].pop("also")
        state["item"]["accept"] = ["うまい", "うまい"]
        practicestore.coach_save(session, state["persona"], state)
        out = self.he_says("おいし。")
        self.assertEqual(out["verdict"], "right")
        self.assertNotIn("うまい", out["reply"])

    def test_the_other_word_for_tasty_is_plainly_right(self):
        self.met(("うまい", "tasty (casual), also skilled"))
        for said in ("うまい。", "うまいです", "Umai."):
            with self.subTest(said=said):
                self.asks("おいしい")
                self.question(CURRY)
                right = self.state["right"]
                out = self.he_says(said)
                self.assertEqual((out["verdict"], self.state["right"], self.state["missed"]), ("right", right + 1, 0))
                self.assertNotRegex(out["reply"], TAKES_BACK)
                self.assertNotIn("おいしい", out["reply"])
                self.assertNotIn("おいしい", [back["item"]["line"] for back in self.state["again"]])
        self.assertEqual((self.tries("おいしい"), self.tries("うまい")[-1]), ([], ("said", True)))

    def test_it_is_right_whatever_the_tutor_makes_of_it(self):
        steering = "うまい, yes, that is a real word for tasty, the one you would use at a stand. For your grandmother, おいしい feels softer and warmer."
        for answer, corrected in (("right", True), ("right", False), ("wrong", True), ("unclear", False)):
            with self.subTest(answer=answer, corrected=corrected):
                self.asks("おいしい")
                self.question(CURRY)
                self.model.side_effect = None
                found = {"heard": "うまい", "answer": answer, "used": ["うまい"], "missed": ["おいしい"], "corrected": corrected, "next": True, "say": steering, "ask": ""}
                self.model.return_value = json.dumps(found, ensure_ascii=False)
                out = self.he_says("おまい。")
                self.assertEqual((out["verdict"], self.state["missed"]), ("right", 0))
                self.assertNotIn("おいしい", out["reply"])
                self.assertNotRegex(out["reply"], TAKES_BACK)
        self.assertEqual(self.tries("おいしい"), [])

    def test_the_reply_written_ahead_names_no_word_he_did_not_choose(self):
        self.asks("おいしい")
        session, state = practice._open()
        found = {"say": "おいしい, and うまい is the rough one. Lovely curry, but say it again.", "ask": "", "explained": []}
        self.assertTrue(practice._ready_ahead(session, state["plan"]["id"], found))
        self.assertNotRegex(self.state["plan"]["right"], TAKES_BACK)
        self.assertNotIn("うまい", self.state["plan"]["right"])
        out = self.he_says("うまい")
        self.assertNotIn("おいしい", out["say"][0])

    def test_other_pairs_go_the_same_way(self):
        pairs = (("分かりました", "了解", "Your boss explains the plan. Tell him you understand."),
                 ("了解", "分かりました", "A teammate calls out the time. Say understood."),
                 ("ごめん", "すみません", "You step on a friend's foot. Say sorry in Japanese."),
                 ("すみません", "ごめんなさい", "You bump a stranger's bag. Tell her sorry, in Japanese."),
                 ("ありがとう", "どうも", "A friend holds the door. Say thanks in Japanese."))
        for wanted, said, question in pairs:
            with self.subTest(wanted=wanted, said=said):
                self.asks(wanted)
                self.question(question)
                out = self.he_says(said, answer="wrong", say=f"But the word I wanted is {wanted}. Say it after me.", missed=[wanted])
                self.assertEqual((out["verdict"], self.state["missed"]), ("right", 0))
                self.assertNotIn(wanted, out["say"][0])
                self.assertNotRegex(out["say"][0], TAKES_BACK)
                self.assertNotIn(("said", False), self.tries(wanted))

    def test_two_words_of_his_that_mean_the_same_need_no_list(self):
        self.met(("くつ", "shoe"), ("シューズ", "shoe"))
        source = practice._of_card({"word": "くつ", "reading": "くつ", "meaning": "shoe"})
        self.asks(source)
        self.assertEqual(self.he_says("シューズ")["verdict"], "right")

    def test_a_word_only_the_tutor_knows_to_fit_is_right_too(self):
        self.asks("大きい")
        out = self.he_says("でっかい", answer="right", heard="でっかい", say="でっかい, sure. But the word I was after is 大きい.")
        self.assertEqual((out["verdict"], out["say"][0]), ("right", "でっかい, sure."))
        self.assertNotIn("大きい", [back["item"]["line"] for back in self.state["again"]])

    def test_a_word_that_does_not_fit_the_question_is_still_wrong(self):
        self.asks("すみません")
        self.question("Someone stands in front of the train door. Which phrase means excuse me?")
        self.assertNotIn("ごめん", self.state["item"]["accept"])
        for wanted, said in (("犬", ("猫。", "Neko.")), ("寒い", ("暑い", "あつい"))):
            self.asks(wanted)
            self.assertEqual(self.he_says(*said, answer="wrong", say="That is another one.", missed=[wanted])["verdict"], "wrong")

    def test_a_last_sound_the_transcript_lost_is_no_mistake(self):
        for wanted, heard in (("おいしい", "おいし"), ("寒い", "さむ"), ("ありがとう", "ありがと"), ("分からない", "わからな")):
            item = {"kind": answers.SAY, "line": wanted, "accept": [wanted]}
            self.assertEqual(answers.judge(heard, item)[0], answers.RIGHT, heard)
        for wanted, heard in (("いくら", "いく"), ("安い", "たかい"), ("水", "み"), ("友達", "と")):
            self.assertNotEqual(answers.said_right(heard, [wanted]), answers.RIGHT, heard)
        self.assertIsNone(answers.settled("さむ", {"kind": answers.SAY, "line": "寒い", "accept": ["寒い", "さむい"]}))

    def test_the_next_question_is_never_the_word_he_has_just_said(self):
        for kind in (answers.SAY, answers.SAY_AFTER):
            self.asks("水")
            self.next_is("水", kind)
            out = self.he_says("水")
            self.assertNotEqual(out["coach"]["line"], "水")


class NeverAskedCase(Coach):
    def test_it_is_never_picked_new_due_or_back(self):
        for days in range(1, 6):
            coach.mark("うまい", days % 2 == 0, "うまい", "tasty (casual), also skilled", coach.SAID if days % 3 else coach.HEARD, NOW - days * 9 * DAY)
            coach.mark("おいしい", True, "おいしい", "delicious", coach.SAID, NOW - days * 9 * DAY)
        practicestore.coach_bank_add([CASUAL, {**CASUAL, "line": "このパンはうまい", "reading": "このぱんはうまい", "words": [{"word": "パン", "reading": "ぱん", "meaning": "bread"}]}], NOW)
        held = coach.cards()
        self.assertIn("うまい", held[coach.SAID])
        self.assertNotIn("うまい", coach.words_note(NOW, held))
        self.assertNotIn("うまい", coach.working(held, ["うまい"], (), NOW, size=50))
        self.assertEqual([item["line"] for item in coach.bank() if "うまい" in item["line"]], [])
        self.asks("おいしい")
        old = {"item": practice._item(CASUAL, answers.SAY, "うまい"), "at": NOW - 60, "count": 0}
        asked = set()
        for turn in range(120):
            for session in coach.SESSION_TYPES:
                state = {**self.state, "again": [json.loads(json.dumps(old))], "pool": ["うまい"], "session_type": session, "count": turn, "used": []}
                found = practice.choose(state, NOW + turn, self.rng)
                asked.add(found["target"])
                self.assertNotIn("うまい", f"{found['line']} {found['target']} {practice._question(found, state, self.rng)}")
        self.assertIn("おいしい", asked)
        self.assertEqual(len(practicestore.japanese_history()["tries"]), 10)

    def test_a_question_for_it_that_was_ready_gives_way(self):
        self.asks("水")
        self.next_is(CASUAL, answers.SAY)
        self.assertNotEqual(self.he_says("水")["coach"]["line"], "うまい")

    def test_a_missed_word_whose_return_gave_way_still_comes_back(self):
        self.asks("水")
        self.next_is("水", answers.SAY)
        session, state = practice._open()
        state["plan"]["item"]["back"] = True
        practicestore.coach_save(session, state["persona"], state)
        self.he_says("水")
        self.assertIn("水", [back["item"]["line"] for back in [*self.state["again"], *self.state["plan"]["again"]]])

    def test_a_question_put_another_way_takes_the_words_that_fit_it_now(self):
        self.asks("すみません")
        self.question("Someone stands in front of the train door. Which phrase means excuse me?")
        self.he_says("Can you ask it another way?", answer="none", say="Sure.", ask="You step on her foot. Tell her sorry in Japanese.", moves=False)
        self.assertIn("ごめん", self.state["item"]["accept"])

    def test_a_meaning_set_apart_in_brackets_is_another_word(self):
        coach.add_word("冷たい", "つめたい", "cold (to the touch)")
        self.asks("寒い")
        self.assertNotIn("冷たい", self.state["item"]["accept"])

    def test_no_question_hints_at_which_of_the_two(self):
        item = practice._item(practice_words.BY_LINE["おいしい"], answers.SAY, "おいしい")
        for question in ("Which polite word means delicious in Japanese?", "What is the softer word for tasty in Japanese?", "Not うまい, the other one in Japanese?"):
            self.assertFalse(tutor.opens(question, item), question)
        self.assertTrue(tutor.opens(TASTY, item))
        self.assertTrue(tutor.opens(teaching.scene(item), item))


class WishesCase(Coach):
    def test_what_he_said_about_practice_reaches_the_coach(self):
        db.add_fact("Always take either word for tasty.", ["japanese", "practice"], stated=True)
        db.add_fact("He seems to like trains.", ["japanese", "practice", "learned"])
        db.add_fact("The school fees are due.", ["japanese", "money"], stated=True)
        old = db.add_fact("Quiz him on both.", ["japanese", "coach"], stated=True)
        with db.write() as conn:
            conn.execute("UPDATE fact_marks SET let_go = 1 WHERE fact_id = ?", (old,))
        self.asks("大きい")
        self.he_says("犬は大きいです", answer="right", used=["大きい"])
        prompt = self.asked_of_the_model()
        self.assertIn("- Always take either word for tasty.", prompt)
        for other in ("trains", "fees", "Quiz him"):
            self.assertNotIn(other, prompt)
        self.assertIn("either word", tutor.ahead_prompt(self.state["item"], "q", self.state["item"], wishes=practice._wishes()))


class SmallWordCase(Coach):
    def ending(self, **more):
        coach.mark("ですね", True, "ですね", "it is, isn't it", coach.SAID, NOW - 20 * DAY)
        held = coach.cards()
        source = practice._line_for(held[coach.SAID]["ですね"], held, [], self.rng)
        if self.state is None:
            practice.start("milim", NOW, self.rng)
        session, state = practice._open()
        item = practice._item(source, answers.SAY, "ですね", colour=coach.colour_of("ですね"))
        practice._ask(state, item, practice._question(item, state, self.rng), NOW, self.rng)
        practicestore.coach_save(session, state["persona"], state)
        return self.state["item"]

    def test_an_ending_is_asked_in_a_whole_sentence(self):
        item = self.ending()
        self.assertGreater(len(item["line"]), len("ですね"))
        self.assertTrue(item["line"].endswith("ですね"))
        self.assertNotRegex(self.state["question"], r"(?i)\bending\b|\bparticle\b|\bword\b")
        self.assertFalse(tutor.opens("Your friend says tomorrow will be very busy, and you agree politely. What is that polite ending in Japanese?", item))
        for word in ("ですね", "この", "ね"):
            for kind in (coach.SAID, coach.HEARD):
                source = practice._line_for({"word": word, "reading": word, "meaning": "", "box": 0, "how": kind}, coach.cards(), [], self.rng)
                self.assertTrue(source is None or source["line"] != word and asking.holds(source["line"], word), word)
        self.assertIsNone(practice._line_for({"word": "まで", "reading": "まで", "meaning": "until", "box": 0}, coach.cards(), [], self.rng))

    def test_any_natural_line_with_it_is_right(self):
        for said in ("そうですね。", "忙しいですね", "明日は忙しいですね。", "いい天気ですね", "Sou desu ne."):
            for answer in ("wrong", "unclear", "right"):
                with self.subTest(said=said, answer=answer):
                    self.ending()
                    before = len(self.tries("ですね"))
                    out = self.he_says(said, answer=answer, say="Lovely.", moves=False)
                    self.assertEqual((out["verdict"], [right for _, right in self.tries("ですね")[before:]]), ("right", [True]))
        self.assertEqual(self.state["missed"], 0)

    def test_the_line_without_the_ending_is_not_it(self):
        item = self.ending()
        said = item["line"].removesuffix("ね")
        out = self.he_says(said, answer="unclear", say="Nearly there.", moves=False)
        self.assertEqual((out["verdict"], out["coach"]["id"]), ("unclear", item["id"]))

    def test_a_small_word_is_not_found_in_other_words(self):
        for said, word, there in (("わかりません", "か", False), ("行きますか", "か", True), ("I have no idea what that is", "の", False), ("I made it", "まで", False),
                                  ("駅まで行きます", "まで", True), ("それは私の本です", "の", True), ("Sou desu ne.", "ですね", True)):
            self.assertEqual(asking.spoken_in(said, word), there, said)

    def test_an_example_of_a_sound_or_of_his_own_word_stays(self):
        for kept in ("You said 猫, as in 猫カフェ.", "It begins with the same sound as in いす."):
            self.assertEqual(asking.true_examples(kept, lambda part: "犬" in part, sounds="い"), (kept, False))

    def test_an_example_in_a_hint_holds_what_it_shows(self):
        item = self.ending()
        out = self.he_says("です。", answer="unclear", moves=False,
                           say="You said です, which stands fine on its own. To agree you add one small sound after it, the same one you hear in 寒いです, is it not.")
        self.assertEqual(out["coach"]["id"], item["id"])
        self.assertNotIn("寒いです", out["say"][0])
        self.assertIn("starts with", out["say"][0])
        self.ending()
        shown = "The ending is there, as in 寒いですね."
        self.assertEqual(asking.true_examples(shown, lambda part: tutor.holds(part, item)), (shown, False))
        for word, aid in ((word, teaching.of(word)) for word in ("ですね", "この", "おいしい")):
            self.assertIn(word, aid["sentence"])


class VoidCase(Coach):
    def standing(self, word):
        rows = practicestore.japanese_history()
        return ([one for one in rows["words"] if one["word"] == word], [one for one in rows["cards"] if one["word"] == word], coach.colour_of(word))

    def test_it_is_as_if_the_question_was_never_asked(self):
        for at, right, how in ((30, True, coach.SAID), (20, False, coach.SAID), (19, True, green.USED), (12, True, coach.HEARD)):
            coach.mark("駅", right, "えき", "station", how, NOW - at * DAY)
        before = self.standing("駅")
        ids = [coach.mark("駅", False, how=coach.SAID, now=NOW)["tried"], coach.mark("駅", True, how=coach.SAID, now=NOW + 40)["tried"]]
        self.assertNotEqual(self.standing("駅"), before)
        self.assertEqual(coach.void(ids, now=NOW + 60), [{"word": "駅", "colour": before[2], "voided": sorted(ids)}])
        self.assertEqual(self.standing("駅"), before)
        self.assertEqual(coach.void(ids), [])
        with sqlite3.connect(db.path()) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM japanese_tries WHERE word = '駅'").fetchone()[0], 6)

    def test_the_only_try_at_a_word_makes_it_new_again(self):
        coach.mark("犬", False, "いぬ", "dog", now=NOW)
        self.assertEqual(coach.void(word="犬")[0]["colour"], green.NEW)
        self.assertEqual(coach.colour_of("犬"), green.NEW)

    def test_the_tool_and_the_route_take_back_a_miss(self):
        coach.mark("犬", True, "いぬ", "dog", now=NOW - DAY)
        coach.mark("犬", False, now=NOW)
        self.assertIn("犬 no longer carries 1 answer and is", coach.tool({"action": "void", "word": "犬"}))
        self.assertIn("no such answer", coach.tool({"action": "void", "word": "犬"}))

    def test_he_says_the_open_question_made_no_sense(self):
        item = self.asks("犬")
        self.he_says("猫", "ねこ", answer="wrong", say="That is a cat.", missed=["犬"], moves=False)
        self.assertEqual(self.tries("犬"), [("said", False)])
        out = self.he_says("That question made no sense at all.")
        self.assertNotEqual(out["coach"]["id"], item["id"])
        self.assertIn(out["say"][0], practice_lines.VOIDED["milim"])
        self.assertEqual((self.tries("犬"), self.state["missed"], coach.colour_of("犬"), self.state["count"]), ([], 0, green.NEW, 0))
        self.assertNotIn("犬", self.state["words"])

    def test_he_says_it_of_the_question_before(self):
        self.asks("犬")
        self.he_says("猫", "ねこ", answer="wrong", say="That is a cat.", missed=["犬"], moves=False)
        out = self.he_says("鳥", "とり", answer="wrong", say="That is a bird. It was 犬.", missed=["犬"])
        self.assertEqual((self.state["missed"], self.tries("犬")), (1, [("said", False)]))
        open_one = out["coach"]["id"]
        out = self.he_says("Hang on, that last question did not make any sense, it was your mistake.")
        self.assertEqual((out["coach"]["id"], self.state["missed"], self.tries("犬")), (open_one, 0, []))
        self.assertNotIn("犬", [back["item"]["line"] for back in [*self.state["again"], *self.state["late"]]])

    def test_the_tutor_hears_it_in_other_words(self):
        self.asks("犬")
        self.he_says("猫", "ねこ", answer="wrong", say="That is a cat.", missed=["犬"], moves=False)
        self.model.return_value = json.dumps({"heard": "", "answer": "none", "void": True, "next": True, "say": "Fair, I put that badly.", "ask": ""})
        out = self.he_says("Nobody could have known what you were on about there")
        self.assertEqual((out["say"][0], self.tries("犬")), ("Fair, I put that badly.", []))

    def test_only_a_plain_word_about_the_question_does_it(self):
        for line in ("that question made no sense", "This sentence makes no sense.", "That was your mistake.", "That question was your mistake.",
                     "that was a bad question", "scrap that question", "That one shouldn't count, that question should not count"):
            self.assertTrue(answers.faults(line), line)
        for line in ("does that make sense", "It doesn't make sense to use は there", "it didn't make any sense", "tell Sam that was a bad question", "that makes sense", "this sentence makes no sense to me", "This is useless, you never hear me.",
                     "maybe a stupid question, what is it", "my mistake", "I don't know"):
            self.assertFalse(answers.faults(line), line)


    def test_a_word_that_came_back_keeps_its_earlier_miss(self):
        self.asks("犬")
        self.he_says("猫", "ねこ", answer="wrong", say="That is a bird. It was 犬.", missed=["犬"])
        session, state = practice._open()
        back = next(one for one in [*state["again"], *state["late"], *state["plan"]["again"]] if one["item"]["target"] == "犬")
        returned = dict(back["item"], id="back", back=True, **practice.FRESH)
        practice._ask(state, returned, practice._question(returned, state, self.rng), NOW, self.rng)
        practicestore.coach_save(session, state["persona"], state)
        self.he_says("猫", "ねこ", answer="wrong", say="That is a cat.", missed=["犬"], moves=False)
        self.he_says("That question made no sense.")
        self.assertEqual(self.tries("犬"), [("said", False)])

    def test_saying_it_twice_takes_back_one_question(self):
        self.asks("犬")
        self.he_says("鳥", "とり", answer="wrong", say="That is a bird. It was 犬.", missed=["犬"])
        self.he_says("猿", "さる", answer="wrong", say="That is a monkey.", moves=False)
        self.he_says("That question made no sense.")
        self.he_says("Yeah, that question made no sense.")
        self.assertEqual((self.tries("犬"), self.state["missed"]), ([("said", False)], 1))

    def test_every_try_of_a_word_of_his_own_can_go(self):
        coach.mark("琥珀", True, "こはく", "amber", coach.HEARD, NOW - DAY)
        coach.void([practicestore.japanese_history()["tries"][-1]["id"]])
        coach.mark("琥珀", False, how=coach.SAID, now=NOW)
        self.assertEqual(coach.void(word="琥珀")[0]["voided"], [2])

    def test_an_order_about_a_question_is_still_an_order(self):
        self.asks("犬")
        self.assertIsNone(self.he_says("Diablo, tell Sam that was a bad question"))


class VoidRouteCase(ServerCase):
    def test_the_route(self):
        coach.mark("犬", True, "いぬ", "dog", now=NOW - DAY)
        tried = coach.mark("犬", False, now=NOW)["tried"]
        self.assertEqual(self.client.post("/v1/coach/void", json={"tries": [tried]}).status_code, 403)
        out = self.client.post("/v1/coach/void", headers=HEADERS, json={"tries": [tried]})
        self.assertEqual((out.status_code, out.json()["words"][0]["voided"]), (200, [tried]))
        self.assertEqual(self.client.post("/v1/coach/void", headers=HEADERS, json={"tries": [tried]}).status_code, 404)


class SpokenCase(unittest.TestCase):
    def test_no_line_is_shouted(self):
        for said in (line for lines in practice_lines.VOIDED.values() for line in lines):
            self.assertNotRegex(said, "[!！]")

    def test_what_a_right_answer_may_not_hear(self):
        for say, left in ((SCOLDED, "Okay, that settles it."), ("Lovely, but it needs more heart.", ""), ("Right you are. Repeat after me, 水.", "Right you are."),
                          ("Yes. This time I want the gentler word.", "Yes."), ("Perfect, warm bread.", "Perfect, warm bread.")):
            clipped = ["おいしい"] if say == SCOLDED else []
            self.assertEqual(asking.agreed(say, (), clipped), left)
        self.assertEqual(asking.agreed("Nice line, but dogs take が here.", own=True), "Nice line. Dogs take が here.")


if __name__ == "__main__":
    unittest.main()

import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answers, furigana, tts
from hub.parts.practice import aloud, cards, coach, green, lesson, paint, pitch, practice, practice_lines, practice_words, teaching
from hub.parts.practice import store as practicestore
from tests.test_practice import DAY, HEADERS, NOW, ServerCase as Server, said
from tests.test_practice_understands import Talk as Talking
from tests.test_practice_teaches import Case

FALL = [{"moras": [["ね", 1], ["こ", 0]], "drop": False}]
FLAT = [{"moras": [["み", 0], ["ず", 1]], "drop": False}]
LAST = [{"moras": [["い", 0], ["ぬ", 1]], "drop": True}]
MIDDLE = [{"moras": [["た", 0], ["ま", 1], ["ご", 0]], "drop": False}]
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x40\x1f\x00\x00\x80\x3e\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"


def colours(painted, text):
    return {text[at:end]: colour for at, end, colour in painted["marks"]}


class LessonBase(Case):
    def meets(self, word, kind=answers.MEAN):
        """A session whose open question brings in a word he never met."""
        return self.ask(word, kind)

    def reading_of_all(self, out):
        return " ".join(out["say"][:-1])


class PaintCase(LessonBase):
    def test_every_word_has_its_colour_and_particles_have_none(self):
        coach.mark("猫", False, "ねこ", "cat", now=NOW - DAY)
        for day in range(3):
            coach.mark("好き", True, "すき", "like", now=NOW - (9 - day) * DAY)
        text = "猫が好きです"
        found = paint.Palette().paint(text)
        self.assertEqual(colours(found, text), {"猫": "red", "好きです": coach.colour_of("好き")})
        self.assertNotEqual(coach.colour_of("好き"), green.NEW)
        self.assertEqual(found["ruby"], [["猫", "ねこ"], ["好", "す"]])

    def test_a_word_he_never_met_is_new(self):
        text = "お茶を飲みます"
        self.assertEqual(set(colours(paint.Palette().paint(text), text).values()), {"new"})

    def test_a_set_phrase_is_one_word(self):
        coach.mark("ちょっと待って", False, "ちょっとまって", "wait a moment", now=NOW - DAY)
        text = "先生、ちょっと待ってください"
        self.assertEqual(colours(paint.Palette().paint(text), text)["ちょっと待ってください"], "red")

    def test_a_word_written_in_kana_or_conjugated_is_the_same_word(self):
        coach.mark("食べる", False, "たべる", "to eat", now=NOW - DAY)
        coach.mark("猫", False, "ねこ", "cat", now=NOW - DAY)
        for text, part in (("もう食べました", "食べました"), ("ねこがいます", "ねこ")):
            self.assertEqual(colours(paint.Palette().paint(text), text)[part], "red", text)

    def test_places_are_counted_as_a_screen_counts(self):
        found = paint.Palette().paint("😀猫 yes")
        self.assertEqual(found["marks"], [[2, 3, "new"]])
        self.assertIsNone(paint.Palette().paint("only English"))

    def test_what_he_does_not_need_is_no_place_he_enters(self):
        coach.mark("要る", False, "いる", "to need", now=NOW - DAY)
        text = "水はいりません"
        self.assertEqual(set(colours(paint.Palette().paint(text), text)), {"水", "いりません"})
        for text, whole in (("昨日はいりました", "はいりました"), ("まだはいりません", "はいりません"), ("来週はいります", "はいります")):
            self.assertIn(whole, [word["surface"] for word in furigana.words(text)])
        for text in ("傘はいりますか", "お水はいりますか"):
            self.assertIn("いります", [word["surface"] for word in furigana.words(text)])
        self.assertIn("はいります", [word["surface"] for word in furigana.words("お風呂はいりますか")])
        text = "部屋にはいります"
        self.assertEqual(set(colours(paint.Palette().paint(text), text)), {"部屋", "はいります"})

    def test_the_reading_given_wins(self):
        self.assertEqual(paint.Palette().paint("家", "いえ")["ruby"], [["家", "いえ"]])

    def test_a_colour_that_is_the_answer_never_shows(self):
        coach.mark("赤", False, "あか", "red", now=NOW - DAY)
        practice.start("diablo", NOW, self.rng)
        session, state = practice._open()
        source = {"line": "赤", "reading": "あか", "meaning": "red", "level": 0, "accept": ["red"], "words": [{"word": "赤", "reading": "あか", "meaning": "red"}]}
        practice._ask(state, practice._item(source, answers.MEAN, "赤", colour="red"), "What does 赤 mean?", NOW, self.rng)
        practicestore.coach_save(session, "diablo", state)
        shown = practice.view()["session"]
        self.assertEqual((shown["item"]["paint"]["marks"], shown["item"]["asked"]["marks"]), ([], []))
        self.assertNotIn('"red"', json.dumps([shown["item"]["paint"], shown["item"]["asked"], [line["paint"] for line in shown["lines"]]]))

    def test_the_view_paints_what_is_shown_and_keeps_the_answer_back(self):
        self.meets("水")
        item = practice.view()["session"]["item"]
        self.assertEqual(colours(item["paint"], item["line"]), {"水": "new"})
        self.meets("水", answers.SAY)
        item = practice.view()["session"]["item"]
        self.assertIsNone(item["paint"])
        self.assertNotIn("水", json.dumps(item, ensure_ascii=False))


class TaughtCase(LessonBase):
    def test_a_right_first_guess_is_taught(self):
        with mock.patch.object(pitch, "of", return_value=FLAT):
            self.meets("水")
            ahead = practice.public(self.state)["ahead"]
            out = self.take("water")
        self.assertEqual((out["verdict"], out["say"]), (answers.RIGHT, ahead))
        self.assertEqual(len(out["say"]), 5)
        self.assertTrue("水" in out["say"][1] and "water" in out["say"][1])
        self.assertIn("水", out["say"][2])
        self.assertIn(self.state["lesson"]["sentence"], out["say"][3])
        self.assertEqual((out["was"]["card"]["new"], out["was"]["card"]["tip"], out["was"]["card"]["tip_paint"]), (True, "", None))
        self.assertGreaterEqual(len(out["was"]["card"]["examples"]), 4)

    def test_a_wrong_first_guess_is_taught_at_once(self):
        with mock.patch.object(pitch, "of", return_value=FLAT):
            self.meets("水")
            out = self.take("fire", said("answer"))
        self.assertEqual(out["verdict"], "wrong")
        self.assertIn("water", out["say"][0])
        self.assertEqual(out["say"][2], teaching.of("水")["tip"])
        self.assertEqual(colours(out["was"]["card"]["tip_paint"], out["was"]["card"]["tip"]), {"水": "red"})
        self.assertEqual(sum("水" in part for part in out["say"][:-1]), 4)
        self.assertEqual(self.tries("水"), [("heard", False)])
        self.assertNotEqual(out["coach"]["line"], "水")

    def test_he_guesses_before_he_is_told(self):
        self.meets("水")
        out = self.take("I don't know")
        self.assertEqual(out["coach"]["line"], "水")
        self.assertNotIn("water", out["reply"].lower())
        self.assertIn("water", self.reading_of_all(self.take("no idea")).lower())
        self.assertIn("lesson", self.state)

    def test_a_word_is_taught_once_and_only_when_new(self):
        self.meets("水")
        self.take("water")
        self.assertEqual(self.state["taught"], ["水"])
        self.ask("水")
        self.assertEqual(len(self.take("water", at=NOW + 900)["say"]), 2)
        coach.mark("猫", False, "ねこ", "cat", now=NOW - 2 * DAY)
        self.ask("猫")
        self.assertIsNone(self.state["plan"]["lesson"])

    def test_a_lesson_nobody_hears_is_not_ticked_off(self):
        self.meets("水")
        session, state = practice._open()
        out = practice._taken(session, state["item"]["id"], "water", "typed", "passed-1", answers.RIGHT, "", NOW + 5, self.rng, passed=True)
        self.assertEqual(out["say"], [])
        self.assertNotIn("水", self.state.get("taught", []))
        self.assertNotIn("lesson", self.state)

    def test_his_guess_alone_decides_how_the_word_stands(self):
        self.meets("水")
        self.take("water")
        self.assertEqual((self.tries("水"), coach.colour_of("水")), ([("heard", True)], coach.colour_of("水")))
        self.assertEqual(self.state["right"], 1)

    def test_the_lesson_never_answers_the_next_question(self):
        self.meets("水")
        session, state = practice._open()
        state["plan"]["item"] = practice._item(practice_words.BY_LINE["猫"], answers.SAY, "猫", colour="new")
        state["plan"]["lesson"].update(sentence="猫が水を飲みます", example="For example, 猫が水を飲みます, the cat drinks water.")
        practicestore.coach_save(session, "diablo", state)
        out = self.take("water")
        self.assertEqual(out["coach"]["line"], "猫")
        self.assertNotIn("猫", " ".join(out["say"]))
        self.assertNotIn("猫", json.dumps(out["was"], ensure_ascii=False))

    def test_the_melody_in_words(self):
        for contour, mora in ((FALL, "ね"), (FLAT, ""), (LAST, ""), (MIDDLE, "ま")):
            with mock.patch.object(pitch, "of", return_value=contour):
                line = lesson.melody({"word": "語", "reading": "ご"}, [], self.rng)
            self.assertIn("語", line)
            self.assertIn(mora, line)
        for contour in (None, [*FALL, *FLAT], [{"moras": [["え", 1]], "drop": False}]):
            with mock.patch.object(pitch, "of", return_value=contour):
                self.assertEqual(lesson.melody({"word": "語", "reading": "ご"}, [], self.rng), "")

    def test_the_lines_are_plain(self):
        for line in (*practice_lines.NEW_WORD, *practice_lines.SLOWER, *(line for one in practice_lines.MELODY.values() for line in one)):
            self.assertNotRegex(line, "[" + chr(8211) + chr(8212) + "!]")
            self.assertTrue(line[0].isupper() or line[0] == "{")


class SlowerCase(LessonBase):
    def test_slower_after_a_lesson_says_its_sentence_a_word_at_a_time(self):
        self.meets("水")
        self.take("water")
        sentence, question, right = self.state["lesson"]["sentence"], self.state["question"], self.state["right"]
        for text in ("slower", "Can you say that slower please", "say the sentence slowly", "もっとゆっくり"):
            out = self.take(text)
            self.assertEqual((out["verdict"], out["say"][-1], self.state["right"]), (answers.REPEAT, question, right), text)
            self.assertIn("、", out["say"][0])
            self.assertEqual(re.sub("[、。]", "", re.search("[぀-鿿、]+", out["say"][0]).group()), re.sub("[、。]", "", sentence))

    def test_what_is_no_wish_for_slower(self):
        for text in ("slow", "the slow train", "he drives slowly to work", "おそい"):
            self.assertFalse(answers.slower(text), text)

    def test_slowly_is_an_answer_where_it_is_the_right_one(self):
        self.meets("水")
        self.take("water")
        session, state = practice._open()
        state["item"].update(kind=answers.MEAN, accept=["slowly"])
        practicestore.coach_save(session, "diablo", state)
        self.assertEqual(self.take("slowly")["verdict"], answers.RIGHT)

    def test_without_a_lesson_it_is_the_question_again(self):
        coach.mark("水", False, "みず", "water", now=NOW - 2 * DAY)
        self.ask("水")
        self.assertEqual(self.take("slower")["verdict"], answers.REPEAT)
        self.assertNotIn("lesson", self.state)


class TutorCase(Talking):
    def test_a_wrong_first_guess_moves_on_and_is_taught(self):
        self.asks("水", answers.MEAN)
        out = self.he_says("fire", answer="wrong", say="That is another one. Think of rain.", moves=False, missed=["水"])
        self.assertNotIn("Think of rain", out["reply"])
        self.assertIn("water", out["reply"])
        self.assertNotEqual(out["coach"]["line"], "水")
        self.assertTrue(out["was"]["card"]["new"])

    def test_a_word_he_has_met_keeps_its_clue_and_second_go(self):
        coach.mark("水", False, "みず", "water", now=NOW - 2 * DAY)
        self.asks("水", answers.MEAN)
        out = self.he_says("fire", answer="wrong", say="That is another one. Think of rain.", moves=False, missed=["水"])
        self.assertIn("Think of rain", out["reply"])
        self.assertEqual(out["coach"]["line"], "水")


class CardCase(LessonBase):
    def test_a_word_has_several_checked_examples(self):
        found = cards.of("水")
        self.assertGreaterEqual(len(found["examples"]), 4)
        self.assertEqual(found["paint"], {"ruby": [["水", "みず"]], "marks": [[0, 1, "new"]]})
        for one in found["examples"]:
            self.assertIn("水", one["sentence"])
            self.assertTrue(one["reading"] and one["meaning"] and one["paint"]["marks"] and one["paint"]["ruby"])
            self.assertTrue(one["audio"].startswith("/v1/coach/say?text=%") and one["slow"].endswith("&slow=1"))

    def test_the_card_never_answers_the_open_question(self):
        self.meets("水")
        self.assertEqual({one["meaning"] for one in cards.of("水")["examples"]}, {""})
        self.meets("水", answers.SAY)
        self.assertEqual(cards.of("水"), {"word": "水", "paint": None, "examples": [], "audio": "", "slow": ""})
        for word in ("お茶", "犬"):
            self.assertFalse(any("水" in one["sentence"] for one in cards.of(word)["examples"]))

    def test_the_question_behind_a_word_he_says_again_is_held_back_too(self):
        self.meets("猫")
        session, state = practice._open()
        state["plan"] = {**state["plan"], "item": practice._item(practice_words.BY_LINE["水"], answers.SAY, "水", colour="new")}
        state["item"]["tone"] = {"word": "猫"}
        practicestore.coach_save(session, "diablo", state)
        self.assertEqual(cards.of("水"), {"word": "水", "paint": None, "examples": [], "audio": "", "slow": ""})

    def test_a_word_of_his_own_shows_only_what_was_checked(self):
        coach.mark("ふくろ", False, "ふくろ", "bag", now=NOW - DAY)
        coach.mark("眠気", False, "ねむけ", "drowsiness", now=NOW - DAY)
        self.assertEqual(cards.of("眠気")["examples"], [])
        good = {"word": "眠気", "sentence": "眠気が来ました", "reading": "ねむけがきました", "translation": "I got sleepy"}
        rows = [good, dict(good, sentence="眠気がありません", reading="ねむけがありません", translation="I am not drowsy"),
                dict(good, sentence="眠気がひどい", reading="ねむいがひどい"), dict(good, sentence="とても眠い", reading="とてもねむい"), "x"]
        ask, check = mock.AsyncMock(return_value=json.dumps(rows, ensure_ascii=False)), mock.AsyncMock(return_value="[1]")
        with mock.patch.object(teaching, "_asked_more", set()):
            import asyncio
            self.assertEqual(asyncio.run(practice.fill_examples(ask, check, NOW)), 1)
            self.assertEqual(asyncio.run(practice.fill_examples(ask, check, NOW)), 0)
        ask.assert_awaited_once()
        self.assertEqual([row["id"] for row in json.loads(check.await_args.args[0])], [0, 1])
        self.assertEqual([one["sentence"] for one in cards.of("眠気")["examples"]], ["眠気がありません"])

    def test_a_check_that_says_nothing_lets_nothing_through(self):
        for raw in ("", "fine", "[true]", "{}", '["0"]', "[7]"):
            self.assertEqual(teaching.let_through(raw, [{"word": "a"}]), [], raw)

    def test_the_reading_of_every_shipped_sentence_is_known(self):
        for word in ("私", "お腹が空いた", "何"):
            for one in teaching.examples(word):
                self.assertEqual(furigana.hiragana(furigana.in_kana(one["sentence"])), furigana.hiragana(one["reading"]))


class SoundCase(Server):
    def test_only_what_practice_has_is_said_and_only_once(self):
        with mock.patch.object(tts, "speak", return_value=WAV) as speak, mock.patch.object(aloud, "_stretched", side_effect=lambda sound: sound + b"slow") as stretched:
            for _ in range(2):
                out = self.client.get("/v1/coach/say", params={"text": "水をください"}, headers=HEADERS)
                slow = self.client.get("/v1/coach/say", params={"text": "水をください", "slow": 1}, headers=HEADERS)
            self.assertEqual((out.status_code, out.headers["content-type"], out.content[:4]), (200, "audio/wav", b"RIFF"))
            self.assertTrue(slow.content.endswith(b"slow"))
            speak.assert_called_once()
            stretched.assert_called_once()
            self.assertEqual(self.client.get("/v1/coach/say", params={"text": "何でも言う"}, headers=HEADERS).status_code, 404)
            self.assertEqual(self.client.get("/v1/coach/say", params={"text": "水"}).status_code, 403)

    def test_a_word_said_unchecked_is_made_again_once_the_accent_part_is_back(self):
        accent = mock.Mock(**{"on.return_value": True, "correct.return_value": "", "sound.return_value": None, "refused.return_value": False})
        checked = WAV + b"checked"
        with mock.patch.object(pitch, "of", return_value=FLAT), mock.patch.object(aloud.parts, "other", return_value=accent), \
                mock.patch.object(tts, "speak", return_value=WAV) as speak, mock.patch.object(aloud, "_stretched", side_effect=lambda sound: sound + b"slow"):
            first = aloud.wav("水", slow=True)
            self.assertEqual(aloud.wav("水", slow=True), first)
            speak.assert_called_once()
            with mock.patch.object(aloud, "UNCHECKED_S", 0), mock.patch.object(tts, "speak", side_effect=RuntimeError("no voice")):
                self.assertEqual(aloud.wav("水", slow=True), first)
            accent.sound.return_value = checked
            with mock.patch.object(aloud, "UNCHECKED_S", 0):
                self.assertEqual((aloud.wav("水"), aloud.wav("水", slow=True)), (checked, checked + b"slow"))
            accent.sound.return_value = None
            self.assertEqual(aloud.wav("水"), checked)
            speak.assert_called_once()

    def test_a_line_the_accent_part_will_never_be_sure_of_is_recorded_once(self):
        from hub.parts.accent import accent

        away, unsure = mock.Mock(status_code=503, content=b""), mock.Mock(status_code=422, content=b"")
        with mock.patch.object(pitch, "of", return_value=FLAT), mock.patch.object(accent, "on", return_value=True), mock.patch.object(accent, "base", return_value="http://accent"), \
                mock.patch.object(aloud, "UNCHECKED_S", 0), mock.patch.object(tts, "speak", return_value=WAV) as speak, mock.patch.object(accent.httpx, "post", return_value=away) as post:
            aloud.wav("水")
            aloud.wav("水")
            self.assertEqual(speak.call_count, 2)
            post.return_value = unsure
            aloud.wav("水")
            aloud.wav("水")
            self.assertEqual(speak.call_count, 3)

    def test_a_voice_that_fails_keeps_nothing(self):
        with mock.patch.object(tts, "speak", side_effect=RuntimeError("no voice")):
            self.assertEqual(self.client.get("/v1/coach/say", params={"text": "水"}, headers=HEADERS).status_code, 502)
        with mock.patch.object(tts, "speak", return_value=WAV):
            self.assertEqual(self.client.get("/v1/coach/say", params={"text": "水"}, headers=HEADERS).status_code, 200)

    def test_the_examples_and_the_days(self):
        found = self.client.get("/v1/coach/examples", params={"word": "猫"}, headers=HEADERS).json()
        self.assertEqual((found["word"], len(found["examples"]) >= 4), ("猫", True))
        self.assertEqual(self.client.get("/v1/coach/days", headers=HEADERS).json(), {"days": [], "today": ""})


if __name__ == "__main__":
    unittest.main()

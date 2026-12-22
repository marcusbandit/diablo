"""A practice answer said to a phone: what the hub makes of the clip, and when his turn is over (docs/stt.md, "An answer said
to a phone"). The readings are those Whisper and ElevenLabs gave on 2026-12-15 for made-up lines with mistakes in them."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from hub import answers, japanesefirst, server, stt
from hub.parts.practice import practice
from tests.test_practice import HEADERS
from tests.test_practice_heard import RIGHT_SIDE, THIS, Case

WATER = {"line": "水を飲みます", "reading": "みずをのみます", "meaning": "I drink water", "level": 1, "accept": ["i drink water"],
         "words": [{"word": "水", "reading": "みず", "meaning": "water"}]}
OWN = {"name": "local", "base_url": "http://127.0.0.1:1/v1", "api_key": "k", "model": "w", "checked": True, "timeout": 5.0, "kind": "openai"}
GROQ = {**OWN, "name": "cloud", "base_url": "http://127.0.0.1:2/v1", "checked": False}
ELEVEN = {**OWN, "name": "eleven", "base_url": "http://127.0.0.1:3/v1", "checked": False, "kind": "elevenlabs"}


def saying(line, reading="", kind=answers.SAY):
    return {"id": "q", "kind": kind, "line": line, "reading": reading or line, "accept": [line, reading or line]}


class FaithfulCase(unittest.TestCase):
    """What he got wrong has to reach the coach as he said it."""

    def pick(self, english, japanese, expect, plain, meaning=""):
        self.kept, self.referee = [], mock.Mock(return_value=plain)
        return japanesefirst.pick(english, [lambda: (japanese, None)], expect, meaning=meaning, kept=self.kept, referee=self.referee)

    def test_a_japanese_sentence_is_not_taken_for_its_english_translation(self):
        for english, japanese, expect in (
                ("We went to the Kino駅.", "昨日駅を行きました。", ["昨日駅に行きました", "きのうえきにいきました"]),
                ("I'm going to eat water.", "駅を食べます", ["駅へ行きます", "えきへいきます"]),
                ("I was going to go to the other day.", "明日違う昨日行きました", ["昨日行きました", "きのういきました"])):
            with self.subTest(english=english):
                self.assertEqual(self.pick(english, japanese, expect, japanese), japanese)
                self.assertEqual(self.kept, [japanese])

    def test_an_english_sentence_is_not_taken_for_its_japanese_translation(self):
        said = "I am going to the station."
        self.assertEqual(self.pick(said, "駅に行きます", ["水をください"], said), said)
        self.assertEqual(self.kept, [said, "駅に行きます"])

    def test_both_languages_in_one_line_stay_as_they_were_said(self):
        said = "So I say 水が飲みます。 Is that right?"
        self.assertEqual(self.pick(said, "水が飲みます", ["水を飲みます", "みずをのみます"], "水が飲みます"), said)
        self.referee.assert_not_called()

    def test_a_referee_that_heard_nothing_settles_nothing(self):
        self.assertEqual(self.pick("I'm going to eat water.", "駅を食べます", ["駅へ行きます"], ""), "I'm going to eat water.")

    def test_a_slip_in_a_sentence_is_for_the_tutor_to_see(self):
        for wanted, reading, heard in (("私は本を読みます", "わたしはほんをよみます", "私が本に読みます"), ("昨日駅に行きました", "きのうえきにいきました", "昨日駅に行きます"),
                                       ("ご飯を食べました", "ごはんをたべました", "ご飯を食べるました")):
            with self.subTest(heard=heard):
                item = saying(wanted, reading)
                self.assertEqual(answers.judge(heard, item)[0], answers.RIGHT)
                self.assertTrue(answers.slipped(heard, item))
                self.assertIsNone(answers.settled(heard, item))
                self.assertEqual(answers.settled(wanted, item), answers.RIGHT)
                self.assertEqual(answers.settled(f"えっと、{reading}", item), answers.RIGHT)

    def test_a_longer_ending_is_not_the_line_that_was_asked_for(self):
        for wanted, reading, heard in (("水を飲みます", "みずをのみます", "水を飲みません"), ("水を飲みます", "みずをのみます", "水を飲みますか"),
                                       ("飲みます", "のみます", "飲みません"), ("飲みます", "のみます", "飲みました"), ("食べます", "たべます", "食べませんでした")):
            with self.subTest(heard=heard):
                item = saying(wanted, reading)
                self.assertIsNone(answers.settled(heard, item))
                for right in (wanted, f"{wanted}ね", f"{wanted}よ", f"{wanted}。{wanted}。"):
                    self.assertEqual(answers.settled(right, item), answers.RIGHT, right)

    def test_a_sentence_that_starts_like_a_filler_is_right(self):
        item = saying("あの人は先生です", "あのひとはせんせいです")
        for heard in ("あの人は先生です", "あの、あの人は先生です", "えっと、あの人は先生です。"):
            self.assertEqual(answers.settled(heard, item), answers.RIGHT, heard)

    def test_a_sentence_is_never_read_again_by_one_that_was_told_the_answer(self):
        told = mock.Mock(return_value=("駅へ行きます", None))
        for english, referee in (("I am going to the station.", lambda: "駅へ行くです"), ("Eki.", None)):
            with self.subTest(english=english):
                found = japanesefirst.pick(english, [lambda: ("駅へ行くです", None)], ["駅へ行きます", "えきへいきます"], biased=told, meaning="", referee=referee)
                self.assertEqual(found, "駅へ行くです")
        told.assert_not_called()

    def test_a_word_alone_is_never_called_a_slip(self):
        self.assertFalse(answers.slipped("ねこ", saying("猫", "ねこ")))
        self.assertFalse(answers.slipped("みっちゅ", saying("三つ", "みっつ")))
        self.assertFalse(answers.slipped("weather", {"kind": answers.MEAN, "line": "天気", "accept": ["weather"]}))


class OrderCase(Case):
    """Which speech to text is asked while a question is open."""

    def ask(self, backends, default=(), says=None, **headers):
        def post(b, data, filename, language="", words=(), prompt=""):
            self.asks.append((b["name"], language, tuple(words)))
            found = (says or {}).get(b["name"], "これ")
            if isinstance(found, Exception):
                raise found
            return found, language or "en", "m"

        self.asks = []
        with mock.patch.object(stt, "configured", side_effect=lambda values=None, caller="": list(backends if caller == "phone" else default or backends)), \
                mock.patch.object(stt, "healthy", return_value=True), mock.patch.object(stt, "_post", post):
            return self.client.post("/v1/stt", headers={**HEADERS, "X-Stt-For": "phone", **headers}, content=b"RIFF0000WAVE")

    def names(self):
        return list(dict.fromkeys(name for name, _, _ in self.asks))

    def test_whisper_comes_before_elevenlabs_whatever_the_order_says(self):
        self.asked(THIS, answers.SAY)
        down = httpx.ConnectError("off")
        self.assertEqual(self.ask([ELEVEN, OWN], [OWN, GROQ]).json()["backend"], "local")
        self.assertEqual(self.names(), ["local"])
        self.assertEqual(self.ask([ELEVEN, OWN], [OWN, GROQ], {"local": down}).json()["backend"], "cloud")
        self.assertEqual(self.ask([ELEVEN, OWN], [OWN, GROQ], {"local": down, "cloud": down}).json()["backend"], "eleven")

    def test_outside_practice_the_phone_keeps_its_own_order(self):
        self.assertEqual(self.ask([ELEVEN, OWN], [OWN, GROQ]).json()["backend"], "eleven")
        self.assertEqual(self.asks, [("eleven", "", ())])

    def test_elevenlabs_is_never_told_the_word_it_should_hear(self):
        self.asked({**THIS, "line": "猫", "reading": "ねこ"}, answers.SAY)
        self.ask([ELEVEN], says={"eleven": "ねっこ"})
        self.assertTrue(self.asks)
        self.assertFalse([words for _, _, words in self.asks if words])

    def test_an_early_clip_is_only_for_his_own_box(self):
        item = self.asked(THIS, answers.SAY)
        early = {"X-Practice": item["id"], "X-Stt-Early": "1"}
        out = self.ask([ELEVEN, OWN], [OWN, GROQ], **early).json()
        self.assertEqual((out["backend"], out["text"], out["settled"], out["quiet_ms"]), ("local", "これ", answers.RIGHT, 0))
        for backends, says in (([ELEVEN], None), ([ELEVEN, OWN], {"local": httpx.ConnectError("off")})):
            out = self.ask(backends, [GROQ], says, **early)
            self.assertEqual((out.status_code, out.json()["early"], out.json()["text"]), (200, False, ""))
            self.assertNotIn("eleven", self.names())
            self.assertNotIn("cloud", self.names())

    def test_an_early_clip_for_a_question_that_is_gone_is_not_heard(self):
        self.asked(THIS, answers.SAY)
        self.assertIs(self.ask([OWN], **{"X-Practice": "gone", "X-Stt-Early": "1"}).json()["early"], False)
        self.assertEqual(self.asks, [])

    def test_a_whole_clip_for_a_question_that_is_gone_answers_the_one_open_now(self):
        self.asked(THIS, answers.SAY)
        self.ask([ELEVEN, OWN], **{"X-Practice": "gone"})
        self.assertEqual(self.names(), ["local"])
        self.assertEqual({language for _, language, _ in self.asks}, {"ja", "en"})

    def test_a_question_he_thought_about_for_long_is_still_heard_in_japanese(self):
        item = self.asked(THIS, answers.SAY)
        session, state = practice._open()
        state["asked_at"] -= practice.OPEN_S * 2
        practice.store.coach_save(session, state["persona"], state)
        self.ask([OWN], **{"X-Practice": item["id"]})
        self.assertEqual({language for _, language, _ in self.asks}, {"ja", "en"})

    def test_an_unsettled_line_waits_and_starts_the_tutor(self):
        item = self.asked(RIGHT_SIDE, answers.MEAN)
        with mock.patch.object(practice, "peek") as peek:
            out = self.ask([OWN], says={"local": "the side with my good hand"}, **{"X-Practice": item["id"]}).json()
        self.assertEqual((out["settled"], out["quiet_ms"]), ("", round(answers.UNSURE_S * 1000)))
        peek.assert_called_once()
        self.assertEqual(peek.call_args.args[:2], (item["id"], "the side with my good hand"))

    def test_a_settled_line_needs_no_tutor_and_an_older_app_gets_what_it_knows(self):
        item = self.asked(RIGHT_SIDE, answers.MEAN)
        with mock.patch.object(practice, "peek") as peek:
            self.ask([OWN], says={"local": "Right."}, **{"X-Practice": item["id"]})
            self.assertEqual(set(self.ask([OWN], says={"local": "Right."}).json()), {"text", "language", "backend"})
        peek.assert_not_called()


class TurnCase(Case):
    def test_the_question_says_which_language_to_listen_for(self):
        for source, kind, tag in ((THIS, answers.SAY, "ja-JP"), (THIS, answers.SAY_AFTER, "ja-JP"), (RIGHT_SIDE, answers.MEAN, "en-US")):
            with self.subTest(kind=kind):
                self.asked(source, kind)
                self.assertEqual(practice.public(practice._open()[1])["hear"], tag)
                self.assertEqual(practice.view()["session"]["item"]["hear"], tag)

    def test_a_spoken_answer_leaves_its_times_in_the_log_and_not_its_words(self):
        item = self.asked(RIGHT_SIDE, answers.MEAN)
        spoken = {"by": "local\nforged", "words_ms": 640, "sent_ms": 700}
        with self.assertLogs(practice.logger, "INFO") as logs:
            self.client.post("/v1/coach/answer", headers=HEADERS, json={"text": "right", "item": item["id"], "source": "phone", "spoken": spoken})
        line = next(one for one in logs.output if "practice answer" in one)
        self.assertRegex(line, r"heard by localforged: words after 640 ms, reply after 7\d\d ms, right$")

    def test_an_answer_without_times_is_taken_as_before(self):
        for spoken in (None, {}, {"words_ms": "soon", "sent_ms": -4}):
            with self.subTest(spoken=spoken):
                item = self.asked(RIGHT_SIDE, answers.MEAN)
                with mock.patch.object(practice.logger, "info") as info:
                    out = self.client.post("/v1/coach/answer", headers=HEADERS, json={"text": "right", "item": item["id"], "spoken": spoken})
                self.assertEqual(out.json()["verdict"], answers.RIGHT)
                self.assertFalse([call for call in info.call_args_list if "practice answer" in str(call)])


class WarmCase(unittest.TestCase):
    def setUp(self):
        stt._warm["at"] = -stt.WARM_EVERY
        self.addCleanup(stt._warm.update, at=-stt.WARM_EVERY)

    def test_only_his_own_box_is_warmed_with_a_moment_of_silence(self):
        with mock.patch.object(stt, "configured", return_value=[GROQ, OWN]), mock.patch.object(stt, "healthy", return_value=True), \
                mock.patch.object(stt.httpx, "post") as post:
            stt._load()
        self.assertEqual([call.args[0] for call in post.call_args_list], ["http://127.0.0.1:1/v1/audio/transcriptions"])
        self.assertEqual(post.call_args.kwargs["files"][0][1][1][:4], b"RIFF")

    def test_it_is_asked_for_once_in_a_while(self):
        with mock.patch.object(stt.threading, "Thread") as thread:
            stt.warm()
            stt.warm()
        thread.assert_called_once()


if __name__ == "__main__":
    unittest.main()

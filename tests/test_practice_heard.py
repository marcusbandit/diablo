import asyncio
import json
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
import numpy as np

from hub import answers, cues, db, duty, japanesefirst, pronunciation, server, stt as hub_stt
from hub.parts.practice import coach, practice, practice_lines
from hub.parts.practice import store as practicestore
from tests.test_practice import HEADERS, ServerCase, said
from voice import ears, livewords, livewords_server, stt

THIS = {"line": "これ", "reading": "これ", "meaning": "this", "level": 0, "accept": ["this"],
        "words": [{"word": "これ", "reading": "これ", "meaning": "this"}]}
RIGHT_SIDE = {"line": "右", "reading": "みぎ", "meaning": "right", "level": 0, "accept": ["right"],
              "words": [{"word": "右", "reading": "みぎ", "meaning": "right"}]}
ESCAPES = ("I don't know.", "Hint, please.", "Skip this one.", "End coach mode.")


class Case(ServerCase):
    def asked(self, source, kind):
        """A session whose open question is this word, asked a moment ago."""
        if self.state is None:
            practice.start("diablo", server.time.time(), self.rng)
        session, state = practice._open()
        item = practice._item(source, kind, source["words"][0]["word"])
        practice._ask(state, item, practice._question(item, state, self.rng), server.time.time(), self.rng)
        practicestore.coach_save(session, state["persona"], state)
        return item

    def judged(self, kind, right=False):
        judge = mock.Mock(ask=said(kind, right))
        patch = mock.patch.object(practice, "_model", return_value=judge)
        patch.start()
        self.addCleanup(patch.stop)
        return judge.ask


class GuessCase(Case):
    def test_a_short_line_is_a_guess_and_never_a_command_or_a_chat_line(self):
        for kind in ("other", "thinking", "explain"):
            self.judged(kind)
            for line in ("Ready.", "Got it?", "Hold it.", "Right.", "Stop it.", "Today.", "Pause it.", "Call it."):
                with self.subTest(line=line, judged=kind):
                    item = self.asked(practice_words_item("水"), answers.MEAN)
                    out = self.chat(line, practice=item["id"], desktop={"players": ["mpv"]})
                    self.assertEqual((out["backend"], out["verdict"]), ("coach", "wrong"))
                    self.assertNotIn("act", out)
        self.brain.assert_not_awaited()
        self.assertEqual(db.messages_since(0), [])

    def test_a_question_about_the_word_is_not_a_guess(self):
        for line in ("Explain that.", "Is that polite?", "Is it formal?", "どういう意味"):
            with self.subTest(line=line):
                self.assertTrue(answers.about(line))
        self.assertFalse(answers.guesswork("どういう意味ですか、もう少し説明してください"))
        self.assertTrue(answers.guesswork("水です"))
        self.judged("explain")
        item = self.asked(practice_words_item("水"), answers.MEAN)
        self.assertNotEqual(self.chat("Explain that.", practice=item["id"]).get("verdict"), "wrong")

    def test_ready_is_asked_again_where_right_is_the_answer(self):
        self.judged("thinking")
        item = self.asked(RIGHT_SIDE, answers.MEAN)
        out = self.chat("Ready.", practice=item["id"])
        self.assertEqual((out["verdict"], out["coach"]["id"]), ("unclear", item["id"]))
        self.assertNotIn(practice_lines.WAIT[0], out["reply"])
        self.brain.assert_not_awaited()

    def test_a_guess_heard_without_the_question_id_is_still_practice(self):
        self.judged("other")
        self.asked(THIS, answers.SAY)
        self.assertEqual(self.chat("Hold it.")["verdict"], "unclear")
        self.brain.assert_not_awaited()

    def test_a_guess_with_a_picture_of_the_screen_stays_practice(self):
        self.judged("other")
        item = self.asked(THIS, answers.SAY)
        with mock.patch.object(server.files, "resolve", return_value=[{"id": 1, "name": "screen.png"}]):
            out = self.chat("Got it.", practice=item["id"])
        self.assertEqual(out["backend"], "coach")
        self.brain.assert_not_awaited()

    def test_the_ways_out_still_work(self):
        self.judged("other")
        for line, verdict in zip(ESCAPES, (answers.GIVE_UP, answers.HINT, answers.TELL, answers.STOP)):
            with self.subTest(line=line):
                item = self.asked(THIS, answers.SAY)
                self.assertEqual(self.chat(line, practice=item["id"])["verdict"], verdict)
        self.assertFalse(coach.coaching())
        self.brain.assert_not_awaited()

    def test_a_request_for_time_waits(self):
        item = self.asked(THIS, answers.SAY)
        for line in ("Give me a second.", "Let me think.", "Hold on."):
            with self.subTest(line=line):
                self.assertEqual(self.chat(line, practice=item["id"])["verdict"], answers.WAIT)

    def test_a_name_or_a_whole_request_leaves_the_question(self):
        item = self.asked(THIS, answers.SAY)
        self.chat("Diablo, stop it", practice=item["id"], persona="diablo")
        self.assertEqual(self.brain.await_count, 1)
        self.chat("Please write me a short poem about the open sea.", practice=item["id"])
        self.assertEqual(self.brain.await_count, 2)

    def test_saying_the_word_again_is_never_its_meaning(self):
        self.judged("answer", right=False)
        item = self.asked(practice_words_item("安い"), answers.MEAN)
        out = self.chat("Yasui, expensive.", practice=item["id"])
        self.assertEqual(out["verdict"], "wrong")
        self.assertEqual(coach.cards()[coach.HEARD]["安い"]["right_count"], 0)
        self.assertEqual(answers.judge("Yasui.", practice_words_item("安い") | {"kind": answers.MEAN})[0], answers.ECHO)
        self.assertFalse(answers.same("expensive", "inexpensive"))
        self.assertTrue(answers.same("inexpensive", "inexpensiv"))

    def test_an_answer_reaching_a_standby_hub_goes_nowhere_else(self):
        with mock.patch.object(duty, "is_standby", return_value=True), \
                mock.patch.dict(duty.now, {"state": "active"}):
            out = self.chat("Hold it.", practice="gone")
        self.assertEqual(out["backend"], "coach")
        self.brain.assert_not_awaited()


def practice_words_item(line):
    return dict(practice.practice_words.BY_LINE[line])


class Desk(unittest.TestCase):
    """voice/stt.py with a fake gvoice, whose English pass gives what a model told English writes, and a
    fake SenseVoice told the speech is Japanese."""

    def heard(self, english, sense, expect, japanese="", logprob=-0.4, meaning="", second="", told="", readings=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        wav, token = Path(tmp.name) / "clip.wav", Path(tmp.name) / "token"
        stt.write_wav(np.zeros(16000, dtype=np.float32), 16000, wav)
        token.write_text("g")
        cfg = {"stt_via": "gvoice", "gvoice_token_path": str(token), "gvoice_base": "http://127.0.0.1:8756"}
        stt._local_served()

        def get(url, params=None, headers=None, timeout=None, **more):
            if "pieces" in params:
                body = {"pieces": [[0.2, 0.7]]}
            else:
                text = japanese if params["lang"] == "ja" else english
                body = {"text": text, "heard": text, "logprob": logprob, "words": []}
            return httpx.Response(200, json=body, request=httpx.Request("GET", url))

        with mock.patch.object(httpx, "get", get), mock.patch.object(stt.livewords, "read_japanese", return_value=None if sense is None else {"text": sense, "second": second, "told": told}):
            return stt.transcribe(str(wav), cfg, False, japanese=True, expect=expect, meaning=meaning, readings=readings)[0]

    def test_japanese_that_english_wrote_as_english_is_heard(self):
        for english, sense in (("Got it?", "これ？"), ("Hold it.", "これ？"), ("Call it.", "これ？")):
            with self.subTest(english=english):
                self.assertEqual(self.heard(english, sense, THIS["accept"] + ["これ"]), sense)
        self.assertEqual(self.heard("Nickel.", "猫。", ["猫", "ねこ"]), "猫。")

    def test_the_other_japanese_reading_serves_without_the_first(self):
        self.assertEqual(self.heard("Call it.", None, ["これ"], japanese="コレ"), "コレ")

    def test_english_that_steers_stays_english(self):
        for line in (*ESCAPES, "Hint.", "Skip.", "Wakaranai, I don't know."):
            with self.subTest(line=line):
                self.assertEqual(self.heard(line, "はい。", ["これ"], japanese="はい"), line)

    def test_another_word_silence_and_noise_are_never_the_answer(self):
        for english, sense, japanese in (("How much?", "How much?", "ハウマッチ"), ("Today.", "Today.", "トゥデイ"),
                                         ("", "", ""), ("", "こ。", "ご視聴ありがとうございました"), ("", None, "こ")):
            with self.subTest(english=english, sense=sense):
                got = self.heard(english, sense, ["猫", "ねこ"], japanese=japanese)
                self.assertNotEqual(answers.said_right(got, ["猫", "ねこ"]), answers.RIGHT)
                self.assertEqual(got, english)

    def test_a_short_order_is_not_taken_as_its_translation(self):
        self.assertEqual(self.heard("Turn lights off.", "電気を消して", ["猫", "ねこ"], japanese="電気を消して"), "Turn lights off.")

    def test_an_answer_in_katakana_with_grammar_stays_japanese(self):
        self.assertEqual(self.heard("Call he this.", "コーヒーです", ["水です"], japanese="コーヒーです"), "コーヒーです")

    def test_the_english_word_is_not_the_japanese_one_translated(self):
        for sense in ("Today.", None):
            with self.subTest(sense=sense):
                self.assertEqual(self.heard("Today?", sense, ["今日", "きょう"], japanese="今日", meaning="today"), "Today?")
        self.assertEqual(self.heard("Today?", "きょうは", ["今日", "きょう"], japanese="今日", meaning="today"), "きょうは")
        self.assertEqual(self.heard("Cat.", "猫。", ["猫", "ねこ"], japanese="猫", meaning="cat"), "猫。")

    def test_a_wrong_japanese_word_stays_wrong(self):
        self.assertEqual(self.heard("In new.", "犬。", ["猫", "ねこ"], japanese="いぬ"), "犬。")

    def test_the_word_one_reader_missed_is_found_by_the_other_and_every_reading_is_kept(self):
        readings = []
        three = ["三つ", "みっつ"]
        self.assertEqual(self.heard("Mitts.", "ミス。", three, second="三つ", readings=readings), "三つ")
        self.assertEqual(readings, ["三つ", "ミス。", "Mitts."])

    def test_a_reading_that_leans_to_the_word_never_turns_another_word_into_it(self):
        three = ["三つ", "みっつ"]
        self.assertEqual(self.heard("Mitts.", "みっちゅ", three, second="みちゅ", told="三つ"), "三つ")
        for sense, second in (("二つ", "ふたつ"), ("むっつ", "六つ"), ("猫。", "ねこ"), ("", "")):
            with self.subTest(sense=sense):
                got = self.heard("Huh?", sense, three, second=second, told="三つ")
                self.assertNotEqual(answers.said_right(got, three), answers.RIGHT)

    def test_a_tone_is_not_read_as_a_word(self):
        self.assertEqual(livewords_server.written("<|ja|>", "こ。"), "")
        silent = mock.Mock(prob=mock.Mock(return_value=0.0))
        clip = livewords_server.Whole(mock.Mock(side_effect=AssertionError("silence is not decoded")), silent)
        clip.hear(np.zeros(16000, dtype=np.float32))
        self.assertEqual(clip.said(), {"text": "", "second": "", "told": ""})


class Service(unittest.TestCase):
    """read_japanese() against diablo-livewords on a socket of its own."""

    def ask(self, japanese, expect=()):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path, loop = str(Path(tmp.name) / "s"), asyncio.new_event_loop()
        streaming = mock.Mock(get_result=mock.Mock(return_value="hold it"), is_ready=mock.Mock(return_value=False))
        server = livewords_server.Server(streaming, japanese=japanese)
        listening = loop.run_until_complete(asyncio.start_unix_server(server.serve, path=path))
        thread = threading.Thread(target=loop.run_forever)
        thread.start()

        def stop():
            loop.call_soon_threadsafe(listening.close)
            loop.call_soon_threadsafe(loop.stop)
            thread.join(5)
            loop.close()

        self.addCleanup(stop)

        def connect():
            link = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            link.connect(path)
            return link

        return livewords.read_japanese(np.zeros(8000, dtype=np.float32), connect=connect, expect=expect)

    def test_the_finished_clip_is_read_once_as_japanese(self):
        voiced = mock.Mock(prob=mock.Mock(return_value=1.0))
        decode = mock.Mock(return_value=("<|ja|>", "これ。"))
        self.assertEqual(self.ask(lambda whole, expect: livewords_server.Whole(decode, voiced, None, expect)), {"text": "これ。", "second": "", "told": ""})
        decode.assert_called_once()

    def test_the_second_reader_goes_over_it_plain_and_leaning_to_the_word(self):
        voiced = mock.Mock(prob=mock.Mock(return_value=1.0))
        second = mock.Mock(side_effect=lambda audio, words=(): "三つ" if words else "みっちゅ")
        found = self.ask(lambda whole, expect: livewords_server.Whole(lambda audio: ("<|ja|>", "ミス。"), voiced, second, expect), ["三つ", "みっつ"])
        self.assertEqual(found, {"text": "ミス。", "second": "みっちゅ", "told": "三つ"})
        self.assertEqual(second.call_args.args[1], ["三つ", "みっつ"])

    def test_a_missing_second_model_leaves_the_first(self):
        with tempfile.TemporaryDirectory() as empty, mock.patch.dict(sys.modules, {"sherpa_onnx": mock.Mock()}):
            self.assertIsNone(livewords_server.load_japanese(empty))

    def test_without_the_model_there_is_no_reading(self):
        self.assertIsNone(self.ask(None))


class HubCase(Case):
    """/v1/stt, which the phone and a desk without gvoice use."""

    def clip(self, english, japanese, biased=None):
        def post(b, data, filename, language="", words=()):
            text = (biased or japanese) if words else japanese if language == "ja" else english
            self.asks.append((language, tuple(words)))
            return text, language or "en", "model"

        self.asks = []
        backend = {"name": "local", "base_url": "http://127.0.0.1:1", "checked": False}
        with mock.patch.object(hub_stt, "configured", return_value=[backend]), \
                mock.patch.object(hub_stt, "_post", post):
            response = self.client.post("/v1/stt", headers=HEADERS, content=b"RIFF0000WAVE")
        return response.json()["text"]

    def test_an_open_speaking_question_is_heard_as_japanese_first(self):
        self.asked(THIS, answers.SAY)
        self.assertEqual(self.clip("Hold it.", "これ"), "これ")
        self.assertCountEqual(self.asks, [("ja", ()), ("en", ())])
        self.assertEqual(self.clip("This.", "これ"), "This.")
        self.assertEqual(self.clip("I don't know.", "アイドンノー"), "I don't know.")
        self.assertEqual(self.clip("How much?", "ハウマッチ", biased="これ"), "How much?")
        self.assertNotIn("これ", str(self.asks))

    def test_a_meaning_question_is_heard_in_english(self):
        self.asked(RIGHT_SIDE, answers.MEAN)
        self.assertEqual(self.clip("Right.", "ライト"), "Right.")
        self.assertEqual(self.asks, [("", ())])
        self.assertEqual(self.clip("Ready.", "レディ"), "Ready.")
        self.assertEqual(self.asks, [("", ())])
        self.clip("I think the last word in there is the polite bit at the end", "レディ")
        self.assertEqual(self.asks, [("", ()), ("ja", ())])

    def test_the_expected_word_goes_to_the_model_as_the_model_takes_it(self):
        openai = {"kind": "openai", "base_url": "https://stt.example.com/v1", "model": "m", "api_key": "k"}
        _, _, fields = hub_stt._request(openai, "clip.wav", "ja", ("これ",))
        self.assertEqual(dict(fields), {"model": "m", "language": "ja", "prompt": "これ"})
        _, _, fields = hub_stt._request(dict(openai, kind="elevenlabs"), "clip.wav", "ja", ("これ",))
        self.assertIn(("language_code", "ja"), fields)
        self.assertIn(("keyterms", "これ"), fields)


class BiasCase(unittest.TestCase):
    def test_a_failed_reading_told_the_word_keeps_the_others(self):
        def post(b, data, filename, language="", words=()):
            if words:
                raise httpx.ReadTimeout("slow")
            return ("Neck.", "en", "m") if language == "en" else ("ねっこ", "ja", "m")

        with mock.patch.object(hub_stt, "_post", post):
            text = hub_stt._heard({"name": "local"}, b"", "a.wav", ("猫", "ねこ"), "cat")[0]
        self.assertEqual(text, "ねっこ")


class CalmCase(Case):
    def assert_calm(self, line, words):
        self.assertIsInstance(line, cues.Line)
        self.assertEqual(str(line), words)
        sent = pronunciation.acted(line, "en", "milim")
        self.assertTrue(sent.startswith("[calm] "), sent)
        self.assertNotIn("!", sent)

    def test_every_line_the_desk_says_or_makes_ahead_is_calm(self):
        speaker = mock.Mock()
        desk = ears.PracticeDesk(mock.Mock(), mock.Mock(get=lambda: {}), speaker, None)
        for persona in ("diablo", "milim"):
            with self.subTest(persona=persona):
                out = practice.start(persona, server.time.time(), self.rng)
                item, lines = out["coach"], json.loads(json.dumps(out["say"]))
                desk.say(lines, item)
                for line, words in zip(speaker.say_stream.call_args.args[0], lines, strict=True):
                    self.assert_calm(line, words)
                desk.prepare(item)
                for line, words in zip(speaker.keep_ready.call_args.args[0], [*item["ahead"], item["filler"]], strict=True):
                    self.assert_calm(line, words)
                desk.fill(item, {})
                self.assert_calm(speaker.say_stream.call_args.args[0][0], item["filler"])
                closing = practice.stop(server.time.time(), self.rng)["say"]
                desk.say(closing, None)
                self.assert_calm(speaker.say_stream.call_args.args[0][0], closing[0])

    def test_a_phone_hears_practice_calm(self):
        heard = []

        def speak(text, *args, **more):
            heard.append(text)
            return b""

        reply = practice.start("diablo", server.time.time(), self.rng)["reply"]
        with mock.patch.object(server.tts, "available", return_value=True), mock.patch.object(server.tts, "speak", speak), \
                mock.patch.object(server.tts, "whole_wav", return_value=b"RIFF"):
            for text in (reply, f"It is four o'clock. {reply}", "It is four o'clock."):
                self.assertEqual(self.client.post("/v1/speech", headers=HEADERS, json={"text": text}).status_code, 200)
        self.assertEqual([str(line) for line in heard], [reply, f"It is four o'clock. {reply}", "It is four o'clock."])
        self.assert_calm(heard[0], reply)
        self.assertEqual(cues.expressive(heard[1]), f"It is four o'clock. [calm] {reply}")
        self.assertEqual(cues.expressive(heard[2]), "It is four o'clock.")
        self.assertNotIn("[calm]", " ".join(line["text"] for line in practicestore.coach_lines(practicestore.coach_session()["id"])))


if __name__ == "__main__":
    unittest.main()

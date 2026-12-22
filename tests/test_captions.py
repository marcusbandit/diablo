"""Read-along captions: word times for each clip, the lines on the reply card as he says them."""

import base64
import io
import json
import os
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

from tests import fakevoice
from voice import captions, presence, tts


def make_wav(seconds, rate=24000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * int(seconds * rate))
    return buf.getvalue()


class TestTimings(unittest.TestCase):
    def test_the_measured_starts_win_when_they_cover_the_words(self):
        times, source = captions.timings("Good evening, sir.", 1.2, measured=[0.1, 0.35, 0.8],
                                         words=[("Good", 0.0, 0.3), ("evening,", 0.3, 0.6), ("sir.", 0.6, 1.0)])
        self.assertEqual(source, "audio")
        self.assertEqual([s for s, _ in times], [0.1, 0.35, 0.8])
        self.assertEqual(times[0][1], 0.35)
        self.assertEqual(times[-1][1], 1.0)

    def test_the_service_timestamps_stand_in_when_the_clip_was_not_measured(self):
        times, source = captions.timings("Good evening, sir.", 1.2, measured=None,
                                         words=[("Good", 0.04, 0.28), ("evening,", 0.28, 0.6), ("sir.", 0.6, 1.0)])
        self.assertEqual(source, "service")
        self.assertEqual([s for s, _ in times], [0.04, 0.28, 0.6])

    def test_service_words_after_the_pronunciation_table_still_line_up(self):
        times, source = captions.timings("It is 25 degrees in Aarhus.", 2.0,
                                         words=[("It", 0.0, 0.1), ("is", 0.1, 0.2), ("twenty", 0.2, 0.5), ("five", 0.5, 0.7),
                                                ("degrees", 0.7, 1.1), ("in", 1.1, 1.2), ("Orhoos.", 1.2, 1.7)])
        self.assertEqual(source, "service")
        starts = [s for s, _ in times]
        self.assertEqual(starts[:2], [0.0, 0.1])
        self.assertEqual(starts[3:5], [0.7, 1.1])
        self.assertTrue(starts[1] < starts[2] < starts[3])
        self.assertTrue(starts[4] < starts[5] < 2.0)

    def test_nothing_timed_spreads_the_words_over_the_clip_by_length(self):
        times, source = captions.timings("a considerably longer word", 3.0)
        self.assertEqual(source, "estimate")
        starts = [s for s, _ in times]
        self.assertEqual(starts, sorted(starts))
        self.assertLess(starts[1] - starts[0], starts[2] - starts[1])
        self.assertLessEqual(times[-1][1], 3.0)

    def test_gaps_in_the_measured_starts_are_filled_in_order(self):
        times, _ = captions.timings("one two three four five", 2.0, measured=[0.1, None, 0.9, 1.2, 1.5])
        starts = [s for s, _ in times]
        self.assertTrue(0.1 < starts[1] < 0.9)
        self.assertEqual(starts, sorted(starts))

    def test_no_text_has_no_times(self):
        self.assertEqual(captions.timings("", 1.0), ([], "none"))


class TestLines(unittest.TestCase):
    def test_a_clip_splits_into_sentences_with_times_from_their_first_word(self):
        text = "Good evening, sir. The kettle is on! Tea?"
        times = [[0.0, 0.3], [0.3, 0.6], [0.6, 1.1], [1.2, 1.3], [1.3, 1.6], [1.6, 1.7], [1.7, 2.0], [2.2, 2.6]]
        got = captions.lines(text, times)
        self.assertEqual([t for t, _, _ in got], ["Good evening, sir.", "The kettle is on!", "Tea?"])
        self.assertEqual([o for _, o, _ in got], [0.0, 1.2, 2.2])
        self.assertEqual(got[1][2][0], [0.0, 0.1])
        self.assertEqual(got[2][2], [[0.0, 0.4]])

    def test_abbreviations_and_lower_case_followers_do_not_end_a_line(self):
        text = "Mr. Smith is here, sir. He says approx. ten minutes. Shall I?"
        times = [[i * 0.2, i * 0.2 + 0.2] for i in range(len(text.split()))]
        got = [t for t, _, _ in captions.lines(text, times)]
        self.assertEqual(got, ["Mr. Smith is here, sir.", "He says approx. ten minutes.", "Shall I?"])

    def test_a_line_with_no_full_stop_is_one_line(self):
        got = captions.lines("on it", [[0.0, 0.2], [0.2, 0.4]])
        self.assertEqual(got, [("on it", 0.0, [[0.0, 0.2], [0.2, 0.4]])])


class TestJapanese(unittest.TestCase):
    """Japanese has no spaces: a sentence was one word to the card and was underlined whole."""

    text = "夏、川で泳ぐと、水が冷たい。なんだか楽しい！"
    words = ["夏、", "川で", "泳ぐと、", "水が", "冷たい。", "なんだか", "楽しい！"]
    starts = [0.0, 0.5, 0.8, 1.4, 1.7, 2.4, 2.8]

    def test_every_word_of_a_sentence_has_its_own_time(self):
        got = captions.timed(self.text, 3.4, self.starts)
        self.assertEqual([word for word, _, _ in got["parts"]], self.words)
        self.assertEqual([start for _, start, _ in got["parts"]], self.starts)
        self.assertEqual([end for _, _, end in got["parts"]][:-1], self.starts[1:])
        self.assertEqual(got["words"], [[0.0, got["parts"][-1][2]]])

    def test_a_clip_nobody_measured_takes_the_times_of_the_service(self):
        service = [("夏", 0.0, 0.3), ("川", 0.5, 0.6), ("で", 0.6, 0.8), ("泳", 0.8, 1.0), ("ぐと", 1.0, 1.2), ("水が", 1.4, 1.7),
                   ("冷たい", 1.7, 2.2), ("なん", 2.4, 2.6), ("だか", 2.6, 2.8), ("楽しい", 2.8, 3.2)]
        got = captions.timed(self.text, 3.4, None, service)
        self.assertEqual((got["source"], [start for _, start, _ in got["parts"]]), ("service", self.starts))

    def test_it_splits_into_sentences_without_spaces(self):
        got = captions.said_lines({"text": self.text, **captions.timed(self.text, 3.4, self.starts)}, 100.0)
        self.assertEqual([line["text"] for line in got], ["夏、川で泳ぐと、水が冷たい。", "なんだか楽しい！"])
        self.assertEqual([line["at"] for line in got], [100.0, 102.4])
        self.assertEqual(got[1]["parts"], ["なんだか", "楽しい！"])
        self.assertEqual(got[1]["words"][1][0], 0.4)
        self.assertTrue(all(len(line["parts"]) == len(line["words"]) for line in got))

    def test_a_mixed_line_marks_each_word_in_both(self):
        text = "Try 川で泳ぐ today, sir."
        got = captions.timed(text, 2.0, [0.0, 0.3, 0.7, 1.1, 1.5])
        self.assertEqual([word for word, _, _ in got["parts"]], ["Try ", "川で", "泳ぐ ", "today, ", "sir."])
        self.assertEqual([start for start, _ in got["words"]], [0.0, 0.3, 1.1, 1.5])
        [line] = captions.said_lines({"text": text, **got}, 0.0)
        self.assertEqual("".join(line["parts"]), text)

    def test_an_english_line_has_no_parts(self):
        got = captions.timed("Good evening, sir.", 1.0, [0.0, 0.3, 0.6])
        self.assertEqual((got["words"], got["source"]), captions.timings("Good evening, sir.", 1.0, [0.0, 0.3, 0.6]))
        self.assertNotIn("parts", got)

    def test_a_cue_keeps_its_place_among_the_parts(self):
        text = "Try 川で泳ぐ today, sir."
        caption = {"text": text, **captions.timed(text, 2.0, [0.0, 0.3, 0.7, 1.1, 1.5]), "cues": [[1, "[calm]"], [2, "[break]"], [4, "</soft>"]]}
        said = captions.said_lines(caption, 0.0)
        captions.place_cues(said, captions._by_part(caption))
        self.assertEqual(said[0]["cues"], [[1, "[calm]"], [3, "[break]"], [5, "</soft>"]])

    def test_what_was_heard_before_a_cut_stops_on_the_word(self):
        with mock.patch.dict(captions._heard, {"lines": [], "over": None}), mock.patch.object(presence, "take_voiced", return_value=None), \
                mock.patch.dict(captions._bound, {"id": None, "lines": 0}):
            captions.heard({"text": self.text, **captions.timed(self.text, 3.4, self.starts)}, 100.0)
            captions.over(101.0)
            self.assertEqual(captions.words_heard(), ["夏、川で泳ぐと、"])


class StateDir(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "presence.json"
        for patcher in (mock.patch.object(presence, "FILE", self.file),
                        mock.patch.object(presence, "STATE_DIR", Path(tmp.name)),
                        mock.patch.dict(presence._voiced, {"id": None, "at": 0.0, "taken": None}),
                        mock.patch.dict(captions._heard, {"lines": [], "over": None}), mock.patch.dict(captions._now),
                        mock.patch.dict(captions._bound, {"id": None, "lines": 0})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def card(self):
        return json.loads(self.file.read_text())["cards"][-1]


class TestReplyCard(StateDir):
    caption = {"text": "Good evening, sir. The kettle is on.",
               "words": [[0.0, 0.3], [0.3, 0.6], [0.6, 1.0], [1.2, 1.3], [1.3, 1.6], [1.6, 1.7], [1.7, 2.0]]}

    def test_a_voiced_reply_card_gets_its_lines_as_they_are_heard(self):
        card = presence.show_reply("Good evening, sir. The kettle is on.", voiced=True)
        self.assertTrue(self.card()["voiced"])
        self.assertNotIn("said", self.card())
        at = time.time() + 0.05
        captions.heard(self.caption, at)
        said = self.card()["said"]
        self.assertEqual(self.card()["id"], card)
        self.assertEqual([line["text"] for line in said], ["Good evening, sir.", "The kettle is on."])
        self.assertAlmostEqual(said[0]["at"], at, places=2)
        self.assertAlmostEqual(said[1]["at"], at + 1.2, places=2)
        self.assertEqual(said[1]["words"][0], [0.0, 0.1])
        card_ends = self.card()["at"] + self.card()["ttl"]
        self.assertGreaterEqual(card_ends, at + 2.0 + captions.AFTER_S - 0.01)

    def test_growing_the_reply_keeps_the_lines_already_said(self):
        card = presence.show_reply("Good evening, sir.", voiced=True)
        captions.heard({"text": "Good evening, sir.", "words": [[0, 0.3], [0.3, 0.6], [0.6, 1.0]]}, time.time())
        presence.show_reply("Good evening, sir. The kettle is on.", card_id=card, voiced=True)
        self.assertEqual(len(self.card()["said"]), 1)
        self.assertEqual(self.card()["lines"], ["Good evening, sir. The kettle is on."])

    def test_a_card_he_has_started_on_is_never_handed_to_the_next_thing_he_says(self):
        card = presence.show_reply("First reply.", voiced=True)
        captions.heard({"text": "First reply.", "words": [[0, 0.3], [0.3, 0.6]]}, time.time())
        presence.show_reply("First reply. And more.", card_id=card, voiced=True)
        captions.finish()
        self.assertIsNone(presence.take_voiced(30))

    def test_a_cut_drops_the_lines_he_never_started(self):
        presence.show_reply("Good evening, sir. The kettle is on.", voiced=True)
        at = time.time()
        captions.heard(self.caption, at)
        captions.finish(now=at + 0.5)
        card = self.card()
        self.assertEqual([line["text"] for line in card["said"]], ["Good evening, sir."])
        self.assertEqual(card["spoken"], "done")
        self.assertAlmostEqual(card["until"], at + 0.5, places=2)

    def test_a_hold_stops_the_card_on_the_word_and_going_on_moves_the_rest(self):
        presence.show_reply("Good evening, sir. The kettle is on.", voiced=True)
        at = time.time()
        captions.heard(self.caption, at)
        captions.held(at + 0.5)
        card = self.card()
        self.assertAlmostEqual(card["until"], at + 0.5, places=2)
        self.assertGreater(card["said"][1]["at"], at + 60)
        self.assertEqual(captions.words_heard(at + 3.0), ["Good evening,"])
        captions.went_on(at + 1.7)
        card = self.card()
        self.assertNotIn("until", card)
        self.assertAlmostEqual(card["said"][0]["at"], at + 1.7, places=2)
        self.assertAlmostEqual(card["said"][1]["at"], at + 2.9, places=2)
        self.assertEqual(captions.words_heard(at + 2.95), ["Good evening, sir.", "The"])
        self.assertGreaterEqual(card["at"] + card["ttl"], at + 1.7 + 2.0 + captions.AFTER_S - 0.01)

    def test_only_the_clip_that_was_held_moves(self):
        presence.show_reply("First one. Good evening, sir. The kettle is on.", voiced=True)
        at = time.time()
        captions.heard({"text": "First one.", "words": [[0, 0.3], [0.3, 0.6]]}, at)
        captions.heard(self.caption, at + 1.0)
        captions.held(at + 1.5)
        captions.went_on(at + 2.0)
        self.assertEqual([round(line["at"] - at, 1) for line in self.card()["said"]], [0.0, 2.0, 3.2])

    def test_a_clip_without_words_leaves_the_lines_before_it_where_they_were(self):
        at = time.time()
        captions.heard(self.caption, at)
        captions.heard(None, at + 3.0)
        captions.held(at + 3.5)
        captions.went_on(at + 5.0)
        self.assertEqual(captions.words_heard(at + 3.0), ["Good evening, sir.", "The kettle is on."])

    def test_a_cut_while_held_leaves_only_what_was_heard_before_it_went_quiet(self):
        presence.show_reply("Good evening, sir. The kettle is on.", voiced=True)
        at = time.time()
        captions.heard(self.caption, at)
        captions.held(at + 0.5)
        captions.over(at + 2.5)
        captions.finish(now=at + 2.5)
        self.assertEqual(captions.words_heard(), ["Good evening,"])
        self.assertEqual([line["text"] for line in self.card()["said"]], ["Good evening, sir."])
        self.assertAlmostEqual(self.card()["until"], at + 0.5, places=2)

    def test_a_reply_nothing_could_say_shows_its_whole_text(self):
        presence.show_reply("Nobody heard this.", voiced=True)
        captions.unheard()
        self.assertFalse(self.card()["voiced"])
        self.assertEqual(self.card()["spoken"], "unspoken")

    def test_speech_with_no_voiced_card_writes_nothing(self):
        captions.heard(self.caption, time.time())
        captions.finish()
        self.assertFalse(self.file.exists())

    def test_something_else_he_says_never_lands_on_the_reply_card(self):
        presence.show_reply("The kettle is on.", voiced=True)
        captions.heard({"text": "Sir, wait for the beep.", "words": [[0, 0.2]] * 5}, time.time())
        self.assertNotIn("said", self.card())
        captions.heard({"text": "The kettle is on.", "words": [[0, 0.2], [0.2, 0.4], [0.4, 0.5], [0.5, 0.8]]}, time.time())
        self.assertEqual(len(self.card()["said"]), 1)

    def test_when_she_takes_over_her_lines_read_along_on_her_own_card(self):
        his = presence.show_reply("Your build passed, sir.", voiced=True, persona="diablo")
        at = time.time()
        captions.heard({"text": "Your build passed, sir.", "words": [[0, 0.2]] * 4}, at)
        hers = presence.show_reply("I already merged it!", card_id=his, voiced=True, persona="milim")
        self.assertNotEqual(hers, his)
        captions.heard({"text": "I already merged it!", "words": [[0, 0.2]] * 4}, at + 1.5)
        cards = {c["id"]: c for c in json.loads(self.file.read_text())["cards"]}
        self.assertEqual([line["text"] for line in cards[his]["said"]], ["Your build passed, sir."])
        self.assertEqual(cards[his]["spoken"], "done")
        self.assertEqual([line["text"] for line in cards[hers]["said"]], ["I already merged it!"])
        captions.finish(now=at + 2.5)
        cards = {c["id"]: c for c in json.loads(self.file.read_text())["cards"]}
        self.assertEqual(cards[hers]["spoken"], "done")

    def test_a_reply_cut_before_its_first_sound_shows_its_text(self):
        presence.show_reply("The kettle is on.", voiced=True)
        captions.unheard("Something else entirely.")
        self.assertTrue(self.card()["voiced"])
        captions.unheard("The kettle is on.")
        self.assertFalse(self.card()["voiced"])

    def test_growing_after_a_cut_keeps_the_mark_stopped(self):
        card = presence.show_reply("Good evening, sir.", voiced=True)
        at = time.time()
        captions.heard({"text": "Good evening, sir.", "words": [[0, 0.3], [0.3, 0.6], [0.6, 1.0]]}, at)
        captions.finish(now=at + 0.4)
        presence.show_reply("Good evening, sir. More.", card_id=card, voiced=True)
        self.assertAlmostEqual(self.card()["until"], at + 0.4, places=2)

    def test_growing_a_card_keeps_it_up_for_the_new_text(self):
        card = presence.show_reply("Short.", ttl=10)
        presence._read()
        cards = json.loads(self.file.read_text())["cards"]
        cards[0]["at"] -= 8
        self.file.write_text(json.dumps({"cards": cards}))
        presence.show_reply("Short. And now a good deal longer.", card_id=card, ttl=10)
        grown = self.card()
        self.assertGreaterEqual(grown["at"] + grown["ttl"], time.time() + 9.5)

    def test_a_stale_voiced_card_is_not_taken(self):
        presence.show_reply("Long ago.", voiced=True)
        presence._voiced["at"] = time.time() - 120
        captions.heard(self.caption, time.time())
        self.assertNotIn("said", self.card())


def sse(*events):
    return [line for event in events for line in (f"event: {event.get('type')}", "data: " + json.dumps(event), "")]


class TestCartesiaStream(unittest.TestCase):
    def test_audio_and_word_times_come_out_of_the_stream(self):
        pcm = b"\x01\x00" * 480
        lines = sse({"type": "chunk", "data": base64.b64encode(pcm[:400]).decode()},
                    {"type": "timestamps", "word_timestamps": {"words": ["Good"], "start": [0.04], "end": [0.28]}},
                    {"type": "chunk", "data": base64.b64encode(pcm[400:]).decode()},
                    {"type": "timestamps", "word_timestamps": {"words": ["evening."], "start": [0.28], "end": [0.6]}},
                    {"type": "done"})
        got, words = tts.cartesia_events(lines)
        self.assertEqual(got, pcm)
        self.assertEqual(words, [("Good", 0.04, 0.28), ("evening.", 0.28, 0.6)])

    def test_a_stream_that_stops_early_fails_so_the_fallback_speaks(self):
        lines = sse({"type": "chunk", "data": base64.b64encode(b"\x00\x00").decode()})
        with self.assertRaises(ValueError):
            tts.cartesia_events(lines)

    def test_an_error_event_fails(self):
        with self.assertRaises(ValueError):
            tts.cartesia_events(sse({"type": "error", "error": "bad voice"}))

    def test_the_line_comes_back_as_a_wav_carrying_its_words(self):
        pcm = b"\x00\x00" * 2400

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def raise_for_status(self):
                pass

            def iter_lines(self):
                return iter(sse({"type": "chunk", "data": base64.b64encode(pcm).decode()},
                                {"type": "timestamps", "word_timestamps": {"words": ["Hi."], "start": [0.0], "end": [0.1]}},
                                {"type": "done"}))

        speaker = tts.Speaker({}, None, spawn=lambda path: None)
        with mock.patch("httpx.stream", return_value=Response()) as stream, \
                mock.patch("voice.hubclient.report_usage"):
            wav = speaker._cloud_wav("Hi.", {"tts_provider": "cartesia", "tts_voice_id": "v"})
        body = stream.call_args.kwargs["json"]
        self.assertTrue(body["add_timestamps"])
        self.assertEqual(body["output_format"]["container"], "raw")
        self.assertEqual(wav.words, [("Hi.", 0.0, 0.1)])
        with wave.open(io.BytesIO(wav)) as handle:
            self.assertEqual(handle.getnframes(), 2400)
            self.assertEqual(handle.getframerate(), tts.CARTESIA_RATE)


class TestDeskOutOfCredits(unittest.TestCase):
    def test_a_402_tells_the_hub_and_the_desk_skips_cartesia_for_a_while(self):
        import httpx

        def refuse(method, url, **kwargs):
            answer = httpx.Response(402, json={"error": "credits"}, request=httpx.Request(method, url))

            class Stream:
                def __enter__(self):
                    return answer

                def __exit__(self, *exc):
                    return False

            return Stream()

        speaker = tts.Speaker({}, None, spawn=lambda path: None)
        self.addCleanup(tts._out.update, {"until": 0.0})
        with mock.patch("httpx.stream", side_effect=refuse) as stream, \
                mock.patch("voice.hubclient.report_usage") as usage:
            with self.assertRaises(httpx.HTTPStatusError):
                speaker._cloud_wav("Hi.", {"tts_provider": "cartesia", "tts_voice_id": "v"})
            self.assertEqual(usage.call_args.kwargs["failure"], "credits")
            self.assertIsNone(speaker._cloud_wav("Hi again.", {"tts_provider": "cartesia", "tts_voice_id": "v"}))
        self.assertEqual(stream.call_count, 1)


class TestDeskJapaneseRuns(unittest.TestCase):
    def test_a_reading_is_set_into_the_line_and_the_word_times_follow_it(self):
        voice = fakevoice.Voice()
        speaker = tts.Speaker({}, None, spawn=lambda path: None)
        with mock.patch.dict(os.environ, {"DIABLO_SAY_AS": "yamabox=ヤマボックス"}), \
                mock.patch.object(tts.pronunciation, "PATH", Path("/nonexistent/pronunciation.toml")), \
                mock.patch("httpx.stream", side_effect=voice.stream), mock.patch("voice.hubclient.report_usage") as usage:
            wav = speaker._cloud_wav("On yamabox now.", {"tts_provider": "cartesia", "tts_voice_id": "v",
                                                         "speech_rate": "1.2"})
        self.assertEqual(sorted((b["language"], b["transcript"], b["speed"]) for b in voice.sent),
                         [("en", "On yamabokkusu now.", 1.2), ("ja", "ヤマボックス", 1.0)])
        self.assertEqual([w for w, _, _ in wav.words], ["On", "yamabokkusu", "now."])
        self.assertEqual([a for _, a, _ in wav.words], sorted(a for _, a, _ in wav.words))
        self.assertEqual(usage.call_args.args[4], len("On yamabokkusu now.") + len("ヤマボックス"))
        with wave.open(io.BytesIO(wav)) as handle:
            self.assertEqual(handle.getframerate(), tts.CARTESIA_RATE)


class TestDeskRefusedLanguage(unittest.TestCase):
    def test_a_language_refused_inside_the_stream_leaves_the_word_in_english(self):
        voice = fakevoice.Voice(error={"ja"})
        speaker = tts.Speaker({}, None, spawn=lambda path: None)
        with mock.patch.dict(os.environ, {"DIABLO_SAY_AS": "yamabox=ヤマボックス"}), \
                mock.patch.object(tts.pronunciation, "PATH", Path("/nonexistent/pronunciation.toml")), \
                mock.patch("httpx.stream", side_effect=voice.stream), \
                mock.patch("voice.hubclient.report_usage") as usage:
            wav = speaker._cloud_wav("On yamabox now.", {"tts_provider": "cartesia", "tts_voice_id": "v"})
        self.assertEqual(sorted(voice.asked()), [("en", "On yamabokkusu now."), ("ja", "ヤマボックス")])
        self.assertEqual(usage.call_args.args[4], len("On yamabokkusu now.") + len("ヤマボックス"))
        with wave.open(io.BytesIO(wav)) as handle:
            self.assertEqual(handle.readframes(handle.getnframes()), fakevoice.said("On yamabokkusu now.", "en")[0])

    def test_a_base_language_failure_still_fails_the_line(self):
        voice = fakevoice.Voice(error={"en"})
        speaker = tts.Speaker({}, None, spawn=lambda path: None)
        with mock.patch.object(tts.pronunciation, "PATH", Path("/nonexistent/pronunciation.toml")), \
                mock.patch("httpx.stream", side_effect=voice.stream), mock.patch("voice.hubclient.report_usage"):
            with self.assertRaises(ValueError):
                speaker._cloud_wav("Lights on.", {"tts_provider": "cartesia", "tts_voice_id": "v"})


class TestFetchCaption(unittest.TestCase):
    def test_a_fetched_line_carries_its_caption(self):
        wav = tts.TimedWav(make_wav(1.0))
        wav.words = [("Hello", 0.05, 0.4), ("sir.", 0.4, 0.9)]
        speaker = tts.Speaker({}, None, spawn=lambda path: None)
        speaker._cloud_wav = lambda text, cfg: wav
        with mock.patch("hub.feelings.tag_soon", return_value=lambda wait: []), \
                mock.patch("voice.mouth.face_for", return_value={"mouth": [], "eyes": [], "starts": None}):
            _, face = speaker.fetch_face("Hello sir.", {})
        self.assertEqual(face["caption"]["text"], "Hello sir.")
        self.assertEqual(face["caption"]["source"], "service")
        self.assertEqual(face["caption"]["words"][0], [0.05, 0.4])

    def test_heard_lines_reach_captions_at_the_playback_clock(self):
        speaker = tts.Speaker({}, None, spawn=lambda path: None)
        with mock.patch.object(captions, "heard") as heard:
            speaker._caption({"mouth": [], "caption": {"text": "Hi.", "words": [[0, 0.2]]}}, 123.0)
            speaker._caption({"mouth": []}, 124.0)
        heard.assert_called_once_with({"text": "Hi.", "words": [[0, 0.2]]}, 123.0)


if __name__ == "__main__":
    unittest.main()

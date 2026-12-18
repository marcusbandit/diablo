"""The desk's voice order: Cartesia, then Kokoro on this box, then Piper, and Cartesia kept out of
the way while it refuses the account."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import personas, speechjoin
from voice import kokoro, tts


class FakeEngine:
    ready = True

    def __init__(self, japanese=True, fail=None):
        self.said = []
        self.japanese = japanese
        self.fail = fail

    def speaks(self, language):
        return self.japanese or not language.startswith("ja")

    def say(self, text, voice, speed=1.0):
        if self.fail:
            raise self.fail
        self.said.append((text, voice))
        words = [(word, i * 0.3, i * 0.3 + 0.25) for i, word in enumerate(text.split())]
        return b"\x00\x01" * int(0.3 * kokoro.RATE * max(1, len(words))), words


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def refused(status):
    request = httpx.Request("POST", "https://api.cartesia.ai/tts/sse")
    return httpx.HTTPStatusError("no", request=request, response=httpx.Response(status, request=request))


def speaker(engine, clock=None):
    out = tts.Speaker({}, SimpleNamespace(), clock=clock or Clock(), spawn=lambda path: None, local=engine)
    out._piper_wav = mock.Mock(return_value=b"PIPER")
    return out


CFG = {"tts_provider": "cartesia", "hub_url": "http://hub.example.com"}


class TestOrder(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(tts.hubclient, "report_usage")
        self.usage = patcher.start()
        self.addCleanup(patcher.stop)
        clips = mock.patch.object(speechjoin, "clips", return_value=None)
        clips.start()
        self.addCleanup(clips.stop)

    def test_cartesia_speaks_when_it_can(self):
        engine = FakeEngine()
        s = speaker(engine)
        s._cloud_wav = mock.Mock(return_value=b"CLOUD")
        self.assertEqual(s._fetch("Good evening, sir.", CFG), b"CLOUD")
        self.assertEqual(engine.said, [])

    def test_kokoro_takes_the_line_when_cartesia_fails(self):
        engine = FakeEngine()
        s = speaker(engine)
        s._cloud_wav = mock.Mock(side_effect=httpx.ConnectError("down"))
        wav = s._fetch("Good evening, sir.", personas.voiced(CFG, personas.DIABLO))
        self.assertTrue(wav.startswith(b"RIFF"))
        self.assertEqual(engine.said, [("Good evening, sir.", "bm_george")])
        self.assertEqual([w for w, _, _ in wav.words], ["Good", "evening,", "sir."])
        self.assertEqual(self.usage.call_args.args[1:5], ("kokoro", kokoro.MODEL, "characters", 18))
        s._piper_wav.assert_not_called()

    def test_milim_speaks_in_her_own_local_voice(self):
        engine = FakeEngine()
        s = speaker(engine)
        s.persona = personas.MILIM
        s._cloud_wav = mock.Mock(return_value=None)
        s._fetch("Lights on!", personas.voiced(CFG, personas.MILIM))
        self.assertEqual(engine.said, [("Lights on.", "af_heart")])

    def test_the_local_voices_are_settings(self):
        engine = FakeEngine()
        s = speaker(engine)
        s._cloud_wav = mock.Mock(return_value=None)
        settings = dict(CFG, **{"kokoro.voice": "bm_fable", "milim.kokoro_voice": "bf_emma"})
        s._fetch("One.", personas.voiced(settings, personas.DIABLO))
        s.persona = personas.MILIM
        s._fetch("Two.", personas.voiced(settings, personas.MILIM))
        self.assertEqual([voice for _, voice in engine.said], ["bm_fable", "bf_emma"])
        self.assertEqual(personas.kokoro_voice({}, personas.MILIM, japanese=True), "jf_alpha")

    def test_piper_is_the_last_resort(self):
        s = speaker(FakeEngine(fail=RuntimeError("cuda gone")))
        s._cloud_wav = mock.Mock(return_value=None)
        self.assertEqual(s._fetch("Hello.", CFG), b"PIPER")

    def test_kokoro_off_goes_straight_to_piper(self):
        engine = FakeEngine()
        s = speaker(engine)
        s._cloud_wav = mock.Mock(return_value=None)
        self.assertEqual(s._fetch("Hello.", dict(CFG, kokoro="off")), b"PIPER")
        self.assertEqual(engine.said, [])

    def test_kana_goes_to_the_japanese_voice(self):
        engine = FakeEngine()
        s = speaker(engine)
        s._cloud_wav = mock.Mock(return_value=None)
        s._fetch("ありがとう", personas.voiced(CFG, personas.DIABLO))
        self.assertEqual(engine.said, [("ありがとう", "jm_kumo")])

    def test_kana_without_a_japanese_reader_is_said_in_english(self):
        engine = FakeEngine(japanese=False)
        s = speaker(engine)
        s._cloud_wav = mock.Mock(return_value=None)
        self.assertTrue(s._fetch("ありがとう", personas.voiced(CFG, personas.DIABLO)))
        self.assertEqual([voice for _, voice in engine.said], ["bm_george"])


class TestCreditsOut(unittest.TestCase):
    def test_while_cartesia_is_out_of_credits_every_line_goes_to_kokoro(self):
        with mock.patch.object(tts.hubclient, "report_usage"), \
                mock.patch.object(speechjoin, "clips", return_value=None), \
                mock.patch.dict(tts._out, {"until": tts.time.monotonic() + 60}):
            engine = FakeEngine()
            s = speaker(engine)
            s._cartesia = mock.Mock()
            s._fetch("One.", CFG)
            s._fetch("Two.", CFG)
            s._cartesia.assert_not_called()
            self.assertEqual([text for text, _ in engine.said], ["One.", "Two."])


class TestClient(unittest.TestCase):
    def test_a_server_that_is_not_there_is_skipped_for_a_while(self):
        clock = Clock()
        client = kokoro.Client("http://127.0.0.1:9", clock=clock)
        with mock.patch("httpx.post", side_effect=httpx.ConnectError("refused")) as post:
            for _ in range(3):
                with self.assertRaises(kokoro.Unavailable):
                    client.say("Hello.", "bm_george")
            self.assertEqual(post.call_count, 1)
            clock.now += kokoro.DOWN_S + 1
            with self.assertRaises(kokoro.Unavailable):
                client.say("Hello.", "bm_george")
            self.assertEqual(post.call_count, 2)

    def test_a_failed_line_costs_that_line_only(self):
        request = httpx.Request("POST", "http://127.0.0.1:9/say")
        with mock.patch("httpx.post", return_value=httpx.Response(400, text="not a kokoro voice", request=request)) as post:
            client = kokoro.Client("http://127.0.0.1:9", clock=Clock())
            for _ in range(2):
                with self.assertRaises(kokoro.Unavailable):
                    client.say("Hello.", "bm_georg")
            self.assertEqual(post.call_count, 2)

    def test_the_words_ride_in_a_header(self):
        request = httpx.Request("POST", "http://127.0.0.1:9/say")
        reply = httpx.Response(200, content=b"\x00\x00", headers={"X-Words": '[["Hi.", 0.1, 0.4]]'}, request=request)
        with mock.patch("httpx.post", return_value=reply):
            self.assertEqual(kokoro.Client("http://127.0.0.1:9").say("Hi.", "bm_george"),
                             (b"\x00\x00", [("Hi.", 0.1, 0.4)]))

    def test_a_dead_server_sends_the_line_to_piper(self):
        with mock.patch.object(tts.hubclient, "report_usage"), \
                mock.patch.object(speechjoin, "clips", return_value=None), \
                mock.patch("httpx.post", side_effect=httpx.ConnectError("refused")):
            s = speaker(kokoro.Client("http://127.0.0.1:9"))
            s._cloud_wav = mock.Mock(return_value=None)
            self.assertEqual(s._fetch("Hello.", CFG), b"PIPER")


class TestWords(unittest.TestCase):
    def test_punctuation_rides_on_the_word_before(self):
        tokens = [SimpleNamespace(text=t, start_ts=a, end_ts=b, whitespace=w) for t, a, b, w in (
            ("Very", 0.0, 0.2, " "), ("good", 0.2, 0.4, ""), (",", 0.4, 0.5, " "), ("sir", 0.5, 0.8, ""),
            (".", 0.8, 0.9, ""))]
        self.assertEqual(kokoro._words(tokens, 1.0), [("Very", 1.0, 1.2), ("good,", 1.2, 1.5), ("sir.", 1.5, 1.9)])

    def test_opening_quotes_and_brackets_ride_on_the_word_after(self):
        tokens = [SimpleNamespace(text=t, start_ts=a, end_ts=a + 0.1, whitespace=w) for t, a, w in (
            ("He", 0.0, " "), ("said", 0.1, " "), ('"', 0.2, ""), ("yes", 0.3, ""), ('"', 0.4, " "),
            ("(", 0.5, ""), ("twice", 0.6, ""), (")", 0.7, " "), ("to", 0.8, " "), ("me", 0.9, ""), (".", 1.0, ""))]
        words = [w for w, _, _ in kokoro._words(tokens, 0.0)]
        self.assertEqual(words, 'He said "yes" (twice) to me.'.split())


class TestKokoroIdle(unittest.TestCase):
    def test_reaper_skips_unloaded_and_inflight_then_exits_when_idle(self):
        from voice import kokoro_server

        clock = Clock()
        eng = SimpleNamespace(ready=False)
        activity = kokoro_server.Activity(engine=eng, idle=300.0, clock=clock)
        exited = []
        self.assertFalse(activity.reap(then=lambda: exited.append(True)))
        activity.enter()
        eng.ready = True
        clock.now += 500.0
        self.assertFalse(activity.reap(then=lambda: exited.append(True)))
        activity.leave()
        self.assertFalse(activity.reap(then=lambda: exited.append(True)))
        clock.now += 300.0
        self.assertTrue(activity.reap(then=lambda: exited.append(True)))
        self.assertEqual(exited, [True])


if __name__ == "__main__":
    unittest.main()

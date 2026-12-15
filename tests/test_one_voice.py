"""A reply is said in one voice from its first piece to its last, against a Fish that really answers over
HTTP and allows only so many requests at once."""

import base64
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from hub import fishaudio, personas, slots, speechjoin, usage
from voice import captions, mouth, phrases, spoken, tts
from voice import state as vstate

HERS = "her-voice"
CFG = {"tts.order": "fish,cartesia,kokoro,piper", "tts_provider": "cartesia", "tts_voice_id": "c", "tts_api_key": "k",
       "fish.api_key": "fish-test-key", "milim.fish_voice_id": HERS, "fish.voice_id": "his-voice", "voice.cues": "off",
       "piper_dir": "/nonexistent"}
COACH = ["Yes, that is it.", "天気 is the weather.", "すごい。", "Now listen again.", "駅はどこですか。", "What is he asking for?",
         "Take your time.", "もう一回。"]


class FishServer:
    """Fish Audio's streaming endpoint with a limit of requests at once. answer, when set, gives
    (status, headers) for the nth request of a text, or None to say it."""

    def __init__(self, limit=5, takes_s=0.06):
        self.limit, self.takes_s, self.answer = limit, takes_s, None
        self.lock = threading.Lock()
        self.running = self.most = 0
        self.asked, self.said, self.refused = [], [], []
        fish = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def reply(self, status, body, headers=()):
                self.send_response(status)
                for name, value in headers:
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                text = body["text"]
                with fish.lock:
                    nth = fish.asked.count(text)
                    fish.asked.append(text)
                    fish.running += 1
                    fish.most = max(fish.most, fish.running)
                    full = fish.running > fish.limit
                try:
                    told = fish.answer(text, nth) if fish.answer else None
                    if full and told is None:
                        told = (429, ())
                    if told is None:
                        time.sleep(fish.takes_s)
                finally:
                    with fish.lock:
                        fish.running -= 1
                        (fish.said if told is None else fish.refused).append((text, body.get("reference_id")))
                if told is not None:
                    status, headers = told
                    return self.reply(status, json.dumps({"status": status, "message": "Too many requests"}).encode(), headers)
                event = {"audio_base64": base64.b64encode(b"\x01\x00" * 480).decode(), "chunk_seq": 0,
                         "chunk_audio_offset_sec": 0.0, "alignment": {"segments": [{"text": text, "start": 0, "end": 0.02}]}}
                self.reply(200, f"data: {json.dumps(event)}\n\n".encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Case(unittest.TestCase):
    def setUp(self):
        self.fish = FishServer()
        self.addCleanup(self.fish.close)
        client = httpx.Client(timeout=10)
        self.addCleanup(client.close)
        self.speaker = tts.Speaker({}, mock.Mock(), spawn=lambda path: None, gap=lambda: 0.0)
        self.speaker.persona = personas.MILIM
        self.played = []
        self.cartesia = mock.Mock(side_effect=self.no_credit)
        for patch in (mock.patch.object(fishaudio, "BASE", self.fish.url),
                      mock.patch.object(fishaudio, "_client", return_value=client),
                      mock.patch.object(fishaudio, "BUSY_S", 1.5), mock.patch.object(fishaudio, "FAULT_S", 0.4),
                      mock.patch.object(tts.hubclient, "report_usage"),
                      mock.patch.object(tts.httpx, "stream", self.cartesia),
                      mock.patch.object(speechjoin, "clips", return_value=None),
                      mock.patch.object(self.speaker, "_kokoro_wav", side_effect=self.kokoro),
                      mock.patch.object(self.speaker, "_speak", side_effect=self.play),
                      mock.patch.object(self.speaker, "prime"),
                      mock.patch.object(tts.feelings, "tag_soon", return_value=lambda wait: None),
                      mock.patch.object(tts.feelings, "timed", return_value=[]),
                      mock.patch.object(mouth, "face_for", return_value={}),
                      mock.patch.object(captions, "unheard"),
                      mock.patch.object(vstate, "is_deaf", return_value=False)):
            patch.start()
            self.addCleanup(patch.stop)

    def no_credit(self, method, url, **kwargs):
        answer = httpx.Response(402, json={"error": "credits"}, request=httpx.Request(method, url))
        stream = mock.MagicMock()
        stream.__enter__.return_value = answer
        stream.__exit__.return_value = False
        return stream

    def kokoro(self, text, cfg):
        return tts.TimedWav(b"RIFF").by("kokoro", "kokoro", text)

    def play(self, wavs, *rest, **more):
        for wav, face in wavs:
            self.played.append((face["caption"]["text"], wav.engine))
        return "done", 0.0, 0.0

    def say(self, lines=COACH):
        self.played.clear()
        self.speaker.say_stream(lines, CFG)
        return self.played

    def all_fish(self, lines=COACH):
        return [(line, "fish") for line in lines]


class TestBurst(Case):
    def test_a_coach_question_over_its_prepared_lines_stays_in_her_voice(self):
        self.speaker.keep_ready([f"Prepared line {n}." for n in range(9)] + COACH[4:], CFG)
        self.assertEqual(self.say(), self.all_fish())
        self.assertEqual(self.fish.refused, [])
        self.assertLessEqual(self.fish.most, fishaudio.PLACES.size)
        self.assertEqual({voice for _, voice in self.fish.said}, {HERS})
        self.assertEqual(self.fish.asked.count(COACH[4]), 1)

    def test_a_limit_taken_by_another_box_is_waited_out_in_the_same_voice(self):
        self.fish.limit = 1
        self.speaker.keep_ready([f"Prepared line {n}." for n in range(6)], CFG)
        self.assertEqual(self.say(), self.all_fish())
        self.assertTrue(self.fish.refused)
        self.cartesia.assert_not_called()

    def test_both_personas_keep_their_own_voice(self):
        self.fish.limit = 1
        for who, voice in ((personas.DIABLO, "his-voice"), (personas.MILIM, HERS)):
            self.fish.said.clear()
            self.speaker.persona = who
            self.assertEqual(self.say(), self.all_fish())
            self.assertEqual({said for _, said in self.fish.said}, {voice})

    def test_a_short_fault_is_tried_again(self):
        for status in (500, 503):
            with self.subTest(status):
                self.fish.asked.clear()
                self.fish.answer = lambda text, nth: (status, ()) if nth == 0 and text in COACH[2:4] else None
                self.assertEqual(self.say(), self.all_fish())

    def test_retry_after_is_kept_by_every_line(self):
        self.fish.answer = lambda text, nth: (429, [("Retry-After", "0.5")]) if text == COACH[0] and nth == 0 else None
        starts = []
        real = fishaudio.say
        with mock.patch.object(fishaudio, "say", side_effect=lambda *a, **k: starts.append(time.monotonic()) or real(*a, **k)):
            self.say(COACH[:1])
        self.assertEqual(self.played, self.all_fish(COACH[:1]))
        self.assertGreaterEqual(starts[1] - starts[0], 0.5)

    def test_a_wait_longer_than_the_line_can_take_is_not_waited_for(self):
        error = fishaudio.Error("full", 429, retry_after=30)
        self.assertIsNone(fishaudio.retry_in(error, 1, 0.0))
        self.assertGreater(fishaudio.retry_in(fishaudio.Error("full", 429, retry_after=0.0), 1, 0.0), 0.1)
        self.assertIsNone(fishaudio.retry_in(fishaudio.Error("refused", 400), 1, 0.0))
        self.assertIsNone(fishaudio.retry_in(fishaudio.Error("no credit", 402, credits=True), 1, 0.0))
        self.assertIsNone(fishaudio.retry_in(httpx.ReadTimeout("silent"), 1, 0.0))
        self.assertLess(fishaudio.retry_in(httpx.ReadError("cut"), 1, 0.0), 0.5)


class TestOutage(Case):
    def test_an_outage_from_the_start_is_one_fallback_voice(self):
        for status in (429, 503):
            with self.subTest(status):
                tts._fish_out["until"] = 0.0
                self.fish.answer = lambda text, nth: (status, ())
                self.assertEqual(self.say(), [(line, "kokoro") for line in COACH])
                self.assertEqual(set(self.fish.refused), {(COACH[0], HERS)})
                self.fish.refused.clear()

    def test_an_outage_in_the_middle_never_goes_back(self):
        self.fish.answer = lambda text, nth: (503, ()) if text == COACH[3] else None
        self.assertEqual(self.say(), self.all_fish(COACH[:3]) + [(line, "kokoro") for line in COACH[3:]])

    def test_the_next_part_of_the_answer_stays_out_of_the_failed_voice(self):
        self.fish.answer = lambda text, nth: (503, ())
        self.say(COACH[:1])
        self.fish.answer = None
        self.assertEqual(self.say(COACH[1:3]), [(line, "kokoro") for line in COACH[1:3]])
        tts._fish_out["until"] = 0.0
        self.assertEqual(self.say(COACH[1:3]), self.all_fish(COACH[1:3]))

    def test_a_line_refused_for_itself_takes_the_rest_of_the_reply_along(self):
        self.fish.answer = lambda text, nth: (400, ()) if text == COACH[1] else None
        self.assertEqual([voice for _, voice in self.say(COACH[:4])], ["fish", "kokoro", "kokoro", "kokoro"])
        self.assertFalse(tts.skipped("fish"))

    def test_a_clip_made_ahead_in_fish_is_not_put_in_a_fallback_reply(self):
        self.speaker.keep_ready(COACH[1:2], CFG)
        for made in self.speaker._ready.values():
            made["done"].wait(5)
        self.fish.answer = lambda text, nth: (503, ())
        self.assertEqual(self.say(COACH[:3]), [(line, "kokoro") for line in COACH[:3]])

    def test_a_line_is_not_made_ahead_in_another_voice(self):
        self.fish.answer = lambda text, nth: (503, ())
        self.speaker.keep_ready(COACH[:2], CFG)
        for made in self.speaker._ready.values():
            self.assertTrue(made["done"].wait(5))
            self.assertIsNone(made["face"])
        self.cartesia.assert_not_called()
        self.assertFalse(tts.skipped("fish"))
        self.fish.answer = None
        self.assertEqual(self.say(COACH[:2]), self.all_fish(COACH[:2]))

    def test_what_another_voice_said_is_never_kept_as_the_chosen_one(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(spoken, "root", return_value=Path(folder)), \
                mock.patch.object(spoken, "_ffmpeg", return_value=b"x" * 300), \
                mock.patch.object(self.speaker, "_cartesia",
                                  side_effect=lambda text, cfg: tts.TimedWav(b"RIFF").by("cartesia", "sonic", text)):
            for status, kept in (((503, ()), False), (None, True)):
                tts._fish_out["until"] = 0.0
                self.fish.answer = lambda text, nth: status
                wav = self.speaker._fetch("Good evening.", self.speaker.voiced(CFG))
                self.assertEqual(wav.standin, not kept)
                self.assertTrue(spoken.keep("Good evening.", personas.MILIM, wav))
                self.assertEqual(spoken.has("Good evening.", personas.MILIM), kept)

    def test_cartesia_without_credit_is_asked_once_and_logged_once(self):
        self.fish.answer = lambda text, nth: (503, ())
        mixed = "Here it is again. まっすぐです. How should you walk?"
        with self.assertLogs("diablo", "WARNING") as logs:
            self.say([mixed, *COACH])
            tts._fish_out["until"] = 0.0
            self.say()
        self.assertEqual({voice for _, voice in self.played}, {"kokoro"})
        self.assertLessEqual(self.cartesia.call_count, 2)
        self.assertEqual(len([line for line in logs.output if "out of credit" in line]), 1)
        self.assertNotIn("Traceback", "\n".join(logs.output))
        self.assertGreater(tts._out["until"] - time.monotonic(), 3600)
        self.assertGreater(usage.OUT_SKIPS["cartesia"], 3600)


    def test_no_voice_in_the_order_still_leaves_piper(self):
        piper = tts.TimedWav(b"RIFF").by("piper", "", "")
        with mock.patch.object(self.speaker, "_piper_wav", return_value=piper):
            self.speaker.say_stream(COACH[:2], {"tts.order": "fish", "tts_provider": "none"})
        self.assertEqual([voice for _, voice in self.played], ["piper"] * 2)

    def test_a_fallback_that_dies_too_gives_the_reply_back_to_fish(self):
        self.fish.answer = lambda text, nth: (400, ()) if text == COACH[0] else None
        with mock.patch.object(self.speaker, "_kokoro_wav", side_effect=[self.kokoro(COACH[0], CFG), None]):
            self.assertEqual([voice for _, voice in self.say(COACH[:3])], ["kokoro", "fish", "fish"])

    def test_a_prepared_first_line_does_not_double_the_wait(self):
        self.fish.answer = lambda text, nth: (429, ())
        self.speaker.keep_ready(COACH[:1], CFG)
        time.sleep(0.8)
        began = time.monotonic()
        self.assertEqual(self.say(COACH[:2]), [(line, "kokoro") for line in COACH[:2]])
        self.assertLess(time.monotonic() - began, 1.5)

    def test_a_reading_with_a_line_to_make_leaves_the_kept_ones_while_fish_is_out(self):
        kept = lambda line, persona: tts.TimedWav(b"kept") if line == COACH[0] else None
        with mock.patch.object(self.speaker, "_kept", side_effect=kept):
            for reading, out, voices in (("part", True, ["kokoro"] * 2), ("part", False, [None, "fish"])):
                tts._fish_out["until"] = time.monotonic() + 60 if out else 0.0
                self.speaker.reading = reading
                self.assertEqual([voice for _, voice in self.say(COACH[:2])], voices)


class TestVoiceOfAReply(Case):
    def test_a_voice_picked_in_its_own_turn_says_the_rest_of_the_reply(self):
        def lines():
            yield COACH[0]
            self.speaker.use_voice({"persona": personas.MILIM, "id": "mood", "once": True})
            yield from COACH[1:3]

        self.say(lines())
        self.assertEqual([voice for _, voice in self.fish.said], [HERS, "mood", "mood"])

    def test_a_newer_turn_leaves_the_voice_of_a_reply_being_said_alone(self):
        self.speaker.use_voice({"persona": personas.MILIM, "id": "mood"})

        def lines():
            yield COACH[0]
            self.speaker.settle()
            yield COACH[1]
            self.speaker.use_voice({"persona": personas.MILIM, "id": "other"})
            yield COACH[2]

        self.say(lines())
        self.assertEqual([voice for _, voice in self.fish.said], ["mood"] * 3)
        self.say(COACH[:1])
        self.assertEqual(self.fish.said[-1][1], "other")

    def test_a_line_made_ahead_in_an_older_voice_is_made_again(self):
        self.speaker.keep_ready(COACH[:1], CFG)
        for made in self.speaker._ready.values():
            made["done"].wait(5)
        self.speaker.use_voice({"persona": personas.MILIM, "id": "mood"})
        self.say(COACH[:2])
        self.assertEqual([voice for _, voice in self.fish.said], [HERS, "mood", "mood"])


class TestSlots(unittest.TestCase):
    def setUp(self):
        self.places = slots.Slots(3)
        self.free = threading.Event()
        self.order = []

    def hold(self, name, turn):
        started = threading.Event()

        def run():
            try:
                with self.places.place(turn):
                    self.order.append(name)
                    started.set()
                    self.free.wait(5)
            except slots.Dropped:
                self.order.append(f"{name} dropped")
                started.set()

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.free.set)
        return started

    def test_lines_made_ahead_leave_a_place_for_the_one_spoken_now(self):
        ahead = [slots.Turn(ahead=True) for _ in range(4)]
        started = [self.hold(f"ahead {n}", turn) for n, turn in enumerate(ahead)]
        self.assertTrue(started[0].wait(2) and started[1].wait(2))
        self.assertFalse(started[2].wait(0.05))
        self.assertTrue(self.hold("spoken", slots.Turn()).wait(2))

    def test_a_line_made_ahead_goes_first_once_it_is_wanted(self):
        ahead = [slots.Turn(ahead=True) for _ in range(4)]
        started = []
        for n, turn in enumerate(ahead):
            started.append(self.hold(f"ahead {n}", turn))
            started[n].wait(0.05)
        self.places.hurry(ahead[3])
        self.assertTrue(started[3].wait(2))
        self.assertFalse(started[2].is_set())

    def test_a_dropped_line_never_asks(self):
        ahead = [slots.Turn(ahead=True) for _ in range(3)]
        for n, turn in enumerate(ahead):
            self.hold(f"ahead {n}", turn).wait(0.05)
        self.places.drop(ahead[2])
        time.sleep(0.05)
        self.assertIn("ahead 2 dropped", self.order)

    def test_nothing_made_ahead_starts_while_a_spoken_line_waits_to_try_again(self):
        spoken = slots.Turn()
        resting = threading.Thread(target=self.places.rest, args=(spoken, 0.3), daemon=True)
        resting.start()
        time.sleep(0.05)
        started = self.hold("ahead", slots.Turn(ahead=True))
        self.assertFalse(started.wait(0.1))
        resting.join(2)
        self.places.settle(spoken)
        self.assertTrue(started.wait(2))

    def test_nothing_made_ahead_starts_beside_a_spoken_line_tried_again(self):
        spoken = slots.Turn()
        resting = threading.Thread(target=self.places.rest, args=(spoken, 0.1), daemon=True)
        resting.start()
        time.sleep(0.02)
        started = self.hold("ahead", slots.Turn(ahead=True))
        resting.join(2)
        self.assertFalse(started.wait(0.1))
        self.assertTrue(self.hold("spoken", spoken).wait(2))
        self.assertFalse(started.wait(0.1))
        self.assertEqual(self.order, ["spoken"])
        self.places.settle(spoken)
        self.assertTrue(started.wait(2))

    def test_a_line_given_up_lets_the_lines_made_ahead_go(self):
        with mock.patch.object(fishaudio, "PLACES", self.places), \
                mock.patch.object(fishaudio, "_by_tier", side_effect=fishaudio.Error("refused", 400)), \
                mock.patch.object(fishaudio, "retry_in", side_effect=[0.01, None]):
            with self.assertRaises(fishaudio.Error):
                fishaudio.speak("Hello.", "key", "voice")
        self.assertTrue(self.hold("ahead", slots.Turn(ahead=True)).wait(2))


class TestBank(unittest.TestCase):
    def test_the_bank_of_acknowledgements_is_made_behind_spoken_lines(self):
        speaker = tts.Speaker({}, None, spawn=lambda path: None)
        seen = []
        stop = threading.Event()
        stop.set()
        with mock.patch.object(phrases, "ensure", side_effect=lambda *a: seen.append(speaker._is_ahead())):
            phrases.watch(lambda: CFG, speaker, mock.Mock(), sleep=lambda s: None, stop=stop)
        self.assertEqual(seen, [True, True])
        self.assertFalse(speaker._is_ahead())


if __name__ == "__main__":
    unittest.main()

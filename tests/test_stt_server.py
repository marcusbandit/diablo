import sys
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice import stt_server


class FakeInfo:
    language = "en"
    duration = 4.5


class FakeSegment:
    def __init__(self, text):
        self.text = text


class FakeModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, **kwargs):
        self.calls.append((audio.read(), kwargs))
        return iter([FakeSegment(" dim the "), FakeSegment("lights ")]), FakeInfo()


def engine(free=20000, idle=600):
    loads = []

    def loader():
        model = FakeModel()
        loads.append(model)
        return model

    made = stt_server.Engine(loader=loader, free=lambda: free, idle=idle, min_free=2500)
    return made, loads


def client(made, token="secret"):
    return TestClient(stt_server.create_app(engine=made, token=token))


AUTH = {"Authorization": "Bearer secret"}


class Said:
    def __init__(self, text, words=(), avg_logprob=-0.3):
        self.text, self.words, self.avg_logprob = text, [SimpleNamespace(word=word, start=start, end=end) for word, start, end in words], avg_logprob


class TestSkipped(unittest.TestCase):
    LONG = Said(" And that means the bird.", [(" And", 2.6, 3.0), (" that", 3.0, 3.3), (" means", 3.3, 3.6), (" the", 3.6, 3.7), (" bird.", 3.7, 4.2)])

    def read(self, first, again, pieces=((1.0, 4.2),), english=0.1):
        calls = []

        class Model:
            def transcribe(self, audio, **kwargs):
                calls.append((len(audio) / stt_server.RATE, kwargs["language"]))
                if len(calls) > 1 and again is None:
                    raise RuntimeError("out of memory")
                return iter([first] if len(calls) == 1 else [again]), None

            def detect_language(self, audio):
                return "", 0.0, [("en", english), ("ja", 1 - english)]

        made = stt_server.Engine(loader=Model, free=lambda: 20000, idle=600, min_free=2500)
        vad = SimpleNamespace(VadOptions=lambda **_: None, get_speech_timestamps=lambda *_: [
            {"start": int(start * stt_server.RATE), "end": int(end * stt_server.RATE)} for start, end in pieces])
        with unittest.mock.patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(vad=vad), "faster_whisper.vad": vad}):
            return made.read(np.zeros(5 * stt_server.RATE, dtype=np.float32), "What is 鳥?")["text"], calls

    def test_an_opening_the_model_left_out_is_read_again_and_put_back(self):
        text, calls = self.read(self.LONG, Said("鳥をください。"))
        self.assertEqual(text, "鳥をください。 And that means the bird.")
        self.assertEqual([language for _, language in calls], ["en", "ja"])
        self.assertAlmostEqual(calls[1][0], 2.0, places=1)

    def test_a_phrase_left_out_in_the_middle_goes_in_its_place(self):
        first = Said(" I see a and it sings.", [(" I", 1.0, 1.2), (" see", 1.2, 1.5), (" a", 1.5, 1.7), (" and", 2.6, 2.8), (" it", 2.8, 3.0), (" sings.", 3.0, 3.5)])
        self.assertEqual(self.read(first, Said("大きい鳥"), ((1.0, 3.5),))[0], "I see a 大きい鳥 and it sings.")

    def test_a_gap_that_holds_a_word_already_there_adds_nothing(self):
        self.assertEqual(self.read(self.LONG, Said("and that"))[0], "And that means the bird.")

    def test_a_reading_the_model_is_not_sure_of_adds_nothing(self):
        self.assertEqual(self.read(self.LONG, Said("鳥をください。", avg_logprob=-1.1))[0], "And that means the bird.")

    def test_a_reading_that_goes_in_circles_adds_nothing(self):
        self.assertEqual(self.read(self.LONG, Said("鳥?鳥?鳥?鳥?鳥?"))[0], "And that means the bird.")

    def test_a_short_word_that_lasts_far_too_long_hides_a_gap(self):
        first = Said(" I see a and it sings.", [(" I", 1.0, 1.2), (" see", 1.2, 1.5), (" a", 1.5, 1.7), (" and", 1.7, 2.9), (" it", 2.9, 3.0), (" sings.", 3.0, 3.5)])
        self.assertEqual(self.read(first, Said("大きい鳥"), ((1.0, 3.5),))[0], "I see a 大きい鳥 and it sings.")

    def test_english_the_model_left_out_comes_back_as_english(self):
        text, calls = self.read(self.LONG, Said("Let me see."), english=0.9)
        self.assertEqual((text, calls[1][1]), ("Let me see. And that means the bird.", "en"))

    def test_the_line_stands_when_the_gap_cannot_be_read(self):
        self.assertEqual(self.read(self.LONG, None)[0], "And that means the bird.")

    def test_what_the_model_says_over_noise_adds_nothing(self):
        self.assertEqual(self.read(self.LONG, Said("ご視聴ありがとうございました"))[0], "And that means the bird.")

    def test_a_word_of_one_letter_is_not_written_twice(self):
        self.assertTrue(stt_server.has("The word 木 is", "木"))

    def test_the_longest_gaps_are_the_ones_read(self):
        self.assertEqual(stt_server.skipped([(0.0, 0.7), (1.0, 1.7), (5.0, 8.0)], []), [(0.0, 0.7), (5.0, 8.0)])

    def test_a_covered_line_is_read_once(self):
        self.assertEqual(len(self.read(self.LONG, Said("鳥"), ((2.5, 4.2),))[1]), 1)

    def test_a_pause_is_no_gap(self):
        self.assertEqual(stt_server.skipped([(0.0, 1.0), (3.0, 4.0)], [(0.0, 1.0), (2.9, 4.0)]), [])


class TestServer(unittest.TestCase):
    def test_transcribes_an_upload(self):
        made, loads = engine()
        response = client(made).post("/v1/audio/transcriptions", headers=AUTH,
                                     files={"file": ("voice.ogg", b"OggS bytes", "audio/ogg")},
                                     data={"model": "large-v3-turbo"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"text": "dim the lights", "language": "en", "duration": 4.5,
                                           "model": stt_server.MODEL})
        self.assertEqual(loads[0].calls[0][0], b"OggS bytes")
        self.assertIsNone(loads[0].calls[0][1]["language"])

    def test_language_field_is_passed_on(self):
        made, loads = engine()
        client(made).post("/v1/audio/transcriptions", headers=AUTH,
                          files={"file": ("a.wav", b"RIFF", "audio/wav")}, data={"language": "da"})
        self.assertEqual(loads[0].calls[0][1]["language"], "da")

    def test_a_reading_takes_bare_samples_and_a_prompt(self):
        made, _ = engine()
        seen = []
        made.read = lambda audio, prompt=None: seen.append((len(audio), prompt)) or {"text": "It is 水"}
        response = client(made).post("/v1/read", headers={**AUTH, "X-Prompt": quote("What is 水?")}, content=b"\x00\x01" * 160 + b"\x00")
        self.assertEqual((response.json(), seen), ({"text": "It is 水"}, [(160, "What is 水?")]))
        self.assertEqual(client(made).post("/v1/read", content=b"").status_code, 401)

    def test_needs_the_token(self):
        made, _ = engine()
        app = client(made)
        self.assertEqual(app.get("/v1/health").status_code, 401)
        self.assertEqual(app.get("/v1/health", headers={"Authorization": "Bearer wrong"}).status_code, 401)
        self.assertEqual(app.post("/v1/audio/transcriptions", files={"file": ("a", b"x")}).status_code, 401)

    def test_no_token_file_refuses_everyone(self):
        made, _ = engine()
        self.assertEqual(client(made, token="").get("/v1/health", headers={"Authorization": "Bearer "}).status_code, 401)

    def test_missing_file_is_a_400(self):
        made, _ = engine()
        response = client(made).post("/v1/audio/transcriptions", headers=AUTH, data={"model": "x"})
        self.assertEqual(response.status_code, 400)

    def test_health_without_loading(self):
        made, loads = engine()
        response = client(made).get("/v1/health", headers=AUTH)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["loaded"], False)
        self.assertEqual(loads, [])

    def test_busy_gpu_is_unhealthy_and_refuses_to_load(self):
        made, loads = engine(free=1000)
        app = client(made)
        self.assertEqual(app.get("/v1/health", headers=AUTH).status_code, 503)
        response = app.post("/v1/audio/transcriptions", headers=AUTH, files={"file": ("a.ogg", b"x")})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(loads, [])

    def test_loaded_model_stays_healthy_when_vram_fills(self):
        made, _ = engine()
        made.transcribe(b"x")
        made.free = lambda: 100
        self.assertTrue(made.status()["ok"])

    def test_failed_load_is_unhealthy_for_a_while(self):
        def broken():
            raise OSError("libcublas.so.12 not found")

        made = stt_server.Engine(loader=broken, free=lambda: 20000)
        app = client(made)
        response = app.post("/v1/audio/transcriptions", headers=AUTH, files={"file": ("a.ogg", b"x")})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(app.get("/v1/health", headers=AUTH).status_code, 503)
        made.load_failed -= stt_server.LOAD_COOLDOWN + 1
        self.assertEqual(app.get("/v1/health", headers=AUTH).status_code, 200)

    def test_non_ascii_token_is_a_401(self):
        made, _ = engine()
        response = client(made).get("/v1/health", headers={"Authorization": "Bearer caf\xe9".encode("latin-1")})
        self.assertEqual(response.status_code, 401)

    def test_oversized_upload_is_refused_before_reading(self):
        made, loads = engine()
        response = client(made).post("/v1/audio/transcriptions",
                                     headers={**AUTH, "Content-Length": str(stt_server.MAX_BYTES + 1)},
                                     content=b"x")
        self.assertEqual(response.status_code, 413)
        self.assertEqual(loads, [])


    def test_chunked_upload_over_the_cap_is_refused(self):
        made, loads = engine()

        def body():
            for _ in range(3):
                yield b"x" * (stt_server.MAX_BYTES // 2)

        response = client(made).post("/v1/audio/transcriptions", headers=AUTH, content=body())
        self.assertEqual(response.status_code, 413)
        self.assertEqual(loads, [])

    def test_free_vram_is_read_at_most_every_few_seconds(self):
        calls = []
        made = stt_server.Engine(loader=FakeModel, free=lambda: calls.append(1) or 20000)
        for _ in range(5):
            made.status()
        self.assertEqual(len(calls), 1)


    def test_a_failed_vram_read_is_no_room(self):
        with unittest.mock.patch.object(stt_server.subprocess, "run", side_effect=OSError("no nvidia-smi")):
            self.assertEqual(stt_server.free_vram_mb(), 0 if stt_server.DEVICE == "cuda" else None)


class TestIdle(unittest.TestCase):
    def test_no_unload_while_a_request_is_in_flight(self):
        made, _ = engine(idle=0)
        made.transcribe(b"x")
        made.enter()
        self.assertFalse(made.reap(now=made.used + 10))
        made.leave()
        self.assertTrue(made.reap(now=made.used + 10))

    def test_reaper_exits_after_unloading(self):
        made, _ = engine(idle=0)
        made.transcribe(b"x")
        exits = []

        def leave(code):
            self.assertTrue(made.lock.locked())
            exits.append(code)
            raise SystemExit

        with self.assertRaises(SystemExit):
            stt_server.reaper(made, every=0, leave=leave)
        self.assertEqual(exits, [0])
        self.assertIsNone(made.model)

    def test_unloads_after_idle_and_reloads(self):
        made, loads = engine(idle=60)
        made.transcribe(b"x")
        self.assertFalse(made.reap(now=made.used + 30))
        self.assertTrue(made.reap(now=made.used + 61))
        self.assertIsNone(made.model)
        made.transcribe(b"y")
        self.assertEqual(len(loads), 2)


if __name__ == "__main__":
    unittest.main()

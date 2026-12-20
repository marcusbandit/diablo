import io
import json
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from voice import mouth


def _wav(seconds, loud_from, loud_to, rate=24000):
    frames = []
    for i in range(int(seconds * rate)):
        t = i / rate
        amp = 0.6 if loud_from <= t < loud_to else 0.0
        frames.append(struct.pack("<h", int(amp * 32767 * math.sin(2 * math.pi * 220 * t))))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(frames))
    return buf.getvalue()


class ShapeTest(unittest.TestCase):
    def test_sounds_map_to_drawn_mouths(self):
        cases = {"m": "rest", "p": "rest", "f": "fv", "v": "fv", "w": "oo", "uː": "oo", "ɹ": "oo",
                 "l": "l", "ð": "l", "i": "ee", "j": "ee", "h": "h", "aɪ": "open", "ə": "open",
                 "oʊ": "open", "s": "mid", "k": "mid", "n": "mid"}
        for phone, want in cases.items():
            self.assertEqual(mouth.shape(phone), want, phone)


class LoudnessTest(unittest.TestCase):
    def test_mouth_opens_only_while_there_is_sound(self):
        track = mouth.by_loudness(_wav(1.0, 0.4, 0.7))
        self.assertEqual(track[0], (0.0, "rest"))
        opened = [at for at, s in track if s == "open"]
        self.assertTrue(opened and abs(opened[0] - 0.4) <= 0.04)
        self.assertEqual(track[-1][1], "rest")
        self.assertTrue(abs(track[-1][0] - 0.7) <= 0.04)

    def test_garbage_gives_no_track(self):
        self.assertEqual(mouth.by_loudness(b"not a wav"), [])


class SecondsTest(unittest.TestCase):
    def test_length_from_the_header(self):
        self.assertAlmostEqual(mouth.seconds(_wav(0.5, 0, 0)), 0.5, places=3)
        self.assertEqual(mouth.seconds(b"junk"), 0.0)


class ClosedTest(unittest.TestCase):
    def test_a_pause_says_when_the_voice_is_gone(self):
        timed = [(0.1, "open"), (0.2, "open"), (0.3, "mid"), (1.0, "ee")]
        self.assertEqual(mouth.closed(timed), [(0.1, "open"), (0.3, "mid"), (0.52, "rest", 0.38), (1.0, "ee"), (1.22, "rest", 1.14)])

    def test_an_m_closes_the_lips_around_a_pause(self):
        timed = [(0.1, "open"), (0.2, "rest"), (1.0, "rest"), (1.1, "open")]
        self.assertEqual(mouth.closed(timed), [(0.1, "open"), (0.2, "rest"), (0.42, "rest", 0.42), (1.0, "rest"), (1.1, "open"), (1.32, "rest", 1.24)])

    def test_no_sounds_no_cues(self):
        self.assertEqual(mouth.closed([]), [])


class TrackFileTest(unittest.TestCase):
    def test_playing_then_stopped(self):
        path = Path(tempfile.mkdtemp()) / "mouth.json"
        with mock.patch.object(mouth, "TRACK_FILE", path), mock.patch.object(mouth.time, "time", return_value=100.0):
            mouth.playing([(0.0, "open")], 1.5, latency=0.06)
            data = json.loads(path.read_text())
            self.assertEqual(data["start"], 100.06)
            self.assertEqual(data["cues"], [[0.0, "open"]])
            mouth.stopped()
            self.assertEqual(json.loads(path.read_text())["cues"], [])

    def test_no_text_falls_back_to_loudness(self):
        wav = _wav(0.5, 0.1, 0.3)
        self.assertEqual(mouth.face_for("", wav)["mouth"], mouth.by_loudness(wav))


class ViterbiTest(unittest.TestCase):
    def _aligner(self):
        a = mouth.Aligner()
        a._blank = 0
        return a

    def test_long_sentences_backtrack_past_int8(self):
        import numpy as np
        ids = [1 + i % 5 for i in range(80)]  # 161 states, past what an int8 index holds
        frames = 400
        logp = np.full((frames, 6), -10.0)
        for f in range(frames):
            k = f * len(ids) // frames
            logp[f, ids[k] if f % 5 else 0] = 0.0
        starts = self._aligner()._viterbi(logp, ids)
        self.assertEqual(len(starts), len(ids))
        self.assertTrue(all(s is not None for s in starts))
        self.assertEqual(starts, sorted(starts))

    def test_no_fitting_path_gives_none(self):
        import numpy as np
        logp = np.zeros((3, 3))
        self.assertIsNone(self._aligner()._viterbi(logp, [1, 1, 1]))


if __name__ == "__main__":
    unittest.main()


class PretrainedTest(unittest.TestCase):
    def test_the_local_cache_is_tried_before_the_network(self):
        calls = []

        class Model:
            @staticmethod
            def from_pretrained(name, **kwargs):
                calls.append(kwargs)
                return "model"

        self.assertEqual(mouth._pretrained(Model), "model")
        self.assertEqual(calls, [{"local_files_only": True}])

    def test_a_missing_cache_falls_back_to_the_hub(self):
        calls = []

        class Model:
            @staticmethod
            def from_pretrained(name, **kwargs):
                calls.append(kwargs)
                if kwargs.get("local_files_only"):
                    raise OSError("not cached")
                return "fetched"

        self.assertEqual(mouth._pretrained(Model), "fetched")
        self.assertEqual(calls, [{"local_files_only": True}, {}])


class WarmTest(unittest.TestCase):
    def test_warm_hands_back_a_thread_to_wait_on(self):
        with mock.patch.object(mouth._aligner, "warm"):
            thread = mouth.warm()
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())


class NoConversionTest(unittest.TestCase):
    def test_loading_turns_off_the_safetensors_lookup(self):
        class Model:
            @staticmethod
            def from_pretrained(name, **kwargs):
                return "model"

        with mock.patch.dict("os.environ", {}, clear=False):
            import os

            os.environ.pop("DISABLE_SAFETENSORS_CONVERSION", None)
            mouth._pretrained(Model)
            self.assertEqual(os.environ.get("DISABLE_SAFETENSORS_CONVERSION"), "1")


class TestReplyNeverWaitsForTheModel(unittest.TestCase):
    def test_a_model_not_ready_is_loaded_aside_and_the_clip_is_not_measured(self):
        aligner = mouth.Aligner()
        with mock.patch.object(aligner, "_load") as load, mock.patch.object(mouth, "warm") as warm:
            self.assertIsNone(aligner.measure("hello sir", b"wav", load=False))
        load.assert_not_called()
        warm.assert_called_once()

    def test_a_model_loading_holds_the_lock_but_a_reply_does_not_wait_for_it(self):
        aligner = mouth.Aligner()
        with aligner._lock, mock.patch.object(mouth, "warm"):
            self.assertIsNone(aligner.measure("hello sir", b"wav", load=False))


class WorkerAlignerTest(unittest.TestCase):
    def test_worker_loop_handles_warm_and_measure_then_exits_on_eof(self):
        import base64

        class FakeAligner:
            def warm(self):
                return True

            def measure(self, text, wav, lang="en", load=True):
                return [(0.1, "open"), (0.3, "rest", 0.2)], [0.1], [0.1]

        req = (json.dumps({"op": "warm"}) + "\n" +
               json.dumps({"op": "measure", "text": "hi", "lang": "en",
                           "wav": base64.b64encode(b"RIFF").decode("ascii")}) + "\n").encode()
        out = io.BytesIO()
        code = mouth._worker_main(idle=0, stdin=io.BytesIO(req), stdout=out, aligner=FakeAligner())
        self.assertEqual(code, 0)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(lines[0], {"ok": True})
        self.assertEqual(lines[1]["result"], [[[0.1, "open"], [0.3, "rest", 0.2]], [0.1], [0.1]])

    def test_worker_aligner_restarts_after_worker_exits_and_never_blocks_on_load_false(self):
        spawns = []

        class FakeProc:
            def __init__(self, alive=True, reply=None):
                self.alive = alive
                self.stdin = io.BytesIO()
                self.stdout = io.BytesIO(reply or b'{"ok": true}\n')
                self.killed = False

            def poll(self):
                return None if self.alive else 0

            def wait(self, timeout=None):
                self.alive = False
                return 0

            def kill(self):
                self.killed = True
                self.alive = False

        def spawn():
            proc = FakeProc(reply=b'{"ok": true}\n{"ok": true, "result": [[[0.0, "open"]], [0.0], [0.0]]}\n')
            spawns.append(proc)
            return proc

        worker = mouth.WorkerAligner(idle=60, spawn=spawn)
        with mock.patch.object(mouth, "warm") as warm_fn:
            self.assertIsNone(worker.measure("hi", b"RIFF", load=False))
            warm_fn.assert_called_once()
        self.assertEqual(worker.measure("hi", b"RIFF", load=True), ([(0.0, "open")], [0.0], [0.0]))
        self.assertEqual(len(spawns), 1)
        # Simulate worker exiting after idle; next load=True spawns a fresh worker.
        spawns[0].alive = False
        self.assertEqual(worker.measure("hi", b"RIFF", load=True), ([(0.0, "open")], [0.0], [0.0]))
        self.assertEqual(len(spawns), 2)
        worker.close()

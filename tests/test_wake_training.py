import contextlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from hub import personas
from voice import dictation, wake


class QuietThreshold(unittest.TestCase):
    def stream(self, peak):
        return np.array([0.0] * 5 + [peak] * 5 + [0.0] * 5, dtype=np.float32)

    def test_never_under_the_floor(self):
        self.assertEqual(wake.quiet_threshold([self.stream(0.2)], 3), wake.THRESHOLD_MIN)
        self.assertEqual(wake.quiet_threshold([], 3), wake.THRESHOLD_MIN)

    def test_goes_just_over_the_loudest_moment(self):
        for peak in (0.98, 0.995, 0.999):
            streams = [self.stream(0.3), self.stream(peak)]
            threshold = wake.quiet_threshold(streams, 3)
            self.assertGreater(threshold, peak)
            self.assertEqual(sum(wake.count_fires(s, threshold, 3) for s in streams), 0)

    def test_a_moment_shorter_than_the_patience_does_not_raise_it(self):
        blip = np.array([0.0, 0.999, 0.999, 0.0, 0.0, 0.0], dtype=np.float32)
        self.assertEqual(wake.quiet_threshold([blip], 3), wake.THRESHOLD_MIN)

    def test_never_over_the_ceiling(self):
        self.assertEqual(wake.quiet_threshold([self.stream(1.0)], 3), wake.THRESHOLD_MAX)


@unittest.skipUnless(importlib.util.find_spec("torch"), "torch is not installed here")
class Pool(unittest.TestCase):
    def test_weights_decide_how_often_a_row_is_drawn(self):
        import torch

        torch.manual_seed(0)
        rows = np.zeros((4, wake.FRAMES, 96), dtype=np.float32) + np.arange(4, dtype=np.float32)[:, None, None]
        drawn = wake._Pool(rows, "cpu", weights=[0, 3, 1, 0]).draw(2000)[:, 0, 0].numpy()
        self.assertEqual(set(drawn), {1.0, 2.0})
        self.assertAlmostEqual(float(np.mean(drawn == 1.0)), 0.75, delta=0.05)


class Build(unittest.TestCase):
    def test_a_take_counts_the_same_however_many_live_wakes_there_are(self):
        second = np.zeros(wake.RATE, dtype=np.float32)
        mine = {"speech": [], "room": [], "noise": [], "ambient": [], "notname": [], "other": [],
                "live-pos": [second] * 6, "live-neg": []}
        with mock.patch.object(wake, "embed", lambda clips: np.zeros((len(clips), wake.FRAMES, 96), np.float32)):
            built = wake._build([second, second], mine, [], np.random.default_rng(0), per_word=10, weights=[1, 2])
        weights = built["weights"]
        self.assertEqual(len(weights), len(built["pos"]))
        self.assertAlmostEqual(weights[:10].sum(), 1.0)
        self.assertAlmostEqual(weights[10:20].sum(), 2.0)
        self.assertAlmostEqual(weights[20:].sum(), 3.0)


class Voices(unittest.TestCase):
    def test_each_near_miss_is_said_once_by_several_voices(self):
        said = []

        class Engine:
            def say(self, text, voice, speed=1.0):
                said.append((text, voice))
                return np.zeros(2400, dtype="<i2").tobytes(), []

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(wake, "DATA", Path(tmp)):
            word = wake.Word("milim", ["Emily", "million"])
            self.assertEqual(wake.synth_voices(lambda s: None, word, Engine()), 2 * wake.VOICES_EACH)
            self.assertEqual(len(set(said)), 2 * wake.VOICES_EACH)
            self.assertEqual(len(list((word.samples / "voices").glob("*.wav"))), 2 * wake.VOICES_EACH)
            self.assertEqual(wake.synth_voices(lambda s: None, word, Engine()), 0)
            word.confusables.append("family")
            self.assertEqual(wake.synth_voices(lambda s: None, word, Engine()), wake.VOICES_EACH)

    def test_a_phrase_taken_off_the_list_is_no_longer_trained_on(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(wake, "DATA", Path(tmp)), \
                mock.patch.object(wake, "SAMPLES", Path(tmp) / "samples"):
            word = wake.Word("milim", ["Emily"])
            for name in ("11", wake._phrase_id("Emily"), wake._phrase_id("gone")):
                wake.write_wav(word.samples / "confusable" / f"{name}.wav", np.zeros(1600, dtype=np.float32))
            self.assertEqual(len(wake.load_samples(word)[2]), 1)

    def test_voices_that_break_never_stop_the_learning(self):
        engine = mock.Mock()
        engine.say.side_effect = OSError("no reader")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(wake, "DATA", Path(tmp)):
            self.assertEqual(wake.synth_voices(lambda s: None, wake.Word("milim", ["Emily"]), engine), 0)

    def test_no_near_miss_is_a_spelling_of_a_name(self):
        for word in wake.WORDS.values():
            for phrase in word.confusables:
                self.assertIsNone(personas.ANY_NAME.search(phrase), phrase)


class Download(unittest.TestCase):
    def test_a_set_that_grew_fetches_only_what_is_missing(self):
        asked = []

        class Response:
            status_code = 206

            def raise_for_status(self):
                pass

            def iter_bytes(self, size):
                yield b"more"

        @contextlib.contextmanager
        def stream(method, url, headers, **_):
            asked.append(headers["Range"])
            yield Response()

        with tempfile.TemporaryDirectory() as tmp:
            acav, validation = Path(tmp) / "acav.bin", Path(tmp) / "validation.npy"
            acav.write_bytes(b"have")
            validation.write_bytes(b"x")
            with mock.patch.object(wake, "DATA", Path(tmp)), mock.patch.object(wake, "ACAV", acav), \
                    mock.patch.object(wake, "VALIDATION", validation), mock.patch("httpx.stream", stream):
                wake.download(lambda s: None)
            self.assertEqual(acav.read_bytes(), b"havemore")
            self.assertTrue(asked[0].startswith("bytes=4-"))

    def test_the_part_already_here_is_enough_when_the_rest_cannot_be_fetched(self):
        import httpx

        with tempfile.TemporaryDirectory() as tmp:
            acav, validation = Path(tmp) / "acav.bin", Path(tmp) / "validation.npy"
            acav.write_bytes(b"have")
            validation.write_bytes(b"x")
            with mock.patch.object(wake, "DATA", Path(tmp)), mock.patch.object(wake, "ACAV", acav), \
                    mock.patch.object(wake, "VALIDATION", validation), \
                    mock.patch("httpx.stream", side_effect=httpx.ConnectError("offline")):
                wake.download(lambda s: None)
                self.assertEqual(acav.read_bytes(), b"have")
                acav.unlink()
                with self.assertRaises(httpx.ConnectError):
                    wake.download(lambda s: None)


class ListenAgain(unittest.TestCase):
    """A dictation that says a name the text missed is found for that name, and left out of it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store, clips = Path(tmp.name) / "store", Path(tmp.name) / "clips"
        store.mkdir()
        clips.mkdir()
        self.clip = "20261201-120000.wav"
        np.save(store / "20261201-120000.wake.npy", np.zeros((100, 96), dtype=np.float16))
        wake.write_wav(clips / self.clip, np.zeros(wake.RATE * 9, dtype=np.float32))
        self.index = {"version": dictation.VERSION, "clips": {self.clip: {
            "text": "please water the plants with", "seconds": 9.0, "voiced": 5.0, "voice": 0.9, "name": False}}}
        self.lengths = []
        for target, name, value in ((dictation, "STORE", store), (dictation, "INDEX", store / "index.json"),
                                    (dictation, "CLIPS", clips), (dictation, "held", lambda name: True)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def listen(self, heard, word="milim"):
        def transcribe(path, cfg, fallback=True):
            self.lengths.append(len(wake.read_wav(path)) / wake.RATE)
            return heard

        def score(windows):
            scores = np.zeros(len(windows))
            scores[40:46] = 0.99
            return scores

        with mock.patch("voice.stt.transcribe_file", transcribe), mock.patch("voice.config.load_config", lambda: {}):
            dictation.double_check(self.index, lambda s: None, word=word, clips=[self.clip], score=score)
        return self.index["clips"][self.clip]

    def held_for(self, word):
        said = None if word == "diablo" else personas.SAID[word]
        return dictation.wake_streams(self.index, names=True, said=said)[2]

    def test_milim_leaves_her_negatives_and_stays_in_his(self):
        self.listen("please water the plants with Milim")
        self.assertEqual(self.held_for("milim"), [])
        self.assertEqual(self.held_for("diablo"), [self.clip])

    def test_diablo_heard_while_listening_for_milim_counts_for_him_too(self):
        self.listen("call Diablo and Milim")
        self.assertEqual(self.held_for("diablo"), [])

    def test_anything_else_stays_a_negative(self):
        self.listen("a million plants")
        self.assertEqual(self.held_for("milim"), [self.clip])

    def test_milim_heard_while_listening_for_him_is_written_down(self):
        self.listen("Milim, water the plants", word="diablo")
        self.assertEqual(self.held_for("milim"), [])

    def test_a_clip_whose_audio_is_gone_is_tried_again(self):
        (dictation.CLIPS / self.clip).unlink()
        model = dictation.STORE / "model.onnx"
        model.write_bytes(b"x")
        windows = np.zeros(85, dtype=np.float32)
        windows[40:46] = 0.99
        session = mock.MagicMock()
        session.run.return_value = [windows]
        runtime = mock.Mock(InferenceSession=mock.Mock(return_value=session))
        with mock.patch.dict("sys.modules", onnxruntime=runtime), \
                mock.patch("voice.config.load_config", lambda: {}):
            dictation.double_check(self.index, lambda s: None, model=model, word="milim")
        self.assertNotIn("listened", self.index["clips"][self.clip])

    def test_a_moment_late_in_a_long_dictation_is_found_where_it_is(self):
        self.assertEqual(dictation.end_s(40), wake.fire_end_s(40))
        late = dictation.PIECE_FRAMES * 2 - (wake.FRAMES - 1)
        self.assertAlmostEqual(dictation.end_s(late), 60 + 0.72, places=2)

    def test_the_piece_runs_on_past_the_name(self):
        self.listen("nothing")
        self.assertAlmostEqual(self.lengths[0], dictation.HEAR_BEFORE_S + dictation.HEAR_AFTER_S, places=1)


if __name__ == "__main__":
    unittest.main()

"""The voice check on a line of any length: the score resemblyzer gives, in memory that does not grow with the line."""

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice import voiceid


def talk(seconds, seed=0):
    """Noise shaped like talk: loud stretches with pauses of every length between them."""
    rng = np.random.default_rng(seed)
    at = np.arange(int(seconds * 16000)) / 16000
    voice = sum(np.sin(2 * np.pi * 130 * k * at) / k for k in range(1, 20)) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * at))
    pauses = np.repeat(rng.random(int(seconds * 2) + 1) > 0.3, 8000)[:len(at)]
    return (0.08 * voice * pauses + 0.002 * rng.standard_normal(len(at))).astype(np.float32)


class TestSameAsTheLibrary:
    def test_the_speech_is_the_same_to_the_sample(self):
        library = pytest.importorskip("resemblyzer")
        for seconds in (0.1, 1.0, 1.61, 7.3, 45.0):
            audio = talk(seconds)
            np.testing.assert_array_equal(voiceid.speech(audio), library.preprocess_wav(audio, source_sr=16000))

    def test_the_print_is_the_same_for_a_short_and_a_long_line(self):
        library = pytest.importorskip("resemblyzer")
        encoder = library.VoiceEncoder("cpu", verbose=False)
        for seconds in (0.5, 1.6, 12.0, 26.0, 61.7, 130.0):
            wav = talk(seconds, seed=3)
            np.testing.assert_allclose(voiceid._utterance(encoder, wav), encoder.embed_utterance(wav), atol=2e-5)


class TestBounded(unittest.TestCase):
    def test_a_long_line_goes_through_the_encoder_a_batch_at_a_time(self):
        batches = []

        class Encoder:
            device = "cpu"

            def compute_partial_slices(self, samples, rate, coverage):
                starts = range(0, samples // 160 - 160, 77)
                return ([slice(s * 160, (s + 160) * 160) for s in starts], [slice(s, s + 160) for s in starts])

            def __call__(self, mels):
                batches.append(mels.shape)
                return Tensor(np.ones((len(mels.rows), 256), dtype=np.float32))

        class Tensor:
            def __init__(self, rows):
                self.rows, self.shape = rows, rows.shape

            def to(self, device):
                return self

            def cpu(self):
                return self

            def numpy(self):
                return self.rows

        class no_grad:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        sizes = []

        def mel(wav):
            sizes.append(len(wav))
            return np.zeros((len(wav) // 160 + 1, 40), dtype=np.float32)

        kit = types.SimpleNamespace(wav_to_mel_spectrogram=mel)
        hparams = types.SimpleNamespace(sampling_rate=16000, mel_window_step=10)
        fakes = {"resemblyzer": types.SimpleNamespace(audio=kit, hparams=hparams), "resemblyzer.audio": kit, "resemblyzer.hparams": hparams,
                 "torch": types.SimpleNamespace(no_grad=no_grad, from_numpy=Tensor)}
        with mock.patch.dict(sys.modules, fakes):
            found = voiceid._utterance(Encoder(), np.zeros(480 * 16000, dtype=np.float32))
        self.assertAlmostEqual(float(np.linalg.norm(found)), 1.0, places=5)
        self.assertGreater(len(batches), 15)
        self.assertTrue(all(shape[0] <= voiceid.BATCH and shape[1:] == (160, 40) for shape in batches))
        self.assertLess(max(sizes), 30 * 16000)


if __name__ == "__main__":
    unittest.main()

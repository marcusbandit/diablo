import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice import chime, ears, ownsound, playback, wake


class TestSpans(unittest.TestCase):
    def setUp(self):
        self.gate = ownsound.OwnSound()

    def test_quiet_until_something_plays(self):
        self.assertFalse(self.gate.busy(at=10.0))

    def test_a_sound_of_unknown_length_holds_the_mic_until_it_is_closed(self):
        token = self.gate.open(at=10.0)
        self.assertTrue(self.gate.busy(at=10.0))
        self.assertTrue(self.gate.busy(at=25.0))
        self.gate.close(token, at=12.0)
        self.assertTrue(self.gate.busy(at=11.0))
        self.assertTrue(self.gate.busy(at=12.0))

    def test_a_block_from_before_the_sound_is_his(self):
        self.gate.open(at=10.0)
        self.assertFalse(self.gate.busy(at=9.9))

    def test_the_tail_is_short_and_then_a_name_counts_again(self):
        token = self.gate.open(at=10.0)
        self.gate.close(token, at=12.0)
        self.assertTrue(self.gate.busy(at=12.0 + ownsound.TAIL_S - 0.01))
        self.assertFalse(self.gate.busy(at=12.0 + ownsound.TAIL_S + 0.01))
        self.assertLess(ownsound.TAIL_S, 0.5)

    def test_a_close_in_the_future_is_when_the_last_sample_leaves_the_speakers(self):
        token = self.gate.open(at=10.0)
        self.gate.close(token, at=10.5)
        self.assertTrue(self.gate.busy(at=10.4))
        self.assertFalse(self.gate.busy(at=11.0))

    def test_a_chime_is_a_span_of_known_length(self):
        self.gate.mark(10.0, 10.7)
        self.assertTrue(self.gate.busy(at=10.3))
        self.assertTrue(self.gate.busy(at=10.8))
        self.assertFalse(self.gate.busy(at=11.2))

    def test_two_sounds_in_a_row_hold_the_gap_between_them(self):
        first = self.gate.open(at=10.0)
        self.gate.close(first, at=11.0)
        second = self.gate.open(at=11.25)
        self.gate.close(second, at=12.0)
        self.assertTrue(self.gate.busy(at=11.1))
        self.assertTrue(self.gate.busy(at=11.2))
        self.assertTrue(self.gate.busy(at=11.5))

    def test_a_sound_nobody_closed_stops_holding_after_a_while(self):
        self.gate.open(at=10.0)
        self.assertTrue(self.gate.busy(at=10.0 + ownsound.MAX_OPEN_S - 1))
        self.assertFalse(self.gate.busy(at=10.0 + ownsound.MAX_OPEN_S + 1))

    def test_a_clip_of_known_length_holds_past_the_limit_for_unknown_ones(self):
        self.gate.open(at=10.0, expected=60.0)
        self.assertTrue(self.gate.busy(at=10.0 + ownsound.MAX_OPEN_S + 5))
        self.assertTrue(self.gate.busy(at=10.0 + 60.0))
        self.assertFalse(self.gate.busy(at=10.0 + 60.0 + ownsound.OPEN_MARGIN_S + 1))

    def test_old_spans_are_dropped(self):
        for i in range(5):
            self.gate.mark(float(i), i + 0.5)
        self.gate.mark(1000.0, 1000.5)
        self.assertEqual(len(self.gate._spans), 1)


class TestSettings(unittest.TestCase):
    def setUp(self):
        self.gate = ownsound.OwnSound()
        self.gate.mark(10.0, 11.0)

    def test_gated_while_he_plays(self):
        self.assertTrue(ownsound.gated({}, 10.5, self.gate))
        self.assertFalse(ownsound.gated({}, 13.0, self.gate))

    def test_the_setting_turns_it_off(self):
        for off in ("0", "off", "false", 0):
            self.assertFalse(ownsound.gated({"ears.own_speech_gate": off}, 10.5, self.gate))

    def test_the_tail_comes_from_the_setting_and_is_bounded(self):
        self.assertTrue(ownsound.gated({"ears.own_speech_tail_s": "1.0"}, 11.8, self.gate))
        self.assertFalse(ownsound.gated({"ears.own_speech_tail_s": "0"}, 11.01, self.gate))
        self.assertEqual(ownsound.tail_of({"ears.own_speech_tail_s": "99"}), 2.0)
        self.assertEqual(ownsound.tail_of({"ears.own_speech_tail_s": "soon"}), ownsound.TAIL_S)


class Detector:
    def __init__(self):
        self.resets = 0

    def reset(self):
        self.resets += 1


class TestMute(unittest.TestCase):
    def test_blocks_are_skipped_while_playing_and_the_detector_is_reset_once_after(self):
        gate = ownsound.OwnSound()
        gate.mark(10.0, 11.0)
        mute, detector = ownsound.Mute(gate), Detector()
        self.assertFalse(mute.skip({}, 9.9, detector))
        self.assertTrue(mute.skip({}, 10.0, detector))
        self.assertTrue(mute.skip({}, 11.2, detector))
        self.assertEqual(detector.resets, 0)
        self.assertFalse(mute.skip({}, 11.5, detector))
        self.assertFalse(mute.skip({}, 11.6, detector))
        self.assertEqual(detector.resets, 1)


class Stream:
    def __init__(self, rate, callback):
        self.rate, self.callback = rate, callback

    def stop(self):
        pass

    def close(self):
        pass


def pull(output, frames, lead=0.03):
    out = np.ones((frames, 1), dtype=np.float32)
    output._callback(out, frames, SimpleNamespace(outputBufferDacTime=50.0 + lead, currentTime=50.0), None)


class TestSources(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        self.gate = ownsound.OwnSound(clock=lambda: self.now[0])
        self.output = playback.Output(opener=lambda rate, cb: Stream(rate, cb), clock=lambda: self.now[0],
                                      wall=lambda: 1000.0 + self.now[0], idle_s=60, own=self.gate)
        self.addCleanup(self.output.close)

    def test_a_clip_holds_the_mic_from_the_moment_it_is_queued_to_its_last_sample(self):
        clip = self.output.play(np.full(1000, 0.5), 1000)
        self.assertTrue(self.gate.busy())
        pull(self.output, 400)
        self.now[0] += 0.4
        pull(self.output, 400)
        self.assertTrue(self.gate.busy())
        self.now[0] += 0.4
        pull(self.output, 400)
        self.assertTrue(clip.finished.is_set())
        self.assertTrue(self.gate.busy(at=clip.ended_at))
        self.assertTrue(self.gate.busy(at=clip.ended_at + ownsound.TAIL_S - 0.01))
        self.assertFalse(self.gate.busy(at=clip.ended_at + ownsound.TAIL_S + 0.01))

    def test_a_cut_clip_stops_holding_when_the_cut_is_heard(self):
        clip = self.output.play(np.full(5000, 0.5), 1000)
        pull(self.output, 400)
        self.output.cut(clip)
        pull(self.output, 400)
        self.assertTrue(clip.finished.is_set())
        self.assertFalse(self.gate.busy(at=clip.ended_at + ownsound.TAIL_S + 0.01))

    def test_a_clip_queued_behind_a_long_one_is_held_for_both(self):
        self.output.play(np.zeros(40000), 1000)
        self.output.play(np.zeros(20000), 1000)
        self.assertTrue(self.gate.busy(at=self.now[0] + 55.0))
        self.assertTrue(self.gate.busy(at=self.now[0] + 59.0))

    def test_closing_the_stream_releases_what_was_queued(self):
        self.output.play(np.zeros(10000), 1000)
        self.output.close()
        self.assertFalse(self.gate.busy(at=self.now[0] + ownsound.TAIL_S + 0.01))

    def test_a_reply_of_two_clips_holds_the_gap_between_them(self):
        first = self.output.play(np.full(100, 0.5), 1000)
        pull(self.output, 400)
        self.now[0] += 0.25
        self.output.play(np.full(100, 0.5), 1000)
        self.assertTrue(self.gate.busy(at=first.ended_at + 0.2))
        self.assertTrue(self.gate.busy())

    def test_a_chime_holds_the_mic_for_its_length_and_the_player_start(self):
        with mock.patch.object(subprocess, "Popen"), mock.patch.object(chime, "path", return_value="x.wav"):
            before = time.monotonic()
            chime.play("listen")
        (_, start, end, _), = ownsound.GATE._spans
        self.assertGreaterEqual(start, before)
        self.assertAlmostEqual(end - start, chime.START_S + chime.seconds("listen"), places=3)
        self.assertTrue(ownsound.GATE.busy(at=start + 0.5))
        self.assertFalse(ownsound.GATE.busy(at=end + 1.0))


class FakeSpeaker:
    def __init__(self, play_s):
        self.play_s = play_s
        self.stopped = threading.Event()

    def fetch_face(self, words, cfg, eyes_wait=None):
        return b"wav", {"mouth": [], "eyes": []}

    def prime(self):
        pass

    def _speak(self, wavs, interruptible, cfg=None, on_heard=None, on_done=None):
        self.stopped.wait(self.play_s)

    def stop_now(self):
        self.stopped.set()
        return True

    def cut_clips(self):
        return False


class FiringDetector:
    threshold = 0.8
    word = "diablo"

    def __init__(self, fire_at):
        self.fire_at, self.fed, self.last = fire_at, 0, 0.0

    def feed(self, chunk):
        self.fed += 1
        self.last = 0.95 if self.fed == self.fire_at else 0.0
        return self.fed == self.fire_at

    def reset(self):
        pass


class Mic:
    def __init__(self):
        self.t = 0.0

    def read(self, timeout=1.0):
        time.sleep(0.003)
        self.t += 0.08
        return self.t, np.zeros(wake.CHUNK, dtype=np.float32)

    def drain(self):
        pass


class Tap:
    def said_name(self, at=None):
        return False


class TestReplyIsNotHeardByItself(unittest.TestCase):
    """The mic's detector fired at 1.000 on a reply with his name in it while the speaker tap
    scored it 0.04 (2026-12-09). While anything plays, the detector is not fed at all."""

    def run_reply(self, gate, play_s, fire_at=1):
        detector = FiringDetector(fire_at)
        speaker = FakeSpeaker(play_s)
        with mock.patch.object(ears, "speaker_ok", return_value=(True, 0.9)), \
                mock.patch.object(ownsound, "GATE", gate):
            cut = ears.speak_until_named(Mic(), speaker, "words", {}, detector, Tap())
        return cut, detector, speaker

    def test_no_block_reaches_the_detector_while_his_voice_plays(self):
        gate = ownsound.OwnSound()
        gate.open(at=0.0)
        cut, detector, speaker = self.run_reply(gate, play_s=0.4)
        self.assertFalse(cut)
        self.assertEqual(detector.fed, 0)
        self.assertFalse(speaker.stopped.is_set())

    def test_without_the_gate_setting_the_old_behaviour_stays(self):
        gate = ownsound.OwnSound()
        gate.open(at=0.0)
        detector = FiringDetector(1)
        speaker = FakeSpeaker(5.0)
        with mock.patch.object(ears, "speaker_ok", return_value=(True, 0.9)), \
                mock.patch.object(ownsound, "GATE", gate):
            cut = ears.speak_until_named(Mic(), speaker, "words", {"ears.own_speech_gate": "0"}, detector, Tap())
        self.assertTrue(cut)

    def test_a_name_after_the_line_and_its_tail_still_cuts_in(self):
        gate = ownsound.OwnSound()
        gate.mark(0.0, 0.5)
        cut, detector, speaker = self.run_reply(gate, play_s=5.0)
        self.assertTrue(cut)
        self.assertEqual(detector.fed, 1)
        self.assertTrue(speaker.stopped.is_set())


if __name__ == "__main__":
    unittest.main()

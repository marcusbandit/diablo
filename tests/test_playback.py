import io
import sys
import threading
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice import ownsound, playback, tts


class Clock:
    def __init__(self):
        self.now = 100.0
        self.lock = threading.Lock()

    def __call__(self):
        with self.lock:
            return self.now

    def sleep(self, seconds):
        with self.lock:
            self.now += seconds


class Stream:
    def __init__(self, rate, callback):
        self.rate, self.callback, self.closed = rate, callback, False

    def stop(self):
        pass

    def close(self):
        self.closed = True


def times(lead, current=50.0):
    return SimpleNamespace(outputBufferDacTime=current + lead, currentTime=current)


def pull(output, frames, lead=0.03):
    out = np.ones((frames, 1), dtype=np.float32)
    output._callback(out, frames, times(lead), None)
    return out[:, 0]


class TestOutputClock(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.streams = []

        def opener(rate, callback):
            self.streams.append(Stream(rate, callback))
            return self.streams[-1]

        self.output = playback.Output(opener=opener, clock=self.clock, wall=lambda: 1000.0 + self.clock(),
                                      idle_s=60)
        self.addCleanup(self.output.close)

    def test_the_first_sample_is_heard_one_device_latency_after_its_buffer_is_filled(self):
        clip = self.output.play(np.full(1000, 0.5), 1000)
        self.assertFalse(clip.started.is_set())
        pull(self.output, 400, lead=0.03)
        self.assertTrue(clip.started.is_set())
        self.assertAlmostEqual(clip.heard_at, 100.03)
        self.assertAlmostEqual(clip.heard_wall, 1100.03)

    def test_the_end_is_when_the_last_sample_is_heard_not_when_it_was_handed_over(self):
        clip = self.output.play(np.full(1000, 0.5), 1000)
        pull(self.output, 400)
        self.clock.sleep(0.4)
        pull(self.output, 400)
        self.clock.sleep(0.4)
        out = pull(self.output, 400, lead=0.03)
        self.assertTrue(clip.finished.is_set())
        self.assertAlmostEqual(clip.ended_at, 100.8 + 0.03 + 0.2)
        self.assertTrue(np.all(out[:200] == 0.5) and np.all(out[200:] == 0))

    def test_a_clip_queued_behind_another_starts_where_the_first_ends_inside_the_buffer(self):
        self.output.play(np.full(100, 0.5), 1000)
        second = self.output.play(np.full(100, 0.25), 1000)
        out = pull(self.output, 400, lead=0.02)
        self.assertAlmostEqual(second.heard_at, 100.0 + 0.02 + 0.1)
        self.assertAlmostEqual(second.ended_at, 100.0 + 0.02 + 0.2)
        self.assertTrue(np.all(out[100:200] == 0.25))

    def test_silence_plays_while_nothing_is_queued(self):
        self.output.prime(1000)
        self.assertTrue(np.all(pull(self.output, 64) == 0))

    def test_a_cut_goes_silent_from_the_next_buffer_and_is_over_when_that_buffer_is_heard(self):
        clip = self.output.play(np.full(5000, 0.5), 1000)
        pull(self.output, 400)
        self.clock.sleep(0.4)
        self.output.cut(clip)
        out = pull(self.output, 400, lead=0.03)
        self.assertTrue(np.all(out == 0))
        self.assertTrue(clip.finished.is_set())
        self.assertAlmostEqual(clip.ended_at, 100.43)

    def held(self, samples=5000, before=400):
        clip = self.output.play(np.full(samples, 0.5), 1000)
        pull(self.output, before)
        self.clock.sleep(before / 1000)
        self.assertTrue(self.output.hold())
        return clip

    def test_a_hold_fades_out_and_keeps_the_place(self):
        clip = self.held()
        out = pull(self.output, 400)
        self.assertTrue(np.all(np.diff(out[:60]) < 0))
        self.assertTrue(np.all(out[60:] == 0))
        self.assertEqual((clip.hushed, clip.pos), (400, 460))
        self.assertAlmostEqual(clip.held_at, 100.4 + 0.03 + 0.06)
        self.clock.sleep(0.4)
        self.assertTrue(np.all(pull(self.output, 400) == 0))
        self.assertFalse(clip.finished.is_set())
        self.assertAlmostEqual(clip.held_at, 100.4 + 0.03 + 0.06)

    def test_it_goes_on_from_where_it_is_told_and_the_clock_moves_with_it(self):
        clip = self.held()
        pull(self.output, 400)
        self.clock.sleep(0.4)
        self.output.go_on(lambda c: 350)
        out = pull(self.output, 400)
        self.assertTrue(np.all(np.diff(out[:30]) > 0) and np.all(out[30:] == 0.5))
        self.assertEqual(clip.pos, 750)
        self.assertAlmostEqual(clip.heard_at + 0.350, 100.8 + 0.03)
        self.assertAlmostEqual(clip.heard_wall + 0.350, 1100.8 + 0.03)
        self.assertIsNone(clip.held_at)
        for _ in range(11):
            self.clock.sleep(0.4)
            pull(self.output, 400)
        self.assertAlmostEqual(clip.ended_at, clip.heard_at + clip.seconds)

    def test_a_hold_that_ends_before_the_fade_is_over_skips_nothing(self):
        clip = self.held()
        pull(self.output, 20)
        self.output.go_on(lambda c: 0)
        out = pull(self.output, 100)
        self.assertEqual(clip.pos, 520)
        self.assertGreater(out[0], 0.3)
        self.assertAlmostEqual(clip.heard_at, 100.03)

    def test_a_clip_queued_while_held_waits_and_then_starts_whole(self):
        self.output.prime(1000)
        self.output.hold()
        clip = self.output.play(np.full(500, 0.5), 1000)
        self.assertTrue(np.all(pull(self.output, 400) == 0))
        self.assertFalse(clip.started.is_set())
        self.clock.sleep(0.4)
        self.output.go_on(playback.Clip.word_start)
        pull(self.output, 400)
        self.assertEqual(clip.pos, 400)
        self.assertAlmostEqual(clip.heard_at, 100.43)

    def test_a_cut_while_held_ended_when_it_went_quiet(self):
        clip = self.held()
        pull(self.output, 400)
        self.clock.sleep(1.0)
        self.output.cut(clip)
        pull(self.output, 400)
        self.assertTrue(clip.finished.is_set())
        self.assertAlmostEqual(clip.ended_at, 100.49)

    def test_the_end_of_a_reply_ends_a_hold(self):
        self.output.prime(1000)
        self.output.hold()
        self.output.release()
        self.assertFalse(self.output.held)

    def test_nothing_is_held_without_a_stream(self):
        self.assertFalse(self.output.hold())

    def test_the_gate_stays_shut_for_as_long_as_the_clip_was_held(self):
        own = ownsound.OwnSound(clock=self.clock)
        self.output._own = own
        clip = self.held(samples=3000)
        pull(self.output, 400)
        self.clock.sleep(6.0)
        self.output.go_on()
        pull(self.output, 400)
        self.clock.sleep(2.0)
        self.assertTrue(own.busy())
        self.assertFalse(clip.finished.is_set())

    def test_the_gate_stays_shut_for_a_clip_held_before_its_first_sample(self):
        own = ownsound.OwnSound(clock=self.clock)
        self.output._own = own
        self.output.prime(1000)
        self.output.hold()
        clip = self.output.play(np.full(3000, 0.5), 1000)
        pull(self.output, 400)
        self.clock.sleep(6.0)
        self.output.go_on()
        pull(self.output, 400)
        self.clock.sleep(2.5)
        self.assertTrue(own.busy())
        self.assertFalse(clip.finished.is_set())

    def test_the_word_he_stopped_on_is_said_again_from_its_start(self):
        samples = np.full(3000, 0.5)
        samples[980:990] = 0.0
        clip = playback.Clip(samples, 1000)
        clip.starts, clip.hushed = [0.1, 1.0, 1.8], 1400
        self.assertEqual(clip.word_start(), 980)
        clip.starts = [0.1]
        self.assertAlmostEqual(clip.word_start(), 980, delta=80)
        clip.hushed = 0
        self.assertEqual(clip.word_start(), 0)

    def test_a_nonsense_latency_falls_back_to_the_configured_one(self):
        clip = self.output.play(np.full(100, 0.5), 1000)
        pull(self.output, 400, lead=-5.0)
        self.assertAlmostEqual(clip.heard_at, 100.0 + playback.LATENCY_S)

    def test_a_new_rate_opens_a_new_stream(self):
        self.output.prime(24000)
        self.output.play(np.zeros(10), 22050)
        self.assertEqual([s.rate for s in self.streams], [24000, 22050])
        self.assertTrue(self.streams[0].closed)

    def test_closing_ends_whatever_was_still_queued(self):
        clip = self.output.play(np.zeros(10000), 1000)
        self.output.close()
        self.assertTrue(clip.finished.is_set() and clip.cut)

    def test_the_stream_closes_once_idle(self):
        output = playback.Output(opener=lambda rate, cb: self.streams.append(Stream(rate, cb)) or self.streams[-1],
                                 idle_s=0.05)
        output.prime(1000)
        output.release()
        output._closer.join(1.0)
        self.assertTrue(self.streams[-1].closed)

    def test_priming_while_a_clip_plays_at_another_rate_leaves_it_playing(self):
        clip = self.output.play(np.full(5000, 0.5), 22050)
        self.output.prime()
        self.assertEqual(len(self.streams), 1)
        self.assertFalse(clip.cut)

    def test_a_clip_closed_before_it_played_was_never_heard(self):
        clip = self.output.play(np.zeros(100), 1000)
        self.output.close()
        self.assertTrue(clip.started.is_set())
        self.assertIsNone(clip.heard_at)

    def test_a_timer_that_was_replaced_does_not_close_the_stream(self):
        self.output.prime(1000)
        stale = threading.Thread(target=self.output._close_if_idle)
        stale.start()
        stale.join()
        self.assertFalse(self.streams[-1].closed)


def make_wav(seconds, rate=24000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x10\x00" * int(seconds * rate))
    return buf.getvalue()


class FakeOutput:
    """Plays each clip 80 ms after it is queued, for exactly its length, on the test clock."""

    def __init__(self, clock, lead=0.08):
        self.clock, self.lead = clock, lead
        self.cuts, self.primed, self.released = [], 0, 0

    def prime(self):
        self.primed += 1

    def release(self):
        self.released += 1

    def play(self, samples, rate):
        clip = playback.Clip(samples, rate)
        clip.heard_at = self.clock() + self.lead
        clip.heard_wall = 5000.0 + clip.heard_at
        clip.ended_at = clip.heard_at + clip.seconds
        clip.started.set()
        clip.finished.set()
        return clip

    def cut(self, clip):
        self.cuts.append(clip)
        clip.cut = True


class Capture:
    def __init__(self):
        self.interrupted = threading.Event()

    def begin_playback(self):
        pass

    def end_playback(self):
        pass


class TestSpeakerFollowsThePlaybackClock(unittest.TestCase):
    def setUp(self):
        for target in ("voice.state.is_deaf", "voice.state.is_muted"):
            patcher = mock.patch(target, return_value=False)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.events = []
        self.clock = Clock()
        for name in ("playing", "stopped"):
            patcher = mock.patch.object(tts.mouth, name, side_effect=lambda *a, _n=name, **k: self.events.append(
                (_n, round(self.clock(), 3), k.get("at"))))
            patcher.start()
            self.addCleanup(patcher.stop)
        self.output = FakeOutput(self.clock)
        self.speaker = tts.Speaker({}, Capture(), clock=self.clock, sleep=self.clock.sleep, gap=lambda: 0.0,
                                   hold=mock.Mock(), output=self.output)

    def test_the_face_comes_on_when_the_first_sample_is_heard_and_goes_off_with_the_last(self):
        heard = lambda: self.events.append(("heard", round(self.clock(), 3), None))
        done = lambda: self.events.append(("done", round(self.clock(), 3), None))
        state, elapsed, duration = self.speaker._speak([make_wav(1.0)], False, on_heard=heard, on_done=done)
        self.assertEqual(state, "done")
        self.assertEqual(self.events[0], ("playing", 100.0, 5100.08))
        self.assertEqual(self.events[1][0], "heard")
        self.assertAlmostEqual(self.events[1][1], 100.08, places=2)
        self.assertEqual(self.events[2][0], "done")
        self.assertAlmostEqual(self.events[2][1], 101.08, places=2)
        self.assertEqual(self.events[3][0], "stopped")
        self.assertAlmostEqual(elapsed, 1.0, places=2)

    def test_two_clips_of_one_reply_turn_the_face_on_once(self):
        calls = []
        self.speaker._speak([make_wav(0.3), make_wav(0.3)], False, on_heard=lambda: calls.append(self.clock()))
        self.assertEqual(len(calls), 1)
        anchors = [at for name, _, at in self.events if name == "playing"]
        self.assertEqual(len(anchors), 2)
        self.assertGreaterEqual(anchors[1] - anchors[0], 0.3 + self.speaker.pause)

    def test_a_stop_while_he_speaks_cuts_the_clip_and_ends_the_turn(self):
        self.output.play = self._slow_play
        stopper = threading.Timer(0.05, self.speaker.stop_now)
        stopper.start()
        self.addCleanup(stopper.cancel)
        state, _, _ = self.speaker._speak([make_wav(3.0)], False)
        self.assertEqual(state, "interrupted")
        self.assertEqual(len(self.output.cuts), 1)
        self.assertLess(self.clock(), 101.0)

    def _slow_play(self, samples, rate):
        clip = playback.Clip(samples, rate)
        clip.heard_at = self.clock() + 0.08
        clip.heard_wall = 5000.0 + clip.heard_at
        clip.started.set()
        original = self.output.cut

        def cut(c):
            original(c)
            c.ended_at = self.clock() + 0.03
            c.finished.set()

        self.output.cut = cut
        return clip

    def test_a_hold_rests_the_face_and_going_on_anchors_it_anew(self):
        clips = []

        def play(samples, rate):
            clip = playback.Clip(samples, rate)
            clip.heard_at, clip.heard_wall = 100.0, 5100.0
            clip.started.set()
            clips.append(clip)
            return clip

        def drive():
            import time
            while not clips:
                time.sleep(0.005)
            clip = clips[0]
            clip.held_wall = 5100.4
            time.sleep(0.1)
            clip.heard_wall, clip.held_wall = 5101.5, None
            time.sleep(0.1)
            clip.ended_at = 100.0
            clip.finished.set()

        self.output.play = play
        driver = threading.Thread(target=drive)
        driver.start()
        with mock.patch.object(tts.captions, "held") as held, mock.patch.object(tts.captions, "went_on") as went_on:
            self.speaker._speak([make_wav(1.0)], False)
        driver.join()
        self.assertEqual([(name, at) for name, _, at in self.events],
                         [("playing", 5100.0), ("stopped", None), ("playing", 5101.5), ("stopped", None)])
        held.assert_called_once_with(5100.4)
        went_on.assert_called_once_with(5101.5)

    def test_a_stream_that_dies_in_a_hold_still_ends_the_reply(self):
        def play(samples, rate):
            clip = playback.Clip(samples, rate)
            clip.heard_at, clip.heard_wall, clip.held_wall = self.clock(), 5100.0, 5100.4
            clip.started.set()
            self.output.held = True
            return clip

        def wait(self_, timeout=None):
            self.clock.sleep(timeout or 0.0)
            return self_.is_set()

        self.output.play, self.output.close = play, mock.Mock()
        self.output.go_on = mock.Mock(side_effect=lambda *a: setattr(self.output, "held", False))
        with mock.patch.object(tts.captions, "held"), mock.patch.object(threading.Event, "wait", wait):
            self.speaker._speak([make_wav(1.0)], False)
        self.output.go_on.assert_called_once()
        self.output.close.assert_called_once()
        self.assertAlmostEqual(self.clock() - 100.0, tts.HOLD_MOST_S + 2.0, delta=0.3)

    def test_a_hold_left_over_from_the_reply_before_does_not_silence_the_next(self):
        self.output.held = True
        self.output.go_on = mock.Mock(side_effect=lambda *a: setattr(self.output, "held", False))
        self.assertEqual(self.speaker._speak([make_wav(0.3)], False)[0], "done")
        self.output.go_on.assert_called_once()

    def test_nothing_is_held_once_the_reply_is_over(self):
        self.output.hold = mock.Mock()
        self.output.release = lambda: self.assertFalse(self.speaker.hush())
        self.speaker._speak([make_wav(0.3)], False)
        self.output.hold.assert_not_called()

    def test_a_broken_stream_falls_back_to_the_spawned_player(self):
        self.output.play = mock.Mock(side_effect=OSError("no device"))
        self.speaker._play_spawned = mock.Mock(return_value=("done", 0.2, 0.2))
        state, _, _ = self.speaker._speak([make_wav(0.2)], False)
        self.assertEqual(state, "done")
        self.speaker._play_spawned.assert_called_once()

    def test_a_failing_start_hook_does_not_replay_the_clip_through_pw_play(self):
        self.speaker._play_spawned = mock.Mock()

        def boom():
            raise OSError("disk full")

        state, _, _ = self.speaker._speak([make_wav(0.2)], False, on_heard=boom)
        self.assertEqual(state, "done")
        self.speaker._play_spawned.assert_not_called()

    def test_a_stream_that_never_asks_for_audio_is_closed_and_the_clip_falls_back(self):
        closed = []
        self.output.close = lambda: closed.append(True)
        self.output.play = lambda samples, rate: playback.Clip(samples, rate)
        self.speaker._play_spawned = mock.Mock(return_value=("done", 0.2, 0.2))
        self.clock.sleep(0)
        ticking = threading.Thread(target=lambda: [self.clock.sleep(0.5) or __import__("time").sleep(0.01)
                                                   for _ in range(20)], daemon=True)
        ticking.start()
        self.speaker._speak([make_wav(0.2)], False)
        self.assertEqual(closed, [True])
        self.speaker._play_spawned.assert_called_once()

    def test_say_wakes_the_output_before_fetching(self):
        order = []
        self.output.prime = lambda: order.append("prime")
        self.speaker._cloud_wav = lambda text, cfg: order.append("fetch") or make_wav(0.1)
        with mock.patch.object(tts.mouth, "face_for", return_value={"mouth": [], "eyes": []}), \
                mock.patch.object(tts.feelings, "tag_soon", return_value=lambda wait: []):
            self.speaker.say("hello", {})
        self.assertEqual(order[:2], ["prime", "fetch"])


if __name__ == "__main__":
    unittest.main()

"""The bench for talking over him (evals/talkover) on made-up tones: no model, no voice and no microphone."""

import unittest
from unittest import mock

import numpy as np

from evals.talkover import __main__ as bench
from evals.talkover import replay, room, run
from voice.modules.talkover import talkover

RATE = room.RATE
HIM, THEM = 1500.0, 3000.0


def tone(hz, seconds, level=0.1):
    return (level * np.sin(2 * np.pi * hz * np.arange(int(seconds * RATE)) / RATE)).astype(np.float32)


def strength(clip, hz):
    t = np.arange(len(clip)) / RATE
    return 2.0 * abs(np.mean(clip * np.exp(-2j * np.pi * hz * t)))


class ToneVAD:
    def reset(self):
        pass

    def prob(self, chunk):
        return 1.0 if max(strength(chunk, HIM), strength(chunk, THEM)) > 0.02 else 0.0


class Canceller:
    """Leaves the echo in: it is far under everybody else in here."""

    def process(self, mic, far):
        return mic

    def reset(self):
        pass

    def close(self):
        pass


def voice(clip):
    return 0.6 if strength(clip, HIM) > strength(clip, THEM) else 0.05


def reply(seconds=8.0, lines=3):
    rng = np.random.default_rng(5)
    return [{"audio": (0.1 * rng.standard_normal(int(seconds * RATE))).astype(np.float32), "words": [["word", n, n + 0.8] for n in range(int(seconds))]}
            for _ in range(lines)]


class TestRoom(unittest.TestCase):
    def test_a_signal_goes_through_the_room_as_one_convolution(self):
        rng = np.random.default_rng(1)
        ir, sound = room.response(3), rng.standard_normal(room.STEP * 40).astype(np.float32)
        through = room.Convolver(ir)
        steps = np.concatenate([through.step(sound[at:at + room.STEP]) for at in range(0, len(sound), room.STEP)])
        np.testing.assert_allclose(steps, np.convolve(sound, ir)[:len(steps)], atol=1e-4)

    def test_talk_is_put_at_a_level(self):
        self.assertAlmostEqual(room.talk_db(room.at_level(tone(440.0, 2.0), -31.0)), -31.0, places=2)


    def test_a_mic_that_loses_sound_is_lined_up_again(self):
        with mock.patch.object(room, "noise_filter", room.Bypass), mock.patch.object(room.echo, "Speex", Canceller):
            path = room.MicPath(room.response(3))
            sound = np.concatenate([line["audio"] for line in reply(seconds=8.0, lines=2)])
            path.learn(sound)
            before, quiet = path.echo.offset, np.zeros(room.STEP, dtype=np.float32)
            path.lose(3)
            blocks = [path.step(sound[at:at + room.STEP], quiet) for at in range(0, 3 * RATE, room.STEP)]
        self.assertEqual(blocks[:3], [None] * 3)
        self.assertAlmostEqual(path.echo.offset - before, 3 * room.STEP, delta=room.echo.MOVE)


class TestScenes(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch.object(room, "noise_filter", room.Bypass), mock.patch.object(room.echo, "Speex", Canceller)):
            patch.start()
            self.addCleanup(patch.stop)
        self.rng = np.random.default_rng(0)
        self.tools = (ToneVAD(), voice, lambda clip: "turn the lamp off", lambda read: 0.3 if read else 0.08)

    def test_a_cut_in_is_caught_and_timed_from_the_first_word(self):
        clip = np.concatenate([np.zeros(RATE // 2, dtype=np.float32), tone(HIM, 3.0)])
        found = run.cut_in(self.rng, reply(), clip, 0.5, *self.tools)
        self.assertTrue(found["caught"])
        self.assertFalse(found["early"])
        self.assertLess(found["quiet_s"], 0.4)
        self.assertLess(found["stop_s"], 1.4)
        self.assertGreater(strength(found["lead"], HIM), 0.02)
        self.assertFalse(found["stopped_early"])

    def test_a_first_word_far_into_the_clip_is_no_harder(self):
        clip = np.concatenate([np.zeros(8 * RATE, dtype=np.float32), tone(HIM, 3.0)])
        self.assertTrue(run.cut_in(self.rng, reply(), clip, 8.0, *self.tools)["caught"])

    def test_an_answer_just_after_a_reply_is_caught_too(self):
        clip = np.concatenate([np.zeros(RATE // 2, dtype=np.float32), tone(HIM, 3.0)])
        found = run.answer(self.rng, reply(), clip, 0.5, *self.tools)
        self.assertTrue(found["caught"])
        self.assertEqual(found["events"][-1][1], replay.ANSWER)

    def test_his_voice_where_nobody_should_be_heard_is_counted(self):
        near = np.zeros(40 * RATE, dtype=np.float32)
        near[6 * RATE:8 * RATE] = tone(HIM, 2.0)
        self.assertEqual(run.others(self.rng, reply(lines=5), near, *self.tools)["cuts"], 1)
        near = np.zeros(40 * RATE, dtype=np.float32)
        near[int(19.8 * RATE):int(22.8 * RATE)] = tone(HIM, 3.0)
        found = run.others(self.rng, reply(18.0, lines=2), near, *self.tools)
        self.assertEqual((found["cuts"], found["answers"]), (0, 1))

    def test_somebody_else_is_a_dip_and_no_stop(self):
        near = np.zeros(20 * RATE, dtype=np.float32)
        near[6 * RATE:9 * RATE] = tone(THEM, 3.0)
        found = run.others(self.rng, reply(lines=4), near, *self.tools)
        self.assertEqual((found["hushes"], found["cuts"]), (1, 0))
        self.assertGreater(found["held"], 0.1)
        self.assertEqual(dict(found["why"]), {"somebody else": 1})
        self.assertLess(found["off_guard"], found["seconds"])

    def test_a_stop_for_somebody_else_after_a_word_of_his_is_counted(self):
        vad, _, *others = self.tools
        alone = lambda clip: voice(clip) if strength(clip, THEM) < 0.2 * strength(clip, HIM) else 0.05
        with mock.patch.object(run, "_gaps", return_value=[]):
            lent = [run.and_then(self.rng, reply(lines=3), np.pad(tone(HIM, 0.5), (0, RATE)), tone(THEM, 3.0), vad, alone, *others, wary=at % 2 == 1) for at in range(8)]
            self.assertEqual(sum(each["stops"] for each in lent), 0)
            self.assertGreater(sum(each["dips"] for each in lent), 4)
            self.assertGreater(run.and_then(self.rng, reply(lines=3), np.pad(tone(HIM, 0.5), (0, RATE)), tone(HIM, 3.0), *self.tools)["stops"], 0)

    def test_every_reply_is_listened_to_by_a_watch_of_its_own(self):
        made = []

        def make(*args, **kwargs):
            made.append(talkover.Watch(*args, **kwargs))
            return made[-1]

        played = replay.play(reply(4.0, lines=9), np.zeros(46 * RATE, dtype=np.float32), *self.tools[:3], room.response(0) * 0.05, self.tools[3], make=make, reply_s=10.0)
        self.assertEqual(len(made), 3)
        self.assertGreater(played.over, 20.0)
        self.assertGreater(played.after, 2 * replay.AFTER_S - 0.5)
        self.assertEqual(played.over, played.off_guard)

    def test_words_that_stand_alone_in_a_clip(self):
        still = lambda seconds: np.zeros(int(seconds * RATE), dtype=np.float32)
        clip = np.concatenate([still(0.4), tone(HIM, 0.45), still(0.5), tone(HIM, 1.6), still(0.4), tone(HIM, 0.3), still(0.08), tone(HIM, 0.3), still(0.5), tone(HIM, 0.4)])
        found = [np.count_nonzero(np.abs(word) > 0.03) / RATE for word in bench.alone(ToneVAD(), clip)]
        self.assertEqual(len(found), 2)
        for seconds, tones in zip(found, (0.45, 0.6)):
            self.assertAlmostEqual(seconds, 0.8 * tones, delta=0.06)

    def test_the_first_words_kept(self):
        self.assertEqual(run.first_kept("Can you turn it down?", "you turn it down"), (2, 3))
        self.assertEqual(run.first_kept("Stop.", "stop"), (1, 1))
        self.assertEqual(run.first_kept("", "stop"), (0, 0))


if __name__ == "__main__":
    unittest.main()

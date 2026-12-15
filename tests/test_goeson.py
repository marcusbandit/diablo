"""He goes on after his line closed, without the name, and the two get one answer (voice/goeson.py).

The voices are stubbed: his audio is a level of 0.5, another person's 0.3. Every line here is invented."""

import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from voice import burst, ears, goeson, ownvoice, timeline, wake

HIM, THEM = 0.5, 0.3
FIRST = "Here is the short version. First, the hall lamp."
MORE = "And the second thing is the kitchen lamp, it flickers."


class LevelVAD:
    def reset(self):
        pass

    def prob(self, chunk):
        return 1.0 if np.max(np.abs(chunk)) > 0.1 else 0.0


def blocks(*parts, start=10.08):
    out, at = [], start
    for seconds, level in parts:
        for _ in range(round(seconds / 0.08)):
            out.append((at, np.full(wake.CHUNK, level, dtype=np.float32)))
            at += 0.08
    return out


def his(clip, mine=None):
    clip = clip[np.abs(clip) > 0.1]
    if len(clip) < goeson.SHORTEST_S * wake.RATE:
        return None
    return bool(np.mean(np.isclose(clip, HIM)) > 0.5)


class TestWatch(unittest.TestCase):
    def watch(self, wait_s=5.0):
        watch = goeson.Watch()
        watch.open(LevelVAD(), 10.0, wait_s, timeline.Timeline(), None)
        return watch

    def run_on(self, parts, judge=his, wait_s=5.0):
        """(what was taken or None, the seconds of audio it took, the watch)"""
        watch = self.watch(wait_s)
        for at, (stamp, block) in enumerate(blocks(*parts), 1):
            watch.feed(stamp, block)
            clip = watch.clip()
            if clip is not None and watch.settle(judge(clip)):
                return watch.take(), at * 0.08, watch
        return None, None, watch

    def test_his_talk_soon_after_is_taken_with_its_first_words(self):
        went, after, watch = self.run_on([(1.5, 0), (3.0, HIM)])
        self.assertLess(after, 1.5 + 1.6 + 0.2)
        self.assertGreaterEqual(np.sum(np.isclose(went["audio"], HIM)) / wake.RATE, 1.5)
        self.assertGreater(np.sum(went["audio"] == 0) / wake.RATE, 0.5)
        self.assertFalse(watch.active)

    def test_another_voice_is_never_taken(self):
        went, _, watch = self.run_on([(1.0, 0), (6.0, THEM)])
        self.assertIsNone(went)
        self.assertFalse(watch.active)

    def test_a_voice_in_doubt_is_let_go(self):
        went, _, watch = self.run_on([(1.0, 0), (goeson.UNDECIDED_S + 1, HIM)], judge=lambda clip: None)
        self.assertIsNone(went)
        self.assertFalse(watch.active)

    def test_a_word_too_short_to_know_the_voice_is_let_go(self):
        went, _, watch = self.run_on([(1.0, 0), (0.6, HIM), (2.0, 0)])
        self.assertIsNone(went)
        self.assertFalse(watch.active)

    def test_talk_after_the_wait_is_not_heard(self):
        went, _, watch = self.run_on([(5.2, 0), (3.0, HIM)])
        self.assertIsNone(went)
        self.assertFalse(watch.active)

    def test_zero_seconds_is_off(self):
        self.assertFalse(self.watch(0.0).active)

    def test_an_answer_waits_only_while_he_talks(self):
        watch = self.watch()
        for stamp, block in blocks((1.0, 0)):
            watch.feed(stamp, block)
        self.assertFalse(watch.holds())
        self.assertTrue(watch.holds(backlog=10))
        for stamp, block in blocks((0.4, HIM), start=11.1):
            watch.feed(stamp, block)
        self.assertTrue(watch.holds())
        watch.close()
        self.assertFalse(watch.holds(backlog=10))

    def test_the_ears_own_sound_is_not_his_talk(self):
        watch = self.watch()
        for stamp, block in blocks((2.0, HIM)):
            watch.feed(stamp, block, own=True)
        self.assertFalse(watch.talking)
        self.assertFalse(watch.glance([(stamp, block, True) for stamp, block in blocks((2.0, HIM))]))

    def test_a_glance_sees_him_talking_and_takes_nothing(self):
        watch = self.watch()
        self.assertTrue(watch.glance([(stamp, block, False) for stamp, block in blocks((1.0, 0), (0.5, HIM))]))
        self.assertTrue(watch.glance([(stamp, block, False) for stamp, block in blocks((0.5, HIM), (1.0, 0))]))
        self.assertFalse(watch.glance([(stamp, block, False) for stamp, block in blocks((0.08, HIM), (1.0, 0))]))

    def test_a_glance_hears_what_feed_hears(self):
        for said in (0.16, 0.24, 0.32, 2.0):
            heard = blocks((0.4, 0), (said, HIM))
            fed, watch = self.watch(), self.watch()
            for stamp, block in heard:
                fed.feed(stamp, block)
            with self.subTest(said=said):
                self.assertEqual(watch.glance([(stamp, block, False) for stamp, block in heard]), fed.talking)
        self.assertFalse(watch.talking)


class Over(Exception):
    pass


class Mic:
    overflows = 0

    def __init__(self, parts, start=10.08):
        self.left = blocks(*parts, start=start)

    def read(self, timeout=1.0):
        if not self.left:
            raise Over
        return self.left.pop(0)

    def backlog(self):
        return 0

    def waiting(self):
        return list(self.left)

    def drain(self):
        pass


class Detector:
    def __init__(self, fires_at=None):
        self.fires_at, self.n = fires_at, 0
        self.word, self.last, self.threshold, self.thresholds = "diablo", 0.0, 0.97, {"diablo": 0.97}
        self.scores = {"diablo": 0.0}

    def stale(self):
        return False

    def feed(self, chunk):
        self.n += 1
        self.last = 0.99 if self.n == self.fires_at else 0.0
        return self.n == self.fires_at

    def reset(self):
        pass


class Whose:
    """The judge's verdict on a window, with the print of his voice that a sure window leaves."""

    def __init__(self, mine=True):
        self.mine = np.ones(4, dtype=np.float32) if mine else None

    def __call__(self, clip, since=None, until=None):
        return bool(np.mean(np.isclose(clip, THEM)) <= 0.5)


class TestJoined(unittest.TestCase):
    def setUp(self):
        self.pending, self.sent, self.said = burst.Burst(), [], []
        self.going = goeson.Watch()
        self.release = threading.Event()
        self.addCleanup(self.release.set)
        fixed = [(ears, "PENDING", self.pending), (ears, "GOING", self.going), (ears, "REPORT", None),
                 (ears.ownsound, "GATE", ears.ownsound.OwnSound())]
        mute = ["set_state", "recordings", "hears", "chime", "thinking_changed", "heard_line", "live_words"]
        patches = [mock.patch.object(*each) for each in fixed] + [mock.patch.object(ears, name) for name in mute]
        patches += [
            mock.patch.object(ears.feedback, "thinking"), mock.patch.object(ears.feedback, "back"), mock.patch.object(ears, "listening", lambda: True),
            mock.patch.object(ears.Ambient, "feed", lambda *a: None), mock.patch.object(ears.speakers, "Hold"),
            mock.patch.object(ears, "tour_line", return_value=None), mock.patch.object(ears, "card_line", return_value=None),
            mock.patch.object(ears.surroundings, "Snapshot", return_value=mock.Mock(get=lambda: ([], None), desktop=None)),
            mock.patch.object(ears, "beat_for"), mock.patch.object(ears.duck.DUCK, "calls", return_value=set()),
            mock.patch.object(ears, "sound_slack", return_value=0.0),
            mock.patch.object(ears.timeline.Timeline, "save"),
            mock.patch.object(ears, "own_voice", side_effect=lambda *a, **k: ownvoice.Judge(self.verdict, background=False)),
            mock.patch.object(ears.ownvoice, "surely_his", side_effect=lambda clip, mine: his(clip)),
            mock.patch.object(ears, "talk_ok", side_effect=lambda audio, cfg, slack=0.0: (his(audio) is not False, 0.8)),
            mock.patch.object(ears, "transcribe", side_effect=lambda clip, *a, **k: self.words),
            mock.patch.object(ears, "answer_words", side_effect=self.answer),
            mock.patch.object(ears, "say_answer", side_effect=lambda mic, speaker, words, *a, **k: self.said.append(words)),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        ears.chime.seconds.return_value = 0.2
        self.words, self.verdict = MORE, Whose()

    def answer(self, cfg, text, context, shot, desktop, tl, say, *args, continues=None, **kwargs):
        tl.note(client_id=f"c{len(self.sent) + 1}")
        self.sent.append((text, continues))
        if len(self.sent) == 1:
            self.release.wait(5)
        return "Both lamps are noted."

    def first_line(self):
        """His line is at the hub and nothing has come back; the ears listen on from 10.0."""
        tl = timeline.Timeline("wake")
        tl.note(persona="diablo")
        job = self.pending.start(lambda say: self.answer({}, FIRST, None, None, None, tl, say), tl, FIRST)
        deadline = time.monotonic() + 5
        while not self.sent and time.monotonic() < deadline:
            time.sleep(0.005)
        self.going.open(LevelVAD(), 10.0, 5.0, tl, None)
        return job

    def loop(self, parts, fires_at=None, dictating=False):
        controller = SimpleNamespace(session=None, handover=lambda: None, autolearn=lambda: None, playing=lambda: False)
        tap = SimpleNamespace(said_name=lambda at=None, **kw: False)
        with self.assertRaises(Over):
            ears.loop(Mic(parts), SimpleNamespace(get=dict), mock.Mock(), LevelVAD(), controller,
                      {"detector": Detector(fires_at), "tap": tap}, lambda: None, mock.Mock(), {},
                      SimpleNamespace(busy=lambda: dictating))

    def test_what_he_goes_on_to_say_is_sent_as_the_rest_of_his_line(self):
        self.first_line()
        self.loop([(1.0, 0), (3.0, HIM), (8.0, 0)])
        self.assertEqual(self.sent, [(FIRST, None), (MORE, "c1")])

    def test_a_second_speaker_right_after_is_not_sent_and_the_answer_is_said(self):
        job = self.first_line()
        self.release.set()
        job["done"].wait(5)
        self.loop([(0.5, THEM), (4.0, THEM), (2.0, 0)])
        self.assertEqual(self.sent, [(FIRST, None)])
        self.assertEqual(self.said, ["Both lamps are noted."])

    def test_an_answer_that_lands_while_he_goes_on_waits_for_him(self):
        job = self.first_line()
        held = []

        def feed(stamp, block, own=False, real=self.going.feed):
            real(stamp, block, own)
            if self.going.talking and not self.release.is_set():
                self.release.set()
                job["done"].wait(5)
            if self.going.talking:
                held.append(list(self.said))

        with mock.patch.object(self.going, "feed", side_effect=feed):
            self.loop([(1.0, 0), (3.0, HIM), (7.0, 0)])
        self.assertTrue(held)
        self.assertFalse(any(held))
        self.assertEqual(self.sent[1], (MORE, "c1"))

    def test_a_dictation_and_talk_to_guests_are_not_his_next_words(self):
        for dictating, guests, calls in ((True, False, set()), (False, True, set()), (False, False, {7})):
            with self.subTest(dictating=dictating, guests=guests, calls=calls):
                self.sent.clear()
                self.pending.jobs.clear()
                self.first_line()
                with mock.patch.object(ears, "REPORT", SimpleNamespace(guests=guests)), \
                        mock.patch.object(ears.duck.DUCK, "calls", return_value=calls):
                    self.loop([(1.0, 0), (3.0, HIM), (6.0, 0)], dictating=dictating)
                self.assertEqual(self.sent, [(FIRST, None)])

    def test_the_name_still_goes_first(self):
        self.first_line()
        with mock.patch.object(ears, "timed_turn", return_value=None) as turn, \
                mock.patch.object(ears, "name_ok", return_value=(True, 0.9)), mock.patch.object(ears, "keep_wake"), \
                mock.patch.object(ears.ears_api, "keep_clip"):
            self.loop([(1.0, 0), (0.8, HIM), (1.0, 0)], fires_at=20)
        turn.assert_called_once()
        self.assertNotIn("went", turn.call_args.kwargs)

    def turn(self, parts, words, go_on="5"):
        self.words = words
        tl = timeline.Timeline("wake")
        mic = Mic(parts, start=10.0)
        ears.turn(mic, mock.Mock(get=lambda: {"ears.go_on_s": go_on}), mock.Mock(), LevelVAD(), woke_at=9.9, tl=tl)
        return tl, mic

    def test_a_turn_listens_on_while_its_answer_is_on_the_way(self):
        with mock.patch.object(ears, "INLINE_WAIT_S", 0.05):
            self.turn([(3.0, HIM), (5.0, 0)], "The hall lamp flickers when it rains outside.")
        self.assertTrue(self.going.active)
        self.assertEqual(self.said, [])

    def test_without_a_print_of_his_voice_in_the_line_it_does_not_listen_on(self):
        self.verdict = Whose(mine=False)
        with mock.patch.object(ears, "INLINE_WAIT_S", 0.05):
            self.turn([(3.0, HIM), (5.0, 0)], "The hall lamp flickers when it rains outside.")
        self.assertFalse(self.going.active)

    def test_a_quick_answer_is_said_at_once_when_he_is_quiet(self):
        self.release.set()
        self.turn([(3.0, HIM), (5.0, 0)], "The hall lamp flickers when it rains outside.")
        self.assertEqual(self.said, ["Both lamps are noted."])
        self.assertFalse(self.going.active)

    def test_a_quick_answer_waits_when_he_is_already_going_on(self):
        self.release.set()
        self.turn([(3.0, HIM), (2.2, 0), (1.0, HIM)], "The hall lamp flickers when it rains outside.")
        self.assertEqual(self.said, [])
        self.assertTrue(self.going.active)
        self.assertTrue(self.pending.has_speech())

    def test_the_setting_turns_it_off(self):
        with mock.patch.object(ears, "INLINE_WAIT_S", 0.05):
            self.turn([(3.0, HIM), (5.0, 0)], "The hall lamp flickers when it rains outside.", go_on="0")
        self.assertFalse(self.going.active)

    def test_cancel_that_right_after_a_line_cancels_it(self):
        tl = timeline.Timeline("wake")
        tl.note(persona="diablo", client_id="c1")
        went = {"audio": np.full(wake.RATE * 2, HIM, dtype=np.float32), "until": 12.0, "tl": tl, "mine": None}
        job = self.pending.start(lambda say: self.answer({}, FIRST, None, None, None, tl, say), tl, FIRST)
        self.words = "Cancel that."
        with mock.patch.object(ears, "cancel_thinking", return_value=1) as cancel, \
                mock.patch.object(ears, "dismissed", return_value=False):
            ears.turn(Mic([(8.0, 0)], start=12.08), mock.Mock(get=dict), mock.Mock(), LevelVAD(), went=went)
        cancel.assert_called_once()
        self.assertEqual(self.sent, [(FIRST, None)])
        self.release.set()
        job["done"].wait(5)

    def test_turning_the_ears_off_forgets_what_he_was_saying(self):
        self.first_line()
        off = iter([True] * 18 + [False] * 1000)
        with mock.patch.object(ears, "listening", side_effect=lambda: next(off)), mock.patch.object(ears, "turn") as turn:
            self.loop([(3.0, HIM), (2.0, 0)])
        turn.assert_not_called()
        self.assertFalse(self.going.active)

    def test_the_rest_of_a_line_runs_no_quick_path_but_never_mind_still_counts(self):
        tl = timeline.Timeline("wake")
        tl.note(persona="diablo", client_id="c1")
        went = {"audio": np.full(wake.RATE * 2, HIM, dtype=np.float32), "until": 12.0, "tl": tl, "mine": None}
        settings = mock.Mock(get=dict)
        for words, dismissed in (("Open the second window for me when it is done.", False), ("Never mind, that's all.", True)):
            self.words = words
            with mock.patch.object(ears, "local_line", return_value=None) as local, \
                    mock.patch.object(ears, "dismiss", return_value=False) as dismiss, \
                    mock.patch.object(ears, "answer_or_background", return_value=None):
                ears.turn(Mic([(8.0, 0)], start=12.08), settings, mock.Mock(), LevelVAD(), went=went)
            self.assertEqual(dismiss.called, dismissed)
            if not dismissed:
                self.assertTrue(local.call_args.kwargs["answer"])


if __name__ == "__main__":
    unittest.main()

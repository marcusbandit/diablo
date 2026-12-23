"""Talking over him without his name (voice/modules/talkover): the watch on a reply, the words that count, and what
the ears do with it. Voices are levels, the clock is the blocks' own, and every line here is invented."""

import collections
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from voice import burst, dictation, ears, ears_train, goeson, modules, ownsound, ownvoice, recordings, timeline, wake
from voice.modules.talkover import takes, talkover, teach, words
from voice.modules.talkover import voice as voiceprint

HIM, THEM, COUGH = 0.5, 0.3, 0.2
LINE = "The kettle is on and the hall lamp is off."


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


def clip_of(*parts):
    return np.concatenate([block for _, block in blocks(*parts)])


def sounds_like_him(clip):
    talk = clip[np.abs(clip) > 0.1]
    return float(np.mean(np.isclose(talk, HIM))) * 0.6 if len(talk) else 0.0


class Looks:
    """Every look takes this many seconds of the blocks' own clock."""

    def __init__(self, takes=0.3):
        self.takes, self.answer, self.count = takes, None, 0

    def start(self, look, stamp):
        self.count += 1
        self.answer, self.due = look(), stamp + self.takes

    def take(self, stamp):
        if self.answer is None or stamp < self.due:
            return None
        answer, self.answer = self.answer, None
        return answer


class TestWatch(unittest.TestCase):
    def run_on(self, parts, said="turn the lamp off", voice=sounds_like_him, takes=0.3, lately=None, away=lambda: False, line=LINE, over_at=None):
        """The events, each (seconds since the start, what, why), and the watch."""
        self.looks = Looks(takes)
        watch = talkover.Watch(LevelVAD(), voice, said if callable(said) else lambda clip: said, line=lambda: line, looks=self.looks,
                               away=away, lately=lately)
        events = []
        for stamp, block in blocks(*parts):
            if over_at is not None and stamp - 10.0 >= over_at:
                watch.after()
                over_at = None
            due = watch.feed(stamp, block)
            if due:
                events.append((round(stamp - 10.0, 2), due, watch.why if due != talkover.HUSH else ""))
            if due == talkover.CUT:
                break
        return events, watch

    def whats(self, *args, **kwargs):
        return [what for _, what, _ in self.run_on(*args, **kwargs)[0]]

    def test_his_own_voice_let_through_does_not_quiet_him_and_the_owner_after_it_does(self):
        asked = []
        own = lambda clip: asked.append(clip) or len(asked) == 1
        watch = talkover.Watch(LevelVAD(), sounds_like_him, lambda clip: "turn the lamp off", looks=Looks(), own=own)
        events = []
        for stamp, block in blocks((1.0, 0), (0.24, THEM), (0.6, 0), (3.0, HIM)):
            due = watch.feed(stamp, block)
            events += [(stamp - 10.0, due)] if due else []
            if due == talkover.CUT:
                break
        self.assertEqual([due for _, due in events], [talkover.HUSH, talkover.CUT])
        self.assertGreater(events[0][0], 1.8)
        self.assertEqual([round(len(clip) / wake.RATE, 2) for clip in asked], [0.32, 0.32])
        self.assertLess(np.count_nonzero(np.isclose(watch.taken(), THEM)) / wake.RATE, 0.33)

    def test_a_word_said_over_his_own_voice_let_through_still_stops_him(self):
        asked = []
        own = lambda clip: asked.append(len(clip) / wake.RATE) or len(asked) == 1
        for said, parts in (("Stop.", [(1.0, 0), (0.4, HIM), (3.0, 0)]), ("turn the lamp off", [(1.0, 0), (3.0, HIM)])):
            with self.subTest(said=said):
                asked.clear()
                watch = talkover.Watch(LevelVAD(), sounds_like_him, lambda clip: said, looks=Looks(), own=own)
                events = [(stamp - 10.0, due) for stamp, block in blocks(*parts) if (due := watch.feed(stamp, block))]
                self.assertEqual([due for _, due in events][:2], [talkover.HUSH, talkover.CUT])
                self.assertLess(events[0][0], 1.5)
                self.assertEqual([round(each, 2) for each in asked], [0.32, 0.32])

    def test_talk_is_not_taken_for_his_own_voice_again_and_again(self):
        asked = []
        watch = talkover.Watch(LevelVAD(), sounds_like_him, lambda clip: "turn the lamp off", looks=Looks(), own=lambda clip: asked.append(clip) or True)
        events = [(stamp - 10.0, due) for stamp, block in blocks((1.0, 0), (2.0, HIM)) if (due := watch.feed(stamp, block))]
        self.assertEqual([due for _, due in events][:2], [talkover.HUSH, talkover.CUT])
        self.assertEqual(len(asked), talkover.OWN_MOST)
        self.assertLess(events[0][0], 1.8)

    def test_his_words_make_him_quiet_at_once_and_stop_him(self):
        events, watch = self.run_on([(1.0, 0), (2.0, HIM)])
        self.assertEqual([what for _, what, _ in events], [talkover.HUSH, talkover.CUT])
        self.assertLess(events[0][0] - 1.0, 0.35)
        self.assertLess(events[1][0] - 1.0, 1.2)
        self.assertEqual(watch.why, words.WORDS)

    def test_what_is_kept_begins_before_his_first_word_and_misses_nothing(self):
        _, watch = self.run_on([(1.0, 0), (2.0, HIM)])
        clip = watch.taken()
        loud = np.flatnonzero(np.abs(clip) > 0.1)
        self.assertGreater(loud[0], 0.3 * wake.RATE)
        self.assertEqual(loud[-1], len(clip) - 1)
        self.assertEqual(len(loud), len(clip) - loud[0])

    def test_a_cough_costs_a_moment_and_no_more(self):
        events, _ = self.run_on([(1.0, 0), (0.4, COUGH), (3.0, 0)], said="", voice=lambda clip: 0.2)
        self.assertEqual([what for _, what, _ in events], [talkover.HUSH, talkover.GO_ON])
        self.assertLess(events[1][0] - 1.0, 1.5)

    def test_a_click_is_not_even_that(self):
        self.assertEqual(self.whats([(1.0, 0), (0.16, COUGH), (2.0, 0)]), [])

    def test_somebody_else_does_not_stop_him_and_costs_one_dip(self):
        lately = {}
        events, _ = self.run_on([(1.0, 0), (12.0, THEM)], lately=lately)
        self.assertEqual([(what, why) for _, what, why in events], [(talkover.HUSH, ""), (talkover.GO_ON, "somebody else")])
        self.assertIn("others", lately)

    def test_the_next_reply_is_wary_of_them_and_he_still_gets_through(self):
        lately = {"others": 5.0}
        self.assertEqual(self.whats([(1.0, 0), (12.0, THEM)], lately=lately), [])
        self.assertEqual(self.whats([(1.0, 0), (4.0, HIM)], lately=lately), [talkover.HUSH, talkover.CUT])
        self.assertEqual(self.whats([(1.0, 0), (1.0, COUGH), (1.0, 0)], lately={"others": 10.0 - talkover.WARY_S}, said=""),
                         [talkover.HUSH, talkover.GO_ON])

    def test_a_voice_nobody_can_tell_does_not_stop_him(self):
        events, _ = self.run_on([(1.0, 0), (6.0, THEM)], voice=lambda clip: 0.32)
        self.assertEqual([(what, why) for _, what, why in events], [(talkover.HUSH, ""), (talkover.GO_ON, "undecided")])

    def test_sounds_of_listening_do_not_stop_him(self):
        for said in ("Mm.", "Yeah, yeah.", "Okay.", "Haha.", ""):
            with self.subTest(said=said):
                self.assertEqual(self.whats([(1.0, 0), (0.6, HIM), (3.0, 0)], said=said), [talkover.HUSH, talkover.GO_ON])

    def test_a_short_stop_does(self):
        events, watch = self.run_on([(1.0, 0), (0.4, HIM), (3.0, 0)], said="Stop.")
        self.assertEqual([what for _, what, _ in events], [talkover.HUSH, talkover.CUT])
        self.assertLess(events[1][0] - 1.0, 1.1)
        self.assertEqual(watch.why, words.STOP)

    def test_a_stop_needs_a_little_less_of_a_voice_than_other_words(self):
        near, under = talkover.STOP_BAR + 0.02, talkover.STOP_BAR - 0.02
        for score, said, lately, whats in ((near, "Stop.", None, [talkover.HUSH, talkover.CUT]), (near, "Lamp.", None, [talkover.HUSH, talkover.GO_ON]),
                                           (under, "Stop.", None, [talkover.HUSH, talkover.GO_ON]), (near, "Stop.", {"others": 5.0}, []),
                                           (near, "Yeah.", None, [talkover.HUSH, talkover.GO_ON]),
                                           (near, "No, the second train is slower than that.", None, [talkover.HUSH, talkover.GO_ON])):
            with self.subTest(score=score, said=said, lately=lately):
                self.assertEqual(self.whats([(1.0, 0), (0.6, HIM), (3.0, 0)], said=said, voice=lambda clip: score, lately=lately), whats)

    def test_a_stop_said_again_is_judged_together_with_the_first(self):
        word = [(0.4, HIM), (2.6, 0)]
        voice = lambda clip: talkover.STOP_BAR + 0.02 if np.count_nonzero(clip > 0.4) > 0.7 * talkover.RATE else talkover.STOP_BAR - 0.02
        twice, once = [talkover.HUSH, talkover.GO_ON, talkover.HUSH, talkover.CUT], [talkover.HUSH, talkover.GO_ON] * 2
        self.assertEqual(self.whats([(1.0, 0), *word, *word], said="Stop.", voice=voice), twice)
        self.assertEqual(self.whats([(1.0, 0), *word, *word], said="Lamp.", voice=voice), once)
        self.assertEqual(self.whats([(1.0, 0), *word, *word], said="Stop.", voice=lambda clip: talkover.STOP_BAR - 0.02), once)
        self.assertEqual(self.whats([(1.0, 0), *word, (talkover.AGAIN_S, 0), *word], said="Stop.", voice=voice), once)

    def test_a_line_begun_in_two_is_judged_by_its_second_half_alone(self):
        def voice(clip):
            return 0.5 if np.count_nonzero(clip > 0.4) > 0.9 * talkover.RATE else 0.3

        events, _ = self.run_on([(1.0, 0), (0.6, HIM), (1.5, 0), (3.0, HIM)], voice=voice)
        alone, _ = self.run_on([(1.0, 0), (3.0, HIM)], voice=voice)
        self.assertEqual([what for _, what, _ in events], [talkover.HUSH, talkover.GO_ON, talkover.HUSH, talkover.CUT])
        self.assertAlmostEqual(events[3][0] - 3.1, alone[1][0] - 1.0, delta=0.1)

    def mixed(self, his, theirs):
        """A voice of two people is somewhere between the two, as far as each of them talked."""
        def voice(clip):
            him, them = (np.count_nonzero(np.isclose(np.abs(clip), level)) for level in (HIM, THEM))
            return (his * him + theirs * them) / (np.hypot(him, them) + 1e-9)

        return voice

    def test_a_yeah_of_his_never_lends_somebody_else_his_voice(self):
        for lately in (None, {"others": 0.0}):
            for his in (0.3, 0.36, 0.5, 0.62):
                for theirs in (0.0, 0.05, 0.12, 0.17):
                    for gap in (0.24, 0.32, 0.4, 0.48, 0.6, 0.8, 1.0, 2.0, 4.0):
                        for first in ("Yeah.", "The"):
                            said = lambda clip, first=first: "They closed the bridge." if np.any(np.isclose(clip, THEM)) else first
                            with self.subTest(his=his, theirs=theirs, gap=gap, first=first, lately=lately):
                                whats = self.whats([(1.0, 0), (0.64, HIM), (gap, 0), (3.0, THEM), (2.0, 0)], said=said, voice=self.mixed(his, theirs), lately=lately and dict(lately))
                                self.assertNotIn(talkover.CUT, whats)

    def test_words_of_somebody_else_before_a_yeah_of_his_are_not_his(self):
        def said(clip):
            theirs, his = np.any(np.isclose(clip, THEM)), np.any(clip > 0.4)
            return "Close the bridge. Yeah." if theirs and his else "Close the bridge." if theirs else "Yeah."

        for lately in (None, {"others": 0.0}):
            for his in (0.36, 0.5, 0.62):
                for theirs in (0.0, 0.05, 0.12, 0.17):
                    for spoken in (0.48, 0.64, 0.8):
                        for gap in (0.24, 0.32, 0.4, 0.48, 0.6, 1.0):
                            with self.subTest(his=his, theirs=theirs, spoken=spoken, gap=gap, lately=lately):
                                whats = self.whats([(1.0, 0), (spoken, THEM), (gap, 0), (0.64, HIM), (3.0, 0)], said=said, voice=self.mixed(his, theirs), lately=lately and dict(lately))
                                self.assertNotIn(talkover.CUT, whats)

    def test_his_words_count_after_somebody_else_said_theirs(self):
        said = lambda clip: "Close the bridge. Turn the lamp off." if np.any(np.isclose(clip, THEM)) else "Turn the lamp off."
        for lately in (None, {"others": 0.0}):
            with self.subTest(lately=lately):
                self.assertEqual(self.whats([(1.0, 0), (0.64, THEM), (0.32, 0), (3.0, HIM)], said=said, voice=self.mixed(0.62, 0.05), lately=lately and dict(lately))[-1], talkover.CUT)

    def test_a_dip_is_cut_at_its_pauses_and_what_goes_on_long_into_pieces(self):
        def cut(*runs):
            speech = [each for long, each in runs for _ in range(long)]
            return [(piece.begin, round(piece.spoken_s / talkover.STEP_S), sorted(set(piece.voiced.astype(int).tolist())))
                    for piece in talkover.pieces([(np.full(talkover.FRAME, n, dtype=np.float32), each) for n, each in enumerate(speech)])]

        self.assertEqual(cut((3, False), (10, True), (5, False), (4, True), (8, False), (6, True), (3, False)),
                         [(2, 14, [*range(2, 14), *range(17, 23)]), (29, 6, list(range(29, 37)))])
        size = int(talkover.PIECE_S / talkover.STEP_S)
        self.assertEqual([piece[:2] for piece in cut((1, False), (size + 5, True))], [(0, size + 5)])
        self.assertEqual([piece[:2] for piece in cut((1, False), (3 * size, True), (4, False))], [(0, size + 1), (size + 2, size), (2 * size + 2, size - 1)])

    def test_two_voices_with_no_pause_between_them_are_told_apart(self):
        read = []
        watch = talkover.Watch(LevelVAD(), self.mixed(0.62, 0.05), lambda clip: read.append(clip) or "turn the lamp off", looks=Looks())
        size = int(talkover.PIECE_S / talkover.STEP_S)
        chunks = lambda level, count: [(np.full(talkover.FRAME, level, dtype=np.float32), True)] * count

        def look(*said):
            said = [each for run in said for each in run]
            return watch._look(np.concatenate([chunk for chunk, _ in said]), talkover.pieces(said), 20.0)

        self.assertEqual(look(chunks(HIM, 3 * size)).voice, talkover.HIS)
        read.clear()
        answered = look(chunks(HIM, 2 * size), chunks(THEM, size))
        self.assertEqual((answered.voice, answered.text, read), (None, "", []))
        read.clear()
        joined = look(chunks(THEM, size), chunks(HIM, 2 * size))
        self.assertEqual((joined.voice, joined.text, read), (None, "", []))
        pause = [(np.zeros(talkover.FRAME, dtype=np.float32), False)] * 8
        asked = look(chunks(THEM, size), pause, chunks(HIM, 2 * size))
        self.assertEqual(asked.voice, talkover.HIS)
        self.assertEqual(np.count_nonzero(np.isclose(read[-1], THEM)), 0)
        self.assertAlmostEqual(asked.since, 20.0 - (2 * size + 1) * talkover.STEP_S, places=3)
        self.assertAlmostEqual(asked.spoken_s, 2 * size * talkover.STEP_S, places=3)

    def test_his_own_line_with_a_pause_in_it_still_stops_him(self):
        for lately in (None, {"others": 0.0}):
            for gap in (0.24, 0.32, 0.4):
                with self.subTest(gap=gap, lately=lately):
                    self.assertEqual(self.whats([(1.0, 0), (0.64, HIM), (gap, 0), (3.0, HIM)], lately=lately and dict(lately))[-1], talkover.CUT)

    def test_a_no_of_somebody_else_right_after_a_yeah_of_his_is_not_his(self):
        said = lambda clip: "Yeah. No." if np.any(np.isclose(clip, THEM)) else "Yeah."
        for gap in (0.24, 0.32):
            with self.subTest(gap=gap):
                self.assertNotIn(talkover.CUT, self.whats([(1.0, 0), (0.4, HIM), (gap, 0), (0.4, THEM), (2.0, 0)], said=said, voice=self.mixed(0.6, 0.05)))

    def test_only_a_stop_of_an_untold_voice_is_kept_for_what_comes_next(self):
        for score, said, kept in ((0.27, "Stop.", True), (0.27, "Turn", False), (0.27, "Mm.", False), (0.27, "", False), (0.05, "Stop.", False)):
            with self.subTest(score=score, said=said):
                _, watch = self.run_on([(1.0, 0), (0.6, HIM), (1.0, 0)], said=said, voice=lambda clip: score)
                self.assertEqual(watch.before is not None, kept)
        watch.before = object()
        watch.skip(20.0, np.zeros(wake.CHUNK, dtype=np.float32))
        self.assertIsNone(watch.before)

    def test_a_stop_of_his_does_not_lend_his_voice_to_what_somebody_else_says(self):
        said = lambda clip: "They closed the bridge." if np.any(np.isclose(clip, THEM)) else "Stop."
        for gap in (0.6, 1.0, 2.0, 4.0):
            for theirs in (0.0, 0.12, 0.17):
                with self.subTest(gap=gap, theirs=theirs):
                    self.assertNotIn(talkover.CUT, self.whats([(1.0, 0), (0.6, HIM), (gap, 0), (3.0, THEM), (2.0, 0)], said=said, voice=self.mixed(0.27, theirs)))

    def test_a_reply_that_ends_in_a_dip_leaves_him_on_his_guard(self):
        def voice(clip):
            return talkover.SURE - 0.01 if np.any(clip > 0.4) else 0.2

        parts = [(1.0, 0), (0.4, COUGH), (1.0, 0), (1.5, HIM), (2.0, 0)]
        said = lambda clip: "turn the lamp off" if np.any(clip > 0.4) else ""
        self.assertEqual(self.whats(parts, said=said, voice=voice)[-1], talkover.CUT)
        self.assertNotIn(talkover.CUT, self.whats(parts, said=said, voice=voice, over_at=1.4))

    def test_what_ends_as_he_goes_quiet_does_not_put_him_on_his_guard(self):
        said = {"said": "Stop.", "voice": lambda clip: talkover.STOP_BAR + 0.02 if np.any(clip > 0.4) else 0.05}
        stops = lambda *parts: self.whats([(1.0, 0), *parts, (2.0, 0), (0.4, HIM), (3.0, 0)], **said)
        self.assertEqual(stops((0.35, THEM)), [talkover.HUSH, talkover.GO_ON, talkover.HUSH, talkover.CUT])
        self.assertEqual(stops((2.0, THEM)), [talkover.HUSH, talkover.GO_ON])

    def test_on_its_guard_a_pause_loses_nothing(self):
        for parts in ([(1.2, HIM), (0.4, 0), (2.0, HIM)], [(0.8, HIM), (3.0, 0)]):
            with self.subTest(parts=parts):
                self.assertEqual(self.whats([(1.0, 0), *parts], lately={"others": 5.0}, takes=0.35), [talkover.HUSH, talkover.CUT])
                self.assertEqual(self.whats([(1.0, 0), *parts], over_at=0.5, takes=0.35), [talkover.HUSH, talkover.CUT])
        self.assertEqual(self.whats([(1.0, 0), (0.5, HIM), (3.0, 0)], lately={"others": 5.0}), [])

    def test_a_stop_only_somewhat_his_waits_for_the_pause_after_it(self):
        barely = {"voice": lambda clip: talkover.STOP_BAR + 0.01, "said": "No."}
        events, _ = self.run_on([(1.0, 0), (0.5, HIM), (3.0, 0)], **barely)
        self.assertEqual([what for _, what, _ in events], [talkover.HUSH, talkover.CUT])
        self.assertGreater(events[1][0] - 1.5, talkover.PAUSE_S - 0.05)
        self.assertEqual(self.whats([(1.0, 0), (6.0, HIM)], **barely), [talkover.HUSH, talkover.GO_ON])
        for takes in np.arange(0.05, 1.0, 0.05):
            with self.subTest(takes=round(float(takes), 2)):
                self.assertEqual(self.whats([(1.0, 0), (0.6, HIM), (3.0, 0)], takes=float(takes), **barely), [talkover.HUSH, talkover.CUT])

    def test_the_voice_is_told_from_the_speech_alone(self):
        heard = []
        self.run_on([(1.0, 0), (0.4, HIM), (0.3, 0), (0.4, HIM), (3.0, 0)], said="", voice=lambda clip: heard.append(clip) or 0.2)
        for clip in heard:
            self.assertLess(np.mean(np.abs(clip) < 0.1), 0.35)
        self.assertGreater(max(np.count_nonzero(clip > 0.4) for clip in heard) / wake.RATE, 0.75)

    def test_a_small_pause_does_not_close_the_window_to_answer(self):
        def closes(*parts):
            watch = talkover.Watch(LevelVAD(), lambda clip: 0.2, lambda clip: "", looks=Looks())
            watch.after()
            return next((round(stamp - 10.0, 2) for stamp, block in blocks(*parts) if (watch.feed(stamp, block), stamp >= 12.0 and not watch.open(stamp - 12.0))[1]), None)

        self.assertLess(closes((6.0, 0)), 2.1)
        self.assertGreater(closes((1.7, 0), (0.5, HIM), (0.4, 0), (0.5, HIM), (3.0, 0)), 3.0)
        self.assertLess(closes((1.7, 0), (9.0, HIM)), 2.1 + talkover.OPEN_S)

    def test_a_stop_after_much_talk_needs_as_much_of_a_voice_as_that_talk(self):
        self.assertEqual(self.whats([(1.0, 0), (1.8, HIM), (3.0, 0)], said="No.", voice=lambda clip: talkover.STOP_BAR + (0.02 if len(clip) > 1.3 * talkover.RATE else -0.02)),
                         [talkover.HUSH, talkover.GO_ON])

    def test_a_stop_heard_is_kept_whatever_the_rest_of_the_block_holds(self):
        for takes in np.arange(0.2, 1.0, 0.016):
            with self.subTest(takes=round(float(takes), 3)):
                events, watch = self.run_on([(1.0, 0), (0.4, HIM), (3.0, 0)], said="Stop.", takes=float(takes))
                self.assertEqual([what for _, what, _ in events], [talkover.HUSH, talkover.CUT])
                self.assertEqual(watch.why, words.STOP)
                self.assertEqual(len(watch.taken()) % talkover.FRAME, len(watch.rest) % talkover.FRAME)

    def test_a_mic_that_stops_being_cleaned_does_not_keep_him_quiet(self):
        watch = talkover.Watch(LevelVAD(), lambda clip: 0.32, lambda clip: "turn the lamp off", looks=Looks())
        events = []
        for stamp, block in blocks((1.0, 0), (6.0, HIM)):
            due = watch.feed(stamp, block) if stamp < 11.6 else watch.skip(stamp, block)
            events += [(stamp, due)] if due else []
        self.assertEqual([due for _, due in events], [talkover.HUSH, talkover.GO_ON])
        self.assertLess(events[1][0], 12.4)
        self.assertFalse(np.any(watch.taken()))

    def test_talk_that_is_not_for_him_after_all_lets_him_go_on(self):
        _, watch = self.run_on([(1.0, 0), (0.4, HIM)])
        self.assertTrue(watch.his())
        self.assertEqual(watch.drop("dictating"), talkover.GO_ON)
        self.assertFalse(watch.his())
        self.assertIsNone(watch.drop("dictating"))

    def test_his_own_line_heard_back_does_not(self):
        self.assertEqual(self.whats([(1.0, 0), (1.2, HIM), (3.0, 0)], said="kettle is on and the hall lamp"), [talkover.HUSH, talkover.GO_ON])

    def test_a_look_that_never_comes_back_does_not_keep_him_quiet(self):
        events, _ = self.run_on([(1.0, 0), (2.0, HIM), (8.0, 0)], takes=100.0)
        self.assertEqual([(what, why) for _, what, why in events], [(talkover.HUSH, ""), (talkover.GO_ON, "too slow")])

    def test_after_two_dips_for_nothing_only_a_sure_voice_counts(self):
        cough = [(0.4, COUGH), (3.0, 0)]
        events = self.whats([(1.0, 0), *cough * 5], said="", voice=lambda clip: 0.2)
        self.assertEqual(events, [talkover.HUSH, talkover.GO_ON] * talkover.DIPS_MAX)

    def test_talk_to_somebody_else_never_stops_him(self):
        self.assertEqual(self.whats([(1.0, 0), (4.0, HIM)], away=lambda: True)[:2], [talkover.HUSH, talkover.GO_ON])

    def test_switched_off_it_hears_nothing(self):
        watch = talkover.Watch(LevelVAD(), sounds_like_him, lambda clip: "stop", looks=Looks())
        watch.off = True
        self.assertEqual({watch.feed(*each) for each in blocks((1.0, 0), (2.0, HIM))}, {None})

    def test_a_block_that_was_not_cleaned_starts_it_over(self):
        watch = talkover.Watch(LevelVAD(), sounds_like_him, lambda clip: "stop", looks=Looks())
        for n, (stamp, block) in enumerate(blocks((3.0, HIM))):
            self.assertIsNone(watch.skip(0.0, np.zeros(1)) if n % 2 else watch.feed(stamp, block))
        self.assertEqual(len(watch.taken()), 0)

    def test_after_the_reply_he_needs_a_sure_voice(self):
        self.assertEqual(self.whats([(1.0, 0), (4.0, HIM)], over_at=0.5), [talkover.HUSH, talkover.CUT])
        self.assertNotIn(talkover.CUT, self.whats([(1.0, 0), (4.0, HIM)], over_at=0.5, voice=lambda clip: talkover.SURE - 0.01))

    def test_on_its_guard_it_still_keeps_his_first_words_and_none_from_before_the_pause(self):
        events, watch = self.run_on([(1.0, THEM), (1.0, 0), (6.0, HIM)], lately={"others": 5.0})
        self.assertEqual([what for _, what, _ in events], [talkover.HUSH, talkover.CUT])
        self.assertLess(events[0][0] - 2.0, 1.6)
        self.assertLess(events[1][0] - 2.0, 2.2)
        clip = watch.taken()
        self.assertAlmostEqual(np.count_nonzero(clip > 0.4) / wake.RATE, events[1][0] - 2.0 + 0.08, delta=0.05)
        self.assertEqual(np.count_nonzero(np.isclose(clip, THEM)), 0)

    def test_the_shorter_it_is_the_less_is_sure(self):
        self.assertEqual(talkover.whose(0.41, 0.5), talkover.HIS)
        self.assertIsNone(talkover.whose(0.41, 0.9))
        self.assertIsNone(talkover.whose(0.48, 2.0))
        self.assertEqual(talkover.whose(0.51, 2.0), talkover.HIS)
        self.assertIsNone(talkover.whose(0.15, 0.5))
        self.assertEqual(talkover.whose(0.15, 2.0), talkover.OTHER)
        self.assertEqual(talkover.whose(talkover.SURE - 0.01, 0.9), talkover.HIS)
        self.assertIsNone(talkover.whose(talkover.SURE - 0.01, 0.9, sure=True))
        self.assertIsNone(talkover.whose(talkover.SURE + 0.01, 2.0, sure=True))
        self.assertIsNone(talkover.whose(None, 2.0))

    def test_threaded_looks_hand_the_answer_over_once_and_survive_an_error(self):
        looks = talkover.Threaded()
        for look, voice in ((lambda: talkover.Answer(talkover.HIS), talkover.HIS), (mock.Mock(side_effect=ValueError), None)):
            with mock.patch.object(talkover.log, "exception"):
                looks.start(look, 1.0)
                until, answer = time.monotonic() + 5, None
                while answer is None and time.monotonic() < until:
                    answer = looks.take(1.0)
                    time.sleep(0.002)
            self.assertEqual(answer.voice, voice)
            self.assertIsNone(looks.take(1.0))


    def test_the_answer_of_a_look_given_up_is_not_the_answer_to_the_next(self):
        looks, first, second = talkover.Threaded(), threading.Event(), threading.Event()
        looks.start(lambda: first.wait(5) and talkover.Answer(talkover.HIS), 1.0)
        looks.start(lambda: second.wait(5) and talkover.Answer(talkover.OTHER), 2.0)
        first.set()
        time.sleep(0.05)
        self.assertIsNone(looks.take(2.0))
        second.set()
        until, answer = time.monotonic() + 5, None
        while answer is None and time.monotonic() < until:
            answer = looks.take(2.0)
            time.sleep(0.002)
        self.assertEqual(answer.voice, talkover.OTHER)


class TestKnownWord(unittest.TestCase):
    """Once it is known how he says a word, that decides whether the word alone stops him."""

    def whats(self, known, said="Stop.", parts=((1.0, 0), (0.4, HIM), (3.0, 0)), voice=talkover.STOP_BAR + 0.02, lately=None):
        asked = []
        watch = talkover.Watch(LevelVAD(), lambda clip: voice, lambda clip: said, looks=Looks(), lately=lately,
                               known=lambda text, clip: asked.append((text, len(clip) / wake.RATE)) or (known(clip) if callable(known) else known))
        out = []
        for stamp, block in blocks(*parts):
            due = watch.feed(stamp, block)
            out += [due] if due else []
            if due == talkover.CUT:
                break
        return out, asked

    def test_it_decides_instead_of_the_general_bar(self):
        stopped, went_on = [talkover.HUSH, talkover.CUT], [talkover.HUSH, talkover.GO_ON]
        for known, voice, whats in ((None, talkover.STOP_BAR + 0.02, stopped), (None, talkover.STOP_BAR - 0.02, went_on),
                                    (True, talkover.STOP_BAR - 0.1, stopped), (False, talkover.STOP_BAR + 0.02, went_on)):
            with self.subTest(known=known, voice=voice):
                self.assertEqual(self.whats(known, voice=voice)[0], whats)

    def test_somebody_who_is_surely_another_is_never_asked_about(self):
        self.assertEqual(self.whats(True, voice=0.05), ([talkover.HUSH, talkover.GO_ON], []))

    def test_only_a_stop_alone_is_asked_about(self):
        for said in ("Yeah.", "No, the second train is slower than that.", ""):
            with self.subTest(said=said):
                self.assertEqual(self.whats(True, said=said), ([talkover.HUSH, talkover.GO_ON], []))
        self.assertEqual(self.whats(True, lately={"others": 5.0}), ([], []))

    def test_one_said_again_is_held_against_it_with_the_first(self):
        whats, asked = self.whats(lambda clip: len(clip) > 0.7 * wake.RATE, parts=[(1.0, 0), *[(0.4, HIM), (1.0, 0)] * 2])
        self.assertEqual(whats, [talkover.HUSH, talkover.GO_ON, talkover.HUSH, talkover.CUT])
        self.assertEqual(len(asked), 3)


class Store(unittest.TestCase):
    """The talkover folder in a temporary place. A voice is the direction of its print: HIS is his talk, and a word of
    his leans his way."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        rng = np.random.default_rng(3)
        self.unit = takes._unit
        self.his, self.word, self.other = (self.unit(rng.standard_normal(sum(takes.SIZES)).astype(np.float32)) for _ in range(3))
        self.rng = rng
        for where, name, value in ((voiceprint, "FOLDER", self.folder), (voiceprint, "embed", self.embed),
                                   (recordings, "DIR", self.folder / "turns"), (dictation, "load_index", lambda: {"clips": {}})):
            patch = mock.patch.object(where, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        for name, part in zip(voiceprint.MODELS, self.parts(self.his)):
            np.save(voiceprint.print_file(name), part)
            voiceprint.model(name).touch()
        takes._print.cache_clear()
        self.addCleanup(takes._print.cache_clear)

    def said(self, who=None, alike=1.0):
        return self.unit((self.his if who is None else who) * alike + 0.6 * self.word + 0.4 * self.unit(self.rng.standard_normal(sum(takes.SIZES)))).astype(np.float32)

    def parts(self, print_):
        return np.split(print_, np.cumsum(takes.SIZES)[:-1])

    def embed(self, clip, name="voice"):
        talk = clip[np.abs(clip) > 0.1]
        share = float(np.mean(np.isclose(talk, HIM, atol=0.01))) if len(talk) else 0.0
        word = len(talk) < 0.9 * wake.RATE
        who = self.unit(share * self.his + (1 - share) * self.other)
        return self.parts(self.said(who) if word else who)[voiceprint.MODELS.index(name)]


class TestTakes(Store):
    def test_a_word_alone_is_held_against_his_voice_without_any_takes(self):
        for text in ("Stop.", "Stop, stop!", "Wait.", "No, stop."):
            self.assertIs(takes.known(text, clip_of((0.4, HIM))), True, text)
            self.assertIs(takes.known(text, clip_of((0.4, THEM))), False, text)
        voiceprint.print_file("words").unlink()
        self.assertIsNone(takes.known("Stop.", clip_of((0.4, HIM))))

    def test_how_he_says_it_counts_from_three_on_and_for_that_word_alone(self):
        hoarse = self.unit(self.rng.standard_normal(sum(takes.SIZES)))
        said = lambda: self.unit(0.3 * self.his + 0.6 * self.word + hoarse + 0.5 * self.unit(self.rng.standard_normal(sum(takes.SIZES)))).astype(np.float32)
        score = lambda word: takes.score(said(), takes._his(word))
        before = score("stop")
        for n in range(takes.FEWEST):
            self.assertAlmostEqual(score("stop"), before, delta=0.2)
            self.assertEqual(takes.add("stop", [said()], time.time()), 1)
        self.assertGreater(score("stop"), before + 0.5)
        for word in ("no", None):
            self.assertAlmostEqual(score(word), before, delta=0.2)

    def test_only_prints_are_kept_and_for_nobody_else_to_read(self):
        takes.add("no", [self.said()], time.time())
        self.assertEqual([path.name for path in sorted(self.folder.iterdir())], ["his-words.npy", "his.npy", "voice.onnx", "words.npz", "words.onnx"])
        self.assertEqual(takes.path().stat().st_mode & 0o777, 0o600)
        with np.load(takes.path()) as held:
            self.assertEqual(sorted(held.files), ["at", "dictations", "prints", "since", "turns", "word"])
            self.assertEqual(held["prints"].shape, (1, sum(takes.SIZES)))

    def test_the_newest_stay_and_the_same_one_counts_once(self):
        prints = [self.said() for _ in range(takes.MOST + 4)]
        for n, found in enumerate(prints):
            takes.add("stop", [found], at=100.0 + n)
        takes.add("no", [prints[0]], at=1.0)
        self.assertEqual(takes.add("stop", [prints[-1]], at=999.0), 0)
        self.assertEqual(takes.summary(), {"fewest": takes.FEWEST, "words": {"stop": takes.MOST, "no": 1, "nej": 0}})
        self.assertEqual(min(at for word, at in zip(takes.Kept().word, takes.Kept().at) if word == "stop"), 104.0)

    def test_forgotten_is_gone_and_not_learned_again(self):
        takes.add("stop", [self.said() for _ in range(5)], time.time() - 1.0)
        learned, before = takes._his("stop"), time.time()
        takes.forget()
        self.assertGreater(float(np.max(np.abs(takes._his("stop") - learned))), 0.01)
        np.testing.assert_array_equal(takes._his("stop"), takes._his(None))
        self.assertEqual(sum(takes.summary()["words"].values()), 0)
        self.assertEqual(takes.add("stop", [self.said()], at=before - 1), 0)
        self.assertEqual(takes.add("stop", [self.said()], time.time()), 1)

    def test_a_forget_while_a_word_is_still_judged_drops_it(self):
        judged = lambda *args: takes.forget() or self.said()
        with mock.patch.object(takes, "his_opening", side_effect=judged):
            self.assertFalse(takes.learn(clip_of((0.4, HIM)), "Stop, the lamp.", time.time(), LevelVAD()))
        self.assertEqual(sum(takes.summary()["words"].values()), 0)

    def test_a_forget_while_the_print_is_made_is_not_undone_by_it(self):
        takes.add("stop", [self.said() for _ in range(5)], time.time() - 1.0)
        forget, against = threading.Thread(target=takes.forget), takes.against
        with mock.patch.object(takes, "against", side_effect=lambda *args: forget.start() or time.sleep(0.05) or against(*args)):
            takes._his("stop")
        forget.join(5)
        np.testing.assert_array_equal(takes._his("stop"), takes._his())

    def test_a_broken_file_starts_over_from_here(self):
        takes.add("no", [self.said()], time.time())
        whole = takes.path().read_bytes()
        for broken in (b"", b"not a file", whole[:200], whole[:-40]):
            takes.path().write_bytes(broken)
            with self.subTest(broken=len(broken)), self.assertLogs("diablo.talkover", "WARNING"):
                self.assertEqual(sum(takes.summary()["words"].values()), 0)
                self.assertEqual(takes.add("no", [self.said()], time.time() - 60.0), 0)
                self.assertEqual(takes.add("no", [self.said()], time.time()), 1)
                self.assertEqual(takes.summary()["words"]["no"], 1)
                takes.forget()

    def test_a_file_the_disk_does_not_give_is_left_alone(self):
        takes.add("stop", [self.said() for _ in range(5)], time.time())
        learned, own = takes._his("stop"), takes._his()
        takes._print.cache_clear()
        load = np.load
        with mock.patch.object(takes.np, "load", side_effect=lambda path: load(path if path != takes.path() else self.folder)):
            with self.assertLogs("diablo.talkover", "WARNING"):
                self.assertIsNone(takes.summary())
                np.testing.assert_array_equal(takes._his("stop"), own)
        np.testing.assert_array_equal(takes._his("stop"), learned)
        self.assertEqual(takes.summary()["words"]["stop"], 5)
        with mock.patch.object(takes.np, "load", side_effect=PermissionError):
            takes.forget()
        self.assertEqual(takes.summary()["words"]["stop"], 0)

    def test_a_line_said_before_a_forget_and_written_down_after_it_is_not_learned(self):
        clip = clip_of((0.3, 0), (0.4, HIM), (0.3, 0), (2.0, HIM))
        with mock.patch.object(takes, "own_vad", LevelVAD), mock.patch.object(takes, "following", return_value=True), mock.patch.dict(takes._on, caught=True):
            takes.forget()
            takes.heard(clip, "Stop, the other lamp.").join(5)
            recordings.keep(clip, "Stop, the other lamp.")
            self.assertEqual(takes.catch_up(), 0)
        self.assertEqual(takes.summary()["words"]["stop"], 0)

    def test_the_word_that_opens_a_recording_is_learned_when_the_rest_is_him(self):
        talk = (2.0, HIM)
        for text, parts, learned in (("Stop, the other lamp please.", ((0.3, 0), (0.4, HIM), (0.3, 0), talk), True),
                                     ("Nej, den anden.", ((0.3, 0), (0.4, HIM), (0.3, 0), talk), True),
                                     ("No.", ((0.3, 0), (0.4, HIM), (0.5, 0)), True),
                                     ("No, the other lamp please.", ((0.3, 0), (0.4, HIM), (0.3, 0), (2.0, THEM)), False),
                                     ("No, the other lamp please.", ((0.3, 0), (0.4, THEM), (0.3, 0), talk), False),
                                     ("No, the other lamp please.", ((0.3, 0), (0.4, HIM), (0.08, 0), talk), False),
                                     ("No, the other lamp please.", ((0.4, HIM), (0.3, 0), talk), False),
                                     ("Notes for today.", ((0.3, 0), (0.4, HIM), (0.3, 0), talk), False),
                                     ("The lamp, no, the other one.", ((0.3, 0), (0.4, HIM), (0.3, 0), talk), False)):
            with self.subTest(text=text, parts=parts):
                self.assertEqual(takes.learn(clip_of(*parts), text, time.time(), LevelVAD()), learned)

    def test_what_was_kept_is_gone_through_once(self):
        clip = clip_of((0.3, 0), (0.4, HIM), (0.3, 0), (2.0, HIM))
        with mock.patch.object(takes, "own_vad", LevelVAD):
            self.assertEqual(takes.catch_up(), 0)
            for text in ("Stop, the other lamp.", "The lamp please."):
                recordings.keep(clip, text)
                time.sleep(0.002)
            self.assertEqual(takes.catch_up(), 1)
            with mock.patch.object(wake, "read_wav", side_effect=AssertionError("read again")):
                self.assertEqual(takes.catch_up(), 0)

    def test_his_dictations_are_cleaned_as_the_mic_is(self):
        clip = clip_of((0.3, 0), (0.4, HIM), (0.3, 0), (2.0, HIM))
        entry = {"text": "No, the other lamp.", "voiced": 2.4, "voice": 0.9, "seconds": 3.0}
        clips = {"20260102-101500.wav": entry, "20260102-101600.wav": {**entry, "voice": 0.1}, "20260102-101700.wav": {**entry, "text": "The lamp."}}
        clean = mock.Mock(side_effect=lambda audio: audio)
        with (mock.patch.object(takes, "own_vad", LevelVAD), mock.patch.object(dictation, "load_index", return_value={"clips": clips}),
              mock.patch.object(wake, "read_wav", return_value=clip) as read, mock.patch("voice.denoise.clean", clean)):
            self.assertEqual(takes.catch_up(), 1)
            self.assertEqual(takes.catch_up(), 0)
        self.assertEqual(read.call_count, 1)
        self.assertEqual(clean.call_count, 1)

    def test_one_broken_recording_stops_nothing(self):
        clip = clip_of((0.3, 0), (0.4, HIM), (0.3, 0), (2.0, HIM))
        with mock.patch.object(takes, "own_vad", LevelVAD):
            for text in ("Stop, the other lamp.", "No, the other lamp."):
                kept = recordings.keep(clip, text)
                time.sleep(0.002)
            (recordings.DIR / f"{kept}.wav").write_bytes(b"")
            self.assertEqual(takes.catch_up(), 1)

    def test_the_newest_of_what_was_kept_are_enough(self):
        rows = [(float(n), "Stop, the lamp.", lambda n=n: n) for n in range(takes.MOST + 6)]
        judged = []
        with (mock.patch.object(takes, "own_vad", LevelVAD), mock.patch.object(takes, "_turns", lambda since: rows), mock.patch.object(takes, "_dictations", lambda since: []),
              mock.patch.object(takes, "learn", side_effect=lambda audio, *args: judged.append(audio) or True)):
            self.assertEqual(takes.catch_up(), takes.MOST)
            self.assertEqual(judged, list(range(takes.MOST + 5, 5, -1)))
            judged.clear()
            self.assertEqual(takes.catch_up(lambda: len(judged) < 2), 2)
        self.assertEqual(len(judged), 2)

    def said_to_him(self, text):
        recordings.keep(clip_of((0.3, 0), (0.4, HIM), (0.3, 0), (2.0, HIM)), text)
        time.sleep(0.002)
        for thread in [each for each in threading.enumerate() if each.name == "talk-over-take"]:
            thread.join(5)
        return takes.summary()["words"]

    def test_every_line_is_learned_from_while_the_switch_is_on(self):
        from voice.modules import talkover as module

        live = {"ears.talk_over": "0"}
        with mock.patch.object(takes, "own_vad", LevelVAD), mock.patch.object(recordings, "TOLD", []), mock.patch.object(voiceprint, "rest") as rest:
            self.addCleanup(takes.leave)
            module.start(SimpleNamespace(cfg={}, settings=lambda: dict(live))).join(5)
            rest.assert_called_once_with()
            self.assertEqual(self.said_to_him("Stop, the other lamp.")["stop"], 0)
            live["ears.talk_over"] = "1"
            self.assertEqual(self.said_to_him("The lamp please.")["stop"], 1)
            self.assertEqual(self.said_to_him("No, the other lamp.")["no"], 1)
            rest.reset_mock()
            live["ears.talk_over"] = "0"
            self.assertEqual(self.said_to_him("No, the lamp please.")["no"], 1)
            rest.assert_called_once_with()
            module.stop()
            self.assertEqual(self.said_to_him("Nej, den anden.")["nej"], 0)

    def test_a_recording_is_kept_whatever_becomes_of_it(self):
        with mock.patch.object(recordings, "TOLD", [mock.Mock(side_effect=RuntimeError)]), self.assertLogs("diablo.recordings", "ERROR"):
            self.assertIsNotNone(recordings.keep(clip_of((0.4, HIM)), "Stop."))


class TestTeach(Store):
    def teach(self, *parts, **kw):
        mic = ScriptMic(*parts)
        now = [0.0]
        mic.read = lambda timeout=1.0, read=mic.read: read(timeout)
        speaker = mock.Mock()
        speaker.say.return_value = ("done", None, None)
        with (mock.patch.object(ears_train.time, "monotonic", lambda: 0.0), mock.patch("voice.speakers._playerctl", return_value=""),
              mock.patch.object(teach.chime, "play")):
            step = teach.Teach({}, mic, SimpleNamespace(get=dict), vad=LevelVAD(), speaker=speaker, **kw).start()
            step.thread.join(30)
        return step.snapshot(), [call.args[0] for call in speaker.say.call_args_list]

    def test_both_words_said_a_few_times_are_learned_and_no_sound_is_kept(self):
        word = [(0.4, HIM), (0.5, 0)]
        state, said = self.teach((0.5, 0), *word * teach.TIMES, (1.5, 0), *word * teach.TIMES, (1.5, 0))
        self.assertEqual((state["stage"], state["active"], state["word"]), ("done", False, "stops"), state["error"])
        self.assertEqual(said, [*(ask for _, ask in teach.ASKS), teach.LEARNED])
        self.assertEqual(takes.summary()["words"], {"stop": teach.TIMES, "no": teach.TIMES, "nej": 0})
        self.assertEqual(sorted(path.name for path in self.folder.rglob("*")), ["his-words.npy", "his.npy", "voice.onnx", "words.npz", "words.onnx"])

    def test_a_voice_that_is_not_surely_his_teaches_nothing(self):
        with mock.patch.object(takes, "is_his", side_effect=[True, True, False, False] * 8):
            word = [(0.4, HIM), (0.5, 0)]
            self.teach((0.5, 0), *word * teach.TIMES, (1.5, 0), *word * teach.TIMES, (1.5, 0))
        self.assertEqual(sum(takes.summary()["words"].values()), 0)

    def test_somebody_talking_between_his_words_teaches_nothing(self):
        both = [(0.4, HIM), (0.5, 0), (0.4, THEM), (0.5, 0)]
        found = takes.said_again(clip_of((0.5, 0), *both * 7, (0.4, HIM), (0.5, 0)), LevelVAD())
        self.assertEqual([each is not None for each, _ in found], [True, False] * 7 + [True])

    def test_what_is_forgotten_during_the_step_stays_forgotten(self):
        with mock.patch.object(teach.takes, "own_vad", LevelVAD), mock.patch.object(takes, "said_again", side_effect=lambda *args: takes.forget() or [(self.said(), 0.4)] * 4):
            word = [(0.4, HIM), (0.5, 0)]
            self.teach((0.5, 0), *word * teach.TIMES, (1.5, 0), *word * teach.TIMES, (1.5, 0))
        self.assertEqual(sum(takes.summary()["words"].values()), 0)

    def test_a_disk_that_does_not_save_is_told_in_plain_words(self):
        with mock.patch.object(takes, "add", side_effect=PermissionError("words.npz")), self.assertLogs("diablo.talkover", "WARNING"):
            state, _ = self.teach((0.5, 0), *[(0.4, HIM), (0.5, 0)] * teach.TIMES, (1.5, 0))
        self.assertEqual((state["stage"], state["error"]), ("failed", teach.UNSAVED))

    def test_somebody_else_saying_them_teaches_nothing(self):
        state, said = self.teach((0.5, 0), *[(0.4, THEM), (0.5, 0)] * (2 * teach.TIMES + 2), (1.5, 0))
        self.assertEqual(sum(takes.summary()["words"].values()), 0)


class TestWords(unittest.TestCase):
    def test_what_counts(self):
        for said, kind in (("Stop.", words.STOP), ("No, the other one.", words.STOP), ("Okay, stop.", words.STOP), ("Vent lige.", words.STOP),
                           ("Hold on a second.", words.STOP), ("Yeah.", words.BACK), ("Mm-hmm, okay.", words.BACK), ("Ja, præcis.", words.BACK),
                           ("Turn the lamp off.", words.WORDS), ("Yeah, but what about the lamp?", words.WORDS), ("Now what?", words.WORDS),
                           ("", words.NONE), ("...", words.NONE)):
            with self.subTest(said=said):
                self.assertEqual(words.kind(said, LINE), kind)

    def test_his_own_line_is_nothing_but_a_word_of_it_is(self):
        self.assertEqual(words.kind("The kettle is on and the hall", LINE), words.NONE)
        self.assertEqual(words.kind("Is the kettle still warm enough for tea?", LINE), words.WORDS)
        self.assertEqual(words.kind("cattle is on and the hall lamp", LINE), words.NONE)
        self.assertEqual(words.kind("The hall lamp?", LINE), words.WORDS)
        self.assertEqual(words.kind("Turn the hall lamp off.", LINE), words.WORDS)

    def test_a_bare_stop(self):
        for said in ("Stop.", "No, stop.", "Okay, stop it.", "Wait."):
            self.assertTrue(words.only_stop(said), said)
        for said in ("Stop the music.", "No, the other one.", "Yeah.", ""):
            self.assertFalse(words.only_stop(said), said)
        self.assertTrue(words.waits("Wait."))
        self.assertTrue(words.waits("No, no."))
        self.assertFalse(words.waits("Stop."))


class TestVoice(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(voiceprint, "FOLDER", Path(folder.name))
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_features_are_a_filterbank_about_its_mean(self):
        t = np.arange(16000) / 16000
        found = voiceprint.features(0.3 * np.sin(2 * np.pi * 440 * t) * np.linspace(0.1, 1.0, 16000))
        self.assertEqual(found.shape, (98, 80))
        np.testing.assert_allclose(found.mean(axis=0), 0.0, atol=1e-3)
        weights, _ = voiceprint._filters()
        loudest = np.abs(np.fft.rfft(np.sin(2 * np.pi * 440 * t[:512]))) @ weights
        self.assertIn(int(np.argmax(loudest)), (13, 14))

    def test_too_short_is_nobody(self):
        self.assertIsNone(voiceprint.embed(np.zeros(1600, dtype=np.float32)))

    def test_his_prints_are_made_once_there_is_enough_to_go_by(self):
        self.assertIsNone(voiceprint.his())
        prints = [np.array([1.0, 0.1 * (n % 3 - 1), 0.0]) for n in range(20)] + [np.array([0.0, 0.0, 1.0])]
        with mock.patch.object(voiceprint, "RATE", 5), mock.patch.object(voiceprint, "embed", side_effect=lambda clip, name: clip if name == "voice" else clip[::-1]):
            self.assertEqual(voiceprint.enrol(prints[:5]), 0)
            self.assertEqual(voiceprint.missing(), [])
            voiceprint.model("voice").touch()
            self.assertEqual(voiceprint.missing(), ["voice"])
            voiceprint.model("words").touch()
            self.assertEqual(voiceprint.missing(), ["voice", "words"])
            self.assertFalse(voiceprint.ready())
            self.assertEqual(voiceprint.enrol(prints), 21)
            self.assertEqual(voiceprint.missing(), [])
            self.assertGreater(float(voiceprint.his()[0]), 0.99)
            self.assertGreater(float(voiceprint.his("words")[2]), 0.99)
            self.assertTrue(voiceprint.ready())
            self.assertEqual(sorted(path.name for path in voiceprint.FOLDER.glob("his*")), ["his-words.npy", "his.npy"])
            kept = voiceprint.print_file().read_bytes()
            voiceprint.print_file("words").unlink()
            self.assertEqual(voiceprint.enrol([np.array([0.0, 1.0, 0.5])] * 12, voiceprint.missing()), 12)
            self.assertEqual(voiceprint.print_file().read_bytes(), kept)


class FakeSpeaker:
    speaking = True

    def __init__(self, play_s, line=LINE, lines=None):
        self.play_s, self.line, self.lines, self.playing = play_s, line, lines or [], line
        self.stopped = threading.Event()
        self.quiet = []

    def fetch_face(self, words, cfg, eyes_wait=None):
        return b"wav", {}

    def prime(self):
        pass

    def _speak(self, wavs, interruptible, cfg=None, on_heard=None, on_done=None):
        self.stopped.wait(self.play_s)

    def stop_now(self):
        self.stopped.set()
        return True

    def cut_clips(self):
        return False

    def hush(self):
        self.quiet.append("hush")

    def go_on(self):
        self.quiet.append("go on")


class ScriptMic:
    """The parts, then silence, a block every few milliseconds."""

    def __init__(self, *parts, cleaned=True):
        self.left, self.clean, self.drained = collections.deque(blocks(*parts, start=0.08)), cleaned, 0
        self.t = 0.0

    def read(self, timeout=1.0):
        time.sleep(0.002)
        self.t += 0.08
        return self.left.popleft() if self.left else (self.t, np.zeros(wake.CHUNK, dtype=np.float32))

    def drain(self):
        self.drained += 1

    def cleaned(self, stamp):
        return self.clean


class Deaf:
    threshold, word, last = 0.97, "diablo", 0.0

    def feed(self, chunk):
        return False

    def reset(self):
        pass


def watch_of(said, voice=sounds_like_him):
    return talkover.Watch(LevelVAD(), voice, lambda clip: said, line=lambda: LINE, looks=Looks())


class TestTheReply(unittest.TestCase):
    def setUp(self):
        self.gate, self.room = ownsound.OwnSound(), SimpleNamespace(cleaned=lambda stamp: False)
        self.gate.open(at=0.0)
        for patch in (mock.patch.object(ownsound, "GATE", self.gate), mock.patch.dict(ears.OVER, said=None, after=None, until=0.0, dictation=None)):
            patch.start()
            self.addCleanup(patch.stop)

    def reply(self, *parts, said="Turn the lamp off.", voice=sounds_like_him, play_s=0.6, cleaned=True, tl=None):
        self.speaker, self.mic = FakeSpeaker(play_s), ScriptMic(*parts, cleaned=cleaned)
        return ears.speak_until_named(self.mic, self.speaker, "words", {}, Deaf(), None, tl, over=watch_of(said, voice))

    def test_talking_over_him_stops_the_reply_and_keeps_his_words(self):
        tl = timeline.Timeline("wake")
        tl.note(client_id="ears-1")
        with mock.patch.object(ears.hubclient, "report_cut") as report:
            self.assertTrue(self.reply((0.5, 0), (4.0, HIM), play_s=5.0, tl=tl))
        self.assertTrue(self.speaker.stopped.is_set())
        self.assertEqual(self.speaker.quiet, ["hush"])
        self.assertTrue(tl.info["cut_off"])
        report.assert_called_once()
        said = ears.take_over()
        self.assertIs(said["tl"], tl)
        self.assertGreater(np.count_nonzero(np.abs(said["audio"]) > 0.1), 0.5 * wake.RATE)
        self.assertIsNone(ears.take_over())

    def test_a_cough_makes_him_quiet_for_a_moment_and_he_goes_on(self):
        self.assertFalse(self.reply((0.5, 0), (0.4, COUGH), said="", voice=lambda clip: 0.2))
        self.assertEqual(self.speaker.quiet, ["hush", "go on"])
        self.assertIsNone(ears.take_over())

    def test_a_mic_that_could_not_be_cleaned_hears_nothing(self):
        self.assertFalse(self.reply((0.5, 0), (4.0, HIM), cleaned=False))
        self.assertEqual(self.speaker.quiet, [])

    def test_his_dictation_into_another_window_is_not_for_him(self):
        ears.OVER["dictation"] = SimpleNamespace(busy=lambda: True)
        self.assertFalse(self.reply((0.5, 0), (4.0, HIM)))
        self.assertEqual(self.speaker.quiet, [])

    def test_a_dictation_noticed_after_he_went_quiet_lets_him_go_on(self):
        busy = iter([False] * 10)
        ears.OVER["dictation"] = SimpleNamespace(busy=lambda: next(busy, True))
        self.assertFalse(self.reply((0.4, 0), (4.0, HIM)))
        self.assertEqual(self.speaker.quiet, ["hush", "go on"])
        self.assertIsNone(ears.take_over())

    def test_words_too_old_are_let_go(self):
        ears.OVER["said"] = {"at": time.monotonic() - ears.OVER_FRESH_S - 1}
        self.assertIsNone(ears.take_over())

    def test_he_can_answer_a_reply_that_just_ended(self):
        self.gate.close(self.gate.open(at=0.0), at=0.0)
        tl = timeline.Timeline("background")
        self.assertFalse(self.reply((0.5, 0), tl=tl))
        self.assertIsNotNone(ears.OVER["after"])
        ears.OVER["until"] = 24.0
        with mock.patch.dict(ears.SPEAKER, speaker=self.speaker), mock.patch.object(ownsound, "gated", return_value=False):
            found = [ears.after_reply(self.room, stamp, block, {}) for stamp, block in blocks((0.5, 0), (4.0, HIM), start=20.0)]
        said = next(each for each in found if each is not None)
        self.assertIs(said["tl"], tl)
        self.assertEqual(self.speaker.quiet, [])
        self.assertIsNone(ears.OVER["after"])

    def test_an_answer_that_begins_on_the_last_word_keeps_its_start(self):
        for cleaned, whole in ((True, True), (False, False)):
            with self.subTest(cleaned=cleaned):
                over = watch_of("Turn the lamp off.")
                self.room.cleaned = lambda stamp: cleaned
                parts = blocks((0.8, 0), (3.5, HIM), start=20.0)
                for stamp, block in parts[:11]:
                    over.feed(stamp, block)
                ears.keep_listening(over)
                ears.OVER["until"] = 30.0
                with mock.patch.dict(ears.SPEAKER, speaker=None), mock.patch.object(ownsound, "gated", side_effect=lambda cfg, at: at < parts[16][0]):
                    said = next(got for got in (ears.after_reply(self.room, *part, {}) for part in parts[11:]) if got is not None)
                loud = np.flatnonzero(np.abs(said["audio"]) > 0.1)
                self.assertEqual(bool(loud[0] > 0.2 * wake.RATE), whole)

    def test_a_few_seconds_later_he_needs_the_name_again(self):
        self.assertFalse(self.reply((0.5, 0)))
        ears.OVER["until"] = 24.0
        with mock.patch.dict(ears.SPEAKER, speaker=self.speaker), mock.patch.object(ownsound, "gated", return_value=False):
            found = [ears.after_reply(self.room, stamp, block, {}) for stamp, block in blocks((4.5, 0), (4.0, HIM), start=20.0)]
        self.assertEqual(set(found), {None})
        self.assertIsNone(ears.OVER["after"])

    def test_somebody_who_keeps_talking_does_not_keep_the_window_open(self):
        over = watch_of("Turn the lamp off.")
        over.after()
        ears.OVER.update(after=over, until=22.0)
        open_until = 0.0
        with mock.patch.dict(ears.SPEAKER, speaker=None), mock.patch.object(ownsound, "gated", return_value=False):
            for stamp, block in blocks((12.0, THEM), start=20.0):
                self.assertIsNone(ears.after_reply(self.room, stamp, block, {}))
                open_until = stamp if ears.OVER["after"] is not None else open_until
        self.assertLess(open_until, 22.0 + talkover.OPEN_S + 0.1)

    def test_he_is_heard_out_when_he_began_just_before_it_closed(self):
        over = watch_of("Turn the lamp off.")
        over.after()
        ears.OVER.update(after=over, until=22.0)
        with mock.patch.dict(ears.SPEAKER, speaker=None), mock.patch.object(ownsound, "gated", return_value=False):
            found = [ears.after_reply(self.room, stamp, block, {}) for stamp, block in blocks((1.5, 0), (5.0, HIM), start=20.0)]
        self.assertEqual(sum(each is not None for each in found), 1)

    def test_only_with_the_part_on_and_the_setting_and_the_name_cut(self):
        made = object()
        for on, cfg, want in ((True, {"ears.talk_over": "1"}, made), (False, {"ears.talk_over": "1"}, None), (True, {"ears.talk_over": "0"}, None),
                              (True, {"ears.talk_over": "1", "ears.barge": "0"}, None)):
            with self.subTest(on=on, cfg=cfg), mock.patch.object(modules, "on", return_value=on), \
                    mock.patch.object(talkover, "watch", return_value=made):
                self.assertIs(ears.watch_over(cfg, self), want)

    def test_his_own_voice_let_through_by_the_canceller_is_asked_of_the_mic(self):
        for mic, want in ((SimpleNamespace(echo=mock.Mock(own=lambda clip: clip == "his")), True), (SimpleNamespace(echo=mock.Mock(own=lambda clip: False)), False),
                          (SimpleNamespace(echo=None), False), (SimpleNamespace(), False)):
            with self.subTest(want=want), mock.patch.object(modules, "on", return_value=True), mock.patch.object(talkover, "watch") as made:
                ears.over_reply({"ears.talk_over": "1"}, None, mic)
                self.assertIs(made.call_args.kwargs["own"]("his"), want)

    def test_a_practice_talk_needs_the_name(self):
        desk = ears.PracticeDesk(None, mock.Mock(get=lambda: {"ears.talk_over": "1", "ears.barge": "1"}), None, None)
        with mock.patch.object(modules, "on", return_value=True), mock.patch.object(talkover, "watch") as made:
            self.assertEqual(ears.over_reply(desk.cfg(), None), {})
        made.assert_not_called()
        self.assertEqual(desk.cfg()["ears.barge"], "1")

    def test_a_watch_that_cannot_be_made_leaves_the_name(self):
        with mock.patch.object(modules, "on", return_value=True), mock.patch.object(talkover, "watch", side_effect=OSError), \
                mock.patch.object(ears.log, "exception"):
            self.assertEqual(ears.over_reply({"ears.talk_over": "1"}, None), {})


class TestTheMaking(unittest.TestCase):
    def test_no_print_no_watch(self):
        with mock.patch.object(voiceprint, "his", return_value=None):
            self.assertIsNone(talkover.watch({}, lambda clip: ""))

    def test_it_hears_nothing_until_it_is_known_he_is_not_among_people(self):
        for away in (True, False):
            asked = threading.Event()
            with mock.patch.object(voiceprint, "his", return_value=np.ones(4)), mock.patch.dict(talkover._kept, vad=LevelVAD()):
                watch = talkover.watch({}, lambda clip: "", away=lambda away=away: asked.wait(5) and away)
                self.assertTrue(watch.off)
                asked.set()
                until = time.monotonic() + 5
                while watch.off != away and time.monotonic() < until:
                    time.sleep(0.002)
            self.assertEqual(watch.off, away)


class Over(Exception):
    pass


class Mic(ScriptMic):
    overflows, clean = 0, False

    def __init__(self, *parts, start):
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
        self.left = []


class TestTheNextLine(unittest.TestCase):
    """What he said over the reply opens the next line."""

    def setUp(self):
        self.sent, self.words = [], "Turn the hall lamp off."
        fixed = [(ears, "PENDING", burst.Burst()), (ears, "GOING", goeson.Watch()), (ears, "REPORT", None), (ownsound, "GATE", ownsound.OwnSound())]
        mute = ["set_state", "recordings", "hears", "thinking_changed", "heard_line", "live_words"]
        patches = [mock.patch.object(*each) for each in fixed] + [mock.patch.object(ears, name) for name in mute]
        self.chime = mock.patch.object(ears, "chime").start()
        self.addCleanup(mock.patch.stopall)
        self.chime.seconds.return_value = 0.2
        patches += [
            mock.patch.dict(ears.OVER, said=None, after=None, until=0.0, dictation=None),
            mock.patch.object(ears.feedback, "thinking"), mock.patch.object(ears.feedback, "back"), mock.patch.object(ears.speakers, "Hold"),
            mock.patch.object(ears, "tour_line", return_value=None), mock.patch.object(ears, "card_line", return_value=None),
            mock.patch.object(ears.surroundings, "Snapshot", return_value=mock.Mock(get=lambda: ([], None), desktop=None)),
            mock.patch.object(ears, "beat_for"), mock.patch.object(ears.duck.DUCK, "calls", return_value=set()),
            mock.patch.object(ears.timeline.Timeline, "save"),
            mock.patch.object(ears, "own_voice", side_effect=lambda *a, **k: ownvoice.Judge(lambda *b, **c: True, background=False)),
            mock.patch.object(ears, "talk_ok", side_effect=self.talk_ok),
            mock.patch.object(ears, "transcribe", side_effect=self.transcribe),
            mock.patch.object(ears, "local_line", return_value=None), mock.patch.object(ears, "early_read", return_value=None),
            mock.patch.object(ears, "answer_or_background", side_effect=self.answer),
            mock.patch.object(ears, "control", return_value={"failed": True}), mock.patch.object(ears, "note_control"),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.slacks, self.clips = [], []

    def talk_ok(self, audio, cfg, slack=0.0):
        self.slacks.append(slack)
        return True, 0.8

    def transcribe(self, clip, *args, **kwargs):
        self.clips.append(clip)
        return self.words

    def answer(self, *args, **kwargs):
        self.sent.append(self.words)

    def said(self, seconds=1.0, tl=None, audio=True):
        lead = np.concatenate([np.zeros(wake.RATE // 2, dtype=np.float32), np.full(int(seconds * wake.RATE), HIM, dtype=np.float32)])
        return {"audio": lead if audio else None, "until": 12.0, "tl": tl, "why": "words", "at": time.monotonic()}

    def turn(self, *parts, said=None, words=None):
        self.words = self.words if words is None else words
        tl = timeline.Timeline("talked over")
        got = ears.turn(Mic(*parts, (12.0, 0), start=12.08), mock.Mock(get=dict), mock.Mock(line="", lines=[]), LevelVAD(), tl=tl, said=said or self.said())
        return got, tl

    def test_his_first_words_are_in_it_and_no_chime_opens_it(self):
        _, tl = self.turn((1.0, HIM))
        self.assertEqual(self.sent, ["Turn the hall lamp off."])
        self.assertGreater(max(np.count_nonzero(clip > 0.4) for clip in self.clips), 1.9 * wake.RATE)
        self.assertNotIn("listen", [call.args[0] for call in self.chime.play.call_args_list])
        self.assertEqual(tl.info["over_reply"], "words")
        self.assertEqual(self.slacks[-1], ears.BARGE_SLACK)

    def test_a_bare_stop_only_stops(self):
        got, tl = self.turn(words="Stop.")
        self.assertFalse(got)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.chime.play.call_args_list, [])
        self.assertEqual(tl.info["outcome"], "stopped")
        self.assertIsNone(ears.take_over())

    def test_the_answer_goes_to_the_one_who_spoke(self):
        tl = timeline.Timeline("background")
        tl.note(persona="milim")
        with mock.patch.dict(ears.ADDRESSED, persona="diablo"):
            _, got = self.turn((1.0, HIM), said=self.said(tl=tl))
        self.assertEqual(got.info["persona"], "milim")

    def test_a_bare_live_over_a_reply_opens_no_live_session(self):
        with mock.patch.object(modules, "on", return_value=True), mock.patch.object(ears.livedesk, "wanted", return_value=False) as wanted:
            self.turn(words="Alive.")
        self.assertEqual({call.kwargs["named"] for call in wanted.call_args_list}, {False})

    def test_after_a_wait_he_is_listened_to_without_a_sound(self):
        got, _ = self.turn(words="Wait.")
        self.assertIs(got, True)
        said = ears.take_over()
        self.assertIsNone(said["audio"])
        self.turn((2.0, 0), (1.5, HIM), said={**said, "until": 12.0}, words="Turn the hall lamp off.")
        self.assertEqual(self.sent, ["Turn the hall lamp off."])
        self.assertNotIn("listen", [call.args[0] for call in self.chime.play.call_args_list])

    def test_a_wait_and_then_nothing_ends_without_a_sound(self):
        with mock.patch.object(ears, "WAIT_S", 0.0):
            got, tl = self.turn(said=self.said(audio=False))
        self.assertFalse(got)
        self.assertEqual(self.chime.play.call_args_list, [])

    def test_noise_ends_it_without_a_sound(self):
        got, tl = self.turn(words="")
        self.assertFalse(got)
        self.assertNotIn("never", [call.args[0] for call in self.chime.play.call_args_list])
        self.assertEqual(self.sent, [])

    def test_the_turn_after_the_cut_takes_what_he_said_and_drops_nothing(self):
        waiting = self.said()
        ears.OVER["said"] = waiting
        mic = mock.Mock()
        with mock.patch.object(ears, "timed_turn", return_value=None) as turn, mock.patch.object(ears, "again", side_effect=[(True, None), (False, None)]):
            ears.carry_on(True, mic, mock.Mock(get=dict), mock.Mock(), None, Deaf(), None)
        self.assertIs(turn.call_args.kwargs["said"], waiting)
        mic.drain.assert_not_called()

    def test_the_question_he_heard_is_the_one_he_answers(self):
        lines = [(1, "Milk is out."), (2, "Shall I put it on the list?")]
        for heard, want in ((["Milk is out.", "Shall I put it on the list?"], True), (["Milk is out."], False)):
            with self.subTest(heard=heard), mock.patch.object(ears, "REPLY_LINES", lines), mock.patch.object(ears, "hold_question") as hold, \
                    mock.patch.object(ears.captions, "words_heard", return_value=heard):
                self.assertEqual(ears.heard_asking("diablo"), want)
                self.assertEqual(hold.called, want)

    def test_speech_control_keeps_what_he_said_over_a_reply(self):
        got = ears.loop_turn(Mic((1.0, HIM), (12.0, 0), start=12.08), mock.Mock(get=dict), mock.Mock(line="", lines=[]), LevelVAD(), said=self.said())
        self.assertTrue(got)
        self.assertGreater(max(np.count_nonzero(clip > 0.4) for clip in self.clips), 1.9 * wake.RATE)
        self.assertEqual(self.slacks[-1], ears.BARGE_SLACK)
        self.assertEqual(ears.own_voice.call_args.args[2], ears.BARGE_SLACK)
        self.words = "Stop."
        self.sent.clear()
        self.assertTrue(ears.loop_turn(Mic((12.0, 0), start=12.08), mock.Mock(get=dict), mock.Mock(line="", lines=[]), LevelVAD(), said=self.said()))
        self.assertEqual(self.sent, [])


class TestTheLoop(unittest.TestCase):
    def test_a_reply_just_ended_is_answered_without_the_name(self):
        controller = SimpleNamespace(session=None, handover=lambda: None, autolearn=lambda: None, playing=lambda: False)
        over = watch_of("Turn the hall lamp off.")
        over.after()
        detector = mock.Mock(stale=lambda: False, feed=lambda chunk: False, word="diablo", last=0.0, threshold=0.97, thresholds={"diablo": 0.97}, scores={"diablo": 0.0})
        mic = Mic((0.5, 0), (4.0, HIM), (2.0, 0), start=10.08)
        with mock.patch.dict(ears.OVER, said=None, after=over, until=14.0), mock.patch.object(ears, "timed_turn", return_value=None) as turn, \
                mock.patch.object(ears, "listening", lambda: True), mock.patch.object(ears.Ambient, "feed", lambda *a: None), \
                mock.patch.object(ears, "REPORT", None), mock.patch.object(ears, "PENDING", burst.Burst()), mock.patch.object(ears, "GOING", goeson.Watch()), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears, "hears"), mock.patch.object(ownsound, "GATE", ownsound.OwnSound()), \
                mock.patch.object(ears.duck.DUCK, "calls", return_value=set()), self.assertRaises(Over):
            ears.loop(mic, SimpleNamespace(get=dict), mock.Mock(), LevelVAD(), controller, {"detector": detector, "tap": None}, lambda: None, mock.Mock(), {},
                      SimpleNamespace(busy=lambda: False))
        turn.assert_called_once()
        self.assertGreater(len(turn.call_args.kwargs["said"]["audio"]), wake.RATE)


if __name__ == "__main__":
    unittest.main()

import queue
import tempfile
import threading
import time
import unittest
from unittest import mock
from pathlib import Path

import numpy as np

from voice import chime, ears, floor, timeline, wake


class TestChime(unittest.TestCase):
    def test_sounds_are_short_soft_and_distinct(self):
        listen, done = chime.render("listen"), chime.render("done")
        for sound in (listen, done, chime.render("never")):
            self.assertLess(len(sound) / chime.RATE, 0.8)
            self.assertLessEqual(np.max(np.abs(sound)), chime.LEVEL + 1e-6)
        # Listening rises and done falls: the first 50 ms carry the lower and higher note.
        head = int(0.05 * chime.RATE)
        def pitch(x):
            spectrum = np.abs(np.fft.rfft(x[:head] * np.hanning(head)))
            return np.argmax(spectrum) * chime.RATE / head
        self.assertLess(pitch(listen), pitch(done))

    def test_no_click_at_the_start(self):
        self.assertLess(abs(chime.render("listen")[0]), 1e-3)


class TestTrim(unittest.TestCase):
    def test_finds_the_word_in_silence(self):
        audio = np.zeros(wake.RATE * 2, dtype=np.float32)
        audio[16000:24000] = 0.3 * np.sin(np.arange(8000) / 5)
        word = wake.trim(audio)
        self.assertGreater(len(word), 8000)
        self.assertLess(len(word), 8000 + 2 * int(0.08 * wake.RATE) + 400)

    def test_silence_is_empty(self):
        self.assertEqual(len(wake.trim(np.zeros(16000, dtype=np.float32))), 0)


class TestPlace(unittest.TestCase):
    def test_clip_is_two_seconds_and_ends_with_the_word(self):
        rng = np.random.default_rng(0)
        word = 0.3 * np.sin(np.arange(9000) / 4).astype(np.float32)
        clip = wake.place(word, rng, end_gap=0.1)
        self.assertEqual(len(clip), int(wake.CLIP_S * wake.RATE))
        tail = clip[-int(0.1 * wake.RATE):]
        body = clip[-int(0.5 * wake.RATE): -int(0.12 * wake.RATE)]
        self.assertGreater(np.std(body), np.std(tail))


class TestFiring(unittest.TestCase):
    def test_one_frame_over_never_fires(self):
        self.assertEqual(wake.count_fires([0.1, 0.9, 0.1, 0.9, 0.1], 0.5), 0)

    def test_two_frames_fire_once_then_refractory(self):
        scores = [0.9] * 10 + [0.0] * 30 + [0.9, 0.9]
        self.assertEqual(wake.count_fires(scores, 0.5), 2)
        self.assertEqual(wake.count_fires([0.9] * 20, 0.5), 1)

    def test_peak_run_is_the_highest_threshold_that_still_fires(self):
        scores = np.array([0.2, 0.7, 0.6, 0.95, 0.1])
        peak = wake._peak_run(scores)
        self.assertAlmostEqual(peak, 0.6)
        self.assertEqual(wake.count_fires(scores, peak), 1)
        self.assertEqual(wake.count_fires(scores, peak + 1e-6), 0)

    def test_stream_windows_slide_one_frame(self):
        frames = np.arange(20 * 96, dtype=np.float32).reshape(20, 96)
        win = wake.stream_windows(frames)
        self.assertEqual(win.shape, (5, 16, 96))
        np.testing.assert_array_equal(win[1], frames[1:17])


class FakeMic:
    def __init__(self, blocks):
        self.blocks = list(blocks)

    def read(self, timeout=1.0):
        if not self.blocks:
            raise AssertionError("record read past the end")
        return self.blocks.pop(0)


class FakeVAD:
    """Speech when the 512 sample piece is loud."""

    def reset(self):
        pass

    def prob(self, chunk):
        return 1.0 if np.max(np.abs(chunk)) > 0.1 else 0.0


def blocks(pattern, start=10.0):
    out, t = [], start
    for loud in pattern:
        out.append((t, np.full(wake.CHUNK, 0.5 if loud else 0.0, dtype=np.float32)))
        t += 0.08
    return out


class TestRecord(unittest.TestCase):
    def test_stops_after_the_silence_tail(self):
        # 1 s of speech then plenty of quiet: stops once 1.2 s of quiet has passed.
        mic = FakeMic(blocks([1] * 12 + [0] * 40))
        audio, spoke = ears.record(mic, {"silence_tail_s": 1.2}, after=0.0, vad=FakeVAD())
        self.assertTrue(spoke)
        seconds = len(audio) / wake.RATE
        self.assertGreater(seconds, 0.96 + 1.1)
        self.assertLess(seconds, 0.96 + 1.5)

    def test_blocks_before_the_chime_ended_are_dropped(self):
        mic = FakeMic(blocks([1] * 5, start=1.0) + blocks([1] * 6 + [0] * 20, start=20.0))
        audio, _ = ears.record(mic, {"silence_tail_s": 1.2}, after=10.0, vad=FakeVAD())
        self.assertLess(len(audio), 26 * wake.CHUNK + 1)

    def test_nothing_said_gives_up(self):
        import time

        real = time.monotonic
        clock = iter(np.arange(0, 100, 0.5))
        ears.time.monotonic = lambda: next(clock)
        try:
            mic = FakeMic(blocks([0] * 200))
            _, spoke = ears.record(mic, {}, after=0.0, vad=FakeVAD())
        finally:
            ears.time.monotonic = real
        self.assertFalse(spoke)


class KeptWords:
    """Stands in for voice.livewords.LiveWords: keeps what the turn gave it."""

    id, section = "ears-live", "diablo"

    def __init__(self):
        self.fed, self.ended = [], []

    def feed(self, block, speech=True, spoke=True):
        self.fed.append((len(block), bool(speech), bool(spoke), float(np.max(np.abs(block)))))

    def hand_over(self):
        self.ended.append("handed")
        return self.id

    def drop(self, text="", noise=False):
        self.ended.append("gone" if noise else "kept")


class TestRecordLiveWords(unittest.TestCase):
    def test_live_words_get_every_block_and_change_nothing(self):
        pattern = [0] * 3 + [1] * 12 + [0] * 40
        plain, _ = ears.record(FakeMic(blocks(pattern)), {"silence_tail_s": 1.2}, after=0.0, vad=FakeVAD())
        live = KeptWords()
        audio, _ = ears.record(FakeMic(blocks(pattern)), {"silence_tail_s": 1.2}, after=0.0, vad=FakeVAD(), live=live)
        np.testing.assert_array_equal(plain, audio)
        self.assertEqual(sum(size for size, *_ in live.fed), len(audio))
        self.assertEqual([speech for _, speech, _, _ in live.fed[:4]], [False, False, False, True])
        self.assertFalse(live.fed[3][2])
        self.assertTrue(live.fed[8][2])

    def test_the_lead_goes_first(self):
        live = KeptWords()
        lead = np.full(4000, 0.5, dtype=np.float32)
        ears.record(FakeMic(blocks([1] * 6 + [0] * 40)), {"silence_tail_s": 1.2}, after=0.0, vad=FakeVAD(),
                    start_audio=lead, live=live)
        self.assertEqual(live.fed[0][:3], (4000, False, False))

    def test_someone_else_is_never_written_down(self):
        from unittest import mock

        judge = mock.Mock(version=0, windows=0, other_windows=0)
        judge.feed.return_value = False
        judge.his_seconds.return_value = 0.0
        judge.his_end.return_value = 0
        judge.quiet.side_effect = lambda frames, quiet: quiet
        judge.cut_seconds.return_value = 0.0
        judge.his_last_at.return_value = None
        live = KeptWords()
        ears.record(FakeMic(blocks([1] * 12 + [0] * 40)), {"silence_tail_s": 1.2, "ears.adaptive": "0"}, after=0.0,
                    vad=FakeVAD(), judge=judge, live=live)
        self.assertEqual({(speech, spoke, loud) for _, speech, spoke, loud in live.fed}, {(False, False, 0.0)})


class TestCoachModeLiveWords(unittest.TestCase):
    def coached(self, cfg, **more):
        return ears.live_words(cfg, timeline.Timeline(), **more).asks["language"]

    def test_coach_mode_reaches_every_turn(self):
        self.assertEqual(self.coached({"japanese.coach": "on"}), "coach")
        self.assertEqual(self.coached({}, section="practice"), "coach")

    def test_outside_coach_mode_nothing_changes(self):
        self.assertEqual(self.coached({"japanese.coach": "off"}), "auto")
        self.assertEqual(self.coached({}), "auto")


class TestTurnLiveWords(unittest.TestCase):
    def run_turn(self, text, spoke=True):
        from unittest import mock

        from voice import timeline

        live, tl = KeptWords(), timeline.Timeline()

        def keep(cfg, tl, **more):
            tl.live = live
            return live

        heard = ears.Heard(np.full(1600, 0.5, dtype=np.float32), spoke, text)
        with mock.patch.object(ears, "record", return_value=heard), mock.patch.object(ears, "live_words", keep), \
                mock.patch.object(ears, "talk_ok", return_value=(True, 1.0)), mock.patch.object(tl, "save"), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears, "chime"), \
                mock.patch.object(ears, "recordings"), mock.patch.object(ears, "surroundings") as around, \
                mock.patch.object(ears.speakers, "Hold"), mock.patch.object(ears, "tour_line", return_value=None), \
                mock.patch.object(ears, "dismissed", return_value=False), mock.patch.object(ears, "feedback"), \
                mock.patch.object(ears, "local_line", return_value=None), \
                mock.patch.object(ears.PENDING, "start"), mock.patch.object(ears.PENDING, "alone", return_value=False), \
                mock.patch.object(ears.PENDING, "size", return_value=2), mock.patch.object(ears, "thinking_changed"):
            around.Snapshot.return_value.get.return_value = ([], None)
            ears.timed_turn(tl, None, mock.Mock(get=lambda: {"ears.turn_max_s": 20}), None, LevelVAD())
        return live.ended

    def test_words_that_came_to_nothing_are_kept(self):
        self.assertEqual(self.run_turn(None, spoke=False), ["kept"])

    def test_noise_takes_them_down(self):
        self.assertEqual(self.run_turn("a")[0], "gone")

    def test_a_request_hands_them_to_the_chat_before_the_turn_ends(self):
        self.assertEqual(self.run_turn("Turn on the lamp")[0], "handed")

    def test_the_name_alone_in_speech_control_is_gone_before_the_request(self):
        from unittest import mock

        from voice import timeline

        tl = timeline.Timeline("loop")
        tl.live = live = KeptWords()
        ended = []
        with mock.patch.object(tl, "save"), mock.patch.object(ears, "name_in_loop", lambda *a, **k: ended.extend(live.ended)):
            ears.name_break(None, None, None, None, None, None, mock.Mock(until=1.0), tl)
        self.assertEqual(ended, ["gone"])

    def test_a_recording_that_fails_keeps_them(self):
        from unittest import mock

        live = KeptWords()

        def keep(cfg, tl, **more):
            tl.live = live
            return live

        with mock.patch.object(ears, "record", side_effect=OSError("mic")), mock.patch.object(ears, "live_words", keep), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears, "new_reply"), mock.patch.object(ears, "own_voice"):
            with self.assertRaises(OSError):
                ears.loop_turn(None, mock.Mock(get=lambda: {}), None, None)
        self.assertEqual(live.ended, ["kept"])


class TimedMic:
    """Real time audio: each read takes one block's worth of wall clock, so audio time and the
    clock agree. level(at) is the loudness at `at` seconds after the mic was made."""

    def __init__(self, level, stop=lambda: False):
        import time

        self.level, self.stop, self.t0 = level, stop, time.monotonic()

    def read(self, timeout=1.0):
        import time

        if self.stop():
            raise RuntimeError("done")
        time.sleep(wake.CHUNK / wake.RATE)
        at = time.monotonic() - self.t0
        return time.monotonic(), np.full(wake.CHUNK, self.level(at), dtype=np.float32)

    def drain(self):
        pass


class LevelVAD:
    """The speech probability is the loudness itself."""

    def reset(self):
        pass

    def prob(self, chunk):
        return float(np.max(np.abs(chunk)))


QUIET_CFG = {"silence_tail_s": 1.2, "ears.adaptive": "0"}


class TestReadyAnswerEndsTheWait(unittest.TestCase):
    """2026-11-13: in speech control a finished answer waited for his next line and then came
    out as the reply to it, so the centering answers kept playing after each new order."""

    def tearDown(self):
        ears.PENDING.jobs.clear()

    def test_a_ready_answer_ends_the_wait_while_he_is_quiet(self):
        import time

        started = time.monotonic()
        _, spoke = ears.record(TimedMic(lambda at: 0.0), QUIET_CFG, 0.0, LevelVAD(), no_speech_s=30,
                               interrupt=lambda: True)
        self.assertFalse(spoke)
        self.assertLess(time.monotonic() - started, 3.0)

    def test_the_soft_start_of_his_line_holds_the_answer_back(self):
        level = lambda at: 0.35 if 0.2 <= at < 0.6 else 0.9 if 0.6 <= at < 1.4 else 0.0
        _, spoke = ears.record(TimedMic(level), QUIET_CFG, 0.0, LevelVAD(), no_speech_s=30, interrupt=lambda: True)
        self.assertTrue(spoke)

    def test_his_line_is_never_cut_for_a_ready_answer(self):
        level = lambda at: 0.9 if at < 1.0 else 0.0
        audio, spoke = ears.record(TimedMic(level), QUIET_CFG, 0.0, LevelVAD(), no_speech_s=30, interrupt=lambda: True)
        self.assertTrue(spoke)
        self.assertGreater(len(audio) / wake.RATE, 1.0)

    def test_speech_control_listens_for_ready_answers_only(self):
        import threading
        from unittest import mock

        seen = {}

        def fake_record(*args, **kwargs):
            seen.update(kwargs)
            return ears.Heard(np.zeros(0, dtype=np.float32), False)

        settings = mock.Mock(get=lambda: {})
        with mock.patch.object(ears, "record", side_effect=fake_record), mock.patch.object(ears, "set_state"):
            self.assertIsNone(ears.loop_turn(None, settings, None, LevelVAD()))
        ready = seen["interrupt"]
        self.assertFalse(ready())
        done = threading.Event()
        done.set()
        job = {"done": done, "words": "Done.", "tl": None, "said": "x", "dropped": False, "early": []}
        ears.PENDING.jobs.append(job)
        self.assertTrue(ready())
        job["dropped"] = True
        self.assertFalse(ready())
        self.assertEqual(ears.PENDING.thinking(), 0)


class TestCutInLineComesFirst(unittest.TestCase):
    """He cuts an answer off with the name in speech control: the next line is the request, and an
    answer that is ready meanwhile must not be spoken over it."""

    def tearDown(self):
        ears.PENDING.jobs.clear()

    def ready_answer(self):
        import threading

        done = threading.Event()
        done.set()
        ears.PENDING.jobs.append({"done": done, "words": "The rest.", "tl": None, "said": "x",
                                  "dropped": False, "early": []})

    def test_a_ready_answer_cuts_a_plain_loop_listen_short(self):
        self.ready_answer()
        level = lambda at: 0.9 if 1.2 <= at < 2.0 else 0.0
        _, spoke = ears.record(TimedMic(level), QUIET_CFG, 0.0, LevelVAD(), no_speech_s=30,
                               interrupt=ears.PENDING.has_speech)
        self.assertFalse(spoke)

    def test_voice_loop_takes_the_request_after_a_cut_from_either_side(self):
        from unittest import mock

        cuts = iter([True, False])
        results = iter([ears.CUT, True, ears.STOP])
        turns, readies = [], []

        def fake_ready(*args):
            readies.append(len(turns))
            return next(cuts)

        def fake_named(*args, **kwargs):
            turns.append("name")
            return next(results)

        def fake_line(*args, **kwargs):
            turns.append("line")
            return next(results)

        settings = mock.Mock(get=lambda: {})
        with mock.patch.object(ears, "say_ready", side_effect=fake_ready), \
                mock.patch.object(ears, "name_in_loop", side_effect=fake_named), \
                mock.patch.object(ears, "loop_turn", side_effect=fake_line), \
                mock.patch.object(ears, "listening", return_value=True), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears.feedback, "mode"), \
                mock.patch.object(ears.speakers, "Hold"):
            ears.voice_loop(mock.Mock(), settings, None, LevelVAD())
        self.assertEqual(turns, ["name", "name", "line"])
        self.assertEqual(readies, [0, 2])


class TestNameInSpeechControl(unittest.TestCase):
    """2026-11-22: "Diablo" said alone inside speech control went to Claude as the request itself.
    The name is a break from speech control: the listening chime, the next line is the request,
    then speech control goes on."""

    def tearDown(self):
        ears.PENDING.jobs.clear()

    def test_the_name_alone_is_told_apart_from_a_request(self):
        for line in ("Diablo.", "Diablo?", "Hey Diablo.", "diablo", "Diavolo!", "Diablo? Diablo.",
                     "Hello, Diablo.", "Um, Diablo's"):
            self.assertTrue(ears.bare_name(line), line)
        for line in ("Diablo, what is the time?", "close it", "", "Diablo stop", "Diablo lights off",
                     "Diablo, 50.", "Diablo, más alto"):
            self.assertFalse(ears.bare_name(line), line)

    def test_the_name_ends_a_loop_line_at_once_without_jev_and_nowhere_else(self):
        from unittest import mock

        with mock.patch.object(ears, "control") as jev:
            self.assertEqual(ears.early_read({}, "Diablo.", {}, loop=True), {"local": "name"})
            jev.assert_not_called()
        self.assertIsNone(ears.early_local("Diablo.", loop=False))
        self.assertTrue(ears.early_sure({"local": "name"}))

    def test_name_in_loop_is_a_turn_inside_speech_control(self):
        from unittest import mock

        for got, want in ((ears.STOP, ears.STOP), (True, ears.CUT), (False, True), (ears.LOOP, True)):
            with mock.patch.object(ears, "timed_turn", return_value=got) as turn, \
                    mock.patch.object(ears, "set_state") as state:
                self.assertEqual(ears.name_in_loop(None, None, None, None, since=12.5), want)
            self.assertTrue(turn.call_args.kwargs["in_loop"])
            self.assertEqual(turn.call_args.kwargs["woke_at"], 12.5)
            if want == ears.STOP:
                state.assert_not_called()
            else:
                state.assert_called_with("listening", loop=True)

    def turn_on(self, text, in_loop):
        from unittest import mock

        heard = ears.Heard(np.full(1600, 0.5, dtype=np.float32), True, text)
        seen = {}

        def record(*args, **kwargs):
            seen["early"] = kwargs["early"]
            return heard

        cfg = {"ears.turn_max_s": 20, "ears.loop_turn_max_s": 90}
        with mock.patch.object(ears, "record", side_effect=record) as rec, \
                mock.patch.object(ears, "talk_ok", return_value=(True, 1.0)), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears, "chime"), \
                mock.patch.object(ears, "recordings"), mock.patch.object(ears, "surroundings") as around, \
                mock.patch.object(ears.speakers, "Hold"), mock.patch.object(ears, "tour_line", return_value=None), \
                mock.patch.object(ears, "dismissed", return_value=False), \
                mock.patch.object(ears, "local_line", return_value=None), \
                mock.patch.object(ears, "answer_or_background", return_value=None) as answer:
            around.Snapshot.return_value.get.return_value = ([], None)
            got = ears.turn(None, mock.Mock(get=lambda: cfg), None, LevelVAD(), in_loop=in_loop)
        return got, answer, rec.call_args.args[1], seen["early"]

    def test_inside_the_break_the_name_again_is_another_break_and_stop_ends_speech_control(self):
        got, answer, cfg, _ = self.turn_on("Diablo?", True)
        self.assertIs(got, True)
        answer.assert_not_called()
        self.assertEqual(cfg["ears.turn_max_s"], 90)
        got, answer, _, early = self.turn_on("Stop.", True)
        self.assertEqual(got, ears.STOP)
        answer.assert_not_called()
        self.assertEqual(early("stop"), {"local": "stop"})

    def test_a_woken_turn_outside_speech_control_is_unchanged(self):
        from unittest import mock

        got, answer, cfg, early = self.turn_on("Diablo, what time is it?", False)
        self.assertIs(got, False)
        answer.assert_called_once()
        self.assertEqual(cfg["ears.turn_max_s"], 20)
        # The name alone only opens the ears again: nothing goes to the hub.
        got, answer, _, _ = self.turn_on("Diablo?", False)
        self.assertIs(got, True)
        answer.assert_not_called()
        with mock.patch.object(ears, "control", return_value={}) as jev:
            early("Diablo")
        jev.assert_called_once()

    def test_name_then_request_then_speech_control_goes_on(self):
        import time
        from unittest import mock

        from voice import timeline

        chimes, asked, jev, said, records = [], [], [], [], []
        done = {"flag": False}
        start = time.monotonic()

        def level(at):
            if 0.2 <= at < 0.8:
                return 0.5
            if 2.6 <= at < 3.4:
                return 0.7
            if 6.4 <= at < 7.2:
                return 0.9
            return 0.0

        mic = TimedMic(level, stop=lambda: done["flag"] or time.monotonic() - start > 20)

        def transcribe(audio, cfg, *_, **__):
            loud = float(np.max(np.abs(audio))) if len(audio) else 0.0
            return "What is the weather?" if loud > 0.8 else "What is the time?" if loud > 0.6 else "Diablo."

        def play(name):
            chimes.append(name)
            if name == "never":
                done["flag"] = True

        def control(cfg, text, desktop):
            jev.append(text)
            return {}

        def answer_words(cfg, text, *args, **kwargs):
            asked.append(text)
            return f"answer to {text}"

        def say_answer(mic_, speaker, words, *args, **kwargs):
            said.append(words)
            return False

        real_record = ears.record

        def record(*args, **kwargs):
            records.append(kwargs)
            return real_record(*args, **kwargs)

        cfg = dict(QUIET_CFG, **{"ears.loop_idle_s": 30})
        settings = mock.Mock(get=lambda: cfg)
        with mock.patch.object(ears, "INLINE_WAIT_S", 2.0), \
                mock.patch.object(ears, "listening", side_effect=lambda: not done["flag"]), \
                mock.patch.object(ears, "record", side_effect=record), \
                mock.patch.object(ears, "transcribe", side_effect=transcribe), \
                mock.patch.object(ears, "answer_words", side_effect=answer_words), \
                mock.patch.object(ears, "say_answer", side_effect=say_answer), \
                mock.patch.object(ears, "talk_ok", return_value=(True, 1.0)), \
                mock.patch.object(ears, "control", side_effect=control), \
                mock.patch.object(ears, "local_line", return_value=None), \
                mock.patch.object(ears, "tour_line", return_value=None), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears, "thinking_changed"), \
                mock.patch.object(ears, "feedback"), mock.patch.object(ears.chime, "play", side_effect=play), \
                mock.patch.object(ears, "recordings"), mock.patch.object(ears, "surroundings") as around, \
                mock.patch.object(ears.speakers, "Hold"), \
                mock.patch.object(ears.commands, "desktop_state", return_value={}), \
                mock.patch.object(timeline.Timeline, "save"), mock.patch.object(ears.log, "exception"):
            around.lines.return_value = []
            around.points_at_screen.return_value = False
            around.Snapshot.return_value.get.return_value = ([], None)
            around.Snapshot.return_value.desktop = {}
            ears.voice_loop(mic, settings, None, LevelVAD())
        self.assertEqual(asked, ["What is the time?"])
        self.assertEqual(said, ["answer to What is the time?"])
        self.assertNotIn("Diablo.", jev)
        self.assertEqual(chimes[0], "listen")
        self.assertEqual(chimes[-1], "never")
        self.assertIn("What is the weather?", jev)
        self.assertEqual(len(records), 3)
        self.assertNotIn("interrupt", records[1])

    def test_a_cut_inline_reply_reports_the_cut(self):
        from unittest import mock

        from voice import timeline

        heard = ears.Heard(np.zeros(1600, dtype=np.float32), True, "Diablo, what is the time")
        patches = [
            mock.patch.object(ears, "talk_ok", return_value=(True, None)),
            mock.patch.object(ears, "set_state"),
            mock.patch.object(ears.chime, "play"),
            mock.patch.object(ears.recordings, "keep", return_value=None),
            mock.patch.object(ears.stt, "is_noise", return_value=False),
            mock.patch.object(ears.commands, "loop_intent", return_value=None),
            mock.patch.object(ears, "local_line", return_value=None),
            mock.patch.object(ears.commands, "desktop_state", return_value={"windows": []}),
            mock.patch.object(ears, "control", return_value={}),
            mock.patch.object(ears, "note_control"),
            mock.patch.object(ears.surroundings, "lines", return_value=[]),
            mock.patch.object(ears.surroundings, "points_at_screen", return_value=False),
            mock.patch.object(ears, "answer_or_background", return_value="Nine."),
        ]
        for patch in patches:
            self.enterContext(patch)
        with mock.patch.object(ears, "say_answer", return_value=True):
            got = ears._loop_line(None, None, None, None, None, None, None, {}, heard, timeline.Timeline("loop"))
        self.assertEqual(got, ears.CUT)
        with mock.patch.object(ears, "say_answer", return_value=False):
            got = ears._loop_line(None, None, None, None, None, None, None, {}, heard, timeline.Timeline("loop"))
        self.assertIs(got, True)


class TestSpeechControlAnswersInOrder(unittest.TestCase):
    """Two lines back to back in speech control, each answer slower than INLINE_WAIT_S: the
    first answer is spoken before the second line starts, and each reply is its own line's."""

    def tearDown(self):
        ears.PENDING.jobs.clear()

    def test_each_answer_is_spoken_before_the_next_line_and_matches_it(self):
        import time
        from unittest import mock

        from voice import timeline

        events, said = [], []
        two_at = 4.5

        def level(at):
            if 0.2 <= at < 1.0:
                return 0.6
            if two_at <= at < two_at + 0.8:
                if "line two starts" not in events:
                    events.append("line two starts")
                return 0.9
            return 0.0

        mic = TimedMic(level, stop=lambda: len(said) >= 2)

        def transcribe(audio, cfg, *_, **__):
            return "line two" if np.max(np.abs(audio)) > 0.75 else "line one"

        def answer_words(cfg, text, *args, **kwargs):
            time.sleep(0.3)
            return f"answer to {text}"

        def say_answer(mic_, speaker, words, cfg, detector, tap, tl=None, first=False):
            said.append(words)
            events.append(f"said {words}")
            return False

        cfg = dict(QUIET_CFG, **{"ears.loop_idle_s": 10})
        settings = mock.Mock(get=lambda: cfg)
        with mock.patch.object(ears, "INLINE_WAIT_S", 0.05), \
                mock.patch.object(ears, "listening", side_effect=lambda: len(said) < 2), \
                mock.patch.object(ears, "transcribe", side_effect=transcribe), \
                mock.patch.object(ears, "answer_words", side_effect=answer_words), \
                mock.patch.object(ears, "say_answer", side_effect=say_answer), \
                mock.patch.object(ears, "talk_ok", return_value=(True, 1.0)), \
                mock.patch.object(ears, "early_read", return_value={}), \
                mock.patch.object(ears, "control", return_value={}), \
                mock.patch.object(ears, "local_line", return_value=None), \
                mock.patch.object(ears, "loop_to_claude", return_value=True), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears, "thinking_changed"), \
                mock.patch.object(ears, "feedback"), mock.patch.object(ears, "chime"), \
                mock.patch.object(ears, "recordings"), mock.patch.object(ears, "surroundings") as around, \
                mock.patch.object(ears.speakers, "Hold"), \
                mock.patch.object(ears.commands, "desktop_state", return_value={}), \
                mock.patch.object(ears.commands, "loop_intent", return_value=None), \
                mock.patch.object(timeline.Timeline, "save"), mock.patch.object(ears.log, "exception"):
            around.lines.return_value = []
            around.points_at_screen.return_value = False
            ears.voice_loop(mic, settings, None, LevelVAD())
        self.assertEqual(said, ["answer to line one", "answer to line two"])
        self.assertLess(events.index("said answer to line one"), events.index("line two starts"))


class TestSpoken(unittest.TestCase):
    def test_code_and_links_are_not_read_aloud(self):
        reply = "Done. Here:\n```sh\nrm -rf x\n```\nSee [the docs](https://x.y/z) or https://a.b."
        text = ears.spoken(reply)
        self.assertNotIn("rm -rf", text)
        self.assertNotIn("http", text)
        self.assertIn("the docs", text)

    def test_long_replies_stop_at_a_sentence(self):
        reply = " ".join(f"Sentence number {i} is here." for i in range(100))
        text = ears.spoken(reply)
        self.assertLess(len(text), ears.SPOKEN_CHARS + 40)
        self.assertTrue(text.endswith("The rest is in the chat."))

    def test_a_lowered_limit_keeps_whole_sentences_or_none(self):
        reply = " ".join(f"Sentence number {i} is here." for i in range(100))
        self.assertEqual(ears.spoken(reply, 60), "Sentence number 0 is here. Sentence number 1 is here. The rest is in the chat.")
        self.assertEqual(ears.spoken(reply, 10), "The rest is in the chat.")
        self.assertEqual(ears.spoken("Fine.", 10), "Fine.")


if __name__ == "__main__":
    unittest.main()


class SilentMic:
    def read(self, timeout=1.0):
        raise queue.Empty


class TestDeadMic(unittest.TestCase):
    def test_record_ends_when_no_audio_arrives(self):
        import time

        real = time.monotonic
        clock = iter(np.arange(0, 100, 1.0))
        ears.time.monotonic = lambda: next(clock)
        try:
            _, spoke = ears.record(SilentMic(), {}, after=0.0, vad=FakeVAD())
        finally:
            ears.time.monotonic = real
        self.assertFalse(spoke)


class FakeDetector:
    threshold = 0.8
    word = "diablo"

    def __init__(self, scores):
        self.scores = list(scores)
        self.last = 0.0

    @property
    def level(self):
        return self.last / self.threshold

    def feed(self, chunk):
        self.last = self.scores.pop(0) if self.scores else 0.0
        return False


class TestSpeakerEcho(unittest.TestCase):
    def tap(self, scores):
        from voice import speakers

        tap = speakers.Speakers.__new__(speakers.Speakers)
        import collections
        import threading

        tap.detector = FakeDetector(scores)
        tap.scores = collections.deque(maxlen=40)
        tap.levels = collections.deque(maxlen=40)
        tap.lock = threading.Lock()
        return tap

    def test_name_from_the_speakers_is_an_echo(self):
        tap = self.tap([0.1, 0.5, 0.2])
        for _ in range(3):
            tap.feed(np.full(wake.CHUNK, 0.2, dtype=np.float32))
        # 0.5 is under the mic threshold but over half of it: refuse, a loose firing costs more.
        self.assertTrue(tap.said_name())
        self.assertAlmostEqual(tap.level(), 0.2, places=5)

    def test_quiet_speakers_let_the_wake_through(self):
        tap = self.tap([0.0, 0.1, 0.0])
        for _ in range(3):
            tap.feed(np.zeros(wake.CHUNK, dtype=np.float32))
        self.assertFalse(tap.said_name())
        self.assertEqual(tap.level(), 0.0)

    def test_digital_silence_skips_speaker_wake_inference_and_wakes_on_sound(self):
        from unittest import mock

        from voice import speakers

        calls = []

        class CountingDetector:
            level = 0.2

            def feed(self, chunk):
                calls.append("feed")

            def reset(self):
                calls.append("reset")

        tap = self.tap([])
        tap.detector = CountingDetector()
        tap._sound_at = 0.0
        tap._sleeping = True
        now = [100.0]
        with mock.patch.object(speakers.time, "monotonic", side_effect=lambda: now[0]):
            for _ in range(5):
                tap.feed(np.zeros(wake.CHUNK, dtype=np.float32))
            self.assertEqual(calls, [])
            tap.feed(np.full(wake.CHUNK, 0.2, dtype=np.float32))
            self.assertEqual(calls, ["feed"])
            now[0] += 0.5
            tap.feed(np.zeros(wake.CHUNK, dtype=np.float32))
            self.assertEqual(calls, ["feed", "feed"])
            now[0] += speakers.SILENCE_TAIL_S + 0.1
            tap.feed(np.zeros(wake.CHUNK, dtype=np.float32))
            self.assertEqual(calls, ["feed", "feed", "reset"])
            tap.feed(np.zeros(wake.CHUNK, dtype=np.float32))
            self.assertEqual(calls, ["feed", "feed", "reset"])


class TestHush(unittest.TestCase):
    def test_pauses_only_what_played_and_resumes_only_that(self):
        from unittest import mock

        from voice import speakers

        status = {"spotify": "Playing", "firefox": "Paused", "anibeam": "Playing"}
        calls = []

        def fake(*args):
            calls.append(args)
            if args[0] == "-a":
                return "".join(f"{name} {state}\n" for name, state in status.items())
            return ""

        with mock.patch.object(speakers, "_playerctl", side_effect=fake):
            with speakers.Hush() as hush:
                self.assertEqual(hush.paused, ["spotify", "anibeam"])
        self.assertIn(("-p", "spotify", "pause"), calls)
        self.assertIn(("-p", "anibeam", "play"), calls)
        self.assertNotIn(("-p", "firefox", "play"), calls)


class TestWindows(unittest.TestCase):
    def test_echo_lines_up_with_the_mic_block_stamp(self):
        import collections
        import threading

        from voice import speakers

        tap = speakers.Speakers.__new__(speakers.Speakers)
        tap.detector = FakeDetector([])
        tap.lock = threading.Lock()
        tap.scores = collections.deque([(100.0, 0.9)])
        tap.levels = collections.deque([(100.0, 0.3), (110.0, 0.01)])
        # The mic block that fired was stamped at 100.4, though it is checked much later.
        self.assertTrue(tap.said_name(at=100.4))
        self.assertFalse(tap.said_name(at=105.0))
        self.assertEqual(tap.level(since=105.0, until=111.0), 0.01)
        self.assertEqual(tap.level(since=99.0, until=101.0), 0.3)


class FakeSpeaker:
    def __init__(self, play_s=1.0, fetch_s=0.0):
        import threading

        self.play_s, self.fetch_s = play_s, fetch_s
        self.stopped = threading.Event()
        self.played = False
        self.spoken = None

    def fetch_face(self, words, cfg, eyes_wait=None):
        import time

        time.sleep(self.fetch_s)
        return b"wav", {"mouth": [(0.0, "open"), (0.1, "ee")], "eyes": []}

    def prime(self):
        pass

    def _speak(self, wavs, interruptible, cfg=None, on_heard=None, on_done=None):
        self.played = True
        self.spoken = wavs
        self.stopped.wait(self.play_s)

    def stop_now(self):
        self.stopped.set()
        return True

    def cut_clips(self):
        return False


class FiringDetector:
    """Fires on the given block index, like Alex saying the name over the reply."""

    threshold = 0.8
    word = "diablo"

    def __init__(self, fire_at):
        self.fire_at, self.n, self.last = fire_at, 0, 0.0

    def feed(self, chunk):
        self.n += 1
        self.last = 0.95 if self.n == self.fire_at else 0.0
        return self.n == self.fire_at

    def reset(self):
        pass


class EndlessMic:
    def __init__(self):
        self.t = 0.0

    def read(self, timeout=1.0):
        import time

        time.sleep(0.005)
        self.t += 0.08
        return self.t, np.zeros(wake.CHUNK, dtype=np.float32)

    def drain(self):
        pass


class Tap:
    def __init__(self, echo):
        self.echo = echo

    def said_name(self, at=None):
        return self.echo


class TestBargeIn(unittest.TestCase):
    def run_reply(self, speaker, fire_at, echo):
        from unittest import mock

        with mock.patch.object(ears, "speaker_ok", return_value=(True, 0.9)):
            return ears.speak_until_named(EndlessMic(), speaker, "words", {}, FiringDetector(fire_at), Tap(echo))

    def test_saying_the_name_stops_him_and_starts_a_turn(self):
        speaker = FakeSpeaker(play_s=5.0)
        self.assertTrue(self.run_reply(speaker, fire_at=10, echo=False))
        self.assertTrue(speaker.stopped.is_set())

    def test_his_own_name_from_the_speakers_does_not_stop_him(self):
        speaker = FakeSpeaker(play_s=0.5)
        self.assertFalse(self.run_reply(speaker, fire_at=10, echo=True))
        self.assertFalse(speaker.stopped.is_set())

    def test_the_reply_plays_with_its_measured_face_not_bare_audio(self):
        speaker = FakeSpeaker(play_s=0.1)
        self.run_reply(speaker, fire_at=10_000, echo=False)
        (clip,) = speaker.spoken
        self.assertIsInstance(clip, tuple)
        self.assertEqual(clip[1]["mouth"], [(0.0, "open"), (0.1, "ee")])

    def test_a_cut_during_the_fetch_means_nothing_plays(self):
        speaker = FakeSpeaker(play_s=5.0, fetch_s=0.4)
        self.assertTrue(self.run_reply(speaker, fire_at=3, echo=False))
        self.assertFalse(speaker.played)


def clean(mic):
    """The mic's own thread, for as long as there is something waiting."""
    mic._came.put(None)
    mic._clean()


class TestMicBlocks(unittest.TestCase):
    def test_the_card_keeps_the_sound_of_several_late_callbacks(self):
        with mock.patch.dict("sys.modules", sounddevice=mock.Mock()) as modules, mock.patch.object(ears.echo, "available", return_value=False):
            ears.Mic({"ears_denoise": "0"})
            asked = modules["sounddevice"].InputStream.call_args.kwargs
        self.assertGreaterEqual(asked["latency"], 4 * ears.Mic.STEP / wake.RATE)

    def test_four_20ms_pieces_make_one_80ms_block_and_the_level_is_the_newest(self):
        mic = ears.Mic.__new__(ears.Mic)
        mic.queue, mic._came, mic._gap, mic._hearing = queue.Queue(), queue.SimpleQueue(), False, threading.Lock()
        mic.level = 0.0
        mic._parts = []
        mic.denoiser = None
        for i in range(8):
            piece = np.full((ears.Mic.STEP, 1), 0.1 * (i + 1), dtype=np.float32)
            mic._callback(piece, ears.Mic.STEP, None, None)
        clean(mic)
        self.assertAlmostEqual(mic.level, 0.8, places=5)
        self.assertEqual(mic.queue.qsize(), 2)
        _, first = mic.queue.get()
        self.assertEqual(len(first), wake.CHUNK)
        self.assertAlmostEqual(float(first[0]), 0.1, places=5)
        self.assertAlmostEqual(float(first[-1]), 0.4, places=5)


    def test_a_piece_that_waited_keeps_the_time_it_came(self):
        class Waits:
            held = []

            def feed(self, piece, at, active=True, came=None):
                self.held.append((piece, True, came))
                if len(self.held) < 6:
                    return []
                done, self.held = self.held, []
                return done

        mic = ears.Mic.__new__(ears.Mic)
        mic.queue, mic.level, mic._parts, mic.denoiser, mic.echo = queue.Queue(), 0.0, [], None, Waits()
        mic._came, mic._gap, mic._hearing = queue.SimpleQueue(), False, threading.Lock()
        times = [100.0 + i / 50 for i in range(6)]
        lags = [0.01, 0.01, 0.01, 0.01, 0.01, 0.15]
        for now, lag in zip(times, lags):
            with mock.patch.object(ears.time, "monotonic", return_value=now):
                mic._callback(np.zeros((ears.Mic.STEP, 1), dtype=np.float32), ears.Mic.STEP,
                              mock.Mock(currentTime=5.0, inputBufferAdcTime=5.0 - lag), None)
        clean(mic)
        stamp, _ = mic.queue.get_nowait()
        self.assertAlmostEqual(stamp, times[3], places=6)

    def bare(self, echo=None, denoiser=None):
        with mock.patch.dict("sys.modules", sounddevice=mock.Mock()), mock.patch.object(ears.echo, "available", return_value=False):
            mic = ears.Mic({"ears_denoise": "0"})
        mic.echo, mic.denoiser = echo, denoiser
        return mic

    def piece(self, level=0.1):
        return np.full((ears.Mic.STEP, 1), level, dtype=np.float32)

    def test_slow_cleaning_never_keeps_the_card_waiting(self):
        go = threading.Event()

        class Slow:
            def feed(self, piece):
                go.wait(5)
                return piece

        mic = self.bare(denoiser=Slow())
        with mic:
            began = time.monotonic()
            for n in range(8):
                mic._callback(self.piece(0.1 * (n + 1)), ears.Mic.STEP, None, None)
            took = time.monotonic() - began
            self.assertEqual(mic.queue.qsize(), 0)
            go.set()
            blocks = [mic.read(timeout=5)[1] for _ in range(2)]
        self.assertLess(took, 0.5)
        np.testing.assert_allclose(np.concatenate(blocks)[::ears.Mic.STEP], [0.1 * (n + 1) for n in range(8)], rtol=1e-5)

    def test_a_drain_while_a_piece_is_cleaned_leaves_nothing_of_before(self):
        inside, go = threading.Event(), threading.Event()

        class Held:
            def feed(self, piece):
                if piece[0] > 0.4:
                    inside.set()
                    go.wait(5)
                return piece

        mic = self.bare(denoiser=Held())
        with mic:
            mic._callback(self.piece(0.5), ears.Mic.STEP, None, None)
            self.assertTrue(inside.wait(5))
            drain = threading.Thread(target=mic.drain)
            drain.start()
            drain.join(0.1)
            go.set()
            drain.join(5)
            for _ in range(4):
                mic._callback(self.piece(0.2), ears.Mic.STEP, None, None)
            np.testing.assert_allclose(mic.read(timeout=5)[1], 0.2, rtol=1e-5)

    def test_an_error_in_one_piece_does_not_make_him_deaf(self):
        mic = self.bare(denoiser=mock.Mock(feed=mock.Mock(side_effect=ValueError)))
        with mic, mock.patch.object(ears.log, "exception") as told:
            with mock.patch.object(mic, "_hear", side_effect=ValueError):
                mic._callback(self.piece(), ears.Mic.STEP, None, None)
                mic.waiting()
                until = time.monotonic() + 5
                while not told.called and time.monotonic() < until:
                    time.sleep(0.002)
            for _ in range(4):
                mic._callback(self.piece(), ears.Mic.STEP, None, None)
            self.assertEqual(len(mic.read(timeout=5)[1]), wake.CHUNK)
        self.assertEqual(told.call_count, 2)
        self.assertIsNone(mic.denoiser)

    def test_what_waits_to_be_cleaned_is_backlog_too(self):
        go = threading.Event()
        mic = self.bare(denoiser=mock.Mock(feed=lambda piece: go.wait(5) and piece))
        for _ in range(12):
            mic._callback(self.piece(), ears.Mic.STEP, None, None)
        self.assertEqual(mic.backlog(), 3)
        with mic:
            go.set()
            until = time.monotonic() + 5
            while len(mic.waiting()) < 3 and time.monotonic() < until:
                time.sleep(0.002)
            self.assertEqual(mic.backlog(), 3)

    def test_a_piece_with_no_room_left_is_a_gap_the_canceller_is_told_of(self):
        told = []

        class Told:
            def feed(self, piece, at, active=True, came=None):
                told.append("piece")
                return [(piece, False, came)]

            def lost(self):
                told.append("lost")

        mic = self.bare(echo=Told())
        with mock.patch.object(ears.Mic, "WAITING", 3):
            for _ in range(5):
                mic._callback(self.piece(), ears.Mic.STEP, None, None)
        clean(mic)
        self.assertEqual(mic.overflows, 2)
        mic._callback(self.piece(), ears.Mic.STEP, None, None)
        mic._callback(self.piece(), ears.Mic.STEP, None, mock.Mock(input_overflow=True))
        clean(mic)
        self.assertEqual(told, ["piece"] * 3 + ["lost", "piece", "lost", "piece"])
        self.assertEqual(mic.overflows, 3)


class TestMicDrain(unittest.TestCase):
    def test_drain_drops_the_part_block_and_take_level_resets(self):
        mic = ears.Mic.__new__(ears.Mic)
        mic.queue, mic._came, mic._gap, mic._hearing = queue.Queue(), queue.SimpleQueue(), False, threading.Lock()
        mic.level = 0.0
        mic._parts = []
        mic.denoiser = None
        piece = np.full((ears.Mic.STEP, 1), 0.5, dtype=np.float32)
        mic._callback(piece, ears.Mic.STEP, None, None)
        clean(mic)
        mic.drain()
        self.assertEqual(mic._parts, [])
        self.assertAlmostEqual(mic.take_level(), 0.5, places=5)
        self.assertEqual(mic.take_level(), 0.0)

    def test_drain_drops_what_still_waits_to_be_cleaned_but_the_canceller_counts_it(self):
        counted = []

        class Counts:
            def feed(self, piece, at, active=True, came=None):
                counted.append(len(piece))
                return [(piece, False, came)]

            def drop(self):
                pass

        mic = ears.Mic.__new__(ears.Mic)
        mic.queue, mic._came, mic._gap, mic._hearing = queue.Queue(), queue.SimpleQueue(), False, threading.Lock()
        mic.level, mic._parts, mic.denoiser, mic.echo = 0.0, [], None, Counts()
        old, new = (np.full((ears.Mic.STEP, 1), level, dtype=np.float32) for level in (0.5, 0.2))
        for at, piece in [(10.0 + n / 50, old) for n in range(6)] + [(None, None)] + [(11.0 + n / 50, new) for n in range(4)]:
            with mock.patch.object(ears.time, "monotonic", return_value=10.5 if at is None else at):
                mic.drain() if at is None else mic._callback(piece, ears.Mic.STEP, None, None)
        clean(mic)
        self.assertEqual(len(counted), 10)
        self.assertEqual(mic.queue.qsize(), 1)
        self.assertAlmostEqual(float(np.max(mic.queue.get()[1])), 0.2, places=5)


class TestHubReport(unittest.TestCase):
    def test_reports_each_change_and_says_off_when_it_stops(self):
        from unittest import mock

        sent = []
        with mock.patch.object(ears.hubclient, "report_ears", lambda cfg, state, detail="": sent.append(state) or {"guests": False}), \
                mock.patch.object(ears, "_last_state", "listening"):
            report = ears.HubReport({"hub_url": "http://hub"})
            report.poke()
            for _ in range(50):
                if sent:
                    break
                time.sleep(0.02)
            for _ in range(50):
                if report.alone():
                    break
                time.sleep(0.02)
            self.assertTrue(report.alone())
            self.assertTrue(report.thread.is_alive())
            report.stop()
            report.stop()
        self.assertEqual(sent[0], "listening")
        self.assertEqual(sent[-1], "off")
        self.assertEqual(sent.count("off"), 1)

    def test_set_state_pokes_the_reporter(self):
        from unittest import mock

        fake = mock.Mock()
        with mock.patch.object(ears, "REPORT", fake), mock.patch.object(ears, "STATE_FILE", Path(tempfile.mkdtemp()) / "ears.json"), \
                mock.patch.object(ears, "_last_state", None):
            ears.set_state("thinking")
        fake.poke.assert_called_once()


class TestPersonaOfLines(unittest.TestCase):
    def setUp(self):
        from unittest import mock

        self.speaker = mock.Mock(persona="diablo")
        self.saved = (dict(ears.ADDRESSED), dict(ears.SPEAKER), ears._last_state)
        ears.SPEAKER["speaker"] = self.speaker
        ears.ADDRESSED["persona"] = "diablo"
        ears.PENDING.floor = floor.Floor()
        self.addCleanup(self.restore)

    def restore(self):
        ears.ADDRESSED.update(self.saved[0])
        ears.SPEAKER.update(self.saved[1])
        ears._last_state = self.saved[2]
        ears.PENDING.drop_all()

    def test_an_offer_in_milims_voice_is_noted_on_its_timeline(self):
        from unittest import mock

        ears._last_state = "asleep"
        with mock.patch.object(ears, "listening", return_value=True), mock.patch.object(ears, "asking"):
            self.assertEqual(ears.offer("Have you eaten?", persona="milim"), (True, ""))
        job = ears.PENDING.jobs[-1]
        self.assertEqual(job["tl"].info.get("persona"), "milim")
        self.assertEqual(ears.ADDRESSED["persona"], "milim")

    def test_a_key_is_taken_once(self):
        from unittest import mock

        ears._last_state = "asleep"
        self.addCleanup(ears.OFFERED.clear)
        with mock.patch.object(ears, "listening", return_value=True), mock.patch.object(ears, "asking"), \
                mock.patch.object(ears.PENDING, "start") as start:
            self.assertEqual(ears.offer("Stretch.", key="remind-task-1-2-3"), (True, ""))
            ears._last_state = "speaking"
            self.assertEqual(ears.offer("Stretch.", key="remind-task-1-2-3"), (True, ""))
            self.assertFalse(ears.offer("Stretch.", key="remind-task-4-5-6")[0])
        start.assert_called_once()

    def test_a_reply_takes_the_persona_the_hub_picked(self):
        from unittest import mock

        from voice import timeline

        def ask(cfg, text, context, shot, desktop, on_say=None, on_persona=None, **_):
            on_persona("milim")
            return {"reply": "Lights off.", "backend": "claude", "persona": "milim"}

        tl = timeline.Timeline()
        with mock.patch.object(ears, "ask", side_effect=ask):
            ears.answer_words({}, "turn the lights off", [], None, {}, tl, lambda w: None)
        self.assertEqual((tl.info["persona"], self.speaker.persona, ears.ADDRESSED["persona"]), ("milim", "milim", "milim"))

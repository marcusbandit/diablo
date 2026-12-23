"""The setup session and the control panel API, with the mic, voice and learning faked."""

import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import numpy as np

from voice import ears_api, ears_train, wake


class WordMic:
    """His name, a half second word every 2.64 s, said names times and then only the quiet room."""

    def __init__(self, names=None, word_s=0.5, loud=0.3):
        self.names, self.word_s, self.loud = names, word_s, loud
        self.n = 0

    def read(self, timeout=1.0):
        self.n += 1
        block = np.zeros(wake.CHUNK, dtype=np.float32)
        said, phase = divmod(self.n, 33)
        if 10 <= phase < 10 + int(self.word_s / 0.08) and (self.names is None or said < self.names):
            block += self.loud * np.sin(np.arange(wake.CHUNK) / 3.0).astype(np.float32)
        # Stamped a second ahead: a fake mic answers at once, and a real block always
        # arrives after the line that started the take.
        return time.monotonic() + 1.0, block

    def drain(self):
        self.n = 0


class CutStartMic(WordMic):
    """A WordMic that is already hearing a sound when the recording starts."""

    def read(self, timeout=1.0):
        stamp, block = super().read(timeout)
        if self.n <= 3:
            block = block + self.loud * np.sin(np.arange(wake.CHUNK) / 3.0).astype(np.float32)
        return stamp, block


class QuietSpeaker:
    def __init__(self):
        self.said = []

    def say(self, text, cfg, interruptible=False):
        self.said.append(text)
        return ("done", 0.0, 0.0)

    def stop_now(self):
        return False

    def cut_clips(self):
        return False


class Settings:
    def get(self):
        return {}


METRICS = {"validation_fires": 0, "held_out_recall_clean": 1.0, "threshold": 0.8}


def fake_learn(cancel):
    for i in range(16):
        yield {"log": f"  step {i}/4"}
    yield {"log": "calibrating on 11 hours it never heard"}
    yield {"metrics": METRICS}


class Setup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved_samples = wake.SAMPLES
        wake.SAMPLES = Path(self.tmp.name)
        self.chime = mock.patch.object(ears_train.chime, "play", return_value=mock.Mock(wait=lambda: None))
        patches = [
            self.chime,
            mock.patch.object(ears_train, "NAMES_QUIET_S", 2.5),
            mock.patch.object(ears_train, "NAMES_NONE_S", 3.0),
            mock.patch("voice.speakers._playerctl", return_value=""),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def tearDown(self):
        wake.SAMPLES = self.saved_samples

    def session(self, mic=None, **kw):
        kw.setdefault("learn", fake_learn)
        return ears_train.Session({}, mic or WordMic(names=12), Settings(), speaker=QuietSpeaker(), **kw)

    def wait_for(self, s, names):
        deadline = time.monotonic() + 10
        while s.snapshot()["names"] < names and time.monotonic() < deadline:
            time.sleep(0.01)

    def test_the_name_said_over_and_over_is_split_and_learned(self):
        s = self.session()
        s.start().thread.join(30)
        state = s.snapshot()
        self.assertEqual(state["stage"], "done", state["error"])
        self.assertFalse(state["active"])
        self.assertFalse(s.holds_mic)
        self.assertEqual(state["names"], 12)
        files = sorted((wake.SAMPLES / "pos").glob("*.wav"))
        self.assertEqual(len(files), 12)
        # Training uses every take: each name cut out of the long take has its sound in it.
        self.assertTrue(all(len(wake.take_word(wake.read_wav(f))) for f in files))
        self.assertEqual(len(state["takes"]), 12)
        self.assertTrue(all(t["ok"] and t["why"] == "" for t in state["takes"]))
        # The whole recording is kept too, so a take can always be cut again.
        self.assertEqual(len(list((wake.SAMPLES / "recordings").glob("*.wav"))), 1)
        self.assertAlmostEqual(np.median([t["seconds"] for t in state["takes"]]), 0.48, delta=0.06)
        # The breaks between names are this room.
        self.assertEqual(len(list((wake.SAMPLES / "room").glob("*-names.wav"))), 1)
        self.assertEqual(state["metrics"], METRICS)
        self.assertEqual(state["progress"], 1.0)
        # No tick, no verdict, nothing said about a take: the intro once and that is all.
        self.assertNotIn(mock.call("tick"), ears_train.chime.play.call_args_list)
        self.assertEqual(s.speaker.said.count(ears_train.NAMES_INTRO), 1)
        self.assertEqual(s.speaker.said, [ears_train.FIRST_INTRO, ears_train.NAMES_INTRO,
                                          ears_train.LEARN_LINE, ears_train.LEARNED])

    def test_done_ends_the_names_and_keeps_every_one(self):
        s = self.session(mic=WordMic())
        s.start()
        self.wait_for(s, 3)
        self.assertTrue(s.holds_mic)
        self.assertTrue(s.finish())
        s.thread.join(10)
        state = s.snapshot()
        self.assertEqual(state["stage"], "done", state["error"])
        self.assertGreaterEqual(len(list((wake.SAMPLES / "pos").glob("*.wav"))), 3)

    def test_the_mic_goes_back_to_the_ears_before_the_learning(self):
        held = []

        def learn(cancel):
            held.append(s.holds_mic)
            yield from fake_learn(cancel)

        s = self.session(learn=learn)
        s.start().thread.join(30)
        self.assertEqual(held, [False])
        self.assertEqual(s.snapshot()["stage"], "done")

    def test_a_learned_line_waits_for_the_ears_to_be_idle(self):
        live = mock.Mock()
        live.snapshot.return_value = {"state": "speaking"}
        s = self.session(retrain=True, live=live)
        s.start().thread.join(10)
        self.assertEqual(s.speaker.said, [])
        self.assertEqual(s.snapshot()["said"], ears_train.LEARNED)

    def test_stop_keeps_the_names_so_far(self):
        s = self.session(mic=WordMic())
        s.start()
        self.wait_for(s, 3)
        s.stop()
        s.thread.join(10)
        self.assertEqual(s.snapshot()["stage"], "stopped")
        self.assertGreaterEqual(len(list((wake.SAMPLES / "pos").glob("*.wav"))), 3)

    def test_new_takes_never_overwrite_old_ones(self):
        pos = wake.SAMPLES / "pos"
        pos.mkdir(parents=True)
        for n in (0, 1, 7):
            wake.write_wav(pos / f"{n:03d}.wav", np.zeros(100, dtype=np.float32))
        s = self.session()
        s.start().thread.join(30)
        self.assertEqual(s.snapshot()["takes"][0]["file"], "008.wav")
        self.assertIn(ears_train.MORE_INTRO.format(have=3), s.speaker.said)

    def test_names_said_over_computer_sound_are_kept_and_learned(self):
        tap = mock.Mock(level=mock.Mock(return_value=0.2))
        learned = []

        def learn(cancel):
            learned.append(1)
            yield from fake_learn(cancel)

        s = self.session(tap=tap, learn=learn)
        s.start().thread.join(30)
        state = s.snapshot()
        self.assertEqual(state["stage"], "done", state["error"])
        self.assertEqual(len(list((wake.SAMPLES / "pos").glob("*.wav"))), 12)
        self.assertEqual(state["names"], 12)
        self.assertTrue(all(t["bled"] for t in state["takes"]))
        self.assertEqual(learned, [1])

    def test_every_sound_is_on_the_page_and_a_cut_off_one_says_why(self):
        s = self.session(mic=CutStartMic(names=10))
        s.start().thread.join(30)
        state = s.snapshot()
        self.assertEqual(state["stage"], "done", state["error"])
        self.assertEqual(state["names"], 10)
        self.assertEqual(len(state["takes"]), 11)
        self.assertEqual((state["takes"][0]["ok"], state["takes"][0]["why"]), (False, wake.TAKE_CUT_START))
        self.assertNotIn("file", state["takes"][0])
        self.assertEqual(len(list((wake.SAMPLES / "pos").glob("*.wav"))), 10)
        self.assertEqual([t["file"] for t in state["takes"][1:]], [f"{n:03d}.wav" for n in range(10)])

    def test_done_during_the_intro_is_ignored(self):
        s = self.session()
        self.assertFalse(s.finish())
        s._set(stage="names")
        self.assertFalse(s.finish())
        self.assertFalse(s.done.is_set())

    def test_only_sounds_left_out_still_end_the_step(self):
        s = self.session(mic=CutStartMic(names=0))
        s.start().thread.join(30)
        state = s.snapshot()
        self.assertEqual(state["stage"], "done")
        self.assertEqual(state["names"], 0)
        self.assertEqual([t["why"] for t in state["takes"]], [wake.TAKE_CUT_START])
        self.assertIn(ears_train.NONE_HEARD, s.speaker.said)

    def test_nothing_said_ends_the_step(self):
        s = self.session(mic=WordMic(names=0))
        s.start().thread.join(30)
        self.assertEqual(s.snapshot()["stage"], "done")
        self.assertIn(ears_train.NONE_HEARD, s.speaker.said)

    def test_start_over_sets_the_old_takes_aside(self):
        pos = wake.SAMPLES / "pos"
        pos.mkdir(parents=True)
        wake.write_wav(pos / "000.wav", np.zeros(100, dtype=np.float32))
        s = self.session(fresh=True)
        s.start().thread.join(30)
        aside = list(wake.SAMPLES.glob("pos.before-*/000.wav"))
        self.assertEqual(len(aside), 1)
        self.assertEqual(len(list((wake.SAMPLES / "recordings").glob("*.wav"))), 1)
        self.assertEqual(s.snapshot()["takes"][0]["file"], "000.wav")

    def test_retrain_skips_the_recording_and_never_takes_the_mic(self):
        s = self.session(retrain=True)
        self.assertFalse(s.holds_mic)
        s.start().thread.join(10)
        state = s.snapshot()
        self.assertEqual(state["stage"], "done")
        self.assertEqual(state["takes"], [])

    def test_a_quiet_learning_says_nothing(self):
        s = self.session(retrain=True, quiet=True)
        s.start().thread.join(10)
        self.assertEqual(s.snapshot()["stage"], "done")
        self.assertEqual(s.speaker.said, [])

    def test_a_failed_learning_says_why(self):
        def broken(cancel):
            yield {"error": "only 3 usable recordings of the name, 10 or more needed"}

        s = self.session(retrain=True, learn=broken)
        s.start().thread.join(10)
        self.assertEqual(s.snapshot()["stage"], "failed")
        self.assertIn("10 or more", s.snapshot()["error"])


class TestNameSpans(unittest.TestCase):
    """The loudness curve alone finds each name in one long take."""

    def take(self, *bursts, seconds=12.0):
        audio = np.random.default_rng(0).normal(0, 0.002, int(seconds * wake.RATE)).astype(np.float32)
        for start, length in bursts:
            a = int(start * wake.RATE)
            n = min(int(length * wake.RATE), len(audio) - a)
            audio[a:a + n] += 0.3 * np.sin(np.arange(n) / 3)
        return audio

    def spans(self, audio):
        return wake.name_spans(wake.envelope_db(audio))

    def test_each_name_between_breaks_is_one(self):
        audio = self.take(*[(0.5 + i * 1.1, 0.55) for i in range(8)])
        spans = self.spans(audio)
        self.assertEqual(len(spans), 8)
        words = wake.cut_names(audio, spans)
        self.assertTrue(all(wake.judge(w)["ok"] for w in words))

    def test_a_cut_off_name_a_click_and_a_run_of_talk_are_left_out(self):
        audio = self.take((0.0, 0.4), (1.5, 0.55), (2.8, 0.08), (4.0, 0.55), (5.5, 3.0), (9.5, 0.55), (11.8, 0.2))
        self.assertEqual([round(a * wake.HOP / wake.RATE, 1) for a, _ in self.spans(audio)], [1.5, 4.0, 9.5])

    def test_each_take_left_out_says_why_and_a_bare_click_is_not_a_take(self):
        audio = self.take((0.0, 0.4), (1.5, 0.55), (2.8, 0.08), (4.0, 0.15), (5.5, 3.0), (11.8, 0.2))
        found = wake.name_takes(wake.envelope_db(audio))
        self.assertEqual([t["why"] for t in found],
                         [wake.TAKE_CUT_START, "", wake.TAKE_SHORT, wake.TAKE_LONG, wake.TAKE_CUT_END])

    def test_a_take_said_slower_or_softer_than_the_rest_is_kept(self):
        # Six quick names, then one drawn out and one run together: the old median rule
        # threw both away, and those are the ones the model needs.
        bursts = [(0.5 + i * 1.1, 0.45) for i in range(6)] + [(7.2, 0.95), (8.8, 1.4)]
        audio = self.take(*bursts)
        audio[int(10.6 * wake.RATE): int(11.1 * wake.RATE)] += 0.03 * np.sin(np.arange(int(0.5 * wake.RATE)) / 3)
        self.assertEqual(len(self.spans(audio)), 9)

    def test_two_names_run_together_are_kept_as_one_take(self):
        bursts = [(0.5 + i * 1.1, 0.55) for i in range(6)] + [(7.5, 0.55), (8.12, 0.55)]
        self.assertEqual(len(self.spans(self.take(*bursts))), 7)

    def test_a_sound_still_going_is_not_counted_until_it_ends(self):
        db = wake.envelope_db(self.take((1.0, 0.5), (2.5, 2.0), seconds=3.0))
        self.assertEqual([t["ok"] for t in wake.name_takes(db, live=True)], [True])
        self.assertEqual([t["why"] for t in wake.name_takes(db)], ["", wake.TAKE_CUT_END])

    def test_a_cut_never_reaches_the_next_name(self):
        audio = self.take((1.0, 0.5), (1.8, 0.5))
        spans = self.spans(audio)
        first, second = wake.cut_names(audio, spans)
        self.assertLessEqual(len(first), int(0.5 * wake.RATE) + int(0.3 * wake.RATE) + int(0.15 * wake.RATE) + 2 * wake.HOP)
        self.assertLess(len(wake.between_names(audio, wake.envelope_db(audio))), len(audio))

    def test_a_pad_stops_short_of_a_sound_left_out(self):
        audio = self.take((1.0, 0.5), (1.7, 0.08))
        db = wake.envelope_db(audio)
        spans = self.spans(audio)
        self.assertEqual(len(spans), 1)
        word = wake.cut_names(audio, spans, around=wake.sounds(db))[0]
        self.assertTrue(wake.judge(word)["ok"])
        self.assertLess(len(word), int(0.5 * wake.RATE) + int(0.3 * wake.RATE) + int(0.12 * wake.RATE))

    def test_names_left_out_never_end_up_in_the_room(self):
        bursts = [(0.5 + i * 1.1, 0.55) for i in range(6)] + [(7.5, 0.55), (8.12, 0.55), (11.7, 0.4)]
        audio = self.take(*bursts)
        room = wake.between_names(audio, wake.envelope_db(audio))
        self.assertLess(float(np.max(np.abs(room))), 0.05)


class TestTakeWord(unittest.TestCase):
    """Training uses every saved take; only one with no sound in it is dropped."""

    def take(self, *bursts, seconds=1.2):
        audio = np.random.default_rng(0).normal(0, 0.002, int(seconds * wake.RATE)).astype(np.float32)
        for start, length in bursts:
            a = int(start * wake.RATE)
            n = min(int(length * wake.RATE), len(audio) - a)
            audio[a:a + n] += 0.3 * np.sin(np.arange(n) / 3)
        return audio

    def test_takes_the_old_judge_left_out_are_used(self):
        for bursts in [((0.0, 0.5),), ((0.7, 0.5),), ((0.1, 0.3), (0.65, 0.3)), ((0.2, 0.08),)]:
            audio = self.take(*bursts)
            self.assertNotEqual(wake.judge(audio)["code"], "ok")
            self.assertGreater(len(wake.take_word(audio)), 0, bursts)

    def test_a_take_with_both_sounds_keeps_both(self):
        word = wake.take_word(self.take((0.1, 0.3), (0.65, 0.3)))
        self.assertGreaterEqual(len(word), int(0.85 * wake.RATE))

    def test_silence_and_steady_noise_are_dropped(self):
        self.assertEqual(len(wake.take_word(self.take())), 0)
        self.assertEqual(len(wake.take_word(np.zeros(wake.RATE, dtype=np.float32))), 0)
        hiss = np.random.default_rng(1).normal(0, 0.006, wake.RATE).astype(np.float32)
        self.assertEqual(len(wake.take_word(hiss)), 0)

    def test_the_short_check_counts_every_take_with_sound(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(wake, "SAMPLES", Path(tmp.name)):
            for n in range(10):
                wake.write_wav(Path(tmp.name) / "pos" / f"{n:03d}.wav", self.take((0.0, 0.5)))
            self.assertFalse(ears_api.ears_samples_short())
            for n in range(10):
                wake.write_wav(Path(tmp.name) / "pos" / f"{n:03d}.wav", self.take())
            self.assertTrue(ears_api.ears_samples_short())


class TestMissedTakes(unittest.TestCase):
    """Takes the last model sleeps through are learned more often, never less."""

    def test_missed_takes_are_drawn_more_often(self):
        words = [np.full(100, i + 1, dtype=np.float32) for i in range(3)]
        mine = {k: [] for k in ("room", "noise", "ambient", "speech", "notname", "live-pos", "live-neg", "other")}

        def embed(clips):
            return np.zeros((len(clips), wake.FRAMES, 96), dtype=np.float32)

        with mock.patch.object(wake, "place", lambda w, *a, **k: w), mock.patch.object(wake, "embed", embed):
            built = wake._build(words, mine, [], np.random.default_rng(0), per_word=5,
                                weights=[1, wake.MISSED_WEIGHT, 1])
        self.assertEqual(len(built["pos"]), 15)
        shares = built["weights"].reshape(3, 5).sum(axis=1)
        np.testing.assert_allclose(shares, [1, wake.MISSED_WEIGHT, 1])

    def test_no_model_marks_none(self):
        with mock.patch.object(wake, "trained", return_value=False):
            self.assertEqual(wake.missed_by_model([np.zeros(10)] * 3), [False] * 3)

    def test_a_model_that_cannot_be_read_marks_none(self):
        notes = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(wake, "trained", return_value=True), \
                mock.patch.object(wake, "MODEL", Path(tmp.name) / "missing.onnx"):
            self.assertEqual(wake.missed_by_model([np.zeros(10)] * 2, progress=notes.append), [False] * 2)
        self.assertEqual(len(notes), 1)


class TestJudge(unittest.TestCase):
    """Every redo names its real problem."""

    def take(self, *bursts, seconds=2.6):
        audio = np.random.default_rng(0).normal(0, 0.002, int(seconds * wake.RATE)).astype(np.float32)
        for start, length in bursts:
            a = int(start * wake.RATE)
            n = min(int(length * wake.RATE), len(audio) - a)
            audio[a:a + n] += 0.3 * np.sin(np.arange(n) / 3)
        return audio

    def code(self, audio, typical=None):
        return wake.judge(audio, typical)["code"]

    def test_verdicts(self):
        self.assertEqual(self.code(self.take()), "nothing")
        self.assertEqual(self.code(self.take((0.0, 0.5))), "early")
        self.assertEqual(self.code(self.take((2.2, 0.5))), "late")
        self.assertEqual(self.code(self.take((1.0, 0.1))), "short")
        self.assertEqual(self.code(self.take((0.4, 0.5), (1.6, 0.5))), "two")
        self.assertEqual(self.code(self.take((0.3, 1.8)), typical=0.6), "long")
        self.assertEqual(self.code(self.take((0.6, 0.6))), "ok")

    def test_a_click_after_the_name_does_not_make_it_long(self):
        verdict = wake.judge(self.take((0.5, 0.6), (2.0, 0.06)))
        self.assertEqual(verdict["code"], "ok")
        self.assertAlmostEqual(verdict["seconds"], 0.6, delta=0.1)

    def test_loud_enough_to_clip_is_fine(self):
        audio = self.take()
        audio[8000:16000] = np.clip(3.0 * np.sin(np.arange(8000) / 3), -1, 1)
        self.assertTrue(wake.judge(audio)["ok"])


class TestApi(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, value in (("WAKE_CLIPS", Path(tmp.name)), ("WAKE_LOG", Path(tmp.name) / "log.json")):
            patch = mock.patch.object(ears_api, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.live = ears_api.Live()
        self.started = []

        def start(fresh, retrain, quiet=False, word="diablo"):
            session = mock.Mock(active=True, holds_mic=True)
            session.snapshot.return_value = {"stage": "intro"}
            started = (fresh, retrain) if not quiet else (fresh, retrain, "quiet")
            self.started.append(started if word == "diablo" else started + (word,))
            return session

        self.on = [True]
        self.controller = ears_api.Controller(
            self.live, start, lambda: self.on[0], lambda v: self.on.__setitem__(0, v),
            lambda: 0.05, lambda: 0.0)
        self.server = ears_api.serve(self.controller, port=0)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()

    def call(self, path, body=None, header=True):
        headers = {"Content-Type": "application/json"}
        if header:
            headers["X-Diablo-Ears"] = "1"
        req = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers=headers, method="GET" if body is None else "POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_status_carries_the_live_meter(self):
        self.live.score(0.4, 0.8)
        self.live.wake(0.9, 0.81, "answered")
        code, body = self.call("/v1/ears")
        self.assertEqual(code, 200)
        self.assertEqual(body["live"]["threshold"], 0.8)
        code, levels = self.call("/v1/ears/live")
        self.assertEqual((code, levels["mic"], levels["score"]), (200, 0.05, 0.4))
        self.assertEqual(body["live"]["threshold"], 0.8)
        self.assertEqual(body["wakes"][0]["outcome"], "answered")
        self.assertNotIn("places", body)

    def test_posts_need_the_header(self):
        code, _ = self.call("/v1/ears/train", {}, header=False)
        self.assertEqual(code, 403)
        self.assertEqual(self.started, [])

    def test_one_session_at_a_time(self):
        self.assertEqual(self.call("/v1/ears/train", {"fresh": True})[0], 200)
        self.assertEqual(self.started, [(True, False)])
        self.assertEqual(self.call("/v1/ears/train", {})[0], 409)

    def test_a_press_during_a_turn_waits_for_the_mic(self):
        # "waking" covers the gap between the wake word firing and the turn starting.
        told = []
        self.controller.on_wait = lambda: told.append(True)
        for state in ("waking", "listening", "speaking"):
            self.live.set_state(state)
            code, body = self.call("/v1/ears/train", {"fresh": True})
            self.assertEqual((code, body.get("waiting")), (200, True), state)
        self.assertEqual(self.started, [])
        self.assertEqual(len(told), 3)
        session = self.call("/v1/ears")[1]["session"]
        self.assertEqual((session["active"], session["stage"], session["said"]), (True, "waiting", ears_api.WAITING_LINE))
        # The turn ends and the loop hands the mic over: the setup starts once, as asked.
        self.assertTrue(self.controller.handover())
        self.assertFalse(self.controller.handover())
        self.assertEqual(self.started, [(True, False)])
        self.assertEqual(self.call("/v1/ears")[1]["session"], {"stage": "intro"})

    def test_how_he_says_stop_is_counted_taught_and_forgotten(self):
        learned = {"fewest": 3, "words": {"stop": 4, "no": 0, "nej": 0}}
        takes = mock.Mock(summary=mock.Mock(return_value=learned), ready=mock.Mock(return_value=True))
        with mock.patch.object(ears_api, "takes", takes), mock.patch.object(ears_api.modules, "on", lambda mid: mid == "talkover"):
            self.assertEqual(self.call("/v1/ears")[1]["stops"], learned)
            self.assertEqual(self.call("/v1/ears/stops/forget", {}, header=False)[0], 403)
            takes.forget.assert_not_called()
            self.assertEqual(self.call("/v1/ears/stops/forget", {}), (200, {"ok": True}))
            takes.forget.assert_called_once_with()
            takes.ready.return_value = False
            self.assertEqual(self.call("/v1/ears/train", {"word": "stops"})[0], 400)
            takes.ready.return_value = True
            self.assertEqual(self.call("/v1/ears/train", {"word": "stops", "fresh": True, "retrain": True})[0], 200)
        self.assertEqual(self.started, [(False, False, "stops")])

    def test_without_the_module_there_is_nothing_to_teach(self):
        with mock.patch.object(ears_api.modules, "on", lambda mid: False):
            self.assertIsNone(self.call("/v1/ears")[1]["stops"])
            self.assertEqual(self.call("/v1/ears/stops/forget", {})[0], 404)
            self.assertEqual(self.call("/v1/ears/train", {"word": "stops"})[0], 400)
        self.assertEqual(self.started, [])

    def test_a_waiting_start_that_fails_shows_why_and_keeps_the_ears_up(self):
        self.live.set_state("speaking")
        self.call("/v1/ears/train", {})
        self.controller.start_session = mock.Mock(side_effect=RuntimeError("no voice"))
        self.assertFalse(self.controller.handover())
        session = self.call("/v1/ears")[1]["session"]
        self.assertEqual((session["active"], session["stage"], session["error"]), (False, "failed", "no voice"))

    def test_stop_drops_a_start_still_waiting(self):
        self.live.set_state("speaking")
        self.call("/v1/ears/train", {})
        self.assertEqual(self.call("/v1/ears/train/stop", {})[0], 200)
        self.assertIsNone(self.call("/v1/ears")[1]["session"])
        self.assertFalse(self.controller.handover())
        self.assertEqual(self.started, [])

    def test_a_foreign_host_is_refused(self):
        req = urllib.request.Request(self.base + "/v1/ears/train", data=b"{}", method="POST",
                                     headers={"X-Diablo-Ears": "1", "Host": "evil.example:8758"})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(caught.exception.code, 403)
        self.assertEqual(self.started, [])


    def test_done_ends_the_name_step(self):
        self.call("/v1/ears/train", {})
        self.controller.session.finish.return_value = True
        code, body = self.call("/v1/ears/train/done", {})
        self.assertEqual((code, body["names"]), (200, True))
        self.controller.session.finish.assert_called_once()

    def test_a_press_while_he_learns_says_so(self):
        self.call("/v1/ears/train", {})
        self.controller.session.holds_mic = False
        code, body = self.call("/v1/ears/train", {})
        self.assertEqual(code, 409)
        self.assertIn("learning", body["error"])

    def test_listening_switch(self):
        code, body = self.call("/v1/ears/listen", {"on": False})
        self.assertEqual((code, body["listening"]), (200, False))


if __name__ == "__main__":
    unittest.main()

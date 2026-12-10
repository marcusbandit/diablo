"""Every wake from everyday use is kept to learn from: his calls as the name, misfires as not."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from voice import ears, ears_api, timeline, wake


class TestMisfire(unittest.TestCase):
    def test_lines_that_say_the_wake_was_not_him(self):
        for line in ("I didn't say it.", "I didn't say your name", "No, I didn't call you.", "That wasn't me",
                     "It was the video.", "The video said it", "the TV did", "False alarm.", "Not you.",
                     "I wasn't talking to you", "Nobody called you.", "Sorry, that was YouTube.",
                     "That's not for you", "Oh, the speakers did.", "That was someone else.",
                     "No, I didn't call you, the video did.", "Misfire.", "You misheard."):
            self.assertTrue(ears.misfired(line), line)

    def test_requests_and_a_change_of_mind_are_not_misfires(self):
        for line in ("Never mind.", "Dismiss.", "Turn the lights off.", "What did the video say about Rust?",
                     "Play the last video.", "I didn't say goodbye to Alex yesterday", "The video was too loud.",
                     "That was the game I told you about.", "It was the video I watched yesterday, find it",
                     "Not now.", "", "I didn't want to watch this, skip it.",
                     "I didn't want it that loud, turn it down.", "False alarm, actually turn on the lights.",
                     "I didn't mean that, I meant the kitchen lights.", "Nobody asked, but what's the weather?",
                     "You misheard, I said lights off."):
            self.assertFalse(ears.misfired(line), line)

    def test_a_long_line_is_never_a_misfire(self):
        self.assertFalse(ears.misfired("I didn't say it to you but can you still look up the weather for tomorrow please"))


class TestLabel(unittest.TestCase):
    def test_what_came_after_the_name_labels_the_wake(self):
        cases = [
            ({"outcome": "heard nothing"}, "neg"),
            ({"outcome": "noise", "text": "uh"}, "neg"),
            ({"outcome": "misfire", "text": "the video did"}, "neg"),
            ({"text": "turn the lights off"}, "pos"),
            ({"outcome": "dismissed", "text": "never mind"}, "pos"),
            ({"outcome": "refused, voice 0.41"}, None),
            ({"outcome": "speech to text failed"}, None),
            ({"outcome": "failed", "text": "lights"}, None),
            ({}, None),
        ]
        for info, want in cases:
            self.assertEqual(ears.wake_label(info), want, info)


class TestKeepLive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(wake, "SAMPLES", Path(self.tmp.name))
        patch.start()
        self.addCleanup(patch.stop)

    def test_each_label_has_its_folder_and_the_newest_are_kept(self):
        clip = np.zeros(int(wake.CLIP_S * wake.RATE), dtype=np.float32)
        with mock.patch.object(wake, "LIVE_KEEP", 3):
            for i in range(5):
                wake.keep_live(clip, "pos", at=1000 + i)
            wake.keep_live(clip, "neg", at=2000)
        pos = sorted(p.stem for p in (wake.SAMPLES / "live-pos").glob("*.wav"))
        self.assertEqual(pos, ["1002000", "1003000", "1004000"])
        self.assertEqual(wake.live_counts(), {"pos": 3, "neg": 1})
        self.assertEqual(wake.live_counts(since=1003.5), {"pos": 1, "neg": 1})

    def test_keep_wake_skips_an_unsure_turn(self):
        self.assertIsNone(ears.keep_wake(np.zeros(10, dtype=np.float32), None))
        self.assertFalse((wake.SAMPLES / "live-pos").exists())

    def test_live_wakes_go_in_as_heard_and_varied(self):
        rng = np.random.default_rng(0)
        clips = [np.full(int(1.5 * wake.RATE), 0.1, dtype=np.float32) for _ in range(3)]
        out = wake._live_copies(clips, rng, None)
        self.assertEqual(len(out), 3 * wake.LIVE_COPIES)
        self.assertTrue(all(len(c) == int(wake.CLIP_S * wake.RATE) for c in out))
        with mock.patch.object(wake, "LIVE_BUDGET", 4):
            self.assertEqual(len(wake._live_copies(clips, rng, None)), 3)


class TestAutolearn(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        for target, name, value in ((wake, "SAMPLES", root / "samples"),
                                    (ears_api, "AUTO_LEARN_FILE", root / "autolearn.json"),
                                    (ears_api, "WAKE_CLIPS", root / "wakes"),
                                    (ears_api, "WAKE_LOG", root / "wakes" / "log.json")):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.started = []

        def start(fresh, retrain, quiet=False, word="diablo"):
            self.started.append((fresh, retrain, quiet) if word == "diablo" else (fresh, retrain, quiet, word))
            return mock.Mock(active=True, holds_mic=False)

        self.controller = ears_api.Controller(ears_api.Live(), start, lambda: True, lambda v: None,
                                              lambda: 0.0, lambda: 0.0)
        self.now = time.time()
        trained = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.now - 3600))
        for name, value in (("trained", lambda word=None: wake.word_of(word).name == "diablo"),
                            ("meta", lambda word=None: {"trained_at": trained})):
            patch = mock.patch.object(wake, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def wakes(self, n, ago=60):
        clip = np.zeros(1600, dtype=np.float32)
        for i in range(n):
            wake.keep_live(clip, "pos" if i % 2 else "neg", at=self.now - ago + i)

    def test_enough_new_wakes_start_a_quiet_learning(self):
        self.wakes(ears_api.AUTO_LEARN_AFTER)
        self.assertTrue(self.controller.autolearn(now=self.now))
        self.assertEqual(self.started, [(False, True, True)])
        # Not again so soon, even with more wakes and the last one done.
        self.controller.session.active = False
        self.wakes(ears_api.AUTO_LEARN_AFTER, ago=-10)
        self.assertFalse(self.controller.autolearn(now=self.now + 60))
        self.assertEqual(len(self.started), 1)
        self.assertTrue(self.controller.autolearn(now=self.now + ears_api.AUTO_LEARN_EVERY_S + 1))

    def test_a_try_that_kept_the_old_model_needs_new_wakes(self):
        self.wakes(ears_api.AUTO_LEARN_AFTER)
        self.assertTrue(self.controller.autolearn(now=self.now))
        self.controller.session.active = False
        # The model was not replaced: the same wakes never start another learning.
        self.assertFalse(self.controller.autolearn(now=self.now + ears_api.AUTO_LEARN_EVERY_S + 1))
        self.assertEqual(len(self.started), 1)

    def test_wakes_kept_during_a_learning_count_for_the_next(self):
        with mock.patch.object(wake, "meta", lambda word=None: {"trained_at": "2030-01-01T00:00:00", "samples_at": self.now - 120}):
            self.wakes(ears_api.AUTO_LEARN_AFTER)
            self.assertTrue(self.controller.autolearn(now=self.now))

    def test_too_few_or_only_old_wakes_wait(self):
        self.wakes(ears_api.AUTO_LEARN_AFTER - 1)
        self.assertFalse(self.controller.autolearn(now=self.now))
        self.wakes(10, ago=2 * 3600)
        self.assertFalse(self.controller.autolearn(now=self.now))
        self.assertEqual(self.started, [])

    def test_never_beside_a_setup(self):
        self.wakes(ears_api.AUTO_LEARN_AFTER)
        self.controller.session = mock.Mock(active=True)
        self.assertFalse(self.controller.autolearn(now=self.now))
        self.assertEqual(self.started, [])


class TestMisfireTurn(unittest.TestCase):
    def turn(self, text, woken=True):
        heard = ears.Heard(np.full(1600, 0.5, dtype=np.float32), True, text)
        tl = timeline.Timeline("wake")
        if woken:
            tl.mark("fired")
        with mock.patch.object(ears, "record", return_value=heard), \
                mock.patch.object(ears, "talk_ok", return_value=(True, 1.0)), \
                mock.patch.object(ears, "sound_slack", return_value=0.0), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears, "chime") as chime, \
                mock.patch.object(ears, "recordings"), mock.patch.object(ears, "surroundings") as around, \
                mock.patch.object(ears.speakers, "Hold"), mock.patch.object(ears, "tour_line", return_value=None), \
                mock.patch.object(ears, "dismiss") as dismiss, \
                mock.patch.object(ears, "local_line", return_value=None), \
                mock.patch.object(ears, "answer_or_background", return_value=None) as answer:
            around.Snapshot.return_value.get.return_value = ([], None)
            got = ears.turn(None, mock.Mock(get=lambda: {}), None, None, woke_at=10.0 if woken else None, tl=tl)
        return got, tl, chime, dismiss, answer

    def test_he_says_it_was_not_him_and_diablo_goes_back_to_sleep(self):
        got, tl, chime, dismiss, answer = self.turn("The video did.")
        self.assertIs(got, False)
        self.assertEqual(tl.info["outcome"], "misfire")
        self.assertEqual(ears.wake_label(tl.info), "neg")
        chime.play.assert_any_call("never")
        dismiss.assert_not_called()
        answer.assert_not_called()

    def test_a_follow_up_line_is_never_a_misfire(self):
        got, tl, _, _, answer = self.turn("The video did.", woken=False)
        self.assertNotEqual(tl.info.get("outcome"), "misfire")
        answer.assert_called_once()


class TestNameGetsNoSlack(unittest.TestCase):
    """2026-12-10: a YouTube video woke Milim at a voice of 0.760 against her 0.815, let in by
    the 0.1 slack the wake check got while the speakers played."""

    def check(self, score):
        audio = np.zeros(wake.RATE, dtype=np.float32)
        with mock.patch.object(wake, "meta", return_value={"speaker_min": 0.815}), \
                mock.patch.object(wake, "speaker_score", return_value=score):
            return ears.name_ok(audio, {}, word="milim")

    def test_the_video_under_the_bar_is_refused_with_sound_playing(self):
        self.assertEqual(self.check(0.760), (False, 0.760))

    def test_his_lowest_real_call_with_sound_playing_still_passes(self):
        self.assertEqual(self.check(0.849), (True, 0.849))

    def test_the_wake_path_uses_the_bare_bar(self):
        # loop() has no test harness; this keeps the slack from coming back into the wake check.
        import inspect

        source = inspect.getsource(ears.loop)
        self.assertIn("name_ok(", source)
        self.assertNotIn("sound_slack(", source)


if __name__ == "__main__":
    unittest.main()

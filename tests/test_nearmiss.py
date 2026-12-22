"""Sounds that came near a name and woke nobody are kept once each, judged by Alex alone, and his
answer is what files them for training."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from voice import clips, ears, ears_api, hubclient, quiet, wake
from voice.modules.nearmiss import nearmiss

BARS = {"diablo": 0.97, "milim": 0.97}
NOW = 1_800_000_000.0


def block(n):
    return np.full(wake.CHUNK, n / 1000, dtype=np.float32)


def quiet_then(scores, before=30, after=20):
    return [0.0] * before + list(scores) + [0.0] * after


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for owner, name, value in ((wake, "DATA", self.root), (wake, "SAMPLES", self.root / "samples"),
                                   (wake, "META", self.root / "diablo.json"),
                                   (nearmiss, "REVIEW", self.root / "state/review.json"),
                                   (clips, "INBOX", self.root / "inbox")):
            patch = mock.patch.object(owner, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def put(self, word="diablo", score=0.5, at=None, level=0.1, seconds=2.48, **more):
        audio = np.full(int(seconds * wake.RATE), level, dtype=np.float32)
        return nearmiss.save(audio, {"word": word, "score": score, "share": score / 0.97, "end_s": 2.0,
                                     "why": "score", **more}, now=at or time.time())

    def filed(self, word, kind):
        return sorted((wake.word_of(word).samples / kind).glob("*.wav"))


class TestCollector(unittest.TestCase):
    def run_scores(self, scores, other=None, **kw):
        kept = []
        collector = nearmiss.Collector(keep=lambda audio, about: kept.append((audio, about)), **kw)
        for i, score in enumerate(scores):
            collector.feed(block(i), {"diablo": score, "milim": (other or {}).get(i, 0.0)}, BARS, i * 0.08)
        return kept, collector

    def test_one_utterance_gives_one_clip_around_its_highest_moment(self):
        kept, _ = self.run_scores(quiet_then([0.3, 0.4, 0.1, 0.6, 0.7, 0.3, 0.1, 0.5, 0.5]))
        self.assertEqual(len(kept), 1)
        audio, about = kept[0]
        self.assertEqual((about["word"], about["score"], about["why"]), ("diablo", 0.7, "score"))
        self.assertEqual(about["stamp"], 34 * 0.08)
        self.assertEqual(about["end_s"], 2.0)
        self.assertEqual(len(audio), 31 * wake.CHUNK)
        self.assertAlmostEqual(float(audio[int(about["end_s"] * wake.RATE) - 1]), 34 / 1000, places=5)

    def test_two_calls_apart_give_two_clips(self):
        kept, _ = self.run_scores(quiet_then([0.5, 0.5] + [0.0] * 15 + [0.6, 0.6]))
        self.assertEqual([about["score"] for _, about in kept], [0.5, 0.6])

    def test_a_blip_and_everything_under_the_floor_leave_nothing(self):
        self.assertEqual(self.run_scores(quiet_then([0.9]))[0], [])
        self.assertEqual(self.run_scores(quiet_then([nearmiss.FLOOR - 0.01] * 20))[0], [])

    def test_single_blips_never_add_up_to_a_clip_of_another_moment(self):
        kept, _ = self.run_scores(quiet_then([0.9, 0, 0] + [0.3, 0, 0] * 60 + [0.4, 0.5]))
        self.assertEqual([(about["score"], about["end_s"]) for _, about in kept], [(0.5, 2.0)])

    def test_a_long_stretch_of_hits_is_still_one_short_clip(self):
        kept, _ = self.run_scores(quiet_then([0.6] * 200))
        self.assertEqual(len(kept), 1)
        self.assertLess(len(kept[0][0]) / wake.RATE, 3.0)

    def test_both_names_at_once_go_to_the_nearer_one(self):
        kept, _ = self.run_scores(quiet_then([0.3] * 4), other={i: 0.8 for i in range(30, 34)})
        self.assertEqual([about["word"] for _, about in kept], ["milim"])

    def test_over_the_threshold_but_too_short_to_wake_is_kept(self):
        kept, _ = self.run_scores(quiet_then([0.99, 0.99, 0.99]))
        self.assertEqual(kept[0][1]["share"], 1.0)

    def test_a_wake_leaves_no_near_miss(self):
        kept, collector = self.run_scores([0.0] * 30 + [0.5, 0.99, 0.99])
        collector.flush(woke=True)
        self.assertEqual(kept, [])

    def test_a_sound_cut_short_by_a_turn_is_kept(self):
        kept, collector = self.run_scores([0.0] * 30 + [0.5, 0.6, 0.1])
        collector.flush()
        self.assertEqual(len(kept), 1)
        self.assertEqual(len(kept[0][0]), 26 * wake.CHUNK)

    def test_a_wake_refused_on_the_voice_is_kept_with_both_scores(self):
        kept, collector = self.run_scores([0.0] * 30 + [0.99] * 5)
        collector.refused("diablo", 0.99, 0.74, 34 * 0.08)
        collector.flush(woke=True)
        self.assertEqual((kept[0][1]["why"], kept[0][1]["voice"]), ("voice", 0.74))


class TestKept(Case):
    def test_it_waits_outside_every_folder_training_reads(self):
        path = self.put("milim", 0.4, at=NOW)
        self.assertEqual(path.parent, self.root / "unconfirmed")
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        about = json.loads(path.with_suffix(".json").read_text())
        self.assertEqual((about["word"], about["score"], about["heard_at"]), ("milim", 0.4, NOW))
        with mock.patch("voice.denoise.ensure_clean"):
            for word in wake.WORDS:
                pos, mine, confusable = wake.load_samples(word)
                self.assertEqual((pos, confusable, sum(len(v) for v in mine.values())), ([], [], 0))

    def test_old_ones_expire_and_the_least_promising_go_first(self):
        self.put(score=0.9, at=NOW - nearmiss.MAX_AGE_S - 5)
        self.assertEqual(nearmiss.expire(NOW), 1)
        self.assertEqual(list((self.root / "unconfirmed").iterdir()), [])
        with mock.patch.object(nearmiss, "MAX_KEPT", 2):
            for i, score in enumerate((0.6, 0.3, 0.5)):
                self.put(score=score, at=NOW + i)
        self.assertEqual([row["score"] for row in nearmiss.waiting()], [0.6, 0.5])
        self.assertEqual(len(list((self.root / "unconfirmed").iterdir())), 4)

    def test_nothing_kept_yet_expires_quietly(self):
        self.assertEqual(nearmiss.expire(), 0)


class TestReview(Case):
    def setUp(self):
        super().setUp()
        self.played = []

    def step(self, action, clip=None, ok=True):
        def play(path):
            self.played.append(wake.read_wav(path))
            return ok, "" if ok else "he is muted"

        return nearmiss.review(action, clip=clip, play=play)

    def test_yes_files_a_call_and_no_files_a_misfire_each_playing_the_next(self):
        now = time.time()
        self.put("diablo", 0.4, at=now - 3)
        self.put("milim", 0.9, at=now - 2)
        first = self.step("next")
        self.assertEqual((first["clip"]["word"], first["left"]), ("milim", 2))
        second = self.step("yes", first["clip"]["id"])
        self.assertEqual((second["filed"], second["word"], second["clip"]["word"], second["left"]),
                         ("yes", "milim", "diablo", 1))
        last = self.step("no", second["clip"]["id"])
        self.assertEqual((last["filed"], last["word"], last["done"], last["left"]), ("no", "diablo", True, 0))
        self.assertEqual(len(self.played), 2)
        self.assertEqual([len(self.filed(*where)) for where in
                          (("milim", "live-pos"), ("milim", "live-neg"), ("diablo", "live-pos"), ("diablo", "live-neg"))],
                         [1, 0, 0, 1])
        self.assertEqual(nearmiss.waiting(), [])

    def test_training_gets_the_two_seconds_up_to_the_highest_moment_unchanged(self):
        self.put(level=0.02)
        clip = self.step("next")["clip"]["id"]
        self.step("yes", clip)
        path = self.filed("diablo", "live-pos")[0]
        audio = wake.read_wav(path)
        self.assertEqual(len(audio), int(wake.CLIP_S * wake.RATE))
        self.assertAlmostEqual(float(audio[100]), 0.02, places=3)
        self.assertGreater(float(self.played[0][100]), 0.2)
        about = json.loads(path.with_suffix(".json").read_text())
        self.assertTrue(about["reviewed"])
        with mock.patch("voice.denoise.ensure_clean"):
            self.assertEqual(len(wake.load_samples("diablo")[1]["live-pos"]), 1)

    def test_an_answer_about_another_clip_files_nothing(self):
        self.put()
        playing = self.step("next")["clip"]["id"]
        for action in ("yes", "no", "skip"):
            found = self.step(action, "1700000000000")
            self.assertEqual((found["ok"], found["clip"]["id"]), (False, playing))
        self.assertFalse(self.step("yes")["ok"])
        self.assertEqual(len(nearmiss.waiting()), 1)

    def test_a_retried_yes_does_not_file_the_next_clip(self):
        now = time.time()
        self.put(score=0.9, at=now - 2)
        self.put(score=0.4, at=now - 1)
        first = self.step("next")["clip"]["id"]
        self.step("yes", first)
        self.assertFalse(self.step("yes", first)["ok"])
        self.assertEqual(len(self.filed("diablo", "live-pos")), 1)
        self.assertEqual(len(nearmiss.waiting()), 1)

    def test_again_stop_and_carrying_on_stay_on_the_same_clip(self):
        now = time.time()
        self.put(score=0.5, at=now - 3)
        first = self.step("next")["clip"]["id"]
        self.assertEqual(self.step("again")["clip"]["id"], first)
        self.assertEqual(self.step("stop")["left"], 1)
        self.put(score=0.95, at=now - 1)
        self.assertEqual(self.step("next")["clip"]["id"], first)
        self.assertEqual(len(self.played), 3)

    def test_skipped_ones_come_back_once_the_rest_are_judged(self):
        now = time.time()
        self.put(score=0.9, at=now - 2)
        self.put(score=0.4, at=now - 1)
        first = self.step("next")["clip"]["id"]
        second = self.step("skip", first)["clip"]["id"]
        self.assertNotEqual(first, second)
        ended = self.step("no", second)
        self.assertEqual((ended["done"], ended["left"], ended["skipped"]), (True, 1, 1))
        self.assertEqual(self.step("next")["clip"]["id"], first)

    def test_a_clip_that_cannot_play_or_save_still_waits(self):
        self.put()
        found = self.step("next", ok=False)
        self.assertEqual((found["ok"], found["why"]), (False, "he is muted"))
        self.assertNotIn("clip", found)
        unheard = nearmiss.waiting()[0]["id"]
        self.assertFalse(self.step("yes", unheard)["ok"])
        self.step("next")
        with mock.patch.object(wake, "keep_live", return_value=None):
            self.assertFalse(self.step("yes", unheard)["ok"])
        self.assertEqual(len(nearmiss.waiting()), 1)
        self.assertTrue(self.step("yes", unheard)["ok"])

    def test_an_unreadable_clip_is_dropped_and_the_next_one_plays(self):
        now = time.time()
        for at, score in ((now - 3, 0.9), (now - 2, 0.6), (now - 1, 0.4)):
            self.put(score=score, at=at)
        first = self.step("next")["clip"]["id"]
        nearmiss.waiting()[1]["path"].write_bytes(b"")
        found = self.step("yes", first)
        self.assertEqual((found["filed"], found["clip"]["score"], found["left"]), ("yes", 0.4, 1))

    def test_his_voice_near_the_bar_comes_before_a_stranger(self):
        (self.root / "diablo.json").write_text(json.dumps({"speaker_min": 0.8}))
        now = time.time()
        self.put(score=0.99, at=now - 3, voice=0.4, why="voice")
        self.put(score=0.99, at=now - 2, voice=0.79, why="voice")
        self.assertEqual([row["voice"] for row in nearmiss.waiting()], [0.79, 0.4])

    def test_judged_clips_are_never_pruned(self):
        self.put()
        self.step("yes", self.step("next")["clip"]["id"])
        judged = self.filed("diablo", "live-pos")[0]
        with mock.patch.object(wake, "LIVE_KEEP", 2):
            for i in range(4):
                wake.keep_live(np.zeros(100, dtype=np.float32), "pos", at=time.time() + 10 + i)
        left = self.filed("diablo", "live-pos")
        self.assertIn(judged, left)
        self.assertEqual(len(left), 2)

    def test_the_panel_plays_through_the_speaker_queue_and_leaves_no_copy(self):
        self.put()
        loaded = []
        controller = ears_api.Controller(ears_api.Live(), None, lambda: True, None, lambda: 0, lambda: 0,
                                         on_clip=lambda paths: (loaded.append(clips.load(paths[0])) or True, "", 2.5))
        code, found = controller.review({"action": "next"})
        self.assertEqual((code, found["ok"], len(loaded)), (200, True, 1))
        self.assertEqual([p for p in (self.root / "inbox").rglob("*") if p.is_file()], [])
        self.assertEqual(controller.review({"action": "dance"})[0], 409)
        for quiet_one, holds, code in ((True, False, 200), (False, False, 409), (True, True, 409)):
            controller.session = SimpleNamespace(active=True, quiet=quiet_one, holds_mic=holds)
            self.assertEqual(controller.review({"action": "again"})[0], code)


class TestGuests(Case):
    ABOUT = {"word": "diablo", "score": 0.5, "share": 0.5, "end_s": 2.0, "stamp": 1.0, "why": "score"}

    def keep(self, report, tap=None):
        started = []
        with mock.patch.object(ears, "REPORT", report), \
                mock.patch.object(ears.threading, "Thread", lambda **kw: started.append(kw) or mock.Mock()):
            return ears.keep_near_miss(np.zeros(10, dtype=np.float32), self.ABOUT, tap)

    def report(self, guests, age=0.0):
        with mock.patch.object(ears.HubReport, "_run"):
            report = ears.HubReport({})
        report.guests, report.told_at = guests, time.monotonic() - age
        return report

    def test_kept_only_when_the_hub_lately_said_nobody_is_over(self):
        self.assertTrue(self.keep(self.report(False)))
        self.assertFalse(self.keep(self.report(True)))
        self.assertFalse(self.keep(self.report(None)))
        self.assertFalse(self.keep(self.report(False, age=300)))
        self.assertFalse(self.keep(None))

    def test_not_when_the_speakers_carried_it(self):
        bars = []

        def said_name(at, bar):
            bars.append(bar)
            return True

        self.assertFalse(self.keep(self.report(False), SimpleNamespace(said_name=said_name)))
        self.assertEqual(bars, [0.25])

    def test_the_report_brings_the_answer_back(self):
        reply = mock.Mock(json=lambda: {"ok": True, "guests": True})
        with mock.patch.object(hubclient.httpx, "post", return_value=reply):
            self.assertEqual(hubclient.report_ears({"hub_url": "http://hub"}, "asleep")["guests"], True)
        with mock.patch.object(hubclient.httpx, "post", side_effect=hubclient.httpx.ConnectError("down")):
            self.assertIsNone(hubclient.report_ears({"hub_url": "http://hub"}, "asleep"))


class Over(Exception):
    pass


class ScriptMic:
    overflows = 0

    def __init__(self, n):
        self.left, self.at = n, time.monotonic()

    def read(self, timeout=1.0):
        if not self.left:
            raise Over
        self.left -= 1
        self.at += 0.08
        return self.at, block(1)

    def drain(self):
        pass

    def backlog(self):
        return 0


class ScriptDetector:
    def __init__(self, scores):
        self.script, self.run, self.last = list(scores), 0, 0.0
        self.word, self.threshold, self.thresholds = "diablo", 0.97, dict(BARS)
        self.scores = {"diablo": 0.0, "milim": 0.0}

    def stale(self):
        return False

    def feed(self, chunk):
        self.last = self.script.pop(0)
        self.scores["diablo"] = self.last
        self.run = self.run + 1 if self.last >= self.threshold else 0
        return self.run >= 5

    def reset(self):
        self.run = 0


class TestLoop(Case):
    def listen(self, scores, voice_ok=True, playing=False, dictating=False):
        chimes, turns, kept = [], [], []
        controller = SimpleNamespace(session=None, handover=lambda: None, autolearn=lambda: None, playing=lambda: playing)
        tap = SimpleNamespace(said_name=lambda at=None, **kw: False)
        detector = ScriptDetector(scores)
        with mock.patch.object(ears, "keep_near_miss", lambda audio, about, tap: kept.append(about)), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears, "listening", lambda: True), \
                mock.patch.object(ears.ownsound, "GATE", ears.ownsound.OwnSound()), \
                mock.patch.object(ears.chime, "play", chimes.append), \
                mock.patch.object(ears.Ambient, "feed", lambda *a: None), \
                mock.patch.object(ears.ears_api, "keep_clip", lambda audio: None), \
                mock.patch.object(ears, "keep_wake"), \
                mock.patch.object(ears, "name_ok", lambda *a, **kw: (voice_ok, 0.7)), \
                mock.patch.object(ears, "timed_turn", lambda *a, **kw: turns.append(1)):
            with self.assertRaises(Over):
                ears.loop(ScriptMic(len(scores)), SimpleNamespace(get=dict), SimpleNamespace(cut_clips=lambda: None),
                          None, controller, {"detector": detector, "tap": tap}, lambda: None, mock.Mock(), {},
                          SimpleNamespace(busy=lambda: dictating))
        return kept, turns, chimes

    def test_a_low_score_is_kept_and_wakes_nobody(self):
        kept, turns, chimes = self.listen(quiet_then([0.4, 0.5, 0.4]))
        self.assertEqual(([about["score"] for about in kept], turns, chimes), ([0.5], [], []))

    def test_a_wake_takes_its_turn_and_is_no_near_miss(self):
        kept, turns, _ = self.listen([0.0] * 30 + [0.99] * 5 + [0.0] * 20)
        self.assertEqual((kept, len(turns)), ([], 1))

    def test_a_refused_voice_is_kept_and_wakes_nobody(self):
        kept, turns, chimes = self.listen([0.0] * 30 + [0.99] * 5 + [0.0] * 20, voice_ok=False)
        self.assertEqual(([about["why"] for about in kept], turns, chimes), (["voice"], [], []))

    def test_not_while_he_dictates_or_a_recording_plays(self):
        self.assertEqual(self.listen(quiet_then([0.5] * 4), dictating=True)[0], [])
        self.assertEqual(self.listen(quiet_then([0.5] * 4), playing=True)[0], [])


class TestTool(unittest.TestCase):
    def setUp(self):
        from hub.parts.desktop import desktools

        self.mcp = desktools

    def call(self, arguments, answer):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return SimpleNamespace(returncode=0, stdout=json.dumps(answer), stderr="")

        with mock.patch("hub.deskbox.host_name", return_value="desk"), \
                mock.patch("hub.deskbox.repo_path", return_value="Projects/diablo"), \
                mock.patch("hub.deskshell.socket.gethostname", return_value="pi"):
            return self.mcp.review_wake_clips(arguments, run=run), calls

    def test_both_brains_have_it_and_the_charter_says_when(self):
        from hub import charter, lockguard, personas, tools

        self.assertIn("review_wake_clips", tools.names("session"))
        self.assertFalse(lockguard.allowed("review_wake_clips"))
        for persona in personas.PERSONAS:
            self.assertIn("review_wake_clips", charter.whole(persona))

    def test_names_the_clip_and_the_question(self):
        said, calls = self.call({"action": "yes", "id": "1800000000000"}, {
            "ok": True, "filed": "yes", "word": "diablo", "left": 3, "skipped": 0,
            "clip": {"id": "1800000000001", "word": "milim", "score": 0.41, "why": "score"}})
        self.assertIn("voice.quiet review yes 1800000000000", calls[0][-1])
        self.assertIn("filed as him saying Diablo", said)
        self.assertIn("clip 1800000000001, heard as Milim, score 0.41, 3 left", said)

    def test_an_answer_without_its_clip_never_reaches_the_desk(self):
        said, calls = self.call({"action": "no"}, {"ok": True})
        self.assertIn("needs the id", said)
        self.assertEqual(calls, [])

    def test_the_end_and_a_failure_are_plain(self):
        self.assertIn("no recordings are waiting", self.call({"action": "next"}, {"ok": True, "done": True})[0])
        self.assertIn("2 skipped", self.call({"action": "next"}, {"ok": True, "done": True, "left": 2, "skipped": 2})[0])
        said = self.call({"action": "yes", "id": "1800000000000"}, {
            "ok": False, "filed": "yes", "word": "milim", "why": "he is muted", "left": 1})[0]
        self.assertIn("filed as him saying Milim", said)
        self.assertIn("the next clip did not play: he is muted", said)


class TestQuietReview(unittest.TestCase):
    def test_a_refusal_keeps_the_clip_it_is_about(self):
        import io
        import urllib.error

        body = {"ok": False, "why": "that is not the clip he just heard", "clip": {"id": "1800000000001"}}

        def opener(request, timeout):
            self.assertEqual(json.loads(request.data), {"action": "yes", "id": "1800000000000"})
            raise urllib.error.HTTPError(request.full_url, 409, "no", {}, io.BytesIO(json.dumps(body).encode()))

        self.assertEqual(quiet.review("yes", "1800000000000", opener=opener), body)


if __name__ == "__main__":
    unittest.main()

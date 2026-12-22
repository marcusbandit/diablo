"""'I did 5 of these': the set is logged through workout_log, a rest starts, and the next set comes when it ends
(#194). The hub writes the rest into the pushup inbox; pushup on the desktop shows the bubble and the next card."""

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from test_modules import ModuleCase
from test_pushup_rename import load_pushup

from hub import modules, toolcall
from hub.parts.workout import workout

DAYTIME = dt.datetime(2026, 3, 4, 15, 0).timestamp()
NIGHT = dt.datetime(2026, 3, 5, 4, 30).timestamp()


def call_at(ts, args):
    with mock.patch.object(workout.time, "time", return_value=ts):
        return toolcall.run("workout_log", args)


def timers(lines):
    return [e for e in lines if e.get("result") == "rest_timer"]


class TestHubRest(ModuleCase):
    def test_i_did_five_of_these_logs_five_and_starts_a_five_minute_rest(self):
        call_at(DAYTIME - 600, {"kind": "set", "exercise": "push-ups", "did": 8})
        said = call_at(DAYTIME, {"kind": "set", "did": 5})
        sets = [e for e in workout.inbox_lines() if e.get("result") == "manual"]
        self.assertEqual([(e["exercise"], e["did"]) for e in sets], [("push-ups", 8), ("push-ups", 5)])
        rest = timers(workout.inbox_lines())[-1]
        self.assertEqual(rest["until"], round(DAYTIME + 300, 3))
        self.assertEqual((rest["exercise"], rest["set_no"], rest["sets"]), ("push-ups", 3, 3))
        self.assertEqual(rest["session_id"], sets[-1]["session_id"])
        self.assertIn("logged set 2 of push-ups: 5", said)
        self.assertIn("rest 5 min, set 3 at 15:05", said)

    def test_a_named_rest_length_applies_to_that_rest(self):
        said = call_at(DAYTIME, {"kind": "set", "exercise": "squats", "did": 12, "rest_minutes": 10})
        self.assertEqual(timers(workout.inbox_lines())[-1]["until"], round(DAYTIME + 600, 3))
        self.assertIn("rest 10 min", said)
        call_at(DAYTIME + 700, {"kind": "set", "did": 11})
        self.assertEqual(timers(workout.inbox_lines())[-1]["until"], round(DAYTIME + 700 + 300, 3))

    def test_no_rest_after_the_sessions_last_set(self):
        call_at(DAYTIME, {"kind": "sets", "exercise": "push-ups", "reps": [8, 7]})
        self.assertEqual(len(timers(workout.inbox_lines())), 1)
        said = call_at(DAYTIME + 400, {"kind": "set", "did": 6})
        self.assertEqual(len(timers(workout.inbox_lines())), 1)
        self.assertIn("that's the session, 3 sets", said)

    def test_nothing_counts_down_in_the_night(self):
        said = call_at(NIGHT, {"kind": "set", "exercise": "push-ups", "did": 5})
        self.assertEqual(timers(workout.inbox_lines()), [])
        self.assertIn("logged set 1 of push-ups: 5", said)
        self.assertIn("tomorrow", said)

    def test_a_set_from_earlier_or_rest_zero_starts_no_rest(self):
        call_at(DAYTIME, {"kind": "set", "exercise": "push-ups", "did": 5, "minutes_ago": 30})
        call_at(DAYTIME, {"kind": "set", "exercise": "squats", "did": 5, "rest_minutes": 0})
        self.assertEqual(timers(workout.inbox_lines()), [])

    def test_a_bad_rest_length_logs_nothing(self):
        said = call_at(DAYTIME, {"kind": "set", "exercise": "push-ups", "did": 5, "rest_minutes": 90})
        self.assertIn("not logged", said)
        self.assertEqual(workout.inbox_lines(), [])

    def test_a_rest_line_is_never_pending_for_pushup_or_a_set(self):
        call_at(DAYTIME, {"kind": "set", "exercise": "push-ups", "did": 5})
        self.assertEqual([e["result"] for e in workout.pending(0)], ["manual"])
        [session] = workout.sessions(workout.inbox_lines())
        self.assertEqual(session["sets"], [5])

    def test_the_sessions_last_set_said_during_a_rest_stops_that_rest(self):
        call_at(DAYTIME, {"kind": "sets", "exercise": "push-ups", "reps": [8, 7]})
        call_at(DAYTIME + 120, {"kind": "set", "did": 6})
        last = timers(workout.inbox_lines())[-1]
        self.assertEqual(last.get("stop"), 1)

    def test_no_stop_line_when_nothing_is_counting(self):
        call_at(DAYTIME, {"kind": "set", "exercise": "push-ups", "did": 5, "rest_minutes": 0})
        self.assertEqual(timers(workout.inbox_lines()), [])

    def test_a_long_named_rest_keeps_the_session_open(self):
        call_at(DAYTIME, {"kind": "set", "exercise": "push-ups", "did": 8, "rest_minutes": 28})
        call_at(DAYTIME + 28 * 60, {"kind": "set", "did": 7})
        [session] = workout.sessions(workout.inbox_lines())
        self.assertEqual(session["sets"], [8, 7])

    def test_night_follows_pushups_own_day_end(self):
        one_thirty = dt.datetime(2026, 3, 5, 1, 30).timestamp()
        self.assertFalse(workout.night(one_thirty))
        self.assertTrue(workout.night(one_thirty, {"day_ends": 1}))
        self.assertTrue(workout.night(dt.datetime(2026, 3, 4, 23, 30).timestamp(), {"day_ends": 23}))
        self.assertFalse(workout.night(dt.datetime(2026, 3, 4, 15, 0).timestamp(), {"day_ends": 23}))
        self.write_overview()
        data = json.loads((self.state / "overview.json").read_text())
        data["day_ends"] = 1
        (self.state / "overview.json").write_text(json.dumps(data))
        said = call_at(one_thirty, {"kind": "set", "exercise": "push-ups", "did": 5})
        self.assertIn("tomorrow", said)
        self.assertEqual(timers(workout.inbox_lines()), [])


class TestDesktopRest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.m = load_pushup(Path(self.tmp.name))
        self.m.INBOX.mkdir(parents=True, exist_ok=True)
        self.m.STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.now = __import__("time").time()
        self.m.night = lambda now: False

    def write_timer(self, ts, until, ident="t1", set_no=2):
        line = {"id": ident, "ts": ts, "result": "rest_timer", "until": until, "minutes": 5, "exercise": "push-ups",
                "session_id": "s-abc", "set_no": set_no, "sets": 3, "did": 5}
        with open(self.m.INBOX / "diablo-hub.jsonl", "a") as handle:
            handle.write(json.dumps(line) + "\n")

    def test_a_fresh_rest_is_pending_once_and_never_a_training_entry(self):
        self.write_timer(self.now - 10, self.now + 290)
        t = self.m.pending_rest_timer(self.now)
        self.assertEqual((t["exercise"], t["set_no"]), ("push-ups", 2))
        self.assertEqual(self.m.read_inbox(), [])
        self.m.write_text(self.m.REST_TIMER_DONE, "t1")
        self.assertIsNone(self.m.pending_rest_timer(self.now))

    def test_a_rest_that_ran_out_or_falls_in_the_night_is_skipped(self):
        self.write_timer(self.now - 400, self.now - 100)
        self.assertIsNone(self.m.pending_rest_timer(self.now))
        self.write_timer(self.now - 10, self.now + 290, ident="t2")
        self.assertIsNotNone(self.m.pending_rest_timer(self.now))
        self.m.night = lambda now: True
        self.assertIsNone(self.m.pending_rest_timer(self.now))

    def test_night_is_past_the_days_end(self):
        m = load_pushup(Path(self.tmp.name))
        noon = dt.datetime.combine(dt.date.today(), dt.time(12)).timestamp()
        self.assertFalse(m.night(noon))
        self.assertTrue(m.night(m.day_end_ts(m.day_of(noon)) + 600))

    def test_a_stop_line_ends_the_rest_and_is_never_pending(self):
        self.write_timer(self.now - 20, self.now + 280)
        timer = self.m.pending_rest_timer(self.now)
        with open(self.m.INBOX / "diablo-hub.jsonl", "a") as handle:
            handle.write(json.dumps({"id": "stop1", "ts": self.now - 5, "result": "rest_timer", "stop": 1}) + "\n")
        self.assertIsNone(self.m.pending_rest_timer(self.now))
        stops = []

        def overlay(args, env=None, stop=None):
            stops.append(stop())
            return "stopped"
        self.m.overlay = overlay
        self.m.session_locked = lambda: False
        said, _ = self.m.voice_session(self.m.load_config(), None, timer)
        self.assertEqual((said, stops), ("rest taken over", [True]))

    def test_a_hub_clock_a_little_ahead_still_shows(self):
        self.write_timer(self.now + 3, self.now + 303)
        self.assertIsNotNone(self.m.pending_rest_timer(self.now))

    def test_the_bubble_then_the_next_card_logs_the_set_and_rests_again(self):
        self.write_timer(self.now - 10, self.now + 290)
        timer = self.m.pending_rest_timer(self.now)
        shown = []
        answers = iter([json.dumps({"result": "rested"}),
                        json.dumps({"result": "done", "did": 6, "exercise": "push-ups"}),
                        json.dumps({"result": "ended"})])
        self.m.overlay = lambda args, env=None, stop=None: shown.append(args) or next(answers)
        self.m.session_locked = lambda: False
        self.m.play_sound = lambda cfg: None
        self.m.pause_videos = lambda: []
        said, wants = self.m.voice_session(self.m.load_config(), None, timer)
        self.assertEqual((said, wants), ("ended the session after set 2", False))
        self.assertIn("--rest-for", shown[0])
        self.assertIn("Next: set 2 of 3", shown[0][shown[0].index("--next") + 1])
        self.assertIn("--options", shown[1])
        self.assertIn("--rest-for", shown[2])
        logged = [e for e in self.m.read_log() if e.get("did")]
        self.assertEqual([(e["exercise"], e["did"], e.get("session_id"), e.get("set_no")) for e in logged],
                         [("push-ups", 6, "s-abc", 2)])
        self.assertEqual(self.m.read_text(self.m.REST_TIMER_DONE), "t1")


if __name__ == "__main__":
    unittest.main()


class TestRingText(unittest.TestCase):
    def test_short_rests_stay_seconds_and_long_ones_read_as_a_clock(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pushup"))
        try:
            import pushup_ui
        except (ImportError, ValueError) as error:
            self.skipTest(f"no GTK here: {error}")
        self.assertEqual([pushup_ui.clock_left(n) for n in (45, 90, 99, 100, 300)], ["45", "90", "99", "1:40", "5:00"])
        self.assertEqual([pushup_ui.ring_size(t) for t in ("45", "90", "5:00")], [36, 36, 18])

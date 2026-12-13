"""Recovery is what he reports, and every move that is on really comes up (#630)."""

import contextlib
import datetime as dt
import io
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pushup"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import catalog
import rounds
import schedule
from hub.modules import exercises, workout
from test_modules import ModuleCase
from test_pushup_rename import load_pushup

DAY = 86400
NOW = dt.datetime(2026, 3, 4, 21, 0).timestamp()
MOVES = ["push-ups", "decline push-ups", "diamond push-ups", "dips", "inverted rows", "scapular rows", "squats", "lunges",
         "calf raises", "plank", "hollow hold", "lying leg raises"]


def sets(name, at, reps=20, count=3, **extra):
    return [{"ts": at + i * 150, "exercise": name, "reps": reps, "did": reps, "result": "done", **extra} for i in range(count)]


def daily_push_ups(now=NOW, days=10):
    out = []
    for back in range(days, -1, -1):
        for hours in (7, 4, 1):
            out += sets("push-ups", now - back * DAY - hours * 3600)
    return out


def config(m, **over):
    return {**m.load_config(), "split": dict.fromkeys(schedule.WEEKDAYS, "full"), "exercises": list(MOVES),
            "gear": ["chair", "table", "parallettes"], **over}


class RecoveryCase(unittest.TestCase):
    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(1)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.m = load_pushup(Path(self.tmp.name))
        self.log = daily_push_ups()

    def offer(self, entries, now=NOW, **over):
        return {o["exercise"]: o for o in self.m.options(config(self.m, **over), entries, now)}


class TestReportedRecovery(RecoveryCase):
    def test_reported_is_the_default_and_a_wrong_word_falls_back_to_it(self):
        self.assertEqual(self.m.load_config()["recovery"], "reported")
        self.m.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        for text, want in (('mode = "schedule"\n', "reported"), ('recovery = "guess"\n', "reported"), ('recovery = "estimated"\n', "estimated")):
            self.m.CONFIG_FILE.write_text(text)
            self.assertEqual(self.m.load_config()["recovery"], want, text)

    def test_daily_push_ups_leave_dips_in_at_the_full_goal(self):
        for mode in ("schedule", "mixed"):
            cfg = config(self.m, mode=mode)
            lo, hi, _ = self.m.plan(cfg, self.log, "dips", NOW)
            for _ in range(20):
                card = self.offer(self.log, mode=mode)["dips"]
                self.assertTrue(lo <= card["goal"] <= hi, card)
                self.assertEqual(card["why"], "")
                self.assertNotIn("gentle", card)

    def test_the_estimate_is_what_kept_dips_out(self):
        for mode in ("schedule", "mixed"):
            self.assertNotIn("dips", self.offer(self.log, mode=mode, recovery="estimated"))

    def test_hard_training_yesterday_changes_nothing_today(self):
        climb = {"ts": NOW - 20 * 3600, "result": "session", "activity": "bouldering", "minutes": 180, "effort": "hard"}
        cfg = config(self.m)
        plan = schedule.day_plan(cfg, [*self.log, climb], NOW, self.m.day_of)
        self.assertEqual((plan["focus"], plan["rest"], plan["gentle"], plan["reason"]), ("full", False, False, ""))
        self.assertEqual((plan["sore_parts"], plan["sore_tendons"]), ([], []))
        self.assertEqual(set(plan["exercises"]), set(MOVES))
        self.assertEqual(self.m.rest_card(cfg, [*self.log, climb], NOW), (None, False))
        guessed = schedule.day_plan({**cfg, "recovery": "estimated"}, [*self.log, climb], NOW, self.m.day_of)
        self.assertTrue(guessed["rest"])

    def test_status_exercises_and_overview_say_nothing_about_recovering(self):
        climb = {"ts": NOW - 20 * 3600, "result": "session", "activity": "bouldering", "minutes": 180, "effort": "hard"}
        entries = [*self.log, climb]

        def said(recovery):
            cfg = config(self.m, recovery=recovery)
            out = io.StringIO()
            with mock.patch.object(self.m, "load_config", return_value=cfg), mock.patch.object(self.m, "read_log", return_value=entries), \
                    mock.patch.object(self.m, "daemon_running", return_value=False), mock.patch.object(self.m.time, "time", return_value=NOW), \
                    contextlib.redirect_stdout(out):
                self.m.cmd_status(None)
                self.m.cmd_exercises(mock.Mock(action=None))
                return out.getvalue() + json.dumps(self.m.overview(entries, NOW)["plan"])

        text = said("reported").lower()
        for word in ("recover", "resting your", "left out", "trimmed", "stretches only"):
            self.assertNotIn(word, text.replace('"recovery": "reported"', ""))
        self.assertIn("recovering", said("estimated").lower())

    def test_a_sore_chest_he_reports_still_keeps_dips_out(self):
        whole = {"ts": NOW - 3600, "result": "hurt", "part": "push"}
        spots = {**whole, "spots": [["chest", "left", "muscle"], ["chest", "right", "muscle"]]}
        for mode in ("schedule", "mixed"):
            for hurt in (whole, spots):
                offer = self.offer([*self.log, hurt], mode=mode)
                self.assertNotIn("dips", offer)
                self.assertEqual(offer["squats"]["gentle_for"], "hurt")
                healed = {**hurt, "ts": NOW - 60, "result": "healed"}
                self.assertIn("dips", self.offer([*self.log, hurt, healed], mode=mode))

    def test_a_card_that_is_gentle_for_a_report_says_so(self):
        hurt = {"ts": NOW - 3600, "result": "hurt", "part": "push", "spots": [["chest", "left", "muscle"]]}
        card = self.offer([*self.log, hurt])["squats"]
        self.assertEqual((card["gentle"], card["gentle_for"]), (True, "hurt"))

    def test_a_rest_day_he_marks_is_a_rest_day(self):
        plan = schedule.day_plan(config(self.m), [*self.log, {"ts": NOW - 60, "result": "rest"}], NOW, self.m.day_of)
        self.assertTrue(plan["rest"])

    def test_a_rest_day_never_blames_recovery(self):
        off = config(self.m, split=dict.fromkeys(schedule.WEEKDAYS, "rest"))
        climb = {"ts": NOW - 3600, "result": "session", "activity": "bouldering", "minutes": 120, "effort": "hard"}
        for cfg, entries in ((off, self.log), (config(self.m), [*self.log, climb])):
            card = self.m.options(cfg, entries, NOW)[0]
            self.assertEqual((card["gentle"], card["gentle_for"]), (True, "rest"))

    def test_logging_training_says_the_rest_of_today_is_stretches(self):
        out = io.StringIO()
        args = mock.Mock(activity="climbing", duration="2h", effort="hard", yesterday=False)
        with mock.patch.object(self.m, "load_config", return_value=config(self.m)), contextlib.redirect_stdout(out):
            self.m.cmd_train(args)
            self.m.cmd_status(mock.Mock(json=False))
        self.assertIn("Stretches only for the rest of today.", out.getvalue())
        self.assertIn("next card is a stretch", out.getvalue())

    def test_a_day_without_moves_for_its_focus_is_not_called_recovery(self):
        cfg = config(self.m, split=dict.fromkeys(schedule.WEEKDAYS, "pull"), exercises=["push-ups", "squats", "plank"])
        plan = schedule.day_plan(cfg, self.log, NOW, self.m.day_of)
        self.assertEqual((plan["gentle"], plan["reason"]), (False, "None of your moves fit a pull day"))


class TestRotation(RecoveryCase):
    def days(self, count, answer=None, per_day=11, **over):
        """The moves each session asked for, per_day of them a day from late morning on."""
        cfg, entries, came = config(self.m, session_every_min=45, session_every_max=60, **over), list(self.log), []
        for i in range(count * per_day):
            now = NOW + DAY * (1 + i // per_day) - 9 * 3600 + i % per_day * 3900
            offer = self.m.options(cfg, entries, now)
            names = [offer[0]["exercise"], *offer[0]["with"]]
            came.append(names)
            for n, name in enumerate(names):
                o = next(o for o in offer if o["exercise"] == name)
                entries += answer(name, o, now + n * 60) if answer else sets(name, now + n * 60, o["goal"], circuit=f"c{i}")
        return came

    def test_every_move_comes_up_every_day_and_never_twice_in_a_row(self):
        for mode in ("schedule", "mixed"):
            came = self.days(5, mode=mode)
            for day in range(5):
                self.assertEqual({name for names in came[day * 11:day * 11 + 11] for name in names}, set(MOVES), mode)
            self.assertTrue(all(not set(a) & set(b) for a, b in zip(came, came[1:])), came)

    def test_the_body_parts_take_turns(self):
        came = [{catalog.hurt_part(name) for name in names} for names in self.days(5)]
        self.assertLessEqual(sum(bool(a & b) for a, b in zip(came, came[1:])), 5, came)

    def test_a_skipped_move_is_still_owed_the_same_day(self):
        skipped = set()

        def answer(name, o, now):
            if name in ("dips", "squats") and name not in skipped:
                skipped.add(name)
                return sets(name, now, count=1, result="skip", did=0)
            return sets(name, now, o["goal"])

        came = self.days(1, answer)
        for name in ("dips", "squats"):
            self.assertGreaterEqual(sum(name in names for names in came), 2, came)

    def test_the_log_keeps_every_move_he_tabbed_past(self):
        answers = iter([json.dumps({"result": "skip", "exercise": "squats", "swapped": ["dips", "plank", 7]})])
        offer = [{"exercise": "dips", "goal": 6, "top": 10, "why": ""}, {"exercise": "squats", "goal": 15, "top": 30, "why": ""}]
        with mock.patch.object(self.m, "options", return_value=offer), mock.patch.object(self.m, "pause_videos", return_value=[]), \
                mock.patch.object(self.m, "play_sound"), mock.patch.object(self.m, "resume"), \
                mock.patch.object(self.m, "overlay", side_effect=lambda *_a, **_k: next(answers)):
            self.m.remind(self.m.load_config())
        [line] = self.m.read_local()
        self.assertEqual((line["exercise"], line["swapped"], line["result"]), ("squats", ["dips", "plank"], "skip"))
        had = rounds.offers([line], self.m.day_of(line["ts"]), self.m.day_of)
        self.assertEqual([(name, did) for name, did, _ in had], [("dips", False), ("plank", False), ("squats", False)])

    def test_sets_he_logs_himself_are_that_moves_turn_today_and_owed_again_tomorrow(self):
        mine = sets("dips", NOW - 3600, result="manual")
        for mode in ("schedule", "mixed"):
            cfg = config(self.m, mode=mode)
            self.assertEqual(self.m.options(cfg, mine, NOW)[-1]["exercise"], "dips")
            tomorrow = rounds.Round(cfg, MOVES, mine, NOW + DAY, self.m.day_of)
            self.assertIn("dips", tomorrow.owed)

    def test_three_sets_are_one_turn(self):
        today = self.m.day_of(NOW)
        self.assertEqual(rounds.done([*sets("dips", NOW), *sets("squats", NOW + 600, result="manual")], today, self.m.day_of), {"dips", "squats"})


class TestHubPlan(ModuleCase):
    def setUp(self):
        super().setUp()
        self.m = load_pushup(Path(self.tmp.name))

    def overview(self, entries, **over):
        with mock.patch.object(self.m, "load_config", return_value=config(self.m, **over)):
            (self.state / "overview.json").write_text(json.dumps(self.m.overview(entries, NOW)))
        (self.state / "log.jsonl").write_text("".join(json.dumps(e) + "\n" for e in entries))

    def test_dips_and_every_other_move_come_once_before_any_comes_twice(self):
        self.overview(daily_push_ups())
        slots = workout.plan_slots(now=NOW, days=7)
        names = [slot["exercise"] for slot in slots]
        self.assertEqual(sorted(names[:len(MOVES)]), sorted(exercises.resolve(move) for move in MOVES))
        self.assertTrue(all(a != b for a, b in zip(names, names[1:])), names)
        with mock.patch.object(workout.time, "time", return_value=NOW):
            self.assertIn("Dips: 3 sets of", workout.call("workout_plan", {"days": 5}))

    def test_a_sore_chest_keeps_dips_out_of_the_next_day(self):
        hurt = {"ts": NOW - 3600, "result": "hurt", "part": "push", "spots": [["chest", "left", "muscle"]]}
        self.overview([*daily_push_ups(), hurt])
        self.assertNotIn("dips", [slot["exercise"] for slot in workout.plan_slots(now=NOW, days=2)])

    def test_the_stats_only_call_a_muscle_recovering_on_the_estimate(self):
        for recovery, want in (("reported", False), ("estimated", True)):
            self.overview(daily_push_ups(), recovery=recovery)
            with mock.patch.object(workout.time, "time", return_value=NOW):
                self.assertEqual("ecovering" in workout.call("workout_stats", {}), want, recovery)


if __name__ == "__main__":
    unittest.main()

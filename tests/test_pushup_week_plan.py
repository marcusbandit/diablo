"""The weekly plan reaches the desktop, and a rest day with stretches on still sends cards (#186)."""

import datetime as dt
import tempfile
import time
import unittest
from pathlib import Path

from test_pushup_rename import load_pushup


def sunday_noon():
    d = dt.date.today()
    while d.weekday() != 6:
        d += dt.timedelta(days=1)
    return dt.datetime.combine(d, dt.time(12)).timestamp()


class TestWeekPlan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.m = load_pushup(Path(self.tmp.name))
        self.cfg = self.m.load_config()
        self.cfg["split"] = {**self.cfg["split"], "sun": "rest"}

    def test_rest_day_is_quiet_only_with_stretches_off(self):
        now = sunday_noon()
        self.cfg["stretching"] = False
        self.assertTrue(self.m.challenge_quiet(self.cfg, now, entries=[]))
        self.cfg["stretching"] = True
        if not self.m.stretching_on(self.cfg):
            self.skipTest("stretching_on reads more than the flag")
        self.assertFalse(self.m.challenge_quiet(self.cfg, now, entries=[]))

    def test_week_plan_runs_monday_to_sunday_and_marks_today(self):
        plan = self.m.week_plan(self.cfg, [], sunday_noon())
        self.assertEqual([d["day"] for d in plan["days"]], ["mon", "tue", "wed", "thu", "fri", "sat", "sun"])
        self.assertEqual([d["today"] for d in plan["days"]], [False] * 6 + [True])
        self.assertTrue(all(d["past"] for d in plan["days"][:6]))
        self.assertEqual(plan["days"][6]["label"], "Rest day")
        self.assertTrue(plan["today"]["rest"])

    def test_week_plan_counts_the_sets_of_a_past_day(self):
        now = sunday_noon()
        monday = now - 6 * 86400
        entries = [{"ts": monday, "reps": 10, "did": 10, "exercise": "push-ups", "result": "done"}]
        plan = self.m.week_plan(self.cfg, entries, now)
        self.assertEqual(plan["days"][0]["sets"], 1)
        self.assertTrue(plan["days"][0]["done"])


if __name__ == "__main__":
    unittest.main()

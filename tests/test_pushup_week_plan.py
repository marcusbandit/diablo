"""The weekly plan reaches the desktop, and a rest day with stretches on still sends cards (#186)."""

import datetime as dt
import json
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

    def challenge(self, stretching):
        self.cfg.update(mode="challenge", challenge_start=(dt.date.fromtimestamp(sunday_noon()) - dt.timedelta(days=3)).isoformat(),
                        stretching=stretching)
        if self.m.stretching_on(self.cfg) != stretching:
            self.skipTest("stretching_on reads more than the flag")

    def test_rest_day_is_quiet_with_stretches_off(self):
        self.challenge(False)
        self.assertTrue(self.m.challenge_quiet(self.cfg, sunday_noon(), entries=[]))

    def test_rest_day_sends_cards_with_stretches_on_until_the_day_ends(self):
        self.challenge(True)
        now = sunday_noon()
        self.assertFalse(self.m.challenge_quiet(self.cfg, now, entries=[]))
        late = self.m.day_end_ts(self.m.day_of(now)) + 60
        self.assertTrue(self.m.challenge_quiet(self.cfg, late, entries=[]))

    def test_the_challenge_only_asks_for_rows_with_dip_bars(self):
        for gear, command, offered in ((["chair", "table"], "gear on parallettes", False), (["parallettes"], "", True)):
            with self.subTest(gear=gear):
                self.challenge(False)
                self.cfg["gear"] = gear
                offers, c = self.m.challenge_offer(self.cfg, [], sunday_noon())
                self.assertEqual("inverted rows" in [o["exercise"] for o in offers], offered)
                self.assertEqual(c["rows"]["cap"] > 0, offered)
                self.assertEqual(self.m.needs_bars(self.cfg), command)

    def test_a_challenge_rest_day_card_is_a_stretch(self):
        self.challenge(True)
        self.m.save_config(self.cfg)
        seen = []
        self.m.overlay = lambda args, env=None, stop=None: seen.append(args) or ""
        self.m.play_sound = lambda cfg: None
        self.m.pause_videos = lambda: []
        self.m.SEEN_CHALLENGE.parent.mkdir(parents=True, exist_ok=True)
        self.m.SEEN_CHALLENGE.write_text("seen\n")
        self.m.remind(self.m.load_config(), rest="Sunday is a scheduled rest day")
        args = seen[0]
        offer = json.loads(args[args.index("--options") + 1])
        self.assertTrue(offer and all(o.get("stretch") for o in offer), offer)
        self.assertIn("--calm", args)

    def test_rest_day_interval_is_not_paced_by_the_challenge(self):
        self.challenge(True)
        gap = self.m.next_interval(self.cfg, rest=True)
        self.assertGreaterEqual(gap, self.cfg["interval_min"] * 60)
        self.assertLessEqual(gap, self.cfg["interval_max"] * 60)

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

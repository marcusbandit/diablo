import datetime
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, claudeusage, dailylimit, db, settings, usage
from hub.parts.spendwatch import spendwatch

ZONE = ZoneInfo("Europe/Berlin")


def at(month, day, hour=5, minute=0):
    return datetime.datetime(2026, month, day, hour, minute, tzinfo=ZONE).timestamp()


WEEK_ENDS = at(12, 18)
FIRST_DAY = at(12, 11, 12, 30)


def daily(used, now, resets=WEEK_ENDS):
    found = dailylimit.from_weekly(used, resets, now)
    return found["used"], found["overuse"], found["resets_at"]


class TestRule(unittest.TestCase):
    def test_banditshells_own_cases(self):
        self.assertEqual(daily(14, FIRST_DAY), (98, 0, at(12, 12)))
        self.assertEqual(daily(40, FIRST_DAY), (100, 1.8, at(12, 12)))
        self.assertEqual(daily(20, FIRST_DAY), (100, 0.4, at(12, 12)))
        self.assertEqual(daily(20, at(12, 12)), (40, 0, at(12, 13)))
        self.assertEqual(daily(14, at(12, 12)), (0, 0, at(12, 13)))

    def test_the_first_day_has_a_seventh_of_the_week(self):
        self.assertEqual(daily(0, FIRST_DAY), (0, 0, at(12, 12)))
        self.assertEqual(daily(100 / 7, FIRST_DAY), (100, 0, at(12, 12)))

    def test_mid_week_counts_the_days_that_have_begun(self):
        self.assertEqual(daily(50, at(12, 14, 12)), (50, 0, at(12, 15)))
        self.assertEqual(daily(78, at(12, 15, 21)), (100, 0.46, at(12, 16)))

    def test_what_was_not_used_is_still_there_the_next_day(self):
        self.assertEqual(daily(10, at(12, 13, 12)), (0, 0, at(12, 14)))
        self.assertEqual(daily(35, at(12, 13, 12)), (45, 0, at(12, 14)))

    def test_what_was_overrun_is_taken_from_the_days_after(self):
        self.assertEqual([daily(40, at(12, day, 12))[:2] for day in (11, 12, 13, 14)],
                         [(100, 1.8), (100, 0.8), (80, 0), (0, 0)])

    def test_the_day_turns_over_at_five(self):
        self.assertEqual(daily(20, at(12, 12, 4, 59)), (100, 0.4, at(12, 12)))
        self.assertEqual(daily(20, at(12, 12, 5)), (40, 0, at(12, 13)))
        self.assertEqual(dailylimit.next_reset(at(12, 12) - 0.5), at(12, 12))
        self.assertEqual(dailylimit.next_reset(at(12, 12, 0, 10)), at(12, 12))

    def test_the_last_day_has_the_whole_week(self):
        self.assertEqual(daily(100, at(12, 17, 12)), (100, 0, at(12, 18)))
        self.assertEqual(daily(93, at(12, 17, 12)), (51, 0, at(12, 18)))

    def test_a_day_the_clocks_change_still_turns_over_at_five(self):
        autumn, spring = dailylimit.next_reset(at(10, 24, 12)), dailylimit.next_reset(at(3, 28, 12))
        self.assertEqual((autumn, autumn - at(10, 24)), (at(10, 25), 25 * 3600))
        self.assertEqual((spring, spring - at(3, 28)), (at(3, 29), 23 * 3600))

    def test_a_week_with_a_clock_change_in_it_still_has_seven_days(self):
        for month, first in ((10, 22), (3, 26)):
            ends = datetime.datetime(2026, month, first, 5, tzinfo=ZONE) + datetime.timedelta(days=7)
            self.assertEqual([daily(50, at(month, first + n, 12), ends.timestamp())[:2] for n in range(6)],
                             [(100, 2.5), (100, 1.5), (100, 0.5), (50, 0), (0, 0), (0, 0)])

    def test_halves_round_up_as_in_javascript(self):
        self.assertEqual([dailylimit.whole(value) for value in (0.5, 1.5, 2.5, 2.4)], [1, 2, 3, 2])
        self.assertEqual(daily(20, FIRST_DAY, at(12, 12) + 2.5 * 86400), (0, 0, at(12, 12)))

    def test_no_weekly_reading_or_reset_is_no_daily_limit(self):
        self.assertIsNone(dailylimit.from_weekly(None, WEEK_ENDS, FIRST_DAY))
        self.assertIsNone(dailylimit.from_weekly(20, None, FIRST_DAY))


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        usage._cache.clear()
        usage._running.clear()
        fetchers = mock.patch.dict(usage.FETCHERS, {"openrouter": lambda: None, "fireworks": lambda: None})
        fetchers.start()
        self.addCleanup(fetchers.stop)

    def windows(self, **windows):
        db.set_setting("limits.claude", json.dumps({"at": FIRST_DAY, "windows": windows}))

    def claude(self, now=FIRST_DAY, **kwargs):
        return next(s for s in usage.report(now=now, **kwargs)["services"] if s["id"] == "claude")


class TestReport(Case):
    def test_daily_comes_right_before_the_week(self):
        self.windows(five_hour={"utilization": 0.5, "resetsAt": FIRST_DAY + 3600},
                     seven_day={"utilization": 0.14, "resetsAt": WEEK_ENDS},
                     seven_day_sonnet={"utilization": 0.9, "resetsAt": WEEK_ENDS})
        claude = self.claude(days=1)
        self.assertEqual([limit["label"] for limit in claude["limits"]], ["Daily", "This week", "This week, Sonnet"])
        self.assertEqual([limit["label"] for limit in claude["watch"]], ["5 hour window"])
        day, week = claude["shown"]["limits"][:2]
        self.assertEqual((day["left"], day["overuse"], day["derived"], day["resets_at"]), (0.02, 0, True, at(12, 12)))
        self.assertAlmostEqual(day["even"], 16.5 / 24, places=3)
        self.assertEqual((week["left"], week["overuse"], week["derived"]), (0.86, 0, False))

    def test_it_counts_from_the_providers_whole_percent(self):
        claudeusage.keep({"seven_day": {"utilization": 20, "utilization_precise": 19.3,
                                        "resets_at": "2026-12-18T04:00:00.3+00:00"}})
        day, week = self.claude()["limits"]
        self.assertEqual((day["used"], day["overuse"], week["used"]), (100, 0.4, 19.3))

    def after_event(self, share, resets=WEEK_ENDS, **report):
        window = {"utilization": share, "resetsAt": resets, "status": "allowed"}
        found = []
        for info in ({"rateLimitType": "seven_day", **window}, {"unifiedWindows": {"seven_day": window}}):
            claudeusage.keep({"seven_day": {"utilization": 20, "utilization_precise": 19.2,
                                            "resets_at": "2026-12-18T04:00:00.3+00:00", **report}})
            brains.record_limits(info)
            found.append(json.loads(settings.get("limits.claude"))["windows"]["seven_day"].get("percent"))
        self.assertEqual(found[0], found[1])
        return found[0]

    def test_the_whole_percent_outlives_an_event_that_rounds_down(self):
        for share in (0.19, 0.2, 0.192):
            self.assertEqual(self.after_event(share), 20)
            self.assertEqual(self.claude()["limits"][0]["overuse"], 0.4)
        self.assertEqual(self.after_event(0.28, utilization=29), 29)

    def test_an_event_that_knows_better_replaces_the_whole_percent(self):
        self.assertIsNone(self.after_event(0.22))
        self.assertEqual(self.claude()["limits"][0]["overuse"], 0.54)
        self.assertIsNone(self.after_event(0.03))
        self.assertIsNone(self.after_event(0.19, resets=WEEK_ENDS + 7 * 86400))

    def test_no_daily_row_without_a_weekly_reading_or_its_reset(self):
        for windows in ({}, {"five_hour": {"utilization": 0.5, "resetsAt": FIRST_DAY + 3600}},
                        {"seven_day": {"resetsAt": WEEK_ENDS}}, {"seven_day": {"utilization": 0.2}},
                        {"seven_day": {"utilization": 0.2, "resetsAt": FIRST_DAY - 60}},
                        {"seven_day_sonnet": {"utilization": 0.2, "resetsAt": WEEK_ENDS}}):
            self.windows(**windows)
            self.assertNotIn("Daily", [limit["label"] for limit in self.claude()["limits"]], windows)

    def test_an_overrun_day_changes_no_status_and_warns_nobody(self):
        self.windows(seven_day={"utilization": 0.4, "resetsAt": WEEK_ENDS})
        claude = self.claude(days=1)
        self.assertEqual((claude["limits"][0]["overuse"], claude["status"]), (1.8, "ok"))
        self.assertEqual(claude["shown"]["limits"][0]["state"], "ok")
        told = {notice for found in spendwatch.check([claude], FIRST_DAY, set()) for notice in found["keys"]}
        self.assertFalse([key for key in told if "Daily" in key])
        alone = {**claude, "limits": claude["limits"][:1], "watch": []}
        self.assertEqual(spendwatch.check([alone], FIRST_DAY, set()), [])

    def test_the_five_hour_window_still_sets_the_status_and_warns(self):
        self.windows(five_hour={"utilization": 0.95, "resetsAt": FIRST_DAY + 2 * 3600},
                     seven_day={"utilization": 0.1, "resetsAt": WEEK_ENDS})
        claude = self.claude()
        self.assertEqual(claude["status"], "near")
        self.assertEqual([n["key"] for n in spendwatch.check([claude], FIRST_DAY, set())],
                         [f"claude:5 hour window:five_hour-{int((FIRST_DAY + 2 * 3600) // 3600)}:0.9"])
        self.assertIn("5 hour window at 95%", usage.headline(claude)[1])
        self.windows(five_hour={"utilization": 1.0, "status": "rejected", "resetsAt": FIRST_DAY + 2 * 3600},
                     seven_day={"utilization": 0.1, "resetsAt": WEEK_ENDS})
        claude = self.claude()
        self.assertEqual((claude["status"], usage.headline(claude)[1]), ("out", "out: 5 hour window"))


class TestSummary(Case):
    def summary(self, **week):
        self.windows(seven_day=week)
        with mock.patch.object(time, "time", lambda: FIRST_DAY):
            return usage.summary()

    def test_it_says_what_is_left_of_the_day(self):
        said = self.summary(utilization=0.1, resetsAt=WEEK_ENDS)
        self.assertIn("This week at 10%", said)
        self.assertIn("Daily limit: 30% left, resets at 05:00.", said)

    def test_it_says_how_far_the_day_is_overrun(self):
        self.assertIn("Daily limit: overrun by 40% of a day's share, resets at 05:00.",
                      self.summary(utilization=0.2, resetsAt=WEEK_ENDS))

    def test_a_hair_over_is_nothing_left(self):
        self.assertIn("Daily limit: 0% left", self.summary(utilization=0.143, resetsAt=WEEK_ENDS))

    def test_it_says_nothing_of_the_day_when_claude_is_not_the_brain(self):
        settings.set_setting("brain.backend", "api")
        self.assertNotIn("Daily limit", self.summary(utilization=0.1, resetsAt=WEEK_ENDS))

    def test_it_says_nothing_of_a_day_it_cannot_work_out(self):
        self.assertNotIn("Daily limit", self.summary(utilization=0.2))


if __name__ == "__main__":
    unittest.main()

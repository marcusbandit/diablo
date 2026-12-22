"""Hourly, every N, cron and by hand; and what the clock changes do to each."""

import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone

from diablo_reminders import schedule
from diablo_reminders.schedule import Cron, next_after, normalize_recurrence, to_utc


def utc(*parts):
    return datetime(*parts, tzinfo=timezone.utc)


def series(anchor, recurrence, after, count):
    out = []
    for _ in range(count):
        wall = next_after(anchor, recurrence, after)
        out.append(wall)
        after = to_utc(wall)
    return out


class TestNormalize(unittest.TestCase):
    def test_it_is_stored_in_one_form(self):
        for given, stored in (("Every 3 hours", "every 3h"), ("every 90m", "every 90m"), ("every day", "every 1d"), ("every 2 days", "every 2d"),
                              ("CRON  0 9 * * MON-FRI", "cron 0 9 * * mon-fri"), ("hour", "hourly"), ("manual", "manual"), ("weekdays", "weekdays")):
            self.assertEqual(normalize_recurrence(given), stored)
            self.assertEqual(normalize_recurrence(stored), stored)

    def test_what_makes_no_sense_is_refused(self):
        for wrong in ("every 5m", "every 0d", "every 400d", "every so often", "fortnightly", "cron", "cron 0 9 * *", "cron 61 9 * * *",
                      "cron 0 9 * * 8", "cron 0 9 31 2 *", "cron * * * * *", "cron 0,5 9 * * *", "cron 55 23 * * *,", "cron 0 9 5-2 * *",
                      "cron 0/0 9 * * *", "cron 0,59 0,23 * * *"):
            with self.subTest(wrong), self.assertRaises(ValueError):
                normalize_recurrence(wrong)

    def test_two_far_apart_in_a_day_are_fine(self):
        self.assertEqual(normalize_recurrence("cron 5 0,23 * * *"), "cron 5 0,23 * * *")


class TestSeries(unittest.TestCase):
    def test_every_two_days_keeps_its_clock_time_over_the_change(self):
        found = series(datetime(2026, 10, 22, 9, 0), "every 2d", utc(2026, 10, 22, 12), 3)
        self.assertEqual(found, [datetime(2026, 10, 24, 9), datetime(2026, 10, 26, 9), datetime(2026, 10, 28, 9)])
        self.assertEqual([to_utc(wall).hour for wall in found], [7, 8, 8])

    def test_every_six_hours_keeps_its_clock_times_over_the_change(self):
        found = series(datetime(2026, 10, 24, 8, 0), "every 6h", utc(2026, 10, 24, 12), 5)
        self.assertEqual([wall.hour for wall in found], [20, 2, 8, 14, 20])

    def test_hourly_also_runs_in_the_hour_that_comes_twice(self):
        found = [to_utc(wall) for wall in series(datetime(2026, 10, 24, 20, 30), "hourly", utc(2026, 10, 24, 23, 0), 4)]
        self.assertEqual(found, [utc(2026, 10, 24, 23, 30) + timedelta(hours=n) for n in range(4)])

    def test_hourly_runs_once_for_the_hour_that_never_comes(self):
        found = [to_utc(wall) for wall in series(datetime(2026, 3, 28, 20, 0), "hourly", utc(2026, 3, 28, 23, 30), 4)]
        self.assertEqual(found, [utc(2026, 3, 29, n) for n in range(4)])

    def test_every_two_hours_never_runs_twice_for_the_hour_that_never_comes(self):
        found = [to_utc(wall) for wall in series(datetime(2026, 3, 28, 22, 0), "every 2h", utc(2026, 3, 28, 22, 0), 3)]
        self.assertEqual(len(set(found)), 3)
        self.assertEqual(sorted(found), found)

    def test_by_hand_never_comes_by_itself(self):
        self.assertIsNone(next_after(datetime(2026, 11, 9, 9), "manual", utc(2026, 11, 1)))


class TestCron(unittest.TestCase):
    def test_weekday_mornings(self):
        found = series(datetime(2026, 11, 6, 8, 0), "cron 30 9 * * 1-5", utc(2026, 11, 6, 10), 2)
        self.assertEqual(found, [datetime(2026, 11, 9, 9, 30), datetime(2026, 11, 10, 9, 30)])

    def test_steps_lists_and_names(self):
        cron = Cron("*/20 8-10 * jan,jul sun")
        self.assertEqual((cron.minutes, cron.hours, cron.months, cron.weekdays), ([0, 20, 40], [8, 9, 10], {1, 7}, {0}))
        self.assertEqual(Cron("0 9 * * 7").weekdays, {0})

    def test_both_day_fields_match_either_one(self):
        cron = Cron("0 9 1 * mon")
        self.assertEqual(cron.after(utc(2026, 11, 28)), datetime(2026, 11, 30, 9))
        self.assertEqual(cron.after(utc(2026, 11, 30, 12)), datetime(2026, 12, 1, 9))

    def test_the_first_of_the_month_and_a_leap_day(self):
        self.assertEqual(Cron("0 9 1 * *").after(utc(2026, 12, 22)), datetime(2027, 1, 1, 9))
        self.assertEqual(Cron("0 9 29 2 *").after(utc(2026, 12, 22)), datetime(2028, 2, 29, 9))

    def test_a_time_that_comes_twice_runs_once(self):
        first = Cron("30 2 * * *").after(utc(2026, 10, 24, 12))
        self.assertEqual(to_utc(first), utc(2026, 10, 25, 0, 30))
        self.assertEqual(Cron("30 2 * * *").after(to_utc(first)), datetime(2026, 10, 26, 2, 30))

    def test_it_never_comes_before_its_first_time(self):
        self.assertEqual(next_after(datetime(2026, 11, 20, 9), "cron 0 9 * * *", utc(2026, 11, 1)), datetime(2026, 11, 20, 9))


class TestWords(unittest.TestCase):
    def test_each_says_how_it_repeats(self):
        anchor = datetime(2026, 11, 9, 9, 15)
        for recurrence, words in (("hourly", "every hour, from 09:15"), ("every 3h", "every 3 hours, from 09:15"), ("every 2d", "every 2 days at 09:15"),
                                  ("manual", "only when you run it"), ("cron 0 9 * * 1-5", "on cron 0 9 * * 1-5"), ("weekly", "every Monday at 09:15")):
            self.assertEqual(schedule.describe_recurrence(recurrence, anchor), words)


class TestZone(unittest.TestCase):
    def test_the_zone_is_the_owners(self):
        code = "from diablo_reminders import schedule; print(schedule.TZ_NAME)"
        for env, zone in (({"DIABLO_TIMEZONE": "America/New_York"}, "America/New_York"), ({"DIABLO_TIMEZONE": "Not/AZone", "DIABLO_LOCAL_ENV": "/nonexistent"}, None)):
            said = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", **env}).stdout.strip()
            self.assertEqual(said, zone or said)
            self.assertTrue(said and said != "Not/AZone")


if __name__ == "__main__":
    unittest.main()

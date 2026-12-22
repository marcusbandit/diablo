"""The day by day history behind the app's Meals and Workout charts."""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, devices, duty, server, settings
from hub.parts.workout import exercises, workout
from hub.parts.meals import meals
from hub.parts.health import health
from hub.parts.health import store as healthstore
from hub.parts.meals import store as mealstore
from test_modules import ModuleCase

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
DAY = dt.date(2026, 3, 10)
HOUR = 3600


def day(ago=0):
    return DAY - dt.timedelta(days=ago)


def at(hour, minute=0, ago=0):
    return dt.datetime.combine(day(ago), dt.time(hour, minute)).timestamp()


def burned(rid, start, end, kcal, origin="com.example.watch"):
    return {"id": rid, "kind": "total_calories", "start": start, "end": end, "off": None, "origin": origin, "data": {"kcal": kcal}}


def eat(ago, hour, kcal=600, kind="meal", nutrients=None, minute=0):
    detail = {"what": "Food", "kind": kind, "kind_by": "him", "nutrients": nutrients}
    return mealstore.add_meal(at(hour, minute, ago), "food", kcal, detail, "app")


class HistoryCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def watch(self, ago, kcal, origin="com.example.watch", hours=24):
        healthstore.put_health_records([burned(f"{origin}-{ago}", at(4, ago=ago), at(4, ago=ago) + hours * HOUR, kcal, origin)], received=at(12))

    def rows(self, since, until, now=None, detail=None):
        out = meals.days(day(since).isoformat(), day(until).isoformat(), detail, now=now or at(20))
        return out, {row["day"]: row for row in out["days"]}


class BurnTest(HistoryCase):
    def test_a_record_across_the_roll_counts_for_the_part_inside(self):
        healthstore.put_health_records([burned("a", at(0, ago=1), at(8, ago=1), 800), burned("b", at(8, ago=1), at(4), 2000)], received=at(12))
        found = health.burn(at(4, ago=1), at(4), now=at(20))
        self.assertEqual(found, {"kcal": 2400, "until": at(4), "state": "whole"})

    def test_the_app_that_covers_the_day_is_believed_over_a_larger_fragment(self):
        self.watch(1, 2300)
        self.watch(1, 2900, "com.example.other", hours=6)
        self.assertEqual(health.burn(at(4, ago=1), at(4), now=at(20))["kcal"], 2300)

    def test_the_larger_of_two_that_cover_it_alike(self):
        self.watch(1, 2300)
        self.watch(1, 2100, "com.example.other")
        self.assertEqual(health.burn(at(4, ago=1), at(4), now=at(20))["kcal"], 2300)

    def test_overlapping_records_never_count_twice(self):
        healthstore.put_health_records([burned("a", at(4, ago=1), at(4), 2000), burned("b", at(4, ago=1), at(4), 2000)], received=at(12))
        self.assertEqual(health.burn(at(4, ago=1), at(4), now=at(20))["kcal"], 2000)

    def test_a_running_day_counts_one_apps_overlapping_records_once(self):
        hourly = [burned(f"h{n}", at(4) + n * HOUR, at(5) + n * HOUR, 100) for n in range(8)]
        healthstore.put_health_records([*hourly, burned("sum", at(4), at(12), 800)], received=at(12))
        found = health.burn(at(4), at(4, ago=-1), now=at(12))
        self.assertEqual((round(found["kcal"]), found["state"], found["until"]), (800, "running", at(12)))

    def test_one_fragment_twice_does_not_cover_a_day(self):
        self.watch(1, 2300)
        healthstore.put_health_records([burned(f"x{n}", at(4, ago=1), at(17, ago=1), 2800, "com.example.other") for n in range(2)], received=at(12))
        self.assertEqual(health.burn(at(4, ago=1), at(4), now=at(20))["kcal"], 2300)

    def test_a_day_half_covered_is_part_and_today_is_running(self):
        self.watch(1, 1000, hours=12)
        self.assertEqual(health.burn(at(4, ago=1), at(4), now=at(20))["state"], "part")
        self.watch(0, 1200, hours=12)
        today = health.burn(at(4), at(4, ago=-1), now=at(20))
        self.assertEqual((today["state"], today["kcal"], today["until"]), ("running", 1200, at(16)))

    def test_the_report_stands_in_without_records_and_active_never_does(self):
        report = {"since": at(4, ago=1), "until": at(4), "day_end": at(4), "total_kcal": 2200, "active_kcal": 400}
        self.assertEqual(health.burn(at(4, ago=1), at(4), report, at(20))["kcal"], 2200)
        self.assertIsNone(health.burn(at(4, ago=1), at(4), dict(report, total_kcal=None), at(20)))
        self.assertIsNone(health.burn(at(4, ago=1), at(4), now=at(20)))


class MealDaysTest(HistoryCase):
    def test_every_day_is_there_and_an_unlogged_one_is_not_zero(self):
        eat(2, 18, 700)
        self.watch(1, 2300)
        out, rows = self.rows(3, 0)
        self.assertEqual([row["day"] for row in out["days"]], [day(n).isoformat() for n in (3, 2, 1, 0)])
        self.assertEqual((out["today"], out["first"]), (DAY.isoformat(), day(2).isoformat()))
        empty = rows[day(1).isoformat()]
        self.assertEqual((empty["state"], empty["kcal"], empty["balance"], empty["entries"]), ("none", None, None, 0))
        self.assertEqual(empty["burned"]["kcal"], 2300)

    def test_a_meal_before_four_counts_for_the_day_before(self):
        eat(0, 3, 500, minute=59)
        eat(0, 4, 300)
        _, rows = self.rows(1, 0)
        self.assertEqual((rows[day(1).isoformat()]["kcal"], rows[day(0).isoformat()]["kcal"]), (500, 300))

    def test_balance_is_eaten_minus_total_burned_on_whole_days(self):
        eat(1, 18, 1900)
        self.watch(1, 2300)
        _, rows = self.rows(1, 0)
        self.assertEqual((rows[day(1).isoformat()]["state"], rows[day(1).isoformat()]["balance"]), ("whole", -400))

    def test_no_balance_where_a_side_is_missing_or_incomplete(self):
        eat(1, 18, 1900)
        eat(2, 18, 1900)
        eat(2, 12, None)
        eat(3, 12, 250, kind="snack")
        eat(4, 18, 1900)
        for ago in (2, 3):
            self.watch(ago, 2300)
        self.watch(4, 900, hours=10)
        _, rows = self.rows(4, 1)
        self.assertEqual([rows[day(n).isoformat()]["balance"] for n in (1, 2, 3, 4)], [None] * 4)
        self.assertEqual([rows[day(n).isoformat()]["state"] for n in (1, 2, 3, 4)], ["whole", "part", "part", "whole"])
        self.assertEqual(rows[day(2).isoformat()]["without_kcal"], 1)

    def test_today_is_running_with_what_is_known_so_far(self):
        eat(0, 12, 900)
        self.watch(0, 1400, hours=15)
        _, rows = self.rows(0, 0)
        today = rows[DAY.isoformat()]
        self.assertEqual((today["state"], today["burned"]["state"], today["balance"]), ("running", "running", -500))

    def test_today_has_no_balance_while_the_burn_lags_behind(self):
        eat(0, 12, 900)
        self.watch(0, 500, hours=5)
        _, rows = self.rows(0, 0)
        today = rows[DAY.isoformat()]
        self.assertEqual((today["burned"]["kcal"], today["burned"]["state"], today["balance"]), (500, "running", None))

    def test_calories_nobody_could_estimate_are_unknown_not_zero(self):
        eat(1, 18, None)
        _, rows = self.rows(1, 1)
        self.assertEqual((rows[day(1).isoformat()]["kcal"], rows[day(1).isoformat()]["entries"]), (None, 1))

    def test_nutrients_are_summed_and_count_the_entries_that_have_them(self):
        eat(1, 12, 600, nutrients={"protein_g": 30, "iron_mg": 2})
        eat(1, 18, 600, nutrients={"protein_g": 12.5})
        _, rows = self.rows(1, 1)
        row = rows[day(1).isoformat()]
        self.assertEqual(row["nutrients"], {"protein_g": 42.5, "iron_mg": 2})
        self.assertEqual(row["have"], {"protein_g": 2, "iron_mg": 1})

    def test_the_detail_day_carries_its_entries_newest_first(self):
        first, second = eat(1, 12), eat(1, 18)
        eat(2, 18)
        out, _ = self.rows(1, 1, detail=day(1).isoformat())
        self.assertEqual(out["detail"]["day"], day(1).isoformat())
        self.assertEqual([m["id"] for m in out["detail"]["meals"]], [second, first])

    def test_targets_are_only_the_ones_he_set(self):
        self.assertEqual(self.rows(0, 0)[0]["targets"], {})
        settings.set_setting("food.target_kcal", "2100")
        settings.set_setting("meals.target.protein_g", "120")
        self.addCleanup(settings.set_setting, "food.target_kcal", "")
        self.addCleanup(settings.set_setting, "meals.target.protein_g", "")
        self.assertEqual(self.rows(0, 0)[0]["targets"], {"kcal": 2100, "protein_g": 120})

    def test_the_range_stops_at_today_and_is_bounded(self):
        out, _ = self.rows(1, -20)
        self.assertEqual(out["days"][-1]["day"], DAY.isoformat())
        with self.assertRaises(meals.MealError):
            meals.days("2025-01-01", "2026-03-10", now=at(20))
        with self.assertRaises(meals.MealError):
            meals.days("soon", "2026-03-10", now=at(20))
        self.assertEqual(meals.days("2026-03-12", "2026-03-20", now=at(20))["days"], [])


class DaysEndpointTest(HistoryCase):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(server, "get_config", return_value={"hub_token": TOKEN}),
                      mock.patch.object(devices, "get_config", return_value={"hub_token": TOKEN}),
                      mock.patch.object(duty, "is_standby", return_value=False),
                      mock.patch.object(workout, "whole_log", return_value=[]),
                      mock.patch.object(workout, "inbox_lines", return_value=[])):
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def test_both_answer_and_turn_down_bad_dates(self):
        for path in ("/v1/meals/days", "/v1/workout/days"):
            good = self.client.get(path, params={"since": "2026-03-01", "until": "2026-03-07"}, headers=HEADERS)
            self.assertEqual((good.status_code, len(good.json()["days"])), (200, 7))
            bad = self.client.get(path, params={"since": "x", "until": "2026-03-07"}, headers=HEADERS)
            self.assertEqual(bad.status_code, 400)
            self.assertEqual(self.client.get(path, params={"since": "2026-03-01", "until": "2026-03-07"}).status_code, 403)


class WorkoutDaysTest(ModuleCase):
    def setUp(self):
        super().setUp()
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(workout, "state_dir", return_value=self.state))

    def write(self, *entries):
        (self.state / "log.jsonl").write_text("".join(json.dumps(e) + "\n" for e in entries))

    def days(self, since, until=0, now=None):
        out = workout.days(day(since).isoformat(), day(until).isoformat(), now=now or at(20))
        return out, {row["day"]: row for row in out["days"]}

    def test_sets_are_grouped_by_exercise_and_day(self):
        self.write({"ts": at(18, ago=1), "result": "manual", "exercise": "push-ups", "did": 12},
                   {"ts": at(18, 5, ago=1), "result": "manual", "exercise": "hollow hold", "did": 30},
                   {"ts": at(18, 9, ago=1), "result": "manual", "exercise": "push-ups", "did": 10, "weight_kg": 5},
                   {"ts": at(6, 30), "result": "manual", "exercise": "push-ups", "did": 8},
                   {"ts": at(18, ago=1), "result": "skipped", "exercise": "dips"})
        out, rows = self.days(2)
        moves = rows[day(1).isoformat()]["moves"]
        self.assertEqual([(m["id"], m["group"], m["timed"], m["sets"]) for m in moves],
                         [("push-ups", "push", False, [12, 10, 8]), ("hollow hold", "core", True, [30])])
        self.assertEqual((moves[0]["kg"], moves[0]["kinds"]), ([None, 5, None], [None, "total", None]))
        self.assertNotIn("kg", moves[1])
        self.assertEqual((rows[day(2).isoformat()]["moves"], rows[DAY.isoformat()]["moves"]), ([], []))
        self.assertEqual((out["first"], out["today"]), (day(1).isoformat(), DAY.isoformat()))

    def test_a_weight_keeps_what_it_means(self):
        dip = {"result": "manual", "exercise": "dips", "did": 5}
        self.write({**dip, "ts": at(17), "weight_kg": 10, "weight_kind": "added"},
                   {**dip, "ts": at(18), "weight_kg": 20, "weight_kind": "assisted"})
        _, rows = self.days(0)
        move = rows[DAY.isoformat()]["moves"][0]
        self.assertEqual((move["kg"], move["kinds"]), ([10, 20], ["added", "assisted"]))

    def test_a_move_the_library_does_not_know_is_in_no_muscle_group(self):
        self.write({"ts": at(18), "result": "manual", "exercise": "example stretch", "did": 60})
        _, rows = self.days(0)
        self.assertEqual(rows[DAY.isoformat()]["moves"][0]["group"], "other")

    def test_a_training_counts_once_however_it_was_logged(self):
        climb = {"ts": at(18, ago=1), "result": "session", "activity": "bouldering", "minutes": 90, "effort": "hard"}
        self.write(climb)
        with mock.patch.object(workout, "inbox_lines", return_value=[
                dict(climb, ts=at(19, ago=1)), dict(climb, ts=at(18), minutes=45, effort="?")]):
            _, rows = self.days(1)
        self.assertEqual(rows[day(1).isoformat()]["trainings"], [{"what": "bouldering", "minutes": 90, "effort": "hard"}])
        self.assertEqual(rows[DAY.isoformat()]["trainings"], [{"what": "bouldering", "minutes": 45, "effort": None}])

    def test_two_runs_on_one_day_are_two_and_one_line_read_twice_is_one(self):
        self.write()
        run = {"id": "a", "ts": at(8, ago=1), "result": "session", "activity": "running", "minutes": 20}
        with mock.patch.object(workout, "inbox_lines", return_value=[run, run, dict(run, id="b", ts=at(18, ago=1), minutes=35)]):
            _, rows = self.days(1)
        self.assertEqual([t["minutes"] for t in rows[day(1).isoformat()]["trainings"]], [20, 35])

    def test_custom_moves_are_swapped_in_whole(self):
        before = exercises.CUSTOM_BY_ID
        self.addCleanup(setattr, exercises, "CUSTOM_BY_ID", before)
        path = self.state / "custom.json"
        path.write_text(json.dumps({"example press": {"name": "Example press", "group": "push"}}))
        exercises.swap_custom(path)
        held = exercises.CUSTOM_BY_ID
        self.assertIn("example press", held)
        exercises.swap_custom(None)
        self.assertEqual((exercises.CUSTOM_BY_ID, len(held)), ({}, 1))

    def test_the_whole_log_is_read_past_the_tail(self):
        filler = [{"ts": at(18), "result": "note", "text": "x" * 900} for _ in range(400)]
        self.write({"ts": at(18, ago=90), "result": "manual", "exercise": "dips", "did": 5}, *filler)
        out, rows = self.days(90)
        self.assertEqual(rows[day(90).isoformat()]["moves"][0]["sets"], [5])
        self.assertEqual(out["first"], day(90).isoformat())

    def test_nothing_logged_has_no_first_day(self):
        self.write()
        out, rows = self.days(1)
        self.assertEqual((out["first"], len(rows)), (None, 2))


if __name__ == "__main__":
    unittest.main()

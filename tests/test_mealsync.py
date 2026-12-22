import datetime as dt
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import clock, db, devices, duty, events, server, think
from hub.parts.mail import mailbox
from hub.parts.standby import standby
from hub.parts.meals import meals, mealsync
from hub.parts.health import healthdata
from hub.parts.health import store as healthstore
from hub.parts.meals import store as mealstore

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
OTHER = "com.fitbit.FitbitMobile"
HC = {"protein_g", "carbs_g", "fat_g", "saturated_fat_g", "fiber_g", "sugar_g", "sodium_g", "calcium_g", "iron_g",
      "potassium_g", "vitamin_c_g"}


def at(hour, minute=0, day=10):
    return dt.datetime(2026, 3, day, hour, minute).timestamp()


def food(rid, start, name="Lentil soup", kcal=None, meal=None, end=None, origin=OTHER, **nutrients):
    out = {"kind": "nutrition", "id": rid, "start": start, "end": start + 60 if end is None else end, "origin": origin}
    if name:
        out["name"] = name
    if meal:
        out["meal"] = meal
    held = dict(nutrients, **({"energy_kcal": kcal} if kcal is not None else {}))
    if held:
        out["nutrients"] = held
    return out


class Phone:
    """The phone's side: Health Connect as it keeps this app's records, and the cursor it stores."""

    def __init__(self):
        self.cursor = 0
        self.food = {}
        self.water = {}
        self.writes = 0

    def sync(self, now=None, drop_answer=False):
        while True:
            answer = mealsync.changes({"after": self.cursor}, now=now)
            if drop_answer:
                return
            for change in answer["changes"]:
                self.apply(change)
            self.cursor = answer["cursor"]
            if not answer["changes"]:
                return

    def apply(self, change):
        self.writes += 1
        if change.get("gone"):
            self.food.pop(change["id"], None)
        elif change["id"] not in self.food or self.food[change["id"]]["v"] < change["v"]:
            self.food[change["id"]] = change
        if change.get("no_water"):
            self.water.pop(change["id"], None)
        elif "water_l" in change:
            self.water[change["id"]] = change["water_l"]


class SyncCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        patch = mock.patch.object(think, "ask", side_effect=RuntimeError("no claude in tests"))
        self.thought = patch.start()
        self.addCleanup(patch.stop)
        self.phone = Phone()

    def eat(self, what, ts, kcal=None, kind="meal", nutrients=None, **detail):
        detail = dict({"what": what, "items": [], "estimated": kcal is not None, "kind": kind, "kind_by": "model"}, **detail)
        if nutrients:
            detail["nutrients"] = nutrients
        return mealstore.add_meal(ts, what, kcal, detail, "app", created=ts)

    def arrive(self, *records, deleted=(), now=None):
        return healthdata.ingest({"records": list(records), "deleted": list(deleted)}, now=at(20) if now is None else now)

    def log(self):
        return [meals.shape(r) for r in mealstore.meals()]


class OutCase(SyncCase):
    def test_a_meal_goes_out_with_what_the_log_knows(self):
        meal = self.eat("Chickpea curry", at(19), 700, nutrients={"protein_g": 24.0, "fibre_g": 12.0, "salt_g": 2.5, "iron_mg": 6.0})
        change = mealsync.changes({"after": 0}, now=at(20))["changes"][0]
        self.assertEqual((change["id"], change["ts"], change["name"], change["meal"], change["kcal"]),
                         (meal, at(19), "Chickpea curry", "dinner", 700))
        self.assertEqual(change["nutrients"], {"protein_g": 24.0, "fiber_g": 12.0, "sodium_g": 1.0, "iron_g": 0.006})
        self.assertLessEqual(set(change["nutrients"]), HC)

    def test_unknown_values_are_left_out_and_a_real_zero_stays(self):
        self.eat("Mystery stew", at(19))
        self.eat("Black coffee", at(9), 0, kind="drink", nutrients={"fat_g": 0.0})
        by_name = {c["name"]: c for c in mealsync.changes({"after": 0}, now=at(20))["changes"]}
        self.assertEqual(set(by_name["Mystery stew"]), {"id", "v", "ts", "name", "meal"})
        self.assertEqual(by_name["Black coffee"]["kcal"], 0)
        self.assertEqual(by_name["Black coffee"]["nutrients"], {"fat_g": 0.0})

    def test_the_meal_type_follows_the_kind_and_the_hour(self):
        for kind, hour, want in (("meal", 8, "breakfast"), ("meal", 12, "lunch"), ("meal", 19, "dinner"), ("meal", 1, "dinner"),
                                 ("snack", 12, "snack"), ("drink", 8, "snack")):
            self.assertEqual(mealsync.meal_type(kind, at(hour)), want)

    def test_an_edit_and_a_removal_follow_with_a_higher_version(self):
        meal = self.eat("Toast", at(9), 200)
        self.phone.sync(at(10))
        first = self.phone.food[meal]["v"]
        row = mealstore.meal(meal)
        mealstore.update_meal(meal, 320, dict(row["detail"], what="Toast with egg"))
        self.phone.sync(at(11))
        self.assertEqual((self.phone.food[meal]["name"], self.phone.food[meal]["kcal"]), ("Toast with egg", 320))
        self.assertGreater(self.phone.food[meal]["v"], first)
        meals.remove(meal)
        self.phone.sync(at(12))
        self.assertEqual(self.phone.food, {})

    def test_changes_wait_while_the_phone_is_offline(self):
        kept = self.eat("Porridge", at(8), 350)
        self.phone.sync(at(9))
        short = self.eat("Wrong entry", at(12), 100)
        later = self.eat("Rice bowl", at(13), 600)
        mealstore.update_meal(kept, 400, mealstore.meal(kept)["detail"])
        meals.remove(short)
        self.phone.sync(at(14), drop_answer=True)
        self.assertEqual(self.phone.food[kept]["kcal"], 350)
        self.phone.sync(at(18))
        self.assertEqual({i: c["kcal"] for i, c in self.phone.food.items()}, {kept: 400, later: 600})

    def test_the_backfill_runs_twice_without_a_second_copy(self):
        ids = [self.eat(f"Meal {n}", at(12, day=1) + n * 3600, 100 + n) for n in range(450)]
        self.phone.sync(at(20, day=25))
        self.assertEqual(sorted(self.phone.food), ids)
        once = {i: dict(c) for i, c in self.phone.food.items()}
        self.phone.cursor = 0
        self.phone.sync(at(21, day=25))
        self.assertEqual(self.phone.food, once)
        writes = self.phone.writes
        self.phone.sync(at(22, day=25))
        self.assertEqual(self.phone.writes, writes)

    def test_original_times_and_daily_totals_survive_the_backfill(self):
        for day in range(1, 6):
            self.eat("Breakfast", at(8, 15, day), 300)
            self.eat("Dinner", at(19, 40, day), 700)
        before = {day: sum(m["kcal"] for m in self.log() if clock.day_start(m["ts"]) == clock.day_start(at(12, day=day)))
                  for day in range(1, 6)}
        self.phone.sync(at(20))
        written = {day: sum(c["kcal"] for c in self.phone.food.values()
                            if clock.day_start(c["ts"]) == clock.day_start(at(12, day=day))) for day in range(1, 6)}
        self.assertEqual(written, before)

    def test_versions_go_up_even_when_the_clock_goes_back(self):
        meal = self.eat("Toast", at(9), 200)
        self.phone.sync(at(20))
        mealstore.update_meal(meal, 250, mealstore.meal(meal)["detail"])
        self.phone.sync(at(10))
        self.assertEqual(self.phone.food[meal]["kcal"], 250)

    def test_plain_water_with_a_volume_is_a_hydration_record_too(self):
        meal = self.eat("500 ml water", at(9), 0, kind="drink")
        self.eat("Cola 330 ml", at(10), 140, kind="drink")
        self.eat("2 x 500 ml water", at(11), 0, kind="drink")
        self.eat("Water", at(12), 0, kind="drink")
        self.phone.sync(at(13))
        self.assertEqual(self.phone.water, {meal: 0.5})
        mealstore.update_meal(meal, 0, dict(mealstore.meal(meal)["detail"], what="Water"), text="Water")
        self.phone.sync(at(14))
        self.assertEqual(self.phone.water, {})
        self.assertIn(meal, self.phone.food)

    def test_a_bad_ask_is_refused(self):
        for body in ([], {"after": -1}, {"after": "1"}, {"after": True}, {"after": 1.5}, {"after": 0, "held": "many"}):
            with self.assertRaises(mealsync.SyncError):
                mealsync.changes(body, now=at(20))


class InCase(SyncCase):
    def test_food_from_another_app_is_in_the_log_and_the_totals(self):
        self.arrive(food("a", at(12, 30), "Tomato pasta", 640, "lunch", protein_g=21.4, sodium_g=0.8, fiber_g=7))
        meal = self.log()[0]
        self.assertEqual((meal["what"], meal["kind"], meal["kcal"], meal["ts"], meal["app"], meal["source"]),
                         ("Tomato pasta", "meal", 640, at(12, 30), "Google Health", "health"))
        self.assertEqual(meal["nutrients"], {"protein_g": 21.4, "fibre_g": 7.0, "salt_g": 2.0})
        self.assertFalse(meal["estimated"])
        self.assertEqual(meals.today_sums(at(20))["kcal"], 640)
        text = meals.status_text(at(20))
        self.assertIn("Last meal: Tomato pasta", text)
        self.assertIn("from Google Health", text)

    def test_missing_values_stay_unknown(self):
        self.arrive(food("a", at(12), "Sandwich"), food("b", at(18), None, 500, "dinner"), food("c", at(19), None))
        by_ts = {m["ts"]: m for m in self.log()}
        self.assertIsNone(by_ts[at(12)]["kcal"])
        self.assertIsNone(by_ts[at(12)]["nutrients"])
        self.assertEqual((by_ts[at(18)]["what"], by_ts[at(18)]["kind"]), ("Dinner", "meal"))
        self.assertEqual(by_ts[at(19)]["what"], "Food")
        self.assertEqual(meals.today_sums(at(20))["without_kcal"], 2)

    def test_edits_and_deletions_there_follow(self):
        self.arrive(food("a", at(12), "Soup", 300, "lunch"), food("b", at(18), "Stew", 600, "dinner"))
        ids = {m["what"]: m["id"] for m in self.log()}
        self.arrive(food("a", at(12, 20), "Soup with bread", 420, "lunch"))
        meal = meals.shape(mealstore.meal(ids["Soup"]))
        self.assertEqual((meal["what"], meal["kcal"], meal["ts"]), ("Soup with bread", 420, at(12, 20)))
        self.arrive(deleted=["b"])
        self.assertEqual([m["id"] for m in self.log()], [ids["Soup"]])
        self.arrive(deleted=["a"])
        self.assertEqual(self.log(), [])

    def test_deleted_and_written_again_in_one_post_it_stays(self):
        self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        self.arrive(food("a", at(12), "Soup with bread", 420, "lunch"), deleted=["a"])
        self.assertEqual([(m["what"], m["kcal"]) for m in self.log()], [("Soup with bread", 420)])
        self.assertEqual([r["id"] for r in healthstore.health_records(["nutrition"])], ["a"])

    def test_a_new_title_keeps_the_other_apps_numbers(self):
        self.arrive(food("a", at(12), "Tomato pasta", 640, "lunch", protein_g=21.4))
        meal = self.log()[0]
        line = {"name": meal["items"][0]["name"], "grams": None, "base": meal["items"][0]}
        after = meals.edit(meal["id"], [line], what="Pasta at work", now=at(13))
        self.assertEqual((after["what"], after["kcal"], after["nutrients"]), ("Pasta at work", 640, {"protein_g": 21.4}))
        self.thought.assert_not_called()

    def test_a_record_deleted_during_a_catch_up_stays_away(self):
        self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        meal = self.log()[0]["id"]
        looked, take = threading.Event(), mealsync.take

        def slow(record, now=None):
            looked.set()
            time.sleep(0.2)
            return take(record, now)

        with mock.patch.object(mealsync, "take", side_effect=slow):
            running = threading.Thread(target=mealsync.catch_up, args=(at(21),))
            running.start()
            looked.wait(5)
            self.arrive(deleted=["a"])
            running.join(5)
        self.assertIsNone(mealstore.meal(meal))
        self.assertEqual(self.log(), [])

    def test_the_same_history_twice_gives_one_meal_each(self):
        history = [food(f"r{n}", at(12, day=1) + n * 7200, f"Dish {n}", 100 + n) for n in range(60)]
        self.arrive(*history)
        once = self.log()
        self.arrive(*history)
        mealsync.catch_up(at(21))
        self.assertEqual(self.log(), once)
        self.assertEqual(len(once), 60)

    def test_history_older_than_the_kept_records_stays_in_the_log(self):
        old = at(12) - 900 * 86400
        self.arrive(food("old", old, "Old soup", 300, "lunch"))
        self.assertEqual([m["what"] for m in self.log()], ["Old soup"])
        self.arrive(food("new", at(12), "New soup", 300, "lunch"))
        mealsync.catch_up(at(21))
        self.assertEqual(len(self.log()), 2)

    def test_records_the_hub_already_held_are_taken_in_at_start(self):
        with mock.patch.object(mealsync, "follow"):
            self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        self.assertEqual(self.log(), [])
        mealsync.catch_up(at(21))
        self.assertEqual([m["what"] for m in self.log()], ["Soup"])

    def test_removed_here_it_does_not_come_back(self):
        self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        meals.remove(self.log()[0]["id"])
        self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        self.arrive(food("a", at(12), "Soup", 350, "lunch"))
        mealsync.catch_up(at(21))
        self.assertEqual(self.log(), [])

    def test_corrected_here_it_is_his(self):
        self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        meal = self.log()[0]["id"]
        meals.edit(meal, [{"name": "Soup", "grams": 400, "base": {"name": "Soup", "grams": 200, "kcal": 150}}], now=at(13))
        self.arrive(food("a", at(12), "Soup", 999, "lunch"))
        self.assertEqual(meals.shape(mealstore.meal(meal))["kcal"], 300)
        self.arrive(deleted=["a"])
        self.assertIsNotNone(mealstore.meal(meal))

    def test_his_kind_stands_when_the_entry_changes(self):
        self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        meal = self.log()[0]["id"]
        meals.set_kind("snack", meal)
        self.arrive(food("a", at(12), "Soup", 350, "lunch"))
        row = meals.shape(mealstore.meal(meal))
        self.assertEqual((row["kind"], row["kcal"]), ("snack", 350))

    def test_a_date_without_a_time_counts_for_its_day(self):
        self.arrive(food("a", at(0), "Curry", 600, "dinner"), food("b", at(0), "Day total", 1500, end=at(0, day=11)), now=at(20, day=12))
        times = {m["what"]: m["ts"] for m in self.log()}
        self.assertEqual(times, {"Curry": at(18), "Day total": at(12)})

    def test_a_date_read_early_in_the_day_gets_its_hour_later(self):
        self.arrive(food("a", at(0), "Curry", 600, "dinner"), now=at(9))
        self.assertEqual(self.log()[0]["ts"], at(9))
        mealsync.catch_up(at(21))
        self.assertEqual([m["ts"] for m in self.log()], [at(18)])

    def test_other_health_records_are_no_meals(self):
        healthdata.ingest({"records": [
            {"kind": "hydration", "id": "w", "start": at(9), "end": at(9) + 60, "origin": OTHER, "litres": 0.5},
            {"kind": "steps", "id": "s", "start": at(9), "end": at(10), "origin": OTHER, "count": 100}]}, now=at(20))
        self.assertEqual(self.log(), [])


class LoopCase(SyncCase):
    def test_what_came_in_never_goes_out(self):
        self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        ours = self.eat("Rice bowl", at(18), 600)
        self.phone.sync(at(20))
        self.assertEqual(list(self.phone.food), [ours])
        meals.edit(next(m["id"] for m in self.log() if m["app"]),
                   [{"name": "Soup", "grams": 400, "base": {"name": "Soup", "grams": 200, "kcal": 150}}], now=at(20))
        self.phone.sync(at(21))
        self.assertEqual(list(self.phone.food), [ours])

    def test_our_own_record_under_another_name_is_left_alone(self):
        self.eat("Rice bowl", at(18), 600)
        self.arrive(food("copy", at(18), "Rice bowl", 600, "dinner"))
        self.assertEqual(len(self.log()), 1)
        self.phone.sync(at(20))
        self.assertEqual(len(self.phone.food), 1)

    def test_going_round_many_times_changes_nothing(self):
        self.eat("Rice bowl", at(18), 600)
        self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        for hour in (19, 20, 21):
            self.phone.sync(at(hour))
            self.arrive(food("a", at(12), "Soup", 300, "lunch"), now=at(hour))
        self.assertEqual((len(self.log()), self.phone.writes), (2, 1))


class TwiceCase(SyncCase):
    def test_the_same_meal_by_hand_in_both_is_kept_twice_and_flagged(self):
        ours = self.eat("Chicken curry with rice", at(18, 5), 720)
        self.arrive(food("a", at(18, 30), "Chicken curry", 650, "dinner"))
        self.assertEqual(len(self.log()), 2)
        theirs = next(m["id"] for m in self.log() if m["app"])
        self.assertEqual({m["id"]: m["twin"] for m in meals.room(at(20))["meals"]}, {ours: None, theirs: ours})
        self.assertIn("Maybe the same food logged twice", meals.status_text(at(20)))
        self.assertEqual(meals.today_sums(at(20))["kcal"], 1370)
        meals.act("keep", {"id": theirs})
        self.assertIsNone(next(m for m in meals.room(at(20))["meals"] if m["id"] == theirs)["twin"])
        self.assertNotIn("logged twice", meals.status_text(at(20)))
        self.arrive(food("a", at(18, 30), "Chicken curry", 660, "dinner"))
        self.assertEqual(meals.twins(self.log()), {})

    def test_different_food_or_another_hour_is_not_flagged(self):
        self.eat("Chicken curry", at(18), 720)
        self.arrive(food("a", at(18, 10), "Apple", 80, "snack"), food("b", at(12), "Chicken curry", 720, "lunch"))
        self.assertEqual(meals.twins(self.log()), {})


class QuietCase(SyncCase):
    def test_it_only_refreshes_the_panels(self):
        heard = []
        with mock.patch.object(events, "publish", side_effect=heard.append):
            self.arrive(food("a", at(12), "Soup", 300, "lunch"))
            self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        self.assertEqual([e for e in heard if "meals" in e.get("modules", ())], [{"kind": "panel", "modules": ["meals", "today"]}])
        self.assertEqual({e["kind"] for e in heard}, {"panel"})

    def test_no_model_is_asked_about_it(self):
        self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        self.assertEqual(meals.sort_waiting(), 0)
        self.thought.assert_not_called()

    def test_it_counts_as_having_eaten(self):
        self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        self.assertEqual(meals.last(at(20))["what"], "Soup")
        self.assertIn("Soup", meals.since_meal_text(at(13)))


class KeepCase(SyncCase):
    def test_the_log_is_copied_once_before_anything_moves(self):
        self.eat("Toast", at(9), 200)
        self.phone.sync(at(10))
        target = mealsync.backup_file()
        self.assertEqual([m["text"] for m in json.loads(target.read_text())["meals"]], ["Toast"])
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.eat("Rice", at(12), 500)
        self.phone.sync(at(13))
        self.assertEqual(len(json.loads(target.read_text())["meals"]), 1)

    def test_status_counts_both_ways(self):
        self.eat("Toast", at(9), 200)
        self.arrive(food("a", at(12), "Soup", 300, "lunch"))
        self.phone.sync(at(13))
        mealsync.changes({"after": self.phone.cursor, "held": 1}, now=at(13))
        self.eat("Rice", at(18), 500)
        mealstore.refresh_meal_out(mealsync.describe, at(19))
        state = mealsync.status()
        self.assertEqual({k: state[k] for k in ("logged", "written", "waiting", "held", "read", "maybe_twice")},
                         {"logged": 2, "written": 1, "waiting": 1, "held": 1, "read": 1, "maybe_twice": 0})


class RouteCase(SyncCase):
    def setUp(self):
        super().setUp()
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        gate = mock.patch.object(duty, "is_standby", return_value=False)
        gate.start()
        self.addCleanup(gate.stop)
        self.client = TestClient(server.app)

    def test_the_phone_asks_and_reads_the_counts(self):
        self.eat("Toast", at(9), 200)
        self.assertEqual(self.client.post("/v1/health/meals", json={"after": 0}).status_code, 403)
        answer = self.client.post("/v1/health/meals", json={"after": 0}, headers=HEADERS).json()
        self.assertEqual([c["name"] for c in answer["changes"]], ["Toast"])
        self.assertFalse(answer["more"])
        again = self.client.post("/v1/health/meals", json={"after": answer["cursor"], "held": 1}, headers=HEADERS).json()
        self.assertEqual(again, {"changes": [], "cursor": answer["cursor"], "more": False})
        state = self.client.get("/v1/health/meals", headers=HEADERS).json()
        self.assertEqual((state["written"], state["waiting"], state["held"]), (1, 0, 1))

    def test_a_bad_body_is_a_400(self):
        self.assertEqual(self.client.post("/v1/health/meals", json={"after": "x"}, headers=HEADERS).status_code, 400)

    def test_a_standby_never_answers_the_phone(self):
        with mock.patch.object(duty, "is_standby", return_value=True), mock.patch.dict(standby._state, {"state": "active"}):
            self.assertEqual(self.client.post("/v1/health/meals", json={"after": 0}, headers=HEADERS).status_code, 503)


if __name__ == "__main__":
    unittest.main()

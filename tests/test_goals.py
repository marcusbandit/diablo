"""His daily targets, how a day stands against them, the deficit over finished days and what it suggests."""
import datetime as dt
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from hub import devices, duty, modules, server, settings, toolcall
from hub.parts.meals import deficit, entries, goals, mealdays, meals
from hub.parts.food import food
from hub.parts.health import health
from hub.parts.health import store as healthstore
from hub.parts.meals import store as mealstore
from test_history_days import DAY, HEADERS, TOKEN, HistoryCase, at, day, eat

FOOD = {"protein_g": 130, "carbs_g": 250, "fat_g": 70, "fibre_g": 36, "sugar_g": 40, "salt_g": 4, "saturated_fat_g": 15,
        "potassium_mg": 3600, "calcium_mg": 1000, "iron_mg": 12, "vitamin_c_mg": 120}


class GoalCase(HistoryCase):
    def setUp(self):
        super().setUp()
        for key in (*(f"meals.target.{k}" for k in goals.KINDS), "food.target_kcal", deficit.GOAL_KG, deficit.GOAL_AT):
            self.addCleanup(settings.set_setting, key, "")

    def burn(self, kcal=2400, days=14):
        for ago in range(1, days + 1):
            self.watch(ago, kcal)

    def aims(self, now=None):
        now = now or at(20)
        return goals.every(mealdays.recent_days(now), now)

    def pace(self, now=None):
        now = now or at(20)
        return deficit.pace(mealdays.recent_days(now), now)


class TargetTest(GoalCase):
    def test_calories_follow_what_he_burns_less_a_moderate_deficit(self):
        self.burn(2400)
        aim = self.aims()["kcal"]
        self.assertEqual((aim["kind"], aim["low"], aim["high"], aim["by"]), ("range", 1900, 2200, "measured"))
        self.assertIn("2,400", aim["why"])

    def test_too_few_burned_days_fall_back_to_the_reference(self):
        self.burn(2900, days=goals.BURN_DAYS_MIN - 1)
        aim = self.aims()["kcal"]
        self.assertEqual((aim["low"], aim["high"], aim["by"]), (1700, 2000, "reference"))

    def test_calories_never_go_under_a_safe_floor(self):
        self.burn(1600)
        aim = self.aims()["kcal"]
        self.assertEqual((aim["low"], aim["high"], aim["by"]), (1500, 1600, "low_burn"))
        self.assertIn("1,600", aim["why"])
        self.assertNotIn("200 to 500", aim["why"])
        self.burn(1900)
        self.assertEqual((self.aims()["kcal"]["low"], self.aims()["kcal"]["high"]), (1500, 1700))

    def test_floors_ceilings_and_ranges_follow_the_guidance(self):
        self.burn(2400)
        aims = self.aims()
        self.assertEqual({key: aims[key]["kind"] for key in goals.MAIN},
                         {"kcal": "range", "protein_g": "floor", "carbs_g": "range", "fat_g": "range", "fibre_g": "floor",
                          "sugar_g": "ceiling", "salt_g": "ceiling"})
        self.assertEqual([(aims[k]["low"], aims[k]["high"]) for k in ("protein_g", "carbs_g", "fat_g", "fibre_g", "sugar_g", "salt_g")],
                         [(120, None), (230, 310), (55, 90), (35, None), (None, 90), (None, 5)])
        self.assertEqual(set(aims), {"kcal", *(k for k in entries.KEYS if k not in meals.NO_TARGET)})
        self.assertTrue(all(aim["why"] and aim["source"]["url"] for aim in aims.values()))

    def test_protein_needs_no_weight_and_follows_one_when_he_enters_it(self):
        self.assertEqual((self.aims()["protein_g"]["low"], self.aims()["protein_g"]["by"]), (120, "guide"))
        deficit.set_measure("weight", "90", at(9))
        self.assertEqual((self.aims()["protein_g"]["low"], self.aims()["protein_g"]["by"]), (145, "weight"))
        deficit.set_measure("weight", "", at(9, 5))
        self.assertEqual(self.aims()["protein_g"]["low"], 120)

    def test_his_own_target_wins_and_an_empty_one_brings_the_worked_out_back(self):
        modules.act("meals", "target", {"key": "protein_g", "low": "140"})
        aim = self.aims()["protein_g"]
        self.assertEqual((aim["low"], aim["by"], aim["suggested"]["low"]), (140, "him", 120))
        modules.act("meals", "target", {"key": "protein_g", "low": ""})
        self.assertEqual((self.aims()["protein_g"]["low"], self.aims()["protein_g"]["by"]), (120, "guide"))

    def test_a_range_he_sets_has_two_numbers_and_calories_move_the_budget_too(self):
        self.burn(2400)
        modules.act("meals", "target", {"key": "kcal", "low": 1800, "high": 2100})
        self.assertEqual((self.aims()["kcal"]["low"], self.aims()["kcal"]["high"]), (1800, 2100))
        self.assertEqual(food.budget(at(20))[1], 2100)
        for bad in ({"low": 1800}, {"low": 2100, "high": 1800}, {"low": "a", "high": 5}, {"low": -1, "high": 5}):
            with self.assertRaises(modules.ActFailed):
                modules.act("meals", "target", {"key": "kcal", **bad})
        modules.act("meals", "target", {"key": "kcal"})
        self.assertEqual(self.aims()["kcal"]["by"], "measured")
        self.assertEqual(food.budget(at(20))[1], 2100)
        self.addCleanup(settings.set_setting, "food.deficit_kcal", settings.get("food.deficit_kcal"))
        settings.set_setting("food.deficit_kcal", "500")
        self.assertEqual(food.budget(at(20))[1], 1900)

    def test_the_older_calorie_setting_is_the_top_of_the_range(self):
        settings.set_setting("food.target_kcal", "2000")
        self.assertEqual((self.aims()["kcal"]["low"], self.aims()["kcal"]["high"], self.aims()["kcal"]["by"]), (1700, 2000, "him"))


class JudgeTest(GoalCase):
    FLOOR = {"low": 120, "high": None, "unit": "g"}
    CEILING = {"low": None, "high": 5, "unit": "g"}
    RANGE = {"low": 200, "high": 300, "unit": "g"}

    def state(self, *args, **more):
        found = goals.judge(*args, **more)
        return found["state"], found["by"]

    def test_a_floor(self):
        self.assertEqual(self.state(self.FLOOR, 119.6), ("hit", None))
        self.assertEqual(self.state(self.FLOOR, 80), ("short", 40))
        self.assertEqual(self.state(self.FLOOR, 80, running=True), ("open", 40))
        self.assertEqual(self.state(self.FLOOR, 130, short=True), ("hit", None))
        self.assertEqual(self.state(self.FLOOR, 80, short=True), ("unknown", None))

    def test_a_ceiling(self):
        self.assertEqual(self.state(self.CEILING, 3), ("hit", None))
        self.assertEqual(self.state(self.CEILING, 3, running=True), ("room", 2))
        self.assertEqual(self.state(self.CEILING, 6.2, running=True), ("over", 1.2))
        self.assertEqual(self.state(self.CEILING, 6.2, short=True), ("over", 1.2))
        self.assertEqual(self.state(self.CEILING, 3, short=True), ("unknown", None))

    def test_a_range(self):
        self.assertEqual([self.state(self.RANGE, v)[0] for v in (150, 200, 300, 301)], ["short", "hit", "hit", "over"])
        self.assertEqual(self.state(self.RANGE, 150, running=True), ("open", 50))
        self.assertEqual(self.state(self.RANGE, None), ("unknown", None))

    def test_today_is_open_never_short_and_an_empty_morning_is_zero_so_far(self):
        out, rows = self.rows(0, 0)
        marks = rows[DAY.isoformat()]["marks"]
        self.assertEqual(marks["protein_g"], {"state": "open", "by": 120})
        self.assertEqual(marks["salt_g"], {"state": "room", "by": 5})
        eat(0, 12, 900, nutrients={**FOOD, "protein_g": 40})
        _, rows = self.rows(0, 0)
        self.assertNotIn("short", {mark["state"] for mark in rows[DAY.isoformat()]["marks"].values()})
        self.assertEqual(rows[DAY.isoformat()]["marks"]["protein_g"]["by"], 80)

    def test_a_day_without_food_or_with_too_little_is_neither_hit_nor_missed(self):
        eat(1, 18, 700, nutrients=FOOD)
        eat(3, 18, 2000, nutrients=FOOD)
        _, rows = self.rows(3, 1)
        self.assertEqual([rows[day(n).isoformat()]["state"] for n in (3, 2, 1)], ["whole", "none", "part"])
        self.assertEqual([bool(rows[day(n).isoformat()]["marks"]) for n in (3, 2, 1)], [True, False, False])

    def test_the_focus_is_the_largest_share_off(self):
        self.burn(2400)
        aims = self.aims()
        self.assertEqual(goals.focus({"protein_g": {"state": "short", "by": 30}, "fibre_g": {"state": "short", "by": 20}}, aims)["key"], "fibre_g")
        met = {key: {"state": "hit", "by": None} for key in goals.MAIN}
        self.assertEqual(goals.focus(met, aims), {"key": None, "state": "hit", "by": None})
        self.assertIsNone(goals.focus({**met, "salt_g": {"state": "unknown", "by": None}}, aims))
        self.assertIsNone(goals.focus({"kcal": {"state": "hit", "by": None}}, aims))
        self.assertIsNone(goals.focus({"protein_g": {"state": "unknown", "by": None}}, aims))
        self.assertIsNone(goals.focus({}, aims))

    def test_while_the_day_runs_over_comes_first_then_protein(self):
        aims = self.aims()
        still = {"protein_g": {"state": "open", "by": 100}, "fibre_g": {"state": "open", "by": 35}}
        self.assertEqual(goals.focus(still, aims, True)["key"], "protein_g")
        self.assertEqual(goals.focus({**still, "salt_g": {"state": "over", "by": 1}}, aims, True)["key"], "salt_g")
        self.assertEqual(goals.focus({**still, "protein_g": {"state": "open", "by": 10}}, aims, True)["key"], "fibre_g")


class AverageTest(GoalCase):
    def test_only_full_days_count_and_hits_say_out_of_how_many(self):
        eat(1, 18, 2000, nutrients=FOOD)
        eat(2, 18, 2000, nutrients={**FOOD, "protein_g": 70})
        eat(3, 18, 300, nutrients={**FOOD, "protein_g": 5})
        eat(0, 12, 900, nutrients={**FOOD, "protein_g": 10})
        out = meals.days(day(6).isoformat(), DAY.isoformat(), average=day(6).isoformat(), now=at(20))["average"]
        self.assertEqual((out["days"], out["values"]["protein_g"]["value"]), (2, 100))
        self.assertEqual((out["hits"]["protein_g"], out["marks"]["protein_g"]), ({"hit": 1, "of": 2}, {"state": "short", "by": 20}))
        self.assertIsNone(out["energy"])

    def test_the_average_starts_at_the_day_asked(self):
        eat(1, 18, 2000, nutrients=FOOD)
        eat(9, 18, 3000, nutrients=FOOD)
        out = meals.days(day(13).isoformat(), DAY.isoformat(), average=day(6).isoformat(), now=at(20))
        self.assertEqual((len(out["days"]), out["average"]["days"], out["average"]["values"]["kcal"]["value"]), (14, 1, 2000))

    def test_the_foods_that_gave_the_most(self):
        for ago, grams in ((1, 30), (2, 20)):
            mealstore.add_meal(at(18, ago=ago), "dinner", 900, {"what": "Dinner", "kind": "meal", "kind_by": "him", "nutrients": {"protein_g": grams + 5}, "items": [
                {"name": "Chicken" if ago == 1 else "chicken", "grams": 100, "kcal": 200, "n": {"protein_g": grams}},
                {"name": "Rice", "grams": 100, "kcal": 130, "n": {"protein_g": 5}}]}, "app")
        eat(2, 12, 400, nutrients={"protein_g": 12})
        out = meals.goal_detail("protein_g", day(6).isoformat(), DAY.isoformat(), at(20))
        self.assertEqual([(f["name"].lower(), f["amount"], f["times"]) for f in out["foods"]], [("chicken", 50, 2), ("food", 12, 1), ("rice", 10, 2)])
        self.assertEqual((out["total"], out["goal"]["key"]), (72, "protein_g"))
        self.assertEqual(meals.goal_detail("protein_g", day(5).isoformat(), day(4).isoformat(), at(20))["foods"], [])


class PaceTest(GoalCase):
    def full(self, *pairs):
        for ago, (eaten, burned_) in enumerate(pairs, 1):
            eat(ago, 19, eaten)
            self.watch(ago, burned_)

    def test_the_average_deficit_and_its_kilos(self):
        self.full((1900, 2400), (1800, 2400))
        out = self.pace()
        self.assertEqual((out["days"], out["eaten"], out["burned"], out["balance"], out["kg_week"], out["rough"]), (2, 1850, 2400, -550, -0.5, True))

    def test_surplus_days_pull_it_the_other_way(self):
        self.full((3000, 2300), (2500, 2300))
        self.assertEqual((self.pace()["balance"], self.pace()["kg_week"]), (450, 0.4))

    def test_incomplete_days_and_today_are_left_out_and_counted(self):
        self.full((1900, 2400), (None, 2400), (500, 2400), (1900, 2400))
        self.watch(5, 2400)
        eat(6, 19, 1900)
        eat(0, 12, 100)
        self.watch(0, 1500, hours=15)
        out = self.pace()
        self.assertEqual((out["days"], out["balance"], out["incomplete"]), (2, -500, 4))

    def test_a_day_ends_at_four(self):
        self.full((1900, 2400))
        eat(0, 3, 400, minute=59)
        self.assertEqual(self.pace()["eaten"], 2300)
        self.assertEqual(self.pace(at(3, 58))["days"], 0)

    def test_nothing_to_go_on_gives_no_number(self):
        out = self.pace()
        self.assertEqual((out["days"], out["balance"], out["kg_week"], out["incomplete"], out["goal"], out["weight"]), (0, None, None, 0, None, None))

    def test_two_weeks_of_full_days_are_no_longer_rough(self):
        self.full(*[(1900, 2400)] * deficit.ROUGH_DAYS)
        self.assertFalse(self.pace()["rough"])

    def test_how_long_a_goal_takes_in_weeks_months_and_years(self):
        self.assertEqual(deficit.takes(5, 0.5), {"n": 10, "unit": "week"})
        self.assertEqual(deficit.takes(0.1, 0.5), {"n": 1, "unit": "week"})
        self.assertEqual(deficit.takes(10, 0.5), {"n": 5, "unit": "month"})
        self.assertEqual(deficit.takes(30, 0.2), {"n": 3, "unit": "year"})
        self.assertIsNone(deficit.takes(5, 0))
        self.assertIsNone(deficit.takes(5, -0.3))

    def test_a_goal_needs_no_weight_and_shrinks_with_two(self):
        self.full((1850, 2400))
        modules.act("meals", "body", {"goal": "5,5"})
        self.assertEqual(self.pace()["goal"], {"kg": 5.5, "left": 5.5, "takes": {"n": 11, "unit": "week"}})
        settings.set_setting(deficit.GOAL_AT, str(at(10, ago=20)))
        deficit.set_measure("weight", 90, at(9, ago=21))
        self.assertEqual(self.pace()["goal"]["left"], 5.5)
        healthstore.put_health_records([{"id": "scale", "kind": "weight", "start": at(8), "end": at(8), "off": None, "origin": "com.example.scale", "data": {"kg": 88}}], received=at(12))
        self.assertEqual(self.pace()["goal"]["left"], 3.5)
        self.assertEqual((self.pace()["weight"]["value"], self.pace()["weight"]["change"]), (88, -2))
        modules.act("meals", "body", {"goal": ""})
        self.assertIsNone(self.pace()["goal"])

    def test_a_goal_gets_no_time_in_a_surplus(self):
        self.full((3000, 2400))
        deficit.set_goal(5, at(9))
        self.assertIsNone(self.pace()["goal"]["takes"])

    def test_a_waist_shows_its_change_and_taking_it_away_keeps_the_phones_weight(self):
        healthstore.put_health_records([{"id": "scale", "kind": "weight", "start": at(8), "end": at(8), "off": None, "origin": "com.example.scale", "data": {"kg": 88}}], received=at(12))
        deficit.set_measure("waist", 92, at(9, ago=20))
        deficit.set_measure("waist", 90.5, at(9))
        self.assertEqual((self.pace()["waist"]["value"], self.pace()["waist"]["change"]), (90.5, -1.5))
        modules.act("meals", "body", {"waist": ""})
        self.assertEqual((self.pace()["waist"]["value"], self.pace()["weight"]["value"]), (92, 88))
        for bad in ({"waist": "wide"}, {"weight": 5}, {"goal": -2}):
            with self.assertRaises(modules.ActFailed):
                modules.act("meals", "body", bad)

    def test_a_refused_number_keeps_none_of_the_others(self):
        with self.assertRaises(modules.ActFailed):
            modules.act("meals", "body", {"waist": "90", "weight": "10", "goal": "5"})
        self.assertEqual((self.pace()["waist"], self.pace()["weight"], self.pace()["goal"]), (None, None, None))

    def test_emptying_the_phones_weight_is_refused_and_leaves_an_older_typed_one(self):
        deficit.set_measure("weight", 92, at(9, ago=20))
        healthstore.put_health_records([{"id": "scale", "kind": "weight", "start": at(8), "end": at(8), "off": None, "origin": "com.example.scale", "data": {"kg": 88}}], received=at(12))
        with self.assertRaises(modules.ActFailed):
            modules.act("meals", "body", {"weight": ""})
        self.assertEqual((self.pace()["weight"]["value"], self.pace()["weight"]["change"]), (88, -4))

    def test_correcting_the_weight_on_the_day_the_goal_was_set_is_not_progress(self):
        deficit.set_measure("weight", 90, at(9, ago=20))
        deficit.set_measure("weight", 85, at(9))
        deficit.set_goal(4, at(10))
        deficit.set_measure("weight", 84.8, at(12))
        self.assertEqual(self.pace()["goal"]["left"], 4)


class SpokenTest(GoalCase):
    def test_health_status_gives_the_apps_average_and_pace(self):
        for ago in (1, 2):
            eat(ago, 19, 1850)
            self.watch(ago, 2400)
        with mock.patch("time.time", return_value=at(14)):
            text = toolcall.run("health_status", {})
        shown = self.pace(at(14))
        self.assertIn(f"on average a deficit of {-shown['balance']} kcal a day (eaten 1850, burned 2400) over 2 full days of the last 28", text)
        self.assertIn("about 0.5 kg lost a week, only a rough guess with so few days", text)

    def test_a_midday_figure_is_never_the_days_result(self):
        eat(0, 12, 700)
        health.record({"day": DAY.isoformat(), "since": at(4), "until": at(13), "day_end": at(4, ago=-1), "total_kcal": 1200}, now=at(13))
        text = health.net_line(health.current(at(14)), at(14))
        self.assertIn("Eaten minus burned so far: -500 kcal. Not the day's result", text)
        self.assertNotIn("Eaten minus burned", health.net_line(health.current(at(20)), at(20)))

    def test_nothing_logged_today_is_not_a_deficit(self):
        health.record({"day": DAY.isoformat(), "since": at(4), "until": at(13), "day_end": at(4, ago=-1), "total_kcal": 1200}, now=at(13))
        self.assertNotIn("-1200", health.net_line(health.current(at(13)), at(13)))
        self.assertNotIn("Eaten minus", health.meals_line(at(13)))

    def test_meal_status_gives_target_eaten_left_and_state(self):
        eat(0, 12, 900, nutrients={**FOOD, "protein_g": 40, "salt_g": 6})
        eat(1, 19, 2000, nutrients=FOOD)
        text = meals.status_text(at(14))
        self.assertIn("protein 40 of at least 120 g, 80 g to go", text)
        self.assertIn("salt 6 of at most 5 g, over by 1 g", text)
        self.assertIn("What matters most now: salt, over by 1 g.", text)
        self.assertIn("average of the 1 logged in full (6 incomplete left out): ", text)
        self.assertIn("protein 130 g a day, hit, hit 1 of 1", text)


class GoalEndpointTest(GoalCase):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(server, "get_config", return_value={"hub_token": TOKEN}),
                      mock.patch.object(devices, "get_config", return_value={"hub_token": TOKEN}),
                      mock.patch.object(duty, "is_standby", return_value=False)):
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def test_one_target_and_the_days_block(self):
        dates = {"since": "2026-03-01", "until": "2026-03-07"}
        self.assertEqual(self.client.get("/v1/meals/goal", params={"key": "protein_g", **dates}, headers=HEADERS).json()["goal"]["kind"], "floor")
        self.assertEqual(self.client.get("/v1/meals/goal", params={"key": "gold", **dates}, headers=HEADERS).status_code, 400)
        self.assertEqual(self.client.get("/v1/meals/goal", params={"key": "protein_g", **dates}).status_code, 403)
        body = self.client.get("/v1/meals/days", params={**dates, "average": "2026-03-01"}, headers=HEADERS).json()
        self.assertEqual([goal["key"] for goal in body["goals"]], list(goals.KINDS))
        self.assertIn("pace", body)
        self.assertEqual(self.client.get("/v1/meals/days", params={**dates, "average": "x"}, headers=HEADERS).status_code, 400)


if __name__ == "__main__":
    unittest.main()

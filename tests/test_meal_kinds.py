import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import charter, db, deskbox, modules, personas, questions, settings, think, toolcall, tools
from hub.parts.desktop import checkins, proactive
from hub.parts.mail import mailbox
from hub.parts.meals import entries, meals
from hub.parts.health import store as healthstore
from hub.parts.meals import store as mealstore

from tests.test_checkins import CFG, ClockBase, said_at

MINUTE = 60
HOUR = 3600


def at(day, hour, minute=0):
    return dt.datetime(2026, 12, day, hour, minute).timestamp()


def kinds():
    return [m["kind"] for m in meals.recent()]


class StoreBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        patch = mock.patch.object(think, "ask", side_effect=RuntimeError("no claude in tests"))
        self.thought = patch.start()
        self.addCleanup(patch.stop)

    def estimated(self, kind, kcal, what):
        self.thought.side_effect = None
        self.thought.return_value = {"kcal": kcal, "what": what, "minutes_ago": 0, "kind": kind,
                                     "items": [{"name": what, "grams": 100, "kcal": kcal}]}


class JudgeCase(unittest.TestCase):
    def test_the_words_and_the_calories_decide(self):
        for text, kcal, want in (
                ("Iced latte", 140, "drink"), ("Iced latte (tall, with milk) with creatine", 140, "drink"), ("a coffee", None, "drink"),
                ("Large oat smoothie", 420, "drink"), ("Cola zero 330 ml", 1, "drink"), ("Hot chocolate", 210, "drink"),
                ("40 g gummies", 130, "snack"), ("Salted peanuts and water", 170, "snack"), ("A bag of crisps", 800, "snack"),
                ("Chocolate cake and coffee", 450, "snack"), ("An apple", None, "snack"), ("Creatine 5 g", 0, "snack"),
                ("One small rice ball", 90, "snack"),
                ("Chickpea curry", 700, "meal"), ("Fish and chips", 900, "meal"), ("Porridge with milk", 400, "meal"),
                ("Chicken in cream", None, "meal"), ("A sandwich and a cola", 480, "meal"), ("Toast", None, "meal"),
                ("Peanut butter sandwich", 700, "meal"), ("Orange chicken", None, "meal"), ("Tuna in water", 250, "meal"),
                ("Banana pancakes", 600, "meal"), ("Chocolate bar", 250, "snack")):
            with self.subTest(text=text):
                self.assertEqual(entries.judge(text, kcal=kcal), want)

    def test_the_foods_count_before_the_summary(self):
        foods = [{"name": "Oat milk"}, {"name": "Cocoa powder"}, {"name": "Creatine"}]
        self.assertEqual(entries.judge("Green thing", foods, 200), "drink")


class KindCase(StoreBase):
    def test_the_estimate_gives_the_kind_and_it_is_stored(self):
        self.estimated("drink", 140, "Iced latte")
        meal = meals.log("an iced latte", now=at(8, 10))
        self.assertEqual(meal["kind"], "drink")
        self.assertEqual({k: mealstore.meal(meal["id"])["detail"][k] for k in ("kind", "kind_by")}, {"kind": "drink", "kind_by": "model"})
        self.assertEqual(meals.logged_text(meal, at(8, 10)),
                         "Logged Iced latte as a drink, about 140 kcal. Today 140 kcal so far.")

    def test_a_drink_and_a_snack_do_not_reset_the_timer_but_count_for_the_day(self):
        self.estimated("meal", 700, "Chickpea curry")
        dinner = meals.log("chickpea curry", now=at(8, 19))
        self.estimated("drink", 140, "Iced latte")
        meals.log("iced latte", now=at(8, 21))
        self.assertEqual(meals.last()["id"], dinner["id"])
        self.estimated("snack", 160, "Salted peanuts")
        meals.log("some salted peanuts", now=at(8, 22))
        self.assertEqual(meals.last()["id"], dinner["id"])
        self.assertEqual(meals.card_state(at(8, 23))["last"]["id"], dinner["id"])
        sums = meals.today_sums(at(8, 23))
        self.assertEqual((sums["kcal"], sums["meals"], sums["kinds"]), (1000, 3, {"meal": 1, "snack": 1, "drink": 1}))
        text = meals.status_text(at(8, 23))
        self.assertIn("Last meal: Chickpea curry, 4h 0m ago at 19:00", text)
        self.assertIn("Since then only Salted peanuts (snack, 1h 0m ago), Iced latte (drink, 2h 0m ago).", text)
        self.assertIn("1000 kcal over 1 meal, 1 snack and 1 drink", text)

    def test_a_meal_resets_the_timer(self):
        self.estimated("meal", 700, "Chickpea curry")
        meals.log("chickpea curry", now=at(8, 19))
        self.estimated("meal", 700, "Lentil soup with bread")
        soup = meals.log("lentil soup", now=at(9, 19))
        self.assertEqual(meals.last()["id"], soup["id"])
        self.assertNotIn("Since then", meals.status_text(at(9, 20)))

    def test_no_meal_yet_names_what_there_was(self):
        self.estimated("drink", 5, "Black coffee")
        meals.log("coffee", now=at(8, 10))
        text = meals.status_text(at(8, 11))
        self.assertIn("No real meal logged yet.", text)
        self.assertIn("Today only Black coffee (drink, 1h 0m ago).", text)

    def test_his_word_corrects_the_newest_entry_and_stands(self):
        self.estimated("meal", 700, "Chickpea curry")
        dinner = meals.log("chickpea curry", now=at(8, 19))
        self.estimated("snack", 140, "Two rice balls")
        small = meals.log("two rice balls", now=at(9, 13))
        with mock.patch.object(meals.time, "time", return_value=at(9, 14)):
            said = toolcall.run("meal_kind", {"kind": "meal"})
        self.assertEqual(said, "Two rice balls is a meal now. Last real meal: Two rice balls, 1h 0m ago.")
        self.assertEqual(meals.last()["id"], small["id"])
        self.assertEqual(meals.reestimate(small["id"])["kind"], "meal")
        self.assertEqual(meals.edit(small["id"], [{"name": "Salted peanuts", "grams": 10}])["kind"], "meal")
        toolcall.run("meal_kind", {"kind": "snack", "id": small["id"]})
        self.assertEqual(meals.last()["id"], dinner["id"])
        self.assertEqual(modules.act("meals", "kind", {"id": small["id"], "kind": "drink"}), "Two rice balls, drink.")

    def test_the_newest_entry_is_the_one_logged_last_not_eaten_last(self):
        self.estimated("drink", 140, "Iced latte")
        meals.log("iced latte", now=at(8, 12))
        self.estimated("snack", 300, "Breakfast roll")
        roll = meals.log("a roll this morning", now=at(8, 12, 5), ago_min=240)
        self.assertEqual(meals.set_kind("meal")["id"], roll["id"])

    def test_a_bad_correction_is_refused(self):
        self.assertTrue(toolcall.run("meal_kind", {"kind": "meal"}).startswith("not done"))
        meals.log("toast", now=at(8, 9))
        self.assertTrue(toolcall.run("meal_kind", {"kind": "feast"}).startswith("not done"))
        self.assertTrue(toolcall.run("meal_kind", {"kind": "meal", "id": 99}).startswith("not done"))
        self.assertTrue(toolcall.run("meal_kind", {}).startswith("not done"))

    def test_he_may_say_which_it_was_when_he_logs_it(self):
        self.estimated("meal", 500, "Cheese sandwich")
        with mock.patch.object(meals.time, "time", return_value=at(8, 12)):
            toolcall.run("meal_log", {"text": "a cheese sandwich", "kind": "snack"})
            self.assertTrue(toolcall.run("meal_log", {"text": "soup", "kind": "feast"}).startswith("not done"))
        self.assertEqual(kinds(), ["snack"])
        self.assertEqual(tools.refreshes("meal_kind"), "meals")


class SortCase(StoreBase):
    def old(self, hour, text, kcal):
        return mealstore.add_meal(at(8, hour), text, kcal, {"what": text}, "app")

    def test_old_entries_read_right_before_and_after_the_sorting(self):
        ids = [self.old(9, "Iced latte", 140), self.old(13, "Waffles and cocoa", 640), self.old(19, "Ramen", 800)]
        self.assertEqual(kinds(), ["meal", "meal", "drink"])
        self.thought.side_effect = None
        self.thought.return_value = {"entries": [{"id": ids[0], "kind": "drink"}, {"id": ids[1], "kind": "snack"},
                                                 {"id": ids[2], "kind": "meal"}, {"id": 999, "kind": "meal"}]}
        self.assertEqual(meals.sort_waiting(), 3)
        self.assertIn(f"{ids[0]}: Iced latte, 140 kcal", self.thought.call_args.args[1])
        self.assertEqual(kinds(), ["meal", "snack", "drink"])
        self.assertEqual(mealstore.meal(ids[1])["detail"], {"what": "Waffles and cocoa", "kind": "snack", "kind_by": "model"})
        self.assertEqual(mealstore.meal(ids[1])["kcal"], 640)
        self.thought.reset_mock()
        self.assertEqual(meals.sort_waiting(), 0)
        self.thought.assert_not_called()

    def test_his_word_is_never_sorted_over(self):
        first, second = self.old(9, "Waffles and cocoa", 640), self.old(10, "Ramen", 800)

        def think(*args, **kwargs):
            meals.set_kind("drink", first)
            return {"entries": [{"id": first, "kind": "snack"}, {"id": second, "kind": "meal"}]}

        self.thought.side_effect = think
        meals.sort_waiting()
        self.assertEqual(kinds(), ["meal", "drink"])
        self.assertEqual(mealstore.meal(first)["detail"]["kind_by"], "him")

    def test_an_entry_changed_during_the_sorting_is_judged_again(self):
        latte = self.old(9, "Iced latte", 140)

        def think(*args, **kwargs):
            detail = {"what": "Pasta and a latte", "kind": "meal", "kind_by": "rule"}
            mealstore.update_meal(latte, 840, detail, text="pasta and a latte")
            return {"entries": [{"id": latte, "kind": "drink"}]}

        self.thought.side_effect = think
        meals.sort_waiting()
        self.assertEqual(kinds(), ["meal"])
        self.assertEqual([row["id"] for row in mealstore.meals_to_sort(10)], [latte])

    def test_a_failed_sorting_leaves_them_for_the_next_one(self):
        self.old(9, "Iced latte", 140)
        with self.assertRaises(RuntimeError):
            meals.sort_waiting()
        self.assertEqual(len(mealstore.meals_to_sort(10)), 1)
        self.assertEqual(kinds(), ["drink"])

    def test_a_failed_estimate_is_judged_by_its_words_and_sorted_later(self):
        meal = meals.log("an iced latte", now=at(8, 9))
        self.assertEqual((meal["kcal"], meal["kind"]), (None, "drink"))
        self.assertEqual([row["id"] for row in mealstore.meals_to_sort(10)], [meal["id"]])


SCHEDULE = dict(CFG, meal_long_h=96)


class RhythmCase(StoreBase):
    def eat(self, day, hour, minute=0, kcal=800, kind="meal"):
        mealstore.add_meal(at(day, hour, minute), "Ramen", kcal, {"what": "Ramen", "kind": kind, "kind_by": "model"}, "app")

    def test_the_default_holds_until_the_log_tells(self):
        self.eat(1, 21)
        self.eat(2, 21)
        self.assertIsNone(meals.usual(at(3, 12)))
        self.assertEqual(checkins.meal_from(at(2, 21), SCHEDULE, at(3, 12)), at(3, 20))
        self.assertEqual(checkins.meal_from(at(2, 21), dict(SCHEDULE, meal_usual="nonsense"), at(3, 12)), at(3, 20))

    def test_the_usual_time_is_the_middle_of_the_biggest_meals(self):
        for day, hour in ((1, 17), (2, 18), (3, 18), (4, 21)):
            self.eat(day, hour)
        self.eat(3, 9, kcal=300)
        self.eat(4, 12, kcal=140, kind="drink")
        self.assertEqual(meals.usual_clock(meals.usual(at(5, 12))), "18:00")
        self.assertIn("He usually eats around 18:00.", meals.status_text(at(5, 12)))
        self.assertEqual(checkins.meal_from(at(4, 21), SCHEDULE, at(5, 12)), at(5, 19))

    def test_a_meal_past_midnight_belongs_to_the_evening_before(self):
        for day in (2, 3, 4):
            self.eat(day, 0, 30)
        self.assertEqual(meals.usual_clock(meals.usual(at(5, 12))), "00:30")

    def test_a_day_with_a_meal_is_quiet_until_the_next_evening(self):
        self.assertEqual(checkins.meal_from(at(8, 13), SCHEDULE, at(8, 21)), at(9, 20))
        self.assertEqual(checkins.meal_from(at(7, 23), SCHEDULE, at(8, 12)), at(8, 20))

    def test_a_late_rhythm_is_asked_before_the_night_begins(self):
        for day in (1, 2, 3):
            self.eat(day, 22, 30)
        self.assertEqual(checkins.meal_from(at(3, 22, 30), SCHEDULE, at(4, 12)), at(4, 22, 30))

    def test_a_usual_time_in_the_night_is_asked_before_it(self):
        for day in (2, 3, 4):
            self.eat(day, 0, 15)
        self.assertEqual(checkins.meal_from(at(4, 0, 15), SCHEDULE, at(4, 12)), at(4, 22, 30))

    def test_a_coffee_well_after_a_yes_keeps_the_yes(self):
        record = {"ate_at": at(8, 20)}
        mealstore.add_meal(at(8, 20, 20), "Espresso", 5, {"kind": "drink", "kind_by": "model"}, "diablo", created=at(8, 20, 20))
        self.assertEqual(checkins.meal_last(record, at(8, 21)), at(8, 20))

    def test_a_yes_that_turned_out_a_latte_is_no_meal(self):
        self.eat(7, 19)
        record = {"ate_at": at(8, 20)}
        self.assertEqual(checkins.meal_last(record, at(8, 21)), at(8, 20))
        mealstore.add_meal(at(8, 19, 50), "Latte", 140, {"kind": "drink", "kind_by": "model"}, "diablo", created=at(8, 20, 1))
        self.assertEqual(checkins.meal_last(record, at(8, 21)), at(7, 19))


class RhythmLoopCase(ClockBase):
    def setUp(self):
        super().setUp()
        settings.set_setting("proactive.night", "23:00-09:00")
        settings.set_setting("checkins.meal_gap_h", "12")
        for day in (5, 6, 7):
            self.log(at(day, 19), "Ramen", 800, "meal")

    def log(self, ts, what, kcal, kind):
        mealstore.add_meal(ts, what, kcal, {"what": what, "kind": kind, "kind_by": "model"}, "app", created=ts)

    def day(self, begin, end, loop=None):
        return self.ticks([begin + i * MINUTE for i in range(int((end - begin) / MINUTE))], loop=loop)

    def away(self, begin, end, loop):
        """The hub looks on while nobody touches the desk."""
        still = {"cursor": "still", "window": "w", "fullscreen": False, "call": None, "dictating": False, "sound": []}
        with mock.patch.object(self, "desk", side_effect=lambda args, **_: still if args[0] == "probe" else {"ok": False}):
            return self.day(begin, end, loop)[1]

    def test_a_recent_meal_keeps_her_on_the_schedule(self):
        self.log(at(8, 1), "Fried rice", 900, "meal")
        out, loop = self.day(at(8, 15), at(8, 17))
        self.assertNotIn("meal", out)
        self.assertEqual(loop.last["meal"], "no ask before Tue 17:00")
        settings.set_setting("checkins.meal_long_h", "24")
        out, loop = self.day(at(8, 17), at(8, 20), loop)
        self.assertNotIn("meal", out)
        self.assertEqual(loop.last["meal"], "no ask before Tue 20:00")
        out, _ = self.day(at(8, 20), at(8, 20, 30), loop)
        self.assertEqual(out.count("meal"), 1)
        self.assertIn("about 19 hours", self.said[0][1])
        self.assertEqual(self.said[0][2], personas.MILIM)

    def test_a_latte_and_peanuts_do_not_count_and_are_named(self):
        self.log(at(8, 10), "Iced latte", 140, "drink")
        self.log(at(8, 15, 30), "Salted peanuts", 160, "snack")
        out, _ = self.day(at(8, 16), at(8, 16, 30))
        self.assertEqual(out.count("meal"), 1)
        self.assertIn("iced latte and salted peanuts", self.said[0][1])

    def test_a_real_meal_late_in_the_day_is_the_only_one(self):
        self.log(at(8, 18), "Curry with rice", 700, "meal")
        out, loop = self.day(at(8, 18), at(8, 23))
        self.assertNotIn("meal", out)
        loop = self.away(at(8, 23), at(9, 11), loop)
        out, _ = self.day(at(9, 11), at(9, 15), loop)
        self.assertNotIn("meal", out)
        self.assertEqual(loop.last["meal"], "no ask before Wed 15:00")

    def test_never_in_the_night(self):
        out, loop = self.day(at(8, 23), at(9, 4))
        self.assertNotIn("meal", out)
        self.assertIn("it is night", loop.last["held"]["meal"])

    def test_not_right_after_food_talk(self):
        said_at(at(8, 19, 50), "user", "What should I eat tonight?", {"persona": "milim"})
        out, _ = self.day(at(8, 20), at(8, 21, 10))
        self.assertNotIn("meal", out)

    def test_the_desktop_card_waits_for_the_same_moment(self):
        self.assertEqual(checkins.meal_ask_from(at(8, 12), self.state), at(8, 16))

    def test_his_first_touch_after_a_night_is_not_an_ask(self):
        self.log(at(8, 2), "Noodles", 700, "meal")
        _, loop = self.day(at(8, 2), at(8, 2, 10))
        loop = self.away(at(8, 2, 10), at(8, 17), loop)
        out, loop = self.day(at(8, 17), at(8, 18, 55), loop)
        self.assertNotIn("meal", out)
        record = json.loads(self.state.read_text())["active"]
        self.assertEqual(record["up_at"], at(8, 17))

    def test_an_early_day_is_asked_twice(self):
        _, loop = self.day(at(7, 23), at(7, 23, 10))
        loop = self.away(at(7, 23, 10), at(8, 9), loop)
        out, loop = self.day(at(8, 9), at(8, 13, 10), loop)
        self.assertEqual(out.count("meal"), 1)
        self.log(at(8, 13, 15), "Omelette", 600, "meal")
        out, loop = self.day(at(8, 13, 30), at(8, 19), loop)
        self.assertNotIn("meal", out)
        out, loop = self.day(at(8, 19), at(8, 20), loop)
        self.assertEqual(out.count("meal"), 1)
        self.log(at(8, 20), "Tomato soup", 500, "meal")
        out, _ = self.day(at(8, 20), at(9, 4), loop)
        self.assertNotIn("meal", out)

    def test_a_message_from_the_phone_says_he_is_up(self):
        settings.set_setting("checkins.meal_long_h", "96")
        with mock.patch.object(proactive, "watched", side_effect=lambda: (self.now, 0.0)):
            said_at(at(8, 3), "user", "Good night")
            _, loop = self.day(at(8, 2, 50), at(8, 10))
            said_at(at(8, 10), "user", "Good morning", source="phone")
            self.day(at(8, 10), at(8, 12), loop)
        self.assertEqual(json.loads(self.state.read_text())["active"]["up_at"], at(8, 10))

    def test_time_nobody_watched_is_no_rest(self):
        _, loop = self.day(at(7, 22), at(7, 22, 10))
        self.day(at(8, 18), at(8, 18, 10), loop)
        self.assertNotIn("up_at", json.loads(self.state.read_text())["active"])


def slept(begin, end, key="s1"):
    healthstore.put_health_records([{"id": key, "kind": "sleep", "start": begin, "end": end, "off": 3600, "origin": "com.example.sleep",
                            "data": {}}], received=end)


class DayCase(StoreBase):
    """When she may ask, by his last meal, when he got up and the schedule, on made-up days."""

    def setUp(self):
        super().setUp()
        self.state = {"meal": {}, "active": {}}
        settings.set_setting("checkins.meal_usual", "20:40")

    def eat(self, *when, kcal=800, kind="meal"):
        mealstore.add_meal(at(*when), "Pasta", kcal, {"what": "Pasta", "kind": kind, "kind_by": "model"}, "app", created=at(*when))

    def asks(self, now):
        cfg = checkins.config()
        last = checkins.meal_last(self.state["meal"], now)
        return checkins.meal_from(last, cfg, now, **checkins.meal_today(self.state, cfg, now))

    def up(self, *when, rest_h=8):
        self.state["active"] = {"at": at(*when), "day": checkins.meal_day(at(*when)), "up_at": at(*when), "rest": rest_h * 3600}

    def test_a_day_after_the_last_meal_she_asks_in_the_afternoon(self):
        for day in (3, 4, 5, 6):
            self.eat(day, 20, 40)
        self.eat(7, 18, 30)
        self.eat(8, 13, kcal=140, kind="drink")
        slept(at(8, 4), at(8, 12))
        self.assertEqual(meals.usual_clock(meals.usual(at(8, 13))), "20:40")
        self.assertEqual(self.asks(at(8, 13)), at(8, 16))

    def test_a_recent_meal_keeps_the_schedule(self):
        self.eat(8, 6, 30)
        slept(at(8, 7), at(8, 14))
        self.assertEqual(self.asks(at(8, 15)), at(8, 21, 40))

    def test_an_early_day_has_two_asks(self):
        self.eat(7, 20)
        slept(at(8, 1), at(8, 9, 30))
        self.assertEqual(self.asks(at(8, 10)), at(8, 13, 30))
        self.eat(8, 14)
        self.assertEqual(self.asks(at(8, 15)), at(8, 20))
        self.eat(8, 20, 15)
        self.assertGreater(self.asks(at(8, 21)), at(9, 4))

    def test_a_late_lunch_leaves_the_second_ask_before_the_night(self):
        self.eat(7, 20)
        slept(at(8, 3), at(8, 11))
        self.eat(8, 17)
        self.assertEqual(self.asks(at(8, 18)), at(8, 22, 30))
        self.eat(8, 18, 45)
        self.assertGreater(self.asks(at(8, 19)), at(9, 4))

    def test_a_bare_yes_is_the_first_meal_of_two(self):
        self.eat(7, 20)
        slept(at(8, 1), at(8, 9, 30))
        self.state["meal"] = {"ate_at": at(8, 14), "yeses": [at(8, 14)]}
        self.assertEqual(self.asks(at(8, 15)), at(8, 20))
        self.state["meal"] = {"ate_at": at(8, 20, 5), "yeses": [at(8, 14), at(8, 20, 5)]}
        self.assertGreater(self.asks(at(8, 21)), at(9, 4))

    def test_one_sitting_logged_in_parts_is_one_meal(self):
        self.eat(7, 20)
        slept(at(8, 1), at(8, 9, 30))
        self.eat(8, 14)
        self.eat(8, 14, 40)
        self.assertEqual(self.asks(at(8, 15)), at(8, 20))

    def test_a_late_day_gets_one_meal_and_time_to_wake(self):
        self.eat(7, 18)
        slept(at(8, 8), at(8, 16))
        self.assertEqual(self.asks(at(8, 16, 5)), at(8, 20))
        self.eat(8, 17)
        self.assertGreater(self.asks(at(8, 18)), at(9, 4))

    def test_the_schedule_waits_after_he_gets_up_too(self):
        self.eat(7, 18)
        slept(at(8, 12), at(8, 20))
        self.assertEqual(self.asks(at(8, 20, 5)), at(8, 22))

    def test_up_just_before_the_night_is_left_alone(self):
        self.eat(7, 18)
        slept(at(8, 14), at(8, 21))
        self.assertGreater(self.asks(at(8, 21, 5)), at(9, 9))

    def test_no_wake_data_assumes_noon(self):
        self.eat(7, 18, 30)
        self.assertEqual(self.asks(at(8, 13)), at(8, 16))
        self.eat(8, 12, 30)
        self.assertEqual(self.asks(at(8, 13)), at(8, 18, 30))

    def test_a_meal_before_bed_is_not_the_days_first(self):
        self.eat(8, 4, 30)
        self.assertEqual(self.asks(at(8, 13)), at(8, 20, 30))
        slept(at(8, 5), at(8, 12, 30))
        self.assertEqual(self.asks(at(8, 13)), at(8, 20, 30))

    def test_a_first_touch_counts_when_the_phone_knows_no_sleep(self):
        self.eat(7, 18)
        self.up(8, 10)
        self.assertEqual(self.asks(at(8, 11)), at(8, 14))
        self.assertEqual(self.asks(at(9, 11)), at(9, 16))
        slept(at(8, 1), at(8, 9))
        self.assertEqual(self.asks(at(8, 11)), at(8, 13))

    def test_the_longest_sleep_is_the_night_and_pieces_join(self):
        slept(at(8, 2), at(8, 6), "a")
        slept(at(8, 6, 40), at(8, 10), "b")
        slept(at(8, 15), at(8, 18, 30), "nap")
        self.assertEqual(checkins.slept_until(at(8, 20), 3 * 3600), at(8, 10))
        self.assertEqual(checkins.slept_until(at(8, 14), 3 * 3600), at(8, 10))
        self.assertIsNone(checkins.slept_until(at(9, 12), 3 * 3600))

    def test_a_long_time_out_is_not_a_night(self):
        record = {}
        for when in (at(8, 2), at(8, 9), at(8, 9, 30), at(8, 17, 30)):
            record = checkins.note_active(record, when, 3 * 3600)
        self.assertEqual(record["up_at"], at(8, 9))

    def test_a_yes_and_its_meal_entered_later_are_one(self):
        self.eat(7, 20)
        slept(at(8, 1), at(8, 9, 30))
        self.state["meal"] = {"ate_at": at(8, 14), "yeses": [at(8, 14)]}
        mealstore.add_meal(at(8, 12), "Pasta", 800, {"kind": "meal", "kind_by": "model"}, "app", created=at(8, 14, 10))
        self.assertEqual(checkins.meal_today(self.state, CFG, at(8, 15))["ate"], [at(8, 12)])
        self.assertEqual(self.asks(at(8, 15)), at(8, 18))
        self.state["meal"] = {"ate_at": at(8, 19), "yeses": [at(8, 14), at(8, 19)]}
        self.assertEqual(checkins.meal_today(self.state, CFG, at(8, 20))["ate"], [at(8, 12), at(8, 19)])

    def test_a_breakfast_counts_without_wake_data(self):
        self.eat(7, 20)
        self.eat(8, 8, 30)
        self.assertEqual(self.asks(at(8, 10)), at(8, 14, 30))

    def test_a_second_meal_never_runs_into_the_next_day(self):
        cfg = dict(CFG, night="off")
        moment = checkins.meal_from(at(8, 23), cfg, at(8, 23, 30), at(8, 9), [at(8, 23)])
        self.assertEqual(moment, at(9, 16))

    def test_the_longest_rest_is_when_he_got_up(self):
        record = {}
        for when in (at(7, 23), at(8, 4, 10), at(8, 5), at(8, 13), at(8, 13, 5), at(8, 18)):
            record = checkins.note_active(record, when, 3 * 3600)
        self.assertEqual(record["up_at"], at(8, 13))
        record = checkins.note_active(record, at(9, 0), 3 * 3600)
        self.assertEqual(checkins.woke_at(record, CFG, at(9, 1)), at(8, 13))
        self.assertIsNone(checkins.woke_at(record, CFG, at(9, 12)))

    def test_no_moment_is_in_the_night(self):
        night = checkins.config()["night"]
        for wake in range(4, 23):
            for ate in range(0, 30):
                with self.subTest(wake=wake, ate=ate):
                    moment = checkins.meal_from(at(7, 0) + ate * 3600, dict(CFG), at(8, 23), at(8, wake))
                    self.assertFalse(deskbox.at_night(night, dt.datetime.fromtimestamp(moment)))

    def test_a_night_past_midnight_holds_too(self):
        cfg = dict(CFG, night="01:00-10:00", meal_usual="01:30")
        self.assertEqual(checkins.meal_from(at(8, 12, 30), cfg, at(8, 13), at(8, 11)), at(9, 0, 30))
        self.assertEqual(checkins.meal_from(at(7, 12), cfg, at(8, 5), at(8, 4, 30)), at(8, 10))

    def test_a_second_meal_gets_one_ask_more(self):
        spent = {"day": checkins.meal_day(at(8, 20)), "count": 3}
        day = {"woke": at(8, 9), "ate": [at(8, 13)]}
        self.assertIsNone(checkins.meal_due(at(8, 13), spent, CFG, at(8, 20), **day))
        self.assertEqual(checkins.meal_due(at(8, 13), dict(spent, count=4), CFG, at(8, 20), **day), "today's asks are used up")

    def test_the_card_and_the_chats_rest_once_the_asks_are_used_up(self):
        self.eat(7, 18, 30)
        slept(at(8, 3), at(8, 11))
        path = Path(self.tmp.name) / "checkins.json"
        path.write_text(json.dumps({"meal": {"day": checkins.meal_day(at(8, 20)), "count": 2}}))
        self.assertEqual(checkins.meal_ask_from(at(8, 20), path), at(8, 15))
        path.write_text(json.dumps({"meal": {"day": checkins.meal_day(at(8, 20)), "count": 3}}))
        self.assertEqual(checkins.meal_ask_from(at(8, 20), path), at(9, 16))
        self.assertIn("before Wed 16:00.", checkins.meal_ask_line(at(8, 20), path))

    def test_meal_status_gives_the_same_moment(self):
        self.eat(7, 18, 30)
        slept(at(8, 3), at(8, 11))
        path = Path(self.tmp.name) / "checkins.json"
        with mock.patch.object(checkins, "STATE", path):
            early = meals.status_text(at(8, 13))
            self.assertIn("He got up around 11:00.", early)
            self.assertIn("before Tue 15:00.", early)
            self.assertIn("he may be asked whether he has eaten", meals.status_text(at(8, 15)))


def cph(day, hour, minute=0):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=checkins.ZONE).timestamp()


class CreatineTickCase(StoreBase):
    def tick(self):
        return (checkins.load().get("creatine") or {}).get("taken")

    def test_logging_it_ticks_the_day_from_four(self):
        mealstore.add_meal(cph(8, 3, 30), "berry shake with creatine", 140, {}, "app")
        self.assertIsNone(checkins.creatine_done(cph(8, 12)))
        mealstore.add_meal(cph(8, 4, 30), "berry shake with creatine", 140, {}, "app")
        self.assertEqual(checkins.creatine_done(cph(8, 12)), "meal")
        self.assertEqual(self.tick(), "meal")
        self.assertIsNone(checkins.creatine_done(cph(9, 12)))

    def test_a_wrong_entry_taken_off_opens_the_day_again(self):
        wrong = mealstore.add_meal(cph(8, 10), "berry shake with creatine", 140, {}, "app")
        self.assertEqual(checkins.creatine_done(cph(8, 12)), "meal")
        meals.remove(wrong)
        self.assertIsNone(checkins.creatine_done(cph(8, 13)))
        self.assertIsNone(self.tick())
        self.assertEqual([a["answer"] for a in checkins.creatine_log(now=cph(8, 14))], ["yes", "withdrawn"])
        record = checkins.creatine_seen(checkins.load()["creatine"], True, cph(8, 13))
        self.assertIsNone(checkins.creatine_due(record, CFG, cph(8, 13, 5)))

    def test_meal_status_reads_the_tick_without_writing_it(self):
        mealstore.add_meal(cph(8, 10), "berry shake with creatine", 140, {}, "app")
        self.assertEqual(checkins.creatine_done(cph(8, 12), keep=False), "meal")
        self.assertIsNone(self.tick())

    def test_telling_either_voice_ticks_it_once(self):
        for voice in (personas.DIABLO, personas.MILIM):
            with self.subTest(voice=voice):
                db.init(str(Path(self.tmp.name) / f"{voice}.db"))
                checkins.STATE.unlink(missing_ok=True)
                checkins.CREATINE_LOG.unlink(missing_ok=True)
                said_at(at(8, 10), "user", "I took my creatine", {"persona": voice})
                self.assertEqual(checkins.creatine_done(at(8, 12)), "said")
                self.assertEqual(checkins.creatine_done(at(8, 13)), "said")
                self.assertEqual([a["source"] for a in checkins.creatine_log(now=at(8, 14))], ["said"])

    def test_meal_status_tells_both_voices(self):
        self.assertIn("Creatine: not taken yet today.", meals.status_text(at(8, 12)))
        mealstore.add_meal(at(8, 10), "creatine", 0, {}, "diablo")
        self.assertIn("Creatine: taken today.", meals.status_text(at(8, 12)))
        for persona in (personas.DIABLO, personas.MILIM):
            said = charter.whole(persona)
            self.assertIn("never once it says taken", said)
            self.assertIn("meal_kind", said)

    def test_the_reminder_services_own_words_are_known(self):
        from reminders.diablo_reminders import voice

        now = dt.datetime(2026, 12, 8, 10, tzinfo=dt.timezone.utc)
        for number in range(len(voice.ON_TIME)):
            for late in (0, 600):
                row = {"text": "Take your creatine", "due_at": now.timestamp() - late, "due_local": "2026-12-08T10:00",
                       "reminder_id": number}
                self.assertTrue(checkins.creatine_reminder(voice.render(row, now)), (number, late))

    def test_only_a_bare_creatine_reminder_goes_quiet(self):
        for text in ("A word, as promised. Take your creatine, sir.", "As you requested, a gentle reminder: creatine 5 g",
                     "Pardon the interruption. You asked me to remind you: Don't forget your creatine today\n\n"
                     "I shall remind you again tomorrow."):
            self.assertTrue(checkins.creatine_reminder(text), text)
        for text in ("A word, as promised. Buy creatine", "The hour you named has arrived. Take your creatine and call Alex",
                     "A word, as promised. Take the bins out", "A word, as promised. Has the creatine arrived?",
                     "A word, as promised. Take creatine and husk"):
            self.assertFalse(checkins.creatine_reminder(text), text)


class CreatineSilenceCase(ClockBase):
    def setUp(self):
        super().setUp()
        settings.set_setting("checkins.meal", "off")
        settings.set_setting("checkins.creatine", "on")

    def boot(self, start, loop=None):
        return self.ticks([start + i * MINUTE for i in range(10)], loop=loop)

    def test_silent_at_first_boot_when_either_voice_heard_it(self):
        for voice in (personas.DIABLO, personas.MILIM):
            with self.subTest(voice=voice):
                db.init(str(Path(self.tmp.name) / f"{voice}.db"))
                settings.set_setting("checkins.meal", "off")
                settings.set_setting("checkins.github", "off")
                settings.set_setting("proactive.night", "off")
                self.state.unlink(missing_ok=True)
                said_at(at(8, 8), "user", "I had my creatine already", {"persona": voice})
                out, loop = self.boot(at(8, 12))
                self.assertEqual((out, self.said), ([None] * 10, []))
                self.assertEqual(loop.last["creatine"], checkins.TAKEN_WHY)

    def test_a_tick_takes_an_open_ask_back(self):
        out, loop = self.boot(at(8, 12))
        self.assertEqual(out.count("creatine"), 1)
        card = proactive.pending_offer()
        mealstore.add_meal(at(8, 12, 9), "berry shake with creatine", 140, {}, "app")
        self.boot(at(8, 12, 10), loop)
        self.assertEqual(questions.get(card["id"])["state"], "cancelled")
        answers = [json.loads(line)["answer"] for line in checkins.CREATINE_LOG.read_text().splitlines()]
        self.assertEqual(answers, ["yes"])

    def test_a_yes_on_the_card_is_the_same_tick(self):
        self.boot(at(8, 12))
        card = proactive.pending_offer()
        checkins.answer(questions.choose(card, [0], "", "voice"), now=at(8, 12, 10), path=self.state)
        self.assertEqual(checkins.creatine_done(at(8, 15), self.state), "card")


class ReminderCase(StoreBase):
    def test_a_creatine_reminder_stays_quiet_once_it_is_ticked(self):
        from fastapi.testclient import TestClient

        from hub import devices, duty, server

        for target in (server, devices, duty):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": "test-token"})
            config.start()
            self.addCleanup(config.stop)
        sent = mock.AsyncMock(return_value={"id": 1, "telegram": False, "repeat": False})
        client = TestClient(server.app)
        body = {"text": "A word, as promised. Take your creatine.", "kind": "reminder"}

        def post(**more):
            return client.post("/v1/notify", headers={"X-Diablo-Token": "test-token"}, json=dict(body, **more)).json()

        with mock.patch.object(server.delivery, "deliver", sent):
            self.assertEqual(post()["id"], 1)
            again = "A word, as promised. " + checkins.LINES["creatine_reminder"]
            with mock.patch.object(checkins, "creatine_done", return_value="said"):
                answer = post()
                self.assertTrue(answer["ok"])
                self.assertIsNone(answer["id"])
                self.assertIsNone(post(text=again, client_id="remind-task-7-100-100")["id"])
                self.assertEqual(sent.await_count, 1)
                self.assertEqual(post(text="A word, as promised. Buy creatine")["id"], 1)


if __name__ == "__main__":
    unittest.main()

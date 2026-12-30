import datetime as dt
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import clock, db, devices, duty, files, lockguard, modules, server, think, toolcall, tools
from hub.parts.mail import mailbox
from hub.parts.meals import entries, meals
from hub.parts.meals import store as mealstore

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


def at(hour, minute=0, day=dt.date(2026, 3, 10)):
    return dt.datetime.combine(day, dt.time(hour, minute)).timestamp()


def guess(kcal=650, what="Pasta with pesto", minutes_ago=0, items=None):
    return {"kcal": kcal, "what": what, "minutes_ago": minutes_ago,
            "items": items if items is not None else [{"name": "pasta", "kcal": 500}, {"name": "pesto", "kcal": 150}]}


def food(name, grams, kcal, protein, carbs, fat, **more):
    return dict({"name": name, "grams": grams, "kcal": kcal, "protein_g": protein, "carbs_g": carbs, "fat_g": fat,
                 "saturated_fat_g": 1, "fibre_g": 2, "sugar_g": 3, "salt_g": 0.5}, **more)


def rich(kcal=650, what="Pasta with pesto", minutes_ago=0):
    return guess(kcal, what, minutes_ago, [food("pasta", 250, 500, 18, 90, 4, iron_mg=2.5),
                                           food("pesto", 30, 150, 2, 1, 15)])


TINY_JPEG = bytes.fromhex(
    "ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f141d1a"
    "1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101011100ffc4001f"
    "0000010501010101010100000000000000000102030405060708090a0bffc400b5100002010303020403050504040000017d010203"
    "00041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738"
    "393a434445464748494a535455565758595a636465666768696a737475767778797a838485868788898a92939495969798999aa2"
    "a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7"
    "f8f9faffda0008010100003f00fbd3ffd9"
)


class MealCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.think = mock.patch.object(think, "ask", return_value=guess())
        self.thought = self.think.start()
        self.addCleanup(self.think.stop)

    def test_log_keeps_the_text_and_the_estimate(self):
        now = at(13)
        meal = meals.log("  pasta   with pesto ", source="desktop", now=now)
        self.assertEqual((meal["what"], meal["kcal"], meal["ts"], meal["source"]), ("Pasta with pesto", 650, now, "desktop"))
        self.assertEqual(meal["text"], "pasta with pesto")
        self.assertEqual([i["name"] for i in meal["items"]], ["Pasta", "Pesto"])
        system, prompt, schema, model, effort = self.thought.call_args.args
        self.assertEqual((prompt, model, effort), ("pasta with pesto", "claude-opus-5-6", "medium"))
        self.assertEqual(self.thought.call_args.kwargs["timeout"], meals.ESTIMATE_TIMEOUT)
        self.assertEqual(set(schema["required"]), {"says", "kcal", "items", "minutes_ago", "what", "kind"})

    def test_a_failed_estimate_keeps_the_meal(self):
        for failure in (RuntimeError("claude failed"), subprocess.TimeoutExpired("claude", 60), OSError("no claude")):
            self.thought.side_effect = failure
            meal = meals.log("a big bowl of ramen", now=at(19))
            self.assertIsNone(meal["kcal"])
            self.assertEqual(meal["what"], "A big bowl of ramen")
            self.assertEqual(mealstore.meal(meal["id"])["text"], "a big bowl of ramen")
        self.assertEqual(len(mealstore.meals()), 3)

    def test_any_estimate_error_keeps_the_meal(self):
        self.thought.side_effect = AttributeError("'list' object has no attribute 'get'")
        meal = meals.log("toast", now=at(9))
        self.assertIsNone(meal["kcal"])
        self.assertEqual(len(mealstore.meals()), 1)

    def test_a_retry_with_the_same_client_id_logs_once(self):
        first = meals.log("two eggs", now=at(9), client_id="abc")
        again = meals.log("two eggs", now=at(9, 5), client_id="abc")
        self.assertEqual(first["id"], again["id"])
        self.assertEqual(len(mealstore.meals()), 1)
        self.assertEqual(self.thought.call_count, 1)
        meals.log("two eggs", now=at(9, 6), client_id="other")
        self.assertEqual(len(mealstore.meals()), 2)

    def test_an_out_of_range_ago_is_clamped(self):
        now = at(15)
        self.assertEqual(meals.log("pasta", now=now, ago_min=-10)["ts"], now)
        self.assertEqual(meals.log("pasta", now=now, ago_min=99999)["ts"], now - meals.MAX_AGO_MIN * 60)
        with self.assertRaises(meals.MealError):
            meals.log("pasta", now=now, ago_min="soon")

    def test_a_nonsense_estimate_counts_as_failed(self):
        self.thought.return_value = {"kcal": "lots", "what": "x", "minutes_ago": 0, "items": []}
        self.assertIsNone(meals.log("soup", now=at(12))["kcal"])

    def test_nothing_to_log_is_refused(self):
        with self.assertRaises(meals.MealError):
            meals.log("   ")
        self.thought.assert_not_called()

    def test_minutes_ago_from_the_words_back_dates_it(self):
        self.thought.return_value = guess(minutes_ago=120)
        now = at(15)
        self.assertEqual(meals.log("I had pasta two hours ago", now=now)["ts"], now - 120 * 60)

    def test_an_explicit_ago_wins_over_the_estimate(self):
        self.thought.return_value = guess(minutes_ago=120)
        now = at(15)
        self.assertEqual(meals.log("pasta", now=now, ago_min=30)["ts"], now - 30 * 60)
        self.assertEqual(meals.log("pasta", now=now, ago_min=0)["ts"], now)

    def test_last_is_the_latest_eaten_not_the_latest_logged(self):
        meals.log("lunch", now=at(13))
        self.thought.return_value = guess(what="Breakfast", minutes_ago=300)
        meals.log("breakfast five hours ago", now=at(13, 30))
        self.assertEqual(meals.last()["what"], "Pasta with pesto")

    def test_the_day_rolls_at_four(self):
        day = dt.date(2026, 3, 10)
        nxt = day + dt.timedelta(days=1)
        meals.log("lunch", now=at(13, day=day))
        self.thought.return_value = guess(kcal=300, what="Late snack")
        meals.log("snack", now=at(2, 30, day=nxt))
        self.assertEqual(meals.today_total(at(3, 0, day=nxt)), 950)
        self.assertEqual(clock.day_start(at(3, 0, day=nxt)), at(4, day=day))
        self.assertEqual(meals.today_total(at(5, 0, day=nxt)), 0)
        self.assertEqual(clock.day_start(at(5, 0, day=nxt)), at(4, day=nxt))

    def test_unknown_calories_add_nothing_to_the_total(self):
        meals.log("lunch", now=at(13))
        self.thought.side_effect = RuntimeError("down")
        meals.log("dinner", now=at(19))
        self.assertEqual(meals.today_total(at(20)), 650)
        self.assertIn("1 without an estimate", meals.status_text(at(20)))

    def test_remove(self):
        meal = meals.log("toast", now=at(9))
        self.assertEqual(meals.remove(str(meal["id"]))["what"], "Pasta with pesto")
        self.assertIsNone(meals.last())
        with self.assertRaises(meals.MealError):
            meals.remove(meal["id"])
        with self.assertRaises(meals.MealError):
            meals.remove("lunch")

    def test_since_text(self):
        self.assertEqual(clock.since_text(5 * 3600 + 20 * 60 + 59), "5h 20m")
        self.assertEqual(clock.since_text(40 * 60), "40m")
        self.assertEqual(clock.since_text(26 * 3600), "1d 2h")

    def test_tools(self):
        with mock.patch.object(meals.time, "time", return_value=at(13)):
            said = toolcall.run("meal_log", {"text": "pasta with pesto"})
            self.assertEqual(said, "Logged Pasta with pesto, about 650 kcal. Today 650 kcal so far.")
            self.thought.side_effect = RuntimeError("down")
            said = toolcall.run("meal_log", {"text": "an apple", "minutes_ago": 20})
            self.assertIn("estimate failed", said)
            self.assertTrue(said.startswith("Logged An apple as a snack,"))
            status = toolcall.run("meal_status", {})
        self.assertIn("Last meal: Pasta with pesto, 0m ago", status)
        self.assertIn("650 kcal over 1 meal and 1 snack", status)
        ids = [m["id"] for m in meals.recent()]
        self.assertIn(f"[{ids[0]}]", status)
        self.assertTrue(toolcall.run("meal_remove", {"id": ids[0]}).startswith("Removed Pasta with pesto"))
        self.assertTrue(toolcall.run("meal_remove", {"id": 999}).startswith("not done"))
        self.assertEqual(tools.refreshes("meal_log"), "meals")
        self.assertEqual(tools.refreshes("meal_remove"), "meals")
        self.assertEqual(tools.refreshes("meal_status"), "")
        self.assertEqual(tools.part_of("diablo__meal_log"), "meals")

    def test_logging_and_reading_are_allowed_while_locked_but_removing_is_not(self):
        for name in ("meal_log", "meal_status", "meal_kind"):
            self.assertTrue(lockguard.allowed(name))
        self.assertFalse(lockguard.allowed("meal_remove"))

    def test_act(self):
        self.assertEqual(modules.act("meals", "log", {"text": "pasta"}), "Pasta with pesto, about 650 kcal.")
        meal = meals.last()
        self.assertEqual(meal["source"], "app")
        self.assertEqual(modules.act("meals", "remove", {"id": meal["id"]}), "Removed Pasta with pesto.")
        with self.assertRaises(modules.ActFailed):
            modules.act("meals", "log", {"text": ""})
        with self.assertRaises(ValueError):
            modules.act("meals", "explode", {})

    def test_panel(self):
        blocks = meals.panel({})
        self.assertEqual([b["kind"] for b in blocks], ["meals", "stats", "list", "actions"])
        self.assertEqual(blocks[1]["items"][0]["value"], meals.S["none"])
        self.assertEqual(blocks[2]["items"], [])
        self.assertEqual(blocks[0]["meals"], [])
        meals.log("pasta")
        blocks = meals.panel({})
        self.assertEqual(blocks[1]["items"][1]["value"], "650")
        row = blocks[2]["items"][0]
        self.assertEqual((row["title"], row["detail"]), ("Pasta with pesto", "650 kcal"))
        self.assertEqual(row["actions"][0]["act"]["action"], "remove")
        self.thought.return_value = rich()
        meals.log("pasta")
        blocks = meals.panel({})
        self.assertEqual(blocks[1]["items"][2], {"label": "Protein", "value": "20", "unit": "g", "icon": "insights"})
        self.assertEqual(blocks[2]["items"][0]["detail"], "650 kcal, protein 20 g, carbs 91 g, fat 19 g")
        room = blocks[0]
        self.assertEqual(room["today"]["with_nutrients"], 1)
        self.assertEqual(room["today"]["without_nutrients"], 1)
        self.assertEqual(room["meals"][0]["nutrients"]["protein_g"], 20)
        self.assertEqual([k["key"] for k in room["keys"]], list(entries.KEYS))
        self.assertEqual(room["meals"][0]["day"], clock.day_start(room["meals"][0]["ts"]))

    def test_nutrients_are_kept_per_meal_and_summed_per_day(self):
        self.thought.return_value = rich()
        meal = meals.log("pasta with pesto", now=at(13))
        self.assertTrue(meal["estimated"])
        self.assertEqual(meal["nutrients"], {"protein_g": 20, "carbs_g": 91, "fat_g": 19, "saturated_fat_g": 2,
                                             "fibre_g": 4, "sugar_g": 6, "salt_g": 1.0, "iron_mg": 2.5})
        self.assertEqual(meal["items"][0], {"name": "Pasta", "kcal": 500, "grams": 250, "n": {
            "protein_g": 18.0, "carbs_g": 90.0, "fat_g": 4.0, "saturated_fat_g": 1.0, "fibre_g": 2.0,
            "sugar_g": 3.0, "salt_g": 0.5, "iron_mg": 2.5}})
        meals.log("pasta with pesto", now=at(19))
        mealstore.add_meal(at(20), "an old toast", 120, {"what": "Toast", "items": [{"name": "Toast", "kcal": 120}],
                                                  "estimated": True}, "app")
        sums = meals.today_sums(at(21))
        self.assertEqual((sums["kcal"], sums["meals"], sums["with_nutrients"], sums["without_nutrients"]), (1420, 3, 2, 1))
        self.assertEqual(sums["nutrients"]["protein_g"], 40)
        self.assertEqual(sums["nutrients"]["salt_g"], 2.0)
        self.assertTrue(sums["estimated"])
        status = meals.status_text(at(21))
        self.assertIn("Nutrients today, estimated: protein 40 g, carbs 182 g, fat 38 g, fibre 8 g, sugar 12 g, salt 2 g; "
                      "1 entry without nutrients.", status)
        self.assertEqual(meals.logged_text(meal, at(21)),
                         "Logged Pasta with pesto, about 650 kcal (protein 20 g, carbs 91 g, fat 19 g). Today 1420 kcal so far.")

    def test_nonsense_nutrients_are_dropped(self):
        self.thought.return_value = guess(items=[{"name": "soup", "grams": -5, "kcal": 200, "protein_g": "lots",
                                                  "fat_g": -1, "carbs_g": 20, "salt_g": float("nan")}])
        meal = meals.log("soup", now=at(12))
        self.assertEqual(meal["items"], [{"name": "Soup", "kcal": 200, "n": {"carbs_g": 20.0}}])
        self.assertEqual(meal["nutrients"], {"carbs_g": 20.0})

    def test_log_items_keeps_numbers_per_gram_and_estimates_what_changed(self):
        base = meals.item(food("rice", 200, 260, 5, 56, 0.6))
        self.thought.return_value = {"items": [food("broccoli", 90, 31, 2.5, 6, 0.3)]}
        meal = meals.log_items([
            {"name": "Rice", "grams": 300, "base": base},
            {"name": "Broccoli", "grams": 90, "base": {"name": "Green beans", "grams": 80, "kcal": 25}},
            {"name": "  "},
        ], now=at(18), photo="a" * 24, what="Rice and broccoli")
        rice, broccoli = meal["items"]
        self.assertEqual((rice["grams"], rice["kcal"], rice["n"]["carbs_g"], rice["n"]["protein_g"]), (300, 390, 84.0, 7.5))
        self.assertEqual((broccoli["name"], broccoli["grams"], broccoli["kcal"]), ("Broccoli", 90, 31))
        self.assertEqual(meal["kcal"], 421)
        self.assertEqual(meal["photo"], "a" * 24)
        self.assertEqual(meal["what"], "Rice and broccoli")
        self.assertEqual(meal["text"], "Rice 300 g, Broccoli 90 g")
        system, prompt, schema, model, effort = self.thought.call_args.args
        self.assertEqual((system, prompt, schema), (meals.ITEMS_SYSTEM, "Broccoli, 90 g", meals.ITEMS_SCHEMA))
        self.assertEqual(mealstore.meal(meal["id"])["detail"]["from"], "photo")

    def test_a_failed_item_estimate_keeps_the_food(self):
        self.thought.side_effect = RuntimeError("down")
        meal = meals.log_items([{"name": "mystery stew", "grams": 400}], now=at(18))
        self.assertEqual(meal["items"], [{"name": "Mystery stew", "kcal": None, "grams": 400}])
        self.assertIsNone(meal["kcal"])
        self.assertIsNone(meal["nutrients"])
        self.assertTrue(meal["partial"])

    def test_a_meal_with_a_food_left_unknown_is_partial_and_counted(self):
        base = meals.item(food("rice", 200, 260, 5, 56, 0.6))
        self.thought.side_effect = RuntimeError("down")
        meal = meals.log_items([{"name": "Rice", "grams": 200, "base": base}, {"name": "Mystery sauce", "grams": 50}],
                               now=at(18), photo="b" * 24)
        self.assertEqual((meal["kcal"], meal["partial"]), (260, True))
        self.assertEqual(meals.today_sums(at(19))["without_kcal"], 1)
        self.assertIn("1 without an estimate", meals.status_text(at(19)))
        self.thought.side_effect = None
        self.thought.return_value = guess(kcal=330, items=[food("rice", 200, 260, 5, 56, 0.6), food("sauce", 50, 70, 1, 5, 5)])
        again = meals.reestimate(meal["id"])
        self.assertEqual((again["kcal"], again["partial"]), (330, False))
        self.assertEqual(self.thought.call_args.args[1], "Rice 200 g, Mystery sauce 50 g")

    def test_a_meal_from_kept_photo_items_names_the_photo_model(self):
        base = meals.item(food("rice", 200, 260, 5, 56, 0.6))
        meal = meals.log_items([{"name": "Rice", "grams": 100, "base": base}], now=at(12), photo="c" * 24)
        self.assertEqual(mealstore.meal(meal["id"])["detail"]["model"], meals.MODEL)
        self.thought.assert_not_called()
        typed = meals.log_items([{"name": "Rice", "grams": 100, "base": base}], now=at(12))
        self.assertNotIn("model", mealstore.meal(typed["id"])["detail"])
        with self.assertRaises(meals.MealError):
            meals.log_items([], now=at(18))

    def test_the_estimate_is_scaled_to_the_weight_he_set(self):
        self.thought.return_value = {"items": [food("bread", 50, 130, 4, 24, 1.5)]}
        meal = meals.log_items([{"name": "bread", "grams": 100}], now=at(8))
        self.assertEqual((meal["items"][0]["grams"], meal["items"][0]["kcal"]), (100, 260))

    def test_edit_and_reestimate(self):
        mealstore.add_meal(at(12), "chicken salad", 400, {"what": "Chicken salad", "items": [{"name": "Chicken salad", "kcal": 400}],
                                                   "estimated": True}, "app")
        old = meals.last()
        self.assertIsNone(old["nutrients"])
        self.thought.return_value = guess(kcal=420, what="Salad", items=[food("chicken salad", 350, 420, 35, 10, 25)])
        again = meals.reestimate(old["id"])
        self.assertEqual((again["kcal"], again["what"], again["ts"]), (420, "Chicken salad", at(12)))
        self.assertEqual(again["nutrients"]["protein_g"], 35)
        edited = meals.edit(old["id"], [{"name": "Chicken salad", "grams": 175, "base": again["items"][0]}], what="Half a salad")
        self.assertEqual((edited["kcal"], edited["what"], edited["nutrients"]["protein_g"]), (210, "Half a salad", 17.5))
        self.assertIn("edited", mealstore.meal(old["id"])["detail"])
        self.assertEqual(mealstore.meal(old["id"])["text"], "Chicken salad 175 g")
        with self.assertRaises(meals.MealError):
            meals.edit(old["id"], [])
        with self.assertRaises(meals.MealError):
            meals.edit(999, [{"name": "x", "grams": 1}])
        self.thought.side_effect = RuntimeError("down")
        with self.assertRaises(meals.MealError):
            meals.reestimate(old["id"])

    def test_act_edit_and_log_items(self):
        self.thought.return_value = {"items": [food("apple", 180, 95, 0.5, 25, 0.3)]}
        said = modules.act("meals", "log", {"items": [{"name": "apple", "grams": 180}], "client_id": "x1"})
        self.assertEqual(said, "Apple, about 95 kcal.")
        modules.act("meals", "log", {"items": [{"name": "apple", "grams": 180}], "client_id": "x1"})
        self.assertEqual(len(mealstore.meals()), 1)
        meal = meals.recent()[0]
        said = modules.act("meals", "edit", {"id": meal["id"], "items": [{"name": "Apple", "grams": 90, "base": meal["items"][0]}]})
        self.assertEqual(said, "Apple, about 48 kcal.")
        with self.assertRaises(modules.ActFailed):
            modules.act("meals", "edit", {"id": meal["id"], "items": []})

    def test_recognise_a_photo(self):
        os_env = mock.patch.dict("os.environ", {"DIABLO_HUB_FILES": str(Path(self.tmp.name) / "files")})
        os_env.start()
        self.addCleanup(os_env.stop)
        record = files.save(TINY_JPEG, "plate.jpg", "image/jpeg")
        seen = {"food": True, "what": "eggs on toast", "seen": "Two fried eggs on toast",
                "items": [food("2 fried eggs", 100, 180, 13, 1, 14, confidence="high"),
                          food("toast", 40, 105, 3.5, 19, 1.3, confidence="medium"), {"name": ""}]}
        looked = []
        draft = meals.recognise(record["id"], vision=lambda shots, note: looked.append((shots, note)) or seen)
        self.assertEqual(looked, [([TINY_JPEG], "")])
        self.assertEqual(draft["what"], "Eggs on toast")
        self.assertEqual([i["name"] for i in draft["items"]], ["2 fried eggs", "Toast"])
        self.assertEqual((draft["kcal"], draft["nutrients"]["protein_g"], draft["photo"], draft["photos"]), (285, 16.5, record["id"], [record["id"]]))
        self.assertEqual(draft["items"][1]["confidence"], "medium")
        self.assertEqual(len(mealstore.meals()), 0)
        with self.assertRaises(meals.MealError):
            meals.recognise(record["id"], vision=lambda shots, note: {"food": False, "items": []})
        with self.assertRaises(meals.MealError):
            meals.recognise("0" * 24, vision=lambda shots, note: seen)
        text = files.save(b"hello", "note.txt", "text/plain")
        with self.assertRaises(meals.MealError):
            meals.recognise(text["id"], vision=lambda shots, note: seen)

    def stored(self, count):
        os_env = mock.patch.dict("os.environ", {"DIABLO_HUB_FILES": str(Path(self.tmp.name) / "files")})
        os_env.start()
        self.addCleanup(os_env.stop)
        return [files.save(TINY_JPEG, f"plate{n}.jpg", "image/jpeg")["id"] for n in range(count)]

    def test_several_photos_are_looked_at_together_as_one_meal(self):
        ids = self.stored(2)
        seen = {"food": True, "what": "Soup and bread", "seen": "A bowl of soup, then bread",
                "items": [food("tomato soup", 300, 150, 4, 20, 6), food("bread roll", 60, 160, 5, 30, 2)]}
        looked = []
        draft = meals.recognise(ids + [ids[0], " "], note="the roll was buttered",
                                vision=lambda shots, note: looked.append((len(shots), note)) or seen)
        self.assertEqual(looked, [(2, "the roll was buttered")])
        self.assertEqual((draft["photo"], draft["photos"], draft["kcal"]), (ids[0], ids, 310))
        self.assertEqual(len(mealstore.meals()), 0)

    def test_the_question_names_every_photo_and_his_note(self):
        self.assertEqual(meals.question(1), "What is on this plate, and how much?")
        asked = meals.question(3, "two portions")
        self.assertIn("These 3 photos are one meal", asked)
        self.assertTrue(asked.endswith("His note: two portions"))
        self.assertIn("counts once", meals.PHOTO_SYSTEM)
        with mock.patch.object(meals.seeing, "ask", return_value='{"food": true, "items": []}') as asked_model:
            meals.look([TINY_JPEG, TINY_JPEG], "a note")
        self.assertEqual(asked_model.call_args.args[2], [TINY_JPEG, TINY_JPEG])
        self.assertIn("His note: a note", asked_model.call_args.args[1])

    def test_photo_limits(self):
        ids = self.stored(7)
        seen = {"food": True, "items": [food("rice", 200, 260, 5, 56, 0.6)]}
        with self.assertRaises(meals.TooMany):
            meals.recognise(ids, vision=lambda shots, note: seen)
        self.assertEqual(len(meals.recognise(ids[:6], vision=lambda shots, note: seen)["photos"]), 6)
        meals.settings.set_setting("meals.photo_max", "2")
        self.assertEqual(meals.photo_rules(), {"on": True, "most": 2})
        with self.assertRaises(meals.TooMany):
            meals.recognise(ids[:3], vision=lambda shots, note: seen)
        for raw, most in (("0", 1), ("99", meals.PHOTO_MOST_CAP), ("lots", meals.PHOTO_MOST)):
            meals.settings.set_setting("meals.photo_max", raw)
            self.assertEqual(meals.photo_most(), most)
        with mock.patch.object(meals, "PHOTOS_TOTAL_BYTES", len(TINY_JPEG)), self.assertRaises(meals.TooMany):
            meals.recognise(ids[:2], vision=lambda shots, note: seen)
        with self.assertRaises(meals.MealError):
            meals.recognise([], vision=lambda shots, note: seen)
        meals.settings.set_setting("meals.photos", "off")
        self.assertFalse(meals.photo_rules()["on"])
        with self.assertRaises(meals.PhotosOff):
            meals.recognise(ids[:1], vision=lambda shots, note: seen)

    def test_a_meal_keeps_all_its_photos(self):
        base = meals.item(food("rice", 200, 260, 5, 56, 0.6))
        meal = meals.log_items([{"name": "Rice", "grams": 200, "base": base}], now=at(12), photos=["a" * 24, "b" * 24, "a" * 24])
        self.assertEqual((meal["photo"], meal["photos"]), ("a" * 24, ["a" * 24, "b" * 24]))
        self.assertEqual(mealstore.meal(meal["id"])["detail"]["from"], "photo")
        old = meals.log_items([{"name": "Rice", "grams": 100, "base": base}], now=at(13), photo="c" * 24)
        self.assertEqual((old["photo"], old["photos"]), ("c" * 24, ["c" * 24]))
        modules.act("meals", "log", {"items": [{"name": "Rice", "grams": 50, "base": base}], "photo": "d" * 24,
                                     "photos": ["d" * 24, "e" * 24], "client_id": "two"})
        self.assertEqual(meals.recent()[0]["photos"], ["d" * 24, "e" * 24])
        typed = meals.log_items([{"name": "Rice", "grams": 100, "base": base}], now=at(14))
        self.assertEqual((typed["photo"], typed["photos"]), (None, []))

    def test_a_small_photo_is_sent_as_it_is(self):
        self.assertIs(meals.shrink(TINY_JPEG), TINY_JPEG)
        with self.assertRaises(meals.MealError):
            meals.shrink(b"not an image" * 200000)

    def test_parse_takes_the_json_out_of_the_answer(self):
        self.assertEqual(meals.parse('Here: {"food": true, "items": []} done'), {"food": True, "items": []})
        for bad in ("no json", "{broken", "[1, 2]"):
            with self.assertRaises(meals.MealError):
                meals.parse(bad)


class MealApiCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        for name, value in (("allowed", True), ("is_standby", False)):
            gate = mock.patch.object(duty, name, return_value=value)
            gate.start()
            self.addCleanup(gate.stop)
        asked = mock.patch.object(think, "ask", return_value=guess(minutes_ago=0))
        self.thought = asked.start()
        self.addCleanup(asked.stop)
        self.client = TestClient(server.app)

    def test_state_with_nothing_logged(self):
        body = self.client.get("/v1/meals", headers=HEADERS).json()
        self.assertIsNone(body["last"])
        self.assertEqual(body["today_kcal"], 0)
        self.assertAlmostEqual(body["now"], time.time(), delta=5)

    def test_log_then_read(self):
        out = self.client.post("/v1/meals", headers=HEADERS, json={"text": "pasta with pesto", "minutes_ago": 10})
        self.assertEqual(out.status_code, 200)
        body = out.json()
        self.assertEqual((body["meal"]["what"], body["meal"]["kcal"], body["meal"]["source"]), ("Pasta with pesto", 650, "desktop"))
        self.assertAlmostEqual(body["meal"]["ts"], time.time() - 600, delta=5)
        state = self.client.get("/v1/meals", headers=HEADERS).json()
        self.assertEqual(state["last"]["what"], "Pasta with pesto")
        self.assertEqual(set(state["last"]), {"id", "ts", "what", "kcal"})

    def test_a_failed_estimate_is_still_a_200(self):
        self.thought.side_effect = RuntimeError("down")
        body = self.client.post("/v1/meals", headers=HEADERS, json={"text": "noodles"}).json()
        self.assertIsNone(body["meal"]["kcal"])
        self.assertEqual(body["meal"]["what"], "Noodles")

    def test_empty_text_and_no_token(self):
        self.assertEqual(self.client.post("/v1/meals", headers=HEADERS, json={"text": " "}).status_code, 400)
        self.assertEqual(self.client.get("/v1/meals").status_code, 403)
        self.assertEqual(self.client.post("/v1/meals", json={"text": "x"}).status_code, 403)

    def test_state_carries_the_day_sums(self):
        self.thought.return_value = rich()
        self.client.post("/v1/meals", headers=HEADERS, json={"text": "pasta"})
        state = self.client.get("/v1/meals", headers=HEADERS).json()
        self.assertEqual(state["today"]["nutrients"]["protein_g"], 20)
        self.assertEqual(set(state["last"]), {"id", "ts", "what", "kcal"})

    def test_log_confirmed_items(self):
        self.thought.return_value = {"items": [food("banana", 120, 105, 1.3, 27, 0.4)]}
        out = self.client.post("/v1/meals", headers=HEADERS, json={"items": [{"name": "banana", "grams": 120}], "source": "app"})
        self.assertEqual(out.status_code, 200)
        body = out.json()
        self.assertEqual((body["meal"]["what"], body["meal"]["kcal"], body["today"]["kcal"]), ("Banana", 105, 105))
        self.assertEqual(self.client.post("/v1/meals", headers=HEADERS, json={"items": [{"name": " "}]}).status_code, 400)

    def test_photo_endpoint(self):
        draft = {"what": "Eggs", "items": [], "kcal": 180}
        with mock.patch.object(meals, "recognise", return_value=draft) as seen:
            out = self.client.post("/v1/meals/photo", headers=HEADERS, json={"file": "abc"})
        self.assertEqual(out.json(), {"draft": draft})
        seen.assert_called_once_with("abc", note=None)
        with mock.patch.object(meals, "recognise", side_effect=meals.MealError("I see no food in that photo")):
            out = self.client.post("/v1/meals/photo", headers=HEADERS, json={"file": "abc"})
        self.assertEqual((out.status_code, out.json()["detail"]), (422, "I see no food in that photo"))
        self.assertEqual(self.client.post("/v1/meals/photo", json={"file": "abc"}).status_code, 403)

    def test_photo_endpoint_takes_several_photos_and_a_note(self):
        draft = {"what": "Soup and bread", "items": [], "kcal": 310}
        with mock.patch.object(meals, "recognise", return_value=draft) as seen:
            out = self.client.post("/v1/meals/photo", headers=HEADERS, json={"files": ["a", "b"], "note": "one bowl"})
        self.assertEqual(out.json(), {"draft": draft})
        seen.assert_called_once_with(["a", "b"], note="one bowl")
        for error, status in ((meals.TooMany("at most 6 photos for one meal"), 413), (meals.PhotosOff("meal photos are switched off"), 403)):
            with mock.patch.object(meals, "recognise", side_effect=error):
                out = self.client.post("/v1/meals/photo", headers=HEADERS, json={"files": ["a"]})
            self.assertEqual((out.status_code, out.json()["detail"]), (status, str(error)))

    def test_photo_endpoint_end_to_end_old_and_new_requests(self):
        os_env = mock.patch.dict("os.environ", {"DIABLO_HUB_FILES": str(Path(self.tmp.name) / "files")})
        os_env.start()
        self.addCleanup(os_env.stop)
        ids = [files.save(TINY_JPEG, f"plate{n}.jpg", "image/jpeg")["id"] for n in range(7)]
        seen = {"food": True, "what": "Rice", "items": [food("rice", 200, 260, 5, 56, 0.6)]}
        looked = []
        with mock.patch.object(meals, "look", side_effect=lambda shots, note: looked.append(len(shots)) or seen):
            old = self.client.post("/v1/meals/photo", headers=HEADERS, json={"file": ids[0]})
            new = self.client.post("/v1/meals/photo", headers=HEADERS, json={"files": ids[:3], "note": "x"})
            over = self.client.post("/v1/meals/photo", headers=HEADERS, json={"files": ids})
            empty = self.client.post("/v1/meals/photo", headers=HEADERS, json={})
        self.assertEqual((old.status_code, old.json()["draft"]["photos"]), (200, ids[:1]))
        self.assertEqual((new.status_code, new.json()["draft"]["photos"]), (200, ids[:3]))
        self.assertEqual((over.status_code, over.json()["detail"]), (413, "at most 6 photos for one meal"))
        self.assertEqual(empty.status_code, 422)
        self.assertEqual(looked, [1, 3])
        logged = self.client.post("/v1/meals", headers=HEADERS, json={"items": new.json()["draft"]["items"], "photo": ids[0], "photos": ids[:3]})
        self.assertEqual(logged.json()["meal"]["photos"], ids[:3])
        rules = self.client.get("/v1/meals/days", headers=HEADERS, params={"since": "2026-03-01", "until": "2026-03-02"}).json()["photos"]
        self.assertEqual(rules, {"on": True, "most": 6})

    def test_act_log(self):
        out = self.client.post("/v1/act", headers=HEADERS, json={"module": "meals", "action": "log", "args": {"text": "pasta"}})
        self.assertEqual(out.status_code, 200)
        self.assertEqual(out.json()["message"], "Pasta with pesto, about 650 kcal.")


if __name__ == "__main__":
    unittest.main()

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db, settings, think
from hub.parts.desktop import checkins
from hub.parts.meals import creatine, creatinefill
from hub.parts.mail import mailbox
from hub.parts.meals import entries, meals
from hub.parts.meals import store as mealstore

DAY = dt.date(2026, 3, 10)


def at(hour, minute=0, day=DAY):
    return dt.datetime.combine(day, dt.time(hour, minute)).timestamp()


def guess(kcal=60, what="Creatine", creatine_ml=0, items=None):
    return {"kcal": kcal, "what": what, "minutes_ago": 0, "kind": None, "creatine_ml": creatine_ml,
            "items": items if items is not None else [{"name": "creatine powder", "kcal": 0}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        settings.set_setting(creatine.DENSITY_KEY, "")
        patched = mock.patch.object(think, "ask", return_value=guess())
        self.thought = patched.start()
        self.addCleanup(patched.stop)

    def log(self, text, hour, **more):
        return meals.log(text, now=at(hour), **more)


class ParseCase(unittest.TestCase):
    def test_the_amount_next_to_creatine_is_the_dose(self):
        self.assertEqual(creatine.parse("creatine 6.5 ml"), [6.5])
        self.assertEqual(creatine.parse("Creatine, 6,5ml"), [6.5])
        self.assertEqual(creatine.parse("a 5 ml scoop of creatine"), [5.0])

    def test_scoops_count_one_dose_each(self):
        self.assertEqual(creatine.parse("two 5 ml scoops of creatine"), [5.0, 5.0])
        self.assertEqual(creatine.parse("creatine, two level 5 ml scoops"), [5.0, 5.0])
        self.assertEqual(creatine.parse("creatine 2 x 6.5 ml"), [6.5, 6.5])
        self.assertEqual(creatine.parse("creatine 5 ml twice"), [5.0, 5.0])

    def test_the_volume_of_a_drink_is_no_dose(self):
        self.assertEqual(creatine.parse("latte 250 ml with creatine"), [])
        self.assertEqual(creatine.parse("creatine in 30 ml water"), [])
        self.assertEqual(creatine.parse("coffee 250 ml and creatine 5 ml"), [5.0])
        self.assertEqual(creatine.parse("matcha latte with 7 g creatine"), [])
        self.assertEqual(creatine.parse("espresso 30 ml and creatine 5 ml"), [5.0])
        self.assertEqual(creatine.parse("creatine 5 ml with 30 ml of lemon juice"), [5.0])
        self.assertEqual(creatine.parse("a shot to 30 ml, creatine 5 ml"), [5.0])

    def test_no_creatine_no_dose(self):
        self.assertEqual(creatine.parse("two 5 ml scoops of protein"), [])
        self.assertEqual(creatine.parse("creatine"), [])
        self.assertEqual(creatine.parse(None), [])


class DoseCase(Base):
    def test_a_dose_is_kept_in_ml_and_shown_as_estimated_grams(self):
        meal = self.log("creatine 6.5 ml", 8)
        self.assertEqual(creatine.meal_doses(meal["id"]), [6.5])
        found = creatine.summary("2026-03-10")
        self.assertEqual((found["ml"], found["supplement_g"], found["doses"], found["estimated"]), (6.5, 3.9, 1, True))
        self.assertEqual(found["density"], 0.6)

    def test_doses_of_a_day_add_up(self):
        self.log("creatine 6.5 ml", 8)
        self.log("creatine 6.5 ml", 18)
        found = creatine.summary("2026-03-10")
        self.assertEqual((found["ml"], found["doses"], found["supplement_g"]), (13.0, 2, 7.8))
        self.log("two 5 ml scoops of creatine", 20)
        self.assertEqual(creatine.summary("2026-03-10")["ml"], 23.0)

    def test_the_density_is_one_setting_and_changes_every_day_at_once(self):
        self.log("creatine 10 ml", 8)
        self.assertEqual(creatine.summary("2026-03-10")["supplement_g"], 6.0)
        settings.set_setting(creatine.DENSITY_KEY, "0.8")
        found = creatine.summary("2026-03-10")
        self.assertEqual((found["ml"], found["supplement_g"], found["density"]), (10.0, 8.0, 0.8))
        settings.set_setting(creatine.DENSITY_KEY, "nonsense")
        self.assertEqual(creatine.summary("2026-03-10")["density"], 0.6)

    def test_the_estimate_reads_the_ml_when_the_words_do_not(self):
        self.thought.return_value = guess(creatine_ml=6.5)
        meal = self.log("creatine, one scoop of 6.5 millilitres", 8)
        self.assertEqual(creatine.meal_doses(meal["id"]), [6.5])

    def test_a_bare_creatine_log_gets_no_dose_from_a_guess(self):
        self.thought.return_value = guess(creatine_ml=5)
        meal = self.log("creatine", 8)
        self.assertEqual(creatine.meal_doses(meal["id"]), [])

    def test_the_estimate_alone_makes_no_dose_without_the_word_creatine(self):
        self.thought.return_value = guess(creatine_ml=6.5)
        meal = self.log("a matcha latte", 8)
        self.assertEqual(creatine.meal_doses(meal["id"]), [])

    def test_the_words_win_over_the_estimate(self):
        self.thought.return_value = guess(creatine_ml=99)
        meal = self.log("creatine 5 ml", 8)
        self.assertEqual(creatine.meal_doses(meal["id"]), [5.0])

    def test_creatine_without_ml_ticks_but_adds_no_dose(self):
        meal = self.log("creatine", 8)
        self.assertEqual(creatine.meal_doses(meal["id"]), [])
        self.assertEqual(creatine.summary("2026-03-10")["ml"], 0)

    def test_a_dose_belongs_to_the_day_of_the_meal_not_the_day_of_the_log(self):
        meals.log("creatine 5 ml", now=at(2), ago_min=0)
        self.assertEqual(creatine.summary("2026-03-09")["ml"], 5.0)
        self.assertEqual(creatine.summary("2026-03-10")["ml"], 0)

    def test_removing_the_meal_takes_its_dose_away(self):
        meal = self.log("creatine 6.5 ml", 8)
        keep = self.log("creatine 5 ml", 9)
        meals.remove(meal["id"])
        self.assertEqual(creatine.summary("2026-03-10")["ml"], 5.0)
        self.assertEqual(creatine.meal_doses(keep["id"]), [5.0])

    def test_reestimating_a_meal_replaces_its_doses_and_keeps_them_when_none_is_read(self):
        meal = self.log("creatine 6.5 ml", 8)
        meals.reestimate(meal["id"])
        self.assertEqual(creatine.meal_doses(meal["id"]), [6.5])
        self.assertEqual(creatine.summary("2026-03-10")["doses"], 1)

    def test_the_tool_answer_says_the_dose_and_the_day_so_far(self):
        with mock.patch.object(meals.time, "time", return_value=at(8)):
            first = meals.call("meal_log", {"text": "creatine 6.5 ml"})
            second = meals.call("meal_log", {"text": "creatine 6.5 ml", "minutes_ago": 0})
        self.assertIn("Creatine 6.5 ml, about 3.9 g", first)
        self.assertIn("13 ml in 2 doses, about 7.8 g", second)

    def test_the_tool_answer_asks_for_the_ml_when_there_is_none(self):
        with mock.patch.object(meals.time, "time", return_value=at(8)):
            said = meals.call("meal_log", {"text": "creatine"})
        self.assertIn("ask him how many ml", said)

    def test_the_description_tells_the_voices_to_log_ml_and_ask(self):
        tool = next(t for t in meals.TOOLS if t["name"] == "meal_log")
        self.assertIn("creatine 6.5 ml", tool["description"])
        self.assertIn("ask him", tool["description"])


class StatusCase(Base):
    def food(self, kcal, name, grams, creatine_g):
        return {"name": name, "grams": grams, "kcal": kcal, "protein_g": 30, "carbs_g": 0, "fat_g": 10,
                "creatine_g": creatine_g}

    def test_status_shows_the_powder_the_food_and_the_total_as_estimates(self):
        self.thought.return_value = guess(kcal=500, what="Steak", items=[self.food(500, "steak", 200, 0.7)])
        self.log("200 g steak", 12)
        self.thought.return_value = guess()
        self.log("creatine 6.5 ml", 8)
        self.log("creatine 6.5 ml", 18)
        text = meals.status_text(at(20))
        self.assertIn("Creatine: taken today. Powder 13 ml in 2 doses, about 7.8 g (estimate at 0.6 g/ml); food about 0.7 g; "
                      "total about 8.5 g.", text)

    def test_status_when_nothing_is_taken_yet_and_food_has_some(self):
        self.thought.return_value = guess(kcal=500, what="Steak", items=[self.food(500, "steak", 200, 0.7)])
        self.log("200 g steak", 12)
        self.assertIn("Creatine: not taken yet today. Food so far about 0.7 g.", meals.status_text(at(13)))

    def test_a_tick_without_ml_is_said_so(self):
        self.log("creatine", 8)
        self.assertIn("Creatine: taken today. Amount not logged.", meals.status_text(at(9)))

    def test_creatine_is_a_nutrient_on_each_entry_and_a_daily_total_without_a_target(self):
        self.thought.return_value = guess(kcal=500, what="Steak and chicken", items=[
            self.food(300, "steak", 100, 0.3), self.food(200, "chicken", 100, 0.23)])
        meal = self.log("steak and chicken", 12)
        self.assertEqual(meal["items"][0]["n"]["creatine_g"], 0.3)
        self.assertEqual(meal["items"][1]["n"]["creatine_g"], 0.23)
        self.assertEqual(meal["nutrients"]["creatine_g"], 0.53)
        self.assertEqual(meals.today_sums(at(13))["nutrients"]["creatine_g"], 0.53)
        self.assertNotIn("creatine_g", meals.targets())

    def test_the_room_and_the_day_detail_carry_the_creatine(self):
        self.log("creatine 6.5 ml", 8)
        now = at(20)
        self.assertEqual(meals.room(now)["creatine"]["supplement_g"], 3.9)
        out = meals.days("2026-03-10", "2026-03-10", detail="2026-03-10", now=now)
        self.assertEqual(out["detail"]["creatine"]["ml"], 6.5)
        self.assertEqual(out["detail"]["creatine"]["total_g"], 3.9)

    def test_an_entry_with_only_creatine_is_still_without_nutrients(self):
        row = {"kcal": 100, "kind": "meal", "partial": False, "nutrients": {"creatine_g": 0.4}}
        sums = entries.day_sums([row])
        self.assertEqual((sums["with_nutrients"], sums["without_nutrients"]), (0, 1))
        self.assertEqual(sums["nutrients"], {"creatine_g": 0.4})


class FillCase(Base):
    def tick_log(self, *entries):
        path = Path(self.tmp.name) / "creatine.jsonl"
        path.write_text("\n".join(json.dumps(e) for e in entries) + "\n")
        patched = mock.patch.object(checkins, "CREATINE_LOG", path)
        patched.start()
        self.addCleanup(patched.stop)

    def yes(self, day, answer="yes", hour=9):
        d = dt.date.fromisoformat(day)
        return {"day": day, "at": at(hour, day=d), "answer": answer}

    def test_every_creatine_day_is_filled_the_newest_three_with_one_scoop(self):
        self.tick_log(*(self.yes(f"2026-03-{d:02d}") for d in (1, 2, 4, 5, 6)), self.yes("2026-03-03", "no"),
                      self.yes("2026-03-07"), self.yes("2026-03-07", "withdrawn", hour=10))
        meals.log("creatine", now=at(9, day=dt.date(2026, 3, 8)))
        meals.log("creatine", now=at(9, day=dt.date(2026, 3, 10)))
        dry = creatinefill.doses("2026-03-09", 3, (6.5,), (5, 5))
        self.assertEqual((dry["filled"], dry["applied"]), (6, False))
        self.assertEqual(creatine.summary("2026-03-01")["ml"], 0)
        done = creatinefill.doses("2026-03-09", 3, (6.5,), (5, 5), apply=True)
        self.assertEqual(done["recent"], ["2026-03-05", "2026-03-06", "2026-03-08"])
        self.assertEqual(done["earlier"], ["2026-03-01", "2026-03-02", "2026-03-04"])
        self.assertEqual(creatine.summary("2026-03-08")["ml"], 6.5)
        self.assertEqual(creatine.summary("2026-03-01")["ml"], 10.0)
        self.assertEqual(creatine.summary("2026-03-01")["doses"], 2)
        self.assertEqual(creatine.summary("2026-03-01")["supplement_g"], 6.0)
        self.assertEqual(creatine.summary("2026-03-01")["backfilled"], 2)
        for day in ("2026-03-03", "2026-03-07", "2026-03-09", "2026-03-10"):
            self.assertEqual(creatine.summary(day)["ml"], 0, day)

    def test_fewer_creatine_days_than_the_recent_count_all_get_the_recent_dose(self):
        self.tick_log(self.yes("2026-03-01"), self.yes("2026-03-02"))
        done = creatinefill.doses("2026-03-09", 5, (6.5,), (5, 5), apply=True)
        self.assertEqual((done["recent"], done["earlier"]), (["2026-03-01", "2026-03-02"], []))

    def test_a_failed_batch_is_counted_as_missed_and_the_run_goes_on(self):
        mealstore.add_meal(at(12), "steak", 400, {"items": [{"name": "Steak", "grams": 200}]}, "diablo")
        self.thought.side_effect = RuntimeError("claude failed")
        done = creatinefill.food(apply=True)
        self.assertEqual((done["read"], done["missed"]), (0, 1))

    def test_a_second_run_changes_nothing(self):
        self.tick_log(self.yes("2026-03-01"), self.yes("2026-03-02"))
        creatinefill.doses("2026-03-09", 1, (6.5,), (5, 5), apply=True)
        again = creatinefill.doses("2026-03-09", 1, (6.5,), (5, 5), apply=True)
        self.assertEqual((again["filled"], again["had"]), (0, ["2026-03-01", "2026-03-02"]))
        self.assertEqual(len(mealstore.creatine_doses()), 3)

    def test_other_meal_data_stays_as_it_was(self):
        self.tick_log(self.yes("2026-03-01"))
        meal = meals.log("creatine", now=at(9, day=dt.date(2026, 3, 1)))
        before = mealstore.meal(meal["id"])
        creatinefill.doses("2026-03-09", 1, (6.5,), (5, 5), apply=True)
        self.assertEqual(mealstore.meal(meal["id"]), before)

    def test_food_creatine_is_read_for_old_entries_and_never_twice(self):
        old = mealstore.add_meal(at(12), "steak 200 g with rice", 700, {
            "what": "Steak with rice", "estimated": True,
            "items": [{"name": "Steak", "grams": 200, "kcal": 400, "n": {"protein_g": 50}},
                      {"name": "Rice", "grams": 150, "kcal": 300}],
            "nutrients": {"protein_g": 50}}, "diablo")
        bare = mealstore.add_meal(at(13), "a bowl of chicken soup", None, {}, "diablo")

        def answer(system, prompt, schema, model, effort, timeout=0):
            self.assertIn("creatine_g is the creatine", system)
            return {"entries": [{"id": old, "creatine_g": [0.6, 0]}, {"id": bare, "creatine_g": [0.1]}]}

        self.thought.side_effect = answer
        self.assertEqual(creatinefill.food()["entries"], 2)
        self.assertEqual(self.thought.call_count, 0)
        done = creatinefill.food(apply=True)
        self.assertEqual((done["read"], done["missed"], done["grams"]), (2, 0, 0.7))
        steak = meals.shape(mealstore.meal(old))
        self.assertEqual(steak["items"][0]["n"], {"protein_g": 50, "creatine_g": 0.6})
        self.assertEqual(steak["nutrients"], {"protein_g": 50, "creatine_g": 0.6})
        self.assertEqual((steak["kcal"], steak["what"]), (700, "Steak with rice"))
        self.assertEqual(meals.shape(mealstore.meal(bare))["nutrients"], {"creatine_g": 0.1})
        self.assertEqual(creatinefill.food(apply=True)["entries"], 0)

    def test_an_answer_that_does_not_match_the_foods_is_left_for_a_later_run(self):
        old = mealstore.add_meal(at(12), "steak and rice", 700, {"items": [{"name": "Steak", "grams": 200}, {"name": "Rice"}]}, "diablo")
        self.thought.return_value = {"entries": [{"id": old, "creatine_g": [0.6]}]}
        done = creatinefill.food(apply=True)
        self.assertEqual((done["read"], done["missed"]), (0, 1))
        self.assertNotIn("nutrients", mealstore.meal(old)["detail"])


if __name__ == "__main__":
    unittest.main()

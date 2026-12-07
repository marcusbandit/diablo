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

from hub import db, devices, lockguard, mailbox, modules, server, standby
from hub.modules import meals

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


def at(hour, minute=0, day=dt.date(2026, 3, 10)):
    return dt.datetime.combine(day, dt.time(hour, minute)).timestamp()


def guess(kcal=650, what="Pasta with pesto", minutes_ago=0, items=None):
    return {"kcal": kcal, "what": what, "minutes_ago": minutes_ago,
            "items": items if items is not None else [{"name": "pasta", "kcal": 500}, {"name": "pesto", "kcal": 150}]}


class MealCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.think = mock.patch.object(mailbox, "think", return_value=guess())
        self.thought = self.think.start()
        self.addCleanup(self.think.stop)

    def test_log_keeps_the_text_and_the_estimate(self):
        now = at(13)
        meal = meals.log("  pasta   with pesto ", source="desktop", now=now)
        self.assertEqual((meal["what"], meal["kcal"], meal["ts"], meal["source"]), ("Pasta with pesto", 650, now, "desktop"))
        self.assertEqual(meal["text"], "pasta with pesto")
        self.assertEqual([i["name"] for i in meal["items"]], ["Pasta", "Pesto"])
        system, prompt, schema, model, effort = self.thought.call_args.args
        self.assertEqual((prompt, model, effort), ("pasta with pesto", "claude-opus-5-5", "medium"))
        self.assertEqual(self.thought.call_args.kwargs["timeout"], meals.ESTIMATE_TIMEOUT)
        self.assertEqual(set(schema["required"]), {"kcal", "items", "minutes_ago", "what"})

    def test_a_failed_estimate_keeps_the_meal(self):
        for failure in (RuntimeError("claude failed"), subprocess.TimeoutExpired("claude", 60), OSError("no claude")):
            self.thought.side_effect = failure
            meal = meals.log("a big bowl of ramen", now=at(19))
            self.assertIsNone(meal["kcal"])
            self.assertEqual(meal["what"], "A big bowl of ramen")
            self.assertEqual(db.meal(meal["id"])["text"], "a big bowl of ramen")
        self.assertEqual(len(db.meals()), 3)

    def test_any_estimate_error_keeps_the_meal(self):
        self.thought.side_effect = AttributeError("'list' object has no attribute 'get'")
        meal = meals.log("toast", now=at(9))
        self.assertIsNone(meal["kcal"])
        self.assertEqual(len(db.meals()), 1)

    def test_a_retry_with_the_same_client_id_logs_once(self):
        first = meals.log("two eggs", now=at(9), client_id="abc")
        again = meals.log("two eggs", now=at(9, 5), client_id="abc")
        self.assertEqual(first["id"], again["id"])
        self.assertEqual(len(db.meals()), 1)
        self.assertEqual(self.thought.call_count, 1)
        meals.log("two eggs", now=at(9, 6), client_id="other")
        self.assertEqual(len(db.meals()), 2)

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
        self.assertEqual(meals.day_start(at(3, 0, day=nxt)), at(4, day=day))
        self.assertEqual(meals.today_total(at(5, 0, day=nxt)), 0)
        self.assertEqual(meals.day_start(at(5, 0, day=nxt)), at(4, day=nxt))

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
        self.assertEqual(meals.since_text(5 * 3600 + 20 * 60 + 59), "5h 20m")
        self.assertEqual(meals.since_text(40 * 60), "40m")
        self.assertEqual(meals.since_text(26 * 3600), "1d 2h")

    def test_tools(self):
        with mock.patch.object(meals.time, "time", return_value=at(13)):
            said = modules.call("meal_log", {"text": "pasta with pesto"})
            self.assertEqual(said, "Logged Pasta with pesto, about 650 kcal. Today 650 kcal so far.")
            self.thought.side_effect = RuntimeError("down")
            said = modules.call("meal_log", {"text": "an apple", "minutes_ago": 20})
            self.assertIn("estimate failed", said)
            status = modules.call("meal_status", {})
        self.assertIn("Last meal: Pasta with pesto, 0m ago", status)
        self.assertIn("650 kcal over 2 meals", status)
        ids = [m["id"] for m in meals.recent()]
        self.assertIn(f"[{ids[0]}]", status)
        self.assertTrue(modules.call("meal_remove", {"id": ids[0]}).startswith("Removed Pasta with pesto"))
        self.assertTrue(modules.call("meal_remove", {"id": 999}).startswith("not done"))
        self.assertEqual(modules.writer("meal_log"), "meals")
        self.assertEqual(modules.writer("meal_remove"), "meals")
        self.assertIsNone(modules.writer("meal_status"))
        self.assertEqual(modules.owner("diablo__meal_log"), meals)

    def test_logging_and_reading_are_allowed_while_locked_but_removing_is_not(self):
        for name in ("meal_log", "meal_status"):
            self.assertIn(name, lockguard.SAFE_HOUSE)
        self.assertNotIn("meal_remove", lockguard.SAFE_HOUSE)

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
        self.assertEqual([b["kind"] for b in blocks], ["stats", "list", "actions"])
        self.assertEqual(blocks[0]["items"][0]["value"], meals.S["none"])
        self.assertEqual(blocks[1]["items"], [])
        meals.log("pasta")
        blocks = meals.panel({})
        self.assertEqual(blocks[0]["items"][1]["value"], "650")
        row = blocks[1]["items"][0]
        self.assertEqual((row["title"], row["detail"]), ("Pasta with pesto", "650 kcal"))
        self.assertEqual(row["actions"][0]["act"]["action"], "remove")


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
            gate = mock.patch.object(standby, name, return_value=value)
            gate.start()
            self.addCleanup(gate.stop)
        think = mock.patch.object(mailbox, "think", return_value=guess(minutes_ago=0))
        self.thought = think.start()
        self.addCleanup(think.stop)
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

    def test_act_log(self):
        out = self.client.post("/v1/act", headers=HEADERS, json={"module": "meals", "action": "log", "args": {"text": "pasta"}})
        self.assertEqual(out.status_code, 200)
        self.assertEqual(out.json()["message"], "Pasta with pesto, about 650 kcal.")


if __name__ == "__main__":
    unittest.main()

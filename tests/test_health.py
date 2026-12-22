import datetime as dt
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import clock, db, devices, duty, lockguard, modules, server, think, toolcall, tools
from hub.parts.mail import mailbox
from hub.parts.meals import meals
from hub.parts.health import health

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


def at(hour, minute=0, day=dt.date(2026, 3, 10)):
    return dt.datetime.combine(day, dt.time(hour, minute)).timestamp()


def report(**over):
    out = {
        "day": "2026-03-10",
        "since": at(4),
        "until": at(14, 5),
        "day_end": at(4, day=dt.date(2026, 3, 11)),
        "tz": "Europe/Example",
        "granted": ["total", "active", "steps", "exercise"],
        "total_kcal": 1850.4,
        "active_kcal": 520,
        "steps": 8400,
        "exercise_min": 35,
        "exercise": [{"type": "running", "title": "Evening run", "start": at(12), "end": at(12, 35), "minutes": 35}],
    }
    out.update(over)
    return out


class HealthCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        asked = mock.patch.object(think, "ask", return_value={"kcal": 700, "what": "Pasta", "minutes_ago": 0, "items": []})
        asked.start()
        self.addCleanup(asked.stop)

    def test_no_report_says_how_to_turn_it_on(self):
        self.assertEqual(toolcall.run("health_status", {}), health.NO_REPORT)
        self.assertIsNone(health.meals_line(at(14)))

    def test_a_report_is_cleaned_and_kept_per_day(self):
        kept = health.record(report(), device="Example phone", now=at(14, 6))
        self.assertEqual((kept["total_kcal"], kept["active_kcal"], kept["steps"]), (1850, 520, 8400))
        self.assertEqual(kept["device"], "Example phone")
        health.record(report(total_kcal=1900, until=at(14, 30)), now=at(14, 31))
        latest = health.latest()
        self.assertEqual((latest["total_kcal"], latest["received"]), (1900, at(14, 31)))

    def test_status_gives_burned_steps_exercise_and_net(self):
        meals.log("pasta", now=at(12, 30))
        health.record(report(), now=at(14, 6))
        with mock.patch("time.time", return_value=at(14, 16)):
            text = toolcall.run("health_status", {})
        self.assertIn("burned 1850 kcal in total", text)
        self.assertIn("520 kcal active", text)
        self.assertIn("8400 steps", text)
        self.assertIn("running \"Evening run\" 12:00 to 12:35 (35 min)", text)
        self.assertIn("Eaten today: 700 kcal over 1 meal.", text)
        self.assertIn("Eaten minus burned so far: -1150 kcal.", text)
        self.assertIn("(10m ago)", text)

    def test_meal_status_carries_the_burned_line(self):
        meals.log("pasta", now=at(12, 30))
        health.record(report(), now=at(14, 6))
        with mock.patch("time.time", return_value=at(14, 16)):
            text = toolcall.run("meal_status", {})
        self.assertIn("Burned today: 1850 kcal in total, 520 active (his phone, 10m ago). Eaten minus burned so far: -1150 kcal.", text)

    def test_yesterdays_report_is_not_today(self):
        health.record(report(), now=at(23))
        later = at(9, day=dt.date(2026, 3, 11))
        with mock.patch("time.time", return_value=later):
            text = toolcall.run("health_status", {})
        self.assertTrue(text.startswith("No report from his phone yet today"))
        self.assertIn("2026-03-10", text)
        self.assertIsNone(health.current(later))
        self.assertIsNone(health.meals_line(later))

    def test_missing_permissions_are_named(self):
        health.record(report(granted=["total"], active_kcal=None, steps=None, exercise=[], exercise_min=None), now=at(14, 6))
        with mock.patch("time.time", return_value=at(14, 7)):
            text = toolcall.run("health_status", {})
        self.assertIn("(active, steps, exercise not shared)", text)
        self.assertNotIn("No exercise sessions", text)

    def test_nonsense_is_refused(self):
        for bad in (report(day="today"), report(steps=-5), report(total_kcal="lots"), report(until=at(3)), "no",
                    report(exercise={}), report(granted=5), report(exercise=[{"start": "x", "end": 1}])):
            with self.assertRaises(health.ReportError):
                health.record(bad, now=at(14))
        self.assertIsNone(health.latest())

    def test_eaten_counts_the_phones_own_day(self):
        meals.log("pasta", now=at(3, 30))
        meals.log("pasta", now=at(12))
        abroad = report(since=at(2), until=at(14), day_end=at(2, day=dt.date(2026, 3, 11)), tz="UTC")
        health.record(abroad, now=at(14))
        self.assertEqual(health.eaten(health.latest(), now=at(14)), (1400, 2))
        self.assertEqual(health.eaten(now=at(14)), (700, 1))

    def test_session_times_are_the_phones(self):
        self.assertEqual(clock.time_of_day(dt.datetime(2026, 3, 10, 12, tzinfo=dt.timezone.utc).timestamp(), "UTC"), "12:00")
        self.assertEqual(clock.time_of_day(at(12), "Not/AZone"), "12:00")

    def test_health_status_is_harmless_while_locked(self):
        self.assertTrue(lockguard.allowed("health_status"))
        self.assertEqual(tools.part_of("health_status"), "health")


class HealthApi(unittest.TestCase):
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
        self.client = TestClient(server.app)

    def test_post_and_get(self):
        now = time.time()
        start = dt.datetime.combine(dt.date.fromtimestamp(now - 4 * 3600), dt.time(4)).timestamp()
        body = report(day=dt.date.fromtimestamp(start).isoformat(), since=start, until=now, day_end=start + 86400, exercise=[])
        response = self.client.post("/v1/activity", json=body, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["eaten_kcal"], 0)
        state = self.client.get("/v1/activity", headers=HEADERS).json()
        self.assertEqual(state["report"]["total_kcal"], 1850)

    def test_refuses_a_bad_report_and_a_stranger(self):
        self.assertEqual(self.client.post("/v1/activity", json=report(day="x"), headers=HEADERS).status_code, 400)
        self.assertEqual(self.client.post("/v1/activity", json=report(), headers={"X-Diablo-Token": "nope"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()

"""A part says and does what is left when the one beside it is not on this hub (parts.other)."""

import asyncio
import datetime as dt
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub.parts.practice import accent_lesson, practice
from hub.parts.phone import bedtime, wakeup
from hub.parts.telegram import bot
from hub.parts.desktop import checkins, ownwords, proactive, t3ask, waiting
from hub import db, deskbox, needs, parts
from hub.parts.t3 import watch
from hub.parts.meals import creatinefill
from hub.parts.reminders import duereminders, ledger, reminderfit
from hub.parts.mail import mailwords
from hub.parts.selftest import selftest
from hub.parts.meals import deficit, goals, mealdays, meals, mealsync
from hub.parts.workout import workout
from hub.parts.food import food
from hub.parts.health import health, healthdata
from hub.parts.fleetview import machines
from hub.modules.common import Wrong


class ApartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        db.init(str(root / "diablo.db"))
        for module in (bedtime, checkins, ledger, proactive, waiting, wakeup):
            patch = mock.patch.object(module, "STATE", root / f"{module.__name__}.json")
            patch.start()
            self.addCleanup(patch.stop)

    def without(self, *gone):
        patch = mock.patch.object(parts, "PARTS", tuple(part for part in parts.PARTS if part.id not in gone))
        patch.start()
        self.addCleanup(patch.stop)

    def test_meals_without_his_health_or_his_desk(self):
        self.without("health", "desktop")
        self.assertIn("No real meal logged yet.", meals.status_text())
        self.assertEqual(deficit.measured("weight", time.time()), [])
        self.assertIsNone(goals.every(mealdays.recent_days(time.time()))[goals.KCAL].get("kg"))
        with self.assertRaises(Wrong):
            deficit.set_measure("weight", 80)
        self.assertIsNone(mealsync.catch_up() or None)
        self.assertEqual((creatinefill.ticked_days(), creatinefill.logged_days()), (set(), set()))

    def test_health_without_meals(self):
        self.without("meals")
        self.assertEqual(health.eaten_rows(), [])
        self.assertTrue(health.status_text())
        self.assertEqual(healthdata.ingest({"records": []})["stored"], 0)
        self.assertIsNone(asyncio.run(healthdata.meals_loop()))

    def test_food_with_nothing_beside_it(self):
        self.without("meals", "health", "taste")
        line, left = food.budget()
        self.assertIn("eaten 0 kcal today", line)
        self.assertEqual(left, food.DEFAULT_TARGET - food.DEFAULT_DEFICIT)
        dish = {"title": "Soup", "desc": ""}
        self.assertEqual(food.against_taste([dish], []), [dish])

    def test_the_desk_alone(self):
        self.without("meals", "reminders", "t3", "mail", "phone")
        now = time.time()
        self.assertTrue(checkins.usual_minutes(checkins.config(), now))
        self.assertEqual(checkins.meal_today({}, checkins.config(), now)["ate"], [])
        self.assertIsNone(checkins.meal_last({}, now))
        self.assertEqual(t3ask.read_request("deskbox", "t1"), (None, "gone"))
        self.assertFalse(t3ask.respond("deskbox", "t1", "r1", {}))
        self.assertEqual(waiting.items(now), needs.items(now))
        checkins.save({"creatine": {"day": checkins.creatine_day(now)}})
        checkins.creatine_answer(1, now)
        creatine = checkins.load()["creatine"]
        self.assertEqual((creatine.get("reminded"), creatine["remind_at"] > now), (None, True))
        self.assertFalse(waiting.busy(now))
        self.assertIsNone(ownwords.view()["mail"])
        self.assertTrue(ownwords.change(bedtime={"enabled": True}, mail=True))

    def test_reminders_alone(self):
        self.without("desktop", "phone")
        self.assertFalse(duereminders.creatine("Take creatine"))
        self.assertEqual({key: duereminders.config()[key] for key in ("active_min", "night")}, {key: deskbox.MANNERS[key] for key in ("active_min", "night")})
        self.assertIsNone(asyncio.run(duereminders.ping_again(None)))
        self.assertIsNone(reminderfit.window_kind("reader", "A book"))
        self.assertEqual(reminderfit.phone_scene(time.time())["app"], "")

    def test_the_phone_alone(self):
        self.without("reminders", "desktop", "hue")
        self.assertEqual((bedtime._reminder_rows(), wakeup._reminder_rows()), ([], []))
        self.assertFalse(wakeup.lamps_on())
        self.assertEqual(wakeup.lights("off")[0], False)
        self.assertEqual(wakeup.awake_signs(time.time(), time.time() - 60), [])

    def test_the_rest_of_them(self):
        self.without("phone", "t3", "autoship", "selftest", "desktop", "reminders", "accent")
        self.assertEqual(selftest.check_t3(["deskbox"]), [])
        self.assertEqual(selftest.check_ci(), [])
        self.assertFalse(selftest.config()["tell_builds"])
        self.assertTrue(mailwords.never_surfaced("notifications@github.com", "[owner/repo] Run failed: CI - main (abc123)"))
        self.assertIn("deskbox", selftest.fix_prompt({"what": "It is down", "host": "deskbox", "key": "x"}))
        self.assertTrue(watch.instruction("waiting"))
        self.assertNotIn("T3", bot.status_text())
        self.assertIn("not planned", workout.plan({"days": 1, "schedule": True}, now=dt.datetime(2026, 12, 21, 8).timestamp()))
        self.assertIsNone(practice._listened("友達", 1, {}, {}, "right"))
        self.assertTrue(accent_lesson.BROUGHT_BACK)
        with mock.patch.object(machines, "machines_panel", return_value=[]):
            self.assertEqual(machines.panel({}), [])


if __name__ == "__main__":
    unittest.main()

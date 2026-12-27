"""Why a reminder exists, kept with it, and one occurrence of it moved while the series stays."""

import json
import sqlite3
from datetime import timedelta
from unittest import mock

from diablo_reminders import conditions, purpose, schedule, scheduler, telegram
from diablo_reminders.store import Store
from tests.test_conditions import PLANTS, Conditions
from tests.test_scheduler import ADDED, SUNDAY, SUNDAY_UTC

GOAL = {"why": "they need water", "timing": "any time today", "room_min": 300, "by": "read"}
OWN = SUNDAY_UTC.timestamp()


class Purpose(Conditions):
    def move(self, reminder_id, minutes, why="he is out", now=ADDED, **more):
        return self.store.move(reminder_id, OWN + minutes * 60, why, now=now, **more)

    def at(self, minutes):
        return SUNDAY_UTC + timedelta(minutes=minutes)


class Kept(Purpose):
    def test_it_is_kept_and_changed(self):
        number = self.add(purpose={"why": "they need water"})["id"]
        self.assertEqual(purpose.read(self.store.get(number))["by"], "asked")
        self.store.set_purpose(number, GOAL)
        self.assertEqual(purpose.read(self.store.get(number))["room_min"], 300)

    def test_other_words_ask_for_another_reading(self):
        number = self.add(purpose=GOAL)["id"]
        self.store.edit(number, text="Water the cactus.", now=ADDED)
        self.assertEqual(purpose.read(self.store.get(number)), {})

    def test_another_time_keeps_the_goal_and_asks_for_the_rest_again(self):
        number = self.add(purpose={**GOAL, "not_after": "22:00"})["id"]
        self.store.edit(number, due="23:00", now=ADDED)
        found = purpose.read(self.store.get(number))
        self.assertEqual((found["why"], found["by"], found["not_after"], found["room_min"]), (GOAL["why"], "asked", "", 0))

    def test_nonsense_is_refused(self):
        for bad in ("no json", [1], {"room_min": -5}, {"room_min": "a lot"}, {"not_after": "25:00"}, {"room_min": True}):
            with self.assertRaises(ValueError):
                purpose.clean(bad)
        with self.assertRaises(ValueError):
            self.add("Mail them", kind="task", purpose=GOAL)

    def test_half_a_gap_is_none(self):
        self.assertEqual(purpose.clean({"apart_of": "painkiller"})["apart_of"], "")
        self.assertEqual(purpose.clean({"apart_min": 60})["apart_min"], 0)

    def test_an_old_store_gets_the_place_for_it(self):
        number = self.add(recurrence="daily")["id"]
        self.store.close()
        conn = sqlite3.connect(self.path)
        for table, column in (("reminders", "purpose"), ("reminders", "plan"), ("deliveries", "plan")):
            conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        conn.commit()
        conn.close()
        self.store = Store(self.path)
        self.assertEqual((purpose.read(self.store.get(number)), purpose.plan(self.store.get(number))), ({}, {}))
        self.assertEqual(self.store.get(number)["next_due"], OWN)


class Moved(Purpose):
    def test_a_series_goes_on_from_its_own_time(self):
        for minutes in (240, -45):
            with self.subTest(minutes=minutes):
                number = self.add(recurrence="daily")["id"]
                self.assertEqual(self.move(number, minutes)["next_due"], OWN + minutes * 60)
                self.store.claim_due(self.at(minutes))
                self.assertEqual(self.store.get(number)["next_due"], OWN + 86400)
                self.assertEqual(purpose.plan(self.store.get(number)), {})
                self.assertEqual(purpose.plan(self.store.last_delivery(number))["slot"], OWN)

    def test_one_that_came_due_already_goes_back(self):
        for recurrence in ("none", "daily"):
            with self.subTest(recurrence=recurrence):
                number = self.add(recurrence=recurrence)["id"]
                self.store.claim_due(self.at(0))
                row = self.move(number, 90, now=self.at(0), slot=OWN)
                self.assertEqual((row["status"], row["next_due"]), ("active", OWN + 5400))
                self.store.claim_due(self.at(90))
                following = self.store.get(number)
                self.assertEqual((following["status"], following["next_due"]), ("done", None) if recurrence == "none" else ("active", OWN + 86400))

    def test_what_does_not_fit_changes_nothing(self):
        number = self.add(recurrence="daily")["id"]
        for minutes, now in ((24 * 60, ADDED), (25 * 60, ADDED), (5, self.at(10))):
            with self.assertRaises(ValueError):
                self.move(number, minutes, now=now)
        self.assertEqual((self.store.get(number)["next_due"], self.store.get(number)["plan"]), (OWN, ""))
        with self.assertRaises(ValueError):
            self.move(self.add("Mail them", kind="task")["id"], 30)

    def test_a_slot_that_is_over_is_not_brought_back(self):
        series, single, came = (self.add(recurrence=each)["id"] for each in ("daily", "none", "none"))
        self.store.did(series, now=self.at(-60))
        self.store.edit(single, due="2026-12-01T09:00", now=ADDED)
        self.store.claim_due(self.at(0))
        self.store.did(came, now=self.at(5))
        for number in (series, single, came):
            before = self.store.get(number)["next_due"]
            with self.assertRaises(ValueError):
                self.move(number, 60, now=self.at(6), slot=OWN)
            self.assertEqual(self.store.get(number)["next_due"], before)

    def test_the_moves_are_counted_through_coming_due(self):
        number = self.add(recurrence="daily")["id"]
        self.move(number, 60)
        self.move(number, 90)
        self.store.claim_due(self.at(90))
        self.assertEqual(purpose.plan(self.move(number, 200, now=self.at(90), slot=OWN))["moves"], 3)

    def test_done_leaves_out_the_moved_one_only(self):
        number = self.add(recurrence="daily")["id"]
        self.move(number, -120)
        _, left_out = self.store.did(number, now=self.at(-180))
        self.assertTrue(left_out)
        self.assertEqual(self.store.get(number)["next_due"], OWN + 86400)

    def test_a_new_time_forgets_the_move(self):
        number = self.add(recurrence="daily")["id"]
        self.move(number, 60)
        self.store.edit(number, due="22:15", now=ADDED)
        self.assertEqual(purpose.plan(self.store.get(number)), {})

    def test_moved_past_midnight_its_day_is_the_one_it_had(self):
        late = OWN + 3 * 3600
        self.assertEqual(conditions.too_late({"late": "auto"}, PLANTS, late, late + 60, schedule.TZ, True, OWN), "")
        self.assertEqual(conditions.too_late({"late": "auto"}, PLANTS, late, OWN + 40 * 3600, schedule.TZ, True, OWN), conditions.DAY_OVER)


class Cli(Purpose):
    def test_why_and_move(self):
        number = str(self.remind("add", SUNDAY.strftime("%Y-%m-%dT%H:%M"), PLANTS, "--why", "they need water")["result"]["id"])
        self.assertIn("they need water", self.remind("why", number)["message"])
        self.remind("why", number, "--set", json.dumps(GOAL))
        self.assertIn("May move: 5 h either way", self.remind("why", number)["message"])
        moved = self.remind("move", number, f"@{OWN + 3600:.0f}", "--because", "he is out")
        self.assertIn(f"moved from {SUNDAY:%H:%M} because he is out", moved["message"])
        self.assertIn("because he is out", self.remind("list")["message"])
        self.assertFalse(self.remind("why", "99")["ok"])
        self.remind("why", number, "--goal", "the garden party")
        self.assertEqual(self.remind("why", number)["result"]["purpose"]["by"], "asked")


class Sent(Purpose):
    def deliver(self, minutes, answer):
        sender = telegram.Fallback(telegram.HubSender(), mock.Mock(**{"send.return_value": 9}))
        with mock.patch.object(telegram, "post_hub", **answer):
            scheduler.tick(self.store, sender, self.at(minutes))
        return sender.then.send, self.store.deliveries()[0]

    def test_the_hub_may_think_first(self):
        self.add(purpose=GOAL)
        _, row = self.deliver(0, {"return_value": {"held": True, "why": "it is being judged", "retry_s": 30}})
        self.assertEqual((row["status"], row["next_attempt_at"]), ("pending", self.at(0.5).timestamp()))
        _, row = self.deliver(0.6, {"return_value": {"id": 5}})
        self.assertEqual(row["status"], "sent")

    def test_one_that_may_move_waits_for_a_hub_that_starts_again(self):
        self.add(purpose=GOAL)
        elsewhere, row = self.deliver(0, {"side_effect": telegram.HubDown("refused")})
        self.assertEqual((elsewhere.called, row["status"]), (False, "pending"))
        elsewhere, _ = self.deliver(11, {"side_effect": telegram.HubDown("refused")})
        self.assertTrue(elsewhere.called)

    def test_one_with_its_minute_does_not(self):
        self.add(purpose={**GOAL, "room_min": 0})
        elsewhere, _ = self.deliver(0, {"side_effect": telegram.HubDown("refused")})
        self.assertTrue(elsewhere.called)

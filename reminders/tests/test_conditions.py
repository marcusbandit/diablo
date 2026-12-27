"""What has to hold before a reminder goes out: kept with every row, old or new, and looked at before every try."""

import io
import json
import sqlite3
from datetime import timedelta
from unittest import mock

from diablo_reminders import cli, conditions, scheduler, telegram
from diablo_reminders.store import Store
from diablo_reminders.telegram import Skipped
from tests.test_moments import Metas
from tests.test_scheduler import ADDED, SUNDAY, SUNDAY_UTC, Base

PLANTS = "Water the plants."
WAKE = "Time to get up."
USUAL = {"awake": True, "home": False, "done": True, "late": "auto"}


class Conditions(Base):
    def add(self, text=PLANTS, recurrence="none", **more):
        return self.store.add(text, SUNDAY, recurrence, now=ADDED, **more)

    def held_to(self, reminder_id):
        return conditions.read(self.store.get(reminder_id))

    def remind(self, *argv, now=ADDED):
        out = io.StringIO()
        with mock.patch.object(cli, "now_utc", return_value=now):
            cli.main(["--db", self.path, "--json", *argv], out=out)
        return json.loads(out.getvalue())


class Kept(Conditions):
    def test_every_new_one_has_them(self):
        self.assertEqual(self.held_to(self.add()["id"]), USUAL)
        self.assertEqual(self.held_to(self.add(WAKE)["id"]), {**USUAL, "awake": False})
        self.assertEqual(self.held_to(self.add(home_only=True)["id"]), {**USUAL, "home": True})

    def test_a_task_or_a_message_has_none(self):
        for kind in ("task", "message"):
            self.assertEqual(self.held_to(self.add("Mail them", kind=kind)["id"]), {})
        with self.assertRaises(ValueError):
            self.add("Mail them", kind="task", conditions={"awake": True})

    def test_an_old_store_gets_them_and_nothing_else_changes(self):
        for text, recurrence, more in ((PLANTS, "daily", {}), (WAKE, "daily", {}), (PLANTS, "none", {"home_only": True}),
                                       ("Mail them", "weekly", {"kind": "task"})):
            self.add(text, recurrence, **more)
        self.store.cancel(self.add("Gone")["id"])
        self.store.close()
        conn = sqlite3.connect(self.path)
        conn.execute("ALTER TABLE reminders DROP COLUMN conditions")
        conn.commit()
        conn.row_factory = sqlite3.Row
        before = [dict(row) for row in conn.execute("SELECT * FROM reminders ORDER BY id")]
        conn.close()
        self.store = Store(self.path)
        after = [dict(row) for row in self.store.conn.execute("SELECT * FROM reminders ORDER BY id")]
        given = [json.loads(row.pop("conditions")) for row in after]
        self.assertEqual(after, before)
        self.assertEqual(given, [USUAL, {**USUAL, "awake": False}, {**USUAL, "home": True}, {}, USUAL])

    def test_set_ones_survive_a_restart_and_new_words(self):
        row = self.add(conditions={"awake": False, "late": "90"})
        self.reopen()
        self.assertEqual(self.held_to(row["id"]), {**USUAL, "awake": False, "late": 90})
        self.store.edit(row["id"], text="Water the herbs.", now=ADDED)
        self.assertFalse(self.held_to(row["id"])["awake"])

    def test_new_words_decide_whether_it_is_a_wake_up(self):
        row = self.add()
        self.store.edit(row["id"], text=WAKE, now=ADDED)
        self.assertFalse(self.held_to(row["id"])["awake"])

    def test_the_cli_sets_and_shows_them(self):
        made = self.remind("add", "2026-11-08T13:00", PLANTS, "--awake", "off", "--late", "30")["result"]
        self.assertEqual(made["conditions"], {**USUAL, "awake": False, "late": 30})
        changed = self.remind("only", "1", "--awake", "on", "--home", "on", "--late", "never")
        self.assertEqual(changed["result"]["conditions"], {**USUAL, "home": True, "late": "never"})
        self.assertEqual(self.remind("only", "1")["result"], changed["result"])
        self.assertTrue(self.remind("list")["result"][0]["home_only"])
        for wrong in (("only", "1", "--late", "soon"), ("only", "9", "--awake", "on")):
            self.assertFalse(self.remind(*wrong)["ok"])


class AtEveryTry(Conditions):
    def tick(self, sender, after=timedelta()):
        scheduler.tick(self.store, sender, SUNDAY_UTC + after)
        return self.store.deliveries()[0]

    def test_the_hub_gets_them_with_each_reminder(self):
        self.add(conditions={"late": 45})
        found = Metas()
        self.tick(found)
        self.assertEqual(found.sent[0][1]["conditions"], {**USUAL, "late": 45})
        with mock.patch.object(telegram, "post_hub", return_value={"ok": True, "id": 1}) as post:
            telegram.HubSender().send(*found.sent[0])
        self.assertEqual(post.call_args.args[1]["conditions"], {**USUAL, "late": 45})

    def test_a_task_goes_without(self):
        self.add("Mail them", kind="task")
        found = Metas()
        self.tick(found)
        self.assertNotIn("conditions", found.sent[0][1])

    def test_too_late_is_dropped_with_the_reason(self):
        self.add(conditions={"late": 30})
        row = self.tick(self.sender, timedelta(minutes=30))
        self.assertEqual((row["status"], row["last_error"], self.sender.sent), ("dropped", conditions.TOO_LATE, []))

    def test_just_in_time_still_goes_out(self):
        self.add(conditions={"late": 30})
        self.assertEqual(self.tick(self.sender, timedelta(minutes=29))["status"], "sent")

    def test_it_is_looked_at_again_when_a_failed_one_is_tried_again(self):
        self.add(conditions={"late": 30})
        self.sender.fail = 1
        self.assertEqual(self.tick(self.sender)["status"], "pending")
        self.assertEqual(self.tick(self.sender, timedelta(hours=1))["status"], "dropped")
        self.assertEqual(self.sender.sent, [])

    def test_one_that_repeats_ends_with_its_day_and_a_single_chore_does_not(self):
        self.add(recurrence="weekly")
        self.assertEqual(self.tick(self.sender, timedelta(hours=20))["last_error"], conditions.DAY_OVER)
        self.add("Call the bank.")
        self.tick(self.sender, timedelta(hours=20))
        self.assertEqual(self.sender.sent, ["This was due yesterday at 13:00: Call the bank."])

    def test_never_too_late(self):
        self.add(recurrence="weekly", conditions={"late": "never"})
        self.assertEqual(self.tick(self.sender, timedelta(hours=20))["status"], "sent")

    def test_the_hub_says_he_did_it_and_it_ends_there(self):
        self.add()
        row = self.tick(Metas(Skipped("he has done it")))
        self.assertEqual((row["status"], row["last_error"]), ("dropped", "he has done it"))
        self.assertEqual(self.tick(self.sender, timedelta(minutes=5))["status"], "dropped")
        self.assertEqual(self.sender.sent, [])

    def test_the_answer_of_the_hub_is_read(self):
        with mock.patch.object(telegram, "post_hub", return_value={"ok": True, "id": None, "skipped": "he has done it"}):
            with self.assertRaises(Skipped) as caught:
                telegram.HubSender().send("x", {"client_id": "task-1-2-3"})
        self.assertEqual(str(caught.exception), "he has done it")

    def test_a_skip_is_not_a_failure_for_telegram_to_catch(self):
        spare = Metas()
        with self.assertRaises(Skipped):
            telegram.Fallback(Metas(Skipped("he has done it")), spare).send("x", {})
        self.assertEqual(spare.sent, [])


class Did(Conditions):
    def test_a_single_one_is_done_before_it_comes(self):
        row = self.add()
        after, left_out = self.store.did(row["id"], now=SUNDAY_UTC - timedelta(hours=2))
        self.assertEqual((after["status"], left_out), ("done", True))
        scheduler.tick(self.store, self.sender, SUNDAY_UTC)
        self.assertEqual(self.sender.sent, [])

    def test_a_daily_one_leaves_out_today_and_comes_tomorrow(self):
        row = self.add(recurrence="daily")
        after, left_out = self.store.did(row["id"], now=SUNDAY_UTC - timedelta(hours=2))
        self.assertEqual((after["next_local"], left_out), ("2026-11-09T13:00", True))

    def test_one_for_another_day_stays(self):
        row = self.add(recurrence="weekly")
        after, left_out = self.store.did(row["id"], now=SUNDAY_UTC - timedelta(days=2))
        self.assertEqual((after["next_local"], left_out), ("2026-11-08T13:00", False))

    def test_said_after_it_came_the_next_one_stays(self):
        row = self.add(recurrence="daily")
        scheduler.tick(self.store, self.sender, SUNDAY_UTC)
        after, left_out = self.store.did(row["id"], now=SUNDAY_UTC + timedelta(hours=1))
        self.assertEqual((after["next_local"], left_out), ("2026-11-09T13:00", False))

    def test_one_waiting_to_go_out_goes(self):
        row = self.add(recurrence="daily")
        self.sender.fail = 1
        scheduler.tick(self.store, self.sender, SUNDAY_UTC)
        _, left_out = self.store.did(row["id"], now=SUNDAY_UTC + timedelta(minutes=1))
        self.assertTrue(left_out)
        self.assertEqual(self.store.deliveries()[0]["status"], "dropped")
        self.assertEqual(self.store.get(row["id"])["next_local"], "2026-11-09T13:00")

    def test_a_task_cannot_be_done_by_him(self):
        row = self.add("Mail them", kind="task")
        self.assertFalse(self.remind("did", str(row["id"]))["ok"])
        self.assertEqual(self.store.get(row["id"])["status"], "active")


class Promise(Conditions):
    def test_the_question_a_promise_left_is_not_in_his_list(self):
        self.add("Have you done it?", source="promise")
        self.assertEqual((self.remind("list")["result"], self.remind("overview")["result"]["schedules"]), ([], []))
        self.assertEqual(len(self.remind("list", "--all")["result"]), 1)
        scheduler.tick(self.store, self.sender, SUNDAY_UTC)
        self.assertEqual(self.sender.sent, ["Have you done it?"])
        self.assertEqual(self.remind("overview", now=SUNDAY_UTC)["result"]["runs"], [])

    def test_it_asks_in_the_same_words_when_it_comes_late(self):
        self.add("Have you done it?", source="promise", conditions={"late": 180})
        scheduler.tick(self.store, self.sender, SUNDAY_UTC + timedelta(hours=1))
        self.assertEqual(self.sender.sent, ["Have you done it?"])


class AtNight(Base):
    def test_telegram_is_quiet_at_night_except_for_a_wake_up(self):
        self.assertTrue(telegram.quiet({"conditions": USUAL}, 3))
        self.assertFalse(telegram.quiet({"conditions": {**USUAL, "awake": False}}, 3))
        self.assertFalse(telegram.quiet({"conditions": USUAL}, 13))
        self.assertFalse(telegram.quiet({"kind": "task"}, 3))

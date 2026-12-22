"""Pause, resume, run now, edit, and the one run that catches up."""

import io
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from diablo_reminders import cli, schedule, scheduler, telegram
from diablo_reminders.store import MOVED, PAUSED, REPLACED, Store, run_id
from diablo_reminders.telegram import Router, SendError


def utc(*parts):
    return datetime(*parts, tzinfo=timezone.utc)


NOW = utc(2026, 11, 9, 7, 0)
NINE = datetime(2026, 11, 9, 9, 0)


class Hub:
    def __init__(self):
        self.sent, self.down = [], False

    def send(self, text, meta=None):
        if self.down:
            raise SendError("the hub is down")
        self.sent.append((text, meta))


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "reminders.db")
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.hub = Hub()

    def tick(self, now):
        return scheduler.tick(self.store, Router(self.hub, self.hub), now=now)


class TestPause(Base):
    def test_a_paused_one_never_comes_due_and_resumes_from_now(self):
        row = self.store.add("Water the plants", NINE, "daily", now=NOW)
        paused = self.store.pause(row["id"], now=NOW)
        self.assertEqual((paused["status"], paused["next_due"]), ("paused", None))
        self.tick(utc(2026, 11, 11, 12))
        self.assertEqual(self.hub.sent, [])
        self.assertEqual(self.store.list(), [])
        self.assertEqual([row["id"] for row in self.store.list(paused=True)], [row["id"]])
        back = self.store.resume(row["id"], now=utc(2026, 11, 11, 12))
        self.assertEqual((back["status"], back["next_local"]), ("active", "2026-11-12T09:00"))
        self.assertEqual(self.store.deliveries(), [])

    def test_a_waiting_run_is_let_go(self):
        row = self.store.add("Read the news", NINE, "daily", now=NOW, kind="task")
        self.hub.down = True
        self.tick(utc(2026, 11, 9, 8, 0))
        self.store.pause(row["id"], now=utc(2026, 11, 9, 8, 1))
        self.hub.down = False
        self.tick(utc(2026, 11, 9, 8, 30))
        self.assertEqual(self.hub.sent, [])
        self.assertEqual([(d["status"], d["last_error"]) for d in self.store.deliveries()], [("dropped", PAUSED)])

    def test_one_paused_while_it_is_being_sent_is_not_tried_again(self):
        row = self.store.add("Read the news", NINE, "daily", now=NOW, kind="task")
        store = self.store

        class PausesThenFails:
            def send(self, text, meta=None):
                store.pause(row["id"], now=utc(2026, 11, 9, 8, 0))
                raise SendError("cut off")

        scheduler.tick(self.store, PausesThenFails(), now=utc(2026, 11, 9, 8, 0))
        self.tick(utc(2026, 11, 9, 12, 0))
        self.assertEqual(self.hub.sent, [])

    def test_a_single_one_whose_time_passed_needs_a_new_time(self):
        row = self.store.add("Call Alex Example", NINE, now=NOW)
        self.store.pause(row["id"], now=NOW)
        with self.assertRaises(ValueError):
            self.store.resume(row["id"], now=utc(2026, 11, 9, 9))
        self.assertEqual(self.store.get(row["id"])["status"], "paused")
        self.assertEqual(self.store.resume(row["id"], now=NOW)["next_local"], "2026-11-09T09:00")

    def test_a_cancelled_one_stays_cancelled(self):
        row = self.store.add("Call Alex Example", NINE, "daily", now=NOW)
        self.store.pause(row["id"], now=NOW)
        self.assertEqual(self.store.cancel(row["id"], now=NOW)["status"], "cancelled")
        for change in (self.store.pause, self.store.resume, self.store.run_now):
            with self.assertRaises(ValueError):
                change(row["id"], now=NOW)


class TestRunNow(Base):
    def test_it_runs_once_and_the_series_keeps_its_time(self):
        row = self.store.add("Read the news", NINE, "daily", now=NOW, kind="task")
        after = self.store.run_now(row["id"], now=NOW)
        self.assertEqual(after["next_local"], "2026-11-09T09:00")
        with self.assertRaises(ValueError):
            self.store.run_now(row["id"], now=NOW + timedelta(seconds=5))
        self.tick(NOW)
        self.tick(NOW)
        self.assertEqual(len(self.hub.sent), 1)
        text, meta = self.hub.sent[0]
        self.assertIn("he asked for it now", text)
        self.assertTrue(meta["schedule"]["manual"])
        self.assertEqual(meta["client_id"], run_id(self.store.deliveries()[0]))
        self.tick(utc(2026, 11, 9, 8, 0))
        self.assertEqual(len(self.hub.sent), 2)

    def test_a_paused_one_and_one_by_hand_can_be_run(self):
        paused = self.store.add("Read the news", NINE, "daily", now=NOW, kind="task")
        self.store.pause(paused["id"], now=NOW)
        by_hand = self.store.add("Sort the notes", NINE, "manual", now=NOW, kind="task")
        self.assertIsNone(by_hand["next_due"])
        self.store.run_now(paused["id"], now=NOW)
        self.store.run_now(by_hand["id"], now=NOW)
        self.assertEqual(self.tick(NOW), 2)
        self.assertEqual(self.store.get(paused["id"])["status"], "paused")
        self.assertEqual(self.store.get(by_hand["id"])["status"], "active")

    def test_a_single_one_is_done_with_it(self):
        row = self.store.add("Tell me about the trip", NINE, now=NOW, kind="message")
        self.assertEqual(self.store.run_now(row["id"], now=NOW)["status"], "done")
        self.tick(NOW)
        self.tick(utc(2026, 11, 9, 9))
        self.assertEqual([text for text, _ in self.hub.sent], ["Tell me about the trip"])

    def test_the_loop_wakes_up_for_a_change_by_another_process(self):
        stop, waited = threading.Event(), []
        mine = Store(self.path)
        self.addCleanup(mine.close)

        def wait():
            store = Store(self.path)
            started = time.monotonic()
            ready.set()
            scheduler.sleep(store, stop, 30)
            waited.append(time.monotonic() - started)
            store.close()

        ready = threading.Event()
        with mock.patch.object(scheduler, "LOOK_S", 0.05):
            thread = threading.Thread(target=wait)
            thread.start()
            ready.wait(5)
            time.sleep(0.2)
            mine.add("Sort the notes", NINE, "manual", now=NOW, kind="task")
            thread.join(10)
        self.assertTrue(waited and waited[0] < 9)


class TestEdit(Base):
    def test_a_clock_time_keeps_the_day_it_repeats_on(self):
        row = self.store.add("Take the bins out", datetime(2026, 11, 12, 19, 0), "weekly", now=NOW)
        moved = self.store.edit(row["id"], due="08:00", now=NOW)
        self.assertEqual((moved["next_local"], moved["recurrence"]), ("2026-11-12T08:00", "weekly"))
        self.assertEqual(moved["text"], "Take the bins out")

    def test_a_time_that_passed_today_comes_next_time(self):
        row = self.store.add("Read the news", NINE, "daily", now=NOW, kind="task")
        self.assertEqual(self.store.edit(row["id"], due="07:00", now=NOW)["next_local"], "2026-11-10T07:00")

    def test_the_words_the_options_and_the_cadence(self):
        row = self.store.add("Read the news", NINE, "daily", now=NOW, kind="task", options={"name": "News"})
        changed = self.store.edit(row["id"], text="Read the local news", options={"name": "Local news"}, recurrence="cron 0 7 * * 1-5", now=NOW)
        self.assertEqual((changed["text"], json.loads(changed["options"]), changed["next_local"]),
                         ("Read the local news", {"name": "Local news"}, "2026-11-10T07:00"))
        self.assertIsNone(self.store.edit(row["id"], recurrence="manual", now=NOW)["next_due"])

    def test_one_that_does_not_fit_changes_nothing(self):
        row = self.store.add("Read the news", NINE, "daily", now=NOW, kind="task")
        for wrong in ({"text": " "}, {"text": "New", "due": "soon"}, {"text": "New", "recurrence": "every 1m"}, {"options": "[1]"},
                      {"text": "New", "due": "2026-11-01T09:00", "recurrence": "none"}):
            with self.subTest(wrong), self.assertRaises(ValueError):
                self.store.edit(row["id"], now=NOW, **wrong)
        self.assertEqual(self.store.get(row["id"]), row)

    def test_a_paused_one_stays_paused_and_a_done_one_comes_on_again(self):
        paused = self.store.add("Read the news", NINE, "daily", now=NOW)
        self.store.pause(paused["id"], now=NOW)
        self.assertEqual(self.store.edit(paused["id"], due="08:30", now=NOW)["status"], "paused")
        self.assertEqual(self.store.resume(paused["id"], now=NOW)["next_local"], "2026-11-09T08:30")
        single = self.store.add("Call Alex Example", datetime(2026, 11, 9, 8, 15), now=NOW)
        self.tick(utc(2026, 11, 9, 7, 15))
        with self.assertRaises(ValueError):
            self.store.edit(single["id"], text="Call them", now=utc(2026, 11, 9, 7, 16))
        again = self.store.edit(single["id"], due="+2h", now=utc(2026, 11, 9, 7, 16))
        self.assertEqual((again["status"], again["next_local"]), ("active", "2026-11-09T10:16"))


class TestCatchUp(Base):
    def test_a_box_that_was_off_makes_one_run(self):
        self.store.add("Read the news", NINE, "daily", now=NOW, kind="task")
        self.tick(utc(2026, 11, 12, 20))
        self.tick(utc(2026, 11, 12, 20))
        self.assertEqual(len(self.hub.sent), 1)
        text, meta = self.hub.sent[0]
        self.assertEqual((meta["kind"], meta["schedule"]["missed"], meta["schedule"]["late"]), ("task", 3, True))
        self.assertIn("3 earlier times that passed", text)

    def test_a_hub_that_was_off_gets_one_run_too(self):
        self.store.add("Look at the queue", NINE, "hourly", now=NOW, kind="task")
        self.hub.down = True
        for hour in range(8, 14):
            self.tick(utc(2026, 11, 9, hour))
        self.hub.down = False
        self.tick(utc(2026, 11, 9, 13, 40))
        self.assertEqual(len(self.hub.sent), 1)
        self.assertEqual(self.hub.sent[0][1]["schedule"]["missed"], 5)
        self.assertEqual([d["status"] for d in self.store.deliveries()], ["dropped"] * 5 + ["sent"])
        self.assertEqual(self.store.deliveries()[0]["last_error"], REPLACED)

    def test_reminders_still_each_come(self):
        self.store.add("Stretch", NINE, "hourly", now=NOW)
        self.hub.down = True
        self.tick(utc(2026, 11, 9, 8))
        self.tick(utc(2026, 11, 9, 9))
        self.hub.down = False
        self.tick(utc(2026, 11, 9, 9, 40))
        self.assertEqual(len(self.hub.sent), 2)

    def test_a_weekly_one_still_runs_after_days_and_not_after_a_week(self):
        self.store.add("Weekly summary", NINE, "cron 0 9 9 * *", now=NOW, kind="task")
        self.hub.down = True
        self.tick(utc(2026, 11, 9, 8))
        self.hub.down = False
        self.tick(utc(2026, 11, 14, 8))
        self.assertEqual(len(self.hub.sent), 1)
        self.hub.down = True
        self.tick(utc(2026, 12, 9, 8))
        self.hub.down = False
        self.tick(utc(2026, 12, 17, 8))
        self.assertEqual(len(self.hub.sent), 1)
        self.assertEqual(self.store.deliveries()[-1]["status"], "dropped")

    def test_his_own_message_goes_out_late(self):
        self.store.add("How is the trip going?", NINE, now=NOW, kind="message", options={"model": "example"})
        self.tick(utc(2026, 11, 10, 9))
        text, meta = self.hub.sent[0]
        self.assertEqual(text, "How is the trip going?")
        self.assertEqual((meta["kind"], meta["schedule"]["options"], meta["schedule"]["late"]), ("message", {"model": "example"}, True))

    def test_a_single_task_that_is_missed_is_on_the_record_as_not_run(self):
        self.store.add("Mail Alex Example", NINE, now=NOW, kind="task")
        self.tick(utc(2026, 11, 9, 11))
        self.assertEqual(self.hub.sent[0][1]["kind"], "remind")
        self.assertTrue(self.store.deliveries()[0]["stale"])


class TestZones(Base):
    def test_a_row_from_another_zone_keeps_its_moment(self):
        row = self.store.add("Read the news", NINE, "daily", now=NOW)
        due = utc(2026, 11, 9, 14).timestamp()
        self.store.conn.execute("UPDATE reminders SET tz = 'America/New_York', next_due = ? WHERE id = ?", (due, row["id"]))
        self.assertEqual(self.store.rezone(now=NOW), 1)
        moved = self.store.get(row["id"])
        self.assertEqual((moved["next_due"], moved["next_local"], moved["anchor_local"], moved["tz"]),
                         (due, "2026-11-09T15:00", "2026-11-09T15:00", schedule.TZ_NAME))
        self.assertEqual(self.store.rezone(now=NOW), 0)


    def test_the_loop_reads_a_row_from_another_zone_at_its_own_moment(self):
        """The CLI already runs in the new zone, the loop still in the old one."""
        row = self.store.add("Read the news", NINE, "daily", now=NOW)
        due = utc(2026, 11, 9, 14)
        self.store.conn.execute("UPDATE reminders SET tz = 'America/New_York', next_due = ? WHERE id = ?", (due.timestamp(), row["id"]))
        self.tick(due)
        self.assertEqual(self.store.get(row["id"])["next_due"], utc(2026, 11, 10, 14).timestamp())
        self.assertEqual(len(self.hub.sent), 1)


class TestCloseCalls(Base):
    def test_run_now_in_the_second_the_series_comes_due_loses_nothing(self):
        row = self.store.add("Read the news", NINE, "daily", now=NOW, kind="task")
        pressed = utc(2026, 11, 9, 8) + timedelta(milliseconds=300)
        self.store.run_now(row["id"], now=pressed)
        self.tick(pressed)
        self.assertEqual(len(self.hub.sent), 1)
        self.assertEqual(self.store.deliveries()[-1]["status"], "sent")

    def test_run_now_and_the_series_in_one_second_are_two_ids(self):
        row = self.store.add("Read the news", NINE, "daily", now=NOW, kind="task")
        pressed = utc(2026, 11, 9, 8) + timedelta(milliseconds=300)
        self.store.run_now(row["id"], now=pressed)
        scheduler.deliver_ready(self.store, Router(self.hub, self.hub), pressed)
        self.tick(pressed + timedelta(milliseconds=200))
        ids = [meta["client_id"] for _, meta in self.hub.sent]
        self.assertEqual((len(ids), len(set(ids))), (2, 2))

    def test_a_single_one_moved_while_it_waits_goes_out_once(self):
        row = self.store.add("Mail Robin", NINE, now=NOW, kind="task")
        self.hub.down = True
        self.tick(utc(2026, 11, 9, 8))
        self.store.edit(row["id"], due="2026-11-09T12:00", now=utc(2026, 11, 9, 8, 5))
        self.hub.down = False
        self.tick(utc(2026, 11, 9, 8, 10))
        self.assertEqual(self.hub.sent, [])
        self.tick(utc(2026, 11, 9, 11))
        self.tick(utc(2026, 11, 9, 11, 30))
        self.assertEqual(len(self.hub.sent), 1)
        self.assertEqual([each["last_error"] for each in self.store.deliveries() if each["status"] == "dropped"], [MOVED])

    def test_a_series_given_a_new_time_still_makes_the_one_that_was_due(self):
        row = self.store.add("Read the news", NINE, "daily", now=NOW)
        late = utc(2026, 11, 9, 8, 0) + timedelta(seconds=40)
        self.store.edit(row["id"], recurrence="weekdays", now=late)
        self.tick(late)
        self.assertEqual(len(self.hub.sent), 1)
        self.assertEqual(self.store.get(row["id"])["next_local"], "2026-11-10T09:00")

    def test_words_changed_while_another_is_sent_are_the_ones_that_go_out(self):
        self.store.add("First", NINE, now=NOW)
        second = self.store.add("Second", NINE, now=NOW)
        store, hub = self.store, self.hub

        class Slow(Hub):
            def send(self, text, meta=None):
                if not hub.sent:
                    store.edit(second["id"], text="Third", now=NOW)
                hub.sent.append((text, meta))

        scheduler.tick(self.store, Router(Slow(), Slow()), now=utc(2026, 11, 9, 8))
        self.assertIn("Third", self.hub.sent[1][0])

    def test_a_series_made_single_keeps_its_next_time(self):
        row = self.store.add("Read the news", NINE, "daily", now=NOW)
        self.tick(utc(2026, 11, 9, 8))
        single = self.store.edit(row["id"], recurrence="none", now=utc(2026, 11, 9, 12))
        self.assertEqual((single["recurrence"], single["next_local"]), ("none", "2026-11-10T09:00"))
        by_hand = self.store.add("Sort the notes", NINE, "manual", now=NOW)
        with self.assertRaises(ValueError):
            self.store.edit(by_hand["id"], recurrence="none", now=NOW)

    def test_after_half_a_year_off_the_latest_time_is_still_found(self):
        end = utc(2026, 11, 9, 8)
        count, last = schedule.occurrences_between(datetime(2026, 4, 1), "every 15m", end - timedelta(days=180), end)
        self.assertGreaterEqual(count, 10000)
        self.assertEqual(schedule.to_utc(last), end)


class TestSending(unittest.TestCase):
    def test_a_message_goes_the_way_of_a_task_with_its_schedule(self):
        seen = []
        with mock.patch.object(telegram, "post_hub", side_effect=lambda path, body, timeout: seen.append((path, body)) or {"ok": True}):
            telegram.make_sender().send("How is it going?", {"kind": "message", "client_id": "task-1-2-3", "schedule": {"id": 1}})
        self.assertEqual(seen, [("/v1/scheduled", {"text": "How is it going?", "client_id": "task-1-2-3", "schedule": {"id": 1}})])


class TestCli(Base):
    def run_cli(self, *argv, now=NOW):
        out = io.StringIO()
        with mock.patch.object(cli, "now_utc", return_value=now):
            code = cli.main(["--db", self.path, "--json", *argv], out=out)
        return code, json.loads(out.getvalue().strip().splitlines()[-1])

    def test_the_whole_life_of_one(self):
        code, made = self.run_cli("add", "--task", "--repeat", "every 3h", "--options", '{"name": "Queue"}', "09:00", "Look at the queue")
        self.assertEqual((code, made["result"]["repeats"], made["result"]["options"]), (0, "every 3 hours, from 09:00", {"name": "Queue"}))
        self.assertEqual(self.run_cli("edit", "1", "--due", "10:00")[1]["result"]["next_local"], "2026-11-09T10:00")
        self.assertEqual(self.run_cli("pause", "1")[1]["result"]["status"], "paused")
        self.assertEqual(self.run_cli("list")[1]["result"], [])
        self.assertEqual(len(self.run_cli("list", "--paused")[1]["result"]), 1)
        self.assertEqual(self.run_cli("resume", "1")[1]["result"]["next_due_utc"], "2026-11-09T09:00:00Z")
        self.assertIn("runs now", self.run_cli("now", "1")[1]["message"])
        self.tick(NOW)
        told = self.run_cli("overview")[1]["result"]
        self.assertEqual(([row["id"] for row in told["schedules"]], told["timezone"]), ([1], "Europe/Copenhagen"))
        self.assertEqual([(run["schedule"], run["status"], run["manual"]) for run in told["runs"]], [(1, "sent", True)])
        self.assertEqual(told["runs"][0]["client_id"], self.hub.sent[0][1]["client_id"])
        self.assertEqual(self.run_cli("edit", "1")[0], 2)

    def test_a_broken_row_hides_none_of_the_others(self):
        row = self.store.add("Stretch", NINE, "daily", now=NOW)
        self.store.add("Read the news", NINE, "daily", now=NOW)
        self.store.conn.execute("UPDATE reminders SET status = 'broken', next_due = NULL WHERE id = ?", (row["id"],))
        for argv in (("list", "--all"), ("list", "--paused")):
            code, told = self.run_cli(*argv)
            self.assertEqual((code, len(told["result"])), (0, 2))
        code, told = self.run_cli("overview")
        self.assertEqual((code, len(told["result"]["schedules"])), (0, 2))

    def test_when_tells_the_next_times_and_sets_nothing(self):
        code, told = self.run_cli("when", "08:30", "--repeat", "weekdays", "--count", "2", now=utc(2026, 11, 6, 12))
        self.assertEqual((code, told["result"]["next"]), (0, ["2026-11-09T07:30:00Z", "2026-11-10T07:30:00Z"]))
        self.assertEqual(told["result"]["repeats"], "every weekday at 08:30")
        self.assertEqual(self.run_cli("when", "now", "--repeat", "manual")[1]["result"]["next"], [])
        self.assertEqual(self.run_cli("when", "2001-01-01T08:00")[0], 2)
        self.assertEqual(self.run_cli("when", "--repeat", "daily")[0], 2)
        self.assertEqual(self.store.list(), [])

    def test_when_tells_what_a_change_would_come_to(self):
        now = utc(2026, 11, 10, 12)
        row = self.run_cli("add", "--task", "--repeat", "weekly", "2026-11-07T09:00", "Sort the notes", now=now)[1]["result"]
        for change in (["08:00"], ["2026-11-12T10:00"], ["--repeat", "none"], ["--repeat", "weekdays"], ["08:15", "--repeat", "daily"]):
            told = self.run_cli("when", "--id", str(row["id"]), *change, now=now)[1]["result"]
            before = self.store.get(row["id"])
            argv = [f"--due={change[0]}", *change[1:]] if not change[0].startswith("--") else change
            made = self.run_cli("edit", str(row["id"]), *argv, now=now)[1]["result"]
            self.assertEqual((told["recurrence"], told["repeats"], told["next"][0]), (made["recurrence"], made["repeats"], made["next_due_utc"]), change)
            with self.store.transaction() as conn:
                conn.execute("UPDATE reminders SET anchor_local = ?, recurrence = ?, next_local = ?, next_due = ? WHERE id = ?",
                             (before["anchor_local"], before["recurrence"], before["next_local"], before["next_due"], row["id"]))
        self.assertEqual(self.run_cli("when", "--id", "99", "08:00")[0], 2)

    def test_by_hand_and_cron_need_no_first_time(self):
        self.assertIn("only when you say so", self.run_cli("add", "--task", "--repeat", "manual", "now", "Sort the notes")[1]["message"])
        self.assertEqual(self.run_cli("add", "--task", "--repeat", "cron 0 9 * * *", "now", "Read the news")[1]["result"]["next_local"], "2026-11-09T09:00")
        self.assertEqual(self.run_cli("add", "now", "Stretch")[0], 2)

    def test_the_second_of_a_time_that_comes_twice_is_listed_when_it_fires(self):
        self.run_cli("add", "2026-10-25T02:30+01:00", "Check the oven", now=utc(2026, 10, 24))
        self.assertEqual(self.run_cli("list", now=utc(2026, 10, 24))[1]["result"][0]["next_due_utc"], "2026-10-25T01:30:00Z")


if __name__ == "__main__":
    unittest.main()

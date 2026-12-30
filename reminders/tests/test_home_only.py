import io
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

from diablo_reminders import cli, scheduler, telegram
from diablo_reminders import schedule as s
from diablo_reminders.store import Store
from diablo_reminders.telegram import Fallback, Held, HubDown, HubSender


def local(day, hour, minute=0):
    return s.to_utc(datetime(2026, 12, day, hour, minute))


ADDED = local(14, 9)
DUE = datetime(2026, 12, 14, 14, 0)
TEXT = "Water the plants."


class House:
    """The hub as the scheduler sees it: it takes a reminder while he is home and holds it while he is not."""

    def __init__(self, home=True):
        self.home = home
        self.down = False
        self.sent = []
        self.asked = 0

    def send(self, text, meta=None):
        self.asked += 1
        if self.down:
            raise HubDown("refused")
        if (meta or {}).get("home_only") and not self.home:
            raise Held("his phone is not at home", 300)
        self.sent.append((text, meta))
        return 1


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "reminders.db")
        self.store = Store(self.path)
        self.addCleanup(lambda: self.store.close())
        self.house = House()

    def restart(self):
        self.store.close()
        self.store = Store(self.path)
        self.store.recover()

    def add(self, recurrence="daily", due=DUE, home_only=True):
        return self.store.add(TEXT, due, recurrence, now=ADDED, home_only=home_only)["id"]

    def run_until(self, start, end, minutes=5):
        while start <= end:
            scheduler.tick(self.store, self.house, start)
            start += timedelta(minutes=minutes)

    def states(self):
        return [d["status"] for d in self.store.deliveries()]

    def remind(self, *argv, now=ADDED):
        out = io.StringIO()
        with mock.patch.object(cli, "now_utc", return_value=now):
            code = cli.main(["--db", self.path, "--json", *argv], out=out)
        return code, json.loads(out.getvalue())


class TestHolding(Base):
    def test_home_is_delivered_on_time_like_any_other(self):
        self.add()
        scheduler.tick(self.store, self.house, local(14, 14))
        [(text, meta)] = self.house.sent
        self.assertIn(TEXT, text)
        self.assertNotIn("kept this one", text)
        self.assertTrue(meta["home_only"])

    def test_away_all_day_is_silent_and_dropped_with_its_day_and_the_next_one_comes(self):
        reminder = self.add()
        self.house.home = False
        self.run_until(local(14, 14), local(15, 3, 55))
        self.assertEqual((self.house.sent, self.states()), ([], ["pending"]))
        asked = self.house.asked
        self.house.home = True
        self.run_until(local(15, 4), local(15, 13, 55))
        self.assertEqual((self.house.sent, self.states(), self.house.asked), ([], ["dropped"], asked))
        self.run_until(local(15, 14), local(15, 23))
        self.assertEqual((len(self.house.sent), self.states()), (1, ["dropped", "sent"]))
        self.assertEqual(self.store.get(reminder)["next_local"], "2026-12-16T14:00")

    def test_home_later_the_same_day_is_delivered_once(self):
        self.add()
        self.house.home = False
        self.run_until(local(14, 14), local(14, 17))
        self.house.home = True
        self.run_until(local(14, 17, 5), local(15, 13, 55))
        [(text, _)] = self.house.sent
        self.assertEqual(text, TEXT)
        self.run_until(local(15, 14), local(15, 22))
        self.assertEqual(len(self.house.sent), 2)

    def test_a_restart_while_held_keeps_it(self):
        self.add("none")
        self.house.home = False
        self.run_until(local(14, 14), local(14, 15))
        self.restart()
        self.assertEqual(self.states(), ["pending"])
        self.house.home = True
        self.run_until(local(14, 15, 5), local(14, 16))
        self.assertEqual((len(self.house.sent), self.states()), (1, ["sent"]))

    def test_a_restart_after_the_limit_does_not_bring_it(self):
        self.add()
        self.house.home = False
        self.run_until(local(14, 14), local(14, 15))
        self.restart()
        self.house.home = True
        scheduler.tick(self.store, self.house, local(15, 9))
        self.assertEqual((self.house.sent, self.states()), ([], ["dropped"]))

    def test_one_missed_yesterday_while_the_box_was_off_is_dropped(self):
        self.add()
        self.run_until(local(15, 10), local(15, 14))
        self.assertEqual((len(self.house.sent), self.states()), (1, ["dropped", "sent"]))

    def test_home_late_in_the_evening_still_gets_it(self):
        self.add()
        self.add(due=datetime(2026, 12, 14, 23, 30))
        self.house.home = False
        self.run_until(local(14, 14, 1), local(15, 0, 40))
        self.house.home = True
        self.run_until(local(15, 0, 45), local(15, 1), minutes=1)
        self.assertEqual((len(self.house.sent), self.states()), (2, ["sent", "sent"]))

    def test_the_flag_cleared_while_the_phone_is_asked_brings_it_at_once(self):
        reminder = self.add()

        def send(text, meta=None):
            self.store.set_home_only(reminder, False, now=local(14, 14))
            raise Held("his phone is not at home", 300)

        with mock.patch.object(self.house, "send", send):
            scheduler.tick(self.store, self.house, local(14, 14))
        scheduler.tick(self.store, self.house, local(14, 14, 1))
        self.assertEqual(len(self.house.sent), 1)

    def test_a_single_one_that_is_held_is_cancelled_in_so_many_words(self):
        self.add("none")
        self.house.home = False
        scheduler.tick(self.store, self.house, local(14, 14))
        _, said = self.remind("cancel", "1")
        self.assertEqual((said["message"], said["result"]["status"]), (f"Reminder #1 cancelled: {TEXT}", "cancelled"))
        self.assertIn("already cancelled", self.remind("cancel", "1")[1]["message"])

    def test_one_late_for_another_reason_does_not_say_he_was_out(self):
        self.add()
        self.house.down = True
        self.run_until(local(14, 14), local(14, 14, 10))
        self.house.down = False
        self.run_until(local(14, 14, 15), local(14, 14, 25))
        [(text, _)] = self.house.sent
        self.assertEqual(text, f"This was due at 14:00: {TEXT}")

    def test_cancelling_ends_a_held_one(self):
        reminder = self.add()
        self.house.home = False
        scheduler.tick(self.store, self.house, local(14, 14))
        self.store.cancel(reminder, now=local(14, 15))
        self.house.home = True
        self.run_until(local(14, 15), local(14, 22))
        self.assertEqual((self.house.sent, self.states()), ([], ["cancelled"]))

    def test_a_single_one_waits_for_days_and_not_for_ever(self):
        self.add("none")
        self.house.home = False
        self.run_until(local(14, 14), local(21, 13), minutes=60)
        self.assertEqual(self.states(), ["pending"])
        self.run_until(local(21, 14), local(21, 15), minutes=60)
        self.assertEqual((self.house.sent, self.states()), ([], ["dropped"]))

    def test_the_next_time_takes_the_place_of_one_that_still_waits(self):
        self.add("hourly")
        self.house.home = False
        self.run_until(local(14, 14), local(14, 17, 5))
        self.assertEqual(self.states(), ["dropped"] * 3 + ["pending"])
        self.house.home = True
        self.run_until(local(14, 17, 10), local(14, 17, 20))
        self.assertEqual(len(self.house.sent), 1)

    def test_an_ordinary_one_goes_out_though_he_is_away(self):
        self.add(home_only=False)
        self.house.home = False
        scheduler.tick(self.store, self.house, local(14, 14))
        [(_, meta)] = self.house.sent
        self.assertNotIn("home_only", meta)


class TestHubDown(Base):
    def test_it_never_falls_back_to_telegram_and_waits_for_the_hub(self):
        self.add()
        self.house.down = True
        bot = House()
        sender = Fallback(self.house, bot)
        at = local(14, 14)
        while at < local(14, 16):
            scheduler.tick(self.store, sender, at)
            at += timedelta(seconds=15)
        self.assertEqual((bot.asked, self.states()), (0, ["pending"]))
        [delivery] = self.store.deliveries()
        self.assertLessEqual(delivery["next_attempt_at"], local(14, 16).timestamp() + scheduler.HOME_RETRY_MAX)
        self.house.down = False
        self.run_until(local(14, 16, 5), local(14, 16, 10))
        self.assertEqual((len(self.house.sent), bot.asked), (1, 0))

    def test_one_he_can_only_do_at_home_waits_for_the_hub_too(self):
        for where, critical, off, told in (("home", False, False, 0), ("desk", False, False, 0), ("home", True, False, 1), ("shop", False, False, 1), ("home", False, True, 1)):
            with self.subTest(where=where, critical=critical, off=off):
                self.setUp()
                self.store.set_purpose(self.add(home_only=False), {"place": where, "critical": critical, "by": "read"}, now=ADDED)
                if off:
                    self.store.set_home_only(1, False, now=ADDED)
                self.house.down = True
                bot = House()
                scheduler.tick(self.store, Fallback(self.house, bot), local(14, 14))
                self.assertEqual(len(bot.sent), told)

    def test_one_the_hub_held_by_its_words_alone_waits_like_the_others(self):
        self.add("daily", home_only=False)
        held = mock.Mock(side_effect=Held("his phone is not at home", 120, True))
        with mock.patch.object(self.house, "send", held):
            scheduler.tick(self.store, self.house, local(14, 14))
        self.house.down, bot = True, House()
        scheduler.tick(self.store, Fallback(self.house, bot), local(14, 14, 5))
        self.assertEqual((bot.asked, self.states()), (0, ["pending"]))
        self.store.set_home_only(1, False, now=local(14, 14, 6))
        scheduler.tick(self.store, Fallback(self.house, bot), local(14, 14, 7))
        self.assertEqual(len(bot.sent), 1)

    def test_an_ordinary_one_still_falls_back(self):
        self.add(home_only=False)
        self.house.down = True
        bot = House()
        scheduler.tick(self.store, Fallback(self.house, bot), local(14, 14))
        self.assertEqual(len(bot.sent), 1)

    def test_the_hub_is_told_and_its_held_is_read(self):
        meta = {"client_id": "task-1-2-3", "home_only": True}
        with mock.patch.object(telegram, "post_hub", return_value={"ok": True, "held": True, "why": "not home", "retry_s": 120}) as post:
            with self.assertRaises(Held) as caught:
                HubSender().send("x", meta)
        self.assertEqual((str(caught.exception), caught.exception.retry_after), ("not home", 120))
        path, payload, timeout = post.call_args.args
        self.assertEqual((path, payload["home_only"], payload["client_id"]), ("/v1/notify", True, "remind-task-1-2-3"))
        self.assertGreater(timeout, 30)
        with mock.patch.object(telegram, "post_hub", return_value={"ok": True, "id": 4}) as post:
            self.assertEqual(HubSender().send("x", {"client_id": "task-1-2-3"}), 4)
        self.assertNotIn("home_only", post.call_args.args[1])


class TestFlag(Base):
    def test_a_store_from_before_the_flag_keeps_its_reminders_without_it(self):
        self.add(home_only=False)
        self.store.close()
        conn = sqlite3.connect(self.path)
        conn.execute("ALTER TABLE reminders DROP COLUMN home_only")
        conn.commit()
        conn.close()
        self.store = Store(self.path)
        row = self.store.get(1)
        self.assertEqual((row["home_only"], row["text"], row["next_local"]), (0, TEXT, "2026-12-14T14:00"))

    def test_the_cli_adds_sets_and_clears_it(self):
        _, made = self.remind("add", "2026-12-14T14:00", TEXT, "--repeat", "daily", "--home-only")
        self.assertTrue(made["result"]["home_only"])
        self.assertIn("every day at 14:00, only when he is home: " + TEXT, made["message"])
        before = self.store.get(1)
        _, off = self.remind("home", "1", "off")
        self.assertEqual((off["result"]["home_only"], "only when" in off["message"]), (False, False))
        _, on = self.remind("home", "1", "on")
        self.assertIn("now comes only when he is home", on["message"])
        after = self.store.get(1)
        for key in ("text", "anchor_local", "next_local", "next_due", "recurrence", "status", "home_only"):
            self.assertEqual(after[key], before[key], key)
        self.assertIn("only when he is home", self.remind("list")[1]["message"])

    def test_what_cannot_have_it_is_said(self):
        self.assertIn("there is no reminder #9", self.remind("home", "9", "on")[1]["error"])
        self.assertIn("not for tasks", self.remind("add", "+5m", "mail them", "--task", "--home-only")[1]["error"])
        self.store.add("mail them", DUE, now=ADDED, kind="task")
        self.assertIn("not for tasks", self.remind("home", "1", "on")[1]["error"])
        self.store.cancel(1)
        self.assertIn("already cancelled", self.remind("home", "1", "off")[1]["error"])

    def test_a_held_single_one_stays_in_the_list_and_clearing_it_brings_it(self):
        self.add("none")
        self.house.home = False
        scheduler.tick(self.store, self.house, local(14, 14))
        rows = self.remind("list", now=local(14, 14, 1))[1]
        self.assertEqual([r["id"] for r in rows["result"]], [1])
        self.assertIn("the one from 2026-12-14 14:00 waits until then", rows["message"])
        self.remind("home", "1", "off", now=local(14, 14, 1))
        scheduler.tick(self.store, self.house, local(14, 14, 2))
        self.assertEqual((len(self.house.sent), self.remind("list")[1]["result"]), (1, []))


if __name__ == "__main__":
    unittest.main()

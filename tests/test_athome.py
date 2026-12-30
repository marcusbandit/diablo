import asyncio
import json
import math
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub import athome, db, deskbox, questions, server, settings, snooze
from hub.parts.desktop import checkins, proactive
from hub.parts.reminders import duereminders, place
from hub.parts.phone import status
from hub.parts.reminders import reminders
from tests import test_duereminders as due
from tests.test_duereminders import CLIENT, HEADERS, NOON, SAID

HOME_AT = "10.0000,20.0000"
NOW = 1_800_000_000.0


def north(metres, age=10, now=NOW, **more):
    lat = 10.0 + math.degrees(metres / athome.EARTH_M)
    return {"location": {"lat": lat, "lon": 20.0, "ts": now - age, "accuracy_m": 15, **more}}


class Set(unittest.TestCase):
    def setUp(self):
        athome._last.clear()
        self.addCleanup(athome._last.clear)
        patch = mock.patch.dict("os.environ", {athome.KEY: HOME_AT})
        patch.start()
        self.addCleanup(patch.stop)


class JudgeCase(Set):
    def state(self, report, now=NOW):
        return athome.judge(report, now)[0]

    def test_distance_allows_for_the_error_of_the_fix(self):
        cases = ((0, 15, "home"), (190, 15, "home"), (260, 100, "home"), (260, 15, "away"), (5000, 15, "away"),
                 (5000, 900, "away"), (100, 900, "unknown"), (900, 900, "unknown"), (250, None, "home"), (2000, None, "away"))
        for metres, error, expected in cases:
            with self.subTest(metres=metres, error=error):
                self.assertEqual(self.state(north(metres, accuracy_m=error)), expected)

    def test_stale_missing_or_odd_locations_are_unknown(self):
        odd = (None, {}, {"location": None}, {"location": "home"}, {"location": {"lat": 10.0}}, north(0, age=athome.FRESH_S + 1),
               north(0, age=-600), north(0, ts=None), north(0, lat="x"), north(0, lat=float("nan")), north(0, lon=900))
        for report in odd:
            with self.subTest(report=report):
                self.assertEqual(self.state(report), "unknown")

    def test_without_a_home_nothing_is_home(self):
        for value in ("", "here", "10.0", "10.0,20.0,30.0", "100.0,20.0"):
            with self.subTest(value=value), mock.patch.dict("os.environ", {athome.KEY: value}):
                self.assertEqual(self.state(north(0)), "unknown")


class LookCase(Set):
    def look(self, report, desk=False):
        athome._last.clear()
        with mock.patch.object(status, "ask_phone", return_value=(report, NOW)) as self.asked, \
                mock.patch.object(checkins, "at_desk", return_value=desk) as self.desk:
            return athome.look(NOW)

    def test_the_phone_decides_and_the_desk_only_when_it_cannot(self):
        self.assertEqual(self.look(north(0))["state"], "home")
        self.assertEqual(self.look(north(5000), desk=True)["state"], "away")
        self.desk.assert_not_called()
        self.assertEqual(self.look(north(0, age=3600), desk=True)["state"], "home")
        self.assertEqual(self.look(north(0, age=3600))["state"], "unknown")
        self.assertEqual(self.look(None)["state"], "unknown")

    def test_no_coordinates_leave_it(self):
        with self.assertLogs("hub.athome", "INFO") as logs:
            found = self.look(north(5000))
        self.assertNotRegex(json.dumps(found["why"]) + " ".join(logs.output), r"\d\.\d")

    def test_one_answer_serves_several_due_together(self):
        with mock.patch.object(status, "ask_phone", return_value=(north(0, now=time.time()), 1.0)) as asked:
            self.assertEqual([athome.look()["state"], athome.look()["state"]], ["home", "home"])
        asked.assert_called_once()

    def test_a_desk_that_cannot_be_read_is_not_home(self):
        with mock.patch.object(status, "ask_phone", return_value=(None, 0.0)), \
                mock.patch.object(checkins, "at_desk", side_effect=RuntimeError("no ssh")), self.assertLogs("hub.athome", "ERROR"):
            self.assertEqual(athome.look(NOW)["state"], "unknown")


class DeskCase(Set):
    def at_desk(self, screen="unlocked", lines=(), touched=0.0):
        with mock.patch("hub.lockguard.screen", return_value=screen), \
                mock.patch("hub.parts.desktop.waiting.desk_lines", return_value=list(lines)), \
                mock.patch.object(proactive, "config", return_value={"active_min": 5}), \
                mock.patch.object(checkins, "last_touch", return_value=touched):
            return checkins.at_desk(NOW)

    def test_recent_signs_of_him_count_and_old_ones_do_not(self):
        self.assertTrue(self.at_desk(lines=[NOW - 900, NOW - 60]))
        self.assertTrue(self.at_desk(touched=NOW - 30))
        for case in ({}, {"lines": [NOW - 1200]}, {"touched": NOW - 900}, {"screen": "locked", "touched": NOW - 5},
                     {"screen": "unknown", "lines": [NOW - 5]}):
            with self.subTest(case=case):
                self.assertFalse(self.at_desk(**case))

    def test_a_touch_counts_whichever_loop_saw_it(self):
        loops = (proactive._loop, "desk"), (checkins._loop, "desk"), (checkins._loop, "eyes")
        for loop, name in loops:
            with self.subTest(name=name), mock.patch.object(loop, name, deskbox.Desk(moved_at=NOW - 7)):
                self.assertEqual(checkins.last_touch(), NOW - 7)


class AskPhoneCase(unittest.TestCase):
    def test_a_phone_that_stays_silent_leaves_the_old_report(self):
        clock = {"now": 1000.0}
        with mock.patch.object(status.urllib.request, "urlopen"), \
                mock.patch.object(status.time, "time", side_effect=lambda: clock["now"]), \
                mock.patch.object(status.time, "sleep", side_effect=lambda s: clock.update(now=clock["now"] + s)), \
                mock.patch.object(status, "_stored_phone", return_value=({"old": 1}, 5.0)):
            self.assertEqual(status.ask_phone(15), ({"old": 1}, 5.0))
        self.assertLessEqual(clock["now"] - 1000.0, 15.5)


class NotifyCase(due.ServerCase):
    def setUp(self):
        super().setUp()
        self.where = "away"
        self.looks = 0
        for name in ("look", "known"):
            patch = mock.patch.object(athome, name, side_effect=getattr(self, name))
            patch.start()
            self.addCleanup(patch.stop)

    def look(self, now=None, gap_s=0):
        self.looks += 1
        return self.known()

    def known(self, now=None, desk=None):
        return {"state": self.where, "why": "a reason"}

    def arrives(self, **more):
        with mock.patch.object(server, "publish") as publish:
            found = self.client.post("/v1/notify", headers=HEADERS,
                                     json={"text": SAID, "kind": "reminder", "client_id": CLIENT, **more}).json()
            self.client.portal.call(self.pushed)
        self.sent_events = publish.call_count
        return found

    def test_away_or_unknown_is_silent_on_every_channel(self):
        for where in ("away", "unknown"):
            self.where = where
            with self.subTest(where=where):
                found = self.arrives(home_only=True)
                self.assertEqual((found["ok"], found["held"], found["retry_s"]), (True, True, place.RETRY_S))
                self.ticks([NOON + i * 10 for i in range(4)])
                self.assertEqual((self.lines(), self.sends, self.said, self.published, self.sent_events), ([], [], [], [], 0))
                self.assertEqual(duereminders.load(self.state)["entries"], {})
                self.assertEqual(questions.pending(), [])

    def test_home_is_delivered_everywhere_and_a_repeat_asks_nothing(self):
        self.arrives(home_only=True)
        self.where = "home"
        found = self.arrives(home_only=True)
        self.assertNotIn("held", found)
        self.assertTrue(self.entry()["home_only"])
        self.assertEqual((len(self.lines()), len(self.sends)), (1, 1))
        self.ticks([NOON + i * 10 for i in range(3)])
        self.assertEqual(len(self.said), 1)
        self.where, looks = "away", self.looks
        self.assertTrue(self.arrives(home_only=True)["repeat"])
        self.assertEqual((self.looks, len(self.sends)), (looks, 1))

    def test_what_he_changes_while_the_phone_is_asked_counts(self):
        self.row.update(home_only=False)
        self.assertNotIn("held", self.arrives(home_only=True))
        self.assertEqual(len(self.sends), 1)

    def test_one_cancelled_while_the_phone_is_asked_stays_silent(self):
        self.where = "home"
        self.row.update(home_only=True, status="cancelled")
        self.assertEqual(self.arrives(home_only=True)["skipped"], "the reminder was cancelled")
        self.assertEqual((self.lines(), self.sends), ([], []))

    def test_an_ordinary_one_never_looks(self):
        self.assertNotIn("held", self.arrives())
        self.assertEqual((self.looks, len(self.sends), self.entry().get("home_only")), (0, 1, None))


class AgainCase(due.Base):
    def setUp(self):
        super().setUp()
        self.home = False
        self.looked = mock.Mock(side_effect=lambda: self.home)
        for name in ("look", "known"):
            patch = mock.patch.object(athome, name, side_effect=lambda *_, **__: {"state": "home" if self.looked() else "away", "why": ""})
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_ask_at_the_desk_waits_until_he_is_home(self):
        self.row["home_only"] = True
        self.arrive()
        duereminders.note(CLIENT, self.state, state="away")
        with mock.patch.object(deskbox, "call", side_effect=self.desk):
            self.assertIsNone(duereminders.say_again(CLIENT, NOON + 60, self.state))
            self.assertEqual((self.said, self.cards(), duereminders.bring_back(NOON + 61, self.state)), ([], [], []))
            later = NOON + 61 + duereminders.NOT_HOME_S
            self.assertEqual(len(duereminders.bring_back(later, self.state)), 1)
            self.home = True
            self.assertTrue(duereminders.say_again(CLIENT, later, self.state))
        self.assertEqual(len(self.said), 1)

    def test_the_second_ping_waits_until_he_is_home(self):
        self.row["home_only"] = True
        self.arrive()
        send = mock.AsyncMock(return_value={"state": "pending", "claimed": False})
        self.home = True
        asyncio.run(duereminders.push(CLIENT, send, self.state))
        self.home = False
        at = self.entry()["pushed"]["at"]
        asyncio.run(duereminders.ping_again(send, at + 40, self.state))
        self.assertEqual((send.await_count, self.entry()["pushed"]["state"]), (1, "queued"))
        self.home = True
        asyncio.run(duereminders.ping_again(send, at + 50, self.state))
        self.assertEqual(send.await_count, 1)
        asyncio.run(duereminders.ping_again(send, at + 200, self.state))
        self.assertEqual(send.await_count, 2)

    def test_one_answered_during_the_look_is_not_raised_again(self):
        self.row["home_only"] = True
        made = self.arrive()
        send = mock.AsyncMock(return_value={"state": "pending", "claimed": False})
        self.home = True
        asyncio.run(duereminders.push(CLIENT, send, self.state))
        at = self.entry()["pushed"]["at"]
        duereminders.note(CLIENT, self.state, state="away")

        def look():
            duereminders.note(CLIENT, self.state, answer="done")
            questions.cancel(question_id=made["question"])
            return True

        self.looked.side_effect = look
        asyncio.run(duereminders.ping_again(send, at + 40, self.state))
        self.assertEqual(send.await_count, 1)

    def test_the_ask_at_the_desk_is_not_said_when_answered_during_the_look(self):
        self.row["home_only"] = True
        self.arrive()
        duereminders.note(CLIENT, self.state, state="away")
        self.looked.side_effect = lambda: duereminders.note(CLIENT, self.state, answer="done") is not None
        with mock.patch.object(deskbox, "call", side_effect=self.desk):
            self.assertIsNone(duereminders.say_again(CLIENT, NOON + 60, self.state))
        self.assertEqual(self.said, [])

    def test_the_flag_as_it_is_now_counts(self):
        self.assertFalse(duereminders.home_only({"reminder": 31}))
        self.assertTrue(duereminders.home_only({"reminder": 31, "home_only": True}))
        self.row["home_only"] = False
        self.assertFalse(duereminders.home_only({"reminder": 31, "home_only": True}))

    def test_an_ordinary_one_is_asked_again_without_a_look(self):
        self.arrive()
        duereminders.note(CLIENT, self.state, state="away")
        with mock.patch.object(deskbox, "call", side_effect=self.desk):
            self.assertTrue(duereminders.say_again(CLIENT, NOON + 60, self.state))
        self.looked.assert_not_called()

    def test_a_snooze_keeps_the_flag(self):
        for flag, expected in ((True, {"home_only": True}), (False, {})):
            with self.subTest(flag=flag), mock.patch.object(reminders, "call", return_value="Reminder #40 set") as call:
                self.row["home_only"] = flag
                client = CLIENT if flag else CLIENT.replace("task-31", "task-32")
                made = self.arrive(client)
                asked = dict(questions.get(made["question"]), answer={"choices": [snooze.SNOOZE]})
                duereminders.answer(asked, NOON, self.state)
            self.assertEqual(call.call_args.args, ("add_reminder", {"text": "Stretch your legs.", "due": "+10m", **expected}))


class ToolCase(Set):
    def call(self, name, arguments):
        with mock.patch.object(reminders, "run", return_value={"ok": True, "message": "ok"}) as run:
            said = reminders.call(name, arguments)
        return said, run.call_args.args[0] if run.called else None

    def test_the_flag_reaches_the_cli(self):
        said, argv = self.call("add_reminder", {"text": "tea", "due": "+20m", "home_only": True})
        self.assertEqual((said, argv), ("ok", ["add", "--repeat", "none", "--home-only", "--source", "diablo", "--", "+20m", "tea"]))
        self.assertEqual(self.call("update_reminder", {"id": "#16", "home_only": True}), ("ok", ["home", "16", "on"]))
        self.assertEqual(self.call("update_reminder", {"id": 16, "home_only": False}), ("ok", ["home", "16", "off"]))

    def test_a_bad_change_never_reaches_it(self):
        for arguments in ({"id": 16}, {"id": 16, "home_only": "yes"}, {"home_only": True}):
            said, argv = self.call("update_reminder", arguments)
            self.assertEqual((said[:7], argv), ("not set", None))

    def test_a_held_single_one_has_words_in_the_panel(self):
        row = {"id": 1, "text": "tea", "repeats": "once", "next": None, "next_words": None, "home_only": True, "last_delivery": {"status": "pending"}}
        with mock.patch.object(reminders, "upcoming", return_value=[row]):
            self.assertEqual(reminders.summary()["value"], reminders.HELD)
            self.assertEqual(reminders.panel({})[0]["items"][0]["detail"], reminders.HELD)
        for other in ({**row, "home_only": False}, {**row, "last_delivery": None}, {**row, "last_delivery": {"status": "sent"}}):
            self.assertEqual(reminders._detail(other), "")

    def test_a_hub_without_a_home_says_so(self):
        with mock.patch.dict("os.environ", {athome.KEY: ""}):
            self.assertIn("does not know where home is", self.call("update_reminder", {"id": 16, "home_only": True})[0])
            self.assertEqual(self.call("update_reminder", {"id": 16, "home_only": False})[0], "ok")


if __name__ == "__main__":
    unittest.main()

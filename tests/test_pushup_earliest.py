"""No workout card comes up by itself before the earliest time of day (#754): the real daemon loop at his desk, with
only the clock, the screen and the lock faked."""

import contextlib
import datetime as dt
import io
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from hub import modules, toolcall
from hub.parts.workout import cardwords
from hub.parts.workout import workout
from test_modules import ModuleCase
from test_pushup_round import HOUR, MINUTE, Desk, RoundCase, at

EVENING = {"result": "done", "exercise": "squats", "did": 5, "reps": 5}


class EarliestCase(RoundCase):
    def desk(self, hour, answer=None, **over):
        desk = Desk(self, answer, **{"earliest": "12:00", "day_ends": 3, **over})
        desk.now = at(0, hour)
        return desk

    def clock(self, desk, hours, events=(), real=False, **over):
        """The hours of day the daemon showed a card at."""
        start = desk.now
        shown = self.run_daemon(desk, hours, events, real, **over)
        stamps = [when for when, _, _ in desk.cards] if real else [start + minutes * MINUTE for minutes in shown]
        return [(stamp - at(0, 0)) / HOUR for stamp in stamps]

    def had(self, desk, ago):
        desk.m.LOG.write_text(json.dumps({"ts": desk.now - ago * MINUTE, **EVENING}) + "\n")

    def opens_once(self, shown):
        self.assertTrue(12 <= shown[0] <= 12.2, shown)
        self.assertTrue(all(b - a >= 0.55 for a, b in zip(shown, shown[1:])), shown)


class TestWindow(EarliestCase):
    def setUp(self):
        self.d = self.desk(8)

    def opens(self, hour, **over):
        return (self.d.m.allowed_from({**self.d.m.load_config(), **over}, at(0, hour)) - at(0, 0)) / HOUR

    def test_from_the_end_of_the_day_to_the_earliest_time(self):
        self.assertEqual([self.opens(h) for h in (0.5, 2.99, 3, 7, 11.99, 12, 23)], [0.5, 2.99, 12, 12, 12, 12, 23])

    def test_a_day_that_ends_before_midnight(self):
        self.assertEqual([self.opens(h, day_ends=23) for h in (1, 11, 12, 22.5, 23.5)], [12, 12, 12, 22.5, 36])

    def test_an_earliest_time_no_later_than_the_days_end_leaves_no_quiet_hours(self):
        for earliest in ("00:00", "02:00", "03:00"):
            self.assertEqual(self.opens(8, earliest=earliest), 8)

    def test_the_setting_is_read_like_the_others(self):
        m = self.d.m
        for written, read in (('"9:30"', "09:30"), ("13", "13:00"), ("10:15:00", "10:15"), ('"noon"', "12:00"), ('"25:00"', "12:00"), ("true", "12:00")):
            m.CONFIG_FILE.write_text(f"earliest = {written}\n")
            self.assertEqual(m.load_config()["earliest"], read, written)
        m.CONFIG_FILE.write_text("")
        self.assertEqual(m.load_config()["earliest"], "12:00")

    def test_the_command_reads_and_sets_it(self):
        m, out = self.d.m, io.StringIO()
        with contextlib.redirect_stdout(out):
            m.cmd_earliest(SimpleNamespace(time="9:30"))
            m.cmd_earliest(SimpleNamespace(time=None))
        self.assertEqual(out.getvalue(), "Earliest card: 09:30\n" * 2)
        with self.assertRaises(SystemExit):
            m.cmd_earliest(SimpleNamespace(time="later"))
        self.assertEqual(m.load_config()["earliest"], "09:30")


class TestDaemonWaits(EarliestCase):
    def test_a_start_before_noon(self):
        self.opens_once(self.clock(self.desk(10.8), 4))

    def test_a_set_overdue_since_the_night_comes_once(self):
        desk = self.desk(8)
        self.had(desk, 300)
        desk.m.write_text(desk.m.NEXT_DUE, str(desk.now - 4 * HOUR))
        self.opens_once(self.clock(desk, 7))

    def test_an_unlock_before_noon(self):
        desk = self.desk(1)
        self.had(desk, 10)
        desk.away = [(at(0, 1.2), at(0, 9))]
        self.opens_once(self.clock(desk, 13))

    def test_a_sleep_that_ends_before_noon(self):
        desk = self.desk(2)
        self.had(desk, 1)
        shown = self.clock(desk, 12, [(10, lambda: setattr(desk, "now", at(0, 9.5)))])
        self.opens_once(shown)

    def test_after_midnight_cards_still_come_until_the_day_ends(self):
        desk = self.desk(0.2)
        self.had(desk, 5)
        shown = self.clock(desk, 13)
        night = [hour for hour in shown if hour < 12]
        self.assertGreaterEqual(len(night), 2)
        self.assertLess(max(night), 3)
        self.opens_once([hour for hour in shown if hour >= 12])

    def test_a_card_held_past_the_days_end_waits_for_noon(self):
        desk = self.desk(2.9)
        desk.m.write_text(desk.m.NEXT_DUE, str(desk.now + MINUTE))
        self.opens_once(self.clock(desk, 10, discord_call=lambda *_: desk.now < at(0, 3.25)))

    def test_a_card_he_asks_for_comes_at_any_hour_and_the_next_waits(self):
        desk = self.desk(9)
        shown = self.clock(desk, 4, [(10, lambda: desk.m.write_text(desk.m.TRIGGER, "1"))])
        self.assertAlmostEqual(shown[0], 9 + 10 / 60, delta=0.02)
        self.opens_once(shown[1:])

    def test_the_challenge_waits_too_and_still_fits_its_target(self):
        desk = self.desk(8, mode="challenge", challenge_start="2026-03-01", stretching=False)
        desk.m.write_text(desk.m.SEEN_CHALLENGE, "")
        shown = self.clock(desk, 19, real=True)
        self.assertTrue(12 <= shown[0] <= 12.2, shown[:3])
        self.assertLess(max(shown), 27)
        self.assertEqual(desk.m.challenge(desk.m.load_config(), desk.m.read_log(), at(0, 26.9))["left"], 0)

    def test_a_rest_days_stretches_wait_too(self):
        desk = self.desk(8, split=dict.fromkeys(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), "rest"))
        shown = self.clock(desk, 6, real=True)
        self.opens_once(shown)
        self.assertTrue(all(offer[0].get("stretch") for _, offer, _ in desk.cards))

    def test_a_changed_time_moves_the_next_card_without_a_restart(self):
        def to(when):
            return lambda: desk.m.save_config({**desk.m.load_config(), "earliest": when})

        desk = self.desk(9)
        self.assertTrue(10 <= self.clock(desk, 2, [(5, to("10:00"))])[0] <= 10.2)
        desk = self.desk(9)
        self.assertTrue(14 <= self.clock(desk, 6, [(5, to("14:00"))])[0] <= 14.2)

    def test_starting_the_challenge_in_the_morning_says_noon(self):
        desk, out = self.desk(9), io.StringIO()
        with contextlib.redirect_stdout(out):
            desk.m.cmd_challenge(SimpleNamespace(action="start", over=False, value=None))
        self.assertIn("Next set at 12:00.", out.getvalue())
        self.assertEqual(desk.m.read_float(desk.m.NEXT_DUE), at(0, 12))


class TestSnoozes(EarliestCase):
    def snoozing(self, hour, minutes, sets=1):
        """A desk where the first card is snoozed and every later one is done."""
        def answer(offer, desk):
            if not desk.cards:
                return {"result": "snooze", "minutes": minutes, "exercise": offer[0]["exercise"]}
            return {"result": "done", "did": offer[0]["goal"], "exercise": offer[0]["exercise"]}

        desk = self.desk(hour, answer, sets=sets, stretching=False)
        desk.m.write_text(desk.m.NEXT_DUE, str(desk.now + MINUTE))
        self.had(desk, 30)
        return desk

    def test_one_that_ends_before_noon_comes_back_at_noon(self):
        desk = self.snoozing(2.8, 30)
        shown = self.clock(desk, 10.5, real=True)
        self.assertLess(shown[0], 3)
        self.opens_once(shown[1:])
        self.assertEqual(desk.bubbles, [])
        self.assertEqual({e["result"] for e in desk.m.read_log()}, {"done"})

    def test_one_that_ends_in_time_comes_back_as_he_said(self):
        shown = self.clock(self.snoozing(1, 30), 1, real=True)
        self.assertAlmostEqual(shown[1] - shown[0], 0.5, delta=0.02)

    def test_one_on_a_card_he_asked_for_comes_back_as_he_said(self):
        desk = self.snoozing(9, 10)
        shown = self.clock(desk, 3.5, [(2, lambda: desk.m.write_text(desk.m.TRIGGER, "1"))], real=True)
        self.assertAlmostEqual(shown[1] - shown[0], 1 / 6, delta=0.02)
        self.opens_once(shown[2:])

    def test_a_snoozed_rest_that_ends_before_noon_ends_the_session(self):
        desk = self.desk(2.8, sets=3, stretching=False)
        desk.m.write_text(desk.m.NEXT_DUE, str(desk.now + MINUTE))
        self.had(desk, 30)
        overlay = desk.m.overlay

        def snoozed(args, env=None, stop=None):
            if "--rest-for" in args and len(desk.cards) == 1 and not desk.bubbles:
                desk.bubbles.append(args)
                return json.dumps({"result": "snooze", "minutes": 30})
            return overlay(args, env, stop)

        desk.m.overlay = snoozed
        shown = self.clock(desk, 9.5, real=True)
        self.assertLess(shown[0], 3)
        self.assertGreaterEqual(shown[1], 12)

    def test_a_card_sent_aside_for_a_game_comes_back_unless_he_snoozes_it(self):
        desk = self.desk(2.95)
        m = desk.m

        def aside():
            return m.step_aside({"way": "match"}, None, None, m.load_config(), "squats", [], {"pause": 0, "match": 0})

        with mock.patch.object(m, "wake_game", lambda *_: None):
            self.assertEqual(aside(), [])
            m.overlay = lambda *_a, **_k: json.dumps({"result": "snooze", "minutes": 30})
            self.assertEqual(aside(), m.LATER)

    def test_a_restart_or_a_new_spacing_in_the_night_keeps_it_put_off(self):
        desk = self.desk(2.1)
        self.had(desk, 120)
        desk.m.write_text(desk.m.NEXT_DUE, str(at(0, 12)))
        shown = self.clock(desk, 10.5, [(5, lambda: desk.m.save_config({**desk.m.load_config(), "session_every_max": 50}))])
        self.opens_once(shown)

    def test_a_rest_snoozed_into_them_brings_no_card_that_night(self):
        desk = self.desk(1.1, sets=3, stretching=False)
        desk.m.write_text(desk.m.NEXT_DUE, str(desk.now + MINUTE))
        self.had(desk, 30)
        overlay = desk.m.overlay

        def snoozed(args, env=None, stop=None):
            if "--rest-for" in args and len(desk.cards) == 1:
                return json.dumps({"result": "snooze", "minutes": 120})
            return overlay(args, env, stop)

        desk.m.overlay = snoozed
        shown = self.clock(desk, 11.2, real=True)
        self.assertLess(shown[0], 2)
        self.assertGreaterEqual(shown[1], 12)

    def test_what_he_hears_names_the_time_it_comes_back(self):
        self.assertEqual(cardwords.spoken({"said": "snoozed", "m": 30, "back_at": "12:00"}), "Snoozed. Back at 12:00.")
        self.assertEqual(cardwords.spoken({"said": "snoozed", "m": 30}), "Snoozed. Back in 30 minutes.")


class TestByVoice(ModuleCase):
    def put(self, **over):
        (self.state / "overview.json").write_text(json.dumps({"schema": 1, "generated": 1, "day_ends": 3, "plan": {"goals": ["core"]}, **over}))

    def test_the_hub_reads_and_changes_it(self):
        self.put(earliest="12:00")
        self.assertIn("no card by itself before: 12:00", toolcall.run("workout_config", {}))
        self.assertIn("no card by itself before 10:30", toolcall.run("workout_config", {"earliest": "10:30"}))
        self.assertEqual([e["earliest"] for e in workout.inbox_lines() if e["result"] == "config"], ["10:30"])
        self.assertIn("not updated", toolcall.run("workout_config", {"earliest": "lunch"}))
        self.assertEqual(len(workout.inbox_lines()), 1)

    def test_a_planned_session_is_never_earlier(self):
        now = dt.datetime(2026, 3, 2, 7).timestamp()
        self.put()
        self.assertTrue(any(slot["at"][11:] < "12:00" for slot in workout.plan_slots(now, 3)))
        for earliest in ("12:00", "21:30"):
            self.put(earliest=earliest)
            slots = workout.plan_slots(now, 3)
            self.assertEqual(len({slot["at"][:10] for slot in slots}), 3)
            self.assertTrue(all(slot["at"][11:] >= earliest for slot in slots), slots)
            times = [dt.datetime.fromisoformat(slot["at"]) for slot in slots]
            self.assertTrue(all(b - a >= dt.timedelta(hours=1) for a, b in zip(times, times[1:])), slots)

    def test_the_pace_counts_from_the_earliest_time(self):
        day = dt.datetime(2026, 3, 2)
        goal = {"done": 0, "target": 100, "deadline": (day + dt.timedelta(hours=27)).timestamp()}
        for hour, said in ((12, "100 to go"), (19.5, "50 behind pace, 100 to go")):
            now = (day + dt.timedelta(hours=hour)).timestamp()
            self.assertEqual(workout.pace(goal, 0, now, "2026-03-02", "12:00"), said)


class TestInbox(EarliestCase):
    def test_a_change_from_the_hub_lands_and_a_broken_one_does_not(self):
        m = self.desk(9).m
        line = m.inbox_entry({"result": "config", "ts": at(0, 8), "earliest": "10:30"}, at(0, 9))
        m.apply_inbox_config([line, {"result": "config", "ts": at(0, 8.5), "earliest": "soon"}])
        self.assertEqual(m.load_config()["earliest"], "10:30")


if __name__ == "__main__":
    unittest.main()

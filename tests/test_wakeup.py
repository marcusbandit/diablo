import asyncio
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, devices, duty, server, settings
from hub.parts.phone import wakeup

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
ZONE = ZoneInfo("Europe/Berlin")
CFG = {"enabled": True, "time": "", "min_sleep_h": 7.5, "latest": "14:00", "escalate_min": 15, "recheck_min": 5,
       "look_min": 10, "still_min": 45, "night_from": "21:00", "lights_off": True, "hold": True, "playlist": ""}
WAKE_TEXT = "Good morning! It's 11:00, time to get up. Open the curtains and tell me if you woke up by yourself."
LIGHTS_TEXT = "Lights out. Finish the chapter and put the phone down, so you wake fresh by 11:00."


def at(day, hour, minute=0):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=ZONE)


def ts(day, hour, minute=0):
    return at(day, hour, minute).timestamp()


def front(screen_on=False):
    return {"screen_on": screen_on, "package": "", "label": "", "since": None}


def night(day=20):
    return wakeup.span(at(day, 10), dt.time(11, 0), CFG, dt.time(2, 0))


class WakeTextCase(unittest.TestCase):
    def test_the_morning_reminder_is_a_wake_reminder(self):
        self.assertTrue(wakeup.is_wake_text(WAKE_TEXT))
        self.assertTrue(wakeup.is_wake_text("Wake up, sir"))

    def test_bedtime_reminders_that_mention_waking_are_not(self):
        self.assertFalse(wakeup.is_wake_text(LIGHTS_TEXT))
        self.assertFalse(wakeup.is_wake_text("Time to get ready for bed: screens off, teeth, then into bed."))
        self.assertFalse(wakeup.is_wake_text("Pogo hop time, sir. Tell me when you're done."))

    def test_the_wake_time_follows_the_daily_reminder(self):
        rows = [{"id": 45, "text": WAKE_TEXT, "recurrence": "daily", "next_local": "2026-12-20T10:30"},
                {"id": 39, "text": LIGHTS_TEXT, "recurrence": "daily", "next_local": "2026-12-20T02:00"},
                {"id": 7, "text": "Wake up", "recurrence": "none", "next_local": "2026-12-20T08:00"}]
        self.assertEqual(wakeup.wake_from(rows), (dt.time(10, 30), 45))
        self.assertIsNone(wakeup.wake_from(rows[1:]))

    def test_the_wake_reminder_is_known_by_its_id(self):
        self.assertTrue(wakeup.is_wake("remind-task-45-1-1", "anything", 45))
        self.assertFalse(wakeup.is_wake("remind-task-12-1-1", "Get up and stretch", 45))
        self.assertTrue(wakeup.is_wake("remind-task-12-1-1", "Get up and stretch", None))


class SpanCase(unittest.TestCase):
    def test_the_evening_belongs_to_the_next_morning(self):
        found = wakeup.span(at(19, 23), dt.time(11, 0), CFG)
        self.assertEqual(found["key"], "2026-12-20")
        self.assertEqual(found["wake"], at(20, 11))
        self.assertEqual(found["latest"], at(20, 14))
        self.assertEqual(found["end"], at(20, 16))

    def test_bed_is_an_hour_before_lights_out(self):
        self.assertEqual(wakeup.span(at(19, 23), dt.time(11, 0), CFG, dt.time(2, 0))["bed"], at(20, 1))
        self.assertEqual(wakeup.span(at(19, 23), dt.time(11, 0), CFG, dt.time(23, 30))["bed"], at(19, 22, 30))
        self.assertEqual(wakeup.span(at(19, 23), dt.time(11, 0), CFG)["bed"], at(19, 21))

    def test_the_afternoon_is_no_night(self):
        self.assertIsNone(wakeup.span(at(20, 17), dt.time(11, 0), CFG))
        self.assertIsNotNone(wakeup.span(at(20, 15), dt.time(11, 0), CFG))


class JudgeCase(unittest.TestCase):
    def judge(self, now, home="home", phone=None, signs=(), quiet=0):
        return wakeup.judge({"home": home, "phone": phone, "signs": list(signs), "quiet_until": quiet}, now, CFG)

    def test_asleep_at_home_with_the_screen_off_and_no_sign_since_the_night(self):
        found = self.judge(ts(20, 11), phone=front(), signs=[ts(20, 2, 30), ts(19, 23)])
        self.assertEqual(found["state"], wakeup.ASLEEP)
        self.assertAlmostEqual(found["slept_s"], 8.5 * 3600)

    def test_a_screen_on_is_awake(self):
        found = self.judge(ts(20, 11), phone=front(True), signs=[ts(20, 2, 30)])
        self.assertEqual(found["state"], wakeup.AWAKE)

    def test_a_screen_the_routine_lit_itself_is_no_sign(self):
        found = self.judge(ts(20, 11), phone=front(True), signs=[ts(20, 2, 30)], quiet=ts(20, 11, 3))
        self.assertEqual(found["state"], wakeup.ASLEEP)

    def test_a_ringing_alarm_is_no_sign(self):
        clock = dict(front(True), package="com.google.android.deskclock", label="Clock")
        self.assertEqual(self.judge(ts(20, 11), phone=clock, signs=[ts(20, 2, 30)])["state"], wakeup.ASLEEP)

    def test_a_recent_sign_is_awake(self):
        found = self.judge(ts(20, 11), phone=front(), signs=[ts(20, 10, 40)])
        self.assertEqual(found["state"], wakeup.AWAKE)

    def test_a_phone_that_does_not_answer_is_unknown(self):
        found = self.judge(ts(20, 11), phone=None, signs=[ts(20, 2, 30)])
        self.assertEqual(found["state"], wakeup.UNKNOWN)

    def test_home_unknown_is_unknown(self):
        found = self.judge(ts(20, 11), home="unknown", phone=front(), signs=[ts(20, 2, 30)])
        self.assertEqual(found["state"], wakeup.UNKNOWN)

    def test_no_sign_of_him_for_a_day_is_stale(self):
        found = self.judge(ts(20, 11), phone=front(), signs=[ts(19, 1)])
        self.assertEqual(found["state"], wakeup.UNKNOWN)
        self.assertEqual(self.judge(ts(20, 11), phone=front())["state"], wakeup.UNKNOWN)

    def test_away_is_away(self):
        found = self.judge(ts(20, 11), home="away", phone=front(), signs=[ts(20, 2, 30)])
        self.assertEqual(found["state"], wakeup.AWAY)


class PlanCase(unittest.TestCase):
    def asleep(self, now, slept_h):
        return {"state": wakeup.ASLEEP, "slept_s": slept_h * 3600, "onset": now - slept_h * 3600, "why": ""}

    def test_nothing_before_the_wake_time(self):
        self.assertEqual(wakeup.plan({}, self.asleep(ts(20, 10), 9), ts(20, 10), night(), CFG), "wait")

    def test_awake_at_the_wake_time_is_on_his_own(self):
        look = {"state": wakeup.AWAKE, "slept_s": None, "onset": ts(20, 10, 50), "why": ""}
        self.assertEqual(wakeup.plan({}, look, ts(20, 11), night(), CFG), "on_own")

    def test_asleep_with_enough_sleep_turns_the_lights_on(self):
        self.assertEqual(wakeup.plan({}, self.asleep(ts(20, 11), 8), ts(20, 11), night(), CFG), "lights")

    def test_not_enough_sleep_waits(self):
        self.assertEqual(wakeup.plan({}, self.asleep(ts(20, 11), 6), ts(20, 11), night(), CFG), "wait")

    def test_the_latest_wake_wakes_him_whatever_he_slept(self):
        self.assertEqual(wakeup.plan({}, self.asleep(ts(20, 14), 4), ts(20, 14), night(), CFG), "lights")

    def test_fifteen_minutes_after_the_lights_the_phone_plays(self):
        morning = {"lights_at": ts(20, 11)}
        self.assertEqual(wakeup.plan(morning, self.asleep(ts(20, 11, 10), 8), ts(20, 11, 10), night(), CFG), "brighten")
        self.assertEqual(wakeup.plan(morning, self.asleep(ts(20, 11, 15), 8), ts(20, 11, 15), night(), CFG), "soft_wake")
        morning["soft_at"] = ts(20, 11, 15)
        self.assertEqual(wakeup.plan(morning, self.asleep(ts(20, 11, 20), 8), ts(20, 11, 20), night(), CFG), "brighten")

    def test_up_after_the_lights_is_woken(self):
        look = {"state": wakeup.AWAKE, "slept_s": None, "onset": ts(20, 11, 7), "why": ""}
        self.assertEqual(wakeup.plan({"lights_at": ts(20, 11)}, look, ts(20, 11, 10), night(), CFG), "woken")

    def test_stale_data_never_wakes_him(self):
        look = {"state": wakeup.UNKNOWN, "slept_s": None, "onset": None, "why": "his phone did not answer"}
        self.assertEqual(wakeup.plan({}, look, ts(20, 14), night(), CFG), "stale")

    def test_the_light_grows_brighter(self):
        morning = {"lights_at": ts(20, 11)}
        self.assertEqual(wakeup.level_for(morning, ts(20, 11), CFG), wakeup.LEVEL_START)
        self.assertEqual(wakeup.level_for(morning, ts(20, 11, 10), CFG), wakeup.LEVEL_START + 2 * wakeup.LEVEL_STEP)
        self.assertEqual(wakeup.level_for(morning, ts(20, 13), CFG), wakeup.LEVEL_MAX)

    def test_the_alarm_is_set_at_least_a_minute_ahead(self):
        for second in (0, 30, 58):
            now = ts(20, 11, 15) + second
            ahead = wakeup.alarm_moment(now).timestamp() - now
            self.assertGreaterEqual(ahead, 60)
            self.assertLessEqual(ahead, 120)

    def test_the_grace_outlasts_the_next_look(self):
        self.assertGreater(wakeup.own_grace(ts(20, 11, 15), CFG), ts(20, 11, 20) + wakeup.RING_S)


class NightOffCase(unittest.TestCase):
    def test_asleep_at_night_with_a_lamp_on(self):
        look = {"state": wakeup.ASLEEP}
        self.assertTrue(wakeup.night_off(look, True, ts(20, 4), night(), CFG))
        self.assertFalse(wakeup.night_off(look, False, ts(20, 4), night(), CFG))
        self.assertFalse(wakeup.night_off({"state": wakeup.AWAKE}, True, ts(20, 4), night(), CFG))
        self.assertFalse(wakeup.night_off({"state": wakeup.UNKNOWN}, True, ts(20, 4), night(), CFG))
        self.assertFalse(wakeup.night_off(look, True, ts(20, 11, 30), night(), CFG))
        self.assertFalse(wakeup.night_off(look, True, ts(19, 22), night(), CFG))
        self.assertFalse(wakeup.night_off(look, True, ts(20, 4), night(), dict(CFG, lights_off=False)))


class HoldCase(unittest.TestCase):
    def look(self, state, now):
        return {"state": state, "at": now - 60}

    def decide(self, text, state, now, morning=None, cfg=CFG, wake=None, span=True, look=True):
        wake = wakeup.is_wake_text(text) if wake is None else wake
        found = self.look(state, now) if look else None
        return wakeup.hold_decision(wake, text, found, morning or {}, now, cfg, night() if span else None)

    def test_a_reminder_due_while_asleep_is_held(self):
        self.assertEqual(self.decide("Pogo hop time", wakeup.ASLEEP, ts(20, 10)), "hold")

    def test_awake_or_unknown_delivers(self):
        for state in (wakeup.AWAKE, wakeup.UNKNOWN, wakeup.AWAY):
            self.assertEqual(self.decide("Pogo hop time", state, ts(20, 10)), "deliver")

    def test_an_old_look_does_not_hold(self):
        now = ts(20, 10)
        old = {"state": wakeup.ASLEEP, "at": now - 3600}
        self.assertEqual(wakeup.hold_decision(False, "Pogo hop time", old, {}, now, CFG, night()), "deliver")
        self.assertEqual(self.decide("Pogo hop time", wakeup.ASLEEP, now, look=False), "deliver")

    def test_nothing_is_held_in_the_evening_before_bed(self):
        self.assertEqual(self.decide("Pogo hop time", wakeup.ASLEEP, ts(19, 22)), "deliver")

    def test_nothing_is_held_outside_the_night(self):
        self.assertEqual(self.decide("Pogo hop time", wakeup.ASLEEP, ts(20, 10), span=False), "deliver")

    def test_a_bedtime_reminder_while_asleep_is_dropped(self):
        self.assertEqual(self.decide(LIGHTS_TEXT, wakeup.ASLEEP, ts(20, 2)), "drop")

    def test_holding_can_be_switched_off(self):
        self.assertEqual(self.decide("Pogo hop time", wakeup.ASLEEP, ts(20, 10), cfg=dict(CFG, hold=False)), "deliver")

    def test_the_wake_reminder_is_dropped_when_he_is_up_on_his_own(self):
        self.assertEqual(self.decide(WAKE_TEXT, wakeup.AWAKE, ts(20, 11)), "drop")
        self.assertEqual(self.decide(WAKE_TEXT, wakeup.AWAKE, ts(20, 11), morning={"on_own": True}, look=False), "drop")

    def test_the_wake_reminder_waits_until_he_is_up(self):
        now = ts(20, 11)
        self.assertEqual(self.decide(WAKE_TEXT, wakeup.ASLEEP, now), "hold")
        morning = {"lights_at": now - 60}
        self.assertEqual(self.decide(WAKE_TEXT, wakeup.AWAKE, now, morning=morning), "hold")
        morning["woke_at"] = now
        self.assertEqual(self.decide(WAKE_TEXT, wakeup.AWAKE, now, morning=morning), "deliver")

    def test_the_wake_reminder_goes_as_before_when_nothing_is_known(self):
        now = ts(20, 11)
        self.assertEqual(self.decide(WAKE_TEXT, wakeup.ASLEEP, now, look=False), "deliver")
        self.assertEqual(self.decide(WAKE_TEXT, wakeup.UNKNOWN, now, morning={"lights_at": now - 60}), "deliver")

    def test_another_get_up_reminder_is_an_ordinary_one(self):
        self.assertEqual(self.decide("Get up and stretch", wakeup.AWAKE, ts(20, 13), wake=False), "deliver")

    def test_the_routine_off_delivers_everything(self):
        cfg = dict(CFG, enabled=False)
        self.assertEqual(self.decide(WAKE_TEXT, wakeup.ASLEEP, ts(20, 11), cfg=cfg), "deliver")


class Fake:
    def __init__(self, tmp):
        self.screen = False
        self.answer = True
        self.home = "home"
        self.signs = [ts(20, 2, 30)]
        self.lamps = False
        self.sent = []
        self.switched = []
        self.released = []
        self.opens = True
        self.switch_ok = True
        self.release_answer = {"ok": True}

    async def send(self, spec):
        self.sent.append(spec)
        if spec["op"] == "front":
            if not self.answer:
                return {"state": "pending"}
            return {"state": "done", "detail": '{"screen_on": %s}' % ("true" if self.screen else "false")}
        if spec["op"] == "activity":
            return {"state": "done", "detail": "opened in Music" if self.opens else "waits as a notification"}
        return {"state": "done", "detail": "ok"}

    async def release(self, item):
        self.released.append(item)
        if isinstance(self.release_answer, Exception):
            raise self.release_answer
        return self.release_answer

    def switch(self, action, level=None):
        self.switched.append((action, level))
        if action == "off" and self.switch_ok:
            self.lamps = False
        return self.switch_ok, "done"


class LoopCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for key in ("wake.routine", "wake.time", "wake.playlist", "wake.lights_off", "wake.hold_reminders"):
            settings.set_setting(key, settings.DEFAULTS[key])
        settings.set_setting("wake.time", "11:00")
        self.fake = Fake(self.tmp)

        async def nap(_):
            return None

        self.loop = wakeup.Loop(self.fake.send, self.fake.release, path=Path(self.tmp.name) / "wake.json",
                                rows=lambda: [{"id": 45, "text": WAKE_TEXT, "recurrence": "daily",
                                               "next_local": "2026-12-20T11:00"},
                                              {"id": 39, "text": LIGHTS_TEXT, "recurrence": "daily",
                                               "next_local": "2026-12-20T02:00"}], signs=lambda now, since: [s for s in self.fake.signs if since <= s <= now],
                                home=lambda: self.fake.home, lamps=lambda: self.fake.lamps, switch=self.fake.switch,
                                sleep=nap)

    def tick(self, now):
        return asyncio.run(self.loop.tick(now))

    def test_lamps_go_off_once_he_sleeps_at_home(self):
        self.fake.lamps = True
        self.tick(ts(20, 4))
        self.assertEqual(self.fake.switched, [("off", None)])

    def test_lamps_stay_on_in_the_evening_before_bed(self):
        self.fake.lamps = True
        self.fake.signs = [ts(19, 21)]
        self.tick(ts(19, 23))
        self.assertEqual(self.fake.switched, [])

    def test_lamps_that_did_not_go_off_are_not_taken_for_him(self):
        self.fake.lamps = True
        self.fake.switch_ok = False
        self.tick(ts(20, 4))
        self.tick(ts(20, 4, 10))
        self.assertEqual(self.fake.switched, [("off", None), ("off", None)])
        self.assertEqual(self.loop.state()["look"]["state"], wakeup.ASLEEP)

    def test_lamps_stay_while_he_is_up(self):
        self.fake.lamps = True
        self.fake.screen = True
        self.tick(ts(20, 4))
        self.assertEqual(self.fake.switched, [])

    def test_a_lamp_he_switches_on_again_is_left_on(self):
        self.fake.lamps = True
        self.tick(ts(20, 4))
        self.fake.lamps = True
        self.tick(ts(20, 4, 10))
        self.tick(ts(20, 4, 20))
        self.assertEqual(self.fake.switched, [("off", None)])

    def test_the_whole_morning_lights_then_playlist_then_up(self):
        settings.set_setting("wake.playlist", "https://music.example.com/playlist/1")
        self.tick(ts(20, 11))
        self.assertEqual(self.fake.switched, [("on", wakeup.LEVEL_START)])
        held = self.loop.intercept("remind-task-45-1-1", WAKE_TEXT, now=ts(20, 11, 1))
        self.assertEqual(held, "hold")
        self.tick(ts(20, 11, 5))
        self.tick(ts(20, 11, 15))
        ops = [s["op"] for s in self.fake.sent]
        self.assertIn("media_key", ops)
        self.assertTrue(any(s.get("data") == "https://music.example.com/playlist/1" for s in self.fake.sent))
        self.assertEqual(self.fake.released, [])
        self.fake.signs.append(ts(20, 11, 18))
        self.tick(ts(20, 11, 20))
        self.assertEqual([r["client_id"] for r in self.fake.released], ["remind-task-45-1-1"])
        morning = self.loop.state()["morning"]
        self.assertFalse(morning["on_own"])
        self.assertEqual(morning["woke_at"], ts(20, 11, 18))

    def test_without_a_playlist_an_alarm_rings(self):
        self.tick(ts(20, 11))
        self.tick(ts(20, 11, 15))
        alarm = [s for s in self.fake.sent if s.get("action") == "android.intent.action.SET_ALARM"]
        self.assertEqual(len(alarm), 1)

    def test_a_phone_that_cannot_open_gets_a_notification(self):
        self.fake.opens = False
        self.tick(ts(20, 11))
        self.tick(ts(20, 11, 15))
        self.assertEqual(self.fake.sent[-1]["op"], "notify")

    def test_up_on_his_own_says_nothing(self):
        self.fake.signs.append(ts(20, 10, 40))
        self.tick(ts(20, 11))
        self.assertEqual(self.fake.switched, [])
        self.assertEqual(self.loop.intercept("remind-task-45-1-1", WAKE_TEXT, now=ts(20, 11, 1)), "drop")
        morning = self.loop.state()["morning"]
        self.assertTrue(morning["on_own"])
        self.assertEqual(morning["woke_at"], ts(20, 10, 40))

    def test_too_little_sleep_waits_and_looks_again(self):
        self.fake.signs = [ts(20, 6)]
        self.tick(ts(20, 11))
        self.assertEqual(self.fake.switched, [])
        self.tick(ts(20, 13, 30))
        self.assertEqual(self.fake.switched, [("on", wakeup.LEVEL_START)])

    def test_stale_data_does_not_wake_him(self):
        self.fake.answer = False
        self.tick(ts(20, 11))
        self.tick(ts(20, 14))
        self.assertEqual(self.fake.switched, [])
        self.assertIn("stale", self.loop.state()["morning"])

    def test_held_reminders_go_out_once_he_is_up(self):
        self.tick(ts(20, 9))
        self.assertEqual(self.loop.intercept("remind-task-16-1-1", "Pogo hop time", now=ts(20, 9, 5)), "hold")
        self.tick(ts(20, 9, 10))
        self.assertEqual(self.fake.released, [])
        self.fake.screen = True
        self.tick(ts(20, 9, 20))
        self.assertEqual([r["client_id"] for r in self.fake.released], ["remind-task-16-1-1"])

    def test_a_reminder_while_awake_is_delivered(self):
        self.fake.screen = True
        self.tick(ts(20, 9))
        self.assertEqual(self.loop.intercept("remind-task-16-1-1", "Pogo hop time", now=ts(20, 9, 5)), "deliver")

    def test_a_failed_release_is_kept_for_later(self):
        self.tick(ts(20, 9))
        self.loop.intercept("remind-task-16-1-1", "Pogo hop time", now=ts(20, 9, 5))
        self.fake.release_answer = RuntimeError("hub busy")
        self.fake.screen = True
        self.tick(ts(20, 9, 10))
        self.assertEqual(len(self.loop.state()["held"]), 1)
        self.fake.release_answer = {"ok": True}
        self.tick(ts(20, 9, 20))
        self.assertEqual(self.loop.state()["held"], [])
        self.assertEqual(len(self.fake.released), 2)

    def test_a_home_only_reminder_that_finds_him_out_waits(self):
        self.tick(ts(20, 9))
        self.loop.intercept("remind-task-16-1-1", "Pogo hop time", home_only=True, now=ts(20, 9, 5))
        self.fake.release_answer = {"ok": True, "held": True, "retry_s": 300}
        self.fake.home = "away"
        self.tick(ts(20, 9, 10))
        held = self.loop.state()["held"]
        self.assertEqual(len(held), 1)
        self.assertEqual(held[0]["retry_at"], ts(20, 9, 15))
        self.assertTrue(held[0]["home_only"])

    def test_a_reminder_held_while_a_look_runs_is_kept(self):
        original = self.fake.send

        async def send(spec):
            if spec["op"] == "front":
                self.loop.intercept("remind-task-16-1-1", "Pogo hop time", now=ts(20, 9, 10))
            return await original(spec)

        self.tick(ts(20, 9))
        self.loop.send = send
        self.tick(ts(20, 9, 10))
        self.assertEqual([h["client_id"] for h in self.loop.state()["held"]], ["remind-task-16-1-1"])

    def test_the_wake_reminder_dropped_during_a_look_stays_dropped(self):
        original = self.fake.send
        self.fake.signs.append(ts(20, 10, 40))

        async def send(spec):
            if spec["op"] == "front":
                self.loop.intercept("remind-task-45-1-1", WAKE_TEXT, now=ts(20, 11))
            return await original(spec)

        self.tick(ts(20, 10, 45))
        self.loop.send = send
        self.tick(ts(20, 11))
        self.assertEqual(self.loop.state()["morning"]["dropped"], "remind-task-45-1-1")

    def test_the_routine_off_releases_what_it_held(self):
        self.tick(ts(20, 9))
        self.loop.intercept("remind-task-16-1-1", "Pogo hop time", now=ts(20, 9, 5))
        settings.set_setting("wake.routine", "off")
        self.tick(ts(20, 9, 6))
        self.assertEqual(len(self.fake.released), 1)


class NotifyCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices, duty):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)

    def test_a_held_reminder_is_answered_as_sent_and_not_stored(self):
        with mock.patch.object(wakeup, "intercept", return_value="hold"), mock.patch.object(server, "publish"):
            found = self.client.post("/v1/notify", headers=HEADERS, json={
                "text": "Pogo hop time", "kind": "reminder", "client_id": "remind-task-16-1-1"}).json()
        self.assertTrue(found["ok"])
        self.assertTrue(found["asleep"])
        self.assertNotIn("held", found)
        self.assertEqual(db.get_messages(10), [])

    def test_a_dropped_wake_reminder_is_skipped(self):
        with mock.patch.object(wakeup, "intercept", return_value="drop"), mock.patch.object(server, "publish"):
            found = self.client.post("/v1/notify", headers=HEADERS, json={
                "text": WAKE_TEXT, "kind": "reminder", "client_id": "remind-task-45-1-1"}).json()
        self.assertEqual(found["skipped"], "he was already up")
        self.assertEqual(db.get_messages(10), [])


if __name__ == "__main__":
    unittest.main()

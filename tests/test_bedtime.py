import asyncio
import datetime as dt
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import athome, db, devices, duty, events, server, settings
from hub.parts.phone import bedtime
from hub.parts.phone import phone

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
ZONE = ZoneInfo("Europe/Berlin")
CFG = {"enabled": True, "browsers": True, "after_min": 15, "again_min": 20, "poll_min": 3, "idle_min": 10,
       "never": "11:00-02:00", "lights_out": "03:15"}


def at(day, hour, minute=0):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=ZONE)


def ts(day, hour, minute=0):
    return at(day, hour, minute).timestamp()


def rows(*items):
    return [{"text": text, "recurrence": rec, "next_local": f"2026-12-12T{clock}"} for text, clock, rec in items]


class LightsOutCase(unittest.TestCase):
    def test_the_lights_out_reminder_sets_the_time(self):
        found = bedtime.lights_out_from(rows(
            ("Half an hour until bed", "02:00", "daily"),
            ("Lights out. Finish the chapter you're on.", "03:15", "daily"),
            ("Good morning, time to get up", "11:00", "daily")))
        self.assertEqual(found, dt.time(3, 15))

    def test_a_moved_schedule_is_followed(self):
        self.assertEqual(bedtime.lights_out_from(rows(("Lights out, sir", "01:45", "daily"))), dt.time(1, 45))

    def test_a_one_off_or_unrelated_reminder_is_not_lights_out(self):
        self.assertIsNone(bedtime.lights_out_from(rows(("Lights out", "03:15", "none"), ("Stand up", "03:15", "daily"))))

    def test_the_latest_in_the_night_wins(self):
        found = bedtime.lights_out_from(rows(("Lights out", "23:30", "daily"), ("Lights off for real", "00:30", "daily")))
        self.assertEqual(found, dt.time(0, 30))


class WindowCase(unittest.TestCase):
    def test_after_lights_out_until_eleven(self):
        night = bedtime.window(at(12, 3, 20), dt.time(3, 15), "11:00-02:00")
        self.assertEqual(night, (at(12, 3, 15), at(12, 11, 0)))
        self.assertIsNotNone(bedtime.window(at(12, 10, 59), dt.time(3, 15), "11:00-02:00"))

    def test_never_before_lights_out_or_in_the_day(self):
        for moment in (at(12, 2, 30), at(12, 3, 14), at(12, 11, 0), at(12, 15, 0), at(12, 23, 0)):
            with self.subTest(moment=moment):
                self.assertIsNone(bedtime.window(moment, dt.time(3, 15), "11:00-02:00"))

    def test_an_early_lights_out_still_waits_for_two(self):
        self.assertIsNone(bedtime.window(at(11, 23, 45), dt.time(23, 30), "11:00-02:00"))
        self.assertEqual(bedtime.window(at(12, 2, 10), dt.time(23, 30), "11:00-02:00")[0], at(11, 23, 30))


class KindCase(unittest.TestCase):
    def test_readers(self):
        for app in ({"package": "com.dark.animetailv2", "label": "Animetail"}, {"package": "app.mihon", "label": "Mihon"},
                    {"package": "com.naver.linewebtoon", "label": "WEBTOON"},
                    {"package": "com.example.reader", "label": "Manhwa Club"}):
            with self.subTest(app=app):
                self.assertEqual(bedtime.kind_of(app), "reader")

    def test_browsers_count_only_while_switched_on(self):
        chrome = {"package": "com.android.chrome", "label": "Chrome"}
        self.assertEqual(bedtime.kind_of(chrome), "browser")
        self.assertIsNone(bedtime.kind_of(chrome, browsers=False))

    def test_other_apps_do_not(self):
        for app in ({"package": "com.spotify.music", "label": "Spotify"}, {"package": "", "label": ""}, None):
            self.assertIsNone(bedtime.kind_of(app))


def front(package="com.dark.animetailv2", label="Animetail", since=None, screen_on=True):
    body = {"screen_on": screen_on}
    if package:
        body.update(package=package, label=label, since=since)
    return {"state": "done", "detail": json.dumps(body)}


class DecideCase(unittest.TestCase):
    begin = ts(12, 3, 15)

    def test_reading_counts_from_lights_out(self):
        reading = bedtime.parse_front(front(since=ts(12, 2, 50)))
        self.assertEqual(bedtime.decide(reading, [], self.begin, ts(12, 3, 29), CFG)[0], None)
        self.assertEqual(bedtime.decide(reading, [], self.begin, ts(12, 3, 30), CFG)[0], "first")

    def test_a_reader_opened_later_gets_its_own_fifteen_minutes(self):
        reading = bedtime.parse_front(front(since=ts(12, 4, 0)))
        self.assertIsNone(bedtime.decide(reading, [], self.begin, ts(12, 4, 10), CFG)[0])
        self.assertEqual(bedtime.decide(reading, [], self.begin, ts(12, 4, 15), CFG)[0], "first")

    def test_screen_off_or_another_app_holds_it(self):
        self.assertEqual(bedtime.decide(bedtime.parse_front(front(since=0, screen_on=False)), [], self.begin, ts(12, 5), CFG),
                         (None, "the screen is off"))
        other = bedtime.parse_front(front("com.spotify.music", "Spotify", since=0))
        self.assertIsNone(bedtime.decide(other, [], self.begin, ts(12, 5), CFG)[0])
        self.assertIsNone(bedtime.decide(None, [], self.begin, ts(12, 5), CFG)[0])

    def test_one_more_after_twenty_minutes_then_none(self):
        reading = bedtime.parse_front(front(since=ts(12, 3, 0)))
        first = ts(12, 3, 30)
        self.assertIsNone(bedtime.decide(reading, [first], self.begin, ts(12, 3, 49), CFG)[0])
        self.assertEqual(bedtime.decide(reading, [first], self.begin, ts(12, 3, 50), CFG)[0], "again")
        self.assertEqual(bedtime.decide(reading, [first, ts(12, 3, 50)], self.begin, ts(12, 5), CFG),
                         (None, "done for the night"))

    def test_an_unreadable_answer_is_no_answer(self):
        self.assertIsNone(bedtime.parse_front({"state": "failed", "detail": "usage access is not allowed"}))
        self.assertIsNone(bedtime.parse_front({"state": "done", "detail": "not json"}))


class Phone:
    """A fake phone: what is in front, and every spec it was sent."""

    def __init__(self, reading=None, notify_ok=True):
        self.reading = reading
        self.notify_ok = notify_ok
        self.sent = []

    async def send(self, spec):
        self.sent.append(spec)
        if spec["op"] == "front":
            return self.reading or {"state": "expired", "detail": "no phone picked it up in time"}
        if self.notify_ok is None:
            return {"state": "expired", "claimed": False, "detail": "no phone picked it up in time"}
        return {"state": "done" if self.notify_ok else "failed", "detail": "shown" if self.notify_ok else "notifications are off"}

    def nudges(self):
        return [s for s in self.sent if s["op"] == "notify"]


class LoopCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.state = Path(self.tmp.name) / "bedtime.json"
        self.stored = []
        self.plan = ""

    def loop(self, fake, lights=(("Lights out", "03:15", "daily"),)):
        return bedtime.Loop(fake.send, path=self.state, rows=lambda: rows(*lights), store=self.stored.append,
                            rng=random.Random(1), plan=lambda now: self.plan)

    def run_at(self, loop, *moments):
        for moment in moments:
            asyncio.run(loop.tick(moment))

    def test_away_from_home_nothing_is_sent_and_nothing_counts(self):
        fake, asked = Phone(front(since=ts(12, 3, 0))), []

        def away(need, now=None, ask=False, desk=None):
            asked.append((need.at_home, ask))
            return {"state": "away", "why": "his phone is not at home"}

        loop = self.loop(fake)
        with mock.patch.object(athome, "wait_for", side_effect=away):
            self.run_at(loop, *[ts(12, 3, 15) + 60 * m for m in range(0, 40)])
        self.assertEqual((fake.nudges(), self.stored), ([], []))
        self.assertEqual([ask for _, ask in asked].count(True), 1)
        self.assertTrue(all(home for home, _ in asked))
        self.run_at(loop, ts(12, 4, 0))
        self.assertEqual(len(fake.nudges()), 1)

    def test_a_planned_morning_ends_the_nudge_and_never_promises_a_late_one(self):
        self.plan = "You have under 6 hours of sleep left before 08:15 this morning: Call the bank."
        for seed in range(12):
            line = bedtime.nudge_line("first", ts(12, 3, 20), lambda now: self.plan, random.Random(seed))
            self.assertTrue(line.endswith(self.plan), line)
            self.assertNotIn("eleven", line)
        fake = Phone(front(since=ts(12, 3, 0)))
        self.run_at(self.loop(fake), *[ts(12, 3, 15) + 60 * m for m in range(0, 40)])
        self.assertTrue(fake.nudges()[0]["text"].endswith(self.plan))

    def test_a_free_morning_may_promise_a_late_one(self):
        lines = {bedtime.nudge_line("first", ts(12, 3, 20), lambda now: "", random.Random(seed)) for seed in range(40)}
        self.assertEqual(lines, set(bedtime.LINES["first"] + bedtime.LINES["free"]))

    def test_a_failed_plan_read_still_nudges(self):
        def broken(now):
            raise RuntimeError("no store")

        self.assertIn(bedtime.nudge_line("again", ts(12, 3, 20), broken, random.Random(1)), bedtime.LINES["again"])

    def test_two_nudges_in_milims_voice_then_quiet(self):
        fake = Phone(front(since=ts(12, 3, 0)))
        loop = self.loop(fake)
        self.run_at(loop, *[ts(12, 3, 15) + 60 * m for m in range(0, 120)])
        nudges = fake.nudges()
        self.assertEqual(len(nudges), 2)
        self.assertEqual({n["title"] for n in nudges}, {"Milim"})
        self.assertIn(nudges[0]["text"], bedtime.LINES["first"] + bedtime.LINES["free"])
        self.assertIn(nudges[1]["text"], bedtime.LINES["again"])
        self.assertEqual(self.stored, [n["text"] for n in nudges])
        times = json.loads(self.state.read_text())["nudges"]
        self.assertGreaterEqual(times[0], ts(12, 3, 30))
        self.assertLess(times[0], ts(12, 3, 34))
        self.assertGreaterEqual(times[1] - times[0], 20 * 60)

    def test_a_restart_keeps_the_count(self):
        fake = Phone(front(since=ts(12, 3, 0)))
        self.run_at(self.loop(fake), *[ts(12, 3, 15) + 60 * m for m in range(0, 60)])
        self.run_at(self.loop(fake), *[ts(12, 4, 15) + 60 * m for m in range(0, 60)])
        self.assertEqual(len(fake.nudges()), 2)

    def test_the_next_night_starts_over(self):
        fake = Phone(front(since=ts(12, 3, 0)))
        self.run_at(self.loop(fake), *[ts(12, 3, 15) + 60 * m for m in range(0, 60)])
        fake.reading = front(since=ts(13, 3, 0))
        self.run_at(self.loop(fake), *[ts(13, 3, 15) + 60 * m for m in range(0, 20)])
        self.assertEqual(len(fake.nudges()), 3)

    def test_nothing_in_the_day_and_no_look_either(self):
        fake = Phone(front(since=ts(12, 12, 0)))
        self.run_at(self.loop(fake), *[ts(12, 11, 0) + 600 * m for m in range(0, 90)])
        self.assertEqual(fake.sent, [])

    def test_off_means_nothing(self):
        settings.set_setting("bedtime.reading", "off")
        fake = Phone(front(since=ts(12, 3, 0)))
        self.run_at(self.loop(fake), *[ts(12, 3, 15) + 60 * m for m in range(0, 60)])
        self.assertEqual(fake.sent, [])

    def test_a_dark_screen_is_looked_at_less_often(self):
        fake = Phone(front(since=ts(12, 3, 0), screen_on=False))
        self.run_at(self.loop(fake), *[ts(12, 3, 15) + 60 * m for m in range(0, 60)])
        self.assertEqual(len(fake.sent), 6)
        self.assertEqual(fake.nudges(), [])

    def test_a_nudge_no_phone_picked_up_is_tried_again(self):
        fake = Phone(front(since=ts(12, 3, 0)), notify_ok=None)
        loop = self.loop(fake)
        self.run_at(loop, ts(12, 3, 31))
        self.assertEqual(self.stored, [])
        fake.notify_ok = True
        self.run_at(loop, ts(12, 3, 35))
        self.assertEqual(len(self.stored), 1)

    def test_a_nudge_the_phone_took_but_answered_late_still_counts(self):
        fake = Phone(front(since=ts(12, 3, 0)))

        async def late(spec):
            fake.sent.append(spec)
            if spec["op"] == "front":
                return fake.reading
            return {"state": "pending", "claimed": True, "detail": "the phone took it and has not said how it went"}

        loop = self.loop(fake)
        loop.send = late
        self.run_at(loop, *[ts(12, 3, 15) + 60 * m for m in range(0, 120)])
        self.assertEqual(len(fake.nudges()), 2)

    def test_a_refused_nudge_stops_the_night(self):
        fake = Phone(front(since=ts(12, 3, 0)), notify_ok=False)
        self.run_at(self.loop(fake), *[ts(12, 3, 15) + 60 * m for m in range(0, 120)])
        self.assertEqual(len(fake.nudges()), 1)
        self.assertEqual(fake.sent[-1]["op"], "notify")

    def test_a_moved_lights_out_moves_the_nudge(self):
        fake = Phone(front(since=ts(12, 2, 0)))
        self.run_at(self.loop(fake, lights=(("Lights out", "04:00", "daily"),)),
                    *[ts(12, 3, 15) + 60 * m for m in range(0, 59)])
        self.assertEqual(fake.nudges(), [])


class SpecCase(unittest.TestCase):
    def test_front_and_notify_are_checked(self):
        self.assertEqual(phone.validate_spec({"op": "front"}), {"op": "front", "label": "read the app in front"})
        spec = phone.validate_spec({"op": "notify", "title": "Milim", "text": "Sleep, okay?"})
        self.assertEqual((spec["title"], spec["text"]), ("Milim", "Sleep, okay?"))
        for bad in ({"op": "notify"}, {"op": "notify", "text": "x" * 500}, {"op": "front", "text": "hi"},
                    {"op": "activity", "action": "android.intent.action.VIEW", "text": "hi"}):
            with self.subTest(bad=bad), self.assertRaises(phone.CommandError):
                phone.validate_spec(bad)

    def test_they_expire_quickly(self):
        record = phone.Commands().add(phone.validate_spec({"op": "front"}), now=100.0)
        self.assertEqual(record["expires"], 100.0 + phone.CALL_TTL_S)


class ServerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices, duty):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)

    def test_the_switch_round_trips_and_is_on_by_default(self):
        self.assertEqual(self.client.get("/v1/proactive", headers=HEADERS).json()["bedtime"], {"reading": True})
        changed = self.client.post("/v1/proactive", headers=HEADERS, json={"bedtime": False}).json()
        self.assertEqual(changed["bedtime"], {"reading": False})
        self.assertEqual(settings.get("bedtime.reading"), "off")

    def test_phone_send_queues_and_waits(self):
        published = []
        with mock.patch.object(events, "publish", published.append):
            answer = asyncio.run(phone.send({"op": "front"}, wait=0))
        self.assertEqual(answer["state"], "pending")
        self.assertEqual(published[0]["kind"], "phone_command")
        self.assertEqual(published[0]["spec"]["op"], "front")


if __name__ == "__main__":
    unittest.main()

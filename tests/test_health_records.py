import datetime as dt
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import agent, db, devices, duty, events, lockguard, mcp_server, modules, server, settings, toolcall, tools
from hub.parts.fleetview import fleetview
from hub.parts.health import health, healthdata
from hub.parts.health import store as healthstore
from hub.parts.phone import routes as phone_routes

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
DAY = dt.date(2026, 3, 10)


def at(hour, minute=0, day=DAY):
    return dt.datetime.combine(day, dt.time(hour, minute)).timestamp()


def on(days_ago, hour, minute=0):
    return at(hour, minute, DAY - dt.timedelta(days=days_ago))


def rec(kind, rid, start, end=None, **fields):
    out = {"kind": kind, "id": rid, "start": start, "end": start if end is None else end, "origin": "com.example.watch"}
    out.update(fields)
    return out


def night(rid, days_ago=0, bed=(23, 10), wake=(6, 15), deep=80, rem=95):
    start = on(days_ago + 1, *bed)
    end = on(days_ago, *wake)
    stages = [
        {"stage": "light", "start": start, "end": start + 3600},
        {"stage": "deep", "start": start + 3600, "end": start + 3600 + deep * 60},
        {"stage": "rem", "start": end - rem * 60, "end": end},
    ]
    return rec("sleep", rid, start, end, stages=stages)


def activity(**over):
    out = {
        "day": "2026-03-10", "since": at(4), "until": at(14, 5), "day_end": at(4, day=DAY + dt.timedelta(days=1)),
        "granted": ["total", "active", "steps", "exercise"], "total_kcal": 1850, "active_kcal": 520, "steps": 8400,
        "exercise_min": 0, "exercise": [],
    }
    out.update(over)
    return out


class KeptTotalsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "a.db"))

    def total(self, day=DAY):
        rows = healthstore.health_totals("total_calories", "kcal", at(4, day=day), at(4, day=day + dt.timedelta(days=1)))
        return round(sum(row["total"] for row in rows))

    def put(self, *records, deleted=()):
        healthstore.put_health_records(records, deleted, received=at(12))

    def test_a_finished_day_is_read_once(self):
        self.put(rec("total_calories", "a", at(8), at(9), data={"kcal": 100}))
        self.assertEqual(self.total(), 100)
        asked = []
        db._conn.set_trace_callback(asked.append)
        self.assertEqual(self.total(), 100)
        db._conn.set_trace_callback(None)
        self.assertEqual([sql for sql in asked if "health_records" in sql], [])

    def test_a_late_changed_moved_or_deleted_record_counts_at_once(self):
        day = DAY - dt.timedelta(days=1)
        self.put(rec("total_calories", "a", at(8), at(9), data={"kcal": 100}))
        self.assertEqual((self.total(), self.total(day)), (100, 0))
        self.put(rec("total_calories", "b", at(10), at(11), data={"kcal": 50}))
        self.assertEqual(self.total(), 150)
        self.put(rec("total_calories", "b", at(10, day=day), at(11, day=day), data={"kcal": 70}))
        self.assertEqual((self.total(), self.total(day)), (100, 70))
        self.put(deleted=["a"])
        self.assertEqual((self.total(), self.total(day)), (0, 70))

    def test_another_database_starts_clean(self):
        self.put(rec("total_calories", "a", at(8), at(9), data={"kcal": 100}))
        self.assertEqual(self.total(), 100)
        db.init(str(Path(self.tmp.name) / "b.db"))
        self.assertEqual(self.total(), 0)

    def test_what_another_process_wrote_counts_at_once(self):
        self.put(rec("total_calories", "a", at(8), at(9), data={"kcal": 100}))
        self.assertEqual(self.total(), 100)
        other = sqlite3.connect(db.path())
        other.execute("UPDATE health_records SET data = ? WHERE id = 'a'", (json.dumps({"kcal": 140}),))
        other.commit()
        other.close()
        self.assertEqual(self.total(), 140)

    def test_what_is_handed_out_is_a_copy(self):
        self.put(rec("total_calories", "a", at(8), at(9), data={"kcal": 100}))
        span = ("total_calories", "kcal", at(4), at(4) + 86400)
        healthstore.health_totals(*span)[0]["total"] = 0
        self.assertEqual(healthstore.health_totals(*span)[0]["total"], 100)


class RecordsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def put(self, *records, now=None, **body):
        return healthdata.ingest(dict(body, records=list(records)), now=at(14) if now is None else now)

    def ask(self, now=None, **args):
        return healthdata.query(args, now=at(14) if now is None else now)


class TestIngest(RecordsCase):
    def test_valid_records_are_kept_and_bad_ones_counted(self):
        result = self.put(
            rec("steps", "s1", at(9), at(10), count=1200),
            rec("weight", "w1", at(7), weight_note="x", kg=80.2),
            rec("nonsense", "n1", at(9)),
            rec("steps", "", at(9)),
            rec("steps", "x" * 129, at(9)),
            rec("steps", "s2", at(10), at(9), count=5),
            rec("steps", "s3", "soon"),
            "not a record",
        )
        self.assertEqual(result, {"ok": True, "stored": 2, "deleted": 0, "skipped": 6})
        rows = {r["id"]: r for r in healthstore.health_records()}
        self.assertEqual(set(rows), {"s1", "w1"})
        self.assertEqual(rows["w1"]["data"], {"weight_note": "x", "kg": 80.2})
        self.assertEqual(rows["s1"]["origin"], "com.example.watch")

    def test_the_sanitizer_keeps_plain_data_only(self):
        deep = {"a": {"b": {"c": {"d": 1}}}}
        self.put(rec("exercise", "e1", at(9), at(10), type="running", bad=float("nan"), big=10 ** 400,
                     note="y" * 400, nested=deep, flag=True, empty=None, obj=object.__name__,
                     route=[[at(9), 55.0, 12.0, None]] * 700, off="x"))
        data = healthstore.health_records()[0]["data"]
        self.assertNotIn("bad", data)
        self.assertNotIn("big", data)
        self.assertEqual(len(data["note"]), 300)
        self.assertEqual(data["nested"], {"a": {"b": {}}})
        self.assertIs(data["flag"], True)
        self.assertIsNone(data["empty"])
        self.assertEqual(len(data["route"]), 600)
        self.assertEqual(data["route"][0], [at(9), 55.0, 12.0, None])

    def test_samples_are_capped(self):
        samples = [[at(9) + i, 60 + i % 30] for i in range(7000)]
        self.put(rec("heart_rate", "h1", at(9), at(11), samples=samples))
        self.assertEqual(len(healthstore.health_records()[0]["data"]["samples"]), 6000)

    def test_upsert_and_delete_by_id_across_kinds(self):
        self.put(rec("steps", "a", at(9), at(10), count=100), rec("weight", "b", at(7), kg=81.0))
        self.put(rec("steps", "a", at(9), at(10), count=300))
        rows = {r["id"]: r for r in healthstore.health_records()}
        self.assertEqual(rows["a"]["data"]["count"], 300)
        result = healthdata.ingest({"deleted": ["b", "missing", 5]}, now=at(14))
        self.assertEqual((result["stored"], result["deleted"]), (0, 1))
        self.assertEqual([r["id"] for r in healthstore.health_records()], ["a"])

    def test_old_records_are_pruned_after_the_kept_days(self):
        self.put(rec("weight", "old", on(401, 8), kg=82.0), rec("weight", "new", on(399, 8), kg=81.0))
        self.assertEqual([r["id"] for r in healthstore.health_records()], ["new"])
        settings.set_setting("health.keep_days", "30")
        self.put(rec("weight", "today", at(8), kg=80.0))
        self.assertEqual([r["id"] for r in healthstore.health_records()], ["today"])

    def test_bad_envelopes_are_refused(self):
        for body in ("x", {"records": {}}, {"deleted": "a"}, {"kinds": "sleep"},
                     {"records": [{}] * 1001}, {"deleted": ["a"] * 1001}):
            with self.assertRaises(healthdata.RecordsError):
                healthdata.ingest(body, now=at(14))

    def test_kinds_are_remembered_from_either_endpoint(self):
        self.put(kinds=["sleep", "weight", "bogus"])
        self.assertEqual(healthdata.shared_kinds(), ({"sleep", "weight"}, at(14)))
        health.record(activity(kinds=["steps", "heart_rate"]), now=at(15))
        self.assertEqual(healthdata.shared_kinds(), ({"steps", "heart_rate"}, at(15)))
        self.assertEqual(health.latest()["kinds"], ["heart_rate", "steps"])
        with self.assertRaises(health.ReportError):
            health.record(activity(kinds="steps"), now=at(15))


class TestStatus(RecordsCase):
    def test_sleep_line_joins_the_totals(self):
        health.record(activity(), now=at(14, 6))
        self.put(night("n1"), rec("sleep", "nap", at(13), at(13, 40)), rec("weight", "w", at(7), kg=80.0))
        with mock.patch("time.time", return_value=at(14, 15)):
            text = toolcall.run("health_status", {})
        lines = text.split("\n")
        self.assertTrue(lines[0].startswith("Today since 04:00"))
        self.assertIn("Last sleep: 7h 05m, 23:10 to 06:15 (ended 8h ago), deep 1h 20m, rem 1h 35m, plus a nap of 40m.", text)
        self.assertEqual(lines[-1], "More through health_query: sleep, weight.")
        self.assertLessEqual(len(lines), 6)

    def test_sleep_without_a_report_still_answers(self):
        self.put(night("n1"))
        text = health.status_text(now=at(14, 15))
        self.assertTrue(text.startswith("No activity report from his phone yet today."))
        self.assertIn("Last sleep: 7h 05m", text)

    def test_an_old_sleep_says_how_long_ago(self):
        self.put(night("n1", days_ago=2))
        text = health.status_text(now=at(14, 15))
        self.assertIn("Last sleep: 7h 05m, 23:10 to 06:15, ended 2 days ago.", text)

    def test_nothing_at_all_is_the_old_answer(self):
        self.assertEqual(health.status_text(now=at(14)), health.NO_REPORT)

    def test_the_record_offset_sets_the_clock(self):
        start = dt.datetime(2026, 3, 9, 22, 0, tzinfo=dt.timezone.utc).timestamp()
        self.put(rec("sleep", "z", start, start + 7 * 3600, off=3600), now=start + 8 * 3600)
        self.assertIn("23:00 to 06:00", healthdata.sleep_line(start + 8 * 3600))


class TestQuery(RecordsCase):
    def test_list_names_what_has_data(self):
        self.assertEqual(self.ask(), healthdata.NO_RECORDS)
        self.put(night("n1"), rec("weight", "w", at(7), kg=80.0), kinds=["sleep", "weight"])
        text = self.ask(type="list")
        self.assertIn("- sleep: 1 record, newest Tue 10 Mar 06:15", text)
        self.assertIn("- weight: 1 record", text)
        self.assertIn("shares 2 of the", text)

    def test_unknown_type_says_what_exists(self):
        self.put(rec("weight", "w", at(7), kg=80.0))
        self.assertEqual(self.ask(type="moon phase"), "There is no health data called \"moon phase\". Recorded: weight.")

    def test_sleep_sessions_and_averages(self):
        self.put(night("n0", 0), night("n1", 1, bed=(23, 40), wake=(6, 45)), night("n2", 2, bed=(22, 40), wake=(5, 45)))
        today = self.ask(type="sleep")
        self.assertIn("Sleep, today since 04:00, synced 0m ago.", today)
        self.assertIn("- Mon 9 Mar 23:10 to 06:15, 7h 05m: deep 1h 20m, light 1h 00m, rem 1h 35m", today)
        week = self.ask(type="nights", days=7)
        self.assertIn("2026-03-04 to 2026-03-10 (7 days)", week)
        self.assertIn("Average 7h 05m a night over 3 nights, to bed around 23:10, up around 06:15.", week)
        self.assertEqual(week.count("\n- "), 3)

    def test_exercise_with_distance_and_route(self):
        self.put(rec("exercise", "e", at(12), at(12, 35), type="running", title="Evening run",
                     route=[[at(12), 55.0, 12.0, None]], route_status="ok"),
                 rec("distance", "d1", at(12, 1), at(12, 30), m=5200))
        text = self.ask(type="workouts")
        self.assertIn("- Tue 10 Mar 12:00 to 12:35, 35m, running \"Evening run\", 5.2 km, route recorded", text)

    def test_sum_kinds_total_per_day_and_dedupe_origins(self):
        self.put(rec("steps", "a", at(9), at(10), count=4000), rec("steps", "b", at(11), at(12), count=4400),
                 dict(rec("steps", "c", at(9), at(12), count=8000), origin="com.example.phone"),
                 rec("steps", "y", on(1, 10), on(1, 11), count=9100), rec("hydration", "h", at(9), l=0.25),
                 rec("hydration", "h2", at(10), l=0.5))
        self.assertIn("Total 8400 steps.", self.ask(type="steps"))
        week = self.ask(type="steps", days=7)
        self.assertIn("Total 17500 steps, on average 8750 steps a day over 2 days with data.", week)
        self.assertIn("Per day, newest first: Tue 10 Mar 8400 steps; Mon 9 Mar 9100 steps.", week)
        self.assertIn("Total 0.75 l.", self.ask(type="water"))

    def test_point_kinds_latest_and_range(self):
        self.put(rec("weight", "w1", on(6, 7, 30), kg=80.6), rec("weight", "w2", on(3, 7, 30), kg=80.0),
                 rec("weight", "w3", at(7, 30), kg=80.2),
                 rec("blood_pressure", "b1", on(1, 8), sys=124, dia=82, position="sitting"),
                 rec("blood_pressure", "b2", at(8), sys=118, dia=78, position="sitting"))
        weight = self.ask(type="weight", days=7)
        self.assertIn("Latest: 80.2 kg (176.8 lb) at Tue 10 Mar 07:30 (6h ago).", weight)
        self.assertIn("3 readings: min 80 kg (176.4 lb), max 80.6 kg (177.7 lb), average 80.3 kg (177 lb).", weight)
        self.assertIn("Change since the first on Wed 4 Mar: -0.4 kg (-0.9 lb).", weight)
        pressure = self.ask(type="bp", days=2)
        self.assertIn("Latest: 118/78 mmHg at Tue 10 Mar 08:00 (6h ago), sitting.", pressure)
        self.assertIn("Change since the first on Mon 9 Mar: -6/-4 mmHg.", pressure)

    def test_nothing_recorded_names_the_newest(self):
        self.put(rec("weight", "w", on(3, 7), kg=79.5))
        text = self.ask(type="weight")
        self.assertEqual(text, "Nothing recorded for weight today since 04:00. The newest is from Sat 7 Mar (3 days ago): 79.5 kg (175.3 lb).")

    def test_series_never_dumps_samples(self):
        samples = [[at(9) + i * 60, value] for i, value in enumerate((50, 52, 60, 70, 90, 120, 80, 65, 58, 55))]
        self.put(rec("heart_rate", "h", at(9), at(9, 10), samples=samples + [[at(9), "bad"], ["x", 60], [1]]))
        text = self.ask(type="heart rate")
        self.assertIn("10 samples: min 50 bpm, max 120 bpm, average 70 bpm.", text)
        self.assertIn("Latest 55 bpm at Tue 10 Mar 09:09 (4h ago).", text)
        self.assertIn("Resting estimate around 50 bpm", text)
        self.put(rec("resting_heart_rate", "r", at(8), bpm=52))
        self.assertNotIn("Resting estimate", self.ask(type="heart rate"))

    def test_nutrition_per_day(self):
        self.put(rec("nutrition", "m1", at(8), name="Oats", meal="breakfast", nutrients={"energy_kcal": 400, "protein_g": 15, "carbs_g": 60, "fat_g": 8}),
                 rec("nutrition", "m2", at(12, 30), name="Pasta", meal="lunch", nutrients={"energy_kcal": 700, "protein_g": 25, "carbs_g": 90, "fat_g": 20, "sodium_g": 0.8, "bad": "x"}))
        text = self.ask(type="food")
        self.assertIn("Tue 10 Mar: 1100 kcal, protein 40 g, carbs 150 g, fat 28 g over 2 meals.", text)
        detail = self.ask(type="nutrition", detail=True)
        self.assertIn("sodium 800 mg", detail)
        self.assertIn("- Tue 10 Mar 12:30 lunch \"Pasta\": 700 kcal", detail)

    def test_cycle_events_newest_first(self):
        self.put(rec("menstruation_period", "p", on(2, 9), at(9)), rec("menstruation_flow", "f", at(8), flow="medium"),
                 rec("ovulation_test", "o", on(1, 8), result="negative"))
        text = self.ask(type="cycle", days=5)
        lines = text.split("\n")
        self.assertEqual(lines[1:], ["- Tue 10 Mar: menstruation flow medium", "- Mon 9 Mar: ovulation test negative",
                                     "- Sun 8 Mar to Tue 10 Mar: period"])

    def test_a_kind_not_shared_says_so(self):
        self.put(kinds=["sleep"])
        self.assertEqual(self.ask(type="weight"), "His phone does not share weight with Diablo: Health Connect does not let the app read it.")
        self.put(rec("weight", "w", at(7), kg=80.0))
        self.assertTrue(self.ask(type="weight").startswith("His phone does not share weight with Diablo"))
        self.assertIn("Latest: 80 kg", self.ask(type="weight"))

    def test_broken_stored_data_never_raises(self):
        self.put(rec("sleep", "s", on(1, 23), at(6), stages="nope"), rec("weight", "w", at(7), kg="heavy"),
                 rec("heart_rate", "h", at(9), at(10), samples={"a": 1}), rec("nutrition", "n", at(9), nutrients=[1]),
                 rec("exercise", "e", at(9), at(10), laps=[{"m": "far"}, 3]))
        for kind in ("sleep", "weight", "heart rate", "nutrition", "exercise", "list"):
            self.assertIsInstance(self.ask(type=kind, days=3, detail=True), str)
        self.assertEqual(self.ask(type="sleep", since="March"), "since must be a date like 2026-03-10")

    def test_since_and_until_pick_the_days(self):
        self.put(rec("weight", "w1", on(5, 7), kg=81.0), rec("weight", "w2", on(4, 7), kg=80.8), rec("weight", "w3", at(7), kg=80.0))
        text = self.ask(type="weight", since="2026-03-05", until="2026-03-06")
        self.assertIn("2026-03-05 to 2026-03-06 (2 days)", text)
        self.assertIn("Latest: 80.8 kg", text)


class TestRegistration(unittest.TestCase):
    def test_health_query_is_a_harmless_house_tool(self):
        self.assertTrue(lockguard.allowed("health_query"))
        self.assertEqual(tools.part_of("health_query"), "health")
        self.assertTrue(tools.get("health_query").label)
        self.assertIn("health_query", tools.names("api"))
        self.assertIn("health_query", [t["name"] for t in mcp_server.tools()])

    def test_phone_status_takes_detail(self):
        schema = tools.spec("phone_status")
        self.assertIn("detail", schema["inputSchema"]["properties"])


class RecordsApi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        gate = mock.patch.object(duty, "is_standby", return_value=False)
        gate.start()
        self.addCleanup(gate.stop)
        self.client = TestClient(server.app)

    def test_records_post(self):
        now = time.time()
        body = {"records": [rec("weight", "w", now - 60, kg=80.0), rec("weight", "bad", "x")], "deleted": ["gone"], "kinds": ["weight"]}
        response = self.client.post("/v1/health/records", json=body, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"ok": True, "stored": 1, "deleted": 0, "skipped": 1})
        self.assertEqual(self.client.post("/v1/health/records", json={"records": 5}, headers=HEADERS).status_code, 400)
        self.assertEqual(self.client.post("/v1/health/records", content=b"{", headers=HEADERS).status_code, 400)
        self.assertEqual(self.client.post("/v1/health/records", json=body, headers={"X-Diablo-Token": "nope"}).status_code, 403)
        huge = b'{"records": [], "pad": "' + b"x" * (healthdata.MAX_BYTES + 1) + b'"}'
        self.assertEqual(self.client.post("/v1/health/records", content=huge, headers=HEADERS).status_code, 413)

    def test_the_mirroring_standby_refuses_records_but_an_active_one_takes_phone_reports(self):
        with mock.patch.object(duty, "is_standby", return_value=True), mock.patch.dict(duty.now, {"state": "active"}):
            self.assertEqual(self.client.post("/v1/health/records", json={}, headers=HEADERS).status_code, 503)
            self.assertEqual(self.client.post("/v1/phone/report", json={"device": "Example phone"}, headers=HEADERS).status_code, 200)

    def test_a_report_without_a_fix_keeps_the_earlier_location(self):
        fix = {"lat": 12.5, "lon": 34.5, "ts": time.time() - 60}
        with mock.patch.object(phone_routes, "publish"):
            self.client.post("/v1/phone/report", json={"device": "Example phone", "location": fix}, headers=HEADERS)
            self.client.post("/v1/phone/report", json={"device": "Example phone", "battery": {"level": 40}}, headers=HEADERS)
        stored = json.loads(settings.get("phone.report"))
        self.assertEqual(stored["location"], fix)
        self.assertEqual(stored["battery"], {"level": 40})

    def test_phone_report_is_stored_whole_and_capped(self):
        sent = []
        with mock.patch.object(phone_routes, "publish", side_effect=sent.append):
            response = self.client.post("/v1/phone/report", json={"device": "Example phone", "battery": {"level": 40}}, headers=HEADERS)
            self.assertEqual(response.json(), {"ok": True})
            stored = json.loads(settings.get("phone.report"))
            self.assertEqual(stored["device"], "Example phone")
            self.assertAlmostEqual(stored["ts"], time.time(), delta=5)
            self.assertEqual(self.client.post("/v1/phone/report", json=[1], headers=HEADERS).status_code, 400)
            self.assertEqual(self.client.post("/v1/phone/report", json={"pad": "x" * 21000}, headers=HEADERS).status_code, 413)
            self.assertEqual(self.client.post("/v1/phone/report", json={}, headers={"X-Diablo-Token": "nope"}).status_code, 403)
            self.client.post("/api/phone/request")
        self.assertIn({"kind": "phone", "cmd": "report"}, sent)


if __name__ == "__main__":
    unittest.main()

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import agent, brains, charter, db, flights, mcp_server


def booking(**extra):
    return {
        "kind": "flight",
        "airline": "Example Air",
        "booking": "abc123",
        "passengers": ["Alex Example", "Sam Example"],
        "legs": [
            {
                "flight": "ex 1234", "date": "2026-12-12",
                "from": {"code": "osl", "city": "Oslo", "terminal": "2"},
                "to": {"code": "LIS", "city": "Lisbon"},
                "depart": "07:10", "depart_tz": "CET", "arrive": "11:05", "arrive_tz": "WET",
                "duration": "4h 55m", "seat": "14C", "status": "Canceled",
            },
            {
                "flight": "EX 1235", "date": "2026-12-19",
                "from": "LIS", "to": {"code": "OSL", "city": "Oslo"},
                "depart": "12:40", "arrive": "18:20", "status": "on time",
            },
        ],
        "notices": [
            {
                "title": "Your flight is cancelled", "text": "Choose a new flight or a refund.", "tone": "fail",
                "deadline": "2026-12-10",
                "options": [
                    {"label": "Rebook free", "say": "Rebook EX 1234 for free"},
                    {"label": "Refund", "url": "https://example.com/refund"},
                    {"label": "Bad link", "url": "javascript:alert(1)"},
                    {"label": ""},
                ],
            },
        ],
        **extra,
    }


class TestFlightRules(unittest.TestCase):
    def test_a_whole_booking_is_fine(self):
        self.assertEqual(agent.object_problem(booking()), "")

    def test_it_needs_legs(self):
        self.assertIn("needs legs", agent.object_problem({"kind": "flight"}))
        self.assertIn("needs legs", agent.object_problem({"kind": "flight", "legs": []}))

    def test_every_leg_needs_two_airport_codes(self):
        self.assertIn("leg 1 needs to", agent.object_problem({"kind": "flight", "legs": [{"from": "OSL"}]}))
        self.assertIn("leg 1 is not an object", agent.object_problem({"kind": "flight", "legs": ["OSL to LIS"]}))
        self.assertIn("Oslo is not a three letter", agent.object_problem({"kind": "flight", "legs": [{"from": "Oslo", "to": "LIS"}]}).replace("OSLO", "Oslo"))

    def test_too_many_legs_are_refused(self):
        leg = {"from": "OSL", "to": "LIS"}
        self.assertIn("at most", agent.object_problem({"kind": "flight", "legs": [leg] * (flights.MAX_LEGS + 1)}))


class TestFlightCleaning(unittest.TestCase):
    def setUp(self):
        self.obj = agent.clean_object(booking())

    def test_codes_and_numbers_are_in_capitals(self):
        leg = self.obj["legs"][0]
        self.assertEqual(self.obj["booking"], "ABC123")
        self.assertEqual(leg["flight"], "EX 1234")
        self.assertEqual(leg["from"], {"code": "OSL", "city": "Oslo", "terminal": "2"})
        self.assertEqual(self.obj["legs"][1]["from"], {"code": "LIS"})

    def test_statuses_come_from_a_fixed_set(self):
        self.assertEqual([leg["status"] for leg in self.obj["legs"]], ["cancelled", "on_time"])
        for said, wanted in (("Schedule change", "changed"), ("DELAYED", "delayed"), ("on-time", "on_time"), ("boarding soon", "")):
            self.assertEqual(flights.status(said), wanted)

    def test_the_booking_takes_its_worst_leg_status(self):
        self.assertEqual(self.obj["status"], "cancelled")
        self.assertEqual(agent.clean_object(booking(status="confirmed"))["status"], "cancelled")
        calm = booking(status="delayed")
        for leg in calm["legs"]:
            leg["status"] = "on time"
        self.assertEqual(agent.clean_object(calm)["status"], "delayed")
        quiet = booking()
        for leg in quiet["legs"]:
            leg.pop("status")
        self.assertNotIn("status", agent.clean_object(quiet))

    def test_options_keep_only_labels_with_safe_links(self):
        options = self.obj["notices"][0]["options"]
        self.assertEqual(options, [
            {"label": "Rebook free", "say": "Rebook EX 1234 for free"},
            {"label": "Refund", "url": "https://example.com/refund"},
            {"label": "Bad link"},
        ])
        self.assertEqual(self.obj["notices"][0]["tone"], "fail")

    def test_unknown_fields_are_dropped(self):
        self.assertNotIn("html", agent.clean_object(booking(html="<script></script>")))
        self.assertEqual(set(self.obj), {"kind", "airline", "booking", "passengers", "legs", "status", "notices"})

    def test_empty_notices_and_options_do_not_use_up_the_limits(self):
        real = [{"text": f"Notice {n}", "options": [{}] * 5 + [{"label": "Rebook free", "say": "Rebook it"}]} for n in range(flights.MAX_NOTICES)]
        obj = agent.clean_object(booking(notices=[{}] * 3 + real))
        self.assertEqual(len(obj["notices"]), flights.MAX_NOTICES)
        self.assertEqual(obj["notices"][0]["options"], [{"label": "Rebook free", "say": "Rebook it"}])

    def test_an_airport_keeps_only_what_the_card_draws(self):
        leg = agent.clean_object(booking(legs=[{"from": {"code": "OSL", "name": "Example Airport"}, "to": {"code": "LIS", "gate": "A4"}}]))["legs"][0]
        self.assertEqual((leg["from"], leg["to"]), ({"code": "OSL"}, {"code": "LIS", "gate": "A4"}))

    def test_an_empty_notice_is_dropped_and_tone_defaults_to_warn(self):
        obj = agent.clean_object(booking(notices=[{}, {"text": "Gate moved", "tone": "loud"}]))
        self.assertEqual(obj["notices"], [{"text": "Gate moved", "tone": "warn"}])


class TestFlightReachesTheApp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db.init(os.path.join(self.tmp.name, "hub.db"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_tool_schema_offers_the_flight_kind(self):
        tool = next(t["function"] for t in agent.TOOLS if t["function"]["name"] == "emit_object")
        self.assertIn("flight", tool["parameters"]["properties"]["kind"]["enum"])
        self.assertIn("kind flight", tool["description"])
        self.assertIn("legs", tool["parameters"]["properties"])

    def test_the_charter_answers_flights_with_the_object(self):
        self.assertIn("emit_object kind flight, never paragraphs", charter.whole())
        self.assertIn("Telegram and the desktop chat do not draw the card and his desk shows it as a row to click, so there add the times", charter.whole())

    def test_a_cli_turn_keeps_the_cleaned_booking(self):
        turn = brains.Turn()
        brains.collect_object(turn, "mcp__diablo__emit_object", booking())
        brains.collect_object(turn, "mcp__diablo__emit_object", {"kind": "flight", "legs": [{"from": "OSL"}]})
        self.assertEqual(turn.objects, [agent.clean_object(booking())])

    def test_a_broken_booking_is_a_tool_error(self):
        out = mcp_server.handle({"method": "tools/call", "params": {"name": "emit_object", "arguments": {"kind": "flight"}}})
        self.assertTrue(out["isError"])
        self.assertIn("needs legs", out["content"][0]["text"])

    def test_the_api_agent_keeps_the_booking(self):
        calls = [{"id": "1", "function": {"name": "emit_object", "arguments": json.dumps(booking())}}]
        answers = iter([{"role": "assistant", "content": "", "tool_calls": calls}, {"role": "assistant", "content": "Cancelled, sir."}])
        with mock.patch.object(agent.llm, "chat", side_effect=lambda *a, **k: next(answers)):
            reply, objects = agent.run_agent("do I fly tomorrow?", {}, None, {})
        self.assertEqual(reply, "Cancelled, sir.")
        self.assertEqual(objects, [agent.clean_object(booking())])



def at(text):
    return datetime.fromisoformat(text).timestamp()


class TestNextTrip(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db.init(os.path.join(self.tmp.name, "hub.db"))

    def tearDown(self):
        self.tmp.cleanup()

    def reply(self, obj, section="diablo", **meta):
        return db.add_message("app", "assistant", "Here, sir.", {"section": section, "objects": [obj], **meta})

    def test_a_leg_leaves_at_its_local_time(self):
        self.assertEqual(flights.departs({"date": "2026-12-12", "depart": "07:10", "depart_tz": "CET"}), at("2026-12-12T06:10:00+00:00"))
        self.assertEqual(flights.departs({"date": "2026-12-12", "depart": "07:10", "depart_tz": "UTC+5:30"}), at("2026-12-12T01:40:00+00:00"))
        self.assertEqual(flights.departs({"date": "2026-07-01", "depart": "09:00", "depart_tz": "Europe/Lisbon"}), at("2026-07-01T08:00:00+00:00"))
        self.assertEqual(flights.departs({"date": "2026-12-12", "depart": "07:10"}), at("2026-12-12T07:10:00+00:00"))
        self.assertEqual(flights.departs({"date": "2026-12-12"}), at("2026-12-12T23:59:00+00:00"))
        self.assertEqual(flights.departs({"date": "2026-12-12", "depart": "7:10 PM", "depart_tz": "UTC"}), at("2026-12-12T19:10:00+00:00"))
        self.assertEqual(flights.departs({"date": "2026-12-12", "depart": "12:05 am", "depart_tz": "UTC"}), at("2026-12-12T00:05:00+00:00"))
        self.assertEqual(flights.departs({"date": "2026-12-12", "depart": "7 PM", "depart_tz": "UTC"}), at("2026-12-12T19:00:00+00:00"))
        self.assertEqual(flights.departs({"date": "2026-12-12", "depart": "0710", "depart_tz": "UTC"}), at("2026-12-12T07:10:00+00:00"))
        self.assertEqual(flights.departs({"date": "2026-12-12", "depart": "09:00", "depart_tz": "IST"}), at("2026-12-12T03:30:00+00:00"))
        self.assertIsNone(flights.departs({"date": "Saturday", "depart": "07:10"}))

    def test_the_nearest_leg_still_to_leave_is_next(self):
        first = self.reply(agent.clean_object(booking()))
        other = agent.clean_object(booking(booking="xyz789"))
        other["legs"][0]["date"] = "2026-12-15"
        other["legs"][1]["date"] = "2026-12-28"
        self.reply(other)
        trip = flights.next_trip(db.flight_replies(0), at("2026-12-16T10:00:00+00:00"))
        self.assertEqual((trip["message"], trip["leg"], trip["flight"]["booking"]), (first, 1, "ABC123"))
        self.assertEqual(trip["section"], "diablo")
        self.assertEqual(trip["departs"], at("2026-12-19T12:40:00+00:00"))
        trip = flights.next_trip(db.flight_replies(0), at("2026-12-13T10:00:00+00:00"))
        self.assertEqual((trip["flight"]["booking"], trip["leg"]), ("XYZ789", 0))
        trip = flights.next_trip(db.flight_replies(0), at("2026-12-01T10:00:00+00:00"))
        self.assertEqual((trip["message"], trip["leg"]), (first, 0))

    def test_the_newest_card_of_a_booking_wins(self):
        self.reply(agent.clean_object(booking()))
        later = agent.clean_object(booking())
        later["legs"][1]["depart"] = "15:00"
        newest = self.reply(later)
        trip = flights.next_trip(db.flight_replies(0), at("2026-12-13T10:00:00+00:00"))
        self.assertEqual((trip["message"], trip["flight"]["legs"][1]["depart"]), (newest, "15:00"))

    def test_a_flight_stays_an_hour_after_it_left_then_goes(self):
        self.reply(agent.clean_object(booking()))
        self.assertIsNotNone(flights.next_trip(db.flight_replies(0), at("2026-12-19T13:30:00+00:00")))
        self.assertIsNone(flights.next_trip(db.flight_replies(0), at("2026-12-19T14:30:00+00:00")))

    def test_withdrawn_replies_and_other_objects_are_left_out(self):
        gone = self.reply(agent.clean_object(booking()))
        db.supersede([gone], gone + 1)
        db.add_message("app", "assistant", "A table about flights", {"objects": [{"kind": "table", "title": "flight"}]})
        self.assertIsNone(flights.next_trip(db.flight_replies(0), at("2026-12-01T10:00:00+00:00")))

    def test_the_hub_serves_the_next_trip(self):
        from fastapi.testclient import TestClient
        from hub import devices, server

        for target in (server, devices):
            patch = mock.patch.object(target, "get_config", return_value={"hub_token": "test-token"})
            patch.start()
            self.addCleanup(patch.stop)
        client = TestClient(server.app)
        headers = {"X-Diablo-Token": "test-token"}
        self.assertEqual(client.get("/v1/flights/next", headers=headers).json()["trip"], None)
        obj = agent.clean_object(booking())
        obj["legs"][0]["date"] = "2099-01-01"
        obj["legs"][1]["date"] = "2099-01-02"
        made = self.reply(obj)
        body = client.get("/v1/flights/next", headers=headers).json()
        self.assertEqual((body["trip"]["message"], body["trip"]["leg"], body["trip"]["section"]), (made, 0, "diablo"))
        self.assertIn(client.get("/v1/flights/next").status_code, (401, 403))


if __name__ == "__main__":
    unittest.main()

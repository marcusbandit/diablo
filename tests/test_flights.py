import json
import os
import sys
import tempfile
import unittest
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
        self.assertIn("emit_object kind flight, never paragraphs", charter.CHARTER)
        self.assertIn("Telegram, spoken turns and the desktop chat do not draw the card", charter.CHARTER)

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


if __name__ == "__main__":
    unittest.main()

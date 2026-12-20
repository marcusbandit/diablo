import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import agent, bot, brains, db, mcp_server, places


def trip(**extra):
    return {
        "kind": "places",
        "title": "Coffee and a walk",
        "origin": {"lat": 50.0875, "lon": 14.4213, "label": "Example Station"},
        "places": [
            {"name": "  Example   Roasters ", "lat": 50.0881, "lon": 14.4230, "address": "Sample Street 4, Sometown",
             "kind_label": "cafe", "note": "Quiet at this hour", "price": "about 60 kr", "hours": "open until 22:00",
             "url": "https://example.com/roasters"},
            {"name": "Sample Pottery Studio", "lat": 50.0902, "lon": 14.4181, "kind_label": "workshop", "url": "http://example.com/plain"},
            {"name": "No coordinates yet", "lat": 0, "lon": 0},
            {"name": ""},
            "not a place",
        ],
        **extra,
    }


class TestPlacesObject(unittest.TestCase):
    def test_it_needs_a_place_with_a_name(self):
        self.assertIn("needs places", places.problem({"kind": "places"}))
        self.assertIn("needs places", places.problem({"kind": "places", "places": [{"name": " "}, 3]}))
        self.assertEqual(places.problem(trip()), "")
        self.assertEqual(agent.object_problem(trip()), "")

    def test_clean_keeps_the_fields_and_drops_the_unsafe(self):
        obj = agent.clean_object(trip())
        self.assertEqual(obj["title"], "Coffee and a walk")
        self.assertEqual([p["name"] for p in obj["places"]], ["Example Roasters", "Sample Pottery Studio", "No coordinates yet"])
        first, second, third = obj["places"]
        self.assertEqual((first["note"], first["price"], first["hours"]), ("Quiet at this hour", "about 60 kr", "open until 22:00"))
        self.assertEqual(first["url"], "https://example.com/roasters")
        self.assertNotIn("url", second)
        self.assertNotIn("lat", third)
        self.assertEqual(obj["origin"], {"lat": 50.0875, "lon": 14.4213, "label": "Example Station"})

    def test_distance_and_walk_come_from_the_origin(self):
        first = agent.clean_object(trip())["places"][0]
        self.assertTrue(100 < first["distance_m"] < 250)
        self.assertEqual(first["walk_min"], places.walk_minutes(first["distance_m"]))
        self.assertEqual(first["distance_m"] % 10, 0)
        none = agent.clean_object(trip(origin=None))
        self.assertNotIn("walk_min", none["places"][0])
        self.assertNotIn("origin", none)

    def test_a_bad_origin_is_ignored(self):
        for origin in ({"lat": 95, "lon": 3}, {"lat": "x", "lon": 3}, {"lat": 0, "lon": 0}, "here", {"lat": True, "lon": 1}):
            self.assertNotIn("origin", agent.clean_object(trip(origin=origin)))

    def test_maps_link_uses_the_address_then_the_coordinates_then_the_name(self):
        self.assertEqual(places.maps_url({"name": "Example Roasters", "address": "Sample Street 4"}),
                         "https://www.google.com/maps/search/?api=1&query=Example%20Roasters%20Sample%20Street%204")
        self.assertEqual(places.maps_url({"name": "A", "lat": 50.5, "lon": 14.25}),
                         "https://www.google.com/maps/search/?api=1&query=50.500000,14.250000")
        self.assertEqual(places.maps_url({"name": "A & B"}), "https://www.google.com/maps/search/?api=1&query=A%20%26%20B")
        for p in agent.clean_object(trip())["places"]:
            self.assertTrue(p["maps_url"].startswith("https://www.google.com/maps/search/?api=1&query="))

    def test_there_are_at_most_twelve(self):
        many = {"kind": "places", "places": [{"name": f"Place {i}"} for i in range(30)]}
        self.assertEqual(len(agent.clean_object(many)["places"]), places.MAX_PLACES)

    def test_far_places_read_in_kilometres(self):
        self.assertEqual(places.distance_words({"walk_min": 7, "distance_m": 520}), "7 min walk")
        self.assertEqual(places.distance_words({"walk_min": 55, "distance_m": 3400}), "3.4 km")
        self.assertEqual(places.distance_words({}), "")


class TestPlacesInTelegram(unittest.TestCase):
    def test_text_has_a_link_per_place_and_escapes(self):
        obj = agent.clean_object(trip(title="Fish <&> chips"))
        card = places.text_html(obj)
        self.assertIn("<b>Fish &lt;&amp;&gt; chips</b>", card)
        self.assertIn("1. <b>Example Roasters</b> · cafe · about 60 kr · open until 22:00", card)
        self.assertIn("Quiet at this hour", card)
        self.assertEqual(card.count("Open in Google Maps"), 3)
        self.assertIn('<a href="https://www.google.com/maps/search/?api=1&amp;query=', card)

    def test_a_card_is_sent_for_each_places_object_only(self):
        obj = agent.clean_object(trip())
        self.assertEqual(len(bot.place_cards([obj, {"kind": "readout"}, "x"])), 1)
        self.assertEqual(bot.place_cards(None), [])

    def test_a_long_list_is_split_between_places(self):
        many = [{"name": f"Example Place {i}", "lat": 1.0 + i / 100, "lon": 2.0, "note": "x" * 200} for i in range(12)]
        obj = agent.clean_object({"kind": "places", "places": many})
        parts = places.text_parts(obj, limit=800)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p) <= 800 for p in parts))
        for part in parts:
            self.assertEqual(part.count("<a "), part.count("</a>"))
            self.assertEqual(part.count("<b>"), part.count("</b>"))
        self.assertEqual(sum(p.count("Open in Google Maps") for p in parts), 12)

    def test_an_old_object_without_the_new_fields_still_reads(self):
        card = places.text_html({"kind": "places", "places": [{"name": "Old Bakery", "lat": 1.5, "lon": 2.5, "address": "Example Road 1"}]})
        self.assertIn("1. <b>Old Bakery</b>", card)
        self.assertIn("query=Old%20Bakery%20Example%20Road%201", card)


class TestPlacesReachTheApp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db.init(os.path.join(self.tmp.name, "hub.db"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_tool_schema_describes_the_new_fields(self):
        tool = next(t["function"] for t in agent.TOOLS if t["function"]["name"] == "emit_object")
        item = tool["parameters"]["properties"]["places"]["items"]["properties"]
        for key in ("name", "lat", "lon", "address", "kind_label", "note", "price", "hours", "url"):
            self.assertIn(key, item)
        self.assertIn("origin", tool["parameters"]["properties"])
        self.assertIn("never list them again in prose", tool["description"])

    def test_a_cli_turn_keeps_the_cleaned_object(self):
        turn = brains.Turn()
        brains.collect_object(turn, "mcp__diablo__emit_object", trip())
        brains.collect_object(turn, "mcp__diablo__emit_object", {"kind": "places", "places": []})
        self.assertEqual(turn.objects, [agent.clean_object(trip())])

    def test_an_empty_object_is_a_tool_error(self):
        out = mcp_server.handle({"method": "tools/call", "params": {"name": "emit_object", "arguments": {"kind": "places"}}})
        self.assertTrue(out["isError"])

    def test_the_api_agent_keeps_the_object(self):
        calls = [{"id": "1", "function": {"name": "emit_object", "arguments": json.dumps(trip())}}]
        answers = iter([{"role": "assistant", "content": "", "tool_calls": calls}, {"role": "assistant", "content": "Three ideas, sir."}])
        with mock.patch.object(agent.llm, "chat", side_effect=lambda *a, **k: next(answers)):
            reply, objects = agent.run_agent("what is near the station?", {}, None, {})
        self.assertEqual(reply, "Three ideas, sir.")
        self.assertEqual(objects, [agent.clean_object(trip())])


if __name__ == "__main__":
    unittest.main()

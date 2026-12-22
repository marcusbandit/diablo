"""Orders that start on something new in a connection (hub/parts/orders/polling.py): a tool looked at every so often."""

import asyncio
import json
import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import components, db, happened
from hub.parts.connections import store as links
from hub.parts.orders import cards, finding, orders, polling, store, taking
from hub.parts.reminders import schedules
from tests.test_connections import Case as Connected

EVENTS = {"name": "list_events", "title": "List the events", "inputSchema": {"type": "object", "required": ["calendar"], "properties": {
    "calendar": {"type": "string"}, "days": {"type": "integer"}, "tags": {"type": "array"}}}}
ADD = {"name": "add_event", "title": "Add an event", "inputSchema": {"type": "object", "properties": {"what": {"type": "string"}}}}


def event(number, title="Standup", **more):
    return {"id": f"e{number}", "summary": title, **more}


class Case(Connected):
    def setUp(self):
        super().setUp()
        self.notes.tools = [EVENTS, ADD]
        for target, name, new in ((components, "on", lambda name: True), (components, "tool_on", lambda name: True), (components, "main_hub", lambda: True)):
            patch = mock.patch.object(target, name, new=new)
            patch.start()
            self.addCleanup(patch.stop)
        self.started = []
        patch = mock.patch.object(taking, "start", new=lambda order, event, client_id, manual=False: self.started.append(event) or schedules._add_run(
            {**taking.row_of(order, event, client_id), "state": "done", "finished": time.time(), "hub": "box"}))
        patch.start()
        self.addCleanup(patch.stop)
        self.now = taking.midnight() + 36 * 3600
        self.add()
        self.gate("allow", "list_events")
        self.lists(event(1), event(2))

    def lists(self, *events):
        self.notes.result = {"content": [{"type": "text", "text": json.dumps({"events": list(events)})}]}

    def order(self, look=None, **more):
        return orders.create(**{"text": "Prepare me for it", "kind": "connection.poll", "look": {"tool": "notes-list_events", "arguments": {"calendar": "work"}, **(look or {})}, **more})

    def look(self, later=15 * 60 + 1):
        """Goes on in time, and lets the loop come round."""
        self.now += later
        with mock.patch.object(time, "time", lambda: self.now):
            asyncio.run(polling.tick())

    def titles(self):
        return [each["title"] for each in self.started]


class Looking(Case):
    def test_a_new_thing_starts_it_once_with_the_thing_as_its_input(self):
        self.order()
        self.look(0)
        self.assertEqual(self.started, [])
        self.lists(event(3, "Demo", link="https://video.example.com/3"), event(1), event(2))
        self.look()
        self.look()
        self.assertEqual(self.titles(), ["Notes: Demo"])
        self.assertIn("link: https://video.example.com/3", self.started[0]["text"])
        self.assertFalse(self.started[0]["proven"])
        self.assertEqual(self.notes.ran[0], ("list_events", {"calendar": "work"}))

    def test_it_looks_no_sooner_than_it_should(self):
        self.order({"every": 30})
        self.look(0)
        self.look(20 * 60)
        self.assertEqual(len(self.notes.ran), 1)
        self.look(11 * 60)
        self.assertEqual(len(self.notes.ran), 2)
        self.assertEqual(orders.public(store.get(1))["looks"]["cap"], 48)

    def test_the_looks_of_a_day_have_an_end(self):
        self.order()
        with mock.patch.object(polling, "most", return_value=2):
            for _ in range(5):
                self.look()
        self.assertEqual(len(self.notes.ran), 2)

    def test_a_changed_thing_starts_it_only_when_it_wants_that(self):
        self.order()
        self.order({"changed": True}, title="Changes")
        self.look(0)
        self.lists(event(1, "Moved"), event(2))
        self.look()
        self.look()
        self.assertEqual(self.titles(), ["Notes: Moved"])
        self.lists(event(1, "Moved again"), event(2))
        self.look()
        self.assertEqual(self.titles(), ["Notes: Moved", "Notes: Moved again"])

    def test_a_thing_that_was_away_for_a_while_is_not_new(self):
        self.order()
        self.look(0)
        self.lists(event(1))
        self.look()
        self.lists(event(1), event(2))
        self.look()
        self.assertEqual(self.started, [])

    def test_an_empty_list_first_and_then_one(self):
        self.order()
        self.lists()
        self.look(0)
        self.lists(event(1))
        self.look()
        self.assertEqual(self.titles(), ["Notes: Standup"])

    def test_a_restart_between_starting_and_knowing_starts_nothing_twice(self):
        self.order()
        self.look(0)
        self.lists(event(3))
        with mock.patch.object(store, "know", side_effect=RuntimeError):
            self.look()
        self.look()
        self.assertEqual(len(self.started), 1)

    def test_filters_narrow_it_by_all_of_its_words(self):
        self.order(filters={"text": "video.example.com"})
        self.look(0)
        self.lists(event(3, link="https://video.example.com/3"), event(4))
        self.look()
        self.assertEqual(len(self.started), 1)

    def test_what_came_while_it_was_paused_starts_nothing(self):
        self.order()
        self.look(0)
        orders.act(1, "pause")
        self.lists(event(3))
        self.look()
        orders.act(1, "resume")
        self.look()
        self.lists(event(3), event(4, "After"))
        self.look()
        self.assertEqual(self.titles(), ["Notes: After"])

    def test_another_look_learns_anew(self):
        self.order()
        self.look(0)
        self.assertTrue(store.get(1)["newest"])
        orders.edit(1, look={"every": 30})
        self.assertTrue(store.get(1)["newest"])
        orders.edit(1, look={"arguments": {"calendar": "home"}})
        self.assertIsNone(store.get(1)["newest"])
        self.lists(event(7))
        self.look()
        self.assertEqual(self.started, [])
        self.assertEqual(self.notes.ran[-1], ("list_events", {"calendar": "home"}))


class Failing(Case):
    def test_only_a_tool_he_always_allows_is_looked_at(self):
        with self.assertRaises(schedules.Problem):
            self.order({"tool": "notes-add_event", "arguments": {}})
        self.order()
        self.gate("ask", "list_events")
        self.look(0)
        self.assertEqual(self.notes.ran, [])
        self.assertTrue(orders.public(store.get(1))["looks"]["error"])

    def test_he_hears_once_that_it_cannot_see_and_what_came_meanwhile_still_counts(self):
        self.order()
        self.look(0)
        self.notes.result = {"isError": True, "content": []}
        for _ in range(6):
            self.look(3600 * 2)
        self.assertEqual(len([m for m in db.get_messages(50) if m["role"] == "assistant"]), 1)
        self.lists(event(1), event(3, "Demo"))
        self.look(3600 * 2)
        self.assertEqual(self.titles(), ["Notes: Demo"])
        self.assertEqual(orders.public(store.get(1))["looks"]["error"], "")

    def test_a_key_of_his_never_reaches_the_run(self):
        from tests.test_connections import KEY
        self.order()
        self.look(0)
        self.lists(event(3, note=KEY))
        self.look()
        self.assertNotIn(KEY, json.dumps(self.started))

    def test_what_it_is_asked_with_has_to_fit_the_tool(self):
        for look in ({"arguments": {}}, {"arguments": {"calendar": "work", "colour": "red"}}, {"arguments": {"calendar": "work", "days": "soon"}}, {"every": 4}, {"every": 1441}):
            with self.assertRaises(schedules.Problem, msg=str(look)):
                self.order(look)
        made = self.order({"tool": "mcp__connections__notes-list_events", "arguments": {"calendar": "work", "days": "7", "tags": "a, b"}})
        self.assertEqual(made["look"]["arguments"], {"calendar": "work", "days": 7, "tags": ["a", "b"]})

    def test_a_name_can_change_while_its_tool_is_away(self):
        self.order()
        links.change("notes", enabled=0)
        self.assertEqual(orders.edit(1, title="Soon")["title"], "Soon")

    def test_the_card_shows_the_tool_and_what_it_is_asked(self):
        asked = cards.propose({"text": "Prepare me", "kind": "connection.poll", "look": {"tool": "notes-list_events", "arguments": {"calendar": "work"}, "every": 60}})
        shown = {field["label"]: field["value"] for field in asked["approval"]["fields"]}
        self.assertEqual((shown["When"], shown["Inputs"]), ("Notes, List the events, something new, every 60 minutes", "calendar: work"))


class Finding(Case):
    def found(self, result, key=""):
        return [finding.title(each["thing"]) for each in finding.found(result, key).values()]

    def text(self, words):
        return self.found({"content": [{"type": "text", "text": words}]})

    def test_the_list_is_found_in_what_a_tool_says(self):
        cases = [(json.dumps([{"id": 1, "name": "a"}, {"id": 2, "name": "b"}]), ["a", "b"]),
                 (json.dumps({"data": {"things": [{"id": 1, "name": "a"}]}}), ["a"]),
                 (json.dumps({"id": 5, "title": "One issue", "labels": [{"id": 1, "name": "bug"}]}), ["One issue"]),
                 (json.dumps({"next": None, "items": []}), []),
                 ("Found 2 events:\n- Demo\n- Standup\n", ["Demo", "Standup"]), ("1. Demo\n2. Standup", ["Demo", "Standup"]),
                 ("No events found.", []), ("The door is open", ["The door is open"]), ("One\nmore\n\nTwo", ["One more", "Two"])]
        for words, wanted in cases:
            with self.subTest(words):
                self.assertEqual(self.text(words), wanted)

    def test_structured_content_comes_first(self):
        self.assertEqual(self.found({"structuredContent": {"items": [{"id": 1, "title": "a"}]}, "content": [{"type": "text", "text": "x\ny"}]}), ["a"])
        self.assertEqual(self.found({"structuredContent": {"result": "- a\n- b"}}), ["a", "b"])

    def test_the_days_of_one_event_are_one_thing_and_a_named_key_wins(self):
        rows = {"structuredContent": [{"uid": "x", "title": "Mon", "slot": 1}, {"uid": "x", "title": "Tue", "slot": 2}]}
        self.assertEqual(self.found(rows), ["Mon"])
        self.assertEqual(self.found(rows, "slot"), ["Mon", "Tue"])


del Connected

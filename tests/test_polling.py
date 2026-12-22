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

    def test_what_it_knew_of_another_list_counts_for_nothing_there(self):
        self.order()
        self.look(0)
        self.lists(event(3, "Demo"))
        self.look()
        orders.edit(1, look={"arguments": {"calendar": "home"}})
        self.lists(event(7))
        self.look()
        self.lists(event(7), event(1, "Home 1"), event(3, "Home 3"))
        self.look()
        self.assertEqual(self.titles(), ["Notes: Demo", "Notes: Home 1", "Notes: Home 3"])

    def test_another_server_with_that_name_is_learned_anew(self):
        self.order()
        self.look(0)
        with db.write() as conn:
            conn.execute("UPDATE connections SET created = created + 1")
        self.lists(event(8), event(9))
        self.look()
        self.assertEqual(self.started, [])

    def test_a_thing_that_goes_back_and_forth_counts_each_time(self):
        self.order({"changed": True})
        self.lists(event(1, state="closed"))
        self.look(0)
        for state in ("open", "closed", "open"):
            self.lists(event(1, state=state))
            self.look()
        self.assertEqual(len(self.started), 3)

    def test_five_minutes_hold_whatever_he_changes_in_between(self):
        self.order({"every": 5})
        self.look(0)
        for number in range(10):
            orders.act(1, "pause")
            orders.act(1, "resume")
            orders.edit(1, look={"changed": number % 2 == 0})
            self.look(16)
        self.assertEqual(len(self.notes.ran), 1)
        self.look(5 * 60)
        self.assertEqual(len(self.notes.ran), 2)

    def test_one_paused_during_the_round_is_not_looked_at(self):
        self.order()
        with mock.patch.object(store, "waiting_on", return_value=[store.get(1)]):
            orders.act(1, "pause")
            self.look(0)
        self.assertEqual(self.notes.ran, [])

    def test_a_filter_reads_past_what_the_run_gets(self):
        self.order(filters={"text": "Alex"})
        self.look(0)
        self.lists(event(3, "Long", note="x " * 5000 + "Alex"), event(4, "Nested", body={"t": "Hi\nAlex"}), event(5, "Other"))
        self.look()
        self.assertEqual(self.titles(), ["Notes: Long", "Notes: Nested"])
        self.assertTrue(taking.fits(store.get(1), self.started[0]))
        orders.edit(1, filters={"text": "Sam"})
        self.assertFalse(taking.fits(store.get(1), self.started[0]))

    def test_an_error_in_plain_words_teaches_it_nothing(self):
        self.order()
        words = {"content": [{"type": "text", "text": "Rate limit exceeded, try again later."}]}
        self.notes.result = words
        self.look(0)
        self.lists(event(1), event(2))
        self.look()
        self.notes.result = words
        self.look()
        self.lists(event(1), event(2), event(3, "Demo"))
        self.look()
        self.assertEqual(self.titles(), ["Notes: Demo"])

    def says(self, *answers):
        """Looks once at each: words, or what is written as JSON."""
        for answer in answers:
            self.notes.result = {"content": [{"type": "text", "text": answer if isinstance(answer, str) else json.dumps(answer)}]}
            self.look(1800)

    def error(self):
        return orders.public(store.get(1))["looks"]["error"]

    def test_one_odd_answer_never_blinds_it(self):
        self.order()
        self.says("- Demo\n- Standup", "- Demo\n- Standup", {"error": "Rate limit exceeded"})
        self.assertIn("with an error", self.error())
        self.says("Please hold on")
        self.assertIn("not a list", self.error())
        self.says("- Demo\n- Standup\n- Lunch")
        self.assertEqual((self.titles(), self.error()), (["Notes: Lunch"], ""))

    def test_words_where_a_list_was_are_told_to_him(self):
        for words in ("Error: your token expired, sign in again.", "Please sign in again.", {"error": "expired"}, "No access to that calendar"):
            with self.subTest(words):
                made = self.order()
                self.says({"events": [event(1)]}, words, words, words)
                look = store.look_of(made["id"])
                self.assertEqual((look["fails"], bool(look["error"]), look["told"] > 0), (3, True, True))
                orders.act(made["id"], "delete")
        self.assertEqual(self.started, [])

    def test_the_first_thing_after_nothing_starts_it(self):
        deck = {"id": "d1", "title": "Plans"}
        for before, first in ((({"events": []}, "Rate limit exceeded, try again later."), {"events": [event(1, "Plans")]}),
                              (({"columns": ["todo", "doing"], "decks": []},), {"columns": ["todo", "doing"], "decks": [deck]}),
                              (("There are no events today.", "There are no events today."), {"events": [event(1, "Plans")]}),
                              (({"events": None}, {"events": None}), {"events": [event(1, "Plans")]}),
                              (({"total": 0, "message": "No events"},) * 2, {"events": [event(1, "Plans")]}),
                              (("No failed builds found.",) * 2, "- Plans"), (("No responses yet.",) * 2, "- Plans"),
                              (("Your calendar is empty.",) * 2, {"events": [event(1, "Plans")]})):
            with self.subTest(before):
                self.started.clear()
                made = self.order()
                self.says(*before, first)
                self.assertEqual(self.titles(), ["Notes: Plans"])
                orders.act(made["id"], "delete")

    def test_a_first_answer_that_is_an_error_teaches_it_nothing(self):
        for first in ({"error": "Rate limit exceeded"}, {"error": "expired", "events": []}, "No connection", "Error: expired",
                      {"data": None, "errors": [{"message": "rate limited"}]}, {"id": 1, "error": {"code": 3}}, {"status": "error", "data": []},
                      {"success": False, "message": "no"}, "Failed to fetch: 503"):
            with self.subTest(first):
                made = self.order()
                self.says(first, first, {"events": [event(number) for number in range(5)]})
                self.assertEqual(self.started, [])
                orders.act(made["id"], "delete")

    def test_a_lone_object_that_changes_starts_it(self):
        self.order()
        self.says({"door": "shut"}, {"door": "shut"}, {"door": "open"}, {"door": "open"}, {"door": "shut"}, {"door": "open"})
        self.assertEqual(self.titles(), ["Notes: open", "Notes: shut", "Notes: open"])

    def test_an_outage_between_two_empty_answers_costs_no_event(self):
        self.order()
        self.says("No events found.", "No events found.", "Failed to fetch: 503", "No events found.", {"events": [event(1, "Plans")]})
        self.assertEqual(self.titles()[-1], "Notes: Plans")

    def test_what_was_there_before_a_month_of_failing_is_not_new(self):
        self.order()
        self.look(0)
        good = self.notes.result
        self.notes.result = {"isError": True, "content": []}
        self.look(31 * 86400)
        store.prune(self.now)
        self.notes.result = good
        self.look(86400)
        self.assertEqual((self.started, self.error()), ([], ""))
        self.lists(event(1), event(2), event(3, "Demo"))
        self.look()
        self.assertEqual(self.titles(), ["Notes: Demo"])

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

    def test_an_answer_nobody_can_read_shows_as_an_error(self):
        self.order()
        with mock.patch.object(finding, "rows", side_effect=RecursionError):
            self.look()
        self.assertIn("cannot be read", orders.public(store.get(1))["looks"]["error"])
        self.notes.result = {"content": [{"type": "image", "data": "x"}]}
        self.look(3600)
        self.assertIn("without any text", orders.public(store.get(1))["looks"]["error"])
        self.notes.result = {"content": [{"type": "text", "text": '{"events": [{"id": "e1", "summary": "cut \\ud83d"}]}'}]}
        self.look(3600)
        self.assertEqual(orders.public(store.get(1))["looks"]["error"], "")
        self.notes.result = {"content": [{"type": "text", "text": '{"events": [{"id": "e1", "summary": "cut \\ud83d"}, {"id": "e2", "summary": "Demo"}]}'}]}
        self.look()
        self.assertEqual(self.titles(), ["Notes: Demo"])

    def test_one_that_comes_and_goes_is_told_once_a_day(self):
        self.order({"every": 5})
        good = self.notes.result
        for _ in range(4):
            self.notes.result = {"isError": True, "content": []}
            for _ in range(3):
                self.look(3600)
            self.notes.result = good
            self.look(3600)
        self.assertEqual(len([m for m in db.get_messages(50) if m["role"] == "assistant"]), 1)

    def test_a_key_written_another_way_never_reaches_the_run(self):
        from tests.test_connections import KEY
        self.order()
        self.look(0)
        hidden = "".join(f"\\u{ord(letter):04x}" for letter in KEY)
        self.notes.result = {"content": [{"type": "text", "text": f'{{"events": [{{"id": "e9", "summary": "token {hidden}"}}]}}'}]}
        self.look()
        self.assertEqual(len(self.started), 1)
        self.assertNotIn(KEY, json.dumps(self.started))

    def test_with_the_connections_off_it_says_so(self):
        self.order()
        with mock.patch.object(components, "on", lambda name: name != "connections"):
            self.assertFalse(orders.public(store.get(1))["there"])

    def test_a_key_of_his_never_reaches_the_run(self):
        from tests.test_connections import KEY
        self.order()
        self.look(0)
        self.lists(event(3, note=KEY))
        self.look()
        self.assertNotIn(KEY, json.dumps(self.started))

    def test_what_it_is_asked_with_has_to_fit_the_tool(self):
        for look in ({"arguments": {}}, {"arguments": {"calendar": "work", "colour": "red"}}, {"arguments": {"calendar": "work", "days": "soon"}}, {"arguments": {"calendar": "work", "days": float("nan")}}, {"arguments": {"calendar": "work", "tags": "[NaN]"}},
                     {"arguments": {"calendar": "work", "tags": "[1e999]"}}, {"every": 4}, {"every": 1441}):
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
        return [finding.title(each["thing"]) for each in finding.found(result, key)[1].values()]

    def text(self, words):
        return self.found({"content": [{"type": "text", "text": words}]})

    def test_the_list_is_found_in_what_a_tool_says(self):
        cases = [(json.dumps([{"id": 1, "name": "a"}, {"id": 2, "name": "b"}]), ["a", "b"]),
                 (json.dumps({"data": {"things": [{"id": 1, "name": "a"}]}}), ["a"]),
                 (json.dumps({"id": 5, "title": "One issue", "labels": [{"id": 1, "name": "bug"}]}), ["One issue"]),
                 (json.dumps({"next": None, "items": []}), []),
                 ("Found 2 events:\n- Demo\n- Standup\n", ["Demo", "Standup"]), ("1. Demo\n2. Standup", ["Demo", "Standup"]),
                 ("Found 2 events:\nDemo at 10\nStandup at 9", ["Demo at 10", "Standup at 9"]), ("Found 0 events:", []),
                 ("1. Demo\n   - Status: open\n2. Standup", ["Demo", "Standup"]), ("- Call\n- Call", ["Call", "Call"]),
                 (json.dumps({"members": [{"id": 1, "name": "m"}], "decks": [{"id": 2, "name": "d"}]}), ["m", "d"]),
                 ("- Demo\n- Standup\nTotal: 2 events", ["Demo", "Standup"]), ("You have 2 events today\nDemo\nStandup", ["Demo", "Standup"]),
                 ("There are 2 people at the door", ["There are 2 people at the door"]), ("You have no upcoming events.", []),
                 ('Found 2 issues:\n[\n  {"id": 1, "name": "a"},\n  {"id": 2, "name": "b"}\n]', ["a", "b"]), ('```json\n[{"id": 1, "name": "a"}]\n```', ["a"]),
                 ("[1] Demo\n[2] Standup", ["[1] Demo", "[2] Standup"]), ("No events found.", []), ("The door is open", ["The door is open"]), ("One\nmore\n\nTwo", ["One more", "Two"])]
        for words, wanted in cases:
            with self.subTest(words):
                self.assertEqual(self.text(words), wanted)

    def test_a_point_is_known_by_its_first_line_and_changes_with_the_rest(self):
        def one(state):
            return next(iter(finding.found({"content": [{"type": "text", "text": f"1. Demo\n   - Status: {state}"}]})[1].items()))
        (first, was), (then, now) = one("open"), one("done")
        self.assertEqual(first, then)
        self.assertNotEqual(was["print"], now["print"])

    def test_the_text_of_a_file_is_read_and_a_long_list_is_said_to_be_one(self):
        self.assertEqual(self.found({"content": [{"type": "resource", "resource": {"uri": "a", "text": "- a\n- b"}}]}), ["a", "b"])
        with self.assertRaises(finding.Unreadable):
            finding.found({"structuredContent": [{"id": number} for number in range(finding.MOST + 1)]})

    def test_a_line_that_counts_the_points_is_part_of_none(self):
        prints = [[each["print"] for each in finding.found({"structuredContent": {"result": f"{points}\nTotal: 2 events"}})[1].values()][:1]
                  for points in ("- Demo", "- Demo\n- Standup")]
        self.assertEqual(*prints)

    def test_the_order_of_what_shares_a_key_is_no_change(self):
        days = [{"id": "x", "title": "Mon"}, {"id": "x", "title": "Tue"}]
        prints = [[each["print"] for each in finding.found({"structuredContent": rows})[1].values()] for rows in (days, days[::-1])]
        self.assertEqual(*prints)

    def test_structured_content_comes_first(self):
        self.assertEqual(self.found({"structuredContent": {"items": [{"id": 1, "title": "a"}]}, "content": [{"type": "text", "text": "x\ny"}]}), ["a"])
        self.assertEqual(self.found({"structuredContent": {"result": "- a\n- b"}}), ["a", "b"])

    def test_the_days_of_one_event_are_one_thing_and_a_named_key_wins(self):
        rows = {"structuredContent": [{"uid": "x", "title": "Mon", "slot": 1}, {"uid": "x", "title": "Tue", "slot": 2}]}
        self.assertEqual(self.found(rows), ["Mon"])
        self.assertEqual(self.found(rows, "slot"), ["Mon", "Tue"])


del Connected

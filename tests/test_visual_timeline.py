import json
import re
import unittest
from pathlib import Path
from unittest import mock

from hub import character, lockguard, mcp_server, tools
from hub.parts.desktop import pointing, timeline

SCREEN = {"x": 2560, "y": 0, "w": 1920, "h": 1080}
DOC = Path(__file__).resolve().parent.parent / "docs" / "timeline.md"


def items(*raw):
    return {"items": list(raw)}


def played(doc, screen=SCREEN):
    clean = timeline.validate(doc)
    assert isinstance(clean, dict), clean
    return pointing.clean_payload(timeline.plan(clean, screen, show="t1"))


class Validate(unittest.TestCase):
    def test_the_sample_is_valid(self):
        doc = timeline.validate(timeline.SAMPLE)
        self.assertIsInstance(doc, dict)
        self.assertEqual(len(doc["items"]), len(timeline.SAMPLE["items"]))

    def test_the_worked_example_in_the_doc_is_valid_and_is_the_sample(self):
        block = re.findall(r"```json\n(.*?)```", DOC.read_text(), re.S)[-1]
        example = json.loads(block)
        self.assertIsInstance(timeline.validate(example), dict)
        self.assertEqual(example, timeline.SAMPLE)

    def test_defaults_fill_kind_at_id_direction_and_hold(self):
        doc = timeline.validate([{"text": "One"}, {"text": "Two"}, {"at": 2000, "text": "Three"}, {"text": "Four"}])
        self.assertEqual([i["kind"] for i in doc["items"]], ["card"] * 4)
        self.assertEqual([i["at"] for i in doc["items"]], [0, 600, 2000, 2600])
        self.assertEqual([i["id"] for i in doc["items"]], ["1", "2", "3", "4"])
        self.assertEqual((doc["direction"], doc["hold"], doc["title"]), ("right", 20, ""))

    def test_a_json_string_is_read(self):
        self.assertIsInstance(timeline.validate(json.dumps(timeline.SAMPLE)), dict)

    def test_connectors_default_to_the_items_around_them(self):
        doc = timeline.validate(items({"id": "a", "text": "A"}, {"kind": "label", "text": "note"},
                                      {"kind": "connector"}, {"kind": "step", "id": "b", "text": "B"}))
        connector = doc["items"][2]
        self.assertEqual((connector["from"], connector["to"]), ("a", "b"))
        self.assertEqual(doc["items"][1]["near"], "a")

    def test_references_by_place_in_the_list_work(self):
        doc = timeline.validate(items({"id": "a", "text": "A"}, {"text": "B"}, {"kind": "connector", "from": 1, "to": 2}))
        self.assertEqual((doc["items"][2]["from"], doc["items"][2]["to"]), ("a", "2"))

    def test_bad_documents_are_refused_with_the_item_and_the_field(self):
        cases = [
            ("{x", "not JSON"),
            (42, "give the timeline"),
            ({"items": []}, "at least one item"),
            ({"items": [{"text": "a"}] * 25}, "25 items, at most 24"),
            ({"items": [{"text": "a"}], "speed": 2}, 'unknown field "speed" at the top'),
            ({"items": [{"text": "a"}], "direction": "up"}, "direction is right or down"),
            ({"items": [{"text": "a"}], "hold": 500}, "hold is the seconds"),
            ({"items": [{"text": "a"}], "title": "x" * 61}, "title is 61 characters, at most 60"),
            (items("card"), "item 1 is not an object"),
            (items({"kind": "box", "text": "a"}), 'item 1: kind "box" is not one of'),
            (items({"text": "a", "start": 0}), 'item 1 (card): unknown field "start"; a card takes at, kind, id, title, text'),
            (items({"at": -5, "text": "a"}), "item 1 (card): at is milliseconds from the start"),
            (items({"at": 90000, "text": "a"}), "0 to 60000"),
            (items({"at": "soon", "text": "a"}), "at is milliseconds"),
            (items({"at": 900, "text": "a"}, {"at": 100, "text": "b"}), "item 2 (card) starts at 100 ms, before the item above it at 900 ms"),
            (items({"kind": "card"}), "item 1 (card): give a title, a text or both"),
            (items({"kind": "step"}), "item 1 (step): text is required"),
            (items({"kind": "card", "text": "x" * 141}), "item 1 (card): text is 141 characters, at most 140"),
            (items({"kind": "card", "title": ["a"]}), "item 1 (card): title must be text"),
            (items({"kind": "bar", "text": "x"}), "item 1 (bar): value must be a number"),
            (items({"kind": "bar", "text": "x", "value": -1}), "value must be a number, 0 or more"),
            (items({"kind": "bar", "text": "x", "value": True}), "value must be a number"),
            (items({"kind": "bar", "text": "x", "value": 1, "max": 0}), "item 1 (bar): max must be a number above 0"),
            (items({"kind": "connector"}), "item 1 (connector): no card, step or bar before it"),
            (items({"text": "a"}, {"kind": "connector"}), "item 2 (connector): no card, step or bar after it"),
            (items({"text": "a"}, {"text": "b"}, {"kind": "connector", "to": "db"}), 'item 3 (connector): to "db" names no item'),
            (items({"text": "a"}, {"kind": "label", "text": "n"}, {"text": "b"}, {"kind": "connector", "from": 2, "to": 3}),
             'item 4 (connector): from "2" is a label'),
            (items({"text": "a"}, {"text": "b"}, {"kind": "connector", "from": 1, "to": 1}), 'from and to are both "1"'),
            (items({"text": "a"}, {"kind": "label", "text": "n", "near": "zz"}), 'item 2 (label): near "zz" names no item'),
            (items({"id": "a", "text": "a"}, {"id": "a", "text": "b"}), 'item 2 (card): id "a" is already item 1\'s'),
            (items({"id": "x" * 25, "text": "a"}), "id is a short name or number"),
            (items({"at": 59800, "text": "a"}, {"text": "b"}), "item 2 (card) comes 600 ms after the item above, past 60000 ms"),
            (items({"kind": "bar", "text": "x", "value": 10 ** 20}), "is too long to show; at most 16 characters"),
            (items({"kind": "bar", "id": "a", "text": "a", "value": 1}, {"kind": "label", "text": "n"},
                   {"kind": "bar", "id": "b", "text": "b", "value": 2}, {"kind": "connector", "from": "a", "to": "b"}),
             '"a" and "b" are bars of the same chart'),
        ]
        for doc, words in cases:
            with self.subTest(doc=str(doc)[:60]):
                out = timeline.validate(doc)
                self.assertIsInstance(out, str)
                self.assertIn(words, out)


class Plan(unittest.TestCase):
    def test_every_item_becomes_a_piece_with_its_start_time_in_order(self):
        beat = played(timeline.SAMPLE)
        pieces = beat["marks"][1:]
        self.assertEqual(beat["marks"][0]["kind"], "title")
        self.assertEqual([m["at"] for m in pieces], [i["at"] for i in timeline.SAMPLE["items"]])
        self.assertEqual([m["kind"] for m in pieces],
                         ["choice", "edge", "choice", "edge", "choice", "edge", "choice", "bar", "bar", "bar", "bar", "note", "choice"])
        self.assertEqual([m.get("num") for m in pieces if m["kind"] == "choice"], [1, 2, 3, 4, None])
        self.assertTrue(beat["keep"])
        self.assertEqual(beat["count"], 1)

    def test_it_stays_up_until_hold_seconds_after_the_last_item(self):
        self.assertEqual(played(timeline.SAMPLE)["linger"], 25.8)
        self.assertEqual(played(items({"at": 60000, "text": "late"}) | {"hold": 60})["linger"], timeline.MAX_LINGER)

    def test_everything_sits_on_the_focused_monitor(self):
        for screen in (SCREEN, {"x": 0, "y": 0, "w": 5120, "h": 1440}, {"x": 0, "y": 0, "w": 1280, "h": 800}):
            for m in played(timeline.SAMPLE, screen)["marks"]:
                box = m["box"]
                with self.subTest(screen=screen, kind=m["kind"]):
                    self.assertGreaterEqual(box["x"], screen["x"])
                    self.assertLessEqual(box["x"] + box["w"], screen["x"] + screen["w"])
                    self.assertGreaterEqual(box["y"], screen["y"])
                    self.assertLessEqual(box["y"] + box["h"], screen["y"] + screen["h"])

    def test_cards_never_overlap(self):
        beat = played(timeline.SAMPLE)
        boxes = [m["box"] for m in beat["marks"] if m["kind"] in ("choice", "note")]
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                apart = a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"]
                self.assertTrue(apart, (a, b))

    def test_a_chain_of_steps_stays_on_one_row_and_a_new_kind_starts_the_next(self):
        beat = played(timeline.SAMPLE)
        steps = [m["box"] for m in beat["marks"] if m.get("num")]
        self.assertEqual(len({s["y"] for s in steps}), 1)
        self.assertEqual([s["x"] for s in steps], sorted(s["x"] for s in steps))
        bars = [m["box"] for m in beat["marks"] if m["kind"] == "bar"]
        self.assertGreater(bars[0]["y"], steps[0]["y"] + steps[0]["h"])

    def test_bars_are_scaled_to_the_largest_value_or_max(self):
        bars = [m for m in played(timeline.SAMPLE)["marks"] if m["kind"] == "bar"]
        self.assertEqual([b["fill"] for b in bars], [0.643, 0.129, 1.0, 0.25])
        self.assertEqual(bars[2]["value"], "1400 ms")
        capped = [m for m in played(items({"kind": "bar", "text": "a", "value": 5, "max": 10}))["marks"] if m["kind"] == "bar"]
        self.assertEqual(capped[0]["fill"], 0.5)

    def test_a_label_under_a_bar_keeps_the_chart_whole(self):
        doc = items({"kind": "bar", "id": "a", "text": "A", "value": 10}, {"kind": "label", "text": "small"},
                    {"kind": "bar", "text": "B", "value": 1000})
        bars = [m for m in played(doc)["marks"] if m["kind"] == "bar"]
        self.assertEqual([b["fill"] for b in bars], [0.01, 1.0])
        self.assertEqual(bars[0]["box"]["x"], bars[1]["box"]["x"])

    def test_values_show_plainly(self):
        self.assertEqual([timeline.shown(v) for v in (1400, 1234.5, 0.25, 2.0)], ["1400", "1234.5", "0.25", "2"])

    def test_an_untitled_long_step_leaves_room_for_its_number(self):
        step = played(items({"kind": "step", "text": "Turn the spoken question into words with Whisper"}))["marks"][0]
        self.assertEqual((step["text"], step["num"]), ("", 1))
        self.assertGreaterEqual(step["box"]["h"], timeline.HEAD_H + timeline.LINE_H + timeline.PAD)

    def test_a_connector_runs_between_the_borders_of_its_two_cards(self):
        beat = played(timeline.SAMPLE)
        first, edge, second = beat["marks"][1:4]
        self.assertGreaterEqual(edge["start"]["x"], first["box"]["x"] + first["box"]["w"])
        self.assertLessEqual(edge["end"]["x"], second["box"]["x"])

    def test_a_label_sits_under_its_bar(self):
        beat = played(timeline.SAMPLE)
        note = next(m for m in beat["marks"] if m["kind"] == "note")
        last_bar = [m for m in beat["marks"] if m["kind"] == "bar"][-1]
        self.assertGreaterEqual(note["box"]["y"], last_bar["box"]["y"] + last_bar["box"]["h"])

    def test_down_stacks_a_chain_in_a_column(self):
        beat = played(items({"kind": "step", "text": "One"}, {"kind": "connector"}, {"kind": "step", "text": "Two"}) | {"direction": "down"})
        a, b = [m["box"] for m in beat["marks"] if m.get("num")]
        self.assertEqual(a["x"], b["x"])
        self.assertGreater(b["y"], a["y"] + a["h"])

    def test_a_long_chain_shrinks_and_wraps_to_fit(self):
        doc = items(*[{"kind": "step", "text": f"Step number {i}"} for i in range(12)])
        beat = played(doc, {"x": 0, "y": 0, "w": 1280, "h": 800})
        boxes = [m["box"] for m in beat["marks"]]
        self.assertGreater(len({b["y"] for b in boxes}), 1)
        self.assertTrue(all(b["x"] + b["w"] <= 1280 for b in boxes))


class Tool(unittest.TestCase):
    def setUp(self):
        from hub.parts.desktop import screentools

        self.mcp = screentools

    def test_it_is_listed(self):
        tool = tools.spec("show_timeline")
        self.assertEqual(tool["inputSchema"]["required"], ["items"])
        for words in ("one JSON document in one call", "card", "step", "bar", "label", "connector", "at (milliseconds"):
            self.assertIn(words, tool["description"])

    def test_a_call_sends_one_beat(self):
        sent = []
        text = self.mcp.show_timeline(timeline.SAMPLE, screen=SCREEN, send=lambda body: sent.append(body))
        self.assertEqual(len(sent), 1)
        self.assertIsInstance(pointing.clean_payload(sent[0]), dict)
        self.assertIn("Playing 13 items", text)

    def test_a_bad_document_is_refused_before_anything_is_sent(self):
        sent = []
        text = self.mcp.show_timeline({"items": [{"kind": "bar", "text": "x"}]}, screen=SCREEN, send=sent.append)
        self.assertEqual(sent, [])
        self.assertEqual(text, "not shown: item 1 (bar): value must be a number, 0 or more")

    def test_a_failed_send_says_so(self):
        text = self.mcp.show_timeline(timeline.SAMPLE, screen=SCREEN, send=lambda body: "could not reach the hub: down")
        self.assertEqual(text, "not shown: could not reach the hub: down")

    def test_it_goes_through_call(self):
        posted = []
        done = mock.Mock(stdout='{"screen": {"x": 0, "y": 0, "w": 5120, "h": 1440}}\n', stderr="", returncode=0)
        with mock.patch.object(self.mcp, "screen_call", side_effect=lambda path, body: (posted.append((path, body)), (None, {}))[1]), \
                mock.patch("hub.deskbox.run", return_value=done), \
                mock.patch.object(lockguard, "refusal", return_value=None), \
                mock.patch.object(character, "refusal", return_value=None):
            text = mcp_server.call("show_timeline", timeline.SAMPLE)
        self.assertEqual([p for p, _ in posted], ["/v1/screen/marks"])
        self.assertIn("Playing", text)


class Pieces(unittest.TestCase):
    def test_bar_and_note_pieces_pass_the_marks_route(self):
        out = pointing.clean_payload({"show": "s", "n": 0, "keep": True, "marks": [
            {"kind": "bar", "text": "Thinking", "value": "1400 ms", "fill": 3, "box": {"x": 0, "y": 0, "w": 400, "h": 50}, "at": 4200},
            {"kind": "note", "text": "most of it", "box": {"x": 0, "y": 60, "w": 200, "h": 40}, "at": 70000},
            {"kind": "choice", "text": "", "detail": "only a text", "box": {"x": 0, "y": 0, "w": 300, "h": 100}},
        ]})
        bar, note, card = out["marks"]
        self.assertEqual((bar["fill"], bar["value"], bar["at"]), (1.0, "1400 ms", 4200))
        self.assertNotIn("at", note)
        self.assertEqual(card["detail"], "only a text")

    def test_pieces_stay_out_of_a_pointing_beat(self):
        out = pointing.clean_payload({"show": "s", "n": 0, "marks": [{"kind": "bar", "text": "x", "box": {"x": 0, "y": 0, "w": 1, "h": 1}}]})
        self.assertEqual(out["marks"], [])


if __name__ == "__main__":
    unittest.main()

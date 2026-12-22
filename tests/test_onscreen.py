import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db, events, settings, tools
from hub.parts.desktop import diagram, onscreen, textplace
from hub.parts.desktop import screentools
from tests.test_hub_api import HEADERS, ApiCase

SCREEN = {"x": 0, "y": 0, "w": 1920, "h": 1080}


def drawing(title="Kernel"):
    return {"title": title, "beats": [
        {"say": "A program asks the kernel.", "nodes": [{"id": "a", "label": "Program"}, {"id": "k", "label": "Kernel"}],
         "edges": [{"from": "a", "to": "k", "label": "syscall"}]},
        {"say": "The kernel runs it.", "nodes": [{"id": "c", "label": "CPU"}], "edges": [{"from": "k", "to": "c"}]},
    ]}


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.sent = []
        patch = mock.patch.object(events, "_deliver", side_effect=self.sent.append)
        patch.start()
        self.addCleanup(patch.stop)

    def screen_events(self):
        return [e for e in self.sent if e.get("kind") == "screen"]

    def draw(self, title="Kernel", kind="diagram"):
        beats, _ = diagram.plan(drawing(title), SCREEN)
        for n, beat in enumerate(beats):
            beat = dict(beat)
            beat["item"] = {"kind": kind, "title": title, "source": drawing(title)} if n == 0 else {"kind": kind}
            events.publish({"kind": "screen", "marks": beat})
        return beats

    def test_a_drawing_is_one_numbered_item_and_every_beat_carries_it(self):
        beats = self.draw()
        up = onscreen.items()
        self.assertEqual(len(up), 1)
        self.assertEqual((up[0]["kind"], up[0]["title"], up[0]["visible"]), ("diagram", "Kernel", True))
        stamped = [e["marks"]["item"] for e in self.screen_events()]
        self.assertTrue(all(s["id"] == up[0]["id"] and s["kind"] == "diagram" for s in stamped))
        full = onscreen.get(up[0]["id"])
        self.assertEqual(len(full["data"]["beats"]), len(beats))
        self.assertEqual(full["data"]["source"]["title"], "Kernel")
        self.assertNotIn("shown", full["data"])

    def test_a_new_show_hides_the_one_before_and_a_clear_hides_it(self):
        self.draw("First")
        self.draw("Second")
        up = onscreen.items()
        self.assertEqual([row["title"] for row in up], ["Second"])
        self.assertEqual(len(onscreen.items(history=True)), 2)
        events.publish({"kind": "screen", "marks": {"clear": True}})
        self.assertEqual(onscreen.items(), [])

    def test_a_drawing_fades_from_the_store_when_the_overlay_lets_it_go(self):
        self.draw()
        item = onscreen.items()[0]
        later = onscreen.get(item["id"])["until"] + 1
        self.assertEqual(onscreen.items(now=later), [])
        self.assertFalse(onscreen.get(item["id"])["visible"])

    def test_hide_clears_it_and_show_draws_it_again_whole(self):
        self.draw()
        item_id = onscreen.items()[0]["id"]
        self.sent.clear()
        onscreen.hide(item_id)
        self.assertEqual(self.screen_events(), [{"kind": "screen", "marks": {"clear": True}}])
        self.assertEqual(onscreen.items(), [])
        self.sent.clear()
        shown = onscreen.show(item_id, 30)
        self.assertTrue(shown["visible"])
        beats = [e["marks"] for e in self.screen_events()]
        self.assertEqual(len(beats), 1)
        self.assertEqual(beats[0]["say"], "")
        self.assertEqual(beats[0]["linger"], 30)
        self.assertEqual(beats[0]["item"]["id"], item_id)
        ats = [m["at"] for m in beats[0]["marks"]]
        self.assertEqual(ats, sorted(ats))
        self.assertEqual(len(onscreen.items(history=True)), 1)
        self.assertEqual(len(onscreen.get(item_id)["data"]["beats"]), 2)

    def test_edit_swaps_the_drawing_and_draws_it(self):
        self.draw()
        item_id = onscreen.items()[0]["id"]
        beats, _ = diagram.plan(drawing("Kernel, again"), SCREEN)
        self.sent.clear()
        onscreen.edit(item_id, beats=beats, source=drawing("Kernel, again"), title="Kernel, again")
        full = onscreen.get(item_id)
        self.assertEqual(full["title"], "Kernel, again")
        self.assertEqual(full["data"]["source"]["title"], "Kernel, again")
        texts = [m.get("text") for e in self.screen_events() for m in e["marks"]["marks"]]
        self.assertIn("Kernel, again", texts)

    def test_a_card_sent_again_under_its_id_stays_one_item(self):
        events.publish({"kind": "screen", "size": "small", "card": {"id": "mail1", "title": "Mail", "ttl": 60}})
        events.publish({"kind": "screen", "size": "small", "card": {"id": "mail1", "title": "Mail", "ttl": 60}})
        self.assertEqual(len(onscreen.items()), 1)
        self.assertEqual(len(onscreen.items(history=True)), 1)

    def test_the_source_never_goes_out_on_the_stream(self):
        beat = {"show": "s9", "n": 0, "count": 1, "say": "x", "marks": [], "item": {"kind": "diagram", "source": {"a": 1}}}
        events.publish({"kind": "screen", "marks": beat})
        self.assertNotIn("source", self.screen_events()[-1]["marks"]["item"])
        self.assertEqual(onscreen.get(onscreen.items()[0]["id"])["data"]["source"], {"a": 1})
        with mock.patch.object(db, "_conn", None):
            lost = {"show": "s8", "n": 0, "say": "x", "marks": [], "item": {"kind": "diagram", "source": {"a": 1}}}
            events.publish({"kind": "screen", "marks": lost})
        self.assertNotIn("item", lost)

    def test_showing_a_drawing_again_takes_it_from_a_pending_choice(self):
        from hub.parts.desktop import choices

        self.draw()
        item_id = onscreen.items()[0]["id"]
        with mock.patch.object(choices, "replaced") as replaced:
            onscreen.show(item_id)
        self.assertTrue(replaced.call_args.args[0].startswith("re"))

    def test_a_card_edited_to_large_moves_to_the_central_card(self):
        events.publish({"kind": "screen", "size": "small", "card": {"id": "c", "title": "Card", "ttl": 60}})
        item_id = onscreen.items()[0]["id"]
        self.sent.clear()
        onscreen.edit(item_id, card={"title": "Card", "lines": ["more"], "ttl": 60}, size="large")
        self.assertEqual(self.screen_events()[0]["size"], "large")
        self.assertEqual(onscreen.items()[0]["kind"], "panel")

    def test_choices_and_pointing_cannot_be_edited(self):
        self.draw("Pick one", kind="choices")
        item_id = onscreen.items()[0]["id"]
        with self.assertRaises(onscreen.Problem):
            onscreen.edit(item_id, beats=[{"n": 0}])

    def test_cards_are_items_the_newest_three_stay_and_a_drop_takes_one_down(self):
        for n in range(4):
            events.publish({"kind": "screen", "size": "small", "card": {"id": f"c{n}", "title": f"Card {n}", "lines": [], "ttl": 60}})
        up = onscreen.items()
        self.assertEqual([row["title"] for row in up], ["Card 3", "Card 2", "Card 1"])
        self.assertEqual(self.screen_events()[0]["card"]["item"]["kind"], "card")
        self.sent.clear()
        onscreen.hide(up[0]["id"])
        self.assertEqual(self.screen_events(), [{"kind": "screen", "drop": "c3"}])
        self.sent.clear()
        onscreen.edit(up[0]["id"], card={"id": "zz", "title": "Card three", "lines": ["new"], "ttl": 20})
        card = self.screen_events()[0]["card"]
        self.assertEqual((card["id"], card["title"], card["lines"]), ("c3", "Card three", ["new"]))

    def test_a_large_card_is_a_panel_item_and_one_is_up_at_a_time(self):
        events.publish({"kind": "screen", "size": "large", "card": {"id": "p1", "title": "One", "ttl": 60}})
        events.publish({"kind": "screen", "size": "small", "card": {"id": "p2", "title": "List", "sections": [{"items": []}]}})
        up = onscreen.items()
        self.assertEqual([(row["kind"], row["title"]) for row in up], [("panel", "List")])

    def test_clear_takes_everything_down_and_announces(self):
        self.draw()
        events.publish({"kind": "screen", "size": "small", "card": {"id": "c", "title": "Card", "ttl": 60}})
        self.assertEqual(len(onscreen.clear()), 2)
        self.assertEqual(onscreen.items(), [])
        announced = [e for e in self.sent if e.get("kind") == "onscreen"]
        self.assertEqual(announced[-1]["items"], [])

    def test_the_turn_note_names_what_is_up(self):
        self.assertEqual(onscreen.note(), "")
        self.draw()
        note = onscreen.note()
        self.assertIn('diagram "Kernel"', note)
        self.assertIn("on_screen", note)

    def test_the_indicator_is_off_until_turned_on(self):
        self.assertFalse(onscreen.indicator())
        self.assertTrue(onscreen.set_indicator(True))
        self.assertTrue([e for e in self.sent if e.get("kind") == "onscreen"][-1]["indicator"])

    def test_he_follows_the_cursor_until_docked(self):
        first = onscreen.dock()
        self.assertEqual((first["mode"], first["anchor"], first["at"]), ("follow", "bottom-left", 0.0))
        got = onscreen.set_dock(anchor="top-right")
        self.assertEqual((got["mode"], got["x"], got["y"], got["anchor"]), ("dock", 1.0, 0.0, "top-right"))
        self.assertGreater(got["at"], 0)
        self.assertEqual([e for e in self.sent if e.get("kind") == "onscreen"][-1]["dock"], got)

    def test_following_again_keeps_the_place_and_the_stamp_only_goes_up(self):
        docked = onscreen.set_dock(x=0.25, y=0.75)
        self.assertEqual(docked["mode"], "dock")
        self.assertEqual(docked["anchor"], "")
        followed = onscreen.set_dock(mode="follow")
        self.assertEqual((followed["mode"], followed["x"], followed["y"]), ("follow", 0.25, 0.75))
        with mock.patch.object(onscreen, "time", mock.Mock(time=lambda: 1.0)):
            again = onscreen.set_dock(mode="dock")
        self.assertGreater(again["at"], followed["at"])
        self.assertEqual((again["x"], again["y"]), (0.25, 0.75))

    def test_a_place_outside_the_screen_is_held_on_it_and_nonsense_is_refused(self):
        got = onscreen.set_dock(x=7, y=-3)
        self.assertEqual((got["x"], got["y"]), (1.0, 0.0))
        for bad in ({"mode": "float"}, {"anchor": "middle"}):
            with self.assertRaises(ValueError):
                onscreen.set_dock(**bad)
        self.assertEqual(onscreen.dock()["x"], 1.0)

    def test_the_desktop_listing_carries_the_dock(self):
        onscreen.set_dock(anchor="bottom")
        self.assertEqual(onscreen.listing()["dock"]["anchor"], "bottom")

    def point(self, show="p1", now=None, **beat):
        beat = {"show": show, "n": 0, "count": 1, "say": "This one.", "marks": [{"kind": "ring", "box": {"x": 10, "y": 10, "w": 80, "h": 20}}],
                "item": {"kind": "pointing", "title": "This one"}, **beat}
        event = onscreen.observe({"kind": "screen", "marks": beat}, now=now)
        return event["marks"]["item"]["id"]

    def test_his_text_is_beside_the_orb_until_the_panel_is_asked_for(self):
        self.assertEqual(textplace.get(), {"mode": "beside", "corner": "top", "at": 0.0})
        got = onscreen.set_text(corner="top-left")
        self.assertEqual((got["mode"], got["corner"]), ("panel", "top-left"))
        self.assertEqual([e for e in self.sent if e.get("kind") == "onscreen"][-1]["text"], got)
        back = onscreen.set_text(mode="beside")
        self.assertEqual((back["mode"], back["corner"]), ("beside", "top-left"))
        self.assertGreater(back["at"], got["at"])
        self.assertEqual(onscreen.set_text(), back)

    def test_a_text_place_that_does_not_exist_is_refused(self):
        for bad in ({"mode": "float"}, {"corner": "bottom"}):
            with self.assertRaises(ValueError):
                onscreen.set_text(**bad)
        self.assertEqual(textplace.get()["at"], 0.0)

    def test_a_broken_text_setting_reads_as_the_default(self):
        for kept in ("[1]", "{", '{"mode": "x", "corner": 4, "at": true}'):
            settings.set_setting(textplace.KEY, kept)
            self.assertEqual(textplace.get(), {"mode": "beside", "corner": "top", "at": 0.0})

    def test_pointing_fades_beside_the_orb_and_stays_with_the_panel(self):
        self.point(now=1000)
        self.assertEqual(onscreen.items(now=1000 + 3600), [])
        onscreen.set_text(mode="panel")
        item_id = self.point(show="p2", now=1000)
        up = onscreen.items(now=1000 + 3600)
        self.assertEqual([row["id"] for row in up], [item_id])
        self.assertNotIn("left_s", up[0])
        self.assertEqual(onscreen.clear(), [item_id])
        self.assertEqual(self.screen_events()[-1]["marks"], {"clear": True})

    def test_switching_the_panel_takes_the_marks_that_are_up_along(self):
        item_id = self.point(now=1000)
        onscreen.set_text(mode="panel", now=1001)
        self.assertEqual([row["id"] for row in onscreen.items(now=5000)], [item_id])
        onscreen.set_text(mode="beside", now=5000)
        self.assertEqual(onscreen.items(now=5001), [])

    def test_a_spotlight_a_click_step_and_a_drawing_still_end_with_the_panel(self):
        onscreen.set_text(mode="panel")
        self.point(show="a", now=1000, marks=[{"kind": "spotlight", "box": {"x": 1, "y": 1, "w": 9, "h": 9}}])
        self.assertEqual(onscreen.items(now=5000), [])
        self.point(show="b", now=1000, wait="click")
        self.assertEqual(onscreen.items(now=5000), [])
        self.point(show="c", now=1000, item={"kind": "diagram", "title": "D"})
        self.assertEqual(onscreen.items(now=5000), [])
        self.point(show="d", now=1000, lazy=True, marks=[])
        self.assertEqual(len(onscreen.items(now=5000)), 1)
        self.point(show="e", now=1000, caption=True, marks=[{"kind": "spotlight", "box": {"x": 1, "y": 1, "w": 9, "h": 9}}])
        self.assertEqual(len(onscreen.items(now=5000)), 1)

    def test_the_panel_off_mid_show_keeps_the_marks_until_the_desktop_lets_them_go(self):
        now = time.time()
        onscreen.set_text(mode="panel")
        self.point(now=now)
        onscreen.set_text(mode="beside", now=now + 1)
        self.assertEqual(len(onscreen.items(now=now + 5)), 1)
        self.assertEqual(onscreen.items(now=now + 100), [])

    def test_an_event_with_no_database_still_goes_out(self):
        with mock.patch.object(db, "_conn", None):
            event = {"kind": "screen", "card": {"id": "x", "title": "T"}}
            self.assertIs(onscreen.observe(event), event)
        self.assertNotIn("item", event["card"])


class Endpoints(ApiCase):
    def setUp(self):
        super().setUp()
        self.sent = []
        patch = mock.patch.object(events, "_deliver", side_effect=self.sent.append)
        patch.start()
        self.addCleanup(patch.stop)

    def test_marks_with_an_item_come_back_numbered_and_listed(self):
        beats, _ = diagram.plan(drawing(), SCREEN)
        reply = self.client.post("/v1/screen/marks", headers=HEADERS, json={**beats[0], "item": {"kind": "diagram", "title": "Kernel"}})
        self.assertEqual(reply.status_code, 200)
        item_id = reply.json()["item"]
        listed = self.client.get("/v1/screen/items", headers=HEADERS).json()
        self.assertEqual(listed["items"][0]["id"], item_id)
        self.assertFalse(listed["indicator"])
        self.assertEqual(self.client.get(f"/v1/screen/items/{item_id}", headers=HEADERS).json()["kind"], "diagram")
        self.assertEqual(self.client.post(f"/v1/screen/items/{item_id}", headers=HEADERS, json={"action": "hide"}).json()["visible"], False)
        self.assertEqual(self.client.post(f"/v1/screen/items/{item_id}", headers=HEADERS, json={"action": "show"}).json()["visible"], True)
        self.assertEqual(self.client.post("/v1/screen/clear", headers=HEADERS).json()["hidden"], [item_id])
        self.assertEqual(self.client.get("/v1/screen/items/999", headers=HEADERS).status_code, 404)

    def test_a_card_edit_is_cleaned_like_a_new_card(self):
        reply = self.client.post("/v1/screen", headers=HEADERS, json={"title": "Weather", "big": "7"})
        item_id = reply.json()["item"]
        bad = self.client.post(f"/v1/screen/items/{item_id}", headers=HEADERS, json={"action": "edit", "card": {}})
        self.assertEqual(bad.status_code, 400)
        good = self.client.post(f"/v1/screen/items/{item_id}", headers=HEADERS, json={"action": "edit", "card": {"title": "Weather", "big": "9"}})
        self.assertEqual(good.status_code, 200)
        card = [e for e in self.sent if e.get("kind") == "screen"][-1]["card"]
        self.assertEqual((card["id"], card["big"]), (reply.json()["id"], "9"))

    def test_a_malformed_card_edit_is_a_400(self):
        item_id = self.client.post("/v1/screen", headers=HEADERS, json={"title": "Weather"}).json()["item"]
        bad = self.client.post(f"/v1/screen/items/{item_id}", headers=HEADERS, json={"action": "edit", "card": {"ttl": "soon"}})
        self.assertEqual(bad.status_code, 400)

    def test_a_card_keeps_the_arguments_it_was_shown_with(self):
        reply = self.client.post("/v1/screen", headers=HEADERS, json={"title": "Weather", "big": "7", "item": {"source": {"title": "Weather", "big": "7"}}})
        item = self.client.get(f"/v1/screen/items/{reply.json()['item']}", headers=HEADERS).json()
        self.assertEqual(item["data"]["source"], {"title": "Weather", "big": "7"})
        card = [e for e in self.sent if e.get("kind") == "screen"][-1]["card"]
        self.assertNotIn("source", card["item"])

    def test_the_indicator_switch(self):
        self.assertTrue(self.client.post("/v1/screen/indicator", headers=HEADERS, json={"on": True}).json()["indicator"])
        self.assertTrue(self.client.get("/v1/screen/items", headers=HEADERS).json()["indicator"])


    def test_the_dock_switch(self):
        listed = self.client.get("/v1/screen/items", headers=HEADERS).json()
        self.assertEqual(listed["dock"]["mode"], "follow")
        reply = self.client.post("/v1/screen/dock", headers=HEADERS, json={"mode": "dock", "anchor": "top-left"})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual((reply.json()["mode"], reply.json()["anchor"]), ("dock", "top-left"))
        self.assertEqual(self.client.get("/v1/screen/items?full=true", headers=HEADERS).json()["dock"]["anchor"], "top-left")
        self.assertEqual(self.client.post("/v1/screen/dock", headers=HEADERS, json={"anchor": "nowhere"}).status_code, 400)
        self.assertEqual(self.client.post("/v1/screen/dock", json={"mode": "follow"}).status_code, 403)


    def test_the_text_switch(self):
        self.assertEqual(self.client.get("/v1/screen/items", headers=HEADERS).json()["text"]["mode"], "beside")
        reply = self.client.post("/v1/screen/text", headers=HEADERS, json={"corner": "top-right"})
        self.assertEqual((reply.status_code, reply.json()["mode"], reply.json()["corner"]), (200, "panel", "top-right"))
        self.assertEqual(self.client.get("/v1/screen/items?full=true", headers=HEADERS).json()["text"], reply.json())
        self.assertEqual(self.client.post("/v1/screen/text", headers=HEADERS, json={"mode": "nowhere"}).status_code, 400)
        self.assertEqual(self.client.post("/v1/screen/text", json={"mode": "beside"}).status_code, 403)


class Tool(unittest.TestCase):
    def test_text_moves_his_replies_and_says_where(self):
        calls = []

        def call(path, body=None, method="POST"):
            calls.append((path, body, method))
            text = {"mode": "panel", "corner": "top-right"}
            return None, text if method == "POST" else {"text": text, "items": []}

        with mock.patch.object(screentools, "screen_call", side_effect=call):
            moved = screentools.on_screen({"action": "text", "mode": "panel", "corner": "top-right"})
            asked = screentools.on_screen({"action": "text"})
            listed = screentools.on_screen({"action": "list"})
        self.assertEqual(calls[0], ("/v1/screen/text", {"mode": "panel", "corner": "top-right"}, "POST"))
        self.assertEqual(calls[1], ("/v1/screen/items", None, "GET"))
        self.assertEqual((moved, asked), ("your text is in the panel at top-right",) * 2)
        self.assertIn("in the panel at top-right", listed)
        self.assertEqual(screentools.text_line({"mode": "beside"}), "your text is beside your orb")

    def test_place_docks_him_and_says_where(self):
        calls = []

        def call(path, body=None, method="POST"):
            calls.append((path, body, method))
            return None, {"mode": "dock", "anchor": "top-right", "x": 1, "y": 0}

        with mock.patch.object(screentools, "screen_call", side_effect=call):
            text = screentools.on_screen({"action": "place", "anchor": "top-right"})
        self.assertEqual(calls, [("/v1/screen/dock", {"anchor": "top-right"}, "POST")])
        self.assertEqual(text, "your orb is docked at top-right")

    def test_place_with_nothing_asked_reads_where_he_is(self):
        calls = []

        def call(path, body=None, method="POST"):
            calls.append((path, method))
            return None, {"dock": {"mode": "follow", "x": 0, "y": 1}}

        with mock.patch.object(screentools, "screen_call", side_effect=call):
            self.assertEqual(screentools.on_screen({"action": "place"}), "your orb follows his cursor")
        self.assertEqual(calls, [("/v1/screen/items", "GET")])

    def test_place_passes_the_hubs_refusal_on(self):
        with mock.patch.object(screentools, "screen_call", return_value=("anchor is one of top-left", {})):
            self.assertEqual(screentools.on_screen({"action": "place", "mode": "dock", "anchor": "x"}), "anchor is one of top-left")

    def test_a_dragged_dock_is_named_as_such(self):
        reply = {"indicator": False, "dock": {"mode": "dock", "anchor": "", "x": 0.3, "y": 0.6}, "items": []}
        with mock.patch.object(screentools, "screen_call", return_value=(None, reply)):
            self.assertIn("docked where he dragged it", screentools.on_screen({"action": "list"}))

    def test_the_tool_tells_both_assistants_it_exists(self):
        self.assertIn("place", tools.spec("on_screen")["inputSchema"]["properties"]["action"]["enum"])
        self.assertIn("dock", tools.spec("on_screen")["description"])
        self.assertEqual(set(tools.spec("on_screen")["inputSchema"]["properties"]["anchor"]["enum"]), set(onscreen.ANCHORS))

    def test_list_reads_the_store(self):
        reply = {"indicator": True, "items": [{"id": 4, "kind": "diagram", "title": "Kernel", "visible": True, "left_s": 30, "editable": True}]}
        with mock.patch.object(screentools, "screen_call", return_value=(None, reply)):
            text = screentools.on_screen({"action": "list"})
        self.assertIn('#4 diagram "Kernel", up, 30 s left', text)
        self.assertIn("labels on", text)

    def test_edit_lays_a_diagram_out_again_and_posts_it(self):
        calls = []

        def call(path, body=None, method="POST"):
            calls.append((path, body, method))
            if method == "GET":
                return None, {"id": 4, "kind": "diagram"}
            return None, {"id": 4, "kind": "diagram", "title": "Kernel", "visible": True, "editable": True}

        with mock.patch.object(screentools, "screen_call", side_effect=call):
            text = screentools.on_screen({"action": "edit", "id": 4, "source": drawing()}, screen=SCREEN)
        self.assertIn("changed and drawn again", text)
        posted = calls[-1][1]
        self.assertEqual(posted["action"], "edit")
        self.assertEqual(len(posted["beats"]), 2)
        self.assertEqual(posted["source"]["title"], "Kernel")

    def test_get_show_and_hide_need_a_number(self):
        self.assertIn("needs the item's number", screentools.on_screen({"action": "hide"}))

    def test_draw_diagram_says_its_number(self):
        with mock.patch.object(screentools, "screen_call", return_value=(None, {"item": 7})) as call:
            text = screentools.draw_diagram(drawing(), screen=SCREEN)
        self.assertIn("#7 on screen", text)
        first, second = call.call_args_list[0].args[1], call.call_args_list[1].args[1]
        self.assertEqual(first["item"]["source"]["title"], "Kernel")
        self.assertNotIn("source", second["item"])


if __name__ == "__main__":
    unittest.main()

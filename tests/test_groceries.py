import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, devices, duty, lockguard, modules, sections, server, toolcall, tools
from hub.parts.groceries import groceries
from hub.parts.groceries import store as grocerystore

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
DAY = 86400


class GroceryCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def names(self, states):
        return [row["name"] for row in grocerystore.groceries(states)]

    def test_add_cleans_and_skips_duplicates(self):
        added, already = groceries.add(["  oat   milk ", "Oat milk.", "rye bread"])
        self.assertEqual(added, ["Oat milk", "Rye bread"])
        self.assertEqual(already, [])
        added, already = groceries.add(["OAT MILK", "apples"])
        self.assertEqual(added, ["Apples"])
        self.assertEqual(already, ["Oat milk"])
        self.assertEqual(self.names(("need",)), ["Oat milk", "Rye bread", "Apples"])

    def test_add_refuses_nothing(self):
        with self.assertRaises(groceries.GroceryError):
            groceries.add(["  ", ""])

    def test_tick_clear_then_used_or_tossed(self):
        groceries.add(["carrots", "yoghurt", "lentils"])
        groceries.mark("carrots", "bought")
        groceries.mark("yoghurt", "bought")
        self.assertEqual(self.names(("got",)), ["Carrots", "Yoghurt"])
        groceries.mark("yoghurt", "unbought")
        self.assertEqual(self.names(("need",)), ["Yoghurt", "Lentils"])
        self.assertEqual(groceries.mark(None, "clear"), ["Carrots"])
        self.assertEqual(self.names(("home",)), ["Carrots"])
        groceries.mark("carrots", "tossed")
        self.assertEqual(self.names(("tossed",)), ["Carrots"])
        groceries.mark("lentils", "remove")
        self.assertEqual(self.names(("need",)), ["Yoghurt"])
        with self.assertRaises(groceries.GroceryError):
            groceries.mark("lentils", "used")

    def test_mark_by_id(self):
        groceries.add(["pears"])
        row = grocerystore.groceries(("need",))[0]
        groceries.mark(str(row["id"]), "bought")
        self.assertEqual(grocerystore.grocery(row["id"])["state"], "got")

    def test_adding_a_ticked_item_puts_it_back_on_the_list(self):
        groceries.add(["tea"])
        groceries.mark("tea", "bought")
        added, _ = groceries.add(["tea"])
        self.assertEqual(added, ["Tea"])
        self.assertEqual(self.names(("need",)), ["Tea"])

    def buy(self, name, times, end, now):
        for i in range(times):
            groceries.add([name], now=now - (i + 1) * DAY)
            groceries.mark(name, "bought", now=now - (i + 1) * DAY)
            groceries.mark(None, "clear")
            if end:
                groceries.mark(name, end, now=now - i * DAY)

    def test_often_counts_his_history_and_leaves_out_waste(self):
        now = time.time()
        self.buy("oats", 4, "used", now)
        self.buy("bananas", 2, "used", now)
        self.buy("spinach", 3, "tossed", now)
        self.buy("cake", 1, "used", now)
        groceries.add(["bananas"])
        often = groceries.often(now, {"bananas"})
        self.assertEqual([e["name"] for e in often], ["Oats"])
        self.assertEqual(often[0]["bought"], 4)
        text = groceries.list_text(now)
        self.assertIn("Oats 4x", text)
        self.assertIn("Often thrown out: Spinach 3 of 3", text)

    def test_old_history_is_not_counted(self):
        now = time.time()
        self.buy("rice", 3, "used", now - (groceries.OFTEN_DAYS + 10) * DAY)
        self.assertEqual(groceries.often(now), [])

    def test_tools(self):
        said = toolcall.run("grocery_add", {"items": ["milk", "eggs"]})
        self.assertEqual(said, "Added Milk and Eggs to the shopping list.")
        self.assertIn("already", toolcall.run("grocery_add", {"items": ["milk"]}))
        self.assertIn("Milk", toolcall.run("grocery_list", {}))
        self.assertEqual(toolcall.run("grocery_mark", {"item": "milk", "action": "bought"}), "Milk: bought.")
        self.assertEqual(toolcall.run("grocery_mark", {"action": "clear"}), "Moved Milk off the list.")
        self.assertTrue(toolcall.run("grocery_mark", {"item": "bread", "action": "bought"}).startswith("not done"))
        self.assertEqual(tools.refreshes("grocery_add"), "groceries")
        self.assertEqual(tools.refreshes("grocery_list"), "")

    def test_adding_and_reading_are_allowed_while_locked_but_changing_is_not(self):
        for name in ("grocery_add", "grocery_list"):
            self.assertTrue(lockguard.allowed(name))
        self.assertFalse(lockguard.allowed("grocery_mark"))

    def test_a_stale_id_never_falls_back_to_a_name(self):
        groceries.add(["milk", "10 eggs"])
        milk = grocerystore.groceries(("need",))[0]["id"]
        groceries.mark(str(milk), "bought")
        groceries.mark(None, "clear")
        groceries.mark(str(milk), "used")
        with self.assertRaises(groceries.GroceryError):
            groceries.mark(str(milk), "used")
        self.assertEqual(self.names(("need",)), ["10 eggs"])

    def test_names_match_whole_words_only(self):
        groceries.add(["steak", "oat milk"])
        with self.assertRaises(groceries.GroceryError):
            groceries.mark("tea", "bought")
        groceries.mark("milk", "bought")
        self.assertEqual(self.names(("got",)), ["Oat milk"])

    def test_panel_and_summary(self):
        groceries.add(["butter", "flour"])
        groceries.mark("butter", "bought")
        blocks = groceries.panel({"id": "groceries"})
        data = blocks[0]
        self.assertEqual(data["kind"], "groceries")
        self.assertEqual([r["name"] for r in data["need"]], ["Flour"])
        self.assertEqual([r["name"] for r in data["got"]], ["Butter"])
        kinds = [b["kind"] for b in blocks]
        self.assertEqual(kinds, ["groceries", "list", "actions"])
        rows = blocks[1]["items"]
        self.assertEqual([r["title"] for r in rows], ["Flour", "Butter"])
        self.assertEqual([a["act"]["action"] for a in rows[1]["actions"]], ["unbought"])
        self.assertEqual(groceries.summary()["value"], "1")
        self.assertIn("clear", [i.get("act", {}).get("action") for i in blocks[-1]["items"]])

    def test_section_seed(self):
        section = sections.live("groceries")
        self.assertIsNotNone(section)
        self.assertEqual(section["panels"], ["groceries"])


class GroceryApiCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        for name, value in (("allowed", True), ("is_standby", False)):
            gate = mock.patch.object(duty, name, return_value=value)
            gate.start()
            self.addCleanup(gate.stop)
        self.client = TestClient(server.app)

    def act(self, action, **args):
        return self.client.post("/v1/act", headers=HEADERS, json={"module": "groceries", "action": action, "args": args, "section": "groceries"})

    def test_act_round_trip(self):
        out = self.act("add", name="cheese")
        self.assertEqual(out.status_code, 200)
        block = out.json()["panel"]["objects"][0]
        self.assertEqual(block["need"][0]["name"], "Cheese")
        item = block["need"][0]["id"]
        block = self.act("bought", id=item).json()["panel"]["objects"][0]
        self.assertEqual(block["got"][0]["id"], item)
        block = self.act("clear").json()["panel"]["objects"][0]
        self.assertEqual(block["home"][0]["id"], item)
        block = self.act("used", id=item).json()["panel"]["objects"][0]
        self.assertEqual(block["home"], [])
        self.assertEqual(self.act("used", id=item).status_code, 502)
        self.assertEqual(self.act("add", name=" ").status_code, 502)

    def test_section_panel(self):
        self.act("add", name="honey")
        out = self.client.get("/v1/sections/groceries/panel", headers=HEADERS)
        self.assertEqual(out.status_code, 200)
        self.assertEqual(out.json()["objects"][0]["need"][0]["name"], "Honey")


if __name__ == "__main__":
    unittest.main()

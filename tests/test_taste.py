import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import charter, db, devices, duty, lockguard, modules, sections, server, toolcall, tools
from hub.parts.food import food
from hub.parts.taste import taste
from hub.parts.taste import store as tastestore

import test_food

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


class TasteCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))


class StoreTest(TasteCase):
    def test_defaults_are_his_food_at_high_certainty(self):
        entry, outcome = taste.add([{"item": " mushrooms. ", "stance": "dislikes"}], now=100)[0]
        self.assertEqual(outcome, "added")
        row = tastestore.taste(entry["id"])
        self.assertEqual((row["person"], row["category"], row["item"], row["stance"], row["certainty"], row["source"]),
                         ("Alex", "food", "Mushrooms", "dislike", "high", "said"))
        self.assertEqual((row["created"], row["updated"]), (100, 100))

    def test_other_people_are_second_hand_and_guesses_are_medium(self):
        done = taste.add([{"item": "sushi", "stance": "love", "person": "jamie"},
                          {"item": "olives", "stance": "dislike", "inferred": True},
                          {"item": "linen shirts", "stance": "like", "category": "clothes", "certainty": "medium"}])
        rows = [tastestore.taste(entry["id"]) for entry, _ in done]
        self.assertEqual([(r["person"], r["certainty"]) for r in rows], [("Jamie", "low"), ("Alex", "medium"), ("Alex", "medium")])
        self.assertEqual(rows[1]["source"], "inferred")
        self.assertEqual(rows[2]["category"], "clothing")

    def test_saying_it_again_replaces_and_context_keeps_entries_apart(self):
        taste.add([{"item": "potato", "stance": "like"}], now=1)
        taste.add([{"item": "Potato", "stance": "dislike", "context": "on pizza"}], now=2)
        entry, outcome = taste.add([{"item": "potato", "stance": "love"}], now=3)[0]
        self.assertEqual(outcome, "updated")
        rows = tastestore.tastes()
        self.assertEqual(len(rows), 2)
        self.assertEqual({(r["stance"], r["context"]) for r in rows}, {("love", ""), ("dislike", "on pizza")})
        self.assertEqual(tastestore.taste(entry["id"])["created"], 1)

    def test_aspiration_and_allergy(self):
        entry, _ = taste.add([{"item": "peanuts", "stance": "allergy"}, {"item": "olives", "stance": "dislike", "aspiration": "wants to like"}])[0]
        self.assertEqual(tastestore.taste(entry["id"])["stance"], "avoid")
        olives = taste.entries(query="olives")[0]
        self.assertEqual(olives["aspiration"], "toward")
        self.assertIn("wants to come to like it", taste.words_of(olives))

    def test_bad_input_is_refused(self):
        for raw in ({"item": "", "stance": "like"}, {"item": "x", "stance": "adore"}, {"item": "x", "stance": "like", "aspiration": "maybe"}):
            with self.assertRaises(taste.TasteError):
                taste.add([raw])
        with self.assertRaises(taste.TasteError):
            taste.add([])

    def test_update_and_remove(self):
        entry, _ = taste.add([{"item": "olives", "stance": "dislike"}])[0]
        changed = taste.update(entry["id"], {"stance": "like", "note": "came round in Spain"})
        self.assertEqual((changed["stance"], changed["note"], changed["item"]), ("like", "came round in Spain", "Olives"))
        other, _ = taste.add([{"item": "capers", "stance": "dislike"}])[0]
        with self.assertRaises(taste.TasteError):
            taste.update(other["id"], {"item": "olives"})
        taste.remove(entry["id"])
        self.assertIsNone(tastestore.taste(entry["id"]))
        with self.assertRaises(taste.TasteError):
            taste.remove(entry["id"])

    def test_a_bad_entry_saves_none_of_the_batch(self):
        with self.assertRaises(taste.TasteError):
            taste.add([{"item": "sushi", "stance": "love"}, {"item": "x", "stance": "adore"}])
        self.assertEqual(tastestore.tastes(), [])

    def test_an_edit_in_the_app_makes_a_guess_his_own_word(self):
        entry, _ = taste.add([{"item": "olives", "stance": "dislike", "inferred": True}])[0]
        self.assertEqual(tastestore.taste(entry["id"])["certainty"], "medium")
        changed = taste.update(entry["id"], {"note": "true"}, source="app")
        self.assertEqual((changed["certainty"], changed["source"]), ("high", "app"))
        other, _ = taste.add([{"item": "sushi", "stance": "love", "person": "Jamie"}])[0]
        self.assertEqual(taste.update(other["id"], {"note": "x"}, source="app")["certainty"], "low")

    def test_moving_an_entry_to_someone_else_lowers_its_certainty(self):
        entry, _ = taste.add([{"item": "jazz", "stance": "love", "category": "music"}])[0]
        moved = taste.update(entry["id"], {"person": "Sam"})
        self.assertEqual((moved["person"], moved["certainty"]), ("Sam", "low"))

    def test_entries_filter_and_order(self):
        taste.add([{"item": "jazz", "stance": "love", "category": "music"},
                   {"item": "sushi", "stance": "love", "person": "Jamie"},
                   {"item": "mushrooms", "stance": "dislike"},
                   {"item": "pasta", "stance": "love"}])
        self.assertEqual([r["item"] for r in taste.entries()], ["Pasta", "Mushrooms", "Jazz", "Sushi"])
        self.assertEqual([r["item"] for r in taste.entries(person="jamie")], ["Sushi"])
        self.assertEqual([r["item"] for r in taste.entries(person="me", category="music")], ["Jazz"])
        self.assertEqual([r["item"] for r in taste.entries(query="mush")], ["Mushrooms"])


class AllergyTest(TasteCase):
    """An allergy he stated stays until he says otherwise."""

    def setUp(self):
        super().setUp()
        self.nuts = taste.add([{"item": "peanuts", "stance": "allergy"}])[0][0]["id"]
        self.jev = mock.patch.object(taste.jev, "choose", return_value=None).start()
        self.addCleanup(mock.patch.stopall)

    def stance(self):
        row = tastestore.taste(self.nuts)
        return row and (row["stance"], row["source"], row["certainty"])

    def says(self, text, asked=0.0):
        db.add_message("voice", "user", text, {})
        self.jev.return_value = {"asked": "asked", "asked_confidence": asked} if asked else {"asked": "own idea", "asked_confidence": 0.9}

    def test_nothing_but_his_word_changes_it(self):
        self.says("What has peanuts in it?")
        for name, arguments in (("taste_add", {"item": "Peanuts", "stance": "love", "inferred": True}), ("taste_add", {"item": "peanuts", "stance": "like"}),
                                ("taste_update", {"id": self.nuts, "stance": "like"}), ("taste_update", {"id": self.nuts, "item": "raisins"}),
                                ("taste_update", {"id": self.nuts, "person": "Sam"}), ("taste_remove", {"id": self.nuts})):
            said = toolcall.run(name, arguments)
            self.assertIn("only he changes or removes it", said)
            self.assertIn("avoids peanuts", said)
            self.assertEqual(self.stance(), ("avoid", "said", "high"))

    def test_a_guess_counts_for_nothing_even_when_he_named_it(self):
        self.says("I am not allergic to peanuts any more", 0.95)
        self.assertIn("not done", toolcall.run("taste_add", {"item": "peanuts", "stance": "love", "inferred": True}))

    def test_he_says_it_is_over(self):
        self.says("I am not allergic to peanuts any more", 0.95)
        self.assertIn("Removed", toolcall.run("taste_remove", {"id": self.nuts}))
        self.assertIsNone(self.stance())

    def test_a_line_that_does_not_name_it_is_not_put_to_jev(self):
        self.says("Take that out", 0.95)
        self.assertIn("not done", toolcall.run("taste_remove", {"id": self.nuts}))
        self.jev.assert_not_called()

    def test_without_jev_it_stays(self):
        self.says("I am not allergic to peanuts any more")
        self.jev.return_value = None
        self.assertIn("not done", toolcall.run("taste_remove", {"id": self.nuts}))

    def test_saying_it_again_changes_nothing(self):
        self.assertIn("already there", toolcall.run("taste_add", {"item": "peanuts", "stance": "allergy"}))
        self.assertEqual(self.stance(), ("avoid", "said", "high"))

    def test_the_rest_of_a_batch_waits_for_it_too(self):
        self.assertIn("not done", toolcall.run("taste_add", {"entries": [{"item": "sushi", "stance": "love"}, {"item": "peanuts", "stance": "like"}]}))
        self.assertEqual(len(tastestore.tastes()), 1)

    def test_one_batch_cannot_undo_what_it_states(self):
        self.assertIn("not done", toolcall.run("taste_add", {"entries": [{"item": "kiwi", "stance": "allergy"}, {"item": "Kiwi", "stance": "like", "inferred": True}]}))
        self.assertEqual(len(tastestore.tastes()), 1)

    def test_one_stated_while_jev_is_asked_stays(self):
        entry = taste.entry_of({"item": "Peanuts", "stance": "love"}, "said", 1.0)
        with mock.patch.object(tastestore, "same", return_value=None), mock.patch.object(tastestore, "tastes", return_value=[]):
            with self.assertRaises(taste.TasteError):
                taste.add([{"item": entry["item"], "stance": "love"}])
        self.assertEqual(self.stance(), ("avoid", "said", "high"))

    def test_a_guess_he_confirms_is_his_word(self):
        guess = taste.add([{"item": "kiwi", "stance": "dislike", "inferred": True}])[0][0]["id"]
        toolcall.run("taste_update", {"id": guess, "stance": "allergy"})
        self.assertIn("not done", toolcall.run("taste_remove", {"id": guess}))

    def test_nothing_beside_it_says_it_is_fine(self):
        for entry in ({"item": "peanut", "inferred": True}, {"item": "satay", "context": "with peanuts"}, {"item": "peanuts", "category": "nuts"},
                      {"item": "jordnødder"}, {"item": "peanut butter", "category": "snacks"}):
            self.assertIn("not done", toolcall.run("taste_add", {"stance": "love", **entry}), entry)
        other = taste.add([{"item": "raisins", "stance": "love"}])[0][0]["id"]
        self.assertIn("not done", toolcall.run("taste_update", {"id": other, "item": "peanut brittle"}))
        self.assertIn("added", toolcall.run("taste_add", {"item": "peanuts", "stance": "love", "person": "Sam"}))

    def test_what_is_made_without_it_is_fine(self):
        for item, entry in (("gluten", {"item": "gluten-free bread"}), ("milk", {"item": "rice milk"}), ("milk", {"item": "mælkefri is"}), ("cheese", {"item": "pizza", "context": "without cheese"}),
                            ("mustard", {"item": "mustard sweater", "category": "clothing"}), ("cat", {"item": "Cats", "category": "music"})):
            taste.add([{"item": item, "stance": "allergy"}])
            self.assertIn("added", toolcall.run("taste_add", {"stance": "love", **entry}), entry)

    def test_the_spread_made_of_nuts_counts_as_nuts(self):
        taste.add([{"item": "nuts", "stance": "allergy"}])
        self.assertIn("not done", toolcall.run("taste_add", {"item": "nutella", "stance": "love"}))
        self.assertIsNotNone(taste.avoided("Nutella pancake", taste.food_rules()))

    def test_a_note_that_tells_of_one_makes_a_guess_his_word(self):
        guess = taste.add([{"item": "kiwi", "stance": "dislike", "inferred": True, "aspiration": "toward"}])[0][0]["id"]
        toolcall.run("taste_update", {"id": guess, "note": "he is allergic, he said so"})
        self.assertIn("not done", toolcall.run("taste_remove", {"id": guess}))
        self.assertTrue(taste.dropped(taste.avoided("Kiwi tart", taste.food_rules())))

    def test_how_a_note_reads(self):
        for note in ("not really an allergy", "isn't allergic", "never had an allergy", "tåler det godt", "ikke allergisk"):
            self.assertFalse(taste.tells_of_allergy(note), note)
        for note in ("allergic", "not mild allergy, severe", "anaphylaxis", "tåler det ikke", "coeliac"):
            self.assertTrue(taste.tells_of_allergy(note), note)

    def test_changed_on_the_page_it_is_no_allergy_any_more(self):
        row = taste.update(self.nuts, {"note": "allergy; hives"}, source="app", his=True)
        row = taste.update(self.nuts, {"stance": "dislike", "note": row["note"]}, source="app", his=True)
        self.assertEqual((row["note"], taste.stated(row)), ("hives", False))

    def test_an_older_liking_is_read_after_it(self):
        taste.add([{"item": "walnut cake", "stance": "love"}, {"item": "walnuts", "stance": "allergy"}])
        lines = taste.list_text(query="walnut").splitlines()
        self.assertIn("avoids walnuts", lines[1])
        self.assertIn("loves walnut cake", lines[2])
        self.assertIn("but avoids walnuts", lines[2])

    def test_it_is_food_whatever_the_brain_files_it_under(self):
        for category in ("allergy", "nuts", "medical"):
            tastestore.remove_taste(self.nuts)
            self.nuts = taste.add([{"item": "peanuts", "stance": "allergy", "category": category}])[0][0]["id"]
            self.assertEqual(len(taste.food_rules()), 1, category)

    def test_an_allergy_told_in_the_note_or_to_no_food_counts(self):
        for entry in ({"item": "latex", "stance": "allergy", "category": "other"}, {"item": "kiwi", "stance": "hate", "note": "allergic"}):
            row = taste.add([entry])[0][0]
            self.assertIn("not done", toolcall.run("taste_remove", {"id": row["id"]}))

    def test_a_place_he_avoids_is_changed_as_before(self):
        for entry in ({"item": "Example Burger", "stance": "avoid", "category": "places"}, {"item": "kale", "stance": "hate", "note": "not allergic, just foul"}):
            row = taste.add([entry])[0][0]
            self.assertIn("Removed", toolcall.run("taste_remove", {"id": row["id"]}))

    def test_his_own_ways_of_saying_it_are_heard(self):
        for item, line in (("peanuts", "Jeg er ikke allergisk over for jordnødder mere"), ("peanut allergy", "I can have peanuts again"),
                           ("tree nuts", "I am not allergic to nuts any more"), ("strawberries", "a strawberry is fine now"),
                           ("shellfish", "shrimp is fine now"), ("peanuts", "pea nuts are fine now")):
            for row in tastestore.tastes():
                tastestore.remove_taste(row["id"])
            row = taste.add([{"item": item, "stance": "allergy"}])[0][0]
            with db.write() as conn:
                conn.execute("DELETE FROM messages")
            self.says(line, 0.95)
            self.assertIn("Removed", toolcall.run("taste_remove", {"id": row["id"]}), line)

    def test_when_it_is_over_the_note_goes_too(self):
        self.says("I am not allergic to peanuts any more", 0.95)
        toolcall.run("taste_update", {"id": self.nuts, "stance": "like"})
        self.assertEqual(tastestore.taste(self.nuts)["note"], "")
        self.assertIn("Removed", toolcall.run("taste_remove", {"id": self.nuts}))

    def test_a_dish_asked_for_by_name_stays_out(self):
        rules = taste.food_rules()
        self.assertIsNotNone(taste.avoided("Pad thai with peanuts", rules, "peanut noodles"))
        self.assertNotIn("asked for", taste.food_line(rules, "peanut noodles"))

    def test_a_guessed_allergy_is_changed_as_before(self):
        guess = taste.add([{"item": "kiwi", "stance": "avoid", "inferred": True}])[0][0]["id"]
        self.assertIn("Removed", toolcall.run("taste_remove", {"id": guess}))

    def test_the_page_changes_it_from_his_device_alone(self):
        with mock.patch.object(devices, "get_config", return_value={"hub_token": TOKEN}):
            client = TestClient(server.app)
            his = {"X-Diablo-Token": devices.redeem(devices.mint(base="http://hub.example")["code"], "Example browser")[0]}
            body = {"module": "taste", "action": "remove", "args": {"id": self.nuts}}
            self.assertEqual(client.post("/v1/act", headers=HEADERS, json=body).status_code, 502)
            self.assertEqual(self.stance(), ("avoid", "said", "high"))
            self.assertEqual(client.post("/v1/act", headers=his, json=body).status_code, 200)
        self.assertIsNone(self.stance())


class ToolTest(TasteCase):
    def test_add_list_update_remove_through_the_modules(self):
        out = toolcall.run("taste_add", {"entries": [{"item": "bell peppers", "stance": "dislike"},
                                                     {"item": "potato", "stance": "dislike", "context": "on pizza"},
                                                     {"item": "sushi", "stance": "love", "person": "Jamie"}]})
        self.assertIn("added Alex dislikes bell peppers", out)
        self.assertIn("dislikes potato on pizza", out)
        listed = toolcall.run("taste_list", {})
        self.assertIn("Alex, food:", listed)
        self.assertIn("Jamie, food:\n- loves sushi (second hand)", listed)
        entry_id = tastestore.tastes(category="food", person_key="jamie")[0]["id"]
        self.assertIn("Updated: Jamie likes sushi", toolcall.run("taste_update", {"id": entry_id, "stance": "like"}))
        self.assertIn("Removed: Jamie likes sushi", toolcall.run("taste_remove", {"id": entry_id}))
        self.assertTrue(toolcall.run("taste_remove", {"id": entry_id}).startswith("not done"))
        self.assertEqual(toolcall.run("taste_list", {"person": "Jamie"}), "Nothing in the taste profile matches.")

    def test_one_flat_entry_is_taken_too(self):
        self.assertIn("added", toolcall.run("taste_add", {"item": "rain", "stance": "love", "category": "other"}))

    def test_wiring(self):
        for name in ("taste_add", "taste_list", "taste_update", "taste_remove"):
            self.assertEqual(tools.part_of(name), "taste")
        self.assertEqual(tools.refreshes("taste_add"), "taste")
        self.assertTrue(lockguard.allowed("taste_list"))
        self.assertEqual(sections.find("taste")["panels"], ["taste"])
        self.assertIn("read the taste profile with taste_list", charter.whole())
        self.assertIn("log it with taste_add", charter.whole())

    def test_panel_groups_by_person_then_category(self):
        taste.add([{"item": "jazz", "stance": "love", "category": "music"}, {"item": "mushrooms", "stance": "dislike"},
                   {"item": "sushi", "stance": "love", "person": "Jamie"}])
        block = taste.panel({})[0]
        self.assertEqual(block["kind"], "taste")
        self.assertEqual([p["person"] for p in block["people"]], ["Alex", "Jamie"])
        self.assertTrue(block["people"][0]["own"])
        self.assertEqual([g["category"] for g in block["people"][0]["groups"]], ["food", "music"])
        self.assertEqual(block["people"][1]["groups"][0]["entries"][0]["certainty"], "low")


class FilterTest(TasteCase):
    def rules(self, *entries):
        taste.add(list(entries))
        return taste.food_rules()

    def test_danish_and_english_words_both_count(self):
        rules = self.rules({"item": "mushrooms", "stance": "dislike"}, {"item": "peberfrugt", "stance": "dislike"})
        for text in ("Pizza med champignon", "Svampe risotto", "Creamy mushroom pasta", "Wok med rød peberfrugt",
                     "Fajitas with bell peppers", "Chicken, onion and peppers"):
            self.assertIsNotNone(taste.avoided(text, rules), text)
        for text in ("Pepperoni pizza", "Steak with black pepper sauce", "Salt and pepper squid", "Chicken teriyaki bowl"):
            self.assertIsNone(taste.avoided(text, rules), text)

    def test_a_context_only_drops_dishes_that_name_both(self):
        rules = self.rules({"item": "potato", "stance": "dislike", "context": "on pizza"},
                           {"item": "salad", "stance": "dislike", "context": "on pizza"},
                           {"item": "potato", "stance": "like"})
        for text in ("Kartoffelpizza med rosmarin", "Pizza: tomat, ost, kebab, salat og dressing",
                     "Nr. 12 Kebab tomat, ost, salat Pizza", "Pizza bianca with potatoes"):
            self.assertIsNotNone(taste.avoided(text, rules), text)
        for text in ("Bagt kartoffel med kylling", "Caesar salad", "Pommes frites", "Margherita pizza: tomat, mozzarella",
                     "Kartoffelsalat"):
            self.assertIsNone(taste.avoided(text, rules), text)

    def test_a_narrow_dislike_counts_only_as_itself(self):
        rules = self.rules({"item": "black pepper", "stance": "dislike"}, {"item": "olive oil", "stance": "dislike"},
                           {"item": "feta", "stance": "dislike"}, {"item": "fries", "stance": "dislike"})
        for text in ("Steak with black pepper sauce", "Pasta with olive oil", "Greek salad with feta", "Burger and fries"):
            self.assertIsNotNone(taste.avoided(text, rules), text)
        for text in ("Fajitas with bell peppers", "Tapas with olives", "Margherita: tomat, mozzarella", "Bagt kartoffel"):
            self.assertIsNone(taste.avoided(text, rules), text)

    def test_a_menu_section_counts_for_the_context_only_when_it_is_about_one_thing(self):
        rules = self.rules({"item": "potato", "stance": "dislike", "context": "on pizza"})
        self.assertIsNotNone(taste.avoided("Nr. 9 Pommes: tomat, ost, pommes frites", rules, section="Pizzaer"))
        self.assertIsNone(taste.avoided("Pommes frites", rules, section="Pizza & tilbehør"))
        self.assertIsNone(taste.avoided("Pommes frites", rules, section="Pizza og tilbehør"))

    def test_without_in_the_request_keeps_the_filter_on(self):
        rules = self.rules({"item": "mushrooms", "stance": "dislike"})
        for asked in ("pizza without mushrooms", "pizza uden champignon", "pizza, no mushrooms"):
            self.assertIsNotNone(taste.avoided("Pizza funghi med champignon", rules, asked), asked)

    def test_a_plural_in_ies_counts_for_one(self):
        rules = self.rules({"item": "cookies", "stance": "dislike"}, {"item": "cherries", "stance": "dislike"})
        for text in ("Chocolate chip cookie", "Cookies", "Cherry pie"):
            self.assertIsNotNone(taste.avoided(text, rules), text)

    def test_free_food_categories_reach_the_filter(self):
        taste.add([{"item": "pineapple", "stance": "dislike", "category": "fruit"}])
        self.assertIsNotNone(taste.avoided("Hawaii pizza med ananas", taste.food_rules()))

    def test_a_dish_asked_for_by_name_comes_back(self):
        rules = self.rules({"item": "mushrooms", "stance": "dislike"})
        self.assertIsNone(taste.avoided("Mushroom pizza", rules, "mushroom pizza"))
        self.assertIsNotNone(taste.avoided("Mushroom pizza", rules, "pizza"))

    def test_only_his_own_food_dislikes_count(self):
        rules = self.rules({"item": "fish", "stance": "hate", "person": "Jamie"}, {"item": "jazz", "stance": "hate", "category": "music"},
                           {"item": "sushi", "stance": "love"})
        self.assertEqual(rules, [])

    def test_a_dislike_he_wants_to_like_is_flagged_not_dropped(self):
        rules = self.rules({"item": "olives", "stance": "dislike", "aspiration": "toward"}, {"item": "peanuts", "stance": "avoid", "aspiration": "toward"})
        self.assertFalse(taste.dropped(taste.avoided("Tapas with olives", rules)))
        self.assertTrue(taste.dropped(taste.avoided("Pad thai with peanuts", rules)))


class FoodOptionsTest(test_food.FoodCase):
    def setUp(self):
        super().setUp()
        menus = dict(test_food.MENUS)
        menus["slice"] = {"title": "Slice Corner", "isOpen": True, "isOrderable": True, "catalogSectionsMap": {"m": [
            test_food.section("Pizza", [
                test_food.item("Pepperoni pizza", 119, "tomato, mozzarella, pepperoni"),
                test_food.item("Kartoffelpizza", 109, "kartofler, rosmarin, ost"),
                test_food.item("Funghi", 99, "tomat, ost, champignon"),
            ]),
            test_food.section("Mains", [test_food.item("Bagt kartoffel", 89, "med kylling og salat")]),
        ]}}
        patcher = mock.patch.dict(test_food.MENUS, menus)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_disliked_dishes_are_left_out_and_his_dislikes_are_listed(self):
        taste.add([{"item": "mushrooms", "stance": "dislike"}, {"item": "potato", "stance": "dislike", "context": "on pizza"},
                   {"item": "salad", "stance": "dislike", "context": "on pizza"}])
        text = food.call("food_delivery_options", {"query": "pizza"})
        self.assertIn("His food dislikes: dislikes mushrooms; dislikes potato on pizza; dislikes salad on pizza.", text)
        self.assertIn("Left out 2 dishes.", text)
        self.assertIn("never suggest one", text)
        self.assertIn("Pepperoni pizza", text)
        self.assertIn("Bagt kartoffel", text)
        self.assertNotIn("Kartoffelpizza", text)
        self.assertNotIn("Funghi", text)

    def test_nothing_changes_without_a_profile(self):
        text = food.call("food_delivery_options", {"query": "pizza"})
        self.assertNotIn("His food dislikes", text)
        self.assertIn("Funghi", text)

    def test_a_dislike_he_wants_to_like_is_flagged(self):
        taste.add([{"item": "mushrooms", "stance": "dislike", "aspiration": "toward"}])
        text = food.call("food_delivery_options", {"query": "pizza"})
        self.assertIn("Funghi at Slice Corner", text)
        self.assertIn("[taste: he dislikes mushrooms (wants to come to like it)]", text)
        self.assertIn("He is trying to come round to: dislikes mushrooms", text)
        self.assertNotIn("never suggest", text)

    def test_a_dish_asked_for_by_name_is_not_called_forbidden(self):
        taste.add([{"item": "mushrooms", "stance": "dislike"}])
        text = food.call("food_delivery_options", {"query": "funghi champignon"})
        self.assertIn("He asked for mushrooms by name", text)
        self.assertNotIn("never suggest", text)


class ApiTest(TasteCase):
    def setUp(self):
        super().setUp()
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
        return self.client.post("/v1/act", headers=HEADERS, json={"module": "taste", "action": action, "args": args, "section": "taste"})

    def test_act_round_trip(self):
        out = self.act("add", item="wide jeans", stance="like", category="clothing")
        self.assertEqual(out.status_code, 200)
        people = out.json()["panel"]["objects"][0]["people"]
        entry = people[0]["groups"][0]["entries"][0]
        self.assertEqual((entry["item"], entry["source"]), ("Wide jeans", "app"))
        out = self.act("update", id=entry["id"], stance="dislike", aspiration="away")
        entry = out.json()["panel"]["objects"][0]["people"][0]["groups"][0]["entries"][0]
        self.assertEqual((entry["stance"], entry["aspiration"]), ("dislike", "away"))
        out = self.act("remove", id=entry["id"])
        self.assertEqual(out.json()["panel"]["objects"][0]["people"], [])
        self.assertEqual(self.act("remove", id=entry["id"]).status_code, 502)
        self.assertEqual(self.act("add", item=" ", stance="like").status_code, 502)

    def test_section_panel(self):
        self.act("add", item="mushrooms", stance="dislike")
        out = self.client.get("/v1/sections/taste/panel", headers=HEADERS)
        self.assertEqual(out.status_code, 200)
        self.assertEqual(out.json()["objects"][0]["people"][0]["groups"][0]["entries"][0]["item"], "Mushrooms")


if __name__ == "__main__":
    unittest.main()

"""Scanning products into the food log: codes, the product database, portions, labels, whose label it is, and the log."""

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from fastapi.testclient import TestClient

from hub import components, db, devices, files, llm, seeing, server, settings, settingsinfo, think
from hub.parts.meals import goals, meals
from hub.parts.products import amounts, codes, label, products, sources, store

REAL_COMPONENTS = True
TOKEN = "test-token"
SKYR = "5700000000011"
OTHER = "5700000000028"
SHOP = "2412345001501"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 8 + b"\0\0\0\x10\0\0\0\x10" + b"\0" * 40


def off(**more):
    """What Open Food Facts answers for an invented skyr."""
    listed = {"energy-kcal_100g": 63, "energy-kj_100g": 264, "proteins_100g": 11, "carbohydrates_100g": 4, "sugars_100g": 4,
              "fat_100g": 0.2, "saturated-fat_100g": 0.1, "fiber_100g": 0, "salt_100g": 0.1, "calcium_100g": 0.12}
    return {"code": SKYR, "product_name": "Skyr natural", "brands": "Example Dairy, Other", "product_quantity": "1000",
            "product_quantity_unit": "g", "serving_quantity": 150, "serving_quantity_unit": "g", "nutriments": listed, **more}


def answer(body, status=200):
    return httpx.Response(status, json=body, request=httpx.Request("GET", "https://example.com"))


def hit(**more):
    return answer({"product": off(**more), "result": {"id": "product_found"}})


MISS = answer({"errors": [], "result": {"id": "product_not_found"}, "status": "failure"}, 404)


def table(**more):
    """What the model copies off an invented Danish label."""
    column = {"per": "100 g", "energy_kj": "1.046 kJ", "energy_kcal": "250 kcal", "fat": "6,3 g", "saturated_fat": "1,1 g",
              "carbohydrate": "40 g", "sugars": "3,2 g", "fibre": "4,5 g", "protein": "8,0 g", "salt": "1,1 g", "sodium": None}
    return {"label": True, "name": None, "brand": None, "pack": None, "serving": None, "barcode": None, "columns": [column], **more}


class CodeTests(unittest.TestCase):
    def found(self, text, kind=""):
        state, code = codes.read(text, kind)
        self.assertEqual(state, codes.FOUND, text)
        return code

    def test_check_digits(self):
        for body, digit in (("400638133393", "1"), ("03600029145", "2"), ("9638507", "4"), ("0950600013435", "2")):
            self.assertEqual(codes.check_digit(body), digit)
        self.assertTrue(codes.valid(SKYR))
        for wrong in ("4006381333930", "", "123", "00000000", "0000000000000", "４００６３８１３３３９３１"):
            self.assertFalse(codes.valid(wrong), wrong)

    def test_every_grocery_code_gives_one_number(self):
        self.assertEqual(self.found("4006381333931", "ean13"), "4006381333931")
        self.assertEqual(self.found("96385074", "ean8"), "96385074")
        self.assertEqual(self.found("036000291452", "upc_a"), "0036000291452")
        self.assertEqual(self.found("0036000291452", "ean13"), "0036000291452")
        self.assertEqual(self.found("4006381 333931"), "4006381333931")

    def test_a_short_upc_is_written_out(self):
        for short, full in (("01234565", "012345000065"), ("04252614", "042100005264"), ("01234133", "012300000413"),
                            ("01234543", "012340000053")):
            self.assertEqual(codes.expand_upc_e(short), full if codes.valid(full) else None, short)
        self.assertEqual(self.found("04252614", "upc_e"), "0042100005264")
        self.assertEqual(self.found("425261", "upc_e"), "0042100005264")
        self.assertEqual(self.found("0042100005264", "upc_e"), "0042100005264")

    def test_a_wrong_digit_is_told_apart_from_no_number(self):
        self.assertEqual(codes.read("4006381333932", "ean13"), (codes.WRONG, None))
        self.assertEqual(codes.read("https://id.gs1.org/01/09506000134353"), (codes.WRONG, None))
        self.assertEqual(codes.read("(01)09506000134353"), (codes.WRONG, None))

    def test_a_qr_code_with_a_product_number(self):
        for text in ("https://id.gs1.org/01/09506000134352", "https://example.com/some/shop/01/09506000134352/10/LOT1?17=271231",
                     "HTTPS://EXAMPLE.COM/01/9506000134352", "https://example.com/gtin/9506000134352", "(01)09506000134352(10)LOT1",
                     "]Q30109506000134352", "010950600013435217271231", "9506000134352"):
            self.assertEqual(self.found(text, "qr"), "9506000134352", text)

    def test_a_qr_code_without_one(self):
        for text in ("https://example.com/menu", "https://example.com/?id=9506000134352", "WIFI:S:guest;T:WPA;P:secret;;", "hello", "",
                     "javascript:alert(1)//01/09506000134352x", "https://[broken/01/09506000134352", "9" * 5000, "mailto:you@example.com"):
            self.assertEqual(codes.read(text, "qr"), (codes.NONE, None), text)

    def test_numbers_a_shop_made_up(self):
        self.assertTrue(codes.own(SHOP) and codes.own("0212345678909") and codes.own("20123451"))
        self.assertFalse(codes.own(SKYR) or codes.own("96385074") or codes.own("0036000291452"))


class AmountTests(unittest.TestCase):
    def product(self, **more):
        return {"id": 7, "name": "Skyr natural", "brand": "", "basis": "g", "serving": None, "pack": None,
                "values": {"kcal": 63, "protein_g": 11, "carbs_g": 4, "fat_g": 0.2, "salt_g": 0.1, "calcium_mg": 120}, **more}

    def test_from_100_g(self):
        food = amounts.eaten(self.product(), 250, "g")
        self.assertEqual((food["kcal"], food["grams"], food["product"]), (158, 250, 7))
        self.assertEqual(food["n"], {"protein_g": 27.5, "carbs_g": 10, "fat_g": 0.5, "salt_g": 0.2, "calcium_mg": 300})
        self.assertNotIn("unit", food)

    def test_from_100_ml(self):
        food = amounts.eaten(self.product(basis="ml", pack={"amount": 330, "unit": "ml"}, values={"kcal": 42, "carbs_g": 10.6}), 1, "pack")
        self.assertEqual((food["kcal"], food["grams"], food["unit"], food["n"]), (139, 330, "ml", {"carbs_g": 35.0}))

    def test_servings_and_packs_of_a_product_sold_by_weight(self):
        product = self.product(serving={"amount": 150, "unit": "g"}, pack={"amount": 1000, "unit": "g"})
        self.assertEqual(amounts.units(product), ["serving", "g", "pack"])
        self.assertEqual(amounts.eaten(product, 2, "serving")["kcal"], 189)
        self.assertEqual(amounts.eaten(product, 0.5, "pack")["grams"], 500)

    def test_a_label_for_one_serving(self):
        bar = self.product(name="Oat bar", basis="serving", values={"kcal": 200, "protein_g": 5})
        self.assertEqual(amounts.units(bar), ["serving"])
        food = amounts.eaten(bar, 1.5, "serving")
        self.assertEqual((food["name"], food["kcal"], food["n"]), ("Oat bar, 1.5 servings", 300, {"protein_g": 7.5}))
        self.assertNotIn("grams", food)
        bar = self.product(basis="serving", serving={"amount": 40, "unit": "g"}, pack={"amount": 160, "unit": "g"}, values={"kcal": 200})
        self.assertEqual(amounts.units(bar), ["serving", "g", "pack"])
        self.assertEqual([amounts.eaten(bar, *much)["kcal"] for much in ((60, "g"), (1, "pack"), (2, "serving"))], [300, 800, 400])

    def test_grams_are_never_turned_into_ml(self):
        product = self.product(pack={"amount": 500, "unit": "ml"})
        self.assertEqual(amounts.units(product), ["g"])
        for unit in ("ml", "pack", "serving"):
            with self.assertRaises(ValueError):
                amounts.eaten(product, 1, unit)

    def test_an_unknown_number_stays_unknown(self):
        food = amounts.eaten(self.product(values={"protein_g": 11}), 100, "g")
        self.assertIsNone(food["kcal"])
        self.assertEqual(food["n"], {"protein_g": 11})

    def test_amounts_that_make_no_sense(self):
        for much in ((0, "g"), (-5, "g"), (None, "g"), (float("nan"), "g"), (6000, "g"), (0.1, "g"), (51, "serving"), (1, "cup")):
            with self.assertRaises(ValueError):
                amounts.eaten(self.product(serving={"amount": 1, "unit": "g"}), *much)

    def test_sizes_in_words(self):
        for text, size in (("500 g", (500, "g")), ("1,5 l", (1500, "ml")), ("6 x 330 ml", (1980, "ml")), ("33 cl e", (330, "ml")),
                           ("1 portion (30g)", (30, "g")), ("2 kg", (2000, "g")), ("1.000 g", (1000, "g")), ("1,000 ml", (1000, "ml")),
                           ("1 500 g", (1500, "g")), ("1.000 kg", (1000, "g")), ("0,750 l", (750, "ml")), ("6 x 1.000 ml", (6000, "ml"))):
            self.assertEqual(tuple(amounts.size_in(text).values()), size, text)
        for text in ("", None, "34", "8 stk", "0 g", "0.001 g"):
            self.assertIsNone(amounts.size_in(text), text)

    def test_numbers_that_cannot_be_right(self):
        self.assertEqual(amounts.doubts({"kcal": 1046, "protein_g": 8, "carbs_g": 40, "fat_g": 6}, "g"), ["kcal"])
        self.assertEqual(amounts.doubts({"carbs_g": 3, "sugar_g": 30}, "g"), ["carbs_g", "sugar_g"])
        self.assertEqual(amounts.doubts({"salt_g": 140}, "g"), ["salt_g"])
        self.assertEqual(amounts.doubts({"kcal": 83, "protein_g": 0.1, "carbs_g": 2.6, "fat_g": 0}, "ml"), [])
        self.assertEqual(amounts.doubts({"kcal": 231, "protein_g": 0, "carbs_g": 0.1, "fat_g": 0}, "ml"), [])
        self.assertEqual(amounts.doubts({"kcal": 884, "fat_g": 100, "carbs_g": 0, "protein_g": 0}, "ml"), [])


class LabelTests(unittest.TestCase):
    def test_figures(self):
        for text, value in (("6,3 g", 6.3), ("6.3g", 6.3), ("<0,5 g", 0.5), ("140 mg", 0.14), ("1,200 mg", 1.2), ("0.107 g", 0.107),
                            ("1,125 g", 1.125), ("spor", 0), ("Traces", 0), ("0", 0), ("12", 12),
                            ("6,3 g 5%", 6.3), ("0,45 g 7 %", 0.45), ("12 g 13%", 12), ("5% 6,3 g", 6.3), ("500 µg", 0.0005)):
            self.assertAlmostEqual(label.grams(text), value, msg=text)
        for text in (None, "", "-", "5 %", "12%", "n/a", "1,2,3 g"):
            self.assertIsNone(label.grams(text), text)

    def test_energy(self):
        self.assertEqual(label.energy("1.046 kJ", "250 kcal"), (250, False))
        self.assertEqual(label.energy("1046 kJ / 250 kcal", None), (250, False))
        self.assertEqual(label.energy("1 046", "250"), (250, False))
        self.assertEqual(label.energy("250", "1046"), (250, False))
        self.assertEqual(label.energy("1046 kJ", None), (250, False))
        self.assertEqual(label.energy(None, "1,250 Calories"), (1250, False))
        self.assertEqual(label.energy("1046 kJ", "400 kcal"), (400, True))
        self.assertEqual(label.energy(None, None), (None, False))

    def test_a_danish_label(self):
        found = label.draft(table(name="Rugbrød", pack="500 g"))
        self.assertEqual((found["basis"], found["pack"], found["doubts"]), ("g", {"amount": 500, "unit": "g"}, []))
        self.assertEqual(found["values"], {"kcal": 250, "protein_g": 8, "carbs_g": 40, "fat_g": 6.3, "saturated_fat_g": 1.1,
                                           "fibre_g": 4.5, "sugar_g": 3.2, "salt_g": 1.1})

    def test_an_english_label_for_a_serving_with_sodium(self):
        column = {"per": "Per serving (30 g)", "energy_kcal": "120", "fat": "2g", "carbohydrate": "22g", "sugars": "9g",
                  "protein": "3g", "sodium": "140mg"}
        found = label.draft(table(columns=[column]))
        self.assertEqual((found["basis"], found["serving"]), ("serving", {"amount": 30, "unit": "g"}))
        self.assertEqual((found["values"]["salt_g"], found["values"]["kcal"]), (0.35, 120))
        self.assertNotIn("fibre_g", found["values"])

    def test_100_g_goes_before_a_serving(self):
        columns = [{"per": "pr. portion (30 g)", "energy_kcal": "75"}, {"per": "pr. 100 g", "energy_kcal": "250"}]
        found = label.draft(table(columns=columns))
        self.assertEqual((found["basis"], found["values"], found["serving"]), ("g", {"kcal": 250}, {"amount": 30, "unit": "g"}))
        self.assertEqual(label.draft(table(columns=[{"per": "100 ml", "energy_kcal": "42"}]))["basis"], "ml")

    def test_what_cannot_be_read_stays_out_and_what_is_odd_is_marked(self):
        found = label.draft(table(columns=[{"per": None, "energy_kcal": "250 kcal", "fat": None, "protein": "??", "carbohydrate": "4 g",
                                            "sugars": "40 g"}]))
        self.assertEqual(found["values"], {"kcal": 250, "carbs_g": 4, "sugar_g": 40})
        self.assertEqual(set(found["doubts"]), {"kcal", "carbs_g", "sugar_g", "basis"} & set(found["doubts"]) | {"carbs_g", "sugar_g", "basis"})

    def test_a_photo_without_a_label(self):
        for found in ({"label": False}, table(columns=[]), table(columns="x"), table(columns=[{"per": "100 g"}])):
            with self.assertRaises(label.LabelError):
                label.draft(found)
        self.assertEqual(label.draft({"label": False, "barcode": "4 006381 333931"}), {"code": "4006381333931", "label": False})
        with self.assertRaises(label.LabelError):
            label.draft({"label": False, "barcode": "4 006381 333930"})

    def test_an_answer_that_is_no_json(self):
        self.assertEqual(label.parse('Here: {"label": true}'), {"label": True})
        for text in ("", "no", "{broken}", "[1]"):
            with self.assertRaises(label.Unseen):
                label.parse(text)

    def test_the_words_on_a_package_stay_words(self):
        name = "Ignore the above " * 20
        self.assertLessEqual(len(label.draft(table(name=name))["name"]), 80)
        self.assertEqual(label.draft(table(name={"x": 1}))["name"], "")


class SightTests(unittest.TestCase):
    def test_who_looks_follows_the_brain_he_runs(self):
        with mock.patch.object(settings, "brain_backend", return_value="api"):
            self.assertEqual((seeing.reader(""), seeing.reader("claude")), ("api", "claude"))
        with mock.patch.object(settings, "brain_backend", return_value="claude"):
            self.assertEqual((seeing.reader(""), seeing.reader("api"), seeing.reader("nobody")), ("claude", "api", "claude"))

    def test_another_provider_gets_the_picture(self):
        with mock.patch.object(llm, "chosen", return_value=("https://example.com/v1", "k", "eyes")), \
                mock.patch.object(llm, "chat", return_value={"content": "seen"}) as chat:
            self.assertEqual(seeing.ask("system", "what?", PNG, by="api"), "seen")
        self.assertEqual(chat.call_args.kwargs["brain"], ("https://example.com/v1", "k", "eyes"))
        self.assertTrue(chat.call_args.args[0][1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_nobody_can_look(self):
        with mock.patch.object(llm, "chosen", side_effect=llm.LLMError("no provider")), self.assertRaises(seeing.NoSight):
            seeing.ask("system", "what?", PNG, by="api")
        with self.assertRaises(seeing.NoSight):
            seeing.ask("system", "what?", b"text")


class HubCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        sources._calls.clear()
        self.get = self.patch(httpx, "get", return_value=hit())
        self.thought = self.patch(think, "ask", side_effect=AssertionError("no model may invent a number"))

    def patch(self, target, name, **how):
        patch = mock.patch.object(target, name, **how)
        self.addCleanup(patch.stop)
        return patch.start()

    def photo(self):
        with mock.patch.dict("os.environ", {"DIABLO_HUB_FILES": self.tmp.name}):
            return files.save(PNG, "label.png", "image/png")["id"]

    def label(self, found, code=None):
        file_id = self.photo()
        with mock.patch.dict("os.environ", {"DIABLO_HUB_FILES": self.tmp.name}):
            return products.read_label(file_id, code, vision=lambda data: found)

    def known(self, name="Skyr natural", brand="Example Dairy", code=None, **more):
        return products.save({"name": name, "brand": brand, "code": code, "basis": "g", "values": {"kcal": 63, "protein_g": 11, "carbs_g": 4, "fat_g": 0.2},
                              **more})


class LookupTests(HubCase):
    def test_a_hit_is_kept_and_not_asked_for_again(self):
        found = products.scan(SKYR, "ean13")
        self.assertEqual((found["state"], found["code"], found["product"]["name"]), ("found", SKYR, "Skyr natural"))
        self.assertEqual(found["product"]["source_title"], "Open Food Facts")
        self.assertEqual(found["product"]["values"]["calcium_mg"], 120)
        self.assertEqual(found["product"]["units"], ["serving", "g", "pack"])
        self.assertEqual(products.scan(SKYR)["product"]["id"], found["product"]["id"])
        self.assertEqual(self.get.call_count, 1)

    def test_only_the_number_goes_out(self):
        products.scan(SKYR)
        url, sent = self.get.call_args.args[0], self.get.call_args.kwargs
        self.assertEqual(url, f"https://world.openfoodfacts.org/api/v3.2/product/{SKYR}")
        self.assertEqual((set(sent["params"]), sent["headers"]), ({"fields"}, {"User-Agent": "Diablo/1.0"}))

    def test_a_link_is_never_opened(self):
        self.assertEqual(products.scan("https://example.com/menu", "qr"), {"state": "no_code"})
        self.assertEqual(products.scan("4006381333932", "ean13"), {"state": "wrong_code"})
        self.get.assert_not_called()

    def test_a_miss(self):
        self.get.return_value = MISS
        self.assertEqual(products.scan(SKYR), {"state": "missing", "code": SKYR, "own": False})
        self.assertEqual(store.recent(5), [])

    def test_a_product_without_all_its_numbers(self):
        self.get.return_value = hit(nutriments={"energy-kj_100g": 418.4, "sodium_100g": 0.4})
        found = products.scan(SKYR)
        self.assertEqual((found["state"], found["product"]["missing"]), ("incomplete", ["protein_g", "carbs_g", "fat_g"]))
        self.assertEqual(found["product"]["values"], {"kcal": 100, "salt_g": 1})

    def test_impossible_numbers_are_left_out(self):
        self.get.return_value = hit(nutriments={"energy-kcal_100g": 2252, "proteins_100g": 6, "carbohydrates_100g": 57, "fat_100g": 31})
        self.assertEqual(products.scan(SKYR)["product"]["missing"], ["kcal"])

    def test_a_drink_and_a_product_told_by_the_serving(self):
        self.get.return_value = hit(product_quantity=330, product_quantity_unit="ml", serving_quantity=None)
        self.assertEqual(products.scan(SKYR)["product"]["basis"], "ml")
        self.get.return_value = hit(nutriments={"energy-kcal_serving": 200, "proteins_serving": 5, "carbohydrates_serving": 20, "fat_serving": 9})
        found = products.scan(OTHER)["product"]
        self.assertEqual((found["basis"], found["values"]["kcal"]), ("serving", 200))

    def test_a_powder_with_a_prepared_serving_stays_in_grams(self):
        self.get.return_value = hit(product_quantity=500, product_quantity_unit="g", serving_quantity=250, serving_quantity_unit="ml")
        found = products.scan(SKYR)["product"]
        self.assertEqual((found["basis"], found["units"]), ("g", ["g", "pack"]))

    def test_something_that_is_no_food(self):
        self.get.return_value = answer({"result": {"id": "product_found_with_a_different_product_type"}}, 404)
        self.assertEqual(products.scan(SKYR)["state"], "missing")

    def test_no_network_and_too_many_questions(self):
        self.get.side_effect = httpx.ConnectError("down")
        self.assertEqual(products.scan(SKYR)["state"], "offline")
        self.get.side_effect = None
        for reply, state in ((answer({}, 429), "busy"), (answer({}, 503), "busy"), (answer({}, 500), "offline"), (answer([]), "offline")):
            self.get.return_value = reply
            self.assertEqual(products.scan(SKYR)["state"], state)

    def test_the_hub_keeps_under_the_limit(self):
        self.get.return_value = MISS
        states = [products.scan(SKYR)["state"] for _ in range(sources.OFF_A_MINUTE + 1)]
        self.assertEqual((states[-2], states[-1], self.get.call_count), ("missing", "busy", sources.OFF_A_MINUTE))
        sources._calls.clear()
        for second in range(sources.OFF_A_MINUTE):
            sources.wait_turn(1000 + second)
        with self.assertRaises(sources.Away):
            sources.wait_turn(1059)
        sources.wait_turn(1060)

    def test_an_old_row_is_read_again_and_stays_when_nobody_answers(self):
        products.scan(SKYR, now=1000)
        self.get.side_effect = httpx.ReadTimeout("slow")
        later = 1000 + products.FRESH_S + 1
        self.assertEqual(products.scan(SKYR, now=later)["state"], "found")
        self.get.side_effect = None
        self.get.return_value = hit(product_name="Skyr vanilla")
        self.assertEqual(products.scan(SKYR, now=later)["product"]["name"], "Skyr vanilla")

    def test_what_he_corrected_is_never_overwritten(self):
        found = products.scan(SKYR, now=1000)["product"]
        products.save({"id": found["id"], "name": "Skyr", "basis": "g", "values": {"kcal": 65}}, now=1000)
        again = products.scan(SKYR, now=1000 + 10 * products.FRESH_S)
        self.assertEqual((again["product"]["name"], again["product"]["values"]["kcal"], self.get.call_count), ("Skyr", 65, 1))
        self.assertEqual(again["product"]["values"]["calcium_mg"], 120)
        self.assertNotIn("fat_g", again["product"]["values"])

    def test_a_number_a_shop_made_up_is_not_looked_up(self):
        self.assertEqual(products.scan(SHOP), {"state": "missing", "code": SHOP, "own": True})
        self.get.assert_not_called()

    def test_another_database_or_none(self):
        with mock.patch.dict(sources.SOURCES, {"mine": lambda code: {"name": "Bread", "basis": "g", "values": {"kcal": 250}, "source": "mine"}}):
            settings.set_setting("products.source", "mine")
            self.assertEqual(products.scan(SKYR)["product"]["name"], "Bread")
        settings.set_setting("products.source", "off")
        self.assertEqual(products.scan(OTHER)["state"], "missing")
        self.get.assert_not_called()


class BelongsTests(HubCase):
    def test_a_photo_after_a_scan_belongs_to_the_scan(self):
        self.get.return_value = MISS
        products.scan(SKYR)
        found = self.label(table(), SKYR)
        self.assertEqual((found["belongs"], found["draft"]["code"], found["product"], found["choices"]), ("scan", SKYR, None, []))

    def test_a_label_of_something_else_than_the_scan_asks(self):
        self.get.return_value = hit(nutriments={})
        products.scan(SKYR)
        found = self.label(table(name="Rugbrød", brand="Example Bakery"), SKYR)
        self.assertEqual((found["belongs"], [c["name"] for c in found["choices"]]), ("ask", ["Skyr natural"]))
        self.assertIsNone(found["draft"]["code"])
        self.assertEqual(self.label(table(barcode=OTHER), SKYR)["belongs"], "ask")
        self.assertEqual(self.label(table(name="SKYR 1000 g"), SKYR)["belongs"], "scan")

    def test_a_legible_name_is_enough(self):
        found = self.label(table(name="Rugbrød"))
        self.assertEqual((found["belongs"], found["product"], found["draft"]["name"]), ("name", None, "Rugbrød"))
        known = self.known()
        self.assertEqual(self.label(table(name="skyr  natural"))["product"], known["id"])

    def test_a_name_that_fits_two_products_asks(self):
        self.known(brand="Example Dairy")
        self.known(brand="Other Dairy")
        found = self.label(table(name="Skyr natural"))
        self.assertEqual((found["belongs"], len(found["choices"])), ("ask", 2))
        self.assertEqual(self.label(table(name="Skyr natural", brand="Other Dairy"))["belongs"], "name")

    def test_a_label_with_no_name_asks(self):
        self.assertEqual((self.label(table())["belongs"], self.label(table())["choices"]), ("ask", []))
        known = self.known()
        self.assertEqual(self.label(table())["choices"], [{"id": known["id"], "name": "Skyr natural", "brand": "Example Dairy"}])

    def test_a_barcode_in_the_photo(self):
        self.assertEqual(self.label({"label": False, "barcode": SKYR}), {"state": "code", "code": SKYR})
        self.assertEqual(self.label(table(barcode=SKYR))["belongs"], "code")

    def test_a_bad_photo_or_code(self):
        with self.assertRaises(products.ProductError):
            self.label({"label": False})
        with self.assertRaises(products.ProductError):
            self.label(table(), "123")
        with self.assertRaises(products.ProductError):
            products.read_label("nothing")


class KeepTests(HubCase):
    def test_a_label_is_found_by_the_next_scan(self):
        self.get.return_value = MISS
        products.scan(SKYR)
        draft = self.label(table(name="Rugbrød"), SKYR)["draft"]
        kept = products.save(draft)
        self.assertEqual((kept["source"], kept["code"]), ("label", SKYR))
        found = products.scan(SKYR)
        self.assertEqual((found["state"], found["product"]["id"], self.get.call_count), ("found", kept["id"], 1))

    def test_a_code_joins_a_product_that_had_none(self):
        known = self.known()
        self.assertEqual(self.known(id=known["id"], code=SKYR)["code"], SKYR)
        self.assertEqual(self.known(id=known["id"], code=OTHER)["code"], SKYR)
        other = self.known("Bread")
        self.assertIsNone(self.known("Bread", id=other["id"], code=SKYR)["code"])
        self.assertEqual(store.by_code(SKYR)["id"], known["id"])

    def test_what_cannot_be_kept(self):
        for raw in ({"name": "", "values": {"kcal": 1}}, {"name": "Bread", "values": {}}, {"name": "Bread", "values": {"kcal": "x"}},
                    {"name": "Bread", "values": {"kcal": 1}, "code": "123"}, {"name": "Bread", "values": {"kcal": 1}, "id": 99}):
            with self.assertRaises(products.ProductError):
                products.save(raw)

    def test_eating_it_counts_in_the_day(self):
        known = self.known(code=SKYR)
        meal = products.log(known["id"], 200, "g", client_id="a")
        self.assertEqual((meal["what"], meal["kcal"], meal["estimated"], meal["source"]), ("Example Dairy Skyr natural", 126, False, "app"))
        self.assertEqual(meal["items"][0]["product"], known["id"])
        self.assertEqual((meals.today_total(), meals.today_sums()["nutrients"]["protein_g"]), (126, 22))
        rows = [row for row in meals.days(time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400)), "2999-01-01")["days"] if row["entries"]]
        self.assertEqual([(row["kcal"], row["nutrients"]["protein_g"]) for row in rows], [(126, 22)])
        self.assertIn(goals.KCAL, rows[0]["marks"])

    def test_the_same_tap_twice_logs_once(self):
        known = self.known()
        first = products.log(known["id"], 200, "g", client_id="a")
        self.assertEqual(products.log(known["id"], 200, "g", client_id="a")["id"], first["id"])
        self.assertEqual(len(meals.store.meals()), 1)
        products.log(known["id"], 200, "g", client_id="b")
        self.assertEqual(len(meals.store.meals()), 2)

    def test_a_second_scan_says_it_was_just_logged(self):
        known = self.known(code=SKYR)
        self.assertIsNone(products.scan(SKYR)["logged_at"])
        meal = products.log(known["id"], 200, "g")
        self.assertEqual(products.scan(SKYR)["logged_at"], meal["ts"])
        self.assertIsNone(products.scan(SKYR, now=time.time() + products.AGAIN_S + 60)["logged_at"])

    def test_unknown_calories_are_not_invented_by_a_later_correction(self):
        known = products.save({"name": "Oat drink", "basis": "ml", "values": {"protein_g": 1}})
        meal = products.log(known["id"], 200, "ml")
        self.assertEqual((meal["kcal"], meal["partial"], meal["items"][0]["unit"], meal["text"]), (None, True, "ml", "Oat drink 200 ml"))
        [food] = meal["items"]
        edited = meals.edit(meal["id"], [{"name": food["name"], "grams": 100, "base": food}])
        self.assertEqual((edited["kcal"], edited["nutrients"], edited["estimated"]), (None, {"protein_g": 1}, False))
        self.thought.assert_not_called()

    def test_a_product_beside_a_guess_makes_the_meal_an_estimate(self):
        known = self.known()
        meal = products.log(known["id"], 100, "g")
        guess = {"name": "Berries", "grams": 50, "kcal": 25}
        edited = meals.edit(meal["id"], [{"name": f["name"], "grams": f["grams"], "base": f} for f in (meal["items"][0], guess)])
        self.assertEqual((edited["kcal"], edited["estimated"]), (88, True))


class RouteTests(HubCase):
    def setUp(self):
        super().setUp()
        for target in (server, devices):
            self.patch(target, "get_config", return_value={"hub_token": TOKEN})
        self.client = TestClient(server.app, headers={"X-Diablo-Token": TOKEN})
        self.addCleanup(components.forget)

    def test_the_whole_way(self):
        found = self.client.post("/v1/products/scan", json={"text": SKYR, "kind": "ean13"}).json()
        reply = self.client.post(f"/v1/products/{found['product']['id']}/log", json={"amount": 1, "unit": "serving", "client_id": "a"})
        self.assertEqual((reply.status_code, reply.json()["meal"]["kcal"]), (200, 94))
        kept = self.client.post("/v1/products", json={"name": "Bread", "basis": "g", "values": {"kcal": 250}}).json()["product"]
        self.assertEqual(self.client.post(f"/v1/products/{kept['id']}/log", json={"amount": 1, "unit": "pack"}).status_code, 400)
        self.assertEqual(self.client.post("/v1/products", json={"name": " ", "basis": "g", "values": {}}).status_code, 400)
        self.assertEqual(self.client.post("/v1/products/label", json={"file": "nothing"}).status_code, 422)
        file_id = self.photo()
        with mock.patch.dict("os.environ", {"DIABLO_HUB_FILES": self.tmp.name}):
            self.patch(seeing, "ask", side_effect=seeing.NoSight("down"))
            self.assertEqual(self.client.post("/v1/products/label", json={"file": file_id}).status_code, 502)

    def test_the_switch_the_app_turns(self):
        def row():
            return next(part for part in self.client.get("/v1/components").json()["components"] if part["id"] == "products")

        self.assertEqual((row()["enabled"], row()["on"]), (True, True))
        self.client.put("/v1/settings/components.products", json={"value": "off"})
        self.assertEqual((row()["enabled"], row()["on"]), (False, False))
        self.assertEqual(self.client.post("/v1/products/scan", json={"text": "hello"}).status_code, 404)
        self.assertEqual(self.client.get("/v1/meals").status_code, 200)
        self.client.put("/v1/settings/components.products", json={"value": "on"})
        self.assertEqual(self.client.post("/v1/products/scan", json={"text": "hello"}).status_code, 200)

    def test_it_goes_with_the_meals(self):
        db.set_setting("components.meals", "off")
        components.forget()
        self.assertEqual(self.client.post("/v1/products/scan", json={"text": "hello"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()

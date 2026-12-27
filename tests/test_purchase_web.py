"""Buying in any web shop as the hub does it: the card, his yes, the caps, and what stays his to do (hub/parts/purchases/purchase/providers/web.py)."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]

from test_browser import HUB, Case

from hub import lockguard, questions, settings
from hub.parts.browser import handing
from hub.parts.purchases.purchase import flow, rates

REAL_COMPONENTS = True
PAGE = {"site": "fern.example.org", "at": "fern.example.org", "total": 14100, "currency": "DKK", "subtotal": 10200, "items": [["Fern", 2, 9000], ["Moss", 1, 1200]],
        "delivery": "Delivered in 2-4 days", "note": "", "button": "Pay 141 kr", "digest": "sum-1", "to": "Example Street 12, 1234 Sometown", "adds": True}


class InAWebShop(Case):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.dict("os.environ", {"DIABLO_PURCHASE_STATE": self.enterContext(tempfile.TemporaryDirectory()), "DIABLO_PURCHASE_ORDER_CAP_KR": "300", "DIABLO_PURCHASE_DAY_CAP_KR": "500"}))
        self.enterContext(mock.patch.object(rates, "_held", {"at": 0.0, "rates": {}}))
        self.enterContext(mock.patch.object(rates, "rates", lambda: {"DKK": 7.46, "USD": 1.1}))
        self.pair()
        self.page, self.paid, self.after = dict(PAGE), {"state": "paid", "order": "FE-2231"}, {"state": "paid", "order": "FE-2231"}
        self.answers.update({"/buy": lambda body: {"read": self.page, "pay": self.paid, "after": self.after}[body["how"]], "/hold": {"site": "fern.example.org", "wall": ""}, "/done": {"done": True}})

    def how(self):
        return [body["how"] for path, body in self.asked if path == "/buy"]

    def quote(self):
        said = self.tool("purchase_quote", provider="web")
        found = re.search(r"Quote (pq\w+):", said)
        self.assertTrue(found, said)
        return found[1], questions.pending("main")[0]

    def buy(self, answer=0):
        quote_id, question = self.quote()
        questions.choose(question, [answer], source="app")
        return quote_id, self.tool("purchase_confirm", quote_id=quote_id)

    def test_he_is_asked_with_what_the_page_says_and_it_is_paid_once(self):
        quote_id, question = self.quote()
        self.assertTrue(question["paired"])
        self.assertEqual({each["label"]: each["value"] for each in question["approval"]["fields"]}, {
            "Shop": "fern.example.org", "Items": "2 x Fern; 1 x Moss", "Total": "141 kr (102 kr items, 39 kr fees)", "Delivery": "Delivered in 2-4 days, to Example Street 12, 1234 Sometown", "Quote": quote_id})
        self.assertIn("he has not answered yet", self.tool("purchase_confirm", quote_id=quote_id))
        self.assertEqual(self.client.post(f"/v1/questions/{question['id']}/answer", headers=HUB, json={"choices": [0]}).status_code, 403)
        questions.choose(question, [0], source="app")
        said = self.tool("purchase_confirm", quote_id=quote_id)
        self.assertIn("Ordered at fern.example.org for 141 kr, order FE-2231", said)
        self.assertIn("Already ordered", self.tool("purchase_confirm", quote_id=quote_id))
        self.assertEqual([(body["how"], body.get("digest")) for path, body in self.asked if path == "/buy"], [("read", None), ("read", None), ("pay", "sum-1")])
        self.assertEqual(flow.open_orders(), [])
        self.assertIn("141 kr", self.tool("purchase_status"))

    def test_a_turn_that_read_the_shop_is_asked_once_and_with_the_order_itself(self):
        from hub import gate, tools

        quote = tools.BY_NAME["purchase_quote"]
        self.assertEqual((gate.does(quote, {"provider": "web"}), gate.does(quote, {"provider": "ubereats"}), gate.does(quote, {})), ("read", "act", "act"))
        self.assertTrue(quote.brings)
        self.quote()
        self.assertEqual([each["header"] for each in (self.quote()[1], *questions.pending("main"))], ["Buy it?"] * (1 + len(questions.pending("main"))))

    def test_what_he_blocked_does_not_ask_him(self):
        from hub import permissions

        permissions.choose("purchase_quote", "never")
        self.addCleanup(permissions.choose, "purchase_quote", "allow")
        self.assertIn("Blocked", self.tool("purchase_quote", provider="web"))
        self.assertEqual(questions.pending("main"), [])

    def test_a_no_pays_nothing(self):
        self.assertIn("he did not say yes", self.buy(1)[1])
        self.assertNotIn("pay", self.how())

    def test_a_page_that_says_something_else_asks_again(self):
        for change in ({"total": 14200}, {"items": [["Fern", 3, 9000]]}, {"note": "Renews every month"}, {"currency": "SEK"}, {"at": "till.quickpay.net"}, {"delivery": "Delivered in 40-60 days"}, {"to": "Example Street 21"}, {"digest": "sum-2"}):
            self.page = dict(PAGE)
            quote_id, question = self.quote()
            questions.choose(question, [0], source="app")
            self.page = {**PAGE, **change}
            with mock.patch.object(rates, "rates", lambda: {"DKK": 7.46, "SEK": 11.0}):
                self.assertIn("asked him again", self.tool("purchase_confirm", quote_id=quote_id), change)
            self.assertNotEqual(questions.pending("main")[0]["id"], question["id"])
        self.assertNotIn("pay", self.how())

    def test_the_caps_hold_in_the_money_of_the_shop(self):
        self.page.update(total=5000, subtotal=5000, currency="USD")
        self.assertIn("over his cap of 300 kr", self.tool("purchase_quote", provider="web"))
        self.page.update(total=2000, subtotal=2000)
        self.assertIn({"label": "Total", "value": "20.00 USD, about 139.71 kr"}, self.quote()[1]["approval"]["fields"])
        with mock.patch.object(rates, "rates", lambda: {}):
            self.assertIn("cannot be looked up", self.tool("purchase_quote", provider="web"))

    def test_what_only_he_can_do_is_handed_to_him_and_then_looked_at(self):
        self.paid = {"state": "his", "why": "card_code", "pressed": False}
        quote_id, said = self.buy()
        self.assertIn("something only he can give", said)
        question = questions.pending("main")[0]
        self.assertEqual((question["page"], question["question"]), ("browser", "Enter the card security code and pay, at fern.example.org?"))
        with flow.store() as data:
            self.assertEqual(flow.spent_today(data), 14100)
        questions.choose(question, [handing.DONE], source="app")
        self.assertIn("Ordered at fern.example.org", self.tool("purchase_confirm", quote_id=quote_id))
        self.assertEqual(self.how().count("pay"), 1)

    def test_what_he_left_unpaid_is_no_order_and_what_is_not_clear_is_never_tried_again(self):
        self.paid = {"state": "his", "why": "no_card", "pressed": False}
        for after, said, spent in (({"state": "open"}, "he did not pay", 0), ({"state": "unclear"}, "Not sure it was ordered", 14100)):
            self.after = after
            quote_id, _ = self.buy()
            questions.choose(questions.pending("main")[0], [handing.NOT_NOW], source="app")
            self.assertIn(said, self.tool("purchase_confirm", quote_id=quote_id))
            self.assertIn("never buy it again" if spent else "Not ordered: quote", self.tool("purchase_confirm", quote_id=quote_id))
            with flow.store() as data:
                self.assertEqual(flow.spent_today(data), spent)
        self.assertEqual(self.how().count("pay"), 2)

    def test_an_answer_that_never_came_leaves_it_unknown(self):
        self.answers["/buy"] = lambda body: self.page if body["how"] == "read" else httpx.ReadTimeout("slow")
        quote_id, said = self.buy()
        self.assertIn("Not sure it was ordered", said)
        self.assertIn("never buy it again", self.tool("purchase_confirm", quote_id=quote_id))
        self.assertIn("nobody can tell whether it was ordered", self.tool("purchase_status"))
        with flow.store() as data:
            data["quotes"][quote_id]["state"] = "placing"
        self.assertIn("never buy it again", self.tool("purchase_confirm", quote_id=quote_id))
        with flow.store() as data:
            data["quotes"].clear()
        for code in ("no_choice", "vault", "changed"):
            self.answers["/buy"] = lambda body: self.page if body["how"] == "read" else httpx.Response(409, json={"problem": code})
            self.assertIn("Nothing was paid", self.buy()[1], code)

    def test_a_page_that_says_it_went_through_is_not_said_to_be_free(self):
        quote_id, question = self.quote()
        questions.choose(question, [0], source="app")
        self.answers["/buy"] = httpx.Response(409, json={"problem": "bought"})
        self.assertIn("never buy it again", self.tool("purchase_confirm", quote_id=quote_id))
        self.assertIn("Do not buy it again", self.tool("purchase_quote", provider="web"))
        with flow.store() as data:
            self.assertEqual(flow.spent_today(data), 14100)

    def test_he_is_not_said_to_have_left_it_while_he_has_the_card(self):
        self.paid, self.after = {"state": "his", "why": "card_code", "pressed": False}, {"state": "open"}
        quote_id, _ = self.buy()
        self.assertIn("Not known yet", self.tool("purchase_confirm", quote_id=quote_id))
        self.assertNotIn("after", self.how())
        self.assertIn("waits for him", self.tool("purchase_status"))
        self.after = {"state": "paid", "order": "FE-2231"}
        questions.choose(questions.pending("main")[0], [handing.DONE], source="app")
        self.assertIn("Ordered at fern.example.org", self.tool("purchase_confirm", quote_id=quote_id))

    def test_a_card_that_made_room_for_another_question_says_nothing_about_paying(self):
        self.paid, self.after = {"state": "his", "why": "card_code", "pressed": False}, {"state": "open"}
        quote_id, _ = self.buy()
        questions.ask("main", {"question": "Shall I make some tea?", "options": [{"label": "Yes, make tea"}, {"label": "No, skip the tea"}]})
        self.assertNotIn("he did not pay", self.tool("purchase_confirm", quote_id=quote_id))
        with flow.store() as data:
            self.assertEqual(flow.spent_today(data), 14100)

    def test_he_says_he_is_done_on_a_page_that_looks_untouched(self):
        self.paid, self.after = {"state": "his", "why": "no_card", "pressed": False}, {"state": "open"}
        quote_id, _ = self.buy()
        questions.choose(questions.pending("main")[0], [handing.DONE], source="app")
        self.assertIn("Not sure it was ordered", self.tool("purchase_confirm", quote_id=quote_id))
        with flow.store() as data:
            self.assertEqual(flow.spent_today(data), 14100)

    def test_a_card_that_is_gone_says_nothing_about_paying(self):
        self.paid, self.after = {"state": "his", "why": "card_code", "pressed": False}, {"state": "open"}
        quote_id, _ = self.buy()
        with mock.patch.object(handing.store, "hands", return_value=[]):
            self.assertIn("Not sure it was ordered", self.tool("purchase_confirm", quote_id=quote_id))
        with flow.store() as data:
            self.assertEqual(flow.spent_today(data), 14100)

    def test_a_long_address_is_cut_with_a_mark(self):
        self.page["to"] = "Alex Example, " + "Long Street " * 20
        value = next(each["value"] for each in self.quote()[1]["approval"]["fields"] if each["label"] == "Delivery")
        self.assertTrue(value.endswith("Street…") or value.endswith("Long…") or value.endswith("…"), value)
        self.assertNotIn(" …", value)

    def test_a_dearer_order_he_paid_himself_counts_as_what_it_cost(self):
        self.paid = {"state": "his", "why": "other_total", "pressed": True, "total": 19900, "currency": "DKK"}
        quote_id, _ = self.buy()
        questions.choose(questions.pending("main")[0], [handing.DONE], source="app")
        self.assertIn("for 199 kr", self.tool("purchase_confirm", quote_id=quote_id))
        with flow.store() as data:
            self.assertEqual(flow.spent_today(data), 19900)

    def test_two_shops_with_the_same_order_number_both_count(self):
        self.paid = {"state": "paid", "order": "1001"}
        for site in ("fern.example.org", "moss.example.org"):
            self.page = {**PAGE, "site": site, "at": site}
            self.assertIn("Ordered at", self.buy()[1])
        with flow.store() as data:
            self.assertEqual(flow.spent_today(data), 28200)

    def test_the_card_says_when_the_items_are_not_all_there(self):
        self.page.update(adds=False, to="", items=[["Fern", 0, 9000]])
        fields = {each["label"]: each["value"] for each in self.quote()[1]["approval"]["fields"]}
        self.assertEqual((fields["Items"], fields["Delivery"]), ("Fern. They do not add up to the total", "Delivered in 2-4 days, to an address the page does not show"))
        self.page.update(note="Then 49 kr per month", delivery="")
        self.assertEqual([each["label"] for each in self.quote()[1]["approval"]["fields"]], ["Shop", "Items", "Total", "Delivery", "Note", "Quote"])

    def test_the_card_names_what_the_total_does_not_explain(self):
        self.page.update(beyond="Delivery 4.99", note="Then 49 kr per month " * 8)
        note = next(each["value"] for each in self.quote()[1]["approval"]["fields"] if each["label"] == "Note")
        self.assertTrue(note.startswith("Then 49 kr") and note.endswith("Also on the page: Delivery 4.99"), note)

    def test_an_order_too_long_for_a_card_is_said(self):
        self.page["items"] = [["Fern " * 100, 1, 100]] * 30
        self.assertIn("could not ask him", self.tool("purchase_quote", provider="web"))

    def test_a_long_cart_is_all_on_the_card(self):
        self.page["items"] = [[f"Plant number {n} in a clay pot", 1, 100] for n in range(1, 25)]
        shown = self.quote()[1]["approval"]
        self.assertIn({"label": "Items", "value": "24, listed below"}, shown["fields"])
        self.assertEqual(len(shown["body"].splitlines()), 24)

    def test_nothing_is_bought_from_a_locked_desk_or_without_the_browser(self):
        quote_id, question = self.quote()
        questions.choose(question, [0], source="app")
        with mock.patch.object(lockguard, "armed", return_value={"restricted": True, "screen": "locked"}):
            self.assertIn("locked", self.tool("purchase_confirm", quote_id=quote_id))
        self.assertNotIn("pay", self.how())
        settings.set_setting("browser.use", "off")
        from hub import components

        components.forget()
        said = self.client.post("/v1/purchases/page", headers=HUB, json={"tool": "purchase_quote", "arguments": {"provider": "web"}})
        self.assertIn("not set up", json.dumps(said.json()))

    def test_a_page_that_is_not_the_last_says_what_to_do(self):
        self.answers["/buy"] = httpx.Response(409, json={"problem": "no_pay_button"})
        self.assertIn("Go on to the last page before paying", self.tool("purchase_quote", provider="web"))
        self.assertIn("browser_open", self.tool("purchase_search", provider="web", query="a fern"))


class Rates(unittest.TestCase):
    def test_the_bank_is_read_and_an_old_answer_does_not_count(self):
        text = "<Cube time='2026-01-05'><Cube currency='USD' rate='1.10'/><Cube currency='DKK' rate='7.46'/></Cube>"
        with mock.patch.object(rates, "_held", {"at": 0.0, "rates": {}}):
            get = lambda *a, **k: httpx.Response(200, text=text, request=httpx.Request("GET", rates.WHERE))
            self.assertEqual(rates.rates(1e9, get), {"USD": 1.1, "DKK": 7.46})
            away = mock.Mock(side_effect=httpx.ConnectError("away"))
            self.assertTrue(rates.rates(1e9 + rates.FRESH_S + 1, away))
            self.assertEqual(rates.rates(1e9 + rates.OLD_S + 1, away), {})


if __name__ == "__main__":
    unittest.main()

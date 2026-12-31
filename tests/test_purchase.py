import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import charter, db, lockguard, mcp_server, modules, questions, tasks, tools
from hub.parts.food import food
from hub.parts.purchases import purchase
from hub.parts.purchases.purchase import flow, providers
from hub.parts.purchases.purchase.base import Cart, Line, Offer, Placed, Provider, ProviderError, Status
from hub.parts.purchases.purchase.providers import ubereats


class FakeShop(Provider):
    NAME = "fakeshop"
    TITLE = "Fake Shop"
    WHAT = "made up things"

    def __init__(self):
        self.total = 14900
        self.placed = []
        self.discarded = []
        self.states = ["preparing", "on_the_way", "delivered"]
        self.fail = None

    def search(self, query, constraints):
        return [Offer(title="Margherita", merchant="Example Pizza", price=9900, estimate=12900, eta="20 to 30 min",
                      ref={"item": "m1"}),
                Offer(title="Party tray", merchant="Example Pizza", price=59900, estimate=64900, ref={"item": "p1"})]

    def build_cart(self, offer, choices):
        if self.fail:
            raise ProviderError(self.fail)
        return Cart(merchant=offer.merchant, lines=[Line(offer.title, choices.get("quantity", 1), 9900, ["Deep pan"])],
                    subtotal=9900, fees=[["Delivery", self.total - 9900]], total=self.total, eta="25 min",
                    ref={"cart": "c1"})

    def refresh(self, cart):
        return Cart(merchant=cart.merchant, lines=cart.lines, subtotal=cart.subtotal,
                    fees=[["Delivery", self.total - cart.subtotal]], total=self.total, eta=cart.eta, ref=cart.ref)

    def place_order(self, cart):
        self.placed.append(cart)
        return Placed(order_id=f"order-{len(self.placed)}", eta="25 min")

    def order_status(self, order_id):
        return Status(state=self.states.pop(0) if self.states else "delivered")

    def discard(self, cart):
        self.discarded.append(cart)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        env = mock.patch.dict(os.environ, {"DIABLO_PURCHASE_STATE": str(Path(self.tmp.name) / "purchases"),
                                           "DIABLO_PURCHASE_ORDER_CAP_KR": "300", "DIABLO_PURCHASE_DAY_CAP_KR": "500",
                                           "DIABLO_CONVERSATION": "main"})
        env.start()
        self.addCleanup(env.stop)
        unlocked = mock.patch.object(lockguard, "armed", return_value={"restricted": False})
        unlocked.start()
        self.addCleanup(unlocked.stop)
        self.shop = providers.register(FakeShop())
        self.addCleanup(providers.unregister, FakeShop.NAME)
        self.asked = []

    def ask(self, card, ttl_s):
        self.asked.append((card, ttl_s))
        return questions.ask("main", card, ttl_s=ttl_s)

    def offer_id(self):
        text = flow.search("fakeshop", "pizza")
        return text.split("\n")[1].split(":")[0]

    def quote_id(self):
        text = flow.quote(self.offer_id(), {"quantity": 1}, ask=self.ask)
        return text.split(":")[0].split()[-1], self.asked[-1]

    def answer(self, card_question_id, choice=0, text="", always=False):
        found = questions.get(card_question_id)
        return questions.choose(found, [choice] if choice is not None else [], text, "phone", always=always)

    def confirm(self, quote_id, saved=None):
        return flow.confirm(quote_id, ask=self.ask, look=questions.get,
                            save_task=(lambda task_id, fields: saved.append((task_id, fields))) if saved is not None else None)

    def question_id(self):
        return questions.listed(("pending",), "main")[0]["id"]


class SearchTest(Base):
    def test_offers_get_ids_and_the_ones_over_the_cap_are_left_out(self):
        text = flow.search("fakeshop", "pizza")
        self.assertIn("about 129 kr total, Margherita at Example Pizza", text)
        self.assertNotIn("Party tray", text)
        self.assertIn("Left out 1 that cost more than his cap of 300 kr", text)

    def test_an_unknown_shop_says_which_there_are(self):
        self.assertIn("ubereats", purchase.call("purchase_search", {"provider": "nowhere", "query": "x"}))

    def test_the_registry_finds_uber_eats_by_itself(self):
        self.assertIsInstance(providers.get("ubereats"), ubereats.UberEats)


class QuoteTest(Base):
    def test_the_hub_asks_with_the_exact_quote_and_no_always(self):
        quote_id, (card, ttl_s) = self.quote_id()
        found = questions.get(self.question_id())
        fields = {f["label"]: f["value"] for f in found["approval"]["fields"]}
        self.assertEqual(fields["Quote"], quote_id)
        self.assertEqual(fields["Total"], "149 kr (99 kr items, 50 kr fees)")
        self.assertEqual(fields["Merchant"], "Example Pizza")
        self.assertIn("Deep pan", fields["Items"])
        self.assertFalse(found["approval"]["always"])
        self.assertFalse(found["allow_text"])
        self.assertFalse(found["harmless"])
        self.assertEqual(ttl_s, flow.QUOTE_TTL_S)
        self.assertLessEqual(found["expires"] - found["created"], flow.QUOTE_TTL_S + 1)

    def test_a_cart_over_todays_cap_is_not_quoted(self):
        with flow.store() as data:
            data["orders"]["x"] = {"id": "x", "total": 40000, "placed_at": time.time(), "state": "delivered"}
        self.assertIn("over his cap of 500 kr a day", flow.quote(self.offer_id(), {}, ask=self.ask))
        self.assertEqual(self.asked, [])

    def test_a_cart_over_the_cap_is_not_quoted(self):
        self.shop.total = 31000
        text = flow.quote(self.offer_id(), {}, ask=self.ask)
        self.assertIn("over his cap of 300 kr an order", text)
        self.assertEqual(self.asked, [])
        self.assertEqual(len(self.shop.discarded), 1)

    def test_a_shop_that_says_no_quotes_nothing(self):
        self.shop.fail = "sold out"
        self.assertIn("Not quoted: sold out", flow.quote(self.offer_id(), {}, ask=self.ask))

    def test_a_stale_offer_is_refused(self):
        self.assertIn("No such offer", flow.quote("o000000", {}, ask=self.ask))


class ConfirmTest(Base):
    def test_nothing_is_bought_before_he_answers(self):
        quote_id, _ = self.quote_id()
        self.assertIn("he has not answered yet", self.confirm(quote_id))
        self.assertEqual(self.shop.placed, [])

    def test_a_no_buys_nothing(self):
        quote_id, _ = self.quote_id()
        self.answer(self.question_id(), 1)
        self.assertIn("he did not say yes", self.confirm(quote_id))
        self.assertEqual(self.shop.placed, [])

    def test_a_yes_places_it_once_with_a_task_card_and_an_audit_trail(self):
        quote_id, _ = self.quote_id()
        self.answer(self.question_id(), 0)
        saved = []
        text = self.confirm(quote_id, saved)
        self.assertIn("Ordered:", text)
        self.assertEqual(len(self.shop.placed), 1)
        self.assertEqual(saved[0][0], f"purchase-{quote_id}")
        self.assertEqual(saved[0][1]["state"], "working")
        self.assertIn("Already ordered", self.confirm(quote_id, saved))
        self.assertEqual(len(self.shop.placed), 1)
        events = [line["event"] for line in flow.audit_lines()]
        self.assertEqual(events, ["asked", "placing", "placed"])

    def test_the_task_card_lands_in_the_hub(self):
        quote_id, _ = self.quote_id()
        self.answer(self.question_id(), 0)
        self.confirm(quote_id)
        card = db.get_task(f"purchase-{quote_id}")
        self.assertEqual(card["state"], "working")
        self.assertEqual(card["title"], "Fake Shop: Example Pizza")

    def test_a_yes_to_another_card_does_not_count(self):
        quote_id, _ = self.quote_id()
        found = questions.get(self.question_id())
        with flow.store() as data:
            data["quotes"][quote_id]["total_text"] = "99 kr"
        self.answer(found["id"], 0)
        self.assertIn("does not show this quote", self.confirm(quote_id))
        self.assertEqual(self.shop.placed, [])

    def test_a_standing_yes_never_counts(self):
        quote_id, _ = self.quote_id()
        found = questions.get(self.question_id())
        found["answer"] = {"choices": [0], "labels": [flow.YES], "text": "", "source": "always", "at": time.time()}
        found["state"] = "answered"
        self.assertIn("standing approval never counts", flow.approval_problem(found, quote_id, self.held(quote_id)))

    def test_an_expired_quote_buys_nothing(self):
        quote_id, _ = self.quote_id()
        self.answer(self.question_id(), 0)
        with flow.store() as data:
            data["quotes"][quote_id]["expires"] = time.time() - 1
        self.assertIn("ran out", self.confirm(quote_id))
        self.assertEqual(self.shop.placed, [])

    def test_a_moved_total_asks_again_instead_of_buying(self):
        quote_id, _ = self.quote_id()
        self.answer(self.question_id(), 0)
        self.shop.total = 16900
        text = self.confirm(quote_id)
        self.assertIn("now says 169 kr", text)
        self.assertEqual(self.shop.placed, [])
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(self.held(quote_id)["state"], "changed")
        new_quote = text.split("for quote ")[1].split(".")[0]
        self.assertEqual(self.held(new_quote)["replaces"], quote_id)
        self.assertIn("price_changed", [line["event"] for line in flow.audit_lines()])

    def test_the_day_cap_holds_across_orders(self):
        quote_id, _ = self.quote_id()
        self.answer(self.question_id(), 0)
        with flow.store() as data:
            data["orders"]["x"] = {"id": "x", "total": 40000, "placed_at": time.time(), "state": "delivered",
                                   "provider": "fakeshop", "provider_title": "Fake Shop", "merchant": "M", "items": "1 x a"}
        self.assertIn("goes over his cap of 500 kr a day", self.confirm(quote_id))
        self.assertEqual(self.shop.placed, [])

    def test_a_locked_desk_buys_nothing(self):
        quote_id, _ = self.quote_id()
        self.answer(self.question_id(), 0)
        with mock.patch.object(lockguard, "armed", return_value={"restricted": True, "screen": "locked"}):
            self.assertIn("screen is locked", self.confirm(quote_id))
        with mock.patch.object(lockguard, "armed", return_value={"restricted": True, "screen": "locked", "kind": "phone", "host": "watch"}):
            self.assertIn("his watch is locked", self.confirm(quote_id))
        self.assertEqual(self.shop.placed, [])

    def test_a_shop_failure_is_final_for_that_quote(self):
        quote_id, _ = self.quote_id()
        self.answer(self.question_id(), 0)
        with mock.patch.object(self.shop, "place_order", side_effect=ProviderError("card declined")):
            self.assertIn("card declined", self.confirm(quote_id))
        self.assertIn("is failed", self.confirm(quote_id))

    def held(self, quote_id):
        with flow.store() as data:
            return dict(data["quotes"][quote_id])


class SafetyTest(Base):
    def test_a_quote_being_paid_counts_against_the_day_cap(self):
        first, _ = self.quote_id()
        second, _ = self.quote_id()
        self.answer(self.question_id(), 0)
        with flow.store() as data:
            data["quotes"][first].update(state="placing", placing_at=time.time())
            data["quotes"][first]["cart"]["total"] = 40000
        self.assertIn("cap of 500 kr a day", self.confirm(second))
        self.assertEqual(self.shop.placed, [])

    def test_a_shop_answer_nobody_can_read_leaves_the_quote_unknown_not_stuck(self):
        quote_id, _ = self.quote_id()
        self.answer(self.question_id(), 0)
        with mock.patch.object(self.shop, "place_order", side_effect=KeyError("orderUUID")):
            self.assertIn("Not sure it was ordered", self.confirm(quote_id))
        self.assertIn("is unknown", self.confirm(quote_id))
        with flow.store() as data:
            self.assertEqual(flow.spent_today(data), 14900)

    def test_an_order_nobody_can_follow_is_let_go_after_a_week(self):
        with flow.store() as data:
            data["orders"]["x"] = {"id": "", "known": False, "state": "placed", "placed_at": time.time() - flow.KEEP_S - 1}
        with flow.store() as data:
            self.assertEqual(data["orders"], {})

    def test_reading_the_state_does_not_write_it(self):
        self.quote_id()
        path = flow.state_dir() / "state.json"
        before = path.stat().st_mtime_ns
        time.sleep(0.01)
        flow.open_orders()
        flow.status()
        self.assertEqual(path.stat().st_mtime_ns, before)

    def test_the_api_brain_asks_in_its_own_conversation(self):
        from hub import agent

        offer = self.offer_id()
        with mock.patch.dict(os.environ, {"DIABLO_CONVERSATION": ""}):
            agent._call_tool("purchase_quote", {"offer_id": offer}, {"guard_conv": "web-7"})
        self.assertEqual(questions.listed(("pending",), "web-7")[0]["header"], "Buy it?")


class SpokenAnswerTest(Base):
    def test_buy_it_answers_the_card_and_a_bare_yes_does_not(self):
        self.quote_id()
        found = questions.get(self.question_id())
        self.assertEqual(questions.parse_reply(found, "yes, buy it"), [0])
        self.assertEqual(questions.parse_reply(found, "buy it"), [0])
        self.assertIsNone(questions.parse_reply(found, "yes"))
        self.assertFalse(questions.says_always(found, "always buy it"))


class TrackTest(Base):
    def test_the_card_follows_the_order_until_it_is_delivered(self):
        quote_id, _ = self.quote_id()
        self.answer(self.question_id(), 0)
        saved = []
        self.confirm(quote_id, saved)
        now = time.time()
        for step in range(1, 4):
            flow.track(now + step * flow.TRACK_EVERY_S, lambda task_id, fields: saved.append((task_id, fields)))
        self.assertEqual([fields["state"] for _, fields in saved], ["working", "working", "working", "done"])
        self.assertEqual(saved[-1][1]["step"], "Delivered")
        self.assertEqual(flow.open_orders(), [])
        self.assertIn("Delivered", flow.status())

    def test_an_order_with_no_news_for_hours_is_let_go(self):
        quote_id, _ = self.quote_id()
        self.answer(self.question_id(), 0)
        self.confirm(quote_id, [])
        flow.track(time.time() + flow.TRACK_MAX_S + 1, lambda *a: None)
        self.assertEqual(flow.open_orders(), [])


def menu_item(price=9900):
    return {"uuid": "item1", "title": "Pepperoni", "price": price, "sectionUuid": "s1", "subsectionUuid": "ss1",
            "customizationsList": [
                {"uuid": "g1", "title": "Bund", "minPermitted": 1, "maxPermitted": 1, "options": [
                    {"uuid": "o1", "title": "Familie", "price": 7500, "childCustomizationList": []},
                    {"uuid": "o2", "title": "Almindelig", "price": 0, "childCustomizationList": [
                        {"uuid": "g2", "title": "Ost", "minPermitted": 1, "maxPermitted": 1, "options": [
                            {"uuid": "o3", "title": "Ekstra ost", "price": 1000},
                            {"uuid": "o4", "title": "Normal ost", "price": 0}]}]}]},
                {"uuid": "g3", "title": "Tilbehør", "minPermitted": 0, "maxPermitted": 3, "options": [
                    {"uuid": "o5", "title": "Champignon", "price": 1800},
                    {"uuid": "o6", "title": "Jalapeños", "price": 1800}]}]}


CHECKOUT = {"checkoutPayloads": {"fareBreakdown": {"charges": [
    {"key": "eats_fare.subtotal", "rawValue": 99.0, "label": "Subtotal"},
    {"key": "eats.mp.charges.delivery_fee", "rawValue": 29.0, "label": "Delivery fee"},
    {"key": "eats.mp.charges.delivery_fee.tax", "rawValue": 5.8},
    {"key": "eats.mp.charges.basket_dependent_fee_intl", "rawValue": 10.89, "label": "Service fee"},
    {"key": "eats_fare.total", "rawValue": 138.89, "label": "Total"}]}}}


class UberEatsTest(unittest.TestCase):
    def setUp(self):
        self.shop = ubereats.UberEats()
        self.calls = []

    def fake_post(self, endpoint, body, lat, lon):
        self.calls.append((endpoint, body))
        if endpoint == "getMenuItemV1":
            return menu_item()
        if endpoint == "createDraftOrderV2":
            return {"draftOrder": {"uuid": "draft1"}}
        if endpoint == "getCheckoutPresentationV1":
            return CHECKOUT
        if endpoint == "getActiveOrdersV1":
            return {"orders": [{"uuid": "ord1", "orderPhase": "EN_ROUTE"}]}
        if endpoint == "getPastOrdersV1":
            return {"ordersMap": {"ord2": {"baseEaterOrder": {"isCompleted": True}}}}
        raise food.FoodError(f"unexpected {endpoint}")

    def offer(self):
        return Offer(title="Pepperoni", merchant="Example Pizza", price=9900, estimate=13900,
                     ref={"store": "st1", "item": "item1", "section": "s1", "subsection": "ss1", "lat": 55.0, "lon": 12.0})

    def test_choices_go_in_the_shape_his_past_orders_carry(self):
        picked, labels, extra = ubereats.pick(menu_item()["customizationsList"], [])
        self.assertEqual(list(picked), ["g1+0", "g1+0,o2,g2+0"])
        self.assertEqual(picked["g1+0"][0]["customizationMeta"], {"title": "Bund", "isPickOne": False})
        self.assertEqual(labels, ["Almindelig", "Normal ost"])
        self.assertEqual(extra, 0)

    def test_a_named_choice_wins_and_an_unknown_one_is_refused(self):
        picked, labels, extra = ubereats.pick(menu_item()["customizationsList"], ["ekstra ost", "jalapeños"])
        self.assertIn("Ekstra ost", labels)
        self.assertIn("Jalapeños", labels)
        self.assertEqual(extra, 2800)
        with self.assertRaises(ProviderError):
            ubereats.pick(menu_item()["customizationsList"], ["anchovies"])

    def test_fewer_names_than_a_group_needs_are_topped_up_with_the_cheapest(self):
        groups = [{"uuid": "g", "title": "Choose 2 toppings", "minPermitted": 2, "maxPermitted": 2, "options": [
            {"uuid": "a", "title": "Pepperoni", "price": 500}, {"uuid": "b", "title": "Ham", "price": 0},
            {"uuid": "c", "title": "Olives", "price": 300}]}]
        _, labels, extra = ubereats.pick(groups, ["pepperoni"])
        self.assertEqual(labels, ["Pepperoni", "Ham"])
        self.assertEqual(extra, 500)

    def test_a_word_never_picks_an_option_that_says_no_to_it_nor_two_groups(self):
        groups = [{"uuid": "g1", "title": "Ost", "minPermitted": 0, "maxPermitted": 1, "options": [
                      {"uuid": "n", "title": "No cheese", "price": 0}, {"uuid": "x", "title": "Extra cheese", "price": 1000}]},
                  {"uuid": "g2", "title": "Toppings", "minPermitted": 0, "maxPermitted": 3, "options": [
                      {"uuid": "p", "title": "Pepperoni", "price": 0}]},
                  {"uuid": "g3", "title": "Extras", "minPermitted": 0, "maxPermitted": 3, "options": [
                      {"uuid": "p2", "title": "Extra pepperoni", "price": 1500}]}]
        picked, labels, extra = ubereats.pick(groups, ["cheese", "pepperoni"])
        self.assertEqual(labels, ["Extra cheese", "Pepperoni"])
        self.assertNotIn("g3+0", picked)

    def test_a_checkout_holding_other_items_changes_the_cart(self):
        cart = Cart(merchant="Example Pizza", lines=[Line("Pepperoni", 1, 9900)], subtotal=0, fees=[], total=0,
                    ref={"draft": "d", "lat": 55.0, "lon": 12.0})
        same = dict(CHECKOUT, cartItems=[{"title": "Pepperoni", "quantity": 1}])
        other = dict(CHECKOUT, cartItems=[{"title": "Margherita", "quantity": 1}])
        with mock.patch.object(food, "post", return_value=same):
            self.assertEqual(flow.items_text(self.shop.refresh(cart)), "1 x Pepperoni")
        with mock.patch.object(food, "post", return_value=other):
            self.assertEqual(flow.items_text(self.shop.refresh(cart)), "1 x Margherita")

    def test_the_total_comes_from_the_checkout(self):
        subtotal, charges, total = ubereats.fare(CHECKOUT)
        self.assertEqual((subtotal, total), (9900, 13889))
        self.assertEqual([c[0] for c in charges], ["Delivery fee", "Service fee"])
        with self.assertRaises(ProviderError):
            ubereats.fare({"nothing": []})

    def test_a_cart_is_a_draft_order_read_back_from_checkout(self):
        with mock.patch.object(food, "post", side_effect=self.fake_post):
            cart = self.shop.build_cart(self.offer(), {"options": [], "quantity": 2})
        self.assertEqual(cart.total, 13889)
        self.assertEqual(cart.ref["draft"], "draft1")
        self.assertEqual(cart.lines[0].quantity, 2)
        created = next(body for endpoint, body in self.calls if endpoint == "createDraftOrderV2")
        self.assertEqual(created["shoppingCartItems"][0]["quantity"], 2)
        self.assertEqual(created["currencyCode"], "DKK")
        self.assertNotIn("checkoutOrdersByDraftOrdersV1", [c[0] for c in self.calls])

    def test_a_checkout_with_no_total_drops_the_cart(self):
        def no_total(endpoint, body, lat, lon):
            return {} if endpoint == "getCheckoutPresentationV1" else self.fake_post(endpoint, body, lat, lon)
        with mock.patch.object(food, "post", side_effect=no_total):
            with self.assertRaises(ProviderError):
                self.shop.build_cart(self.offer(), {})
        self.assertIn("discardDraftOrdersV1", [c[0] for c in self.calls])

    def test_order_status_reads_active_then_past_orders(self):
        with mock.patch.object(food, "post", side_effect=self.fake_post), \
                mock.patch.object(food, "where", return_value=(55.0, 12.0, "home")):
            self.assertEqual(self.shop.order_status("ord1").state, "on_the_way")
            self.assertEqual(self.shop.order_status("ord2").state, "delivered")
            self.assertEqual(self.shop.order_status("ord3").state, "unknown")

    def test_search_leaves_out_what_he_does_not_want(self):
        found = [{"uuid": "st1", "name": "Example Pizza", "eta": [20, 30], "fee": 29, "rating": 4.5, "items": [
            {"title": "Pizza Funghi", "desc": "tomat, ost, champignon", "kr": 79, "section": "Pizza", "uuid": "a"},
            {"title": "Pizza Pepperoni", "desc": "tomat, ost, pepperoni", "kr": 85, "section": "Pizza", "uuid": "b"},
            {"title": "Pizza Hawaii", "desc": "tomat, ost, skinke, ananas", "kr": 82, "section": "Pizza", "uuid": "c"}]}]
        with mock.patch.object(food, "where", return_value=(55.0, 12.0, "home")), \
                mock.patch.object(food, "gather", return_value=found), \
                mock.patch.object(food, "uber_one", return_value=False), \
                mock.patch.object(ubereats, "taste_rules", return_value=[]):
            constraints = {"avoid": ["mushrooms", "pineapple"]}
            offers = self.shop.search("pizza", constraints)
        self.assertEqual([o.title for o in offers], ["Pizza Pepperoni"])
        self.assertEqual(offers[0].ref["item"], "b")
        self.assertIn("Left out 2", constraints["notes"][0])

    def test_search_goes_by_his_taste_profile(self):
        rules = [("a rule",)]
        with mock.patch.object(food, "where", return_value=(55.0, 12.0, "home")), \
                mock.patch.object(food, "gather", return_value=[]), \
                mock.patch.object(food, "uber_one", return_value=False), \
                mock.patch.object(ubereats, "taste_rules", return_value=rules), \
                mock.patch.object(food, "dishes", return_value=[]) as dishes:
            self.shop.search("pizza", {})
        self.assertIs(dishes.call_args.args[4], rules)


class WiringTest(unittest.TestCase):
    def test_every_tool_reaches_the_brains(self):
        listed = {tool["name"] for tool in mcp_server.tools()}
        for tool in purchase.TOOLS:
            self.assertIn(tool["name"], listed)
            self.assertEqual(tools.part_of(tool["name"]), "purchases")

    def test_only_reading_runs_from_a_locked_desk(self):
        self.assertTrue(lockguard.allowed("purchase_search"))
        self.assertTrue(lockguard.allowed("purchase_status"))
        self.assertFalse(lockguard.allowed("purchase_quote"))
        self.assertFalse(lockguard.allowed("mcp__diablo__purchase_confirm"))

    def test_both_charters_say_how_to_buy(self):
        for persona in ("diablo", "milim"):
            text = charter.charter(persona)
            self.assertIn("purchase_confirm", text)
            self.assertIn("Never ask about a purchase with ask_user yourself", text)

    def test_the_mcp_server_asks_through_the_hub_with_the_quote_ttl(self):
        sent = {}

        class Answer:
            status_code = 200

            def json(self):
                return {"question": {"id": "q12345678"}}

        def post(url, headers, json, timeout):
            sent.update(json)
            return Answer()

        with mock.patch.object(mcp_server, "turn_origin", return_value="phone"):
            found = mcp_server.hub_question({"header": "Buy it?"}, "main", 600, post=post)
        self.assertEqual(found["id"], "q12345678")
        self.assertEqual(sent["ttl_s"], 600)
        self.assertEqual(sent["conv"], "main")


if __name__ == "__main__":
    unittest.main()

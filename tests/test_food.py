import datetime as dt
import http.client
import io
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db, lockguard, modules, settings, tools
from hub.parts.meals import meals
from hub.parts.food import food
from hub.parts.health import health

HOME = "55.0000,12.0000"


def at(hour, minute=0, day=dt.date(2026, 3, 10)):
    return dt.datetime.combine(day, dt.time(hour, minute)).timestamp()


def store(uuid, name, eta=(15, 30), fee="Leveringsgebyr på 29.00kr", orderable=True, action=None, rating="4.6"):
    return {
        "storeUuid": uuid,
        "title": {"text": name},
        "meta": [{"text": fee, "badgeType": "FARE"}, {"text": f"{eta[0]} min", "badgeType": "ETD"}],
        "rating": {"text": rating},
        "actionUrl": action or f"/store/{uuid}?diningMode=DELIVERY",
        "tracking": {"storePayload": {"isOrderable": orderable,
                                      "etdInfo": {"dropoffETARange": {"min": eta[0], "max": eta[1]}}}},
    }


def item(title, kr, desc="", sold_out=False, uuid=None):
    return {"uuid": uuid or title, "title": title, "itemDescription": desc, "price": kr * 100,
            "isSoldOut": sold_out, "isAvailable": True}


def section(title, items):
    return {"payload": {"standardItemsPayload": {"title": {"text": title}, "catalogItems": items}}}


SEARCH = {
    "feedItems": [
        {"type": "REGULAR_STORE", "store": store("bowl", "Bowl Street")},
        {"type": "REGULAR_STORE", "store": store("slice", "Slice Corner", eta=(20, 35))},
        {"type": "REGULAR_STORE", "store": store("shut", "Closed Kitchen")},
        {"type": "REGULAR_STORE", "store": store("far", "Far Away Poke", orderable=False,
                                                 action="/store/far?diningMode=PICKUP")},
    ]
}

MENUS = {
    "bowl": {"title": "Bowl Street", "isOpen": True, "isOrderable": True, "catalogSectionsMap": {"m": [
        section("Popular", [
            item("Family party platter", 499, "sushi for four"),
            item("Salmon poke bowl", 149, "rice, salmon, edamame, cucumber"),
            item("Crispy chicken burger", 129, "fried chicken, mayo, fries"),
            item("_Chicken teriyaki bowl", 139, "grilled chicken, broccoli"),
            item("Sold out salad", 120, "greens", sold_out=True),
            item("Edamame", 35, "a side"),
        ]),
        section("Drikkevarer", [item("Cola", 50)]),
    ]}},
    "slice": {"title": "Slice Corner", "isOpen": True, "isOrderable": True, "catalogSectionsMap": {"m": [
        section("Pizza", [item("Pepperoni pizza", 119, "tomato, mozzarella, pepperoni")]),
    ]}},
    "shut": {"title": "Closed Kitchen", "isOpen": False, "isOrderable": True, "catalogSectionsMap": {"m": [
        section("Mains", [item("Grilled fish", 159)]),
    ]}},
}


def fake_post(endpoint, body, lat, lon):
    if endpoint == "getSearchFeedV1":
        return SEARCH
    if endpoint == "getStoreV1":
        return MENUS[body["storeUuid"]]
    raise AssertionError(endpoint)


class FoodCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for holder in food.CACHES:
            holder.clear()
            self.addCleanup(holder.clear)
        patcher = mock.patch.dict("os.environ", {"DIABLO_DELIVERY_AT": HOME,
                                                 "DIABLO_UBEREATS_COOKIES": str(Path(self.tmp.name) / "none.txt")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.post = mock.patch.object(food, "post", side_effect=fake_post)
        self.posted = self.post.start()
        self.addCleanup(self.post.stop)

    def phone_at(self, lat, lon, received):
        settings.set_setting("phone.report", json.dumps({"location": {"lat": lat, "lon": lon}}))
        settings.set_setting("phone.received", str(received))


class WhereTest(FoodCase):
    def test_home_comes_from_local_env(self):
        self.assertEqual(food.where(), (55.0, 12.0, "home"))

    def test_phone_is_used_when_asked_or_when_home_is_not_set(self):
        now = time.time()
        self.phone_at(56.5, 10.5, now - 60)
        self.assertEqual(food.where("phone", now), (56.5, 10.5, "where his phone is"))
        with mock.patch.dict("os.environ", {"DIABLO_DELIVERY_AT": ""}):
            self.assertEqual(food.where(None, now)[:2], (56.5, 10.5))

    def test_a_stale_fix_in_a_fresh_report_is_not_used(self):
        now = time.time()
        settings.set_setting("phone.report", json.dumps({"location": {"lat": 56.5, "lon": 10.5,
                                                                      "ts": (now - 2 * 86400) * 1000}}))
        settings.set_setting("phone.received", str(now - 60))
        self.assertIsNone(food.phone_location(now))

    def test_an_old_phone_location_is_not_used(self):
        now = time.time()
        self.phone_at(56.5, 10.5, now - food.PHONE_STALE_S - 10)
        with mock.patch.dict("os.environ", {"DIABLO_DELIVERY_AT": ""}):
            with self.assertRaises(food.FoodError):
                food.where(None, now)

    def test_nonsense_home_falls_through(self):
        with mock.patch.dict("os.environ", {"DIABLO_DELIVERY_AT": "somewhere"}):
            self.assertIn("DIABLO_DELIVERY_AT", food.call("food_delivery_options", {}))


class ParseTest(FoodCase):
    def test_search_keeps_only_stores_that_deliver_now(self):
        found = food.search("poke", 55.0, 12.0)
        self.assertEqual([s["uuid"] for s in found], ["bowl", "slice", "shut"])
        self.assertEqual(found[0]["fee"], 29.0)
        self.assertEqual(found[0]["eta"], [15, 30])
        self.assertEqual(found[0]["rating"], 4.6)

    def test_menu_skips_drinks_sold_out_and_small_sides(self):
        card = food.menu("bowl", 55.0, 12.0)
        titles = [i["title"] for i in card["items"]]
        self.assertTrue(card["open"])
        self.assertIn("Chicken teriyaki bowl", titles)
        for gone in ("Cola", "Sold out salad", "Edamame"):
            self.assertNotIn(gone, titles)

    def test_only_sections_named_for_drinks_or_sides_are_skipped(self):
        for title in ("Drikkevarer", "Dips", "Ekstra tilbehør", "Vin"):
            self.assertTrue(food.skipped_section(title), title)
        for title in ("Vintermenu", "Vinger", "Sushi & dips", "Bowls med ekstra protein", "Burgers and sides"):
            self.assertFalse(food.skipped_section(title), title)

    def test_fees_written_either_way_round_are_read(self):
        self.assertEqual(food._money("Leveringsgebyr på 29.00kr"), 29.0)
        self.assertEqual(food._money("kr. 19 levering"), 19.0)
        self.assertIsNone(food._money("Gratis"))

    def test_lean_dishes_rank_above_fried_food_and_platters(self):
        ranked = [i["title"] for i in food.lean_items(food.menu("bowl", 55.0, 12.0)["items"], 4)]
        self.assertEqual(ranked[:2], ["Salmon poke bowl", "Chicken teriyaki bowl"])
        self.assertEqual(set(ranked[2:]), {"Family party platter", "Crispy chicken burger"})


class OptionsTest(FoodCase):
    def test_dishes_come_cheapest_first_by_total_with_fees(self):
        text = food.call("food_delivery_options", {})
        self.assertTrue(text.startswith("Calories: eaten 0 kcal today"))
        lines = [line for line in text.splitlines() if line[:1].isdigit()]
        self.assertEqual(lines[0], "1. 183 kr total: Chicken teriyaki bowl at Bowl Street (dish 139, delivery 29, "
                                   "service about 15, 15 to 30 min, rated 4.6): grilled chicken, broccoli")
        self.assertTrue(lines[1].startswith("2. 194 kr total: Salmon poke bowl"))
        self.assertEqual(len(lines), 2)
        self.assertNotIn("Pepperoni pizza", text)
        self.assertNotIn("Closed Kitchen", text)
        self.assertNotIn("Far Away Poke", text)
        self.assertNotIn("Family party platter", text)
        self.assertNotIn("Crispy chicken burger", text)
        self.assertIn("estimated at 11%", text)
        self.assertNotIn("Uber One", text)

    def test_a_named_dish_is_listed_even_when_it_is_not_lean(self):
        text = food.call("food_delivery_options", {"query": "pizza"})
        self.assertIn("1. 161 kr total: Pepperoni pizza at Slice Corner (dish 119, delivery 29, service about 13, "
                      "20 to 35 min, rated 4.6): tomato, mozzarella, pepperoni", text)

    def test_uber_one_drops_the_delivery_fee_above_the_minimum(self):
        settings.set_setting("food.uber_one_until", "2999-01-01")
        settings.set_setting("food.uber_one_min_kr", "125")
        text = food.call("food_delivery_options", {"query": "food"})
        self.assertIn("He has Uber One: no delivery fee from 125 kr of food.", text)
        self.assertIn("154 kr total: Chicken teriyaki bowl at Bowl Street (dish 139, free delivery with Uber One", text)
        self.assertIn("161 kr total: Pepperoni pizza at Slice Corner (dish 119, delivery 29", text)

    def test_an_ended_uber_one_counts_the_fee_again(self):
        settings.set_setting("food.uber_one_until", "2000-01-01")
        self.assertNotIn("Uber One", food.call("food_delivery_options", {}))

    def test_an_unknown_delivery_fee_is_counted_not_free(self):
        unknown = dict(SEARCH, feedItems=[{"type": "REGULAR_STORE",
                                           "store": dict(store("bowl", "Bowl Street"), meta=[])}])
        with mock.patch.dict(SEARCH, unknown):
            text = food.call("food_delivery_options", {"query": "poke"})
        self.assertIn("193 kr total: Chicken teriyaki bowl at Bowl Street (dish 139, delivery fee not shown, counted as 39", text)

    def test_a_small_order_pays_the_small_order_fee(self):
        rates = food.fees()
        self.assertEqual(food.service_fee(50, rates), 9 + 9)
        self.assertEqual(food.service_fee(100, rates), 11)
        self.assertEqual(food.service_fee(1000, rates), 26)

    def test_a_poorly_rated_store_is_left_out(self):
        low = dict(SEARCH, feedItems=[{"type": "REGULAR_STORE", "store": store("bowl", "Bowl Street", rating="3.2")}])
        with mock.patch.dict(SEARCH, low):
            self.assertIn("Nothing on Uber Eats is open", food.call("food_delivery_options", {"query": "poke"}))

    def test_a_query_searches_once_and_menus_are_kept(self):
        food.call("food_delivery_options", {"query": "poke", "stores": 1})
        searches = [c for c in self.posted.call_args_list if c.args[0] == "getSearchFeedV1"]
        self.assertEqual(len(searches), 1)
        self.assertEqual(searches[0].args[1]["userQuery"], "poke")
        count = self.posted.call_count
        text = food.call("food_delivery_options", {"query": "poke", "stores": 1})
        self.assertEqual(self.posted.call_count, count)
        self.assertNotIn("Slice Corner", text)

    def test_no_query_searches_the_lean_words_only(self):
        food.call("food_delivery_options", {})
        words = [c.args[1]["userQuery"] for c in self.posted.call_args_list if c.args[0] == "getSearchFeedV1"]
        self.assertEqual(words, list(food.LEAN_QUERIES))

    def test_a_challenge_stops_asking_and_says_so(self):
        self.post.stop()
        calls = []

        def challenge(request, timeout):
            calls.append(request.full_url)
            raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {},
                                         io.BytesIO(b'{"status":"failure","metadata":{"botdefense":{"state":"challenge"}}}'))

        with mock.patch("urllib.request.urlopen", challenge):
            first = food.call("food_delivery_options", {})
            second = food.call("food_delivery_options", {})
        self.post.start()
        self.assertEqual(len(calls), 1)
        self.assertIn("captcha", first)
        self.assertIn("captcha", second)
        self.assertIn("scripts/ubereats-login.sh", second)
        self.assertTrue(food.blocked_for() > 0)

    def test_a_lookup_that_gets_through_resets_the_backoff(self):
        food._blocked.update(strikes=3, since=time.time() - 600, until=time.time() - 120)
        food.call("food_delivery_options", {"query": "poke"})
        self.assertEqual(food._blocked, {})

    def test_a_lookup_from_the_cache_alone_keeps_the_backoff(self):
        food.call("food_delivery_options", {"query": "poke"})
        food._blocked.update(strikes=3, since=time.time() - 600, until=time.time() - 120)
        count = self.posted.call_count
        food.call("food_delivery_options", {"query": "poke"})
        self.assertEqual(self.posted.call_count, count)
        self.assertEqual(food._blocked["strikes"], 3)

    def test_menus_challenged_while_search_works_still_double_the_wait(self):
        def menus_challenged(endpoint, body, lat, lon):
            if endpoint == "getStoreV1":
                food.block()
            return fake_post(endpoint, body, lat, lon)

        self.posted.side_effect = menus_challenged
        for _ in range(3):
            food._searches.clear()
            self.assertIn("captcha", food.call("food_delivery_options", {"query": "poke"}))
        self.assertEqual(food._blocked["strikes"], 3)
        self.assertTrue(food.blocked_for() > 240)

    def test_a_challenge_mid_way_keeps_the_menus_already_read(self):
        def flaky(endpoint, body, lat, lon):
            if endpoint == "getStoreV1" and body["storeUuid"] != "bowl":
                raise food.Blocked("captcha")
            return fake_post(endpoint, body, lat, lon)

        self.posted.side_effect = flaky
        text = food.call("food_delivery_options", {"query": "poke"})
        self.assertIn("Bowl Street", text)
        self.assertNotIn("Slice Corner", text)

    def test_uber_eats_down_is_said_plainly(self):
        self.posted.side_effect = food.FoodError("Uber Eats did not answer: timed out")
        self.assertTrue(food.call("food_delivery_options", {}).startswith("not available: "))

    def test_nothing_open_says_so(self):
        with mock.patch.dict(SEARCH, {"feedItems": []}):
            self.assertIn("Nothing on Uber Eats is open", food.call("food_delivery_options", {"query": "ramen"}))


class BudgetTest(FoodCase):
    def test_a_set_target_wins(self):
        now = at(19)
        settings.set_setting("food.target_kcal", "2000")
        with mock.patch.object(meals, "estimate", return_value={"kcal": 800, "items": [], "minutes_ago": 0, "what": "Lunch"}):
            meals.log("lunch", now=now - 3600)
        line, left = food.budget(now)
        self.assertEqual(left, 1200)
        self.assertIn("his set target is 2000 kcal", line)

    def test_burn_is_projected_to_the_end_of_the_day(self):
        now = at(16)
        since = at(4)
        health.record({"day": "2026-03-10", "since": since, "until": now, "day_end": since + 86400,
                       "total_kcal": 1500, "active_kcal": 300}, now=now)
        line, left = food.budget(now)
        projected = 1500 + 1200 / (12 * 3600) * (12 * 3600)
        self.assertEqual(left, int(projected) - food.DEFAULT_DEFICIT)
        self.assertIn("about 2700 by the end of the day", line)

    def test_no_data_uses_a_plain_day(self):
        _line, left = food.budget(at(12))
        self.assertEqual(left, food.DEFAULT_TARGET - food.DEFAULT_DEFICIT)


class PostTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.jar = Path(self.tmp.name) / "cookies.txt"
        patcher = mock.patch.dict("os.environ", {"DIABLO_UBEREATS_COOKIES": str(self.jar)})
        patcher.start()
        self.addCleanup(patcher.stop)
        food._blocked.clear()
        self.addCleanup(food._blocked.clear)

    def test_session_cookies_skip_other_sites_expired_ones_and_the_location(self):
        later = int(time.time()) + 3600
        self.jar.write_text("\n".join([
            "# Netscape HTTP Cookie File",
            f".ubereats.com\tTRUE\t/\tTRUE\t{later}\tsid\texample-session",
            f"#HttpOnly_.ubereats.com\tTRUE\t/\tTRUE\t{later}\tjwt-session\texample-jwt",
            f".ubereats.com\tTRUE\t/\tTRUE\t1000\told\tgone",
            f".ubereats.com\tTRUE\t/\tTRUE\t{later}\tuev2.loc\tstale-place",
            f".example.com\tTRUE\t/\tTRUE\t{later}\tother\tnope",
        ]))
        self.assertEqual(food.session_cookies(), ["sid=example-session", "jwt-session=example-jwt"])
        cookie = food._cookie(55.5, 12.25)
        self.assertTrue(cookie.startswith("sid=example-session; jwt-session=example-jwt; uev2.loc="))
        self.assertNotIn("stale-place", cookie)

    def test_the_request_looks_like_a_browser_with_the_location_cookie(self):
        seen = {}

        def fake_open(request, timeout):
            seen["request"] = request
            return io.BytesIO(json.dumps({"status": "success", "data": {"feedItems": []}}).encode())

        with mock.patch("urllib.request.urlopen", fake_open):
            self.assertEqual(food.post("getSearchFeedV1", {}, 55.5, 12.25), {"feedItems": []})
        headers = {k.lower(): v for k, v in seen["request"].header_items()}
        self.assertEqual(headers["x-csrf-token"], "x")
        self.assertIn("Mozilla", headers["user-agent"])
        self.assertIn("55.5", headers["cookie"])
        self.assertTrue(headers["cookie"].startswith("uev2.loc="))
        self.assertEqual(food.blocked_for(), 0)

    def test_a_challenge_page_with_status_200_backs_off(self):
        with mock.patch("urllib.request.urlopen", lambda request, timeout: io.BytesIO(b"<html>captcha</html>")):
            with self.assertRaises(food.Blocked):
                food.post("getStoreV1", {}, 55.5, 12.25)
        self.assertTrue(food.blocked_for() > 0)

    def test_captchas_in_a_row_double_the_wait_up_to_the_cap(self):
        waits = []
        for strike in range(5):
            with self.assertRaises(food.Blocked) as caught:
                food.block(now=1000.0)
            waits.append(food.blocked_for(now=1000.0))
            self.assertIn(f"{waits[-1] // 60} min", str(caught.exception))
        self.assertEqual(waits, [120, 240, 480, 600, 600])

    def test_the_wait_shown_while_blocked_is_what_is_left(self):
        with self.assertRaises(food.Blocked):
            food.block(now=1000.0)
        with mock.patch("urllib.request.urlopen") as opened, mock.patch.object(food.time, "time", return_value=1090.0):
            with self.assertRaises(food.Blocked) as caught:
                food.post("getStoreV1", {}, 55.5, 12.25)
        opened.assert_not_called()
        self.assertIn("trying again in 30 s", str(caught.exception))

    def test_strikes_lapse_after_a_quiet_stretch(self):
        for _ in range(3):
            with self.assertRaises(food.Blocked):
                food.block(now=1000.0)
        self.assertEqual(food.blocked_for(now=1000.0), 480)
        with self.assertRaises(food.Blocked):
            food.block(now=1000.0 + 480 + food.BLOCK_MAX_S + 1)
        self.assertEqual(food._blocked["strikes"], 1)
        self.assertEqual(food.blocked_for(now=1000.0 + 480 + food.BLOCK_MAX_S + 1), 120)

    def test_a_captcha_while_a_lookup_runs_is_not_undone_by_it(self):
        started = time.time()
        with self.assertRaises(food.Blocked):
            food.block(now=started + 1)
        food.settle(started)
        self.assertEqual(food._blocked["strikes"], 1)
        food.settle(started + 2)
        self.assertEqual(food._blocked, {})

    def test_new_cookies_copied_in_lift_the_block_at_once(self):
        self.jar.write_text("old login\n")
        os.utime(self.jar, (time.time() - 60, time.time() - 60))
        with self.assertRaises(food.Blocked):
            food.block(now=time.time() - 10)
        with self.assertRaises(food.Blocked):
            food.block(now=time.time() - 10)
        self.assertTrue(food.blocked_for() > 120)
        self.jar.write_text("fresh login\n")
        self.assertEqual(food.blocked_for(), 0)
        with self.assertRaises(food.Blocked):
            food.block()
        self.assertTrue(115 <= food.blocked_for() <= 120)

    def test_no_cookie_file_keeps_the_block(self):
        with self.assertRaises(food.Blocked):
            food.block()
        self.assertFalse(self.jar.exists())
        self.assertTrue(food.blocked_for() > 0)

    def test_a_cut_off_answer_is_a_food_error(self):
        def cut(request, timeout):
            raise http.client.IncompleteRead(b"{")

        with mock.patch("urllib.request.urlopen", cut):
            with self.assertRaises(food.FoodError):
                food.post("getStoreV1", {}, 55.5, 12.25)

    def test_a_server_error_is_a_food_error_without_backing_off(self):
        def refuse(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 500, "Oops", {}, io.BytesIO(b""))

        with mock.patch("urllib.request.urlopen", refuse):
            with self.assertRaises(food.FoodError) as caught:
                food.post("getSearchFeedV1", {}, 55.5, 12.25)
        self.assertNotIsInstance(caught.exception, food.Blocked)
        self.assertEqual(food.blocked_for(), 0)


class WiringTest(unittest.TestCase):
    def test_the_tool_is_a_house_tool_safe_while_locked(self):
        self.assertEqual(tools.part_of("food_delivery_options"), "food")
        self.assertTrue(lockguard.allowed("food_delivery_options"))
        self.assertIn("food_delivery_options", tools.names("session"))


if __name__ == "__main__":
    unittest.main()

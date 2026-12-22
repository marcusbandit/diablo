import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, devices, lockguard, server, settings, tools, usage, usagesetup
from hub.parts.spendwatch import spendwatch
from hub.modules import usage as usage_module

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
FISH_KEY = "fish-secret-key-value"
ADMIN_KEY = "cartesia-admin-secret-value"
ROUTER_KEY = "router-secret-key-value"
MANAGER_KEY = "router-manager-secret-value"
WALLET = "/wallet/self/api-credit"


def answer(status, body=None):
    return httpx.Response(status, json=body if body is not None else {}, request=httpx.Request("GET", "https://example.com"))


def wallet(credit, topped=40.0):
    return answer(200, {"credit": str(credit), "cumulative_top_up": str(topped), "balance_status": "ok"})


def scope_refused():
    return answer(403, {"code": "api_key_scope_forbidden", "required_scope": "billing:read",
                        "message": "This API key is missing required scope: billing:read."})


OWN = {"spend_limit_usd": "20", "spend_current_usd": "4.5", "spend_limit_reset": "monthly"}


class SetupCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        usage._cache.clear()
        self.routes = {}
        patch = mock.patch("httpx.get", side_effect=self.get)
        patch.start()
        self.addCleanup(patch.stop)

    def get(self, url, headers=None, **kwargs):
        for part, found in self.routes.items():
            if url.endswith(part):
                found = found(headers) if callable(found) else found
                if isinstance(found, Exception):
                    raise found
                return found
        raise httpx.ConnectError("no route", request=httpx.Request("GET", url))

    def service(self, sid, **kwargs):
        kwargs.setdefault("days", 7)
        report = usage.report(wait=True, **kwargs)
        found = next(s for s in report["services"] if s["id"] == sid)
        for secret in (FISH_KEY, ADMIN_KEY, ROUTER_KEY, MANAGER_KEY):
            self.assertNotIn(secret, json.dumps(report))
        return found

    def code(self, sid):
        problem = self.service(sid)["shown"]["setup"]
        return problem and problem["code"]

    def age(self, name):
        usage._cache[name]["at"] -= usage.PROVIDER_TTL + 1

    def settle(self, name):
        self.age(name)
        usage.provider(name)
        worker = usage._running.get(name)
        if worker:
            worker.join(5)


class TestFish(SetupCase):
    def setUp(self):
        super().setUp()
        settings.set_setting("fish.api_key", FISH_KEY)
        settings.set_setting("usage.fish.credit_start", "30")
        self.routes = {WALLET: scope_refused(), "/apikey/self": answer(200, OWN)}

    def assert_no_figure(self, fish):
        shown = fish["shown"]
        self.assertEqual((shown["limits"], shown["balance"], shown["figure"]), ([], None, None))
        self.assertEqual((fish["limits"], fish["balance"]), ([], None))

    def test_a_key_without_the_permission_says_how_to_add_it_and_shows_no_figure(self):
        fish = self.service("fish")
        problem = fish["shown"]["setup"]
        self.assertEqual(problem["code"], "no_permission")
        self.assertIn("billing permission", problem["message"])
        self.assertTrue(any("billing:read" in step for step in problem["steps"]))
        self.assertEqual(problem["link"]["url"], "https://fish.audio/app/api-keys/")
        self.assertFalse(fish["shown"]["active"])
        self.assert_no_figure(fish)

    def test_no_key_and_a_refused_key_are_told_apart(self):
        settings.set_setting("fish.api_key", "")
        fish = self.service("fish")
        self.assertEqual(fish["shown"]["setup"]["code"], "no_key")
        self.assert_no_figure(fish)
        settings.set_setting("fish.api_key", FISH_KEY)
        self.routes = {WALLET: answer(401), "/apikey/self": answer(401)}
        usage.recheck("fish")
        fish = self.service("fish")
        self.assertEqual(fish["shown"]["setup"]["code"], "key_refused")
        self.assert_no_figure(fish)

    def test_a_wallet_refused_for_another_reason_is_not_blamed_on_the_permission(self):
        self.routes = {WALLET: answer(403, {"code": "forbidden"}), "/apikey/self": answer(200, OWN)}
        fish = self.service("fish")
        self.assertEqual(fish["shown"]["setup"]["code"], "key_refused")
        self.assert_no_figure(fish)

    def test_an_outage_before_any_read_never_blames_the_permission(self):
        for failure in (httpx.ReadTimeout("slow"), answer(503)):
            usage._cache.clear()
            self.routes = {WALLET: failure}
            fish = self.service("fish")
            self.assertEqual(fish["shown"]["setup"]["code"], "unreachable")
            self.assertNotIn("billing", json.dumps(fish["shown"]["setup"]))
            self.assert_no_figure(fish)

    def test_an_outage_keeps_the_last_live_figure_with_its_age_also_after_a_restart(self):
        self.routes = {WALLET: wallet(16.25)}
        read = self.service("fish")["checked"]
        self.routes = {WALLET: httpx.ReadTimeout("slow")}
        for restarted in (False, True):
            if restarted:
                usage._cache.clear()
            else:
                self.settle("fish")
            fish = self.service("fish")
            self.assertEqual(fish["shown"]["setup"]["code"], "unreachable")
            self.assertEqual(fish["shown"]["limits"][0]["amount"], 16.25)
            self.assertTrue(fish["shown"]["figure"]["live"])
            self.assertEqual(fish["checked"], read)

    def test_the_wallet_takes_over_by_itself_once_the_permission_is_there(self):
        self.assertEqual(self.code("fish"), "no_permission")
        self.routes = {WALLET: wallet(16.25)}
        self.settle("fish")
        fish = self.service("fish")
        self.assertIsNone(fish["shown"]["setup"])
        self.assertEqual(fish["shown"]["limits"][0]["amount"], 16.25)
        self.assertEqual((fish["shown"]["figure"]["live"], fish["shown"]["figure"]["editable"]), (True, False))
        self.assertEqual(fish["watch"], [])

    def test_the_spend_watch_still_warns_from_the_hidden_estimate(self):
        usage.record("fish", "s3-pro", "bytes", 10, cost=28.0)
        found = spendwatch.check([self.service("fish")], time.time(), set())
        self.assertIn("93%", found[0]["line"])

    def test_the_estimate_never_makes_the_card_say_out(self):
        usage.record("fish", "s3-pro", "bytes", 10, cost=31.0)
        self.assertEqual(self.service("fish")["status"], "ok")
        usage.mark_out("fish", "desk")
        self.assertEqual(self.service("fish")["status"], "out")

    def test_it_cannot_be_set_by_hand(self):
        with self.assertRaises(KeyError):
            usage.set_left("fish", 10)


class TestCartesia(SetupCase):
    def setUp(self):
        super().setUp()
        settings.set_setting("tts_provider", "cartesia")
        settings.set_setting("tts_api_key", "tts")
        settings.set_setting("usage.cartesia.monthly_credits", "100000")

    def left(self):
        return self.service("cartesia")["shown"]["figure"]["left"]

    def admin(self, used):
        settings.set_setting("usage.cartesia.admin_key", ADMIN_KEY)
        self.routes = {"/usage/credits": answer(200, {"data": [{"credits": used}]})}

    def test_the_estimate_goes_on_from_the_value_set_and_clearing_takes_it_back(self):
        usage.record_speech("sonic-latest", "x" * 1000)
        self.assertEqual(self.left(), 99000)
        time.sleep(0.01)
        usage.set_left("cartesia", 40000)
        figure = self.service("cartesia")["shown"]["figure"]
        self.assertEqual((figure["left"], figure["set"], figure["live"], figure["editable"]), (40000, True, False, True))
        self.assertAlmostEqual(figure["since"], time.time(), delta=5)
        usage.record_speech("sonic-latest", "x" * 500)
        self.assertEqual(self.left(), 39500)
        self.assertEqual(self.service("cartesia")["shown"]["limits"][0]["amount"], 39500)
        usage.clear_left("cartesia")
        figure = self.service("cartesia")["shown"]["figure"]
        self.assertEqual((figure["left"], figure["set"], figure["since"]), (98500, False, None))

    def test_without_a_plan_size_what_was_set_is_the_balance(self):
        settings.set_setting("usage.cartesia.monthly_credits", "")
        self.assertIsNone(self.left())
        usage.set_left("cartesia", 1234)
        shown = self.service("cartesia")["shown"]
        self.assertEqual(shown["balance"], {"amount": 1234, "unit": "characters"})
        words = usage.headline(self.service("cartesia"))[1]
        self.assertNotIn("$", words)
        self.assertIn("left", words)

    def test_a_value_from_the_last_period_no_longer_counts(self):
        settings.set_setting("usage.left.cartesia", json.dumps({"value": 5, "at": time.time() - 90 * 86400}))
        self.assertEqual(self.left(), 100000)

    def test_only_a_number_zero_or_more_is_kept(self):
        for bad in (-1, float("nan"), float("inf"), "40", True, None, usage.MOST_LEFT + 1):
            with self.assertRaises(ValueError, msg=repr(bad)):
                usage.set_left("cartesia", bad)
        self.assertEqual(settings.get("usage.left.cartesia"), "")
        usage.set_left("cartesia", 0)
        self.assertEqual(self.left(), 0)
        self.assertEqual(self.service("cartesia")["status"], "out")

    def test_setting_what_is_left_lifts_the_out_of_credits_mark(self):
        usage.mark_out("cartesia", "desk")
        usage.set_left("cartesia", 500)
        self.assertIsNone(usage.out_state("cartesia"))

    def test_the_providers_own_figure_wins_and_cannot_be_set(self):
        usage.set_left("cartesia", 40000)
        self.admin(25000)
        self.settle("cartesia")
        figure = self.service("cartesia")["shown"]["figure"]
        self.assertEqual((figure["left"], figure["live"], figure["editable"]), (75000, True, False))
        self.assertIsNone(self.code("cartesia"))
        with self.assertRaises(usage.Live):
            usage.set_left("cartesia", 1)

    def test_each_cause_is_told_apart(self):
        problem = self.service("cartesia")["shown"]["setup"]
        self.assertEqual(problem["code"], "no_permission")
        self.assertEqual(problem["link"]["url"], "https://play.cartesia.ai/keys/admin")
        settings.set_setting("usage.cartesia.admin_key", ADMIN_KEY)
        for response, code in ((answer(401), "key_refused"), (answer(403), "no_permission"),
                               (answer(502), "unreachable"), (httpx.ReadTimeout("slow"), "unreachable")):
            self.routes = {"/usage/credits": response}
            usage.recheck("cartesia")
            self.assertEqual(self.code("cartesia"), code)
        settings.set_setting("usage.cartesia.admin_key", "")
        settings.set_setting("tts_api_key", "")
        usage.recheck("cartesia")
        self.assertEqual(self.code("cartesia"), "no_key")


class TestOtherServices(SetupCase):
    CREDITS = answer(200, {"data": {"total_credits": 50, "total_usage": 10}})

    def openrouter(self, credits):
        settings.set_setting("provider.openrouter.api_key", ROUTER_KEY)
        self.routes = {"/key": answer(200, {"data": {"usage_daily": 1}}), "/credits": credits}

    def test_openrouter_credit_takes_a_management_key(self):
        def credits(headers):
            return self.CREDITS if headers["Authorization"].endswith(MANAGER_KEY) else answer(403)

        self.openrouter(credits)
        router = self.service("openrouter")
        self.assertEqual(router["shown"]["setup"]["code"], "no_permission")
        self.assertIn("usage.openrouter.management_key", json.dumps(router["shown"]["setup"]["steps"]))
        settings.set_setting("usage.openrouter.management_key", MANAGER_KEY)
        usage.recheck("openrouter")
        router = self.service("openrouter")
        self.assertIsNone(router["shown"]["setup"])
        self.assertEqual(router["balance"]["value"], 40)

    def test_openrouter_keeps_its_credit_through_an_outage(self):
        self.openrouter(self.CREDITS)
        self.service("openrouter")
        self.openrouter(answer(500))
        self.settle("openrouter")
        router = self.service("openrouter")
        self.assertEqual((router["shown"]["setup"]["code"], router["balance"]["value"]), ("unreachable", 40))

    def test_a_failing_credits_read_keeps_the_spend_and_dates_the_old_credit(self):
        self.openrouter(self.CREDITS)
        read = self.service("openrouter")["checked"]
        time.sleep(0.01)
        self.openrouter(httpx.ReadTimeout("slow"))
        self.settle("openrouter")
        router = self.service("openrouter")
        self.assertEqual((router["provider"]["today"], router["balance"]["value"]), (1, 40))
        self.assertAlmostEqual(router["checked"], read, delta=0.005)

    def test_a_refused_management_key_is_not_blamed_on_the_ordinary_key(self):
        self.openrouter(answer(401))
        settings.set_setting("usage.openrouter.management_key", MANAGER_KEY)
        problem = self.service("openrouter")["shown"]["setup"]
        self.assertEqual(problem["code"], "key_refused")
        self.assertIn("management key", problem["message"])
        self.assertNotIn("provider.openrouter.api_key", json.dumps(problem))

    def test_no_step_says_to_overwrite_a_key_another_provider_uses(self):
        for key, value in (("tts_provider", "openai"), ("tts_api_key", "k"), ("llm_api_key", "k"),
                           ("llm_base_url", "https://example.com/v1"), ("transcription_api_key", "k"),
                           ("transcription_base_url", "https://example.com/v1")):
            settings.set_setting(key, value)
        for sid in ("cartesia", "fireworks", "groq"):
            self.assertIsNone(self.code(sid), sid)

    def test_figures_of_a_month_that_has_ended_are_not_shown_as_this_months(self):
        read = time.time() - 40 * 86400
        bill = {"today": {"cost": 1, "tokens": 1}, "month": {"cost": 9, "tokens": 9, "models": {}}, "spend_cap": 10}
        self.assertIsNone(usage._current("fireworks", bill, read))
        kept = usage._current("openrouter", {"today": 1, "month": 9, "credits": 50, "limit": 5,
                                             "limit_reset": "monthly"}, read)
        self.assertEqual((kept["today"], kept["month"], kept["limit"], kept["credits"]), (None, None, None, 50))

    def test_a_slow_read_started_before_check_again_does_not_undo_it(self):
        settings.set_setting("provider.openrouter.api_key", ROUTER_KEY)
        release, slow = threading.Event(), threading.Event()

        def first(headers):
            slow.set()
            release.wait(5)
            return answer(401)

        self.routes = {"/key": first}
        usage.provider("openrouter")
        old = usage._running["openrouter"]
        self.assertTrue(slow.wait(5))
        self.openrouter(self.CREDITS)
        usage.recheck("openrouter")
        release.set()
        old.join(5)
        self.assertIsNone(self.code("openrouter"))

    def test_services_with_no_key_say_so(self):
        for sid in ("openrouter", "fireworks", "groq", "cartesia", "fish"):
            self.assertEqual(self.code(sid), "no_key", sid)
        self.assertIsNone(self.code("claude"))

    def test_fireworks_tells_a_refused_key_from_a_key_that_may_not_read_the_bill(self):
        settings.set_setting("llm_api_key", "k")
        for status, code in ((401, "key_refused"), (403, "no_permission"), (400, "unreachable")):
            self.routes = {"/accounts": answer(status)}
            usage.recheck("fireworks")
            self.assertEqual(self.code("fireworks"), code)

    def test_every_problem_has_words_and_a_page(self):
        for service, code in usagesetup.WORDS:
            problem = usagesetup.problem(service, code)
            self.assertTrue(problem["message"] and problem["steps"] and problem["link"]["url"].startswith("https://"))


class TestApi(SetupCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(devices, "authorized", side_effect=lambda token: {"master": True} if token == TOKEN else None)
        patch.start()
        self.addCleanup(patch.stop)
        self.client = TestClient(server.app)
        settings.set_setting("tts_provider", "cartesia")
        settings.set_setting("tts_api_key", "tts")

    def put(self, service="cartesia", body='{"value": 900}', headers=HEADERS):
        return self.client.put(f"/v1/usage/left/{service}", content=body,
                               headers={**headers, "Content-Type": "application/json"})

    def test_writing_needs_the_token(self):
        for headers in ({}, {"X-Diablo-Token": "wrong"}):
            self.assertEqual(self.put(headers=headers).status_code, 403)
            self.assertEqual(self.client.delete("/v1/usage/left/cartesia", headers=headers).status_code, 403)
            self.assertEqual(self.client.post("/v1/usage/check/fish", headers=headers).status_code, 403)
        self.assertEqual(settings.get("usage.left.cartesia"), "")

    def test_set_read_and_clear(self):
        set_ = self.put()
        self.assertEqual((set_.status_code, set_.json()["figure"]["left"]), (200, 900))
        report = self.client.get("/v1/usage?days=7", headers=HEADERS).json()
        cartesia = next(s for s in report["services"] if s["id"] == "cartesia")
        self.assertEqual(cartesia["balance"]["value"], 900)
        cleared = self.client.delete("/v1/usage/left/cartesia", headers=HEADERS)
        self.assertEqual((cleared.status_code, cleared.json()["figure"]["left"]), (200, None))

    def test_bad_input_and_figures_that_are_not_his_to_set(self):
        for body in ('{"value": -1}', '{"value": "5"}', '{"value": true}', '{"value": NaN}', '{"value": 1e999}', "{}", "[]"):
            self.assertIn(self.put(body=body).status_code, (400, 422), body)
        self.assertEqual(settings.get("usage.left.cartesia"), "")
        self.assertEqual(self.put("fish").status_code, 404)
        self.assertEqual(self.put("nothing").status_code, 404)
        self.assertEqual(self.client.post("/v1/usage/check/nothing", headers=HEADERS).status_code, 404)

    def test_check_again_reads_at_once(self):
        settings.set_setting("fish.api_key", FISH_KEY)
        self.routes = {WALLET: scope_refused(), "/apikey/self": answer(200, OWN)}
        self.assertEqual(self.code("fish"), "no_permission")
        self.routes = {WALLET: wallet(16.25)}
        self.assertEqual(self.client.post("/v1/usage/check/fish", headers=HEADERS).status_code, 200)
        self.assertIsNone(self.code("fish"))


class TestVoice(SetupCase):
    def test_he_sets_and_clears_cartesia_by_voice_and_never_fish(self):
        settings.set_setting("tts_provider", "cartesia")
        settings.set_setting("tts_api_key", "tts")
        said = usage_module.call("usage_set_left", {"service": "cartesia", "left": 40000})
        self.assertIn("40k characters left, estimated since", said)
        self.assertIn("Cleared", usage_module.call("usage_set_left", {"service": "cartesia", "clear": True}))
        self.assertIn("Not set", usage_module.call("usage_set_left", {"service": "cartesia", "left": -2}))
        self.assertIn("read from Fish", usage_module.call("usage_set_left", {"service": "fish", "left": 12.5}))
        self.assertEqual(tools.refreshes("usage_set_left"), "usage")

    def test_it_is_refused_while_the_desktop_is_locked(self):
        self.assertFalse(lockguard.allowed("mcp__diablo__usage_set_left", {"service": "cartesia", "left": 1}))
        self.assertFalse(lockguard.allowed("usage_set_left", {"service": "cartesia", "left": 1}))


if __name__ == "__main__":
    unittest.main()

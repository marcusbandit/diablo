import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db, usage, usageview

NOW = datetime.datetime(2026, 12, 16, 17, 30).timestamp()
MIDNIGHT = datetime.datetime(2026, 12, 16).timestamp()
DAY = 86400
OLD_FIELDS = {"id", "name", "does", "source", "source_note", "status", "session", "today", "month", "window", "cost_kind",
              "plan_month", "provider", "balance", "limits", "out", "history", "history_unit", "hours", "models", "checked",
              "error", "unit"}


def openrouter(**found):
    return {"today": None, "week": None, "month": None, "total": None, "limit": None, "limit_remaining": None,
            "limit_reset": None, "free_tier": False, "free_requests": None, "credits": None, "credits_used": None, **found}


class ViewCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        usage._cache.clear()
        for patch in (mock.patch.object(usage, "provider", lambda name, wait=False: usage._cache.get(name)),
                      mock.patch.object(usage.fishaudio, "key", lambda *args, **kwargs: "")):
            patch.start()
            self.addCleanup(patch.stop)
        db.set_setting("provider.openrouter.api_key", "k")

    def call(self, service, at, cost=None, model="m", tokens=(0, 0), ok=True, units=1, unit="calls"):
        db.add_usage(at, service, model, unit, units, tokens[0], tokens[1], cost, "hub", ok)

    def told(self, name, error="", **data):
        usage._cache[name] = {"at": NOW, "read": NOW - 60 if data else None, "error": error, "data": data or None}

    def read(self, days):
        report = usage.report(now=NOW, days=days)
        return report, {service["id"]: service["shown"] for service in report["services"]}


class TestCost(ViewCase):
    def test_a_flat_plan_is_its_price_and_never_its_api_value(self):
        db.set_setting("usage.claude.plan_month", "90")
        self.call("claude", NOW - 60, 41.5, tokens=(1000, 200))
        self.call("fish", NOW - 60, 0.25)
        for days in (1, 7, 30, 90):
            report, shown = self.read(days)
            self.assertEqual((shown["claude"]["cost"], shown["claude"]["cost_state"], shown["claude"]["plan_month"]), (None, "plan", 90))
            self.assertFalse(shown["claude"]["counts"])
            self.assertEqual((report["total"]["cost"], report["total"]["cost_state"], report["total"]["plan_month"]), (0.25, "exact", 90))
            self.assertEqual((report["total"]["tokens"], report["total"]["calls"]), (1200, 2))
            self.assertNotIn("claude", report["chart"]["points"][-1]["cost"])
            self.assertEqual(report["chart"]["points"][-1]["tokens"], {"claude": 1200})
            self.assertEqual([m["cost"] for m in shown["claude"]["models"]], [None])
            self.assertNotIn("41.5", json.dumps([report["total"], report["chart"], shown]))

    def test_a_plan_without_a_price_says_so(self):
        self.call("claude", NOW - 60, 3.0)
        report, shown = self.read(7)
        self.assertEqual((shown["claude"]["plan_month"], report["total"]["plan_month"], report["total"]["plan_unknown"]), (None, None, True))

    def test_a_call_nobody_priced_is_unknown_not_free(self):
        self.call("openrouter", NOW - 60)
        report, shown = self.read(7)
        self.assertEqual((shown["openrouter"]["cost"], shown["openrouter"]["cost_state"]), (None, "unknown"))
        self.assertEqual((report["total"]["cost"], report["total"]["cost_state"]), (None, "unknown"))
        self.assertEqual(report["chart"]["points"][-1]["unpriced"], ["openrouter"])
        self.call("fish", NOW - 60, 0.5)
        report, _ = self.read(7)
        self.assertEqual((report["total"]["cost"], report["total"]["cost_state"]), (0.5, "at least"))

    def test_a_failed_call_costs_nothing(self):
        self.call("openrouter", NOW - 60, ok=False)
        report, shown = self.read(7)
        self.assertEqual((shown["openrouter"]["cost"], shown["openrouter"]["cost_state"], report["total"]["cost_state"]), (0, "exact", "exact"))

    def test_the_providers_figure_is_a_floor_only_inside_the_span(self):
        self.call("openrouter", NOW - 3600, 0.1)
        self.call("openrouter", NOW - 3600)
        self.told("openrouter", **openrouter(today=0.3, week=2.0, month=9.0))
        self.assertEqual((self.read(7)[1]["openrouter"]["cost"], self.read(7)[1]["openrouter"]["cost_state"]), (2.0, "at least"))
        self.assertEqual(self.read(30)[1]["openrouter"]["cost"], 9.0)
        self.assertEqual(self.read(1)[1]["openrouter"]["cost"], 0.3)

    def test_a_figure_read_before_today_says_nothing_about_today(self):
        self.call("openrouter", NOW - 3600)
        self.told("openrouter", **openrouter(today=4.0))
        usage._cache["openrouter"]["read"] = NOW - 2 * DAY
        self.assertEqual(self.read(1)[1]["openrouter"]["cost_state"], "unknown")

    def test_the_bill_for_the_same_span_settles_it(self):
        db.set_setting("llm_api_key", "k")
        db.set_setting("llm_base_url", "https://api.fireworks.ai/inference/v1")
        self.call("fireworks", NOW - 60, tokens=(100, 20))
        bill = {"today": {"cost": 0.4, "tokens": 120}, "month": {"cost": 6.0, "tokens": 900, "models": {}}, "spend_cap": None, "spend_used": None}
        self.told("fireworks", **bill)
        self.assertEqual((self.read(1)[1]["fireworks"]["cost"], self.read(1)[1]["fireworks"]["cost_state"]), (0.4, "exact"))
        self.assertEqual((self.read(7)[1]["fireworks"]["cost"], self.read(7)[1]["fireworks"]["cost_state"]), (0.4, "at least"))

    def test_a_bill_that_has_not_caught_up_does_not_settle_it(self):
        db.set_setting("llm_api_key", "k")
        db.set_setting("llm_base_url", "https://api.fireworks.ai/inference/v1")
        self.call("fireworks", NOW - 120, tokens=(100, 20))
        bill = {"today": {"cost": 0.0, "tokens": 0}, "month": {"cost": 6.0, "tokens": 900, "models": {}}, "spend_cap": None, "spend_used": None}
        self.told("fireworks", **bill)
        self.assertEqual((self.read(1)[1]["fireworks"]["cost"], self.read(1)[1]["fireworks"]["cost_state"]), (None, "unknown"))
        self.told("fireworks", **{**bill, "today": {"cost": 0.4, "tokens": 120}})
        self.assertEqual(self.read(1)[1]["fireworks"]["cost_state"], "exact")
        self.call("fireworks", NOW - 10, tokens=(100, 20))
        self.assertEqual((self.read(1)[1]["fireworks"]["cost"], self.read(1)[1]["fireworks"]["cost_state"]), (0.4, "at least"))

    def test_a_priced_call_never_hides_what_the_provider_counted(self):
        self.told("openrouter", **openrouter(today=0, week=2.0, month=9.0))
        self.assertEqual((self.read(7)[1]["openrouter"]["cost"], self.read(7)[1]["openrouter"]["cost_state"]), (2.0, "at least"))
        self.call("openrouter", NOW - 3600, 0.01)
        self.assertEqual((self.read(7)[1]["openrouter"]["cost"], self.read(7)[1]["openrouter"]["cost_state"]), (2.0, "at least"))

    def test_the_hubs_own_sum_stands_when_the_provider_agrees_to_the_cent(self):
        self.call("openrouter", NOW - 3600, 2.001)
        self.told("openrouter", **openrouter(today=2.003, week=2.003, month=2.003))
        self.assertEqual((self.read(7)[1]["openrouter"]["cost"], self.read(7)[1]["openrouter"]["cost_state"]), (2.001, "exact"))

    def test_a_quiet_day_is_zero_although_the_week_was_not(self):
        with mock.patch.object(usageview, "_provider_periods", lambda service: [
                (0.0, MIDNIGHT + 3600), (2.0, MIDNIGHT - 2 * DAY), (9.0, MIDNIGHT - 15 * DAY)] if service["id"] == "openrouter" else []):
            self.told("openrouter", **openrouter(today=0, week=2.0, month=9.0))
            report, shown = self.read(1)
        self.assertEqual((shown["openrouter"]["cost"], shown["openrouter"]["cost_state"], report["total"]["cost_state"]), (0, "exact", "exact"))

    def test_a_total_with_nothing_but_zero_and_unknown_is_unknown(self):
        self.call("fish", NOW - 60, 0.0)
        self.call("openrouter", NOW - 60)
        report, _ = self.read(1)
        self.assertEqual((report["total"]["cost"], report["total"]["cost_state"]), (None, "unknown"))

    def test_plan_credits_are_not_money(self):
        db.set_setting("tts_provider", "cartesia")
        db.set_setting("tts_api_key", "k")
        self.call("cartesia", NOW - 60, units=400, unit="characters")
        report, shown = self.read(7)
        self.assertEqual((shown["cartesia"]["cost"], shown["cartesia"]["cost_state"], shown["cartesia"]["counts"]), (None, "credits", False))
        self.assertEqual((report["total"]["cost"], report["total"]["cost_state"]), (0, "exact"))
        self.assertEqual(report["chart"]["points"][-1]["unpriced"], [])


class TestActive(ViewCase):
    def test_what_is_not_set_up_or_not_used_stays_away(self):
        _, shown = self.read(7)
        self.assertEqual([sid for sid, view in shown.items() if view["active"]], [])

    def test_a_service_switched_off_keeps_what_it_cost(self):
        self.call("fireworks", NOW - DAY, 5.0)
        report, shown = self.read(7)
        fireworks = next(s for s in report["services"] if s["id"] == "fireworks")
        self.assertEqual((fireworks["status"], shown["fireworks"]["active"], report["total"]["cost"]), ("off", True, 5.0))
        self.assertFalse(self.read(1)[1]["fireworks"]["active"])

    def test_a_provider_that_did_not_answer_is_still_there(self):
        self.told("openrouter", error="answered 500")
        report, shown = self.read(7)
        router = next(s for s in report["services"] if s["id"] == "openrouter")
        self.assertEqual((shown["openrouter"]["active"], shown["openrouter"]["cost_state"], router["error"]), (True, "unknown", "answered 500"))
        self.assertEqual(report["total"]["cost_state"], "unknown")


class TestLimits(ViewCase):
    def test_a_limit_is_what_is_left_of_it(self):
        db.set_setting("limits.claude", json.dumps({"at": NOW, "windows": {
            "seven_day": {"utilization": 0.4, "resetsAt": NOW + 2 * DAY, "status": "allowed"}}}))
        self.told("openrouter", **openrouter(credits=20, credits_used=5, free_requests={"used": 0, "limit": 50}))
        _, shown = self.read(7)
        week = shown["claude"]["limits"][0]
        self.assertEqual((week["label"], week["left"], week["amount"], week["resets_at"]), ("This week", 0.6, None, NOW + 2 * DAY))
        self.assertAlmostEqual(week["even"], 2 / 7, places=3)
        credit = shown["openrouter"]["limits"]
        self.assertEqual([(l["label"], l["left"], l["amount"], l["even"]) for l in credit], [("Credits", 0.75, 15.0, None)])
        self.assertIsNone(shown["openrouter"]["balance"])
        self.assertEqual((week["state"], credit[0]["state"]), ("ok", "ok"))

    def test_a_limit_nearly_gone_says_so_unless_it_tops_itself_up(self):
        self.told("openrouter", **openrouter(credits=20, credits_used=17))
        self.assertEqual(self.read(7)[1]["openrouter"]["limits"][0]["state"], "near")
        db.set_setting("usage.openrouter.topup_at", "2")
        db.set_setting("usage.openrouter.topup_adds", "20")
        self.assertEqual(self.read(7)[1]["openrouter"]["limits"][0]["state"], "ok")

    def test_credit_without_a_limit_is_a_balance(self):
        self.told("openrouter", **openrouter(credits=0, credits_used=-3))
        self.assertEqual(self.read(7)[1]["openrouter"]["balance"], {"amount": 3, "unit": "usd"})

    def test_a_refused_service_has_nothing_left_whatever_we_counted(self):
        for key, value in (("tts_provider", "cartesia"), ("tts_api_key", "k"), ("usage.cartesia.monthly_credits", "1000")):
            db.set_setting(key, value)
        db.set_setting("usage.out.cartesia", json.dumps({"at": NOW - 600, "origin": "desk"}))
        _, shown = self.read(7)
        self.assertTrue(shown["cartesia"]["active"])
        self.assertEqual([(l["left"], l["amount"], l["state"]) for l in shown["cartesia"]["limits"]], [(0, 0, "out")])


class TestChart(ViewCase):
    def test_each_hour_of_today_on_its_own(self):
        self.call("fish", MIDNIGHT + 9.2 * 3600, 0.1)
        self.call("fish", MIDNIGHT + 9.9 * 3600, 0.2)
        self.call("fish", MIDNIGHT + 17.1 * 3600, 0.01)
        self.call("fish", MIDNIGHT - 60, 5.0)
        report, _ = self.read(1)
        chart = report["chart"]
        self.assertEqual((chart["step"], len(chart["points"]), chart["start"], chart["end"]), ("hour", 18, MIDNIGHT, MIDNIGHT + DAY))
        self.assertEqual((chart["points"][9]["at"], chart["points"][9]["cost"]), (MIDNIGHT + 9 * 3600, {"fish": 0.3}))
        self.assertEqual((chart["points"][10]["cost"], chart["points"][17]["cost"]), ({}, {"fish": 0.01}))
        self.assertEqual(report["total"]["cost"], 0.31)

    def test_each_day_on_its_own(self):
        for days_ago, cost in ((0, 0.5), (1, 5.0), (6, 0.01), (7, 99.0)):
            self.call("fish", MIDNIGHT - days_ago * DAY + 3600, cost)
        report, _ = self.read(7)
        points = report["chart"]["points"]
        self.assertEqual((report["chart"]["step"], len(points)), ("day", 7))
        self.assertEqual([point["cost"].get("fish") for point in points], [0.01, None, None, None, None, 5.0, 0.5])
        self.assertEqual(points[-1]["at"], MIDNIGHT)
        self.assertEqual(report["total"]["cost"], 5.51)
        self.assertEqual([len(self.read(days)[0]["chart"]["points"]) for days in (30, 90)], [30, 90])

    def test_what_no_day_explains_is_named(self):
        self.call("openrouter", NOW - 60, 0.5)
        self.call("openrouter", NOW - 60)
        self.told("openrouter", **openrouter(month=3.0))
        report, shown = self.read(30)
        self.assertEqual((report["chart"]["unplaced"], shown["openrouter"]["unplaced"]), (2.5, 2.5))


class TestModels(ViewCase):
    def test_the_only_model_without_a_price_gets_the_rest(self):
        self.call("openrouter", NOW - 60, 0.5, model="priced")
        self.call("openrouter", NOW - 60, model="free text")
        self.told("openrouter", **openrouter(month=3.0))
        models = self.read(30)[1]["openrouter"]["models"]
        self.assertEqual([(m["model"], m["cost"], m["cost_state"]) for m in models], [("free text", 2.5, "at least"), ("priced", 0.5, "exact")])

    def test_two_without_a_price_leave_the_rest_unsplit(self):
        self.call("openrouter", NOW - 60, 0.5, model="a")
        self.call("openrouter", NOW - 60, model="b")
        self.call("openrouter", NOW - 60, model="c")
        self.told("openrouter", **openrouter(month=3.0))
        models = self.read(30)[1]["openrouter"]["models"]
        self.assertEqual([(m["model"], m["cost"]) for m in models][:2], [(None, 2.5), ("a", 0.5)])
        self.assertEqual([m["cost_state"] for m in models][2:], ["unknown", "unknown"])


class TestOldClients(ViewCase):
    def test_the_answer_only_grew(self):
        self.call("fish", NOW - 60, 0.5)
        plain, ranged = usage.report(now=NOW), usage.report(now=NOW, days=7)
        for report in (plain, ranged):
            self.assertLessEqual({"services", "free", "generated", "since", "ttl"}, set(report))
            for service in report["services"]:
                self.assertLessEqual(OLD_FIELDS, set(service))
        self.assertEqual((plain["total"], plain["chart"], plain["days"], plain["services"][0]["shown"]), (None, None, None, None))
        self.assertEqual(ranged["days"], 7)

    def test_he_says_the_plan_not_its_api_value(self):
        usage.record("claude", "m", "tokens", 10, 5, 5, 41.5)
        claude = next(s for s in usage.report()["services"] if s["id"] == "claude")
        self.assertEqual(usage.headline(claude)[0], "a flat plan")
        db.set_setting("usage.claude.plan_month", "90")
        self.assertIn("$90.00 a month", usage.summary())
        self.assertNotIn("41.5", usage.summary())


if __name__ == "__main__":
    unittest.main()

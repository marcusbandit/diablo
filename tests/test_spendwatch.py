import asyncio
import datetime as dt
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from hub import db, tts, usage
from hub.parts.spendwatch import spendwatch

DAY = 86400


def at(year, month, day, hour=12):
    return dt.datetime(year, month, day, hour).timestamp()


def service(limits, sid="cartesia", name="Cartesia", status="ok", out=None):
    return {"id": sid, "name": name, "status": status, "limits": limits, "out": out}


def plan(used, now, start, end, maximum=100_000, **extra):
    return usage._limit("Plan credits this period", used, maximum, "characters", resets=end, starts=start,
                        period=dt.datetime.fromtimestamp(start).strftime("%Y-%m-%d"), **extra)


class TestThresholds(unittest.TestCase):
    def setUp(self):
        self.start, self.end = at(2026, 12, 12, 0), at(2027, 1, 12, 0)

    def test_nothing_under_the_first_step(self):
        now = self.start + 20 * DAY
        self.assertEqual(spendwatch.check([service([plan(50_000, now, self.start, self.end)])], now, set()), [])

    def test_crossing_75_tells_once_per_period(self):
        now = self.start + 25 * DAY
        limit = plan(76_000, now, self.start, self.end)
        found = spendwatch.check([service([limit])], now, set())
        self.assertEqual(len(found), 1)
        self.assertIn("76%", found[0]["line"])
        told = set(found[0]["keys"])
        self.assertEqual(spendwatch.check([service([limit])], now + 3600, told), [])

    def test_90_tells_again_after_75(self):
        now = self.start + 28 * DAY
        told = {f"cartesia:Plan credits this period:{dt.datetime.fromtimestamp(self.start):%Y-%m-%d}:0.75"}
        found = spendwatch.check([service([plan(91_000, now, self.start, self.end)])], now, told)
        self.assertEqual(len(found), 1)
        self.assertIn("91%", found[0]["line"])

    def test_a_jump_past_both_steps_is_one_notice_covering_both(self):
        now = self.start + 28 * DAY
        found = spendwatch.check([service([plan(95_000, now, self.start, self.end)])], now, set())
        self.assertEqual(len(found), 1)
        self.assertEqual(sum(k.endswith((":0.75", ":0.9")) for k in found[0]["keys"]), 2)

    def test_a_new_period_starts_over(self):
        now = self.start + 25 * DAY
        found = spendwatch.check([service([plan(80_000, now, self.start, self.end)])], now, set())
        told = set(found[0]["keys"])
        later_start, later_end = self.end, at(2027, 2, 12, 0)
        later = later_start + 25 * DAY
        again = spendwatch.check([service([plan(80_000, later, later_start, later_end)])], later, told)
        self.assertEqual(len(again), 1)

    def test_burn_rate_warns_before_any_step_with_a_run_out_date(self):
        now = self.start + 5 * DAY
        found = spendwatch.check([service([plan(40_000, now, self.start, self.end)])], now, set())
        self.assertEqual(len(found), 1)
        self.assertIn("runs out about", found[0]["line"])
        self.assertIn("before it renews on", found[0]["line"])
        self.assertTrue(found[0]["key"].endswith(":pace"))
        ends = spendwatch.run_out(plan(40_000, now, self.start, self.end), now)
        self.assertAlmostEqual(ends, now + 7.5 * DAY, delta=60)

    def test_a_pace_that_lasts_to_renewal_says_nothing(self):
        now = self.start + 15 * DAY
        self.assertEqual(spendwatch.check([service([plan(40_000, now, self.start, self.end)])], now, set()), [])

    def test_too_early_in_the_period_to_judge_the_pace(self):
        now = self.start + 3600 * 6
        self.assertIsNone(spendwatch.run_out(plan(30_000, now, self.start, self.end), now))

    def test_used_up_is_its_own_step(self):
        now = self.start + 29 * DAY
        told = {f"cartesia:Plan credits this period:{dt.datetime.fromtimestamp(self.start):%Y-%m-%d}:{s}"
                for s in ("0.75", "0.9")}
        found = spendwatch.check([service([plan(100_500, now, self.start, self.end)])], now, told)
        self.assertEqual(len(found), 1)
        self.assertIn("used up", found[0]["line"])

    def test_a_limit_that_refills_within_the_hour_is_left_alone(self):
        now = time.time()
        limit = usage._limit("Requests", 1900, 2000, "requests", resets=now + 600, period="day")
        self.assertEqual(spendwatch.check([service([limit], "groq", "Groq")], now, set()), [])

    def test_the_five_hour_window_warns_only_at_90(self):
        now = time.time()
        limit = usage._limit("5 hour window", 80, 100, "percent", resets=now + 7200, starts=now - 3 * 3600,
                             period="w", steps=(0.9,), pace=False)
        self.assertEqual(spendwatch.check([service([limit], "claude", "Claude Code")], now, set()), [])
        limit = usage._limit("5 hour window", 92, 100, "percent", resets=now + 7200, starts=now - 3 * 3600,
                             period="w", steps=(0.9,), pace=False)
        self.assertEqual(len(spendwatch.check([service([limit], "claude", "Claude Code")], now, set())), 1)

    def test_credits_that_never_renew_warn_a_week_ahead(self):
        now = time.time()
        soon = usage._limit("Credits used", 8.0, 10.0, "usd", period="credits-10.00", rate=0.5 / DAY)
        found = spendwatch.check([service([soon], "openrouter", "OpenRouter")], now, set())
        self.assertTrue(any(k.endswith(":pace") for k in found[0]["keys"]))
        slow = usage._limit("Credits used", 3.0, 10.0, "usd", period="credits-10.00", rate=0.1 / DAY)
        self.assertEqual(spendwatch.check([service([slow], "openrouter", "OpenRouter")], now, set()), [])

    def test_an_off_service_is_ignored(self):
        now = self.start + 28 * DAY
        self.assertEqual(spendwatch.check([service([plan(99_000, now, self.start, self.end)], status="off")], now, set()), [])

    def test_out_of_credits_is_told_once_and_not_spoken(self):
        now = self.start + 28 * DAY
        svc = service([plan(100_000, now, self.start, self.end)], status="out", out={"at": now, "origin": "desk"})
        found = spendwatch.check([svc], now, set())
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0]["out"])
        self.assertIn("out of credits", found[0]["line"])
        self.assertEqual(spendwatch.spoken(found), "")
        self.assertEqual(spendwatch.check([svc], now, set(found[0]["keys"])), [])

    def test_several_notices_make_one_message_and_one_spoken_line(self):
        now = self.start + 28 * DAY
        other = usage._limit("Monthly spend cap", 9.5, 10.0, "usd", resets=self.end, starts=self.start, period="m")
        found = spendwatch.check([service([plan(95_000, now, self.start, self.end)]),
                                  service([other], "fireworks", "Fireworks")], now, set())
        self.assertEqual(len(found), 2)
        self.assertTrue(spendwatch.message(found).startswith("Running low:"))
        self.assertIn("1 more in the app", spendwatch.spoken(found))


class TestTelling(unittest.TestCase):
    def test_tell_delivers_once_and_speaks_at_the_desk(self):
        sent, said = [], []

        async def deliver(text, kind, client_id=None):
            sent.append((text, kind, client_id))

        notice = {"key": "k", "keys": ["k"], "service": "cartesia", "out": False, "line": "Cartesia: at 80%.",
                  "spoken": "Cartesia is at 80 percent of its plan credits."}
        asyncio.run(spendwatch.tell([notice], deliver, desk=lambda: True,
                                    say=lambda: said.append(1) or {"ok": True}))
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][1], "usage")
        self.assertEqual(said, [1])

    def test_marked_keys_survive_a_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spend.json"
            spendwatch.mark(["a", "b"], time.time(), path)
            self.assertEqual(set(spendwatch.load(path)["told"]), {"a", "b"})


class TestBillingPeriod(unittest.TestCase):
    def test_the_period_runs_from_the_renewal_day(self):
        start, end = usage.billing_period(at(2026, 12, 11), 12)
        self.assertEqual((start.month, start.day, end.month, end.day), (11, 12, 12, 12))
        start, end = usage.billing_period(at(2026, 12, 12), 12)
        self.assertEqual((start.month, start.day, end.year, end.month), (12, 12, 2027, 1))

    def test_no_renewal_day_is_the_calendar_month(self):
        start, end = usage.billing_period(at(2026, 12, 11))
        self.assertEqual((start.day, end.month, end.day), (1, 1, 1))

    def test_a_day_past_the_month_end_clamps(self):
        start, end = usage.billing_period(at(2027, 2, 20), 31)
        self.assertEqual((start.month, start.day, end.month, end.day), (1, 31, 2, 28))


class TestCartesia(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        usage._cache.clear()
        fetchers = mock.patch.dict(usage.FETCHERS, {"openrouter": lambda: None, "fireworks": lambda: None,
                                                    "cartesia": lambda: None})
        fetchers.start()
        self.addCleanup(fetchers.stop)
        db.set_setting("tts_provider", "cartesia")
        db.set_setting("tts_api_key", "k")
        db.set_setting("usage.cartesia.monthly_credits", "1000")

    def cartesia(self):
        return next(s for s in usage.report(wait=True)["services"] if s["id"] == "cartesia")

    def test_failed_calls_spend_no_credits(self):
        usage.record_speech("sonic-latest", "x" * 500)
        usage.record_speech("sonic-latest", "x" * 400, ok=False)
        limit = self.cartesia()["limits"][0]
        self.assertEqual(limit["used"], 500)
        self.assertEqual(limit["resets_at"] is not None, True)

    def test_the_count_starts_on_the_renewal_day(self):
        db.set_setting("usage.cartesia.renews_day", str(dt.date.today().day))
        db.add_usage(time.time() - 40 * DAY, "cartesia", "sonic", "characters", 900, 0, 0, None, "desk", True)
        usage.record_speech("sonic-latest", "x" * 100)
        self.assertEqual(self.cartesia()["limits"][0]["used"], 100)

    def test_the_providers_number_wins_when_there_is_an_admin_key(self):
        start, _ = usage.billing_period(time.time(), usage.renews_day())
        usage._cache["cartesia"] = {"at": time.time(), "read": time.time(), "error": "",
                                    "data": {"credits": 777, "since": start.timestamp()}}
        usage.record_speech("sonic-latest", "x" * 100)
        cartesia = self.cartesia()
        self.assertEqual(cartesia["limits"][0]["used"], 777)
        self.assertEqual(cartesia["source"], "both")

    def test_a_credits_refusal_marks_it_out_and_a_good_call_clears_it(self):
        self.assertTrue(usage.credit_error(402))
        self.assertTrue(usage.credit_error(429, '{"error": "You have used all your credits"}'))
        self.assertFalse(usage.credit_error(429, '{"error": "rate limit exceeded"}'))
        self.assertFalse(usage.credit_error(403, '{"error": "insufficient permissions"}'))
        self.assertFalse(usage.credit_error(500, "credit"))
        usage.mark_out("cartesia", "desk")
        self.assertTrue(usage.is_out("cartesia"))
        self.assertEqual(self.cartesia()["status"], "out")
        usage.record_speech("sonic-latest", "hello")
        self.assertFalse(usage.is_out("cartesia"))

    def test_an_out_mark_from_before_the_renewal_is_stale(self):
        db.set_setting("usage.cartesia.renews_day", str(dt.date.today().day))
        db.set_setting("usage.out.cartesia", '{"at": %f, "origin": "desk"}' % (time.time() - 40 * DAY))
        cartesia = self.cartesia()
        self.assertIsNone(cartesia["out"])
        self.assertNotEqual(cartesia["status"], "out")

    def test_a_daily_key_limit_warns_again_the_next_day(self):
        self.assertNotEqual(usage._reset_period("daily", at(2026, 12, 3)), usage._reset_period("daily", at(2026, 12, 10)))
        self.assertEqual(usage._reset_period("monthly", at(2026, 12, 3)), "2026-12")

    def test_speech_skips_cartesia_while_it_is_out(self):
        usage.mark_out("cartesia", "phone")
        with mock.patch.object(tts, "_cartesia") as runs:
            with self.assertRaises(RuntimeError):
                tts.speak("Hello there.")
        runs.assert_not_called()

    def test_a_402_from_cartesia_marks_it_out(self):
        def handler(request):
            return httpx.Response(402, json={"error": "out of credits"})

        transport = httpx.MockTransport(handler)
        real = httpx.stream

        def stream(method, url, **kwargs):
            kwargs.pop("timeout", None)
            return httpx.Client(transport=transport).stream(method, url, **kwargs)

        with mock.patch.object(tts.httpx, "stream", stream):
            with self.assertRaises(httpx.HTTPStatusError):
                tts._cartesia("Hello.")
        self.assertIs(httpx.stream, real)
        self.assertTrue(usage.is_out("cartesia"))


if __name__ == "__main__":
    unittest.main()

import datetime
import json
import os
import stat
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, claudeusage, db, settings, usage

RESET = "2026-12-18T04:00:00.320350+00:00"
RESET_EPOCH = int(datetime.datetime.fromisoformat(RESET).timestamp())


def report(**windows):
    base = {name: None for name in claudeusage.WINDOWS}
    base.update(windows)
    return base


def weekly(percent=76, precise=75.9):
    return {"utilization": percent, "utilization_precise": precise, "resets_at": RESET}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        usage._cache.clear()
        usage._running.clear()
        claudeusage._running.update(thread=None, tried=0.0)
        fetchers = mock.patch.dict(usage.FETCHERS, {"openrouter": lambda: None, "fireworks": lambda: None})
        fetchers.start()
        self.addCleanup(fetchers.stop)

    def stored(self):
        return json.loads(settings.get("limits.claude"))

    def claude(self):
        return next(s for s in usage.report()["services"] if s["id"] == "claude")


class TestReading(Case):
    def test_a_stored_opencode_brain_counts_as_claude(self):
        settings.set_setting("brain.backend", "opencode")
        with mock.patch.object(claudeusage.standby, "is_standby", return_value=False), \
                mock.patch.dict("os.environ", {"DIABLO_CLAUDE_USAGE": ""}):
            self.assertTrue(claudeusage.enabled())

    def test_only_the_weekly_window_arrives(self):
        windows = claudeusage.windows_of(report(seven_day=weekly()))
        self.assertEqual(list(windows), ["seven_day"])
        self.assertEqual(windows["seven_day"], {"status": "allowed", "utilization": 0.759, "percent": 76, "resetsAt": RESET_EPOCH})

    def test_the_short_window_arrives_beside_it(self):
        windows = claudeusage.windows_of(report(
            five_hour={"utilization": 41, "resets_at": "2026-12-15T22:00:00+00:00"}, seven_day=weekly()))
        self.assertEqual(windows["five_hour"]["utilization"], 0.41)
        self.assertEqual(set(windows), {"five_hour", "seven_day"})

    def test_the_reset_does_not_wander_with_the_reports_sub_second_part(self):
        keys = {claudeusage.window_of({"utilization": 10, "resets_at": f"2026-12-18T04:00:00.{part}+00:00"})["resetsAt"]
                for part in ("000001", "320350", "741672", "963528")}
        self.assertEqual(keys, {RESET_EPOCH})
        zulu = claudeusage.window_of({"utilization": 10, "resets_at": "2026-12-18T04:00:00.5Z"})
        self.assertEqual(zulu["resetsAt"], RESET_EPOCH)

    def test_a_window_without_a_figure_is_not_a_window(self):
        self.assertEqual(claudeusage.windows_of(report(five_hour={"resets_at": RESET}, seven_day=None)), {})

    def test_a_nearly_used_window_warns_and_a_full_one_is_rejected(self):
        windows = claudeusage.windows_of(report(five_hour={"utilization": 93}, seven_day={"utilization": 100}))
        self.assertEqual(windows["five_hour"]["status"], "allowed_warning")
        self.assertEqual(windows["seven_day"]["status"], "rejected")
        self.assertNotIn("resetsAt", windows["five_hour"])

    def test_a_window_the_provider_no_longer_reports_is_taken_out(self):
        claudeusage.keep(report(five_hour={"utilization": 50, "resets_at": RESET}, seven_day=weekly()), now=100)
        self.assertIn("five_hour", self.stored()["windows"])
        claudeusage.keep(report(seven_day=weekly()), now=200)
        stored = self.stored()
        self.assertEqual(list(stored["windows"]), ["seven_day"])
        self.assertEqual(stored["read"], 200)

    def test_a_window_of_another_name_is_left_alone(self):
        settings.set_setting("limits.claude", json.dumps({"windows": {"odd": {"utilization": 0.1}}}))
        claudeusage.keep(report(seven_day=weekly()))
        self.assertEqual(set(self.stored()["windows"]), {"odd", "seven_day"})

    def test_an_event_keeps_the_time_of_the_last_read(self):
        claudeusage.keep(report(seven_day=weekly()), now=100)
        brains.record_limits({"status": "allowed", "resetsAt": 5, "utilization": 0.2, "rateLimitType": "five_hour"})
        stored = self.stored()
        self.assertEqual(stored["read"], 100)
        self.assertEqual(set(stored["windows"]), {"five_hour", "seven_day"})


FAKE = """\
#!{python}
import json, sys
line = sys.stdin.readline()
request = json.loads(line)
assert request["request"]["subtype"] == "get_usage", request
print(json.dumps({{"type": "system", "subtype": "init"}}), flush=True)
print(json.dumps({{"type": "control_response", "response": {{"subtype": "success", "request_id": request["request_id"],
    "response": json.loads({body!r})}}}}), flush=True)
sys.stdin.read()
"""


class TestAsking(Case):
    def fake(self, body):
        path = Path(self.tmp.name) / "claude"
        path.write_text(FAKE.format(python=sys.executable, body=json.dumps(body)))
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
        patch = mock.patch.object(claudeusage, "executable", lambda: str(path))
        patch.start()
        self.addCleanup(patch.stop)
        home = mock.patch.object(claudeusage, "STATE", Path(self.tmp.name) / "state")
        home.start()
        self.addCleanup(home.stop)

    def test_the_answer_of_the_cli_is_kept_without_a_model_turn(self):
        self.fake({"rate_limits_available": True, "rate_limits": report(seven_day=weekly())})
        self.assertTrue(claudeusage.read())
        self.assertEqual(self.stored()["windows"]["seven_day"]["utilization"], 0.759)

    def test_a_plan_without_limits_changes_nothing(self):
        self.fake({"rate_limits_available": False, "rate_limits": {}})
        settings.set_setting("limits.claude", json.dumps({"windows": {"seven_day": {"utilization": 0.3}}}))
        self.assertFalse(claudeusage.read())
        self.assertEqual(self.stored()["windows"]["seven_day"]["utilization"], 0.3)

    def test_a_missing_cli_is_no_crash(self):
        with mock.patch.object(claudeusage, "executable", lambda: None):
            self.assertFalse(claudeusage.read())

    def test_a_hub_without_claude_code_logs_nothing_about_it(self):
        with mock.patch.object(claudeusage, "executable", lambda: None), \
                mock.patch.object(claudeusage.logger, "warning") as warned:
            claudeusage.read()
        warned.assert_not_called()

    def test_an_installed_cli_that_fails_is_still_logged(self):
        def refused():
            raise RuntimeError("the usage report was refused")

        with mock.patch.object(claudeusage, "executable", lambda: "/usr/bin/claude"), \
                mock.patch.object(claudeusage, "ask", refused), \
                mock.patch.object(claudeusage.logger, "warning") as warned:
            self.assertFalse(claudeusage.read())
        warned.assert_called_once()

    def test_a_read_is_not_asked_again_inside_its_time(self):
        with mock.patch.dict(os.environ, {"DIABLO_CLAUDE_USAGE": "on"}), \
                mock.patch.object(claudeusage.threading, "Thread") as thread:
            claudeusage.refresh(now=1000)
            claudeusage.refresh(now=1000 + claudeusage.TTL_S - 1)
            self.assertEqual(thread.call_count, 1)
            claudeusage._running["thread"] = None
            claudeusage.refresh(now=1000 + claudeusage.TTL_S + 1)
            self.assertEqual(thread.call_count, 2)

    def test_tests_and_the_standby_never_ask(self):
        with mock.patch.object(claudeusage.threading, "Thread") as thread:
            claudeusage.refresh(now=1000)
            self.assertEqual(thread.call_count, 0)


class TestReport(Case):
    def test_the_short_window_is_watched_and_not_shown(self):
        soon = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=2)).isoformat()
        claudeusage.keep(report(five_hour={"utilization": 41, "resets_at": soon}, seven_day=weekly()))
        found = usage.report(days=1)["services"][0]
        self.assertNotIn("5 hour window", [limit["label"] for limit in found["limits"] + found["shown"]["limits"]])
        self.assertEqual([(limit["label"], limit["used"]) for limit in found["watch"]], [("5 hour window", 41)])

    def test_without_the_short_window_nothing_is_said_of_it(self):
        claudeusage.keep(report(seven_day=weekly()))
        self.assertEqual(self.claude()["watch"], [])
        self.assertNotIn("5 hour", json.dumps(usage.report(days=1)))


if __name__ == "__main__":
    unittest.main()

"""What the desktop remembers of the hub and says when it can't be reached: presence/busy.py
(hub-load.json) and voice/hubaway.py."""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voice import hubaway

spec = importlib.util.spec_from_file_location("presence_busy_load", ROOT / "presence" / "busy.py")
feed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(feed)


def snapshot(level):
    return {"level": level, "hub": {"turns": 1}, "box": {"cores": 4}}


class Feed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(feed, "STATE", Path(self.tmp.name))
        patch.start()
        self.addCleanup(patch.stop)
        feed.WATCH[0] = None
        feed.WATCH_SHOWN[0] = ""
        self.addCleanup(lambda: feed.WATCH.__setitem__(0, None))
        self.said = []
        patch = mock.patch.object(feed, "say", self.said.append)
        patch.start()
        self.addCleanup(patch.stop)

    def saved(self):
        return json.loads((feed.STATE / feed.HUB_LOAD).read_text())

    def test_a_load_then_an_outage_is_kept_and_explained(self):
        feed.change_watch(feed.took_load(snapshot("overloaded")), now=1000)
        self.assertEqual(self.saved()["line"], "Reachable and overloaded.")
        feed.change_watch(feed.missed, now=1100)
        feed.change_watch(feed.missed, now=1340)
        body = self.saved()
        self.assertEqual(body["cause"], "overloaded")
        self.assertEqual(body["line"], "Couldn't reach Diablo for 4 min. Last check showed him very busy, so he is likely overloaded and should be back soon.")
        self.assertEqual(body["outages"], [{"from": 1100, "to": None}])
        self.assertEqual(self.said[-1]["hubload"]["line"], body["line"])
        feed.change_watch(feed.reached, now=1400)
        body = self.saved()
        self.assertIsNone(body["down_since"])
        self.assertEqual(body["outages"], [{"from": 1100, "to": 1400}])
        self.assertEqual(body["ok_at"], 1400)

    def test_a_restart_the_hub_announced_names_the_outage(self):
        feed.change_watch(feed.took_load(snapshot("calm")), now=1000)
        feed.change_watch(feed.restarting("merged on main: a fix"), now=1010)
        feed.change_watch(feed.missed, now=1012)
        self.assertEqual(self.saved()["cause"], "restarting")
        self.assertIn("He is restarting", self.saved()["line"])

    def test_a_calm_or_stale_check_reads_down_or_network(self):
        feed.change_watch(feed.took_load(snapshot("calm")), now=1000)
        feed.change_watch(feed.missed, now=1030)
        self.assertEqual(self.saved()["cause"], "calm")
        feed.WATCH[0] = None
        (feed.STATE / feed.HUB_LOAD).unlink()
        feed.change_watch(feed.took_load(snapshot("overloaded")), now=0)
        feed.change_watch(feed.missed, now=3600)
        self.assertEqual(self.saved()["cause"], "unknown")

    def test_nothing_is_written_when_nothing_shown_changed(self):
        feed.change_watch(feed.missed, now=1000)
        count = len(self.said)
        feed.change_watch(feed.missed, now=1000)
        self.assertEqual(len(self.said), count)

    def test_only_the_newest_outages_are_kept_and_a_restart_reads_them_back(self):
        for i in range(feed.KEPT_OUTAGES + 4):
            feed.change_watch(feed.missed, now=i * 100)
            feed.change_watch(feed.reached, now=i * 100 + 10)
        self.assertEqual(len(self.saved()["outages"]), feed.KEPT_OUTAGES)
        feed.WATCH[0] = None
        self.assertEqual(len(feed.watch_now()["outages"]), feed.KEPT_OUTAGES)

    def test_the_load_is_asked_at_most_every_little_while_and_only_a_snapshot_counts(self):
        bodies = iter([{"level": "busy", "hub": {}, "box": {}}, {"questions": []}])
        urls = []

        def opened(request, timeout):
            urls.append(request.full_url)
            reply = mock.MagicMock()
            reply.__enter__.return_value.read.return_value = json.dumps(next(bodies)).encode()
            return reply

        with mock.patch.object(feed.urllib.request, "urlopen", side_effect=opened):
            feed.check_load("http://hub.example", {})
            feed.check_load("http://hub.example", {})
            self.assertEqual(urls, ["http://hub.example/v1/load"])
            feed.check_load("http://hub.example", {}, fresh=True)
        self.assertEqual(len(urls), 2)
        self.assertEqual(self.saved()["snapshot"]["level"], "busy")

    def test_an_outage_nobody_watched_ends_at_the_last_look(self):
        feed.change_watch(feed.missed, now=0)
        feed.change_watch(feed.missed, now=15)
        feed.change_watch(feed.reached, now=8 * 3600)
        self.assertEqual(self.saved()["outages"], [{"from": 0, "to": 15}])
        feed.change_watch(feed.missed, now=9 * 3600)
        feed.change_watch(feed.missed, now=17 * 3600)
        self.assertEqual(self.saved()["outages"][-2:], [{"from": 9 * 3600, "to": 9 * 3600}, {"from": 17 * 3600, "to": None}])
        self.assertEqual(self.saved()["down_since"], 17 * 3600)

    def test_a_refusal_is_not_an_outage(self):
        error = feed.urllib.error.HTTPError("http://hub.example/v1/events", 403, "forbidden", {}, None)
        with mock.patch.object(feed, "config", return_value={"hub_url": "http://hub.example", "hub_token": "t"}), \
                mock.patch.object(feed, "follow", side_effect=[error, KeyboardInterrupt]), \
                mock.patch.object(feed.time, "sleep"), mock.patch.object(feed.sys, "stderr"):
            with self.assertRaises(KeyboardInterrupt):
                feed.main()
        self.assertIsNone(feed.watch_now().get("down_since"))

    def test_spans_read_short(self):
        self.assertEqual([feed.span(s) for s in (40, 240, 7800)], ["40 s", "4 min", "2 h"])


class Spoken(unittest.TestCase):
    def test_each_cause_has_its_line(self):
        now = 10_000
        self.assertEqual(hubaway.cause({}, now), "unknown")
        self.assertEqual(hubaway.cause({"snapshot": snapshot("overloaded"), "checked_at": now - 60, "down_since": now - 30}, now), "overloaded")
        self.assertEqual(hubaway.cause({"snapshot": snapshot("busy"), "checked_at": now - 60}, now), "busy")
        self.assertEqual(hubaway.cause({"snapshot": snapshot("calm"), "checked_at": now - 60}, now), "calm")
        self.assertEqual(hubaway.cause({"snapshot": snapshot("overloaded"), "checked_at": now - 3600}, now), "unknown")
        self.assertEqual(hubaway.cause({"restarting": {"at": now - 20}, "down_since": now - 15}, now), "restarting")
        self.assertEqual(hubaway.cause({"restarting": {"at": now - 600}, "down_since": now - 590}, now), "unknown")

    def test_the_line_comes_from_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hub-load.json"
            self.assertEqual(hubaway.line(path, 100), "I can't reach my hub right now, sir.")
            path.write_text(json.dumps({"snapshot": snapshot("overloaded"), "checked_at": 90, "down_since": 95}))
            self.assertEqual(hubaway.line(path, 100), "My hub is overloaded at the moment. It should recover soon.")


if __name__ == "__main__":
    unittest.main()

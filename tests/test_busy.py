"""The hub's running turns for the orb beside the cursor: hub/busy.py, GET /v1/busy, presence/busy.py."""

import asyncio
import importlib.util
import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import brains, busy, events

spec = importlib.util.spec_from_file_location("presence_busy", ROOT / "presence" / "busy.py")
feed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(feed)


class Recorder:
    def __init__(self):
        self.events = []

    def __call__(self, event):
        self.events.append(json.loads(json.dumps(event)))


class BusyCase(unittest.TestCase):
    def setUp(self):
        busy.running.clear()
        self.sent = Recorder()
        patch = mock.patch.object(events, "publish", self.sent)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(busy.running.clear)

    def busy_events(self):
        return [e for e in self.sent.events if e.get("kind") == "busy"]


class TestWords(unittest.TestCase):
    def test_steps_read_as_what_he_is_doing(self):
        self.assertEqual(busy.words("WebSearch: weather sometown"), "searching the web")
        self.assertEqual(busy.words("t3_thread_launch on deskbox: fix the orb"), "launching on deskbox")
        self.assertEqual(busy.words("create_threads on hubbox"), "launching on hubbox")
        self.assertEqual(busy.words("t3_thread_read on deskbox: abc"), "T3 on deskbox")
        self.assertEqual(busy.words("hue_light: desk off"), "the lights")
        self.assertEqual(busy.words("Bash: ssh -p 22 user@hubbox uptime"), "on hubbox")
        self.assertEqual(busy.words("Bash: ls"), "running a command")
        self.assertEqual(busy.words("mail_search: invoices"), "checking mail")
        self.assertEqual(busy.words("some_new_tool"), "some new tool")
        self.assertEqual(busy.words("device_screenshot on deskbox"), "device screenshot")


class TestRunning(BusyCase):
    def test_a_turn_is_busy_from_start_to_end_with_its_steps(self):
        key = busy.start("main", "deskbox desktop app")
        busy.step(key, "WebSearch: weather")
        self.assertEqual(busy.snapshot()["turns"][0]["words"], "searching the web")
        busy.end(key)
        shots = self.busy_events()
        self.assertEqual([[t["words"] for t in e["turns"]] for e in shots], [["thinking"], ["searching the web"], []])
        self.assertEqual(shots[0]["turns"][0]["origin"], "deskbox desktop app")

    def test_a_turn_says_whose_it_is(self):
        busy.start("main", "telegram", "milim")
        busy.start("main", "telegram")
        self.assertEqual([t["persona"] for t in busy.snapshot()["turns"]], ["milim", "diablo"])

    def test_a_turn_older_than_the_cap_is_left_out(self):
        key = busy.start("main", "voice")
        busy.running[key]["since"] = time.time() - busy.MAX_AGE_S - 1
        self.assertEqual(busy.snapshot()["turns"], [])
        self.assertEqual(busy.running, {})

    def test_a_step_after_the_end_is_ignored(self):
        key = busy.start("main", "voice")
        busy.end(key)
        busy.step(key, "Read: x")
        busy.end(key)
        self.assertEqual(len(self.busy_events()), 2)


class TestAsk(BusyCase):
    def test_every_turn_through_ask_is_shown_and_its_steps_reach_both(self):
        seen = []

        async def fake(conv, text, origin, images, on_step, **kwargs):
            seen.append([t["words"] for t in busy.snapshot()["turns"]])
            await on_step("WebFetch: https://example.com")
            await on_step("WebFetch: https://example.org")
            seen.append([t["words"] for t in busy.snapshot()["turns"]])
            return brains.Turn(text="ok")

        caller_steps = []

        async def mine(label):
            caller_steps.append(label)

        async def go():
            with mock.patch.object(brains, "_ask", fake):
                await brains.ask("main", "hi", origin="t3 watcher", machine=True)
                await brains.ask("main", "hi", origin="voice", on_step=mine)

        asyncio.run(go())
        self.assertEqual(seen, [["thinking"], ["reading the web"]] * 2)
        self.assertEqual(caller_steps, ["WebFetch: https://example.com", "WebFetch: https://example.org"])
        self.assertEqual([[t["words"] for t in e["turns"]] for e in self.busy_events()],
                         [["thinking"], ["reading the web"], []] * 2)
        self.assertEqual(busy.snapshot()["turns"], [])

    def test_a_failing_turn_still_ends(self):
        async def broken(conv, text, *args, **kwargs):
            raise RuntimeError("boom")

        async def go():
            with mock.patch.object(brains, "_ask", broken):
                with self.assertRaises(RuntimeError):
                    await brains.ask("main", "hi", origin="voice")

        asyncio.run(go())
        self.assertEqual(busy.snapshot()["turns"], [])
        self.assertEqual(self.busy_events()[-1]["turns"], [])


class TestEndpoint(BusyCase):
    def test_get_busy_needs_a_token_and_returns_the_snapshot(self):
        from fastapi.testclient import TestClient

        from hub import devices, server

        client = TestClient(server.app)
        self.assertEqual(client.get("/v1/busy").status_code, 403)
        key = busy.start("main", "voice")
        busy.step(key, "Grep: orb")
        with mock.patch.object(devices, "authorized", return_value={"name": "test"}):
            got = client.get("/v1/busy", headers={"X-Diablo-Token": "x"}).json()
        self.assertEqual(got["kind"], "busy")
        self.assertEqual([t["words"] for t in got["turns"]], ["searching files"])


class TestFeed(unittest.TestCase):
    def test_the_feed_keeps_only_what_the_orb_needs(self):
        event = {"kind": "busy", "turns": [{"id": 3, "conv": "main", "origin": "voice", "since": 5.0, "words": "the lights", "step": "hue_light: x"},
                                           "junk"]}
        self.assertEqual(feed.shown(event), {"turns": [{"words": "the lights", "origin": "voice", "since": 5.0}]})
        self.assertEqual(feed.shown({"kind": "busy"}), {"turns": []})


class TestOnscreenFeed(unittest.TestCase):
    def test_where_his_text_goes_is_kept_for_the_desktop(self):
        written = []
        with mock.patch.object(feed, "write_json", side_effect=lambda path, body: written.append((path.name, body))):
            feed.keep_onscreen({"items": [], "text": {"mode": "panel", "corner": "top-left", "at": 3.0, "extra": 1}}, now=1.0)
            feed.keep_onscreen({"items": [], "text": {"mode": "elsewhere"}}, now=1.0)
            feed.keep_onscreen({"items": []}, now=1.0)
        self.assertEqual(written[0], ("onscreen.json", {"indicator": False, "items": [], "at": 1.0,
                                                        "text": {"mode": "panel", "corner": "top-left", "at": 3.0}}))
        self.assertTrue(all("text" not in body for _, body in written[1:]))


class TestTaskFeed(unittest.TestCase):
    def setUp(self):
        feed.TASKS.clear()
        feed.LAST_TASKS[0] = None
        feed.SKEW[0] = 0.0
        self.addCleanup(feed.TASKS.clear)
        self.addCleanup(feed.SKEW.__setitem__, 0, 0.0)

    def test_active_tasks_come_and_go_with_their_events(self):
        self.assertTrue(feed.track({"id": "b", "state": "working", "title": "Fix the orb", "started_at": 20}))
        self.assertTrue(feed.track({"id": "a", "state": "queued", "title": "Ship it", "started_at": 10}))
        self.assertFalse(feed.track({"id": "a", "state": "queued", "title": "Ship it", "started_at": 10}))
        self.assertTrue(feed.track({"id": "a", "state": "waiting", "title": "Ship it", "step": "Waits on you", "started_at": 10}))
        self.assertEqual([(t["id"], t["state"], t["title"], t["step"]) for t in feed.tasks_line()["tasks"]],
                         [("a", "waiting", "Ship it", "Waits on you"), ("b", "working", "Fix the orb", "")])
        self.assertTrue(feed.track({"id": "b", "state": "done"}))
        self.assertFalse(feed.track({"id": "zz", "state": "failed"}))
        self.assertFalse(feed.track("junk"))
        self.assertEqual([t["id"] for t in feed.tasks_line()["tasks"]], ["a"])

    def test_a_row_carries_what_the_task_list_shows(self):
        feed.track({"id": "t", "state": "working", "title": "  Build   the card ", "step": "Running tests", "machine": "box-a",
                    "started_at": 5, "links": {"thread": "https://example.com/t/1", "pr": "https://example.com/pr/2"}})
        feed.track({"id": "u", "state": "working", "started_at": 6, "links": {"pr": "file:///etc/passwd"}})
        self.assertEqual(feed.tasks_line()["tasks"], [
            {"id": "t", "state": "working", "title": "Build the card", "step": "Running tests", "machine": "box-a",
             "link": "https://example.com/t/1", "started_at": 5.0, "finished_at": None, "ask": ""},
            {"id": "u", "state": "working", "title": "", "step": "", "machine": "",
             "link": "", "started_at": 6.0, "finished_at": None, "ask": ""}])

    def test_finished_tasks_stay_a_short_while(self):
        now = 10_000.0
        with mock.patch.object(feed.time, "time", return_value=now):
            self.assertTrue(feed.track({"id": "d", "state": "done", "started_at": 1, "finished_at": now - 30}))
            self.assertTrue(feed.track({"id": "f", "state": "failed", "started_at": 1, "finished_at": now - 300}))
            self.assertFalse(feed.track({"id": "old", "state": "done", "finished_at": now - feed.DONE_KEPT_S - 1}))
        self.assertEqual(sorted(feed.TASKS), ["d", "f"])
        with mock.patch.object(feed.time, "time", return_value=now + feed.DONE_KEPT_S):
            self.assertTrue(feed.expire())
        self.assertEqual(sorted(feed.TASKS), ["f"])
        with mock.patch.object(feed.time, "time", return_value=now + feed.FAILED_KEPT_S):
            feed.expire()
        self.assertEqual(feed.TASKS, {})

    def test_hub_stamps_move_onto_this_clock(self):
        feed.SKEW[0] = 180.0
        now = 10_000.0
        with mock.patch.object(feed.time, "time", return_value=now):
            self.assertTrue(feed.track({"id": "d", "state": "done", "started_at": now - 400, "finished_at": now - 200}))
        self.assertEqual((feed.TASKS["d"]["started_at"], feed.TASKS["d"]["finished_at"]), (now - 220, now - 20))

    def test_the_listing_asks_for_live_and_finished_cards_apart(self):
        replies = iter([{"turns": []}, {"tasks": [{"id": "w", "state": "working", "started_at": 1}], "now": 1000.0},
                        {"tasks": [{"id": "d", "state": "done", "started_at": 1, "finished_at": 990.0}], "now": 1000.0},
                        {"questions": []}])
        urls = []

        def opened(request, timeout):
            urls.append(request.full_url)
            reply = mock.MagicMock()
            reply.__enter__.return_value.read.return_value = json.dumps(next(replies)).encode()
            return reply

        with mock.patch.object(feed.urllib.request, "urlopen", side_effect=opened), \
                mock.patch.object(feed.time, "time", return_value=1060.0), mock.patch.object(feed, "say"):
            feed.ask("http://hub.example", {})
        self.assertIn("state=queued,working,waiting", urls[1])
        self.assertIn("state=done,failed&since=", urls[2])
        self.assertEqual(feed.SKEW[0], 60.0)
        self.assertEqual(sorted(feed.TASKS), ["d", "w"])
        self.assertEqual(feed.TASKS["d"]["finished_at"], 1050.0)

    def test_a_listing_replaces_what_was_known(self):
        feed.track({"id": "old", "state": "working"})
        feed.replace_tasks([{"id": "n", "state": "working", "started_at": 1}, {"id": "d", "state": "done"}, "junk"])
        self.assertEqual([t["id"] for t in feed.tasks_line()["tasks"]], ["n"])

    def test_a_listing_never_undoes_an_event_that_came_while_it_was_fetched(self):
        before = feed.TASK_EVENTS[0]
        feed.track({"id": "n", "state": "done"})
        self.assertFalse(feed.replace_tasks([{"id": "n", "state": "working"}], before))
        self.assertEqual(feed.tasks_line(), {"tasks": []})

    def test_the_same_set_is_printed_once(self):
        feed.track({"id": "n", "state": "working"})
        with mock.patch.object(feed, "say") as said:
            feed.say_tasks()
            feed.say_tasks()
        self.assertEqual(said.call_count, 1)


class TestSpokenWords(unittest.TestCase):
    """His words while he says them, from the hub's live_words event to shell.qml."""

    def setUp(self):
        feed.WORDS_ID[0] = ""
        self.addCleanup(feed.WORDS_ID.__setitem__, 0, "")

    def event(self, client_id="a", text="turn on", state="live"):
        return {"kind": "live_words", "id": client_id, "text": text, "persona": "milim", "section": "diablo",
                "state": state, "since": 10, "ttl_s": 6}

    def test_words_reach_the_shell(self):
        self.assertEqual(feed.words_line(self.event())["words"],
                         {"id": "a", "text": "turn on", "persona": "milim", "section": "diablo",
                          "state": "live", "since": 10, "ttl_s": 6})

    def test_gone_takes_them_down(self):
        feed.words_line(self.event())
        self.assertEqual(feed.words_line(self.event(state="gone")), {"words": None})

    def test_another_one_going_leaves_those_on_screen(self):
        feed.words_line(self.event("a"))
        feed.words_line(self.event("b"))
        self.assertIsNone(feed.words_line(self.event("a", state="gone")))


if __name__ == "__main__":
    unittest.main()

import io
import json
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, deskbox, devices, events, guards, lockguard, server, streamer
from hub.parts.desktop import proactive
from voice import onair

VOICE = devices.KINDS["voice"]
PHONE = devices.KINDS["phone"]
TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
KNOWN = [re.compile(r"(?<!\w)Alex\s+Example(?!\w)", re.I), re.compile(r"(?<!\w)Example\s+Street\s+12(?!\w)", re.I)]


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        state = Path(self.tmp.name) / "state"
        for target, name, value in ((lockguard, "STATE", state), (lockguard, "LOG", state / "locked.log"),
                                    (streamer, "STATE", state), (streamer, "PATH", state / "streamer.json"),
                                    (streamer, "LOG", state / "streamer.jsonl")):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(streamer, "details", lambda: KNOWN)
        patch.start()
        self.addCleanup(patch.stop)

    def arm(self, origin, conv="main"):
        lockguard.arm(conv, lockguard.Guard(origin=origin))


class TestMode(Case):
    def test_off_until_asked(self):
        self.assertFalse(streamer.on())
        self.assertEqual(streamer.mode(), "auto")

    def test_on_and_off(self):
        streamer.set_mode("on")
        self.assertTrue(streamer.on())
        streamer.set_mode("off")
        self.assertFalse(streamer.on())

    def test_auto_follows_obs(self):
        streamer.report_obs(True, ["stream"])
        self.assertTrue(streamer.on())
        streamer.report_obs(False)
        self.assertFalse(streamer.on())

    def test_off_wins_over_obs(self):
        streamer.set_mode("off")
        streamer.report_obs(True, ["record"])
        self.assertFalse(streamer.on())

    def test_a_quiet_live_report_holds(self):
        streamer.report_obs(True, ["stream"])
        self.assertTrue(streamer.on(now=time.time() + 3600))
        self.assertFalse(streamer.on(now=time.time() + streamer.OBS_LIVE_HOLD_S + 10))

    def test_a_box_with_obs_closed_never_ends_anothers_stream(self):
        streamer.report_obs(True, ["stream"], host="desk")
        streamer.report_obs(False, host="laptop")
        self.assertTrue(streamer.on())
        streamer.report_obs(False, host="desk")
        self.assertFalse(streamer.on())

    def test_an_unsure_report_goes_stale(self):
        streamer.report_obs(True, [], unsure=True)
        self.assertTrue(streamer.on())
        self.assertFalse(streamer.on(now=time.time() + streamer.OBS_FRESH_S + 5))

    def test_a_voice_turns_it_on_but_never_off(self):
        self.arm(VOICE)
        self.assertIn("on", streamer.order("on"))
        self.assertTrue(streamer.on())
        self.assertTrue(streamer.order("off").startswith("refused"))
        self.assertTrue(streamer.order("auto").startswith("refused"))
        self.assertTrue(streamer.on())

    def test_typed_turns_it_off(self):
        streamer.set_mode("on")
        self.arm(PHONE)
        self.assertEqual(streamer.order("off"), "streamer mode off")
        self.assertFalse(streamer.on())

    def test_a_change_is_published(self):
        seen = []
        with mock.patch.object(events, "_deliver", seen.append):
            streamer.set_mode("on")
        self.assertIn({"kind": "streamer", "on": True}, seen)


class TestDetails(unittest.TestCase):
    def setUp(self):
        # A reload another test started in the background would land in the cache mid-test (CI on 846a9cd8).
        for thread in threading.enumerate():
            if thread.name == streamer.DETAILS_THREAD:
                thread.join(30)
                self.assertFalse(thread.is_alive(), "a background details reload never finished")
        streamer._details.update(at=0.0, found=[], loading=False, loaded=False)
        self.addCleanup(streamer._details.update, at=0.0, found=[], loading=False, loaded=False)

    def test_a_failed_read_is_tried_again(self):
        calls = []

        def broken():
            calls.append(1)
            raise RuntimeError("locked")

        with mock.patch("hub.private.details", broken):
            self.assertEqual(streamer.details(), [])
            streamer.details()
        self.assertEqual(len(calls), 2)

    def test_a_good_read_is_kept(self):
        found = [mock.Mock(pattern=KNOWN[0])]
        with mock.patch("hub.private.details", lambda: found) as _:
            self.assertEqual(streamer.details(), [KNOWN[0]])
        with mock.patch("hub.private.details", side_effect=AssertionError):
            self.assertEqual(streamer.details(), [KNOWN[0]])


class TestScrub(Case):
    def test_known_details_go(self):
        out = streamer.scrub("Alex Example lives at Example Street 12, write to alex@realmail.dk")
        self.assertNotIn("Alex Example", out)
        self.assertNotIn("Example Street 12", out)
        self.assertNotIn("realmail", out)
        self.assertIn("hidden", out)

    def test_shapes_go_without_knowing_them(self):
        plus = "+" + "99 12 34 56 78"
        home = "/" + "home/someone"
        for text, gone in ((f"call {plus} now", "12 34"), ("ssh 100.64.0.9 please", "100.64.0.9"),
                           ("at 55.6761, 12.5683 today", "55.6761"), ("box on 192.168.1.20", "192.168.1.20"),
                           (f"see {home}/notes.md", home), ("token " + "sk-" + "ant-abcdefghijklmnopqrstuv", "sk-"),
                           ("my phone is 12345678", "12345678")):
            self.assertNotIn(gone, streamer.scrub(text), text)

    def test_plain_words_stay(self):
        text = "Your build passed in 42 seconds and the test suite is green."
        self.assertEqual(streamer.scrub(text), text)

    def test_example_mail_stays(self):
        self.assertIn("you@example.com", streamer.scrub("write to you@example.com"))

    def test_deep(self):
        out = streamer.scrub_deep({"a": ["Alex Example"], "b": {"c": "fine"}, "n": 3})
        self.assertEqual(out, {"a": ["hidden"], "b": {"c": "fine"}, "n": 3})

    def test_pictures_are_left_alone(self):
        data = "data:image/png;base64,QWxleCBFeGFtcGxl"
        self.assertEqual(streamer.scrub(data), data)


class TestOff(Case):
    def test_nothing_changes_when_off(self):
        self.assertEqual(streamer.scrub_reply({"reply": "Alex Example"}), {"reply": "Alex Example"})
        event = {"kind": "screen", "card": {"kind": "mail", "lines": ["Alex Example"]}}
        self.assertIs(streamer.scrub_event(event), event)
        self.arm(VOICE)
        self.assertIsNone(streamer.refusal("mcp__diablo__mail_read", "main"))
        self.assertEqual(streamer.line("voice"), "")
        self.assertIsNone(streamer.holds_desk(["tell", "hello"]))


class TestLive(Case):
    def setUp(self):
        super().setUp()
        streamer.set_mode("on")

    def test_reply_is_scrubbed_and_places_dropped(self):
        out = streamer.scrub_reply({"reply": "Alex Example wrote", "objects": [{"kind": "places"}, {"kind": "table"}],
                                    "visuals": [{"kind": "map"}, {"kind": "image", "caption": "Alex Example"}]})
        self.assertEqual(out["reply"], "hidden wrote")
        self.assertEqual(out["objects"], [{"kind": "table"}])
        self.assertEqual(out["visuals"], [{"kind": "image", "caption": "hidden"}])

    def test_private_cards_never_show(self):
        for kind in ("mail", "parcel", "reminder"):
            self.assertIsNone(streamer.scrub_event({"kind": "screen", "card": {"kind": kind, "lines": ["x"]}}))
        out = streamer.scrub_event({"kind": "screen", "card": {"kind": "note", "lines": ["Alex Example"]}})
        self.assertEqual(out["card"]["lines"], ["hidden"])

    def test_publish_leaves_other_subscribers_whole(self):
        seen = []
        with mock.patch.object(events, "_deliver", seen.append), mock.patch("hub.parts.desktop.onscreen.observe", lambda e: e):
            events.publish({"kind": "task", "title": "Ring Alex Example"})
        self.assertEqual(seen, [{"kind": "task", "title": "Ring Alex Example"}])

    def test_his_live_words_pass(self):
        event = {"kind": "live_words", "text": "Alex Example"}
        self.assertIs(streamer.scrub_event(event), event)

    def test_builtins_refused_at_the_desk(self):
        self.arm(VOICE)
        for name in ("Bash", "Read", "mcp__diablo__recall_facts", "run_shell"):
            self.assertIsNotNone(streamer.refusal(name, "main"), name)
        self.assertIn("Bash", streamer.hook_entry("main")["matcher"].split("|"))

    def test_heard_lines_are_matched_back(self):
        text = "Alex Example wrote back. He says hello."
        self.assertEqual(streamer.restore("hidden wrote back.", text), "Alex Example wrote back.")
        self.assertEqual(streamer.restore("He says hello.", text), "He says hello.")
        self.assertEqual(streamer.restore("hidden nowhere", "other"), "hidden nowhere")

    def test_private_tools_refused_at_the_desk(self):
        self.arm(VOICE)
        for name in ("mcp__diablo__mail_read", "mail_search", "health_query", "mcp__diablo__phone_status",
                     "calendar_list", "room_camera", "thread_history"):
            self.assertIn("streamer mode", streamer.refusal(name, "main") or "", name)
        self.assertIn("streamer mode", streamer.refusal("emit_object", "main", {"kind": "places"}) or "")
        self.assertIsNone(streamer.refusal("emit_object", "main", {"kind": "table"}))
        self.assertIsNone(streamer.refusal("hue_light", "main"))

    def test_phone_turns_keep_their_tools(self):
        self.arm(PHONE)
        self.assertIsNone(streamer.refusal("mail_read", "main"))

    def test_unknown_turn_counts_as_the_desk(self):
        self.assertIsNotNone(streamer.refusal("mail_read", "nobody|side"))

    def test_the_turn_is_told(self):
        self.assertIn("streamer mode", streamer.line("voice"))
        self.assertEqual(streamer.line(""), "")

    def test_the_hub_says_nothing_unasked(self):
        self.assertTrue(deskbox.call(["tell", "You have mail from Alex Example"])["why"])
        with mock.patch("hub.deskbox.run") as run:
            deskbox.call(["say", "x"])
            run.assert_not_called()

    def test_proactive_counts_it(self):
        self.assertIn("streamer mode is on", proactive.blockers({}, {"enabled": True, "active_min": 5, "night": ""},
                                                                time.time(), streaming=True))

    def test_hook_blocks(self):
        self.arm(VOICE)
        err = io.StringIO()
        code = streamer.hook("main", io.StringIO(json.dumps({"tool_name": "mcp__diablo__mail_read", "tool_input": {}})), err)
        self.assertEqual(code, 2)
        self.assertIn("streamer mode", err.getvalue())

    def test_hook_is_in_the_settings(self):
        self.assertIn("hub.streamer hook", guards.hook_settings("main"))


class TestApi(Case):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(devices, "master_ok", lambda token: token == TOKEN)
        patch.start()
        self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def test_set_and_read(self):
        self.assertTrue(self.client.post("/v1/streamer", json={"mode": "on"}, headers=HEADERS).json()["on"])
        self.assertEqual(self.client.get("/v1/streamer", headers=HEADERS).json()["mode"], "on")
        self.assertEqual(self.client.post("/v1/streamer", json={"mode": "loud"}, headers=HEADERS).status_code, 400)

    def test_obs_report(self):
        found = self.client.post("/v1/streamer/obs", json={"live": True, "what": ["stream"]}, headers=HEADERS).json()
        self.assertTrue(found["on"])
        self.assertEqual(found["obs"]["what"], ["stream"])

    def test_history_is_scrubbed_for_the_desk(self):
        db.add_message("telegram", "user", "Alex Example sent the keys", {})
        streamer.set_mode("on")
        text = self.client.get("/v1/history", headers=HEADERS).json()["messages"][-1]["text"]
        self.assertEqual(text, "hidden sent the keys")
        streamer.set_mode("off")
        text = self.client.get("/v1/history", headers=HEADERS).json()["messages"][-1]["text"]
        self.assertEqual(text, "Alex Example sent the keys")

    def test_the_phone_sum_up_stays_whole(self):
        streamer.set_mode("on")
        said = {"say": "Alex Example wrote", "via": "opus", "ms": 1}
        with mock.patch("hub.sumup.sum_up", mock.AsyncMock(return_value=dict(said))):
            phone = self.client.post("/v1/voice/sum-up", json={"text": "x", "place": "phone"}, headers=HEADERS).json()
            desk = self.client.post("/v1/voice/sum-up", json={"text": "x"}, headers=HEADERS).json()
        self.assertEqual(phone["say"], "Alex Example wrote")
        self.assertEqual(desk["say"], "hidden wrote")

    def test_desk_turns(self):
        body = server.ChatIn(text="hi", source="voice")
        self.assertTrue(server.to_desk(body, {"master": True}))
        body = server.ChatIn(text="hi", source="phone")
        self.assertFalse(server.to_desk(body, {"master": False, "device": {"name": "Pixel"}}))


class TestOnAir(unittest.TestCase):
    def test_not_running_is_off(self):
        with mock.patch.object(onair, "running", lambda: False):
            self.assertEqual(onair.ask(), (False, [], False))

    def test_running_but_unaskable_counts_as_live(self):
        with mock.patch.object(onair, "running", lambda: True):
            self.assertEqual(onair.ask(found=("not", "used"))[0], True)
            with mock.patch.object(onair, "settings", lambda: None):
                self.assertEqual(onair.ask(), (True, [], True))

    def test_auth_answer(self):
        hello = {"d": {"authentication": {"salt": "lM1GncleQOaCu9lT1yeUZhFYnqhsLLP1G5lAGo3ixaI=",
                                          "challenge": "+IxH4CnCiqpX1rM9scsNynZzbOe4KhDeYcTNS3PDaeY="}}}
        self.assertEqual(onair.answer("supersecretpassword", hello), "1Ct943GAT+6YQUUX47Ia/ncufilbe6+oD6lY+5kaCu4=")
        self.assertIsNone(onair.answer("x", {"d": {}}))

    def test_tells_on_change_and_now_and_then(self):
        told, found = [], [(False, [], False)]
        watch = onair.OnAir.__new__(onair.OnAir)
        watch.cfg, watch.asker, watch.teller = {}, lambda: found[0], lambda cfg, *f: told.append(f) or True
        watch.last, watch.told_at = None, 0.0
        watch.step(now=100)
        watch.step(now=101)
        found[0] = (True, ["stream"], False)
        watch.step(now=102)
        watch.step(now=102 + onair.TELL_S)
        self.assertEqual(told, [(False, [], False), (True, ["stream"], False), (True, ["stream"], False)])


if __name__ == "__main__":
    unittest.main()

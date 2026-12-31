"""After a restart of the hub he shows up at the desk, listening: hub/parts/desktop/back.py, the stream the orb reads,
the line in the app that waits, and the ears that open the mic."""

import asyncio
import datetime as dt
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, character, db, deskbox, devices, events, gatekeeper, lockguard, selfrestart, server, settings, streamer
from hub.parts.desktop import back, proactive, waiting
from hub.parts.practice import daily
from voice import ears, ears_api, quiet, timeline

NOON = dt.datetime(2026, 3, 4, 12, 0).timestamp()
MIDNIGHT = dt.datetime(2026, 3, 4, 23, 45).timestamp()
FREE = {"cursor": "1, 1", "window": "0x1 kitty", "fullscreen": False, "sound": [], "call": None, "dictating": False, "ears": "asleep"}
TOKEN = "back-token"


class HubCase(unittest.TestCase):
    """A hub that started 10 s ago, with him at the desk and nothing in the way."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.now = NOON
        self.probe, self.opens, self.answer = dict(FREE), [], {"ok": True, "why": ""}
        self.touched, self.lines = NOON - 30, []
        self.world = {}
        for name, target, attribute, value in (
                ("state", brains, "STATE", Path(self.tmp.name) / "state"), ("host", devices, "desk_host", lambda: "deskbox"),
                ("ears", selfrestart, "ears_view", lambda: {"state": self.ears, "age": self.age}), ("orbs", events, "orbs", ["deskbox"]),
                ("up", brains, "up", lambda: self.brain), ("busy", brains, "any_busy", lambda: self.turn), ("guests", character, "guests", lambda: self.guests),
                ("stream", streamer, "on", lambda now=None: self.streaming), ("asleep", gatekeeper, "asleep", lambda now=None: self.asleep),
                ("screen", lockguard, "screen", lambda *a, **k: self.screen), ("practice", daily, "going", lambda: self.practising),
                ("touch", proactive, "watched", lambda: (self.now, self.touched)), ("lines", waiting, "desk_lines", lambda now: list(self.lines)),
                ("call", deskbox, "call", self.call)):
            patch = mock.patch.object(target, attribute, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.ears, self.age, self.brain, self.turn, self.guests = "asleep", 1.0, True, False, False
        self.streaming = self.asleep = self.practising = False
        self.screen = "unlocked"
        selfrestart._scheduled.update(conv=None, task=None)
        back._now.update(ran=False, looking=False, since=0.0, why="", opened_at=0.0)
        self.back = back.Back(began=self.now - 10)

    def call(self, args, timeout=None, persona=None, key=None):
        if args == ["probe"]:
            return dict(self.probe)
        self.assertEqual(args, ["open"])
        self.opens.append(key)
        return dict(self.answer)

    def step(self, after=0.0):
        self.now += after
        return self.back.step(self.now)


class TestReadyOrder(HubCase):
    def test_everything_there_opens_the_mic_once(self):
        self.assertEqual(self.step(), (back.OPEN, ""))
        self.assertEqual(len(self.opens), 1)
        self.assertEqual(float(settings.get(back.SHOWN_KEY)), NOON)

    def test_each_piece_is_waited_for_in_turn(self):
        self.age, events.orbs[:], self.brain, self.turn = None, [], False, True
        for name, comes in (("ears", lambda: setattr(self, "age", 0.5)), ("orb", lambda: events.orbs.append("deskbox")),
                            ("brain", lambda: setattr(self, "brain", True)), ("turn", lambda: setattr(self, "turn", False))):
            verdict, why = self.step(1)
            self.assertEqual(verdict, back.WAIT, why)
            self.assertIn(name, why)
            self.assertEqual(self.opens, [])
            comes()
        self.assertEqual(self.step(1)[0], back.OPEN)

    def test_ears_that_last_spoke_to_this_hub_long_ago_are_not_back(self):
        self.age = deskbox.EARS_FRESH_S + 1
        self.assertEqual(self.step()[0], back.WAIT)

    def test_an_orb_on_another_box_is_not_the_one_at_the_desk(self):
        events.orbs[:] = ["lapbox"]
        self.assertEqual(self.step()[0], back.WAIT)

    def test_another_restart_on_its_way_is_waited_for(self):
        selfrestart._scheduled["conv"] = "main"
        self.addCleanup(selfrestart._scheduled.update, conv=None)
        self.assertEqual(self.step()[0], back.WAIT)

    def test_a_refusal_is_asked_again_a_little_later_with_the_same_key(self):
        self.answer = {"ok": False, "why": "busy (an answer on its way)"}
        self.assertEqual(self.step(), (back.WAIT, "busy (an answer on its way)"))
        self.assertEqual(settings.get(back.SHOWN_KEY) or "", "")
        self.step(1)
        self.assertEqual(len(self.opens), 1)
        self.answer = {"ok": True}
        self.assertEqual(self.step(back.PROBE_S)[0], back.OPEN)
        self.assertEqual(len(set(self.opens)), 1)
        self.assertEqual(len(self.opens), 2)


class TestQuiet(HubCase):
    def stops(self, word):
        verdict, why = self.step()
        self.assertEqual(verdict, back.STOP, why)
        self.assertIn(word, why)
        self.assertEqual(self.opens, [])

    def waits(self, word):
        verdict, why = self.step()
        self.assertEqual(verdict, back.WAIT, why)
        self.assertIn(word, why)
        self.assertEqual(self.opens, [])

    def test_switched_off(self):
        settings.set_setting(back.ENABLED_KEY, "off")
        self.stops("switched off")

    def test_locked_screen(self):
        self.screen = "locked"
        self.stops("locked")

    def test_unknown_screen(self):
        self.screen = "unknown"
        self.waits("unknown")

    def test_he_sleeps(self):
        self.asleep = True
        self.stops("asleep")

    def test_guests(self):
        self.guests = True
        self.stops("guests")

    def test_a_stream_or_a_recording_in_obs(self):
        self.streaming = True
        self.stops("streamer")

    def test_a_call_or_a_recording(self):
        self.probe["call"] = "Meet"
        self.stops("call")

    def test_a_fullscreen_window(self):
        self.probe["fullscreen"] = True
        self.stops("fullscreen")

    def test_practice(self):
        self.practising = True
        self.stops("practice")

    def test_ears_that_restart_beside_the_hub_are_waited_for(self):
        self.ears = "off"
        self.waits("off")
        self.ears = "asleep"
        self.assertEqual(self.step(1)[0], back.OPEN)

    def test_listening_without_the_name_switched_off(self):
        for key in ("ears.follow_s", "ears.question_follow_s"):
            settings.set_setting(key, "0")
            self.stops("without the name")
            settings.set_setting(key, "")

    def test_he_talks_to_him_already(self):
        self.ears = "listening"
        self.stops("already")

    def test_he_said_something_since_the_start(self):
        self.lines = [self.now - 2]
        self.stops("already")

    def test_dictation_is_waited_out(self):
        self.probe["dictating"] = True
        self.waits("dictating")
        self.probe["dictating"] = False
        self.assertEqual(self.step(back.PROBE_S)[0], back.OPEN)

    def test_a_desk_that_cannot_be_read(self):
        self.probe = {"ok": False, "why": "no route"}
        self.waits("could not be read")

    def test_nobody_at_the_desk(self):
        self.touched = 0.0
        self.waits("at the desk")
        self.step(back.PROBE_S)
        self.assertEqual(self.opens, [])
        self.probe["cursor"] = "400, 300"
        self.assertEqual(self.step(back.PROBE_S)[0], back.OPEN)

    def test_a_line_he_said_there_just_before_shows_he_is_there(self):
        self.touched, self.lines = 0.0, [self.back.began - 20]
        self.assertEqual(self.step()[0], back.OPEN)

    def test_the_quiet_hours_hold_unless_he_ordered_it(self):
        self.now, self.touched, self.back = MIDNIGHT, MIDNIGHT - 5, back.Back(MIDNIGHT - 10)
        self.stops("night")
        settings.set_setting(selfrestart.ASKED_KEY, str(MIDNIGHT - 25))
        self.assertEqual(self.step()[0], back.OPEN)


class TestRepeats(HubCase):
    def again(self, after):
        self.now += after
        self.touched, self.back = self.now - 5, back.Back(self.now - 10)
        return self.step()

    def test_updates_in_a_row_open_it_once(self):
        self.assertEqual(self.step()[0], back.OPEN)
        for after in (30, 200, 300):
            self.assertEqual(self.again(after), (back.STOP, "he was shown a moment ago"))
        self.assertEqual(len(self.opens), 1)
        self.assertEqual(self.again(back.GAP_S)[0], back.OPEN)
        self.assertEqual(len(set(self.opens)), 2)

    def test_a_restart_before_he_was_shown_leaves_it_to_the_next(self):
        self.brain = False
        self.assertEqual(self.step()[0], back.WAIT)
        self.brain = True
        self.assertEqual(self.again(20)[0], back.OPEN)
        self.assertEqual(len(self.opens), 1)

    def test_one_he_ordered_shows_soon_after_another_and_only_once(self):
        self.step()
        settings.set_setting(selfrestart.ASKED_KEY, str(self.now + 60))
        self.assertEqual(self.again(75)[0], back.OPEN)
        self.assertEqual(self.again(30)[0], back.STOP)
        self.assertEqual(len(self.opens), 2)

    def test_only_an_ordered_restart_is_marked_as_one(self):
        for origin, marked in ((None, False), ("restart watcher", False), (devices.KINDS["voice"], True)):
            settings.set_setting(selfrestart.ASKED_KEY, "")
            turns = [{"conv": "main", "origin": origin}] if origin else []
            with mock.patch.object(selfrestart.busy, "snapshot", return_value={"turns": turns}):
                asked = selfrestart.ordered("main")
                self.assertFalse(selfrestart.ordered("web-7"))
            with mock.patch.object(selfrestart, "assess", return_value={"safe": True, "reasons": [], "threads": []}), \
                    mock.patch.object(selfrestart, "SETTLE_S", 0), mock.patch.object(selfrestart.os, "kill"), mock.patch.object(selfrestart.closing, "begin"):
                asyncio.run(selfrestart.perform("main", "an update", asked=asked))
            self.assertEqual(bool(settings.get(selfrestart.ASKED_KEY)), marked)


class TestTheRun(HubCase):
    def go(self, wait_s=5):
        with mock.patch.object(back, "LOOK_S", 0), mock.patch.object(back, "WAIT_S", wait_s), mock.patch.object(back, "Back", return_value=self.back), \
                mock.patch.object(back.time, "time", side_effect=lambda: self.now):
            asyncio.run(back.run())
        return [json.loads(line)["outcome"] for line in (brains.STATE / "restarts.jsonl").read_text().splitlines()]

    def test_it_ends_after_opening_and_writes_it_down(self):
        self.assertEqual(self.go(), ["listening"])
        self.assertEqual(len(self.opens), 1)
        self.assertFalse(back._now["looking"])

    def test_his_desk_switched_off_and_on_again_opens_nothing(self):
        self.go()
        self.now += 2 * back.GAP_S
        self.touched = self.now
        self.assertEqual(self.go(), ["listening"])
        self.assertEqual(len(self.opens), 1)

    def test_it_gives_up_quietly(self):
        self.touched = 0.0
        self.assertEqual(self.go(wait_s=0.05), ["quiet"])
        self.assertEqual(self.opens, [])

    def test_a_failing_look_never_opens_it(self):
        with mock.patch.object(self.back, "step", side_effect=RuntimeError("no")):
            self.assertEqual(self.go(wait_s=0.05), ["quiet"])


class TestTheLineInTheApp(HubCase):
    def test_it_waits_while_he_is_about_to_be_or_is_listened_to(self):
        self.assertFalse(back.holds())
        back._now.update(looking=True, why="no brain is up yet", since=time.time())
        self.assertTrue(back.holds())
        back._now.update(since=time.time() - back.HOLD_S)
        self.assertFalse(back.holds(), "a desk that is switched off holds nothing")
        back._now.update(since=time.time())
        back._now.update(why=back.AWAY)
        self.assertFalse(back.holds(), "he is not there, so the app tells him at once")
        back._now.update(looking=False, opened_at=time.time())
        self.assertTrue(back.holds(), "the ears have not said yet that they listen")
        back._now.update(opened_at=time.time() - 60)
        for state, holds in (("listening", True), ("thinking", True), ("speaking", True), ("asleep", False)):
            self.ears = state
            self.assertEqual(back.holds(), holds, state)

    def test_the_brain_is_not_asked_for_it_before_the_mic_is_closed(self):
        settings.set_setting(selfrestart.ANNOUNCE_KEY, json.dumps({"conv": "main", "reason": "an update", "at": time.time()}))
        self.ears, seen, sent = "listening", [], []

        async def ask(conv, text, **kwargs):
            seen.append(self.ears)
            return brains.Turn(text="Back again.")

        async def deliver(text, watched):
            sent.append(text)

        async def go():
            line = asyncio.create_task(selfrestart.announce(deliver))
            await asyncio.sleep(0.05)
            self.assertEqual(seen, [])
            self.assertTrue(settings.get(selfrestart.ANNOUNCE_KEY), "another restart now still has it to tell")
            self.ears = "asleep"
            await line

        with mock.patch.object(selfrestart, "ANNOUNCE_DELAY_S", 0), mock.patch.object(selfrestart, "POLL_S", 0.01), mock.patch.object(brains, "ask", ask):
            asyncio.run(go())
        self.assertEqual((seen, sent), (["asleep"], ["Back again."]))

    def test_it_never_waits_for_good(self):
        self.ears = "listening"
        with mock.patch.object(selfrestart, "ANNOUNCE_HOLD_S", 0.03), mock.patch.object(selfrestart, "POLL_S", 0.01):
            asyncio.run(asyncio.wait_for(selfrestart.mic_closed(), 2))


class TestTheBrain(unittest.TestCase):
    def test_up_once_his_main_session_lives(self):
        live = SimpleNamespace(alive=lambda: True)
        with mock.patch.object(brains, "laned", return_value=False), mock.patch.object(brains, "executable", return_value="/bin/claude"), \
                mock.patch.object(brains, "backend", return_value="claude"), mock.patch.object(brains, "_sessions", {}) as sessions:
            self.assertFalse(brains.up())
            sessions[brains.personas.brain_key(brains.MAIN, brains.personas.DIABLO)] = live
            self.assertTrue(brains.up())
        with mock.patch.object(brains, "backend", return_value="api"):
            self.assertTrue(brains.up())


class TestTheStream(unittest.TestCase):
    def stream(self, caller, orb):
        async def go():
            with mock.patch.object(devices, "authorized", return_value=caller), mock.patch.object(server, "desk_caller", return_value=False), \
                    mock.patch.object(server.duty, "serving", return_value=True):
                body = (await server.event_stream(orb=orb, x_diablo_token=TOKEN)).body_iterator
                before = list(events.orbs)
                await body.__anext__()
                during = events.orb_on("deskbox")
                await body.aclose()
                await asyncio.sleep(0)
                return before, during, list(events.orbs)
        return asyncio.run(go())

    def test_the_orb_counts_for_as_long_as_it_reads(self):
        self.assertEqual(self.stream({"master": True}, "deskbox.example"), ([], True, []))

    def test_only_the_hub_token_may_say_so(self):
        self.assertEqual(self.stream({"master": False}, "deskbox"), ([], False, []))

    def test_the_presence_names_its_box(self):
        from presence import busy

        asked = []

        def urlopen(request, timeout=None):
            asked.append(request.full_url)
            raise OSError("gone")

        with mock.patch.object(busy.urllib.request, "urlopen", urlopen), mock.patch.object(busy.socket, "gethostname", return_value="deskbox"), \
                self.assertRaises(OSError):
            busy.follow({"hub_url": "http://hub.example.com:8755", "hub_token": "x"})
        self.assertIn("orb=deskbox", asked[0])


class EarsCase(unittest.TestCase):
    def setUp(self):
        self.saved = ears._last_state
        self.addCleanup(setattr, ears, "_last_state", self.saved)
        self.addCleanup(ears.OFFERED.clear)
        self.addCleanup(ears.OPENING.update, until=0.0)
        ears._last_state = "asleep"
        self.dictates = SimpleNamespace(busy=lambda: False)
        for patch in (mock.patch.object(ears, "listening", return_value=True), mock.patch.object(ears, "locked", return_value=False),
                      mock.patch.object(ears.duck.DUCK, "calls", return_value=set()), mock.patch.object(ears, "REPORT", SimpleNamespace(guests=False)),
                      mock.patch.object(ears, "busy", return_value=""), mock.patch.dict(ears.OVER, dictation=self.dictates)):
            patch.start()
            self.addCleanup(patch.stop)


class TestTheEars(EarsCase):
    def refused(self, word, cfg=None):
        ok, why = ears.open_up(cfg or {}, "k")
        self.assertFalse(ok)
        self.assertIn(word, why)
        self.assertFalse(ears.opening())

    def test_the_mic_opens_once_per_key(self):
        self.assertEqual(ears.open_up({}, "k"), (True, ""))
        self.assertTrue(ears.opening())
        self.assertFalse(ears.opening())
        self.assertEqual(ears.open_up({}, "k"), (True, ""))
        self.assertFalse(ears.opening(), "an answer that got lost never opens it twice")

    def test_one_the_loop_was_too_late_for_is_let_go(self):
        with mock.patch.object(ears.time, "monotonic", return_value=100.0):
            ears.open_up({}, "k")
        with mock.patch.object(ears.time, "monotonic", return_value=100.0 + ears.OPENING_S + 1):
            self.assertFalse(ears.opening())

    def test_the_quiet_cases_are_looked_at_once_more(self):
        with mock.patch.object(ears, "locked", return_value=True):
            self.refused("locked")
        with mock.patch.object(ears.duck.DUCK, "calls", return_value={7}):
            self.refused("call")
        with mock.patch.object(ears, "REPORT", SimpleNamespace(guests=True)):
            self.refused("guests")
        with mock.patch.object(self.dictates, "busy", lambda: True):
            self.refused("dictation")
        with mock.patch.object(ears.practice.WAITING, "running", True):
            self.refused("practice")
        with mock.patch.object(ears, "listening", return_value=False):
            self.refused("not listening")
        with mock.patch.object(ears, "busy", return_value="an answer on its way"):
            self.refused("an answer on its way")
        for live in ({"active": True}, {"want": True}):
            with mock.patch.dict(ears.LIVE_STATE, live):
                self.refused("live session")
        self.refused("switched off", {"ears.follow_s": "0"})
        ears._last_state = "speaking"
        self.refused("speaking")

    def test_silence_closes_it_without_a_sound(self):
        chime = mock.Mock(seconds=lambda name: 0.0)
        with mock.patch.object(ears, "record", return_value=ears.Heard(np.zeros(1, dtype=np.float32), False)) as record, mock.patch.object(ears, "set_state") as state, \
                mock.patch.object(ears, "chime", chime), mock.patch.object(ears, "surroundings"), mock.patch.object(ears, "own_voice"), \
                mock.patch.object(ears, "live_words"), mock.patch.object(ears, "head_starts"), mock.patch.object(ears.speakers, "Hold"):
            ears.TAIL.drop()
            result = ears.turn(None, mock.Mock(get=lambda: {}), None, None, tl=timeline.Timeline("back"), window=ears.open_window_s({}))
        self.assertIs(result, False)
        self.assertEqual([call.args for call in chime.play.call_args_list], [("listen",)])
        self.assertEqual(record.call_args.kwargs["no_speech_s"], ears.QUESTION_FOLLOW_S)
        self.assertEqual([state.call_args_list[0].args[0], state.call_args_list[-1].args[0]], ["listening", "asleep"])


class Over(Exception):
    pass


class Mic:
    overflows = 0

    def __init__(self, blocks):
        self.left, self.drained = blocks, 0

    def read(self, timeout=None):
        if not self.left:
            raise Over
        self.left -= 1
        return time.monotonic(), np.zeros(1280, dtype=np.float32)

    def backlog(self):
        return 0

    def cleaned(self, stamp):
        return False

    def drain(self):
        self.drained += 1


class TestTheLoop(EarsCase):
    def run_loop(self, mic):
        detector = mock.Mock(stale=lambda: False, feed=lambda chunk: False, word="diablo", last=0.0, threshold=0.97,
                             thresholds={"diablo": 0.97}, scores={"diablo": 0.0})
        controller = SimpleNamespace(session=None, handover=lambda: None, autolearn=lambda: None, playing=lambda: False)
        with mock.patch.object(ears, "timed_turn", return_value=False) as turn, mock.patch.object(ears, "set_state"), mock.patch.object(ears, "address") as address, \
                mock.patch.object(ears.Ambient, "feed", lambda *a: None), mock.patch.object(ears, "open_mic_on", return_value=False), self.assertRaises(Over):
            ears.loop(mic, SimpleNamespace(get=dict), mock.Mock(), None, controller, {"detector": detector, "tap": None}, lambda: None, mock.Mock(), {}, None)
        return turn, address

    def test_an_opening_is_one_turn_without_the_name(self):
        ears.OPEN_QUESTION.update(question="Left over?", said="Left over?", persona=None, at=0.0)
        self.addCleanup(ears.OPEN_QUESTION.update, question="", said="", persona=None, at=0.0)
        ears.open_up({}, "k")
        mic = Mic(4)
        turn, address = self.run_loop(mic)
        turn.assert_called_once()
        self.assertEqual(turn.call_args.args[0].info.get("kind"), "back")
        self.assertEqual(turn.call_args.kwargs, {"window": ears.QUESTION_FOLLOW_S})
        self.assertGreaterEqual(mic.drained, 1)
        address.assert_called_with(ears.personas.DIABLO)
        self.assertIsNone(ears.answer_window(12.0), "his first words answer no question from before")

    def test_nothing_opens_by_itself(self):
        turn, _ = self.run_loop(Mic(4))
        turn.assert_not_called()


class TestTheWayThere(EarsCase):
    def controller(self, on_open):
        nothing = mock.Mock()
        return ears_api.Controller(ears_api.Live(), nothing, lambda: True, nothing, lambda: 0.0, lambda: 0.0, on_open=on_open)

    def test_the_panel_hands_the_key_on_and_the_reason_back(self):
        asked = []
        panel = self.controller(lambda key: asked.append(key) or (True, ""))
        self.assertEqual(panel.open({"key": "back-1"}), (200, {"ok": True}))
        self.assertEqual(asked, ["back-1"])
        self.assertEqual(self.controller(lambda key: (False, "the screen is locked")).open({}), (409, {"ok": False, "why": "the screen is locked"}))

    def test_a_voice_setup_keeps_the_mic(self):
        panel = self.controller(lambda key: (True, ""))
        panel.session = SimpleNamespace(active=True, holds_mic=True)
        self.assertEqual(panel.open({})[0], 409)

    def test_the_desk_command_sends_the_key(self):
        sent = []

        class Reply(io.BytesIO):
            pass

        def opener(request, timeout=None):
            sent.append((request.full_url, json.loads(request.data)))
            return Reply(b'{"ok": true}')

        with mock.patch.dict(os.environ, DIABLO_SAY_KEY="back-1"):
            self.assertEqual(quiet.open_mic(opener), {"ok": True, "why": ""})
        self.assertEqual(sent, [("http://127.0.0.1:8758/v1/ears/open", {"key": "back-1"})])


class TestTheReport(unittest.TestCase):
    def test_a_report_the_hub_did_not_take_is_told_again_soon(self):
        report = ears.HubReport.__new__(ears.HubReport)
        report.cfg, report.stopped, report.lock, report.stamp, report.lost_at = {}, False, "", "", None
        waited = []
        report.changed = SimpleNamespace(wait=lambda seconds: waited.append(seconds))
        with mock.patch.object(ears, "screen_lock", return_value=""), mock.patch.object(ears, "desk_can", return_value={}), \
                mock.patch.object(ears.hubclient, "report_ears", side_effect=[None, None, {"stamp": "s", "guests": False}]):
            for most in (report.AGAIN_S, report.EVERY_S, report.EVERY_S):
                report._tell()
                if len(waited) == 1:
                    report.lost_at -= report.AGAIN_FOR_S
                report._wait()
                self.assertAlmostEqual(waited[-1], most, delta=0.5)


if __name__ == "__main__":
    unittest.main()

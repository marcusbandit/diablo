"""The head start (voice/headstart.py): a line sent to the hub while the ears wait to be sure he is done.

The hub here is a small server of its own that keeps to the contract: a tentative line is answered as it is
written, and /v1/chat/settle says kept, dropped or gone."""

import contextlib
import json
import socket
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import httpx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, cues, fishaudio, sentences
from voice import captions, ears, headstart, playback, timeline, tts, wake
from tests.test_growing import Pump, event, tone, word_times
from tests.test_playback import Capture

ASKED = "What did I plan for tomorrow?"
FIRST = "Two things, both before noon."
REST = "Then you are free."


class Hub:
    """tentative: what /v1/health says. pace: seconds before the first line and before the rest. lost: how many answers
    to a keep never arrive, reached whether the hub heard those. breaks: a head start's stream ends after that many
    lines said, once it is kept, and the turn goes on without it. away: how many ordinary lines find nobody."""

    def __init__(self, tentative=True, pace=(0.1, 0.1), lines=None, state=None, voice=None, lost=0, reached=True, breaks=None, away=0):
        self.lost, self.reached, self.breaks, self.away = lost, reached, breaks, away
        self.running, self.stored = {}, {}
        self.tentative, self.pace, self.state = tentative, pace, state
        self.chats, self.settles, self.events = [], [], []
        self.lines = lines or [{"persona": "diablo", **({"voice": voice} if voice else {})}, {"brain": "claude", "beat": True},
                               {"say": FIRST}, {"say": REST}]
        self.open, self.dropped = set(), set()
        hub = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def answer(self, body):
                data = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self.answer({"ok": True, **({"tentative": hub.tentative} if hub.tentative is not None else {})})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path.endswith("/settle"):
                    hub.settles.append({**body, "when": time.monotonic()})
                    lose = body["keep"] and hub.lost > 0
                    if lose:
                        hub.lost -= 1
                    if lose and not hub.reached:
                        return self.hang_up()
                    if body["keep"] and body["client_id"] in hub.open:
                        hub.running.setdefault(body["client_id"], time.monotonic())
                    if lose:
                        return self.hang_up()
                    known = body["client_id"] in hub.open
                    if not body["keep"]:
                        hub.dropped.add(body["client_id"])
                        hub.open.discard(body["client_id"])
                    self.answer({"state": hub.state or ("gone" if not known else "kept" if body["keep"] else "dropped")})
                    return
                if not self.path.endswith("/v1/chat"):
                    return self.answer({})
                hub.chats.append({**body, "when": time.monotonic()})
                if not body.get("tentative"):
                    if hub.away > 0:
                        hub.away -= 1
                        return self.hang_up()
                    if body["client_id"] in hub.running:
                        done = hub.stored.get(body["client_id"])
                        return self.one({"done": done} if done else {"error": {"status": 409, "detail": "still answering this message"}})
                    hub.running[body["client_id"]] = time.monotonic()
                if body.get("tentative"):
                    hub.open.add(body["client_id"])
                    hub.dropped.discard(body["client_id"])
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                said = 0
                with contextlib.suppress(OSError):
                    for line in hub.lines:
                        if body.get("tentative") and said == hub.breaks:
                            until(lambda: body["client_id"] in hub.running)
                            self.hang_up()
                        if "say" in line:
                            time.sleep(hub.pace[min(said, 1)])
                            said += 1
                        if body.get("tentative") and body["client_id"] in hub.dropped:
                            return self.piece(b"", last=True)
                        self.piece(json.dumps(line).encode() + b"\n")
                    says = [line for line in hub.lines if "say" in line]
                    hub.stored[body["client_id"]] = {"reply": " ".join(line["say"] for line in says), "backend": "claude", "persona": "diablo"}
                    self.piece(json.dumps({"done": {
                        "reply": " ".join(line["say"] for line in says), "backend": "claude", "persona": "diablo",
                        "spoken_first": says[0]["say"], "rest": " ".join(line["say"] for line in says[1:])}}).encode() + b"\n")
                    self.piece(b"", last=True)

            def hang_up(self):
                self.close_connection = True
                with contextlib.suppress(OSError):
                    self.connection.shutdown(socket.SHUT_RDWR)

            def one(self, line):
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                self.piece(json.dumps(line).encode() + b"\n")
                self.piece(b"", last=True)

            def piece(self, data, last=False):
                if self.close_connection:
                    return
                if data:
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
                if last:
                    self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *_: None
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.cfg = {"hub_url": f"http://127.0.0.1:{self.server.server_port}"}

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def until(check, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.005)
    return False


class HubCase(unittest.TestCase):
    def hub(self, **how):
        hub = Hub(**how)
        self.addCleanup(hub.close)
        return hub

    def head(self, hub, text=ASKED, **more):
        return headstart.Head(hub.cfg, text, "ears-1", lambda: {"text": text, "client_id": "ears-1"}, **more)


class TestHead(HubCase):
    def test_a_hub_that_does_not_say_so_is_never_asked(self):
        for says, wanted in ((True, True), (False, False), (None, False), ("yes", False)):
            self.assertEqual(headstart.allowed(self.hub(tentative=says).cfg), wanted)
        self.assertFalse(headstart.allowed({"hub_url": "http://127.0.0.1:9"}))

    def test_kept_it_hands_on_every_line_and_the_beat_is_not_asked_for(self):
        hub = self.hub()
        head = self.head(hub)
        self.assertTrue(until(lambda: head.said_at is not None))
        self.assertTrue(head.keep("what did i plan for tomorrow", 1500))
        items = [json.loads(line) for line in head.lines()]
        self.assertEqual([item["say"] for item in items if "say" in item], [FIRST, REST])
        self.assertEqual([item["beat"] for item in items if "brain" in item], [False])
        self.assertIn("done", items[-1])
        self.assertTrue(hub.chats[0]["tentative"] and hub.chats[0]["stream"])
        self.assertEqual((hub.settles[0]["keep"], hub.settles[0]["speech_end_ms_ago"]), (True, 1500))
        self.assertTrue(head.settled.is_set())

    def test_other_words_are_dropped_and_sent_the_ordinary_way(self):
        hub = self.hub()
        head = self.head(hub)
        self.assertFalse(head.keep("What did I plan for tomorrow evening?"))
        self.assertTrue(head.settled.wait(2))
        self.assertEqual([each["keep"] for each in hub.settles], [False])

    def test_gone_or_out_of_reach_is_not_kept(self):
        self.assertFalse(self.head(self.hub(state="gone")).keep(ASKED))
        hub = self.hub()
        head = self.head(hub)
        with mock.patch.object(head, "_settle", side_effect=ValueError("no")):
            self.assertFalse(head.keep(ASKED))

    def test_a_lost_answer_to_keep_is_asked_for_once_more(self):
        for reached in (True, False):
            hub = self.hub(lost=1, reached=reached)
            head = self.head(hub)
            self.assertTrue(until(lambda: hub.chats and head.said_at is not None))
            self.assertIs(head.keep(ASKED), True)
            self.assertEqual([each["keep"] for each in hub.settles], [True, True])
            self.assertIn("done", [json.loads(line) for line in head.lines()][-1])

    def test_no_answer_twice_leaves_it_as_it_is(self):
        hub = self.hub(lost=2)
        head = self.head(hub)
        self.assertTrue(until(lambda: hub.chats))
        self.assertIsNone(head.keep(ASKED))
        self.assertTrue(head.alive and head.settled.is_set())
        self.assertEqual([each["keep"] for each in hub.settles], [True, True])

    def test_a_hub_that_refuses_is_not_asked_again(self):
        hub = self.hub()
        head = self.head(hub)
        said = httpx.HTTPStatusError("no", request=None, response=httpx.Response(422))
        with mock.patch.object(head, "_settle", side_effect=said) as settle:
            self.assertIs(head.keep(ASKED), False)
            self.assertTrue(head.settled.wait(2))
        self.assertEqual([call.args[0] for call in settle.call_args_list], [True, False])

    def test_a_long_tool_step_is_waited_out_as_in_an_ordinary_turn(self):
        self.assertEqual(headstart.READ_S, ears.TURN_READ_S)
        self.assertGreater(headstart.READ_S, brains.TURN_SECONDS)

    def test_a_drop_lets_the_sound_go_and_is_told_once(self):
        hub, gone = self.hub(pace=(0.02, 0.5)), []
        head = self.head(hub, voice=lambda item, persona, spec: (item["say"], persona), let_go=gone.append)
        self.assertTrue(until(lambda: head._ahead is not None))
        head.drop()
        head.drop()
        self.assertTrue(head.settled.wait(2))
        self.assertEqual(gone, [(FIRST, "diablo")])
        self.assertEqual(len(hub.settles), 1)
        self.assertFalse(head.keep(ASKED))

    def test_a_kept_one_is_never_dropped_after(self):
        hub = self.hub()
        head = self.head(hub)
        self.assertTrue(until(lambda: hub.chats))
        self.assertTrue(head.keep(ASKED))
        head.drop()
        self.assertEqual([each["keep"] for each in hub.settles], [True])


class TestAsk(HubCase):
    """ears.ask() with a head start whose settle or stream is lost on the way."""

    def setUp(self):
        self.said = []
        for target, value in (("voice.ears.AGAIN_S", 0.05), ("voice.ears.commands.recent_lines", lambda: [])):
            patcher = mock.patch(target, value, create=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def ask(self, hub, ready=True, **more):
        self.gone = []
        head = self.head(hub, voice=lambda item, persona, spec: item["say"], let_go=self.gone.append)
        self.assertTrue(until(lambda: head.said_at is not None if ready else hub.chats))
        found = ears.ask(hub.cfg, ASKED, client_id="ears-1", on_say=self.said.append, head=head)
        self.assertEqual(self.said, [FIRST, REST][:len(self.said)])
        self.assertEqual(found["reply"], f"{FIRST} {REST}")
        self.assertEqual({chat["client_id"] for chat in hub.chats}, {"ears-1"})
        return found

    def ordinary(self, hub):
        return [chat for chat in hub.chats if not chat.get("tentative")]

    def test_the_hub_kept_it_and_both_answers_were_lost(self):
        hub = self.hub(lost=2, pace=(0.05, 0.4))
        self.ask(hub)
        self.assertEqual(self.said, [FIRST, REST])
        self.assertEqual((len(self.ordinary(hub)), self.gone), (1, []))
        self.assertEqual([each["keep"] for each in hub.settles], [True, True])

    def test_the_hub_never_heard_and_answers_the_ordinary_line(self):
        hub = self.hub(lost=2, reached=False, pace=(0.05, 0.4))
        self.ask(hub)
        self.assertEqual(self.said, [FIRST, REST])
        self.assertEqual((len(self.ordinary(hub)), self.gone), (1, []))

    def test_the_ordinary_line_is_lost_too(self):
        hub = self.hub(lost=2, away=2, pace=(0.05, 0.4))
        self.ask(hub)
        self.assertGreaterEqual(len(self.ordinary(hub)), 3)

    def test_a_kept_answer_that_breaks_off_is_waited_for_and_said_once(self):
        hub = self.hub(breaks=1, pace=(0.05, 0.4))
        self.ask(hub)
        self.assertEqual(self.said, [FIRST])
        self.assertGreater(len(self.ordinary(hub)), 1)

    def test_the_connection_is_gone_for_good(self):
        hub = self.hub(lost=2, away=99, pace=(0.05, 0.4))
        with self.assertRaises(httpx.TransportError):
            self.ask(hub)
        self.assertEqual(len(self.ordinary(hub)), 1 + ears.AGAIN_MOST)

    def test_an_ordinary_line_is_sent_once_as_ever(self):
        hub = self.hub(away=1)
        with self.assertRaises(httpx.TransportError):
            ears.ask(hub.cfg, ASKED, client_id="ears-1", on_say=self.said.append)
        hub.running["ears-1"] = 0.0
        with self.assertRaises(ValueError):
            ears.ask(hub.cfg, ASKED, client_id="ears-1", on_say=self.said.append)
        self.assertEqual(len(hub.chats), 2)


class TestTries(HubCase):
    def tries(self, hub, may=lambda: True):
        return headstart.Tries(lambda text: self.head(hub, text), may)

    def test_twice_a_line_at_most_and_only_after_the_first_is_settled(self):
        hub = self.hub(pace=(5, 5))
        tries = self.tries(hub)
        self.assertTrue(tries.begin("Turn it up."))
        first = tries.head
        first.settled.clear()
        with mock.patch.object(first, "_settle", side_effect=lambda keep: time.sleep(0.2)):
            tries.off()
            self.assertFalse(tries.begin("Turn it up a bit."))
            self.assertTrue(first.settled.wait(2))
        self.assertTrue(tries.begin("Turn it up a bit."))
        self.assertIsNot(tries.head, first)
        self.assertTrue(until(lambda: len(hub.chats) == 2))
        tries.off()
        tries.head.settled.wait(2)
        self.assertTrue(tries.begin("Turn it up a bit more."))
        self.assertFalse(tries.head.alive)
        self.assertEqual(len(hub.chats), 2)

    def test_it_waits_to_hear_what_the_hub_can_and_takes_no_for_an_answer(self):
        hub, may = self.hub(), {"now": None}
        tries = self.tries(hub, lambda: may["now"])
        self.assertFalse(tries.begin(ASKED))
        may["now"] = False
        self.assertTrue(tries.begin(ASKED))
        self.assertIsNone(tries.take(ASKED))
        self.assertEqual(hub.chats, [])

    def test_the_line_he_said_takes_it_and_another_line_does_not(self):
        hub = self.hub()
        tries = self.tries(hub)
        tries.begin(ASKED)
        self.assertIsNone(tries.take("Never mind."))
        self.assertEqual([each["keep"] for each in hub.settles], [False])
        tries = self.tries(hub)
        tries.begin(ASKED)
        head = tries.take(ASKED)
        self.assertTrue(head.alive)
        tries.off()
        self.assertTrue(head.alive)


class Mic:
    """Real time audio, loud where he talks. No block is lost to the clock of the test."""

    overflows = 0

    def __init__(self, *talks):
        self.talks, self.t0, self.at = talks, time.monotonic(), 0.0

    def read(self, timeout=1.0):
        self.at += wake.CHUNK / wake.RATE
        time.sleep(max(0.0, self.t0 + self.at - time.monotonic()))
        loud = any(start <= self.at < end for start, end in self.talks)
        return self.t0 + self.at, np.full(wake.CHUNK, 0.5 if loud else 0.0, dtype=np.float32)

    def backlog(self):
        return 0

    def drain(self):
        pass


class Level:
    def reset(self):
        pass

    def prob(self, chunk):
        return float(np.max(np.abs(chunk)) > 0.1)


class Live:
    id, section, desk, outcome, keep = "ears-live", "diablo", None, "", False
    caught = SimpleNamespace(also=[])

    def feed(self, *args, **kwargs):
        pass

    def hand_over(self):
        return self.id

    def drop(self, *args, **kwargs):
        pass


class Fish:
    """Fish with a first piece after first_s and the rest rest_s later."""

    def __init__(self, first_s=0.13, rest_s=0.3):
        self.first_s, self.rest_s = first_s, rest_s
        self.asked = []

    def get(self, *args, **kwargs):
        pass

    def stream(self, method, url, json=None, **kwargs):
        self.asked.append((time.monotonic(), json["text"]))
        words = word_times(json["text"], 0.15)
        whole, fish = words[-1][2], self

        class Stream:
            status_code = 200

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def iter_lines(self):
                time.sleep(fish.first_s)
                yield event(tone(0.45), words[:3])
                time.sleep(fish.rest_s)
                yield event(tone(whole - 0.45), words)

        return Stream()


class TestTheTurn(HubCase):
    """ears.turn() with a mic in real time, a hub, a voice and a stream that is never heard."""

    def setUp(self):
        self.states, self.shown = [], []
        quiet = mock.patch.multiple(
            ears, set_state=lambda *a, **k: self.states.append((time.monotonic(), a[0] if a else "")), chime=mock.DEFAULT,
            recordings=mock.DEFAULT, feedback=mock.DEFAULT, mouth=mock.DEFAULT, deskmode=mock.DEFAULT, thinking_changed=mock.DEFAULT,
            own_voice=lambda *a, **k: None, locked=lambda: False, listen_on=lambda *a, **k: None, show_persona=lambda *a: None,
            show_visuals=lambda *a: None, card_line=lambda *a: None, sound_slack=lambda *a, **k: 0.0)
        patched = quiet.start()
        self.addCleanup(quiet.stop)
        patched["chime"].seconds.return_value = 0.0
        patched["deskmode"].is_action_order.return_value = False
        patched["deskmode"].plain_done.return_value = False
        patched["recordings"].keep.return_value = None
        for target, value in (("voice.ears.speakers.Hold", mock.MagicMock()), ("voice.captions.presence", mock.MagicMock()),
                              ("voice.tts.mouth.playing", mock.Mock()), ("voice.tts.mouth.stopped", mock.Mock()),
                              ("voice.hubclient.report_usage", mock.Mock()), ("voice.ears.surroundings.Snapshot", mock.Mock()),
                              ("hub.feelings.tag_soon", mock.Mock(return_value=lambda wait=0.0: [])),
                              ("voice.ears.panel.intent", mock.Mock(return_value=None)),
                              ("voice.state.is_deaf", mock.Mock(return_value=False)), ("voice.state.is_muted", mock.Mock(return_value=False)),
                              ("voice.timeline.Timeline.save", mock.Mock()), ("voice.ears.early_read", mock.Mock(return_value=None)),
                              ("voice.ears.commands.recent_lines", mock.Mock(return_value=[])),
                              ("voice.ears.commands.desktop_state", mock.Mock(return_value={})),
                              ("voice.ears.livedesk.LazyDesk", mock.Mock(return_value=mock.Mock(active=False)))):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        ears.surroundings.Snapshot.return_value.get.return_value = ([], None)
        ears.surroundings.Snapshot.return_value.desktop = None
        shown = mock.patch.object(ears.presence, "show_reply",
                                  side_effect=lambda text, **k: self.shown.append((time.monotonic(), text)) or "card")
        shown.start()
        self.addCleanup(shown.stop)
        self.fish = Fish()
        voice = mock.patch.object(fishaudio, "_client", return_value=self.fish)
        voice.start()
        self.addCleanup(voice.stop)
        tts._fish_out.update(until=0.0)
        self.pumps = []

        def opener(rate, callback):
            self.pumps.append(Pump(rate, callback))
            return self.pumps[-1]

        output = playback.Output(opener=opener, idle_s=60)
        self.addCleanup(output.close)
        self.speaker = tts.Speaker({}, Capture(), gap=lambda: 0.0, output=output, local=False, clips_wait=lambda **_: None)
        before = dict(ears.SPEAKER)
        ears.SPEAKER["speaker"] = self.speaker
        self.addCleanup(ears.SPEAKER.update, before)
        self.addCleanup(ears.PENDING.jobs.clear)
        self.addCleanup(captions.begin)
        ears.PENDING.jobs.clear()
        self.heard_at = []

    def turn(self, hub, talks=((0.1, 1.1),), words=lambda seconds: ASKED, cfg=None, window=None, **more):
        cfg = {**hub.cfg, "fish.api_key": "k", "fish.voice_id": "f", "speech_hold": "off", "kokoro": "off", "ears.beat": "0",
               "ears.silence_s": "1.4", "ears.silence_short_s": "1.0", **(cfg or {})}
        tl = timeline.Timeline("wake")
        self.addCleanup(lambda: tl.drop_live())
        mic = Mic(*talks)
        checks = []

        def live(cfg, tl, **_):
            tl.live = Live()
            return tl.live

        def talk_ok(audio, cfg, slack=0.0):
            checks.append(time.monotonic())
            return True, 0.9

        settings = mock.Mock(get=lambda: cfg)
        with mock.patch.object(ears, "transcribe", side_effect=lambda clip, *a, **k: words(len(clip) / wake.RATE)), \
                mock.patch.object(ears, "live_words", live), mock.patch.object(ears, "talk_ok", talk_ok):
            result = ears.timed_turn(tl, mic, settings, self.speaker, Level(), None, None, woke_at=mic.t0, window=window, **more)
            if ears.PENDING.size():
                self.assertTrue(until(ears.PENDING.has_speech))
                ears.say_ready(mic, self.speaker, cfg, None, None)
        self.checks = checks
        return result, tl, mic

    def test_the_answer_starts_the_moment_the_quiet_is_long_enough(self):
        hub = self.hub(pace=(0.25, 0.05))
        _, tl, mic = self.turn(hub)
        self.assertEqual([chat.get("tentative") for chat in hub.chats], [True])
        self.assertEqual([each["keep"] for each in hub.settles], [True])
        end = tl.points["turn_end"]
        self.assertGreaterEqual(end - tl.points["speech_end"], 1200)
        self.assertLess(tl.points["first_audio"] - end, 250)
        self.assertTrue(tl.info["head_start"]["said_ms"] > 0)
        said = [text for _, text in self.fish.asked]
        self.assertEqual(sentences.key(" ".join(said)), sentences.key(f"{FIRST} {REST}"))
        self.assertLess(self.fish.asked[0][0], hub.settles[0]["when"])

    def test_nothing_is_shown_or_heard_before_it_is_settled(self):
        hub = self.hub(pace=(0.05, 0.05))
        self.turn(hub)
        settled = hub.settles[0]["when"]
        self.assertTrue(self.shown)
        self.assertGreater(min(at for at, _ in self.shown), settled)
        self.assertGreater(min(at for at, state in self.states if state == "speaking"), settled)

    def test_he_goes_on_and_it_is_dropped_at_once_and_tried_again(self):
        hub = self.hub(pace=(0.05, 0.05))
        whole = "What did I plan for tomorrow and the day after?"
        _, tl, mic = self.turn(hub, talks=((0.1, 1.1), (2.1, 3.0)), words=lambda seconds: ASKED if seconds < 2.2 else whole)
        self.assertEqual([chat["text"] for chat in hub.chats], [ASKED, whole])
        self.assertEqual([each["keep"] for each in hub.settles], [False, True])
        self.assertLess(hub.settles[0]["when"] - (mic.t0 + 2.1), 0.3)
        self.assertEqual({text for _, text in self.shown}, {text for _, text in self.shown if FIRST in text or REST in text})
        self.assertGreater(min(at for at, _ in self.shown), hub.settles[1]["when"])

    def test_a_hub_without_it_gets_one_ordinary_line(self):
        hub = self.hub(tentative=None)
        _, tl, _ = self.turn(hub)
        self.assertEqual([chat.get("tentative") for chat in hub.chats], [None])
        self.assertEqual(hub.settles, [])
        self.assertIn("first_audio", tl.points)

    def test_a_line_that_leaves_something_open_is_not_sent_ahead(self):
        hub = self.hub()
        self.turn(hub, words=lambda seconds: "I was thinking about the", cfg={"ears.silence_open_s": "1.5"})
        self.assertEqual([chat.get("tentative") for chat in hub.chats], [None])

    def test_gone_sends_it_the_ordinary_way(self):
        hub = self.hub(state="gone")
        _, tl, _ = self.turn(hub)
        self.assertEqual([chat.get("tentative") for chat in hub.chats], [True, None])
        self.assertIn("first_audio", tl.points)

    def test_a_lost_settle_is_never_heard_as_a_hub_out_of_reach(self):
        for how in ({"lost": 2}, {"lost": 2, "reached": False}, {"breaks": 1}):
            with self.subTest(**how), mock.patch.object(ears, "AGAIN_S", 0.05, create=True):
                hub, before = self.hub(pace=(0.05, 0.4), **how), len(self.fish.asked)
                self.turn(hub)
                said = [sentences.key(text) for _, text in self.fish.asked[before:]]
                self.assertEqual(said, [sentences.key(FIRST), sentences.key(REST)])

    def test_the_setting_turns_it_off(self):
        hub = self.hub()
        self.turn(hub, cfg={"ears.head_start": "0"})
        self.assertEqual([chat.get("tentative") for chat in hub.chats], [None])

    def test_the_voice_check_ran_in_the_pause(self):
        hub = self.hub()
        _, tl, mic = self.turn(hub)
        self.assertEqual(len(self.checks), 1)
        self.assertLess(self.checks[0], mic.t0 + 1.1 + 1.0)
        self.assertLess(tl.points["voice_ok"] - tl.points["turn_end"], 30)

    def test_a_window_after_a_question_has_one_too(self):
        hub = self.hub()
        self.turn(hub, window=8.0)
        self.assertEqual([chat.get("tentative") for chat in hub.chats], [True])

    def test_going_on_with_a_line_and_speech_control_never_have_one(self):
        hub = self.hub()
        self.turn(hub, in_loop=True)
        self.assertEqual([chat.get("tentative") for chat in hub.chats], [None])


class TestForTheHub(unittest.TestCase):
    def setUp(self):
        ears.PENDING.jobs.clear()
        for target, value in (("voice.ears.panel.intent", None), ("voice.state.is_deaf", False)):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_ears_own_lines_are_not(self):
        for line in ("Never mind.", "Dictate.", "Type hello there", "Diablo", "What time is it?", "I didn't say it",
                     "Speech control.", "Volume 40", "Go away", "Animate me", "Open the browser and close the window"):
            self.assertFalse(ears.for_the_hub(line, {}), line)

    def test_a_question_is_and_asking_takes_nothing(self):
        ears.tour._offered["at"] = 0.0
        self.assertTrue(ears.for_the_hub(ASKED, {}))
        ears.tour.offer()
        self.addCleanup(ears.tour._offered.update, at=0.0)
        self.assertFalse(ears.for_the_hub(ASKED, {}))
        self.assertTrue(ears.tour.offered())

    def test_nothing_while_another_line_waits(self):
        with mock.patch.object(ears.PENDING, "size", return_value=1):
            self.assertFalse(ears.for_the_hub(ASKED, {}))
        with mock.patch.dict(ears.CUT, {"text": "an old line"}):
            self.assertFalse(ears.for_the_hub(ASKED, {}))


class TestReadyStart(unittest.TestCase):
    def test_an_answer_that_is_all_in_begins_with_the_line_made_ahead(self):
        speaker = tts.Speaker({}, None, spawn=lambda path: None)
        with mock.patch.object(speaker, "_make_ready", return_value={"done": threading.Event(), "face": None, "turn": object()}):
            ahead = speaker.make_ahead(cues.Line(FIRST), {}, None)
        self.assertEqual(speaker.ready_start(f"{FIRST} {REST}"), [FIRST, REST])
        self.assertEqual(speaker.ready_start(FIRST), [FIRST])
        self.assertIsNone(speaker.ready_start(f"{REST} {FIRST}"))
        with mock.patch.object(fishaudio.PLACES, "drop"):
            speaker.let_go(ahead)
        self.assertIsNone(speaker.ready_start(FIRST))


if __name__ == "__main__":
    unittest.main()

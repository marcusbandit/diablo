"""Every answer is said in its own words, and a chat calls a reply spoken only for what was played. The
replay runs the ears' own loop (answer_or_background, carry_on, say_answer) against a real hub over HTTP;
only the brain, the voice service and the speakers are stand-ins."""

import asyncio
import contextlib
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uvicorn

from hub import brains, db, devices, heard, sentences, server, threads
from voice import burst, captions, ears, practice, presence, timeline, tts

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
LAMP = "That lamp button is indeed broken. I have written it down, and the fix is simple."
JAPANESE = "はじめまして。私はミリムです。趣味は紅茶と天体観測です。どうぞよろしくお願いします。"
MIXED = f"{JAPANESE} That one says I am Milim, and that I like tea and stars. Shall I slow it down?"
LONG_JAPANESE = "　".join(["今日は朝から空が青くて、庭の花がとてもきれいに咲いています。"] * 60)


class Voice(tts.Speaker):
    """A real Speaker whose voice service and sound card only write down what they were given."""

    def __init__(self, silent_for="", cut_on=""):
        quiet = mock.Mock(begin_playback=lambda: None, end_playback=lambda: None, interrupted=threading.Event())
        super().__init__({}, quiet, gap=lambda: 0.0, spawn=lambda path: None)
        self.pause = 0.0
        self.silent_for, self.cut_on, self.played = silent_for, cut_on, []

    def prime(self):
        pass

    def _enter_hold(self, cfg):
        return None

    def fetch_face(self, text, cfg, eyes_wait=0.0, made_ready=True):
        if self.silent_for and self.silent_for in text:
            return None
        words, source = captions.timings(str(text), 1.0)
        return str(text).encode(), {"caption": {"text": str(text), "words": words, "source": source}}

    def _play(self, wav, interruptible, duration, track=None, on_heard=None):
        text = wav.decode()
        self.played.append(text)
        if on_heard is not None:
            on_heard()
        if self.cut_on and self.cut_on in text:
            self._caption(track, time.time() - 0.4)
            self.stop_now()
            return "interrupted", 0.0, duration
        self._caption(track, time.time() - 5.0)
        return "done", 0.0, duration


class HubCase(unittest.TestCase):
    """A hub on a port of its own, with the brain's answers read from self.answers by what he said."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        db.set_setting("brain.backend", "api")
        heard._pending.clear()
        brains._locks.clear()
        self.answers, self.gates, self.at_the_brain = {}, {}, set()

        def brain(text, *rest, **more):
            said = max(self.answers, key=str(text).rfind)
            if said in self.gates:
                self.at_the_brain.add(said)
                self.gates[said].wait(10)
            return self.answers[said], []

        patches = [mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN}) for target in (server, devices)]
        patches += [mock.patch.object(server.agent, "run_agent", side_effect=brain),
                    mock.patch.object(ears, "PENDING", burst.Burst()), mock.patch.object(ears, "INLINE_WAIT_S", 0.05),
                    mock.patch.object(ears, "feedback"), mock.patch.object(ears, "thinking_changed"),
                    mock.patch.object(ears, "show_persona"), mock.patch.object(presence, "show_reply", return_value="card"),
                    mock.patch.object(presence, "take_voiced", return_value=None), mock.patch.object(presence, "show_practice"),
                    mock.patch.object(timeline.Timeline, "save"), mock.patch("voice.state.is_deaf", return_value=False),
                    mock.patch("voice.state.is_muted", return_value=False), mock.patch.object(ears, "listening", return_value=True)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        practice.WAITING.found = practice.WAITING.item = None
        self.addCleanup(practice.WAITING.drop)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.hub = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, lifespan="off", log_level="error"))
        running = threading.Thread(target=self.hub.run, daemon=True)
        running.start()
        self.addCleanup(running.join, 5)
        self.addCleanup(setattr, self.hub, "should_exit", True)
        self.addCleanup(self.let_go)
        self.wait(lambda: self.hub.started)
        self.cfg = {"hub_url": f"http://127.0.0.1:{port}", "hub_token": TOKEN, "ears.burst_quiet_s": "0.1"}
        self.settings = mock.Mock(get=lambda: self.cfg)

    def let_go(self):
        for gate in self.gates.values():
            gate.set()

    def wait(self, ready, seconds=10):
        until = time.monotonic() + seconds
        while not ready():
            self.assertLess(time.monotonic(), until, "nothing came in time")
            time.sleep(0.01)

    def ask(self, text, reply, hold=False):
        """Says a line. With hold the brain has it before this returns, and answers once its gate is set."""
        self.answers[text] = reply
        if hold:
            self.gates[text] = threading.Event()
        tl = timeline.Timeline("wake")
        ears.answer_or_background(lambda say: ears.answer_words(self.cfg, text, [], None, {}, tl, say), tl, text)
        if hold:
            self.wait(lambda: text in self.at_the_brain)
        return tl

    def speak(self, voice):
        self.wait(ears.PENDING.has_speech)
        with mock.patch.dict(ears.SPEAKER, speaker=voice):
            return ears.say_ready(None, voice, self.cfg, None, None)

    def history(self):
        import httpx

        return httpx.get(f"{self.cfg['hub_url']}/v1/history", headers=HEADERS).json()["messages"]

    def row(self, reply):
        return next(m for m in self.history() if m["role"] == "assistant" and m["text"] == reply)

    def aloud(self, reply, state):
        self.wait(lambda: self.row(reply).get("aloud") == state)
        return self.row(reply)


class TestAHeldLine(unittest.TestCase):
    def test_the_brain_has_it_before_the_next_and_a_failure_lets_it_go(self):
        seen = {}

        class Fails(HubCase):
            def runTest(self):
                real = brains.in_turn

                @contextlib.asynccontextmanager
                async def slow(*args):
                    if not seen:
                        seen["first"] = True
                        await asyncio.sleep(0.3)
                    async with real(*args) as beside:
                        yield beside

                with mock.patch.object(brains, "in_turn", slow), mock.patch.object(ears, "INLINE_WAIT_S", 0.2):
                    self.ask("the lamp button is broken", LAMP, hold=True)
                    self.ask("introduce yourself in Japanese", MIXED)
                    seen.update(pending=ears.PENDING.size(), busy=brains.any_busy())
                self.fail("on purpose")

        result = unittest.TestResult()
        Fails().run(result)
        self.assertEqual((len(result.failures), result.errors), (1, []))
        self.assertEqual(seen, {"first": True, "pending": 2, "busy": True})
        self.assertFalse(brains.any_busy())


class TestReplay(HubCase):
    def test_two_requests_in_practice_are_both_said_in_full_before_the_next_question(self):
        question = {"id": "q1", "kind": "mean", "line": "天気", "question": "天気?", "status": "asking", "persona": "milim", "ahead": []}
        practice.keep({"backend": "claude", "coach": question, "say_parts": ["Back to it. 天気?"]})
        self.ask("the lamp button is broken", LAMP, hold=True)
        self.ask("introduce yourself in Japanese", MIXED)
        self.assertEqual(ears.PENDING.size(), 2)
        self.gates["the lamp button is broken"].set()
        self.wait(lambda: ears.PENDING.size() and not ears.PENDING.thinking())
        voice = Voice()

        def asked(desk):
            found = practice.WAITING.take()
            desk.say(found["say"], found["item"])
            return False

        with mock.patch.object(practice, "run", side_effect=asked), mock.patch.dict(ears.SPEAKER, speaker=voice):
            ears.carry_on(False, mock.Mock(), self.settings, voice, None, None, None)
            self.assertEqual(voice.played, [], "the question waits for the answers")
            self.speak(voice)
            ears.carry_on(False, mock.Mock(), self.settings, voice, None, None, None)
        self.assertEqual(voice.played, sentences.split(MIXED) + sentences.split(LAMP) + ["Back to it. 天気?"])
        for reply in (MIXED, LAMP):
            self.assertTrue(self.aloud(reply, "all")["spoken"])
        practice.WAITING.drop()
        self.assertEqual({m["text"] for m in self.history()},
                         {"the lamp button is broken", "introduce yourself in Japanese", LAMP, MIXED})

    def test_a_long_japanese_reply_in_practice_is_said_to_the_end(self):
        practice.keep({"backend": "claude", "coach": {"id": "q1", "question": "天気?", "status": "asking"}, "say_parts": ["天気?"]})
        self.assertGreater(len(LONG_JAPANESE), ears.SPOKEN_CHARS)
        self.ask("tell me about the day", LONG_JAPANESE, hold=True)
        self.gates["tell me about the day"].set()
        voice = Voice()
        self.speak(voice)
        self.assertEqual("".join("".join(voice.played).split()), "".join(LONG_JAPANESE.split()))
        self.aloud(LONG_JAPANESE, "all")


class TestLongLines(unittest.TestCase):
    """A Japanese paragraph without spaces comes from the hub as one long line."""

    PARAGRAPH = "今日は朝から空が青くて、庭の花がきれいです。" * 80

    def words(self, summary=""):
        said, tl = [], timeline.Timeline()

        def ask(cfg, text, *rest, on_say=None, **more):
            on_say(self.PARAGRAPH)
            return {"reply": self.PARAGRAPH, "spoken_first": self.PARAGRAPH, "rest": "", "backend": "claude"}

        with mock.patch.object(ears, "ask", side_effect=ask), mock.patch.object(ears, "sum_up", return_value=summary):
            words = ears.answer_words({}, "tell me", [], None, {}, tl, said.append)
        return said, words, tl

    def test_in_practice_it_is_said_whole(self):
        self.addCleanup(practice.WAITING.drop)
        practice.keep({"coach": {"id": "q1", "question": "天気?"}, "say_parts": ["天気?"]})
        said, words, tl = self.words()
        self.assertEqual((said, words, tl.info.get("unread")), ([self.PARAGRAPH], "", None))

    def test_outside_practice_it_is_summed_up_or_cut_at_a_sentence_and_never_passed_for_whole(self):
        practice.WAITING.drop()
        said, words, tl = self.words("That ran long. Shall I read it all?")
        self.assertEqual((said, words), ([], "That ran long. Shall I read it all?"))
        said, words, tl = self.words()
        self.assertEqual(said, [])
        self.assertTrue(words.startswith("今日は"))
        self.assertTrue(words.endswith("です。 The rest is in the chat."))
        self.assertTrue(tl.info["unread"])


class TestState(unittest.TestCase):
    def state(self, *parts, **info):
        tl = timeline.Timeline()
        tl.note(client_id="ears-1", **info)
        with mock.patch.object(ears.hubclient, "report_place") as sent:
            for line, heard_of_it in parts:
                ears.spoke(tl, line)
                ears.place_heard({}, tl, False, False, heard=[line] if heard_of_it else [])
        return sent.call_args.kwargs["state"], sent.call_args.args[2]

    def test_an_answer_the_voice_could_not_say_after_its_first_line_is_partly_spoken(self):
        self.assertEqual(self.state(("On the list:", True), ("The lamp is off.", False)), ("part", False))
        self.assertEqual(self.state(("On the list:", True), ("The lamp is off.", True)), ("all", True))

    def test_the_line_that_says_he_is_starting_is_no_part_of_the_reply(self):
        opened = dict(intro="Let me look.", written="The lamp is off.")
        self.assertEqual(self.state(("Let me look.", True), ("The lamp is off.", False), **opened), ("none", False))
        self.assertEqual(self.state(("Let me look.", True), **dict(opened, written="Let me look. ")), ("all", True))


class TestWhatTheChatSays(HubCase):
    def held(self, text, reply):
        self.ask(text, reply, hold=True)
        self.gates[text].set()

    def test_a_reply_not_said_yet_is_not_called_spoken(self):
        self.held("what time is it", "Nine o'clock.")
        self.wait(ears.PENDING.has_speech)
        row = self.row("Nine o'clock.")
        self.assertFalse(row["spoken"])
        self.assertIsNone(row["aloud"])

    def test_a_reply_he_stops_is_cut_and_the_one_behind_it_was_never_said(self):
        self.ask("the lamp button is broken", LAMP, hold=True)
        self.ask("introduce yourself in Japanese", MIXED)
        self.gates["the lamp button is broken"].set()
        self.wait(lambda: not ears.PENDING.thinking())
        voice = Voice(cut_on="tea and stars")

        def until_named(mic, speaker, words, cfg, detector, tap, tl=None, marks=None, on_heard=None, on_done=None):
            speaker.say_stream(words, cfg, on_heard=on_heard, on_done=on_done)
            ears.cut_report(cfg, tl, speaker)
            return True

        with mock.patch.object(ears, "speak_until_named", side_effect=until_named):
            self.wait(ears.PENDING.has_speech)
            self.assertTrue(ears.say_ready(None, voice, self.cfg, mock.Mock(), None))
        self.assertFalse(self.aloud(MIXED, "cut")["spoken"])
        self.aloud(LAMP, "none")
        self.wait(lambda: (db.get_message(self.row(LAMP)["id"])["meta"] or {}).get("cut_off"))
        self.assertEqual(db.get_message(self.row(LAMP)["id"])["meta"]["cut_off"]["heard"], [])

    def test_a_line_no_voice_could_say_makes_it_partly_spoken(self):
        self.held("introduce yourself", MIXED)
        self.wait(ears.PENDING.has_speech)
        job = ears.PENDING.take()[0][0]
        ears.say_answer(None, Voice(silent_for="はじめまして"), sentences.split(MIXED), self.cfg, None, None, job["tl"])
        self.aloud(MIXED, "part")

    def test_a_voice_that_is_down_is_not_spoken(self):
        self.held("what time is it", "Nine o'clock.")
        self.speak(Voice(silent_for="Nine"))
        self.assertFalse(self.aloud("Nine o'clock.", "none")["spoken"])

    def test_a_muted_reply_is_not_spoken_and_reading_it_later_makes_it_so(self):
        self.held("the lamp button is broken", LAMP)
        with mock.patch("voice.state.is_deaf", return_value=True):
            self.speak(Voice())
        row = self.aloud(LAMP, "none")
        tl = timeline.Timeline("read")
        tl.note(message=str(row["id"]), tell=True)
        ears.say_answer(None, Voice(), sentences.split(LAMP), self.cfg, None, None, tl)
        self.aloud(LAMP, "all")

    def test_an_answer_he_calls_off_before_it_is_said_is_not_spoken(self):
        self.held("the lamp button is broken", LAMP)
        self.wait(ears.PENDING.has_speech)
        self.assertEqual(ears.cancel_thinking(self.cfg), 1)
        self.aloud(LAMP, "none")

    def test_a_summed_up_reply_says_so(self):
        long = " ".join(f"Item number {n} is on the list today." for n in range(60))
        with mock.patch.object(ears, "sum_up", side_effect=lambda cfg, text, said, persona, tl: tl.note(summed=True) or
                               "That ran long. Sixty items. Shall I read it all?"):
            self.held("read me the list", long)
            self.speak(Voice())
        self.aloud(long, "short")


class TestStates(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        heard._pending.clear()

    def state(self, message):
        return heard.aloud(db.get_message(message)["meta"])

    def test_what_was_heard_once_is_never_taken_back(self):
        reply = db.add_message("voice", "assistant", LAMP, {"client_id": "ears-1"})
        self.assertIsNone(self.state(reply))
        for state, kept in (("none", "none"), ("cut", "cut"), ("none", "cut"), ("all", "all"), ("cut", "all"), ("loud", "all")):
            heard.note([], False, client_id="ears-1", state=state)
            self.assertEqual(self.state(reply), kept, state)

    def test_a_state_told_before_the_reply_is_stored_waits_for_it(self):
        heard.note([LAMP], True, client_id="ears-1", state="all")
        heard.note([], False, client_id="ears-1", state="none")
        reply = db.add_message("voice", "assistant", LAMP, {"client_id": "ears-1"})
        self.assertEqual(heard.stored("ears-1", reply), reply)
        self.assertEqual(self.state(reply), "all")

    def test_his_own_line_gets_no_state(self):
        said = db.add_message("voice", "user", LAMP, {"client_id": "ears-1"})
        self.assertEqual(heard.note([], False, message=str(said), state="all"), (True, None))

    def test_history_search_shows_the_answer_beside_the_line_that_matched(self):
        db.add_message("voice", "user", "introduce yourself at length", {"client_id": "ears-1", "section": "diablo"})
        db.add_message("voice", "assistant", JAPANESE, {"client_id": "ears-1", "section": "diablo"})
        found = threads.history("introduce yourself")
        self.assertIn("he said \"introduce yourself at length\"", found)
        self.assertIn(f"you answered \"{JAPANESE}\"", found)


class TestCut(unittest.TestCase):
    def test_a_japanese_reply_is_cut_at_the_end_of_a_sentence(self):
        said = ears.spoken("今日は空が青いですね。" * 200)
        self.assertTrue(said.endswith("。 The rest is in the chat."))


if __name__ == "__main__":
    unittest.main()

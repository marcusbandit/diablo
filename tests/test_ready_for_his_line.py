import asyncio
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, jev, lockguard, readiness, sentences, settings
from hub.parts.t3 import t3link

ASK = jev.ask
ORDER = {"q": {"type": "choice", "criteria": {"a": "a"}}}


def text(piece):
    return {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": piece}}}


STOP = {"type": "stream_event", "event": {"type": "message_delta", "delta": {"stop_reason": "end_turn"}}}
TOOL = {"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": "tool_use"}}}


class Out:
    def __init__(self, events, seen):
        self.events, self.seen, self.at = events, seen, 0

    async def readline(self):
        if self.at >= len(self.events):
            return b""
        self.seen.append(self.at)
        self.at += 1
        return (json.dumps(self.events[self.at - 1]) + "\n").encode()


class TestSaidEarly(unittest.TestCase):
    def read(self, events, on="on"):
        session, result, said = brains.ClaudeSession("test"), brains.Turn(), []
        out = Out(events, [])
        session.proc = mock.Mock(stdout=out)

        async def on_say(line):
            said.append((out.at, str(line)))

        with mock.patch.object(brains.usage, "record_claude", return_value={}), \
                mock.patch.object(brains.settings, "get", side_effect=lambda key: {"voice.say_early": on}.get(key)):
            asyncio.run(session._read(result, None, on_say))
        return said, result

    LONG = [text("It is dry tomorrow. "), text("The wind turns west. "), text("Take"), text(" the bike. "), text("Rain comes on Friday."), STOP]

    def whole(self):
        return "".join(e["event"]["delta"]["text"] for e in self.LONG[:-1])

    def test_an_answer_is_said_from_its_third_sentence_on(self):
        said, result = self.read(self.LONG + [{"type": "result", "result": self.whole()}])
        self.assertEqual(said[:2], [(3, "It is dry tomorrow."), (3, "The wind turns west.")])
        self.assertEqual(said[2:], [(4, "Take the bike."), (6, "Rain comes on Friday.")])
        self.assertEqual(result.said, [line for _, line in said])
        self.assertEqual(sentences.unsaid(result.text, result.said), "")

    def test_with_the_setting_off_it_waits_for_the_whole_message(self):
        said, _ = self.read(self.LONG + [{"type": "result", "result": self.whole()}], on="off")
        self.assertEqual({at for at, _ in said}, {6})

    def test_two_sentences_before_a_tool_call_are_never_said(self):
        said, _ = self.read([text("Let me look. "), text("The list is long. "), TOOL, text("All four are done."), STOP,
                             {"type": "result", "result": "All four are done."}])
        self.assertEqual([line for _, line in said], ["All four are done."])

    def test_a_reply_in_a_language_he_did_not_ask_for_waits_to_be_written_again(self):
        german = [text("Das ist nicht gut und ich habe es noch nicht. "), text("Die Lampe ist aus und sie wird nicht an. "), text("Aber"), STOP]
        with mock.patch.object(brains.replycheck.lang, "active", return_value=mock.Mock(code="ja")), \
                mock.patch.object(brains.replycheck.Check, "lines", new=mock.AsyncMock(return_value=["Written again."])), \
                mock.patch.object(brains.replycheck.Check, "text", new=mock.AsyncMock(return_value="Written again.")):
            said, _ = self.read(german + [{"type": "result", "result": "x"}])
        self.assertEqual([line for _, line in said], ["Written again."])

    def test_a_long_first_sentence_is_the_answer_too(self):
        self.assertTrue(sentences.plainly_answer(["a" * 210]))
        self.assertFalse(sentences.plainly_answer(["One.", "Two."]))
        self.assertFalse(sentences.plainly_answer(["One.", "Two."], " "))
        self.assertTrue(sentences.plainly_answer(["One.", "Two."], "Th"))


class TestJevTwice(unittest.TestCase):
    def ask(self, waits, again=0.05, timeout=1.0):
        sent = []

        def once(state, questions, key, budget, origin):
            number = len(sent)
            sent.append(budget)
            time.sleep(waits[number][0])
            return {"ms": 1, "q": waits[number][1]} if waits[number][1] else None

        with mock.patch.object(jev, "_once", side_effect=once):
            return ASK("s", ORDER, "k", timeout, again=again), sent

    def test_a_quick_answer_costs_one_call(self):
        found, sent = self.ask([(0, "a")])
        self.assertEqual((found["q"], len(sent)), ("a", 1))

    def test_a_slow_call_gets_a_second_copy_and_the_first_answer_counts(self):
        began = time.monotonic()
        found, sent = self.ask([(0.6, "slow"), (0.01, "quick")])
        self.assertEqual((found["q"], len(sent)), ("quick", 2))
        self.assertLess(time.monotonic() - began, 0.4)
        self.assertGreaterEqual(found["ms"], 50)

    def test_a_second_copy_that_fails_leaves_the_first_one_its_time(self):
        found, _ = self.ask([(0.2, "slow"), (0, None)])
        self.assertEqual(found["q"], "slow")

    def test_it_never_waits_past_its_timeout(self):
        began = time.monotonic()
        found, _ = self.ask([(1, "a"), (1, "a")], timeout=0.2)
        self.assertIsNone(found)
        self.assertLess(time.monotonic() - began, 0.6)

    def test_off_with_zero(self):
        for value, wanted in (("0", None), ("300", 0.3), ("", 0.45), ("x", 0.45)):
            with mock.patch.object(settings, "get", return_value=value):
                self.assertEqual(jev.again_s(), wanted)


class TestLockAhead(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch.object(lockguard, "host", return_value="deskbox"), mock.patch.object(lockguard, "enabled", return_value=True),
                      mock.patch.dict(lockguard._cache, {"at": 0.0, "screen": ""})):
            patch.start()
            self.addCleanup(patch.stop)
        lockguard._looks.clear()

    def test_the_turn_takes_the_answer_of_the_look_that_is_on_its_way(self):
        go, asked = threading.Event(), []

        def probe(run=None, target=None):
            asked.append(target)
            go.wait(2)
            return "unlocked"

        with mock.patch.object(lockguard, "probe", side_effect=probe):
            self.assertTrue(lockguard.ahead())
            self.assertFalse(lockguard.ahead("deskbox"))
            threading.Timer(0.05, go.set).start()
            self.assertEqual(lockguard.screen(target="deskbox"), "unlocked")
            self.assertEqual(lockguard.screen(), "unlocked")
        self.assertEqual(asked, ["deskbox"])

    def test_an_old_look_is_never_taken(self):
        lockguard._looks["deskbox"] = {"at": time.monotonic() - lockguard.CACHE_SECONDS - 1, "over": threading.Event(), "screen": "unlocked"}
        with mock.patch.object(lockguard, "probe", return_value="locked"):
            self.assertEqual(lockguard.screen(), "locked")

    def test_a_look_that_never_ends_counts_as_unknown(self):
        lockguard._looks["deskbox"] = {"at": time.monotonic(), "over": threading.Event(), "screen": ""}
        with mock.patch.object(lockguard, "PROBE_SECONDS", 0.02):
            self.assertEqual(lockguard.screen(), "unknown")

    def test_a_fresh_answer_is_not_asked_for_again(self):
        lockguard._cache.update(at=time.monotonic(), screen="unlocked")
        with mock.patch.object(lockguard, "probe", side_effect=AssertionError):
            self.assertFalse(lockguard.ahead())


class TestServersLookedAt(unittest.TestCase):
    def test_a_turn_goes_by_what_is_known_and_the_idle_look_asks(self):
        url = "https://sparebox.example.com/mcp"
        with mock.patch.dict(t3link._reach, {url: (time.monotonic() - 120, True)}, clear=True), \
                mock.patch.object(t3link, "_probe", return_value=False) as probe, \
                mock.patch.object(t3link, "load", return_value={"sparebox": {"url": url}}), \
                mock.patch.object(t3link, "environments", return_value=["sparebox"]):
            self.assertEqual(t3link.live_urls([url]), {url})
            probe.assert_not_called()
            t3link.look_again()
            probe.assert_called_once()
            self.assertEqual(t3link.live_urls([url]), set())


class TestReadiness(unittest.TestCase):
    def test_a_desk_looks_at_its_lock_and_a_phone_does_not(self):
        with mock.patch.object(jev, "ready") as ask, mock.patch.object(lockguard, "ahead") as ahead, mock.patch.object(brains, "wake") as wake:
            readiness.ready()
            ahead.assert_not_called()
            readiness.ready(desk=True, host="deskbox")
            ahead.assert_called_once_with("deskbox")
        self.assertEqual((ask.call_count, wake.call_count), (2, 2))

    def test_nothing_it_does_can_fail_the_report(self):
        with mock.patch.object(jev, "ready", side_effect=RuntimeError):
            readiness.ready(desk=True)


if __name__ == "__main__":
    unittest.main()

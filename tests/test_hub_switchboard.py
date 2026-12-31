import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, db, mcp_server, settings
from hub.parts.t3 import t3link, watch
from hub.parts.t3 import store as t3store


def _iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(ts))


class DbCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))


class TestJudge(unittest.TestCase):
    def watch(self, state="open", created=None):
        return {"thread_id": "t", "env": "sparebox", "title": "x", "state": state, "created": created or time.time()}

    def test_running_thread_is_left_alone(self):
        data = {"thread": {"activeRunId": "run:1"}, "recentRuns": [{"status": "running"}]}
        self.assertEqual(watch.judge(self.watch(), data), (None, None))

    def test_finished_run_after_the_watch_is_done(self):
        now = time.time()
        data = {"thread": {"activeRunId": None}, "recentRuns": [{"status": "completed", "completedAt": _iso(now + 30)}]}
        state, what = watch.judge(self.watch(created=now), data)
        self.assertEqual(state, "done")
        self.assertIn("completed", what)

    def test_old_finished_run_is_not_news(self):
        now = time.time()
        data = {"thread": {"activeRunId": None}, "recentRuns": [{"status": "completed", "completedAt": _iso(now - 3600)}]}
        self.assertEqual(watch.judge(self.watch(created=now), data), (None, None))

    def test_pending_request_asks_once(self):
        data = {"thread": {"activeRunId": "run:1", "pendingRequestCount": 1}, "recentRuns": []}
        state, what = watch.judge(self.watch(), data)
        self.assertEqual(state, "asking")
        self.assertIn("pending request", what)
        self.assertEqual(watch.judge(self.watch(state="asking"), data), (None, None))


class TestWatchLoop(DbCase):
    def test_event_turn_is_delivered_and_closed(self):
        t3store.add_watch("t1", "sparebox", "timer app", "main")
        now = time.time()
        data = {"thread": {"activeRunId": None}, "recentRuns": [{"status": "completed", "completedAt": _iso(now + 5)}]}
        delivered = []

        async def deliver(text, watched):
            delivered.append((text, watched["thread_id"]))

        turn = brains.Turn(text="The timer app is done, sir.")
        with mock.patch.object(watch.t3link, "call_tool", return_value=data), \
                mock.patch.object(watch.brains, "ask", mock.AsyncMock(return_value=turn)) as ask:
            asyncio.run(watch.check_once(deliver))
        self.assertEqual(delivered, [("The timer app is done, sir.", "t1")])
        self.assertIn("[t3 event]", ask.call_args.args[1])
        self.assertEqual(t3store.open_watches(), [])


class FakeStream:
    def __init__(self, lines):
        self.lines = [json.dumps(line).encode() + b"\n" for line in lines]

    async def readline(self):
        return self.lines.pop(0) if self.lines else b""


class TestClaudeEvents(DbCase):
    def test_stream_json_turn_collects_text_steps_and_objects(self):
        session = brains.ClaudeSession("main")
        session.proc = mock.MagicMock()
        session.proc.stdout = FakeStream([
            {"type": "system", "subtype": "init", "session_id": "s-1"},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "mcp__t3-sparebox__t3_thread_launch", "input": {"title": "Timer app"}},
            ]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "c1", "name": "mcp__diablo__emit_object", "input": {"kind": "readout", "cells": []}},
                {"type": "tool_use", "id": "c2", "name": "mcp__diablo__emit_object", "input": {"kind": "readout", "title": "Asks first", "cells": []}},
                {"type": "tool_use", "id": "c3", "name": "mcp__diablo__emit_object", "input": {"kind": "readout", "title": "Failed", "cells": []}},
                {"type": "tool_use", "id": "c4", "name": "mcp__diablo__emit_object", "input": {"kind": "readout", "title": "No answer yet", "cells": []}},
            ]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "c1", "content": [{"type": "text", "text": "readout object shown in the ledger"}]},
                {"type": "tool_result", "tool_use_id": "c2", "content": "Not run yet: he has a card about it."},
                {"type": "tool_result", "tool_use_id": "c3", "is_error": True, "content": "readout object shown in the ledger"},
            ]}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "Started."}]}},
            {"type": "result", "subtype": "success", "result": "Started.", "total_cost_usd": 0.01},
        ])
        steps = []

        async def on_step(label):
            steps.append(label)

        result = brains.Turn()
        asyncio.run(session._read(result, on_step))
        self.assertEqual(result.text, "Started.")
        self.assertEqual(result.objects, [{"kind": "readout", "cells": []}])
        self.assertEqual(steps[0], "t3_thread_launch on sparebox: Timer app")
        self.assertEqual(settings.get("brain.session.claude.main"), "s-1")

    def test_context_size_is_read_from_the_last_call(self):
        session = brains.ClaudeSession("main", lane=True)
        session.proc = mock.MagicMock()
        session.proc.stdout = FakeStream([
            {"type": "assistant", "message": {"id": "m1", "usage": {"input_tokens": 3, "cache_read_input_tokens": 51000,
                                                                   "cache_creation_input_tokens": 400, "output_tokens": 20},
                                              "content": [{"type": "text", "text": "Done."}]}},
            {"type": "result", "subtype": "success", "result": "Done.", "total_cost_usd": 0.01,
             "usage": {"input_tokens": 3, "output_tokens": 20}},
        ])
        result = brains.Turn()
        asyncio.run(session._read(result, None))
        self.assertEqual(result.text, "Done.")
        self.assertEqual((result.tokens, session.tokens), (51403, 51403))

    def test_error_result_is_an_error(self):
        session = brains.ClaudeSession("main")
        session.proc = mock.MagicMock()
        session.proc.stdout = FakeStream([
            {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "usage limit reached"},
        ])
        result = brains.Turn()
        asyncio.run(session._read(result, None))
        self.assertIn("usage limit reached", result.error)


class FakeClaude:
    """A claude CLI in stream-json mode: echoes each user message it takes, then answers it.
    A background task it started finishes between turns, so it writes a turn of its own with
    nobody reading, the way a background Agent's notification does."""

    def __init__(self, replies, unprompted=None, replays=True):
        self.replies = list(replies)
        self.unprompted = unprompted
        self.replays = replays
        self.out = asyncio.Queue()
        self.returncode = None
        self.stdin = self
        self.stdout = self
        self.heard = []

    def write(self, data):
        message = json.loads(data)
        self.heard.append(message["message"]["content"])
        if self.replays and message.get("uuid"):
            self.emit({"type": "user", "uuid": message["uuid"], "isReplay": True, "message": message["message"]})
        reply = self.replies.pop(0)
        self.emit({"type": "assistant", "message": {"content": [{"type": "text", "text": reply}]}})
        self.emit({"type": "result", "subtype": "success", "result": reply, "total_cost_usd": 0.0})
        if self.unprompted:
            said, self.unprompted = self.unprompted, None
            self.emit({"type": "system", "subtype": "task_notification"})
            self.emit({"type": "system", "subtype": "init", "session_id": "s-1"})
            self.emit({"type": "assistant", "message": {"content": [{"type": "text", "text": said}]}})
            self.emit({"type": "result", "subtype": "success", "result": said, "total_cost_usd": 0.0})

    def emit(self, event):
        self.out.put_nowait(json.dumps(event).encode() + b"\n")

    async def drain(self):
        return None

    async def readline(self):
        return await self.out.get()


class TestRepliesStayWithTheirLine(DbCase):
    """A background task finishing between turns made the claude CLI run a turn of its own; its
    result sat unread, the next line read it as its answer, and every reply after that answered
    the line before (2026-12-09)."""

    def session(self, fake):
        session = brains.ClaudeSession("main")
        session.proc = fake
        session.warm = mock.AsyncMock(return_value=False)
        return session

    def test_each_reply_answers_its_own_line_after_an_unprompted_turn(self):
        fake = FakeClaude(["Checking prices. A kilo is 250 kroner.", "I will tell you when things fail.",
                           "Opened the link."], unprompted="The dictation fix is in.")
        session = self.session(fake)
        delivered = []
        with mock.patch.object(brains, "unprompted", lambda conv, persona, text, model: delivered.append(text)):
            async def run():
                return [await session.turn(line, "m", "medium") for line in
                        ("What does a kilo cost?", "Tell me when things fail.", "Open that link.")]
            turns = asyncio.run(run())
        self.assertEqual([t.text for t in turns],
                         ["Checking prices. A kilo is 250 kroner.", "I will tell you when things fail.", "Opened the link."])
        self.assertEqual(delivered, ["The dictation fix is in."])

    def test_spoken_sentences_are_only_the_turns_own(self):
        fake = FakeClaude(["First answer.", "Second answer."], unprompted="Background job done.")
        session = self.session(fake)
        said = []

        async def on_say(line):
            said.append(line)

        with mock.patch.object(brains, "unprompted", lambda *a: None):
            async def run():
                await session.turn("one", "m", "medium")
                said.clear()
                return await session.turn("two", "m", "medium", on_say=on_say)
            turn = asyncio.run(run())
        self.assertEqual(turn.text, "Second answer.")
        self.assertEqual(said, ["Second answer."])

    def test_an_error_before_the_echo_is_the_turns_own(self):
        session = brains.ClaudeSession("main")
        session.proc = mock.MagicMock()
        session.proc.stdout = FakeStream([
            {"type": "system", "subtype": "init", "session_id": "s-1"},
            {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "usage limit reached"},
        ])
        result = brains.Turn()
        with mock.patch.object(brains, "unprompted") as sent:
            asyncio.run(session._read(result, None, None, "u-1"))
        self.assertIn("usage limit reached", result.error)
        sent.assert_not_called()

    def test_a_turn_cut_off_mid_read_ends_the_process(self):
        fake = FakeClaude(["One. Two."])
        fake.kill = mock.Mock()
        session = self.session(fake)

        async def on_say(line):
            raise RuntimeError("the client went away")

        with self.assertRaises(RuntimeError):
            asyncio.run(session.turn("hi", "m", "medium", on_say=on_say))
        fake.kill.assert_called_once()

    def test_idle_drain_delivers_an_unprompted_turn_at_once(self):
        fake = FakeClaude(["Started."], unprompted="The background job finished.")
        session = self.session(fake)
        delivered = []
        with mock.patch.object(brains, "unprompted", lambda conv, persona, text, model: delivered.append(text)):
            async def run():
                await session.turn("start it", "m", "medium")
                await session.drain()
            asyncio.run(run())
        self.assertEqual(delivered, ["The background job finished."])
        self.assertTrue(fake.out.empty())


class TestPrefix(unittest.TestCase):
    def test_origin_and_notes(self):
        head = brains.prefix("telegram", ["a note"])
        self.assertTrue(head.startswith("[telegram, "))
        self.assertTrue(head.endswith("\na note"))


class TestT3Link(DbCase):
    def test_only_live_tokens_become_servers(self):
        store = Path(self.tmp.name) / "t3.json"
        with mock.patch.dict("os.environ", {"DIABLO_T3_TOKENS": str(store)}):
            t3link.save({
                "sparebox": {"url": "https://sparebox.x/mcp", "token": "a", "expires_at": time.time() + 999},
                "deskbox": {"url": "https://deskbox.x/mcp", "token": "b", "expires_at": time.time() - 1},
            })
            with mock.patch.object(t3link, "live_urls", side_effect=lambda urls: set(urls)):
                servers = t3link.mcp_servers()
            self.assertEqual(list(servers), ["t3-sparebox"])
            self.assertEqual(servers["t3-sparebox"]["headers"]["Authorization"], "Bearer a")
            self.assertEqual(store.stat().st_mode & 0o777, 0o600)

    def test_pairing_token_is_parsed(self):
        out = "Pairing with x.\n\nPairing URL: http://localhost:3773/pair#token=abc\nToken: abc123\nExpires: soon\n"
        done = mock.MagicMock(returncode=0, stdout=out, stderr="")
        with mock.patch.object(t3link.subprocess, "run", return_value=done):
            self.assertEqual(t3link.mint_pairing_code("sparebox"), "abc123")


class TestMcpServer(DbCase):
    def test_lists_house_tools_without_raw_shell(self):
        names = [tool["name"] for tool in mcp_server.tools()]
        for wanted in ("hue_light", "emit_object", "notify", "watch_t3_thread", "brain_search"):
            self.assertIn(wanted, names)
        for unwanted in ("run_shell", "start_task", "frontend_edit"):
            self.assertNotIn(unwanted, names)

    def test_watch_tool_records_the_thread(self):
        with mock.patch.dict("os.environ", {"DIABLO_CONVERSATION": "web-x"}):
            reply = mcp_server.handle({"method": "tools/call", "params": {
                "name": "watch_t3_thread", "arguments": {"environment": "sparebox", "thread_id": "t9", "title": "app"},
            }})
        self.assertFalse(reply["isError"])
        self.assertEqual(t3store.open_watches()[0]["conv"], "web-x")


if __name__ == "__main__":
    unittest.main()

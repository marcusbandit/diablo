import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import brains, charter, db, devices, server

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


class StreamCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)

    def stream(self, first, final, source="voice", stream=True):
        async def ask(conv, text, **kwargs):
            on_say = kwargs.get("on_say")
            if on_say and first:
                await on_say(first)
            return brains.Turn(text=final, backend="claude", first_text=first, said=[first] if on_say and first else [])

        with mock.patch.object(server.brains, "ask", side_effect=ask) as asked, mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=HEADERS,
                                        json={"text": "launch it", "source": source, "stream": stream})
        return response, asked

    def test_the_answer_streams_and_the_chat_keeps_only_the_answer(self):
        response, _ = self.stream("Done, the thread is running.", "Done, the thread is running. It runs in the background.")
        self.assertEqual(response.status_code, 200)
        self.assertIn("ndjson", response.headers["content-type"])
        lines = [json.loads(line) for line in response.text.splitlines() if line.strip()]
        self.assertEqual(lines[0], {"persona": lines[-1]["done"]["persona"]}, "the stream names who speaks before the first line")
        self.assertEqual(lines[1], {"say": "Done, the thread is running."})
        done = lines[-1]["done"]
        self.assertEqual(done["spoken_first"], "Done, the thread is running.")
        self.assertEqual(done["rest"], "It runs in the background.")
        self.assertEqual(done["reply"], "Done, the thread is running. It runs in the background.")
        self.assertEqual(db.get_message(done["id"])["text"], done["reply"])

    def test_an_answer_that_was_the_first_line_is_not_said_twice(self):
        response, _ = self.stream("It is half past nine.", "It is half past nine.")
        done = [json.loads(line) for line in response.text.splitlines() if line.strip()][-1]["done"]
        self.assertEqual(done["rest"], "")
        self.assertEqual(done["reply"], "It is half past nine.")

    def test_only_spoken_turns_get_the_early_line(self):
        response, asked = self.stream("On it.", "Done.", source="desktop", stream=False)
        self.assertNotIn("on_say", asked.call_args.kwargs)
        self.assertEqual(response.json()["reply"], "Done.")
        self.assertNotIn("spoken_first", response.json())

    def test_a_refused_request_comes_back_as_an_error_line(self):
        with mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=HEADERS,
                                        json={"text": "x", "source": "voice", "section": "nope", "stream": True})
        self.assertEqual(json.loads(response.text.splitlines()[-1]), {"error": {"status": 404, "detail": "no such section"}})


class FakeOut:
    def __init__(self, events):
        self.lines = [(json.dumps(e) + "\n").encode() for e in events]

    async def readline(self):
        return self.lines.pop(0) if self.lines else b""


class TestReader(unittest.TestCase):
    def test_only_the_text_after_the_last_tool_call_is_handed_over(self):
        events = [
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "Checking the weather."}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "WebSearch", "input": {"query": "weather"}}]}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "Sunny."}]}},
            {"type": "result", "result": "Sunny."},
        ]
        session = brains.ClaudeSession("test")
        session.proc = mock.Mock(stdout=FakeOut(events))
        result, heard = brains.Turn(), []

        async def on_say(text):
            heard.append((text, len(result.steps)))

        with mock.patch.object(brains.usage, "record_claude", return_value={}):
            asyncio.run(session._read(result, None, on_say))
        self.assertEqual(heard, [("Sunny.", 1)])
        self.assertEqual(result.first_text, "Checking the weather.")
        self.assertGreater(result.first_text_at, 0)
        self.assertEqual(result.text, "Sunny.")


class TestCharter(unittest.TestCase):
    def test_the_charter_says_only_the_final_message_is_spoken(self):
        text = charter.charter()
        self.assertIn("the hub acknowledges his request aloud for you the moment he stops speaking", text)
        self.assertIn("Only your final message, the one after your last tool call, is spoken", text)
        self.assertIn("write nothing before a tool call, never acknowledge", text)
        self.assertNotIn("first say in one short line what you are checking", text)
        self.assertNotIn("beat of acknowledgement", text)
        self.assertNotIn("\u2014", text)
        self.assertNotIn("\u2013", text)

    def test_the_charter_carries_the_speed_rules(self):
        text = charter.charter()
        for rule in ("never announce a plan", "in one turn, so they run together", "as few calls as you can",
                     "instead of taking a screenshot first", "with no recap"):
            self.assertIn(rule, text)


if __name__ == "__main__":
    unittest.main()

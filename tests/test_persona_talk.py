"""Diablo and Milim talking to each other: the other one answers from her own brain, nothing reaches
Alex, both keep the talk, and the loop guards hold."""

import asyncio
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, doors, charter, db, mcp_server, personas, rolling, talk, threads


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db.init(os.path.join(self.tmp.name, "hub.db"))
        talk._active.clear()
        talk._rounds.clear()
        talk._recent.clear()

    def tearDown(self):
        self.tmp.cleanup()


def answering(reply):
    calls = []

    async def run(conv, caller, callee, text):
        calls.append((conv, caller, callee, text))
        return reply, ""

    return run, calls


class TestExchange(Case):
    def test_the_other_one_answers_and_both_keep_it(self):
        run, calls = answering("Sushi, he loved it.")
        out = asyncio.run(talk.exchange("main", "diablo", "What did he eat tonight?", "t1", run=run))
        self.assertEqual(out, {"reply": "Sushi, he loved it.", "from": "milim"})
        self.assertEqual(calls, [("main", "diablo", "milim", "What did he eat tonight?")])
        his = "\n".join(talk.lines("diablo"))
        hers = "\n".join(talk.lines("milim"))
        self.assertIn("you said to Milim \"What did he eat tonight?\"; Milim answered \"Sushi, he loved it.\"", his)
        self.assertIn("Diablo said to you \"What did he eat tonight?\"; you answered \"Sushi, he loved it.\"", hers)

    def test_the_one_answering_cannot_ask_back(self):
        nested = {}

        async def run(conv, caller, callee, text):
            nested["out"] = await talk.exchange(conv, callee, "And you?", "t9")
            return "Fine.", ""

        out = asyncio.run(talk.exchange("main", "diablo", "How are you?", "t1", run=run))
        self.assertEqual(out["reply"], "Fine.")
        self.assertIn("Diablo is talking to you right now", nested["out"]["refused"])
        self.assertEqual(len(talk.talks()), 1)

    def test_one_turn_sends_at_most_rounds(self):
        run, calls = answering("Yes.")
        for _ in range(talk.ROUNDS):
            self.assertIn("reply", asyncio.run(talk.exchange("main", "milim", "Ready?", "turn-a", run=run)))
        refused = asyncio.run(talk.exchange("main", "milim", "Ready?", "turn-a", run=run))
        self.assertIn("the most one turn may send", refused["refused"])
        self.assertIn("reply", asyncio.run(talk.exchange("main", "milim", "Ready?", "turn-b", run=run)))
        self.assertEqual(len(calls), talk.ROUNDS + 1)

    def test_a_conversation_has_a_rate_cap(self):
        run, calls = answering("Yes.")
        now = 1000.0
        for i in range(talk.RATE[0]):
            asyncio.run(talk.exchange("main", "diablo", "Ping", f"t{i}", run=run, now=now + i))
        refused = asyncio.run(talk.exchange("main", "milim", "Pong", "tx", run=run, now=now + 20))
        self.assertIn("That is enough for now", refused["refused"])
        later = asyncio.run(talk.exchange("main", "milim", "Pong", "ty", run=run, now=now + talk.RATE[1] + 30))
        self.assertIn("reply", later)

    def test_a_failed_answer_is_an_error_and_releases_the_lock(self):
        async def run(conv, caller, callee, text):
            raise RuntimeError("claude is gone")

        out = asyncio.run(talk.exchange("main", "diablo", "Hello", "t1", run=run))
        self.assertEqual(out["from"], "milim")
        self.assertIn("claude is gone", out["error"])
        self.assertEqual(talk._active, {})
        self.assertIn("did not answer", "\n".join(talk.lines("diablo")))

    def test_empty_or_unknown(self):
        self.assertIn("refused", asyncio.run(talk.exchange("main", "diablo", "  ")))
        self.assertIn("refused", asyncio.run(talk.exchange("main", "raphael", "hi")))


class TestBrainTurn(Case):
    def test_it_runs_in_a_fork_of_her_own_session_and_says_nothing_aloud(self):
        seen = {}

        async def side(conv, text, images, on_step, decision=None, on_say=None, origin="", message_id=None, persona=None, under=None, recap=None, writes=True):
            seen.update(conv=conv, text=text, on_say=on_say, origin=origin, persona=persona, writes=writes)
            return SimpleNamespace(text="Of course.", error="")

        with mock.patch.object(brains, "run_side", side), mock.patch.object(brains, "backend", return_value="claude"):
            reply, error = asyncio.run(brains.persona_turn("main", "diablo", "milim", "Remind him at nine?"))
        self.assertEqual((reply, error), ("Of course.", ""))
        self.assertFalse(seen["writes"])
        self.assertEqual(seen["persona"], "milim")
        self.assertIsNone(seen["on_say"])
        self.assertFalse(doors.spoken(seen["origin"]))
        self.assertIn("a message from Diablo", seen["text"])
        self.assertIn("Do not call talk_to_diablo", seen["text"])
        self.assertTrue(seen["text"].endswith("Remind him at nine?"))


class TestOtherBackends(Case):
    def test_only_the_claude_brain_can_answer(self):
        with mock.patch.object(brains, "backend", return_value="api"), \
                mock.patch.object(brains, "run_api") as api:
            reply, error = asyncio.run(brains.persona_turn("main", "diablo", "milim", "Hi"))
        self.assertEqual(reply, "")
        self.assertIn("claude brain", error)
        api.assert_not_called()


class TestTools(Case):
    def listed(self, who):
        with mock.patch.dict(os.environ, {"DIABLO_PERSONA": who}):
            return {tool["name"] for tool in mcp_server.tools()}

    def test_each_one_has_the_tool_for_the_other(self):
        self.assertIn("talk_to_milim", self.listed("diablo"))
        self.assertNotIn("talk_to_diablo", self.listed("diablo"))
        self.assertIn("talk_to_diablo", self.listed("milim"))
        self.assertNotIn("talk_to_milim", self.listed("milim"))

    def test_the_tool_asks_the_hub_and_hands_back_her_answer(self):
        sent = {}

        def post(url, headers=None, json=None, timeout=None):
            sent.update(url=url, json=json)
            return SimpleNamespace(status_code=200, json=lambda: {"reply": "On it.", "from": "milim"})

        with mock.patch.dict(os.environ, {"DIABLO_PERSONA": "diablo", "DIABLO_CONVERSATION": "main"}):
            out = mcp_server.talk_to("talk_to_milim", {"message": "Dim the lights for him?"}, post=post)
            wrong = mcp_server.talk_to("talk_to_diablo", {"message": "hi"}, post=post)
        self.assertEqual(out, "Milim answered: On it.")
        self.assertTrue(sent["url"].endswith("/v1/personas/talk"))
        self.assertEqual(sent["json"]["persona"], "diablo")
        self.assertEqual(sent["json"]["text"], "Dim the lights for him?")
        self.assertIn("not yours", wrong)

    def test_a_refusal_reaches_the_caller_as_is(self):
        def post(url, headers=None, json=None, timeout=None):
            return SimpleNamespace(status_code=200, json=lambda: {"refused": "You are answering Diablo right now."})

        with mock.patch.dict(os.environ, {"DIABLO_PERSONA": "milim"}):
            self.assertEqual(mcp_server.talk_to("talk_to_diablo", {"message": "And you?"}, post=post),
                             "You are answering Diablo right now.")


class TestHistory(Case):
    def test_the_bracket_carries_the_talks_to_both(self):
        talk.record("milim", "Did you merge the fix?", "Yes, an hour ago.", now=time.time() - 60)
        his = rolling.block(persona="diablo", rows=[])
        hers = rolling.block(persona="milim", rows=[])
        self.assertIn("Your recent talks with Milim", his)
        self.assertIn("Milim said to you \"Did you merge the fix?\"", his)
        self.assertIn("Your recent talks with Diablo", hers)
        self.assertIn("you said to Diablo \"Did you merge the fix?\"; Diablo answered \"Yes, an hour ago.\"", hers)

    def test_old_talks_leave_the_bracket_but_thread_history_finds_them(self):
        talk.record("diablo", "Which pizza place did he like?", "The one by the station.", now=time.time() - 3 * 86400)
        self.assertIsNone(rolling.block(persona="diablo", rows=[]))
        found = threads.history("what did you and Milim talk about", persona="diablo")
        self.assertIn("you said to Milim \"Which pizza place did he like?\"", found)
        self.assertIn("station", threads.history("pizza", persona="milim"))

    def test_thread_history_finds_an_older_talk_by_its_words_even_when_she_is_named(self):
        now = time.time()
        talk.record("diablo", "Which pizza place did he like?", "The one by the station.", now=now - 600)
        for i in range(6):
            talk.record("milim", f"Lights at {i}?", "Done.", now=now - 500 + i)
        found = talk.search("what did Milim say about the pizza place", "diablo")
        self.assertEqual(len(found), 1)
        self.assertIn("pizza", found[0])
        newest = talk.search("what did you and Milim talk about", "diablo")
        self.assertEqual(len(newest), 4)
        self.assertIn("Lights at 5?", newest[0])
        self.assertEqual(talk.search("groceries", "diablo"), [])

    def test_the_log_keeps_the_newest(self):
        for i in range(talk.KEEP + 5):
            talk.record("diablo", f"line {i}", "ok")
        kept = talk.talks()
        self.assertEqual(len(kept), talk.KEEP)
        self.assertEqual(kept[-1]["said"], f"line {talk.KEEP + 4}")


class TestCharter(unittest.TestCase):
    def test_each_charter_names_its_own_tool(self):
        self.assertIn("talk_to_milim", charter.CHARTER)
        self.assertNotIn("talk_to_diablo", charter.CHARTER)
        self.assertIn("talk_to_diablo", charter.MILIM_CHARTER)
        self.assertNotIn("talk_to_milim", charter.MILIM_CHARTER)
        for text in (charter.CHARTER, charter.MILIM_CHARTER):
            self.assertNotIn("\u2014", text)
            self.assertNotIn("\u2013", text)


if __name__ == "__main__":
    unittest.main()

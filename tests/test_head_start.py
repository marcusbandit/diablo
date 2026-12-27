"""A turn that begins before he is known to be done (hub/headstart.py): what he hears of it when he was, and that nothing is
left of it when he was not. Every line here is invented."""

import asyncio
import contextlib
import json
import re
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hub import begun, brains, db, devices, events, followup, headstart, liveturns, lockguard, outside, personas, questions, rolling, sections, server, settings
from test_followup import OPEN, Case as Chat

LINE = "How tall is the example tower?"
MORE = "How tall is the example tower in feet?"
REPLY = "It is ninety metres tall."
HUB = {"master": True}


class FakeClaude:
    """The claude CLI as it was measured (2.1.353): it echoes a line when it takes it, ends a turn on an interrupt, and takes a
    line out of the conversation again on a rewind."""

    def __init__(self, reply=REPLY, tool=None, rewinds=True, slow_echo=False):
        self.reply, self.tool, self.rewinds = reply, tool, rewinds
        self.held = []
        self.inbox, self.out = asyncio.Queue(), asyncio.Queue()
        self.echoes, self.go = asyncio.Event(), asyncio.Event()
        self.go.set()
        if not slow_echo:
            self.echoes.set()
        self.used = []
        self.interrupts = 0
        self.returncode, self.stdin, self.stdout, self.stderr = None, self, self, None
        self.turn = None
        self.task = asyncio.create_task(self.run())

    def write(self, data):
        event = json.loads(data)
        request = event.get("request") or {}
        if event["type"] == "user":
            self.inbox.put_nowait(event)
        elif request.get("subtype") == "interrupt":
            self.interrupts += 1
            self.answer(event)
            if self.turn is not None:
                self.turn.cancel()
        elif request.get("subtype") == "rewind_conversation":
            at = next((n for n, each in enumerate(self.held) if each["uuid"] == request["target_message_uuid"]), None)
            if at is not None and self.rewinds:
                del self.held[at:]
            self.answer(event, rewound=at is not None and self.rewinds)
        else:
            self.answer(event)

    def answer(self, event, **response):
        self.emit(type="control_response", response={"subtype": "success", "request_id": event["request_id"], "response": response})

    async def drain(self):
        pass

    async def readline(self):
        return await self.out.get()

    def emit(self, **event):
        self.out.put_nowait((json.dumps(event) + "\n").encode())

    async def run(self):
        while True:
            message = await self.inbox.get()
            await self.echoes.wait()
            self.held.append({"uuid": message["uuid"], "text": message["message"]["content"]})
            self.emit(type="user", uuid=message["uuid"], isReplay=True, message=message["message"])
            self.turn = asyncio.create_task(self.think())
            try:
                await self.turn
            except asyncio.CancelledError:
                self.emit(type="result", subtype="error_during_execution", is_error=True, result="")
            self.turn = None

    async def think(self):
        if self.tool:
            name, arguments = self.tool
            self.emit(type="assistant", message={"content": [{"type": "tool_use", "name": name, "input": arguments}]})

            def use():
                self.used.append((name, bool(lockguard.refusal(name, "main", "test", arguments))))

            await asyncio.to_thread(use)
        self.emit(type="stream_event", event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": self.reply}})
        await self.go.wait()
        self.emit(type="stream_event", event={"type": "message_delta", "delta": {"stop_reason": "end_turn"}})
        self.emit(type="assistant", message={"content": [{"type": "text", "text": self.reply}], "usage": {"input_tokens": 1000}})
        self.emit(type="result", result=self.reply)

    def kill(self):
        self.returncode = -9
        self.task.cancel()
        self.out.put_nowait(b"")

    async def wait(self):
        return self.returncode


class Ahead(Chat):
    def setUp(self):
        super().setUp()
        for store in (begun.starts, headstart._dropped, headstart.counts, headstart._settled):
            store.clear()
            self.addCleanup(store.clear)
        self.seen = []
        for where in (events, server):
            patch = mock.patch.object(where, "publish", side_effect=self.seen.append)
            patch.start()
            self.addCleanup(patch.stop)

    def claude(self, cli):
        async def warm(session, model, effort_level, switch=True):
            session.proc = cli
            session.session_id = session.session_id or settings.get(brains.session_key("claude", session.key)) or "session-1"
            return False

        return mock.patch.object(brains.ClaudeSession, "warm", warm)

    @contextlib.asynccontextmanager
    async def begun(self, text=LINE, client_id="c1", gone=None, **body):
        """One line sent before he is known to be done: what its stream has given so far, and the task that reads it."""
        got = []
        body = server.ChatIn(**{"text": text, "source": "voice", "client_id": client_id, "stream": True, "tentative": True, "unsaid": [], **body})

        async def read():
            async for line in server.chat_lines(body, HUB, gone):
                got.append(json.loads(line))

        task = asyncio.create_task(read())
        try:
            yield got, task
        except BaseException:
            await self.settle(False, body.client_id)
            raise
        finally:
            await asyncio.wait_for(task, 5)
        await self.until(lambda: not brains.busy("main"))

    async def until(self, what, seconds=5):
        for _ in range(int(seconds / 0.01)):
            if what():
                return
            await asyncio.sleep(0.01)
        self.fail("it never came to that")

    async def settle(self, keep, client_id="c1", **more):
        return (await server.settle_line(server.SettleLineIn(client_id=client_id, keep=keep, **more), HUB))["state"]

    def nothing_left(self):
        self.assertEqual(db.get_messages(10), [])
        self.assertEqual(self.seen, [])
        self.assertFalse(brains.busy("main"))
        self.assertEqual(brains.running_said["main"], [])


def said(got):
    return [line["say"] for line in got if "say" in line]


class TestKept(Ahead):
    def test_the_answer_is_there_before_he_is_known_to_be_done(self):
        async def run():
            cli = FakeClaude()
            with self.claude(cli):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    self.assertEqual([next(iter(line)) for line in got], ["persona", "brain", "say"])
                    self.nothing_but_the_session(got)
                    self.assertEqual(await self.settle(True, text="How tall is the example tower"), "kept")
                    await asyncio.wait_for(task, 5)
            return cli, got

        cli, got = asyncio.run(run())
        self.assertEqual(said(got), [REPLY], "nothing is said twice")
        done = got[-1]["done"]
        self.assertEqual((done["reply"], done["rest"], done["spoken_first"]), (REPLY, "", REPLY))
        self.assertEqual([(m["role"], m["text"]) for m in db.get_messages(10)], [("user", LINE), ("assistant", REPLY)])
        self.assertEqual(len(cli.held), 1, "the model is asked once")
        timing = done["timing"]
        self.assertGreater(timing["settled_ms"], timing["said_ms"])
        self.assertLessEqual(0, timing["hub_start_ms"])
        self.assertFalse(brains.busy("main"))
        self.assertEqual(headstart.report()["taken_over"], 1)
        self.assertFalse(lockguard.armed("main")["restricted"])

    def nothing_but_the_session(self, got):
        self.assertEqual(db.get_messages(10), [])
        self.assertEqual(self.seen, [])

    def test_it_is_sent_what_an_ordinary_turn_would_have_sent(self):
        settings.set_setting("voice.vibes", "off")

        async def run():
            ahead, plain = FakeClaude(), FakeClaude()
            with self.claude(ahead):
                async with self.begun(where=["Meals"]) as (got, task):
                    await self.until(lambda: said(got))
                    await self.settle(True)
            brains._sessions.clear()
            for message in db.get_messages(10):
                db.delete_message(message["id"])
            brains.context._answered.clear()
            brains.context._events.clear()
            with self.claude(plain):
                body = server.ChatIn(text=LINE, source="voice", client_id="c2", stream=True, unsaid=[], where=["Meals"])
                [line async for line in server.chat_lines(body, HUB)]
            return ahead.held[0]["text"], plain.held[0]["text"]

        ahead, plain = (re.sub(r"\b\d\d:\d\d\]", "]", text) for text in asyncio.run(run()))
        self.assertEqual(ahead, plain)
        self.assertIn("Meals", ahead)

    def test_a_settle_before_the_model_answered_is_an_ordinary_turn_too(self):
        async def run():
            cli = FakeClaude()
            cli.go.clear()
            with self.claude(cli):
                async with self.begun() as (got, task):
                    await self.until(lambda: cli.held)
                    self.assertEqual(await self.settle(True), "kept")
                    cli.go.set()
            return cli, got

        cli, got = asyncio.run(run())
        self.assertEqual(got[-1]["done"]["reply"], REPLY)
        self.assertEqual(len(cli.held), 1)

    def test_a_settle_that_comes_at_once_asks_the_model_once(self):
        async def run():
            cli = FakeClaude()
            with self.claude(cli):
                async with self.begun() as (got, task):
                    await self.until(lambda: begun.starts)
                    self.assertEqual(await self.settle(True), "kept")
            return cli, got

        cli, got = asyncio.run(run())
        self.assertEqual(got[-1]["done"]["reply"], REPLY)
        self.assertEqual(len(cli.held), 1)
        self.assertEqual([line for line in got if "persona" in line], [{"persona": "diablo", **{k: v for k, v in got[0].items() if k == "voice"}}])

    def test_jev_reads_the_line_once(self):
        async def run():
            with self.claude(FakeClaude()):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    await self.settle(True)

        asyncio.run(run())
        self.assertEqual(brains.jev_answer.call_count, 1)

    def test_off_it_waits_for_the_settle_and_then_answers(self):
        settings.set_setting("headstart.enabled", "off")

        async def run():
            cli = FakeClaude()
            with self.claude(cli):
                async with self.begun() as (got, task):
                    await asyncio.sleep(0.1)
                    self.assertEqual((got, cli.held), ([], []))
                    self.assertEqual(await self.settle(True), "kept")
            return got

        self.assertEqual(asyncio.run(run())[-1]["done"]["reply"], REPLY)


class TestAPhone(Ahead):
    def test_a_line_said_into_a_phone_is_answered_sentence_by_sentence(self):
        reply = "It is ninety metres tall. It was built in three years. A lift goes to the top."

        async def run(**body):
            with self.claude(FakeClaude(reply=reply)):
                body = server.ChatIn(text=LINE, source="phone", client_id=f"p{len(db.get_messages(9))}", stream=True, **body)
                return [json.loads(line) async for line in server.chat_lines(body, {"device": {"id": 3, "name": "pocket", "kind": "phone"}})]

        spoken = asyncio.run(run(input="voice"))
        self.assertEqual(" ".join(said(spoken)), reply)
        self.assertEqual([next(iter(line)) for line in spoken], ["persona", "brain", "say", "say", "say", "done"])
        self.assertEqual((spoken[-1]["done"]["reply"], spoken[-1]["done"]["rest"]), (reply, ""))
        brains._sessions.clear()
        typed = asyncio.run(run(input="typed"))
        self.assertEqual(said(typed), [])
        self.assertNotIn("rest", typed[-1]["done"])

    def test_it_gets_a_head_start_too(self):
        async def run():
            with self.claude(FakeClaude()):
                async with self.begun(source="phone", input="voice", unsaid=None) as (got, task):
                    await self.until(lambda: said(got))
                    self.assertEqual((db.get_messages(10), self.seen), ([], []))
                    self.assertEqual(await self.settle(True), "kept")
            return got

        got = asyncio.run(run())
        self.assertEqual((said(got), got[-1]["done"]["reply"]), ([REPLY], REPLY))


class TestDropped(Ahead):
    def drop(self, cli_of, when, how, **body):
        async def run():
            cli = cli_of()
            with self.claude(cli):
                async with self.begun(**body) as (got, task):
                    await self.until(lambda: when(cli, got))
                    state = await how()
                self.nothing_left()
                first = [dict(each) for each in cli.held]
                cli.echoes.set()
                cli.go.set()
                cli.tool = None
                body2 = server.ChatIn(text=MORE, source="voice", client_id="c2", stream=True, unsaid=[])
                after = [json.loads(line) async for line in server.chat_lines(body2, HUB)]
            return state, got, first, cli, after

        return asyncio.run(run())

    def test_nothing_is_left_of_a_line_he_went_on_with(self):
        state, got, first, cli, after = self.drop(FakeClaude, lambda cli, got: said(got), lambda: self.settle(False))
        self.assertEqual(state, "dropped")
        self.assertEqual(got[-1], {"dropped": True})
        self.assertEqual(first, [], "the session does not know it either")
        self.assertIn(MORE, cli.held[0]["text"])
        self.assertNotIn(LINE, cli.held[0]["text"])
        self.assertEqual(after[-1]["done"]["reply"], REPLY)
        report = headstart.report()
        self.assertEqual((report["dropped"], report["dropped_answers"], report["dropped_tokens"], report["not_taken_back"]), (1, 1, 1000, 0))

    def test_a_model_still_at_work_is_stopped(self):
        def working():
            cli = FakeClaude()
            cli.go.clear()
            return cli

        _, _, first, cli, after = self.drop(working, lambda cli, got: cli.held, lambda: self.settle(False))
        self.assertEqual((first, cli.interrupts), ([], 1))
        self.assertEqual(after[-1]["done"]["reply"], REPLY)

    def test_a_line_the_cli_has_not_taken_yet_is_stopped_when_it_does(self):
        async def run():
            cli = FakeClaude(slow_echo=True)
            cli.go.clear()
            with self.claude(cli):
                async with self.begun() as (got, task):
                    await self.until(lambda: not cli.inbox.empty() or brains._sessions.get("main") and brains._sessions["main"].busy)
                    await self.settle(False)
                    await asyncio.sleep(0.05)
                    self.assertEqual(cli.interrupts, 0)
                    cli.echoes.set()
            return cli

        cli = asyncio.run(run())
        self.assertEqual((cli.held, cli.interrupts), ([], 1))
        self.nothing_left()

    def test_other_words_in_the_end_make_it_gone(self):
        state, got, first, _, _ = self.drop(FakeClaude, lambda cli, got: said(got), lambda: self.settle(True, text=MORE))
        self.assertEqual((state, got[-1], first), ("gone", {"dropped": True}, []))

    async def nothing(self):
        return None

    def test_a_client_that_hung_up_leaves_nothing(self):
        async def hung_up():
            return len(brains._sessions) > 0

        with mock.patch.object(headstart, "LOOK_S", 0.05):
            _, _, first, _, _ = self.drop(FakeClaude, lambda cli, got: got and "dropped" in got[-1], self.nothing, gone=hung_up)
        self.assertEqual(first, [])

    def test_a_client_that_never_settles_leaves_nothing(self):
        with mock.patch.object(headstart, "SETTLE_S", 0.3):
            _, _, first, _, _ = self.drop(FakeClaude, lambda cli, got: got and "dropped" in got[-1], self.nothing)
        self.assertEqual(first, [])

    def test_a_session_that_cannot_take_it_back_is_told(self):
        _, _, first, cli, _ = self.drop(lambda: FakeClaude(rewinds=False), lambda cli, got: said(got), lambda: self.settle(False))
        self.assertEqual(len(first), 1)
        self.assertIn("It does not count", cli.held[1]["text"])
        self.assertEqual(headstart.report()["not_taken_back"], 1)

    def test_a_settle_for_no_start_is_gone(self):
        self.assertEqual(asyncio.run(self.settle(True, client_id="nobody")), "gone")

    def test_only_the_client_that_sent_it_settles_it(self):
        async def run():
            with self.claude(FakeClaude()):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    other = await server.settle_line(server.SettleLineIn(client_id="c1", keep=True), {"device": {"id": 7}})
                    await self.settle(False)
            return other

        self.assertEqual(asyncio.run(run()), {"state": "gone"})

    def test_his_own_line_from_elsewhere_never_waits_for_it(self):
        async def run():
            cli = FakeClaude()
            with self.claude(cli):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    body = server.ChatIn(text=MORE, source="fleet", client_id="t1")
                    out = await asyncio.wait_for(server.chat(body, HUB), 5)
                    self.assertEqual(await self.settle(True), "gone")
            return got, out, cli

        got, out, cli = asyncio.run(run())
        self.assertEqual((got[-1], out["reply"]), ({"dropped": True}, REPLY))
        self.assertEqual(len(cli.held), 1)


class TestTheConversationIsNeverHeld(Ahead):
    """A start holds the conversation, so whatever becomes of it, it lets go."""

    def an_earlier_line(self):
        """One he said at the desk just before, still worked on beside while the conversation itself is free."""
        place = devices.origin_for(HUB, "voice", server.voice_host(HUB, None), None)
        return followup.begin("main", "What is the weather like?", personas.DIABLO, place=place)

    async def answered(self, client_id="c9"):
        body = server.ChatIn(text=MORE, source="fleet", client_id=client_id)
        return (await asyncio.wait_for(server.chat(body, HUB), 5))["reply"]

    def test_no_model_begins_while_a_line_before_it_is_worked_on(self):
        async def run():
            cli = FakeClaude()
            with self.claude(cli):
                earlier = self.an_earlier_line()
                async with self.begun() as (got, task):
                    await self.until(lambda: begun.starts and next(iter(begun.starts.values())).task.done())
                    self.assertEqual((cli.held, brains.busy("main")), ([], False))
                    self.assertEqual(await self.settle(True), "kept")
                    await asyncio.sleep(0.05)
                    followup.end(earlier)
                self.assertEqual(await self.answered(), REPLY)
            return cli, got

        cli, got = asyncio.run(run())
        self.assertEqual((got[-1]["done"]["reply"], said(got), len(cli.held)), (REPLY, [REPLY], 2))

    def test_one_that_came_since_makes_it_gone(self):
        async def run():
            with self.claude(FakeClaude()):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    earlier = self.an_earlier_line()
                    state = await self.settle(True)
                followup.end(earlier)
                self.assertEqual(await self.answered(), REPLY)
            return state, got

        state, got = asyncio.run(run())
        self.assertEqual((state, got[-1]), ("gone", {"dropped": True}))

    def kept_but_not_taken_over(self, between):
        """between: what happens after the settle, which the turn then finds."""
        async def run():
            cli = FakeClaude()
            with self.claude(cli):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    state = await self.settle(True)
                    left = between()
                    await asyncio.sleep(0.05)
                    if left is not None:
                        followup.end(left)
                    await asyncio.wait_for(task, 5)
                self.assertEqual(await self.answered(), REPLY)
            return state, got, cli

        return asyncio.run(run())

    def heard_once(self, state, got, reply=REPLY):
        """What was said of the start is all he hears, and it is what the chat holds."""
        done = got[-1]["done"]
        self.assertEqual((state, " ".join(said(got)), done["reply"], done["rest"]), ("kept", reply, reply, ""))
        self.assertTrue(done["spoken_first"])
        self.assertEqual([each["text"] for each in db.get_messages(10)].count(LINE), 1)
        self.assertEqual(followup.lines, {})

    def test_a_kept_turn_that_answers_by_itself_gets_the_conversation(self):
        def refuses(start, persona):
            start.over.set()
            return False

        with mock.patch.object(headstart.Start, "claims", refuses):
            state, got, cli = self.kept_but_not_taken_over(lambda: None)
        self.heard_once(state, got)
        self.assertEqual((len(cli.held), headstart.report()["taken_over"]), (2, 0))
        self.assertIn("already heard", cli.held[0]["text"])

    def test_a_line_that_comes_right_after_the_settle_changes_nothing(self):
        state, got, cli = self.kept_but_not_taken_over(self.an_earlier_line)
        self.heard_once(state, got)
        self.assertEqual((len(cli.held), headstart.report()["taken_over"]), (2, 1))

    def test_a_line_after_the_kept_one_finds_it_before_its_turn_begins(self):
        long = "It is ninety metres tall. A stair goes up inside. It opens at nine. It closes at five."

        async def run():
            cli = FakeClaude(long)
            cli.go.clear()
            with self.claude(cli):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    state = await self.settle(True)
                    self.assertEqual([each.said for each in followup.lines["main"]], [LINE])
                    second = asyncio.create_task(self.say(MORE, "c2"))
                    await self.until(lambda: len(followup.lines["main"]) == 2)
                    self.assertEqual(followup.earlier(followup.lines["main"][1]).said, LINE)
                    cli.go.set()
                    await asyncio.wait_for(task, 5)
                later = await asyncio.wait_for(second, 5)
            return state, got, later

        state, got, later = asyncio.run(run())
        self.heard_once(state, got, long)
        self.assertEqual(" ".join(said(later)), long)

    def test_nothing_else_takes_a_line_whose_answer_is_being_said(self):
        async def a_part(line):
            return {"reply": "Something else.", "backend": "example"}

        turned = mock.patch.object(brains, "turn_backend", return_value="api")
        taken = mock.patch.object(server.hisline, "answer", a_part)
        asked = mock.patch.object(server.answering_mod, "match", side_effect=AssertionError("no question is his line's any more"))

        def between():
            for patch in (turned, taken, asked):
                patch.start()
                self.addCleanup(patch.stop)

        async def run():
            cli = FakeClaude()
            with self.claude(cli):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    state = await self.settle(True)
                    between()
                    await asyncio.wait_for(task, 5)
            return state, got

        self.heard_once(*asyncio.run(run()))

    def test_one_that_comes_while_the_settle_is_looked_at_makes_it_gone(self):
        came = []

        def stands(start):
            came.append(self.an_earlier_line())
            return True

        async def run():
            with self.claude(FakeClaude()):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    with mock.patch.object(headstart, "stands", stands):
                        state = await self.settle(True)
                followup.end(came[0])
            return state, got

        state, got = asyncio.run(run())
        self.assertEqual((state, got[-1]), ("gone", {"dropped": True}))
        self.assertEqual(followup.lines, {})

    def test_a_kept_line_whose_turn_never_comes_is_not_waited_for(self):
        async def run():
            with self.claude(FakeClaude()):
                with mock.patch.object(server, "run_chat", side_effect=server.HTTPException(status_code=409, detail="no")):
                    async with self.begun() as (got, task):
                        await self.until(lambda: said(got))
                        state = await self.settle(True)
                        line = followup.lines["main"][0]
                self.assertEqual(await self.answered(), REPLY)
            return state, got, line

        state, got, line = asyncio.run(run())
        self.assertEqual((state, got[-1]["error"]["status"]), ("kept", 409))
        self.assertTrue(line.over.is_set() and line.replied.is_set())
        self.assertEqual(followup.lines, {})

    def test_a_kept_turn_that_fails_lets_go(self):
        with mock.patch.object(brains, "pick_tier", side_effect=[brains.pick_tier("main", LINE, None, "voice", None, tentative=True), RuntimeError("no"), None]):
            state, got, _ = self.kept_but_not_taken_over(lambda: None)
        self.assertEqual((state, got[-1]["error"]["status"]), ("kept", 502))

    def test_a_turn_for_other_words_never_takes_its_answer(self):
        async def run():
            with self.claude(FakeClaude()):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    start = next(iter(begun.starts.values()))
                    begun.CURRENT.set(start)
                    start.settle("kept")
                    turn = await asyncio.wait_for(brains.ask("main", MORE, origin="fleet"), 5)
                    self.assertTrue(start.task.done())
                    begun.CURRENT.set(None)
            return turn

        self.assertEqual(asyncio.run(run()).text, REPLY)
        self.assertEqual(headstart.report()["taken_over"], 0)

    def test_a_line_already_on_its_way_never_waits_for_a_start_that_came_first(self):
        async def run():
            cli = FakeClaude()
            slow = asyncio.Event()
            read_line = brains.read_line

            async def reading(conv, text, *args, **kwargs):
                if text == MORE:
                    await slow.wait()
                return await read_line(conv, text, *args, **kwargs)

            with self.claude(cli), mock.patch.object(brains, "read_line", reading):
                own = asyncio.create_task(server.chat(server.ChatIn(text=MORE, source="fleet", client_id="t1"), HUB))
                await asyncio.sleep(0.05)
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    slow.set()
                    reply = (await asyncio.wait_for(own, 3))["reply"]
                    self.assertEqual(await self.settle(True), "gone")
            return reply

        self.assertEqual(asyncio.run(run()), REPLY)


class TestTheSettle(Ahead):
    def test_the_same_question_gets_the_same_answer(self):
        async def run():
            states = []
            with self.claude(FakeClaude()):
                for client_id, asked in (("c1", (True, True, False)), ("c2", (False, False, True))):
                    async with self.begun(client_id=client_id) as (got, task):
                        await self.until(lambda: said(got))
                        states.append([await self.settle(keep, client_id) for keep in asked])
                    states[-1].append(await self.settle(asked[0], client_id))
                other = await server.settle_line(server.SettleLineIn(client_id="c1", keep=True), {"device": {"id": 7}})
                with mock.patch.object(headstart, "SETTLED_S", 0):
                    late = await self.settle(True)
            return states, other["state"], late

        states, other, late = asyncio.run(run())
        self.assertEqual(states, [["kept", "kept", "kept", "kept"], ["dropped", "dropped", "gone", "dropped"]])
        self.assertEqual((other, late), ("gone", "gone"))
        self.assertEqual(len(db.get_messages(10)), 2)

    def test_another_persona_than_it_was_begun_for_makes_it_gone(self):
        async def run():
            with self.claude(FakeClaude()):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    with mock.patch.object(questions, "answer_persona", return_value=personas.MILIM):
                        state = await self.settle(True)
            return state, got

        state, got = asyncio.run(run())
        self.assertEqual((state, got[-1]), ("gone", {"dropped": True}))
        self.nothing_left()

    def test_a_kept_line_is_answered_by_the_one_who_began(self):
        async def run():
            with self.claude(FakeClaude()):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    state = await self.settle(True)
                    with mock.patch.object(questions, "answer_persona", return_value=personas.MILIM):
                        await asyncio.wait_for(task, 5)
            return state, got

        state, got = asyncio.run(run())
        self.assertEqual((state, said(got), got[-1]["done"]["persona"]), ("kept", [REPLY], personas.DIABLO))


class TestWhatStaysInTheSession(Ahead):
    """A line that could not be taken back is explained to the model in the next message it reads, and in no later one."""

    NOTE = "It does not count"

    async def dropped(self, cli, client_id):
        async with self.begun(client_id=client_id) as (got, task):
            await self.until(lambda: said(got))
            await self.settle(False, client_id)

    async def line(self, text, client_id):
        body = server.ChatIn(text=text, source="voice", client_id=client_id, stream=True, unsaid=[])
        return [json.loads(line) async for line in server.chat_lines(body, HUB)]

    def test_the_note_outlasts_a_start_that_read_it_and_was_dropped_too(self):
        async def run():
            cli = FakeClaude(rewinds=False)
            with self.claude(cli):
                await self.dropped(cli, "c1")
                cli.rewinds = True
                await self.dropped(cli, "c2")
                self.assertEqual(len(cli.held), 1, "the second one is gone again")
                await self.line(MORE, "c3")
                await self.line("And how wide is it?", "c4")
            return cli

        cli = asyncio.run(run())
        self.assertEqual([self.NOTE in each["text"] for each in cli.held], [False, True, False])

    def test_the_note_outlasts_the_hub(self):
        async def run():
            cli = FakeClaude(rewinds=False)
            with self.claude(cli):
                await self.dropped(cli, "c1")
                brains._sessions.clear()
                await self.line(MORE, "c2")
            return cli

        self.assertIn(self.NOTE, asyncio.run(run()).held[1]["text"])

    def test_a_start_under_way_when_the_hub_stops_is_explained(self):
        async def before():
            cli = FakeClaude()
            cli.go.clear()
            with self.claude(cli):
                body = server.ChatIn(text=LINE, source="voice", client_id="c1", stream=True, tentative=True, unsaid=[])
                lines = server.chat_lines(body, HUB)
                await anext(lines)
                await self.until(lambda: brains._sessions.get("main") and brains._sessions["main"].taken)
                kept = {key: settings.get(key) for key in (brains.leftover_key("main"), brains.session_key("claude", "main"))}
                await self.settle(False)
                await self.until(lambda: not brains.busy("main"))
            return kept

        async def after():
            cli = FakeClaude()
            with self.claude(cli):
                await self.line(MORE, "c2")
                await self.line("And how wide is it?", "c3")
            return cli

        kept = asyncio.run(before())
        self.assertFalse(settings.get(brains.leftover_key("main")), "taken back, so nothing is left to explain")
        for key, value in kept.items():
            settings.set_setting(key, value)
        for store in (brains._sessions, brains._locks, brains.in_front):
            store.clear()
        self.assertEqual([self.NOTE in each["text"] for each in asyncio.run(after()).held], [True, False])

    def test_a_kept_line_needs_no_note(self):
        async def run():
            cli = FakeClaude()
            with self.claude(cli):
                async with self.begun() as (got, task):
                    await self.until(lambda: said(got))
                    await self.settle(True)
                await self.line(MORE, "c2")
            return cli

        self.assertNotIn(self.NOTE, asyncio.run(run()).held[1]["text"])


class TestNothingHappensYet(Ahead):
    def with_tool(self, name, arguments, keep):
        async def run():
            cli = FakeClaude(tool=(name, arguments))
            with self.claude(cli):
                async with self.begun() as (got, task):
                    await self.until(lambda: cli.held)
                    await asyncio.sleep(0.2)
                    early = list(cli.used)
                    self.nothing_seen(got)
                    await self.settle(keep)
                await self.until(lambda: cli.used)
            return early, cli.used, got

        return asyncio.run(run())

    def nothing_seen(self, got):
        self.assertEqual([line for line in got if "step" in line], [])
        self.assertEqual(self.seen, [])

    def test_a_tool_that_acts_waits_for_the_settle(self):
        early, used, got = self.with_tool("mcp__diablo__set_light", {}, True)
        self.assertEqual((early, used), ([], [("mcp__diablo__set_light", False)]))
        self.assertTrue([line for line in got if "step" in line], "its step shows once it is his line")

    def test_it_never_runs_when_the_line_was_dropped(self):
        early, used, _ = self.with_tool("Bash", {"command": "true"}, False)
        self.assertEqual((early, used), ([], [("Bash", True)]))
        self.nothing_left()

    def test_a_lookup_runs_at_once(self):
        early, _, _ = self.with_tool("mcp__diablo__now", {}, True)
        self.assertEqual(early, [("mcp__diablo__now", False)])

    def test_what_it_read_from_outside_counts_for_the_kept_turn_and_not_after_a_drop(self):
        for keep, left in ((True, ["a mail of alex@example.com"]), (False, [])):
            outside.path("main").unlink(missing_ok=True)

            async def run():
                cli = FakeClaude()
                with self.claude(cli):
                    async with self.begun(client_id=f"c{keep}") as (_, task):
                        await self.until(lambda: cli.held)
                        outside.mark("main", "a mail of alex@example.com")
                        await self.settle(keep, client_id=f"c{keep}")
                        await asyncio.wait_for(task, 5)

            asyncio.run(run())
            self.assertEqual(outside.marks("main"), left)

    def test_what_a_tool_of_somebody_else_does_is_not_known(self):
        self.assertFalse(lockguard.looks("mcp__elsewhere__now"))
        self.assertFalse(lockguard.looks("WebFetch"))
        for name in ("notify", "ask_user", "show_on_screen", "open_settings"):
            self.assertFalse(lockguard.looks(f"mcp__diablo__{name}"), name)

    def test_the_hook_of_the_session_waits_too(self):
        before = lockguard.hold("main", OPEN, "s1")
        import io
        call = json.dumps({"tool_name": "Bash", "tool_input": {"command": "true"}})
        out = {}

        def hook(name):
            out[name] = lockguard.hook("main", io.StringIO(call), io.StringIO())

        first = threading.Thread(target=hook, args=("kept",))
        first.start()
        time.sleep(0.1)
        self.assertEqual(out, {})
        lockguard.arm("main", OPEN, start="s1")
        first.join(2)
        lockguard.hold("main", OPEN, "s2")
        second = threading.Thread(target=hook, args=("dropped",))
        second.start()
        time.sleep(0.1)
        self.assertTrue(lockguard.put_back("main", before, "s2"))
        second.join(2)
        self.assertEqual(out, {"kept": 0, "dropped": 2}, "the turn before it was free, and still the call does not run")

    def test_a_start_never_loosens_a_turn_armed_since(self):
        before = lockguard.hold("main", OPEN, "s1")
        lockguard.arm("main", lockguard.Guard(kind="voice", screen="locked", restricted=True, origin="voice"))
        self.assertFalse(lockguard.put_back("main", before, "s1"))
        self.assertTrue(lockguard.armed("main")["restricted"])

    def test_a_locked_desk_gets_no_head_start(self):
        shut = lockguard.Guard(kind="voice", screen="locked", restricted=True, origin="voice")
        self.no_model_before_the_settle(mock.patch.object(brains.lockguard, "for_turn", return_value=shut))

    def no_model_before_the_settle(self, *patches, **body):
        async def run():
            cli = FakeClaude()
            with contextlib.ExitStack() as stack:
                for patch in patches:
                    stack.enter_context(patch)
                with self.claude(cli):
                    async with self.begun(**body) as (got, task):
                        await self.until(lambda: begun.starts)
                        await self.until(lambda: next(iter(begun.starts.values())).task.done())
                        self.assertEqual(cli.held, [])
                        self.assertEqual(self.seen, [])
                        self.assertEqual(await self.settle(True), "kept")
            return got

        got = asyncio.run(run())
        self.assertIn("reply", got[-1]["done"])
        return got

    def test_a_line_that_may_answer_an_open_question_waits(self):
        questions.ask("main", {"question": "Shall I book the example table?", "options": ["Yes, book the table", "No, don't book it"]})
        self.seen.clear()
        self.no_model_before_the_settle(text="Yes please.")

    def test_a_plain_order_is_carried_out_only_after_the_settle(self):
        ran = []

        async def quick(*args):
            ran.append(time.time())
            return brains.Turn(text="Done, sir.", backend="direct")

        class Order:
            first = True

        with mock.patch.object(headstart.quick, "of", return_value=Order()), mock.patch.object(brains, "run_quick", quick):
            got = self.no_model_before_the_settle(text="Lights off.")
        self.assertEqual((got[-1]["done"]["reply"], len(ran)), ("Done, sir.", 1))

    def test_past_the_cap_the_line_is_only_read(self):
        headstart._dropped.extend([time.time()] * 20)
        self.no_model_before_the_settle()
        headstart._dropped.clear()
        settings.set_setting("limits.claude", json.dumps({"windows": {"five_hour": {"utilization": 0.9, "resetsAt": time.time() + 60}}}))
        self.assertEqual(headstart.held_back(), "a plan window is nearly used up")
        settings.set_setting("limits.claude", json.dumps({"windows": {"five_hour": {"utilization": 0.9, "resetsAt": time.time() - 60}}}))
        self.assertEqual(headstart.held_back(), "")


if __name__ == "__main__":
    unittest.main()

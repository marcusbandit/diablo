"""A line said while the one before it is worked on, or right after its answer, never makes him hear the
same thing twice (hub/followup.py). Every conversation here is invented."""

import asyncio
import contextlib
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, context, cutoffs, db, devices, duty, followup, heard, intro, learn, lockguard, personas, questions, rolling, route, server
from hub.parts.standby import standby
from voice import burst, ears, timeline

D, M = personas.DIABLO, personas.MILIM
FIRST = "Book the example table for Friday."
SECOND = "No, I meant Saturday."
OTHER = "How tall is the example tower?"
SEPARATE = {"after": "separate", "after_confidence": 0.95}
OPEN = lockguard.Guard(kind="voice", screen="unlocked", origin="voice")


class FakeClaude:
    """The claude CLI as it was measured (2.1.346): it echoes a line when it reads it, which for one
    written mid turn is after the next tool result, or as a turn of its own once the turn has ended."""

    def __init__(self, answer, tool=True, fails=False):
        self.answer, self.tool, self.fails = answer, tool, fails
        self.inbox, self.out = asyncio.Queue(), asyncio.Queue()
        self.working, self.work = asyncio.Event(), asyncio.Event()
        self.writing, self.written = asyncio.Event(), asyncio.Event()
        self.written.set()
        self.read, self.did = [], []
        self.returncode, self.stdin, self.stdout, self.stderr = None, self, self, None
        self.task = asyncio.create_task(self.run())

    def write(self, data):
        self.inbox.put_nowait(json.loads(data))

    async def drain(self):
        pass

    async def readline(self):
        return await self.out.get()

    def emit(self, **event):
        self.out.put_nowait((json.dumps(event) + "\n").encode())

    def echo(self, message):
        self.read.append(message["message"]["content"])
        self.emit(type="user", uuid=message["uuid"], isReplay=True, message=message["message"])
        return message["message"]["content"]

    async def run(self):
        while True:
            lines = [self.echo(await self.inbox.get())]
            if self.tool:
                self.tool = False
                self.emit(type="assistant", message={"content": [{"type": "tool_use", "name": "book_table", "input": {}}]})
                self.working.set()
                await self.work.wait()
                self.did.append("booked")
                while not self.inbox.empty():
                    lines.append(self.echo(self.inbox.get_nowait()))
            if self.fails:
                self.emit(type="result", subtype="error_during_execution", is_error=True, result="the example service is down")
                continue
            self.writing.set()
            await self.written.wait()
            text = self.answer(lines)
            self.emit(type="stream_event", event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}})
            self.emit(type="stream_event", event={"type": "message_delta", "delta": {"stop_reason": "end_turn"}})
            self.emit(type="result", result=text)

    def kill(self):
        self.returncode = -9
        self.task.cancel()
        self.out.put_nowait(b"")

    async def wait(self):
        return self.returncode


def asked(lines):
    """The answer of the fake: what it was asked, so a test sees which lines it covers."""
    said = [line.rsplit("\n", 1)[-1] for line in lines]
    return "Booked for Saturday." if SECOND in said else f"Answer to {said[-1]}"


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        db.init(str(folder / "diablo.db"))
        for key, value in (("brain.backend", "claude"), ("threads.enabled", "off"), ("voice.intro", "off"), ("packs.enabled", "off")):
            db.set_setting(key, value)
        for store in (brains._sessions, brains._locks, brains._side, brains.in_front, brains.running_said, followup.lines,
                      context._events, context._answered):
            store.clear()
            self.addCleanup(store.clear)
        duty.now = standby._state = {"state": "mirror"}
        self.jev = None
        self.guards = {}
        config = {"hub_token": "test-token"}
        for patch in (mock.patch.object(server, "get_config", return_value=config),
                      mock.patch.object(devices, "get_config", return_value=config),
                      mock.patch.object(duty, "get_config", return_value=config),
                      mock.patch.object(context, "STATE", folder / "context.json"),
                      mock.patch.object(brains, "STATE", folder), mock.patch.object(lockguard, "STATE", folder),
                      mock.patch.object(route, "LOG", folder / "route.jsonl"),
                      mock.patch.object(brains, "jev_answer", side_effect=lambda *a, **k: self.jev),
                      mock.patch.object(brains.usage, "record_claude", return_value={}),
                      mock.patch.object(learn, "after_turn"), mock.patch.object(rolling, "fold_soon"),
                      mock.patch.object(brains, "fallback_allowed", return_value=False),
                      mock.patch.object(brains.lockguard, "for_turn", side_effect=lambda origin: self.guards.get(origin, OPEN)),
                      mock.patch.object(server, "publish")):
            patch.start()
            self.addCleanup(patch.stop)

    def claude(self, cli):
        """Every session of the hub talks to this fake process."""
        async def warm(session, model, effort_level, switch=True):
            session.proc = cli
            return False

        return mock.patch.object(brains.ClaudeSession, "warm", warm)

    async def say(self, text, client_id, unsaid=(), persona=None, continues=""):
        """One spoken line through the streamed chat. The lines of its stream, the last one the answer."""
        body = server.ChatIn(text=text, source="voice", client_id=client_id, stream=True, persona=persona, continues=continues,
                             unsaid=None if unsaid is None else list(unsaid))
        return [json.loads(line) async for line in server.chat_lines(body, {"master": True})]

    @staticmethod
    def aloud(lines):
        """Everything the stream of one line gives the voice, in order."""
        done = lines[-1]["done"]
        said = [line["say"] for line in lines if "say" in line]
        rest = done.get("rest", "") if done.get("spoken_first") else done["reply"]
        return said + ([rest] if rest else [])

    async def both(self, cli, during, after=None):
        """FIRST, then SECOND at the moment during(cli) says; then the work goes on."""
        one = asyncio.create_task(self.say(FIRST, "c1"))
        await asyncio.wait_for(during(cli).wait(), 5)
        two = asyncio.create_task(self.say(SECOND, "c2"))
        for _ in range(200):
            if not cli.inbox.empty():
                break
            await asyncio.sleep(0.01)
        if after:
            await after(cli)
        cli.work.set()
        cli.written.set()
        return await asyncio.wait_for(asyncio.gather(one, two), 10)


class TestWhileItWorks(Case):
    def test_a_correction_during_the_work_gets_one_answer_for_both(self):
        async def run():
            cli = FakeClaude(asked)
            with self.claude(cli):
                return cli, await self.both(cli, lambda c: c.working)

        cli, (one, two) = asyncio.run(run())
        self.assertEqual(self.aloud(one) + self.aloud(two), ["Booked for Saturday."])
        self.assertEqual(cli.did, ["booked"], "the work of the first line is done once")
        self.assertEqual(len(cli.read), 2)
        self.assertIn(f'while you were still working on "{FIRST}"', cli.read[1])
        self.assertIn("Give one final answer", cli.read[1])
        rows = db.get_messages(10)
        self.assertEqual([(m["role"], m["text"]) for m in rows],
                         [("user", FIRST), ("user", SECOND), ("assistant", "Booked for Saturday.")])
        self.assertEqual(rows[1]["meta"]["answered_by"], rows[2]["id"])
        self.assertEqual(two[-1]["done"]["answered_by"], rows[2]["id"])
        self.assertEqual([step["step"] for step in rows[2]["meta"]["steps"]], ["book_table"], "what was done stays with the answer")

    def test_the_rest_of_a_line_joins_it_whatever_jev_says_and_runs_no_quick_path(self):
        rest = "Close the example window when you are done."
        self.jev = SEPARATE

        async def run():
            cli = FakeClaude(lambda lines: f"One answer to {len(lines)} lines.")
            with self.claude(cli):
                one = asyncio.create_task(self.say(FIRST, "c1"))
                await asyncio.wait_for(cli.working.wait(), 5)
                two = asyncio.create_task(self.say(rest, "c2", continues="c1"))
                while cli.inbox.empty():
                    await asyncio.sleep(0.01)
                cli.work.set()
                return cli, await asyncio.wait_for(asyncio.gather(one, two), 10)

        with mock.patch.object(server.answering_mod, "match") as match:
            match.return_value = (None, None)
            cli, (one, two) = asyncio.run(run())
        self.assertEqual(match.call_count, 1, "the rest of a line answers no open question")
        self.assertEqual(self.aloud(one) + self.aloud(two), ["One answer to 2 lines."])
        self.assertIn("talked straight on", cli.read[1])
        self.assertEqual(brains.jev_answer.call_count, 1)

    def test_the_rest_of_a_line_takes_over_an_answer_not_said_yet(self):
        async def run():
            cli = FakeClaude(asked, tool=False)
            with self.claude(cli):
                await self.say(FIRST, "c1")
                return cli, await self.say(SECOND, "c2", unsaid=["c1"], continues="c1")

        self.jev = SEPARATE
        cli, two = asyncio.run(run())
        self.assertIn(["c1"], [line["covers"] for line in two if "covers" in line])
        self.assertIn("talked straight on", cli.read[1])

    def test_the_rest_of_a_line_answers_the_question_its_first_half_got(self):
        """"Which table shall I book?" is not said yet when he says which one."""
        async def run():
            cli = FakeClaude(asked, tool=False)
            with self.claude(cli):
                await self.say(FIRST, "c1")
                reply = db.by_client_id("c1", server.sections.MAIN_ID)[1]
                question = questions.ask("main", {"question": "Which table shall I book?", "options": ["Window", "Garden"]})
                db.change_message_meta(reply["id"], lambda meta: {**meta, "objects": [questions.public(question)]})
                return question, cli, await self.say(SECOND, "c2", unsaid=["c1"], continues="c1")

        question, cli, two = asyncio.run(run())
        self.assertIn(["c1"], [line["covers"] for line in two if "covers" in line])
        self.assertIn("talked straight on", cli.read[1])
        self.assertEqual(questions.get(question["id"])["state"], "cancelled")

    def test_a_question_to_another_line_is_still_asked(self):
        reply = {"id": 2, "meta": {"client_id": "c1", "objects": [{"kind": "question", "id": "q1"}]}}
        with mock.patch.object(followup.db, "by_client_id", return_value=(None, reply)):
            self.assertEqual(followup.unsaid_rows(["c1"], D, "main"), [])
            self.assertEqual(followup.unsaid_rows(["c1"], D, "main", "c0"), [])
            self.assertEqual(len(followup.unsaid_rows(["c1"], D, "main", "c1")), 1)

    def test_he_goes_on_from_the_line_he_said_and_no_other(self):
        long_one = followup.begin("main", FIRST, D, 1)
        short_one = followup.begin("main", OTHER, D, 2)
        rest = followup.begin("main", SECOND, D, 3)
        with mock.patch.object(followup.db, "get_message", return_value=None):
            self.assertEqual(followup.goes_on(rest, 1), (long_one, []))
            followup.end(short_one)
            pairs = [({"id": 9, "text": "x"}, {"id": 10}), ({"id": 2, "text": OTHER}, {"id": 11})]
            self.assertEqual(followup.goes_on(rest, 2, pairs), (None, pairs[1:]))
            self.assertEqual(followup.goes_on(rest, None, pairs), (None, []))
        with mock.patch.object(followup.db, "get_message", return_value={"meta": {"answered_by": 10}}):
            self.assertEqual(followup.goes_on(rest, 5, pairs), (None, pairs[:1]))

    def test_a_correction_while_the_answer_is_written_holds_that_answer_back(self):
        async def run():
            cli = FakeClaude(asked, tool=False)
            cli.written.clear()
            with self.claude(cli):
                return cli, await self.both(cli, lambda c: c.writing)

        cli, (one, two) = asyncio.run(run())
        self.assertEqual(self.aloud(one) + self.aloud(two), ["Booked for Saturday."])
        self.assertEqual([m["text"] for m in db.get_messages(10) if m["role"] == "assistant"], ["Booked for Saturday."])

    def test_the_next_turn_reads_the_two_lines_as_one_answered_turn(self):
        async def run():
            cli = FakeClaude(asked)
            with self.claude(cli):
                await self.both(cli, lambda c: c.working)

        asyncio.run(run())
        context._answered.clear()
        turns = context.turns()
        self.assertEqual(len(turns), 1)
        self.assertIn(FIRST, turns[0]["said"])
        self.assertIn(SECOND, turns[0]["said"])
        self.assertEqual(turns[0]["reply"], "Booked for Saturday.")
        self.assertNotIn("no answer is recorded", rolling.block())

    def test_a_turn_that_fails_leaves_the_second_line_a_turn_of_its_own(self):
        async def run():
            cli = FakeClaude(asked, fails=True)

            with self.claude(cli):
                return cli, await self.both(cli, lambda c: c.working)

        cli, (one, two) = asyncio.run(run())
        self.assertIn("example service is down", one[-1]["done"]["reply"])
        self.assertNotIn("answered_by", two[-1]["done"])
        self.assertEqual(len(cli.read), 3, "the second line is asked again in its own turn")
        self.assertNotIn("which failed", cli.read[1])
        self.assertIn("never do it twice", cli.read[2])
        self.assertEqual(cli.did, ["booked"])

    def test_a_turn_that_runs_out_of_time_leaves_the_second_line_a_turn_of_its_own(self):
        async def run():
            first, second = FakeClaude(asked), FakeClaude(asked, tool=False)

            async def warm(session, model, effort_level, switch=True):
                session.proc = second if first.returncode is not None else first
                return False

            with mock.patch.object(brains.ClaudeSession, "warm", warm), mock.patch.object(brains, "TURN_SECONDS", 0.5):
                one = asyncio.create_task(self.say(FIRST, "c1"))
                await asyncio.wait_for(first.working.wait(), 5)
                two = asyncio.create_task(self.say(SECOND, "c2"))
                return await asyncio.wait_for(asyncio.gather(one, two), 10)

        one, two = asyncio.run(run())
        self.assertIn("minutes and was stopped", one[-1]["done"]["reply"])
        self.assertEqual(two[-1]["done"]["reply"], "Booked for Saturday.")

    def test_a_line_from_another_device_never_joins(self):
        desk = followup.begin("main", FIRST, D, place="voice on desk")
        phone = followup.begin("main", SECOND, D, place="phone on pocket")
        self.assertIsNone(followup.earlier(phone))
        self.assertFalse(followup.others(phone))
        hers = followup.begin("main", OTHER, "milim", place="voice on desk")
        self.assertFalse(followup.others(hers), "a line to him takes no quick line from her")
        self.assertEqual(followup.working_on(phone), [FIRST])
        self.assertIs(followup.earlier(followup.begin("main", OTHER, D, place="voice on desk")), desk)

    def test_an_unsaid_answer_is_not_covered_after_a_long_wait_on_the_turn(self):
        async def run():
            cli = FakeClaude(asked, fails=True)
            with self.claude(cli), mock.patch.object(followup, "COVER_WITHIN_S", 0.3):
                one = asyncio.create_task(self.say(FIRST, "c1"))
                await asyncio.wait_for(cli.working.wait(), 5)
                user = db.add_message("voice", "user", OTHER, {"section": "diablo", "client_id": "c0", "persona": D})
                db.add_message("voice", "assistant", "Ninety metres.", {"section": "diablo", "client_id": "c0", "persona": D})
                self.assertTrue(followup.unsaid_rows(["c0"], D, "diablo") and user)
                two = asyncio.create_task(self.say(SECOND, "c2", unsaid=["c0"]))
                await asyncio.sleep(0.5)
                cli.work.set()
                return await asyncio.wait_for(asyncio.gather(one, two), 10)

        _, two = asyncio.run(run())
        self.assertNotIn("c0", [client for line in two for client in line.get("covers", [])])

    def test_answering_again_asks_both_lines(self):
        async def run():
            cli = FakeClaude(asked)
            with self.claude(cli):
                await self.both(cli, lambda c: c.working)
                reply = db.get_messages(1)[0]
                body = server.ChatIn(text=SECOND, source="app", client_id="c9", regenerates=reply["id"])
                return cli, reply, await server.run_chat(body, {"master": True})

        cli, reply, _ = asyncio.run(run())
        self.assertIn(f"{FIRST}\n{SECOND}", cli.read[-1])
        self.assertEqual(db.get_messages(1)[0]["meta"]["question"], server.asked_before(reply, "diablo")["id"])
        self.assertEqual(server.asked_before(reply, "diablo")["text"], FIRST)

    def test_a_line_the_failed_turn_never_read_is_taken_back_from_the_cli(self):
        async def run():
            first, second = FakeClaude(asked, tool=False, fails=True), FakeClaude(asked, tool=False)
            first.task.cancel()

            async def warm(session, model, effort_level, switch=True):
                session.proc = second if first.returncode is not None else first
                return False

            with mock.patch.object(brains.ClaudeSession, "warm", warm):
                one = asyncio.create_task(self.say(FIRST, "c1"))
                first.echo(await first.inbox.get())
                two = asyncio.create_task(self.say(SECOND, "c2"))
                while first.inbox.empty():
                    await asyncio.sleep(0.01)
                first.emit(type="result", subtype="error_during_execution", is_error=True, result="down")
                return first, second, await asyncio.wait_for(asyncio.gather(one, two), 10)

        first, second, (one, two) = asyncio.run(run())
        self.assertEqual(first.returncode, -9, "left alive it would run the line a second time")
        self.assertEqual(len(second.read), 1)
        self.assertNotIn("which failed", second.read[0])
        self.assertEqual(two[-1]["done"]["reply"], "Booked for Saturday.")

    def test_three_lines_in_a_row_still_get_one_answer(self):
        async def run():
            cli = FakeClaude(asked)
            with self.claude(cli):
                one = asyncio.create_task(self.say(FIRST, "c1"))
                await asyncio.wait_for(cli.working.wait(), 5)
                more = [asyncio.create_task(self.say(text, client)) for text, client in ((SECOND, "c2"), ("And by the window.", "c3"))]
                while cli.inbox.qsize() < 2:
                    await asyncio.sleep(0.01)
                cli.work.set()
                return cli, await asyncio.wait_for(asyncio.gather(one, *more), 5)

        cli, streams = asyncio.run(run())
        self.assertEqual([text for lines in streams for text in self.aloud(lines)], ["Booked for Saturday."])
        self.assertEqual(len(cli.read), 3)
        reply = db.get_messages(1)[0]["id"]
        self.assertEqual([lines[-1]["done"].get("answered_by") for lines in streams], [None, reply, reply])

    def test_an_answer_written_before_the_second_line_failed_is_kept(self):
        async def run():
            def answer(lines):
                cli.fails = True
                return "Booked for Friday."

            cli = FakeClaude(answer, tool=False)
            cli.written.clear()
            with self.claude(cli):
                return await self.both(cli, lambda c: c.writing)

        one, two = asyncio.run(run())
        self.assertEqual(one[-1]["done"]["reply"], "Booked for Friday.")
        self.assertNotIn("answered_by", two[-1]["done"])
        self.assertIn({"covers": ["c1"]}, two, "the ears hold the first answer for the second turn, which failed")
        self.assertIn("example service is down", two[-1]["done"]["reply"])
        self.assertTrue(two[-1]["done"]["failed"])

    def test_stopping_the_work_stops_both(self):
        async def run():
            cli = FakeClaude(asked)

            async def stop(_):
                self.assertTrue(await brains.stop("main"))

            with self.claude(cli):
                return cli, await self.both(cli, lambda c: c.working, stop)

        cli, (one, two) = asyncio.run(run())
        self.assertEqual([lines[-1]["done"]["reply"] for lines in (one, two)], ["That failed: stopped"] * 2)
        self.assertEqual(len(cli.read), 1)

    def test_a_retry_of_the_second_line_is_not_run_again(self):
        async def run():
            cli = FakeClaude(asked)
            with self.claude(cli):
                await self.both(cli, lambda c: c.working)
                return cli, await self.say(SECOND, "c2")

        cli, again = asyncio.run(run())
        self.assertEqual(len(cli.read), 2)
        self.assertEqual((again[-1]["done"]["reply"], again[-1]["done"]["answered_by"]), ("", db.get_messages(1)[0]["id"]))

    def test_a_line_under_other_lock_limits_never_joins(self):
        async def run():
            cli = FakeClaude(asked)
            locked = lockguard.Guard(kind="voice", screen="locked", restricted=True, origin="voice")
            with self.claude(cli):
                one = asyncio.create_task(self.say(FIRST, "c1"))
                await asyncio.wait_for(cli.working.wait(), 5)
                with mock.patch.object(brains.lockguard, "for_turn", return_value=locked):
                    two = asyncio.create_task(self.say(SECOND, "c2"))
                    await asyncio.sleep(0.4)
                    self.assertTrue(cli.inbox.empty())
                    cli.work.set()
                    return await asyncio.wait_for(asyncio.gather(one, two), 10)

        one, two = asyncio.run(run())
        self.assertEqual(one[-1]["done"]["reply"], f"Answer to {FIRST}")
        self.assertNotIn("answered_by", two[-1]["done"])
        self.assertFalse(any("covers" in line for line in two))


class TestWhatHeHeard(Case):
    def row(self, number, text, **meta):
        return {"id": number, "role": "assistant", "source": "voice", "text": text, "ts": 100.0, "meta": {"persona": D, **meta}}

    def test_a_cancelled_turn_is_not_told_as_an_answer_he_hears(self):
        rows = [self.row(1, "The table is booked.", aloud={"state": "all"}), self.row(2, "That failed: stopped", stopped=True)]
        note = followup.heard_note(D, now=110.0, rows=rows)
        self.assertIn("The table is booked.", note)
        self.assertNotIn("stopped", note)

    def test_an_answer_cut_off_and_then_read_to_the_end_is_heard_in_full(self):
        reply = self.row(1, "One. Two. Three.", aloud={"state": "all"}, cut_off={"heard": ["One."], "cut_in": "Two."})
        self.assertIn("he heard all of it", followup.heard_words(reply))
        reply["meta"]["aloud"] = {"state": "cut"}
        self.assertIn("never heard the rest", followup.heard_words(reply))


class TestUnrelated(Case):
    def test_it_runs_beside_with_a_full_answer_and_the_first_one_stays_whole(self):
        async def run():
            cli, seen = FakeClaude(asked), []

            async def beside(conv, text, images, on_step, decision=None, on_say=None, **more):
                seen.append(text)
                await on_say("It is ninety metres tall.")
                return brains.Turn(text="It is ninety metres tall.", backend="claude", said=["It is ninety metres tall."])

            with self.claude(cli), mock.patch.object(brains, "run_side", beside):
                one = asyncio.create_task(self.say(FIRST, "c1"))
                await asyncio.wait_for(cli.working.wait(), 5)
                self.jev = SEPARATE
                two = await asyncio.wait_for(self.say(OTHER, "c2"), 5)
                self.assertFalse(one.done())
                cli.work.set()
                return cli, seen, await asyncio.wait_for(one, 5), two

        cli, seen, one, two = asyncio.run(run())
        self.assertEqual(self.aloud(one), [f"Answer to {FIRST}"])
        self.assertEqual(self.aloud(two), ["It is ninety metres tall."])
        self.assertEqual(len(cli.read), 1)
        self.assertIn(f'still working on "{FIRST}"', seen[0])
        self.assertIn("Answer only his new line", seen[0])

    def test_his_line_to_the_other_persona_never_joins(self):
        mine = followup.begin("main", FIRST, D)
        hers = followup.begin("main", SECOND, M)
        third = followup.begin("main", OTHER, D)
        self.assertIsNone(followup.earlier(hers))
        self.assertIs(followup.earlier(third), mine)
        for line in (mine, hers, third):
            followup.end(line)
        self.assertFalse(followup.lines)


class TestAfterTheAnswer(Case):
    def answered(self, text="The table is booked for Friday at seven. Parking is behind the house.", client="c1", **meta):
        db.add_message("voice", "user", FIRST, {"section": "diablo", "client_id": client, "persona": D})
        return db.add_message("voice", "assistant", text, {"section": "diablo", "client_id": client, "persona": D, "backend": "claude", **meta})

    def follow_up(self, text=SECOND, unsaid=()):
        async def run():
            cli = FakeClaude(asked, tool=False)
            with self.claude(cli):
                lines = await self.say(text, "c2", unsaid)
            return cli.read[0], lines

        return asyncio.run(run())

    def test_a_follow_up_is_told_what_he_heard_and_says_only_what_is_new(self):
        reply = self.answered()
        heard.note(["all of it"], True, client_id="c1", state="all")
        told, lines = self.follow_up()
        self.assertIn('he heard all of it: "The table is booked for Friday at seven. Parking is behind the house."', told)
        self.assertIn("say only what is new or different", told)
        self.assertNotIn("covers", json.dumps(lines))
        self.assertEqual(followup.last_spoken(D)["id"], lines[-1]["done"]["id"])
        self.assertGreater(lines[-1]["done"]["id"], reply)

    def test_one_he_cut_off_is_quoted_up_to_where_he_stopped_it(self):
        self.answered()
        cutoffs.note("c1", ["The table is booked for Friday at seven."], "Parking is behind")
        told, _ = self.follow_up()
        note = next(line for line in told.split("\n") if line.startswith("(Your last answer"))
        self.assertIn('he heard "The table is booked for Friday at seven." and stopped you in the middle of "Parking is behind"', note)
        self.assertIn("never heard the rest", note)
        self.assertNotIn("the house", note)

    def test_every_way_an_answer_can_have_reached_him(self):
        row = {"text": "One two three. Four five six.", "meta": {}, "voiced": None}
        self.assertIn("being said to him now", followup.heard_words(row))
        for state, meta, voiced, expected in (
                ("none", {}, None, "heard none of it"),
                ("short", {}, [{"text": "In short, six."}], 'only this short version: "In short, six."'),
                ("part", {"voice_place": {"word": 4}}, None, 'he heard only "One two three. Four"'),
                ("cut", {}, None, "only the start")):
            found = followup.heard_words(dict(row, meta={"aloud": {"state": state}, **meta}, voiced=voiced))
            self.assertIn(expected, found)

    def test_an_old_answer_a_typed_one_and_one_never_meant_for_his_ears_are_left_out(self):
        self.answered()
        self.assertIsNone(followup.heard_note(D, now=time.time() + followup.HEARD_S + 5))
        self.assertIsNone(followup.heard_note(M))
        self.answered("Bedroom off, sir.", client="c3", pushed=False) and db.add_message(
            "voice", "assistant", "Bedroom off, sir.", {"persona": D, "backend": "direct"})
        self.assertIn("Bedroom off", followup.heard_note(D))
        db.add_message("fleet", "assistant", "Typed answer.", {"persona": D, "backend": "claude"})
        self.assertIsNone(followup.heard_note(D))

    def test_an_answer_not_said_yet_is_taken_over_by_the_next_one(self):
        self.answered(did="book_table")
        told, lines = self.follow_up(unsaid=["c1"])
        self.assertIn({"covers": ["c1"]}, lines)
        self.assertIn("The table is booked for Friday at seven.", told)
        self.assertIn("done for it: book_table", told)
        self.assertIn("the only one he hears", told)
        self.assertNotIn("Your last answer to him", told)
        self.assertEqual(self.aloud(lines), ["Booked for Saturday."])

    def test_an_unrelated_line_leaves_the_unsaid_answer_to_be_said(self):
        self.answered()
        self.jev = SEPARATE
        told, lines = self.follow_up(OTHER, unsaid=["c1"])
        self.assertFalse(any("covers" in line for line in lines))
        self.assertIn("is written and is said to him on its own", told)
        self.assertEqual(self.aloud(lines), [f"Answer to {OTHER}"])

    def test_an_unsaid_answer_that_asks_him_something_is_never_dropped(self):
        self.answered(objects=[{"kind": "question"}])
        _, lines = self.follow_up(unsaid=["c1"])
        self.assertFalse(any("covers" in line for line in lines))

    def test_ears_that_cannot_drop_an_answer_are_never_asked_to(self):
        self.answered()
        told, lines = self.follow_up(unsaid=None)
        self.assertFalse(any("covers" in line for line in lines))
        self.assertIn("being said to him now, before yours", told)


class TestQuickLine(Case):
    def test_a_quick_line_that_comes_late_is_never_said(self):
        said, told = [], []

        async def run():
            release = asyncio.Event()

            async def write(text, persona):
                await release.wait()
                return "Of course, booking it."

            async def say(line):
                said.append(line)

            async def brain(beat, wait=None):
                told.append(beat)

            gate = intro.Gate(FIRST, D, say, brain, beat=True, budget=5, writer=write).start()
            await gate.open()
            with mock.patch.object(gate, "left", return_value=-0.05):
                await gate.settle()
            note = gate.note()
            release.set()
            await asyncio.sleep(0.05)
            return gate, note

        gate, note = asyncio.run(run())
        self.assertEqual(said, [], "the main brain was already told nothing was said")
        self.assertEqual((gate.state, gate.why), ("dropped", "too slow"))
        self.assertNotIn("Already said", note)
        self.assertEqual(told, [False, True], "the beat stands in for it")

    def test_a_line_said_during_the_work_writes_no_quick_line(self):
        db.set_setting("voice.intro", "on")
        written = []

        async def write(text, persona, asked=None, before=None):
            written.append(text)
            return "Of course, booking it."

        async def run():
            cli = FakeClaude(asked)
            with self.claude(cli), mock.patch.object(intro.Gate, "_write", side_effect=write):
                return cli, await self.both(cli, lambda c: c.working)

        cli, (one, two) = asyncio.run(run())
        self.assertEqual(written, [FIRST], "the ears would not say it, so the brain must not be told it was")
        self.assertEqual(self.aloud(one) + self.aloud(two), ["Of course, booking it.", "Booked for Saturday."])
        self.assertIn('Already said aloud for you the moment he stopped speaking: "Of course, booking it."', cli.read[0])


class TestEars(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.group = burst.Burst(clock=lambda: self.now)

    def start(self, client_id):
        tl = timeline.Timeline()
        tl.note(client_id=client_id)
        return self.group.start(lambda say: "", tl, client_id, run=False)

    def finish(self, job, words):
        job["words"] = words
        self.group.finish(job)

    def test_an_answer_taken_over_is_never_said_and_the_new_one_is_said_at_once(self):
        one = self.start("c1")
        self.finish(one, "Booked for Friday.")
        two = self.start("c2")
        self.assertEqual(self.group.unsaid(), ["c1"])
        self.group.cover(two, ["c1"])
        self.now += 60
        self.assertFalse(self.group.has_speech(), "the first answer waits for the one that covers it")
        two["early"].append("Booked for Saturday.")
        self.assertEqual(self.group.take_early(), [(two, ["Booked for Saturday."])])
        self.finish(two, "")
        self.assertEqual(self.group.take_covered(), [one])
        self.assertEqual(self.group.take(), ([two], None))
        self.assertEqual(self.group.jobs, [])

    def test_when_the_new_one_fails_the_first_is_said_after_all(self):
        one = self.start("c1")
        self.finish(one, "Booked for Friday.")
        two = self.start("c2")
        self.group.cover(two, ["c1"])
        self.group.cover(two, [])
        self.finish(two, "")
        self.now += 60
        jobs, parts = self.group.take()
        self.assertEqual([part["words"] for part in parts], ["Booked for Friday."])
        self.assertEqual(self.group.take_covered(), [])

    def test_a_line_answered_with_the_one_before_leaves_that_one_alone(self):
        one, two = self.start("c1"), self.start("c2")
        self.group.fold(two)
        self.finish(two, "")
        self.finish(one, "Booked for Saturday.")
        self.assertEqual(self.group.take(), ([one], None), "said at once, with no wait for quiet")

    def words(self, lines, **more):
        held = []

        def stream(body):
            self.body = body
            return [json.dumps(line) for line in lines]

        @contextlib.contextmanager
        def http(method, url, headers, json, timeout, **more):
            yield mock.Mock(headers={"content-type": "application/x-ndjson"}, iter_lines=lambda: iter(stream(json)), raise_for_status=lambda: None)

        tl = timeline.Timeline()
        with mock.patch.object(ears.httpx, "stream", http), mock.patch.object(ears, "PENDING", self.group), \
                mock.patch.object(ears, "asking"), mock.patch.object(timeline.Timeline, "save"):
            out = ears.answer_words({"hub_url": "http://hub", "hub_token": "x"}, SECOND, None, None, None, tl, lambda line: None,
                                    on_cover=held.append, **more)
        return out, held

    def test_the_ears_name_what_they_have_not_said_and_pass_on_what_is_covered(self):
        self.finish(self.start("c1"), "Booked for Friday.")
        out, held = self.words([{"covers": ["c1"]}, {"done": {"reply": "Booked for Saturday.", "backend": "claude"}}])
        self.assertEqual(self.body["unsaid"], ["c1"])
        self.assertEqual((str(out), held), ("Booked for Saturday.", [["c1"]]))
        out, held = self.words([{"covers": ["c1"]}, {"done": {"reply": "The service is down.", "backend": "claude", "failed": True}}])
        self.assertEqual(held, [["c1"], []], "a failed answer gives the first one back")
        out, held = self.words([{"covers": ["c1"]}])
        self.assertEqual(held, [["c1"], []])

    def test_a_line_with_no_answer_of_its_own_says_nothing(self):
        folded = threading.Event()
        out, _ = self.words([{"done": {"reply": "", "backend": "claude", "answered_by": 7}}], on_fold=folded.set)
        self.assertEqual(out, "")
        self.assertTrue(folded.is_set())


if __name__ == "__main__":
    unittest.main()

"""A line to the persona who is not busy never waits for the other one's turn (brains.in_turn), and a turn
beside another has a lock guard of its own."""

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, db, guards, lockguard, mcp_server, personas, questions, rolling, route

D, M = personas.DIABLO, personas.MILIM


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        db.init(str(self.folder / "diablo.db"))
        for store in (brains._sessions, brains._locks, brains.in_front, brains.running_said):
            store.clear()
            self.addCleanup(store.clear)
        patch = mock.patch.object(lockguard, "STATE", self.folder)
        patch.start()
        self.addCleanup(patch.stop)


class TestOrder(Case):
    async def line(self, log, who, name, gate=None, his=True):
        async with brains.in_turn("main", who, his) as beside:
            log.append((name, beside))
            if gate is not None:
                await gate.wait()
        log.append((name, "done"))

    def test_the_other_one_answers_at_once_and_each_keeps_her_order(self):
        async def run(busy, other):
            log, gate, hers = [], asyncio.Event(), asyncio.Event()
            turns = [asyncio.create_task(self.line(log, busy, "long", gate))]
            await asyncio.sleep(0)
            turns += [asyncio.create_task(self.line(log, who, name, held)) for who, name, held in
                      ((busy, "same", None), (other, "first", hers), (other, "second", None))]
            for _ in range(5):
                await asyncio.sleep(0)
            self.assertEqual(log, [("long", False), ("first", True)])
            hers.set()
            for _ in range(5):
                await asyncio.sleep(0)
            self.assertEqual(log[2:], [("first", "done"), ("second", True), ("second", "done")])
            gate.set()
            await asyncio.gather(*turns)
            self.assertEqual(log[5:], [("long", "done"), ("same", False), ("same", "done")])
            self.assertFalse(brains.any_busy())

        asyncio.run(run(D, M))
        brains._locks.clear()
        asyncio.run(run(M, D))

    def test_a_turn_nobody_typed_still_waits(self):
        async def run():
            log, gate = [], asyncio.Event()
            turns = [asyncio.create_task(self.line(log, D, "long", gate)), asyncio.create_task(self.line(log, M, "watcher", his=False))]
            for _ in range(5):
                await asyncio.sleep(0)
            self.assertEqual(log, [("long", False)])
            gate.set()
            await asyncio.gather(*turns)
            self.assertIn(("watcher", False), log)

        asyncio.run(run())


class TestTurns(Case):
    def test_a_typed_line_to_her_is_answered_while_he_works(self):
        async def run():
            working, done = asyncio.Event(), asyncio.Event()

            async def his(conv, message, images, on_step, decision=None, **more):
                working.set()
                await done.wait()
                return brains.Turn(text="Built.", backend="claude", session_id="his")

            async def hers(conv, text, images, on_step, decision=None, guard=None, key=None, persona=None, **more):
                self.assertEqual(persona, M)
                self.assertTrue(key.startswith("side-"))
                questions.ask("main", {"question": "Tea or coffee?", "options": [{"label": "Tea"}, {"label": "Coffee"}]}, turn=key)
                return brains.Turn(text="The kettle is on!", backend="claude", session_id="hers")

            with mock.patch.object(brains, "run_claude", his), mock.patch.object(brains, "run_side", hers):
                long = asyncio.create_task(brains.ask("main", "Diablo, build the example", origin="launcher"))
                await asyncio.wait_for(working.wait(), 5)
                quick = await asyncio.wait_for(brains.ask("main", "Milim, put the kettle on", origin="launcher", persona=M), 5)
                self.assertFalse(long.done())
                done.set()
                return quick, await long

        with mock.patch.object(brains, "STATE", self.folder), mock.patch.object(route, "LOG", self.folder / "route.jsonl"), \
                mock.patch.object(brains, "backend", return_value="claude"), mock.patch.object(brains, "jev_answer", return_value=None), \
                mock.patch.object(rolling, "fold_soon"), mock.patch.object(brains.lockguard, "for_turn", return_value=lockguard.Guard()):
            quick, long = asyncio.run(run())
        self.assertEqual((quick.text, long.text), ("The kettle is on!", "Built."))
        self.assertEqual([o.get("kind") for o in quick.objects], ["question"])
        self.assertEqual(long.objects, [])


class TestLeftRunning(Case):
    """A command that moved to the background outlives the turn beside another that started it."""

    def side(self, tasks, events=()):
        told, closed = [], []
        key = "side-0000000001"
        files = [lockguard.turn_path("main", key), lockguard.state_path(lockguard.guard_key("main", key))]

        async def run():
            proc = mock.Mock(returncode=None, stdout=asyncio.StreamReader())

            async def turn(session, *args):
                session.proc = proc
                session.tasks = list(tasks)
                return brains.Turn(text="Building it.", backend="claude")

            async def close(session):
                closed.append([path.exists() for path in files])
                session.proc = None

            with mock.patch.object(brains.ClaudeSession, "turn", turn), mock.patch.object(brains.ClaudeSession, "close", close), \
                    mock.patch.object(brains, "unprompted", lambda conv, persona, text, model: told.append(text)), \
                    mock.patch.object(brains.usage, "record_claude", lambda spent, event: spent):
                answer = await brains.run_side("main", "build it", None, None, guard=lockguard.Guard(), key=key)
                self.assertEqual(answer.text, "Building it.")
                early = len(closed)
                for event in events:
                    proc.stdout.feed_data((brains.json.dumps(event) + "\n").encode())
                for _ in range(200):
                    if closed:
                        break
                    await asyncio.sleep(0.01)
                await asyncio.sleep(0)
            return early

        with mock.patch.object(brains, "STATE", self.folder):
            early = asyncio.run(run())
        return early, told, closed, [path.exists() for path in files]

    def test_it_is_waited_for_and_its_report_reaches_the_app(self):
        early, told, closed, left = self.side(["b1"], [
            {"type": "system", "subtype": "background_tasks_changed", "tasks": []},
            {"type": "result", "subtype": "success", "result": "The build is done."}])
        self.assertEqual((early, told), (0, ["The build is done."]))
        self.assertEqual((closed, left), ([[True, True]], [False, False]))

    def test_a_turn_that_left_nothing_closes_at_once(self):
        early, told, closed, left = self.side([])
        self.assertEqual((early, told, len(closed), left), (1, [], 1, [False, False]))


    def test_a_session_picked_again_while_it_is_checked_stays_open(self):
        class Idle:
            busy, tasks, last_used = False, (), brains.time.monotonic() - 10 * brains.LINGER_S

            def __init__(self, drained=()):
                self.drained = dict(drained)

            async def drain(self):
                vars(self).update(self.drained)

        for drained, closes in (({}, True), ({"busy": True}, False), ({"last_used": brains.time.monotonic()}, False),
                                ({"tasks": ("b1",), "last_used": brains.time.monotonic() - brains.IDLE_SECONDS - 5}, False), ({"tasks": ("b1",)}, True)):
            self.assertEqual(asyncio.run(brains.finished(Idle(drained))), closes, drained)


class TestGuard(Case):
    LOCKED = lockguard.Guard(kind="voice", screen="locked", restricted=True, origin="voice at his desk")

    def env(self, conv, key):
        return mock.patch.dict("os.environ", brains.mcp_config(conv, key)["mcpServers"]["diablo"]["env"])

    def test_an_unlocked_line_beside_a_locked_turn_frees_nothing_of_it(self):
        lockguard.arm("main", self.LOCKED)
        lockguard.arm(lockguard.guard_key("main", "side-1"), lockguard.Guard(origin="phone app"))
        with self.env("main", "main"):
            self.assertTrue(lockguard.refusal("run_shell", mcp_server.guard_conv(), "mcp"))
        with self.env("main", "side-1"):
            self.assertIsNone(lockguard.refusal("run_shell", mcp_server.guard_conv(), "mcp"))
        self.assertNotEqual(guards.hook_settings("main"), guards.hook_settings(lockguard.guard_key("main", "side-1")))

    def test_a_turn_started_inside_a_locked_one_is_locked_too(self):
        seen = {}

        class Fake:
            tasks = ()

            def __init__(self, conv, persona, **kwargs):
                self.key = kwargs["turn_key"]

            async def turn(self, *args):
                seen.update(lockguard.armed(lockguard.guard_key("main", self.key)))
                return brains.Turn(text="No.")

            async def close(self):
                pass

        lockguard.arm("main|side-2", self.LOCKED)
        with mock.patch.object(brains, "new_session", Fake):
            asyncio.run(brains.run_side("main", "hello", None, None, origin="Diablo, not Alex", persona=M, under="main|side-2"))
            self.assertTrue(seen["restricted"])
            seen.clear()
            asyncio.run(brains.run_side("main", "hello", None, None, origin="Diablo, not Alex", persona=M))
            self.assertFalse(seen["restricted"])
        self.assertEqual(len(list(self.folder.rglob("locked-*"))), 1)

    def test_a_side_turn_without_its_file_counts_as_locked(self):
        self.assertTrue(lockguard.refusal("run_shell", "main|side-9", "mcp"))
        self.assertIsNone(lockguard.refusal("run_shell", "main", "mcp"))
        self.assertNotIn("-e ", lockguard.hook_command("main|side-9").split(";")[0])
        lockguard.arm_like("main|side-10", "main|side-9")
        self.assertTrue(lockguard.armed("main|side-10")["restricted"])

    def test_the_brain_that_steps_in_for_a_locked_side_turn_is_locked(self):
        seen = []

        async def side(*args, **more):
            return brains.Turn(backend="claude", error="it broke")

        def agent_runs(text, history, brain, ctx):
            seen.append((lockguard.refusal("run_shell", ctx["guard_conv"], "api"), ctx["conv"]))
            return "No.", []

        async def run():
            brains.in_front["main"].append(M)
            lockguard.arm("main", lockguard.Guard(origin="phone app"))
            return await brains.ask("main", "Diablo, open the example", origin="voice at his desk", persona=D)

        with mock.patch.object(brains, "STATE", self.folder), mock.patch.object(route, "LOG", self.folder / "route.jsonl"), \
                mock.patch.object(brains, "backend", return_value="claude"), mock.patch.object(brains, "jev_answer", return_value=None), \
                mock.patch.object(rolling, "fold_soon"), mock.patch.object(brains.lockguard, "for_turn", return_value=self.LOCKED), \
                mock.patch.object(brains, "run_side", side), mock.patch.object(brains, "fallback_allowed", return_value=True), \
                mock.patch.object(brains.agent, "run_agent", agent_runs):
            asyncio.run(run())
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0][0])
        self.assertEqual(seen[0][1], "main")
        self.assertEqual(len(list(self.folder.rglob("locked-*"))), 1)

    def test_two_side_sessions_never_share_a_config(self):
        paths = {brains.new_session("main", M, fork_from="", turn_key=key).config_path() for key in ("side-1", "side-2")}
        self.assertEqual(len(paths), 2)


class TestSideSession(Case):
    def test_a_lost_session_is_answered_in_a_fresh_one_and_a_talk_asks_for_the_turn_that_started_it(self):
        made = []

        class Fake:
            tasks = ()

            def __init__(self, conv, persona, **kwargs):
                made.append(kwargs)
                self.persona, self.stderr, self.lost = persona, [], bool(kwargs["fork_from"])

            async def turn(self, *args):
                return brains.Turn(error="No conversation found with session ID") if self.lost else brains.Turn(text="Here.")

            async def close(self):
                pass

        brains.settings.set_setting(brains.session_key("claude", personas.brain_key("main", M)), "gone")
        with mock.patch.object(brains, "new_session", Fake):
            turn = asyncio.run(brains.run_side("main", "hello", None, None, persona=M, under="main|side-4"))
        self.assertEqual(turn.text, "Here.")
        self.assertEqual([m["fork_from"] for m in made], ["gone", ""])
        self.assertEqual({m["asks"] for m in made}, {"side-4"})

    def asked(self, start, **known):
        """The messages run_claude or run_side sent, with a session that loses its first turn when known."""
        sent = []

        class Fake:
            used, busy, tokens, tasks, said, session_id, needed = True, False, 0, [], "", "", ()

            def __init__(self, *args, **kwargs):
                self.seen, self.stderr, self.lost = dict(known), [], bool(known)

            async def turn(self, content, *args):
                sent.append(content)
                lost, self.lost = self.lost, False
                return brains.Turn(error="No conversation found with session ID") if lost else brains.Turn(text="Here.")

            async def close(self):
                pass

        with mock.patch.object(brains, "new_session", Fake), mock.patch.dict(brains._sessions, clear=True), \
                mock.patch.object(brains.rolling, "block", return_value="(everything so far)"):
            asyncio.run(start())
        return sent

    def test_a_replaced_session_is_told_what_the_lost_one_held(self):
        sent = self.asked(lambda: brains.run_claude("main", "go on", None, None), told=1)
        self.assertEqual(sent, ["go on", "(everything so far)\ngo on"])

    def test_a_run_with_no_session_to_fork_gets_the_conversation(self):
        sent = self.asked(lambda: brains.run_side("main", "what did you do", None, None, persona=M, recap="what did you do"))
        self.assertEqual(sent, ["(everything so far)\nwhat did you do"])
        sent = self.asked(lambda: brains.run_side("main", "bracket with it", None, None, persona=M))
        self.assertEqual(sent, ["bracket with it"])

    def test_a_session_knows_its_background_commands(self):
        session = brains.ClaudeSession("main")
        session.stray({"type": "system", "subtype": "background_tasks_changed", "tasks": [{"task_id": "b1"}]})
        self.assertEqual(session.tasks, ["b1"])
        session.stray({"type": "system", "subtype": "background_tasks_changed", "tasks": []})
        self.assertEqual(session.tasks, [])

    def test_stopping_one_leaves_the_other(self):
        his, hers = mock.Mock(persona=D), mock.Mock(persona=M)
        with mock.patch.dict(brains._side, {"main": {his, hers}}):
            self.assertTrue(asyncio.run(brains.stop("main", D)))
            hers.kill.assert_not_called()
            his.kill.assert_called_once()

    def test_her_question_leaves_his_open(self):
        ask = lambda who: questions.ask("main", {"question": "Shall I go to the shop?", "options": ["Yes, go to the shop", "No, stay home"]}, persona=who)["id"]
        first, second, third = ask(D), ask(M), ask(M)
        self.assertEqual([questions.get(i)["state"] for i in (first, second, third)], ["pending", "superseded", "pending"])


if __name__ == "__main__":
    unittest.main()

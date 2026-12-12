"""A line to the persona who is not busy never waits for the other one's turn (brains.in_turn), and a turn
beside another has a lock guard of its own."""

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, db, lockguard, mcp_server, personas, questions, rolling, route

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
        self.assertNotEqual(lockguard.hook_settings("main"), lockguard.hook_settings(lockguard.guard_key("main", "side-1")))

    def test_a_turn_started_inside_a_locked_one_is_locked_too(self):
        seen = {}

        class Fake:
            def __init__(self, conv, persona, **kwargs):
                self.key = kwargs["turn_key"]

            async def turn(self, *args):
                seen.update(lockguard.armed(lockguard.guard_key("main", self.key)))
                return brains.Turn(text="No.")

            async def close(self):
                pass

        lockguard.arm("main|side-2", self.LOCKED)
        with mock.patch.object(brains, "new_session", Fake):
            asyncio.run(brains.run_side("main", "hello", None, None, origin="Diablo, not Marcus", persona=M, under="main|side-2"))
            self.assertTrue(seen["restricted"])
            seen.clear()
            asyncio.run(brains.run_side("main", "hello", None, None, origin="Diablo, not Marcus", persona=M))
            self.assertFalse(seen["restricted"])
        self.assertEqual(len(list(self.folder.glob("locked-*"))), 1)


if __name__ == "__main__":
    unittest.main()

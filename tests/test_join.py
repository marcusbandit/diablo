"""A line he typed goes into the reply being written when he asks for it (hub/lineup.py, join). Everything here is invented."""

import asyncio
import contextlib
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hub import brains, busy, db, followup, lineup, liveturns, server
from test_followup import FakeClaude
from test_typed_stream import ASK, Stream, heard

MASTER = {"master": True}
MORE = "And does it seat four?"


class Join(Stream):
    def setUp(self):
        super().setUp()
        for store in (busy.running, lineup._tasks):
            store.clear()
            self.addCleanup(store.clear)
        lineup._looking["soon"] = False
        for patch in (mock.patch.object(lineup, "run_line", server.run_queued), mock.patch.object(lineup, "stop_turn", server.stop_in),
                      mock.patch.object(busy, "ended", [lineup.look_soon]), mock.patch.object(liveturns, "ended", [lineup.look_soon]),
                      mock.patch.object(lineup.standby, "is_standby", return_value=False)):
            patch.start()
            self.addCleanup(patch.stop)

    def line(self, text, client_id, **more):
        return lineup.add({"text": text, "client_id": client_id, "source": "web", **more}, MASTER)

    @contextlib.asynccontextmanager
    async def working(self, answer=None, **fake):
        """He is at a step for ASK, and MORE waits in line."""
        cli = FakeClaude(answer or (lambda lines: f"Answer to {len(lines)}."), **fake)
        with self.claude(cli):
            self.line(ASK, "c1")
            await asyncio.wait_for(cli.working.wait(), 5)
            self.line(MORE, "c2")
            yield cli

    async def fed(self):
        await self.until(lambda: any(session.fed for session in brains._sessions.values()))

    async def empty(self):
        await self.until(lambda: not lineup.listing())

    def his(self, client_id):
        return db.by_client_id(client_id, "diablo")

    def test_one_reply_answers_both(self):
        async def run():
            async with self.working() as cli:
                self.assertEqual(lineup.join("c2")["state"], "running")
                await self.fed()
                self.assertEqual(len(liveturns.snapshot()["turns"]), 1, "it is no turn of its own")
                cli.work.set()
                await self.empty()
                return cli.read

        read = asyncio.run(run())
        self.assertEqual(len(read), 2)
        self.assertIn(MORE, read[1])
        self.assertIn("wants it answered in the same reply", read[1])
        self.assertNotIn("aloud", read[1])
        _, reply = self.his("c1")
        more, own = self.his("c2")
        self.assertEqual((reply["text"], own, more["meta"]["answered_by"]), ("Answer to 2.", None, reply["id"]))
        self.assertLess(more["id"], reply["id"])
        self.assertEqual({event["client_id"] for event in self.seen() if event["kind"] == "turn"}, {"c1"})

    def test_the_answer_he_was_writing_becomes_a_note_when_the_line_comes_late(self):
        async def run():
            cli = FakeClaude(lambda lines: "It seats four." if MORE in lines[0] else "", tool=False)
            cli.written.clear()
            with self.claude(cli):
                self.line(ASK, "c1")
                await asyncio.wait_for(cli.writing.wait(), 5)
                self.pieces(cli, "The window table is free.")
                self.line(MORE, "c2")
                lineup.join("c2")
                await self.fed()
                cli.written.set()
                await self.empty()

        asyncio.run(run())
        _, reply = self.his("c1")
        self.assertEqual((reply["text"], [note["text"] for note in reply["meta"]["notes"]]), ("It seats four.", ["The window table is free."]))
        self.assertEqual(self.his("c2")[0]["meta"]["answered_by"], reply["id"])

    def test_a_line_whose_reply_is_over_gets_its_own_turn(self):
        async def run():
            async with self.working() as cli:
                lineup.joinable(lineup.get("c2")).line.over.set()
                with self.assertRaises(lineup.Problem) as no:
                    lineup.join("c2")
                self.assertEqual(no.exception.status, 409)
                with mock.patch.object(lineup, "joinable", return_value=mock.Mock(line=self.over(), where={"persona": "diablo"})):
                    lineup.join("c2")
                cli.work.set()
                await self.empty()

        asyncio.run(run())
        self.assertIsNotNone(self.his("c1")[1])
        self.assertIsNotNone(self.his("c2")[1])
        self.assertEqual({event["client_id"] for event in self.seen() if event["kind"] == "turn"}, {"c1", "c2"})

    def over(self):
        line = followup.Line(brains.MAIN, ASK, "diablo")
        line.over.set()
        return line

    def test_stop_leaves_a_line_he_had_not_read_its_own_turn(self):
        async def run():
            async with self.working() as cli:
                lineup.join("c2")
                await self.fed()
                next_cli = FakeClaude(lambda lines: "It seats four.", tool=False)
                with self.claude(next_cli):
                    self.assertTrue(await server.stop_in("diablo"))
                    await self.empty()
                cli.task.cancel()

        asyncio.run(run())
        self.assertTrue(self.his("c1")[1]["meta"]["stopped"])
        self.assertEqual(self.his("c2")[1]["text"], "It seats four.")

    def test_stop_takes_down_a_line_he_had_read(self):
        async def run():
            cli = FakeClaude(lambda lines: "", tool=True)
            cli.written.clear()
            with self.claude(cli):
                self.line(ASK, "c1")
                await asyncio.wait_for(cli.working.wait(), 5)
                self.line(MORE, "c2")
                lineup.join("c2")
                await self.fed()
                cli.work.set()
                await self.until(lambda: any(fed.acked for session in brains._sessions.values() for fed in session.fed))
                await server.stop_in("diablo")
                await self.empty()

        asyncio.run(run())
        _, reply = self.his("c1")
        more, own = self.his("c2")
        self.assertTrue(reply["meta"]["stopped"])
        self.assertEqual((own, more["meta"]["answered_by"]), (None, reply["id"]))

    def test_a_typed_turn_is_never_among_the_spoken_lines(self):
        async def run():
            async with self.working() as cli:
                self.assertEqual(dict(followup.lines), {})
                cli.work.set()
                await self.empty()

        asyncio.run(run())

    def test_nothing_typed_joins_a_spoken_reply(self):
        async def run():
            cli = FakeClaude(lambda lines: "It is free.")
            with self.claude(cli):
                task = asyncio.create_task(self.type(ASK, source="voice"))
                await asyncio.wait_for(cli.working.wait(), 5)
                self.line(MORE, "c2")
                with self.assertRaises(lineup.Problem):
                    lineup.join("c2")
                cli.work.set()
                await asyncio.wait_for(task, 5)
                await self.empty()

        asyncio.run(run())

    def test_an_edit_never_joins(self):
        async def run():
            async with self.working() as cli:
                self.line("Which one is free?", "c3", edits=1)
                with self.assertRaises(lineup.Problem):
                    lineup.join("c3")
                cli.work.set()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()

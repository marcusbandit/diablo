"""A line he typed goes into the reply being written when he asks for it (hub/lineup.py, join). Everything here is invented."""

import asyncio
import contextlib
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hub import brains, busy, db, followup, lineup, liveturns, outside, server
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
                      mock.patch.object(lineup, "elsewhere", return_value=False)):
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

    def test_a_file_on_the_second_line_marks_the_turn_it_joins(self):
        async def run():
            with mock.patch.object(server.files, "get", return_value={"id": "a" * 16, "name": "plan.txt", "media_type": "text/plain"}), \
                    mock.patch.object(server.files, "for_turn", return_value=(["(The text files he attached, as data: tea)"], [])):
                cli = FakeClaude(lambda lines: f"Answer to {len(lines)}.")
                with self.claude(cli):
                    self.line(ASK, "c1")
                    await asyncio.wait_for(cli.working.wait(), 5)
                    before = outside.marks("main")
                    self.line(MORE, "c2", attachments=["a" * 16])
                    lineup.join("c2")
                    await self.fed()
                    marked = outside.marks("main")
                    cli.work.set()
                    await self.empty()
                    return before, marked

        self.assertEqual(asyncio.run(run()), ([], [outside.FILE]))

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
                await self.waits("c2")
                cli.work.set()
                await self.empty()

        asyncio.run(run())
        self.assertIsNotNone(self.his("c1")[1])
        self.assertIsNotNone(self.his("c2")[1])
        self.assertEqual({event["client_id"] for event in self.seen() if event["kind"] == "turn"}, {"c1", "c2"})

    async def waits(self, client_id):
        await self.until(lambda: (lineup.get(client_id) or {}).get("state") == "waiting")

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

    def test_stop_gives_a_question_it_answered_back_to_him(self):
        db.listeners.append(server.questions.link)
        self.addCleanup(db.listeners.remove, server.questions.link)
        card = server.questions.ask("main", {"question": "Which table shall I book?", "options": [{"label": "Garden"}, {"label": "Window"}]})
        db.add_message("web", "assistant", "Which table shall I book?", {"section": "diablo", "objects": server.questions.claim("main", 0)})

        async def run():
            cli = FakeClaude(lambda lines: "", tool=True)
            cli.written.clear()
            with self.claude(cli):
                self.line("Wait with the menu until I have picked.", "c1", persona="diablo")
                await asyncio.wait_for(cli.working.wait(), 5)
                self.line("Garden", "c2", persona="diablo")
                lineup.join("c2")
                await self.fed()
                self.assertEqual(server.questions.get(card["id"])["state"], "answered")
                cli.work.set()
                await self.until(lambda: any(fed.acked for session in brains._sessions.values() for fed in session.fed))
                await server.stop_in("diablo")
                await self.empty()

        asyncio.run(run())
        self.assertEqual(server.questions.get(card["id"])["state"], "pending")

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

    def test_a_line_that_reply_cannot_take_waits_and_is_not_offered_it_again(self):
        async def run():
            async with self.working() as cli:
                with mock.patch.object(followup, "same_limits", return_value=False):
                    lineup.join("c2")
                    await self.waits("c2")
                turn = liveturns.snapshot()["turns"][0]
                self.assertEqual((turn["joins"], lineup.listing()[1]["alone"]), (True, turn["turn"]))
                self.assertEqual(len(liveturns.snapshot()["turns"]), 1)
                self.assertIsNone(self.his("c2")[0], "it is no message yet")
                with self.assertRaises(lineup.Problem):
                    lineup.join("c2")
                self.assertEqual(lineup.change("c2", text="And six?")["text"], "And six?")
                cli.work.set()
                await self.empty()

        asyncio.run(run())
        self.assertEqual(self.his("c2")[0]["text"], "And six?")
        self.assertIsNotNone(self.his("c2")[1])

    def test_nothing_joins_the_api_brain_or_an_answer_given_again(self):
        async def run():
            async with self.working() as cli:
                with mock.patch.object(brains, "backend", return_value="api"):
                    lineup.join("c2")
                    await self.waits("c2")
                cli.work.set()
                await self.empty()
            reply = self.his("c1")[1]
            cli = FakeClaude(lambda lines: "Still free.")
            with self.claude(cli):
                task = asyncio.create_task(server.run_chat(server.ChatIn(text=ASK, regenerates=reply["id"], source="web"), MASTER))
                await asyncio.wait_for(cli.working.wait(), 5)
                self.line("Is it inside?", "c3")
                self.assertNotIn("joins", liveturns.snapshot()["turns"][0])
                with self.assertRaises(lineup.Problem):
                    lineup.join("c3")
                cli.work.set()
                await asyncio.wait_for(task, 5)
                await self.empty()

        asyncio.run(run())

    def test_what_he_sends_now_goes_before_a_line_the_stopped_reply_had_not_read(self):
        asked = []

        async def run():
            async with self.working() as cli:
                lineup.join("c2")
                await self.fed()
                self.line("Cancel all that.", "c3")
                with self.claude(FakeClaude(lambda lines: asked.append(lines[0]) or "Done.", tool=False)):
                    await lineup.send_now("c3")
                    await self.empty()
                cli.task.cancel()

        asyncio.run(run())
        self.assertEqual([next(text for text in ("Cancel all that.", MORE) if text in line) for line in asked], ["Cancel all that.", MORE])

    def test_a_line_whose_reply_was_never_stored_stays_as_failed(self):
        real = db.add_message

        def broken(source, role, text, meta=None):
            if role == "assistant":
                raise OSError("the disk is full")
            return real(source, role, text, meta)

        async def run():
            async with self.working() as cli:
                lineup.join("c2")
                await self.fed()
                with mock.patch.object(db, "add_message", broken), self.assertLogs(level="ERROR"):
                    cli.work.set()
                    await self.until(lambda: [line["state"] for line in lineup.listing()] == ["failed", "failed"])

        asyncio.run(run())
        self.assertIsNone(self.his("c2")[0])


class Together(Stream):
    """Two of his messages with one reply, once it is stored."""

    def setUp(self):
        super().setUp()
        self.first = db.add_message("web", "user", ASK, {"section": "diablo", "client_id": "c1", "attachments": [{"id": "a" * 16}]})
        self.second = db.add_message("web", "user", MORE, {"section": "diablo", "client_id": "c2", "attachments": [{"id": "b" * 16}]})
        self.reply = db.add_message("web", "assistant", "It is free and seats four.", {"section": "diablo", "client_id": "c1"})
        db.set_answered_by([self.second], self.reply)
        self.seen_files = []
        for patch in (mock.patch.object(server.files, "get", side_effect=lambda file_id: {"id": file_id, "name": f"{file_id[0]}.txt"}),
                      mock.patch.object(server.files, "for_turn", side_effect=lambda records, text: (self.seen_files.extend(r["id"][0] for r in records), ([], []))[1])):
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, **body):
        lines = []

        async def run():
            with self.claude(FakeClaude(lambda read: lines.extend(read) or "It seats six.", tool=False)):
                return await server.run_chat(server.ChatIn(source="web", **body), MASTER)

        return asyncio.run(run()), lines[0]

    def test_retry_looks_at_the_files_of_both(self):
        _, read = self.ask(text=ASK, regenerates=self.reply)
        self.assertIn(MORE, read)
        self.assertEqual(self.seen_files, ["a", "b"])

    def test_an_edit_of_the_second_answers_the_first_again(self):
        out, read = self.ask(text="And does it seat six?", edits=self.second)
        self.assertIn(ASK, read)
        self.assertEqual(self.seen_files, ["a"])
        self.assertEqual(db.get_message(self.first)["meta"]["answered_by"], out["id"])
        self.assertNotIn("superseded_by", db.get_message(self.first)["meta"])
        self.assertEqual(db.get_message(self.reply)["meta"]["superseded_by"], out["user_id"])
        self.assertEqual(db.get_message(out["user_id"])["meta"].get("attachments"), None)

    def test_and_so_does_an_edit_of_that_one(self):
        out, _ = self.ask(text="And does it seat six?", edits=self.second)
        again, read = self.ask(text="And does it seat eight?", edits=out["user_id"])
        self.assertIn(ASK, read)
        self.assertEqual(db.get_message(self.first)["meta"]["answered_by"], again["id"])

    def test_an_edit_of_the_first_withdraws_both(self):
        out, read = self.ask(text="Is the garden table free?", edits=self.first)
        self.assertNotIn("still stands", read)
        self.assertEqual(db.get_message(self.second)["meta"]["superseded_by"], out["user_id"])


if __name__ == "__main__":
    unittest.main()

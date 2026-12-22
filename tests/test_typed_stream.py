"""A typed reply is on the page as he writes it (hub/liveturns.py). Every conversation here is invented."""

import asyncio
import contextlib
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hub import brains, db, events, liveturns, server, streamer
from test_followup import Case, FakeClaude

ASK = "Which table is free on Friday?"


def heard(events_seen):
    """The text a page has after these events, the way web/src/views/turns.ts puts it together."""
    text, notes = "", []
    for event in events_seen:
        if event["kind"] != "turn_text":
            continue
        units = text.encode("utf-16-le")
        assert event["at"] * 2 <= len(units), "a gap"
        text = units[:event["at"] * 2].decode("utf-16-le") + event["add"]
        if event.get("note"):
            notes.append((event["after"], event["note"]))
    return text, notes


class Stream(Case):
    def setUp(self):
        super().setUp()
        liveturns.running.clear()
        self.addCleanup(liveturns.running.clear)
        for patch in (mock.patch.object(liveturns, "FLUSH_S", 0.001), mock.patch.object(streamer, "on", return_value=False)):
            patch.start()
            self.addCleanup(patch.stop)
        self.queue = asyncio.Queue()
        events.subscribers.add(self.queue)
        events.readers.add(self.queue)
        self.addCleanup(events.subscribers.discard, self.queue)
        self.addCleanup(events.readers.discard, self.queue)

    def seen(self):
        return [self.queue.get_nowait() for _ in range(self.queue.qsize())]

    async def type(self, text, client_id="c1", source="web", **more):
        return await server.run_chat(server.ChatIn(text=text, source=source, client_id=client_id, **more), {"master": True})

    def pieces(self, cli, *pieces):
        for piece in pieces:
            cli.emit(type="stream_event", event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": piece}})

    async def until(self, done):
        for _ in range(500):
            if done():
                return
            await asyncio.sleep(0.005)
        raise AssertionError("it never came")

    @contextlib.asynccontextmanager
    async def writing(self, *pieces, source="web", **more):
        """A turn that has written these pieces and is not done yet."""
        cli = FakeClaude(lambda lines: "", tool=False)
        cli.written.clear()
        with self.claude(cli):
            task = asyncio.create_task(self.type(ASK, source=source, **more))
            await asyncio.wait_for(cli.writing.wait(), 5)
            self.pieces(cli, *pieces)
            yield cli, task

    async def finish(self, cli, task, text):
        cli.answer = lambda lines: text
        cli.written.set()
        return await asyncio.wait_for(task, 5)


class TestStream(Stream):
    def test_the_words_come_as_he_writes_them_and_the_reply_is_whole(self):
        async def run():
            async with self.writing("The window ", "table 🍷 ", "is free") as (cli, task):
                await self.until(lambda: [live.text for live in liveturns.running.values()] == ["The window table 🍷 is free"])
                middle = liveturns.snapshot()
                self.pieces(cli, " all evening.")
                await self.until(lambda: next(iter(liveturns.running.values())).text.endswith("evening."))
                return middle, await self.finish(cli, task, "")

        middle, _ = asyncio.run(run())
        seen = self.seen()
        self.assertEqual(heard(seen), ("The window table 🍷 is free all evening.", []))
        turn, = middle["turns"]
        self.assertEqual((turn["section"], turn["client_id"], turn["state"], turn["text"]),
                         ("diablo", "c1", "thinking", "The window table 🍷 is free"))
        own = [event for event in seen if event["kind"] in ("turn", "turn_text")]
        self.assertEqual([event["n"] for event in own], list(range(1, len(own) + 1)), "a client can tell when it missed one")
        self.assertEqual({event["turn"] for event in own}, {turn["turn"]})
        self.assertEqual(own[-1]["state"], "done")
        self.assertEqual(liveturns.snapshot()["turns"], [])

    def test_a_stream_that_did_not_ask_never_gets_the_words(self):
        other = asyncio.Queue()
        events.subscribers.add(other)
        self.addCleanup(events.subscribers.discard, other)

        async def run():
            async with self.writing("The window table") as (cli, task):
                await self.until(lambda: any(live.text for live in liveturns.running.values()))
                await self.finish(cli, task, " is free.")

        asyncio.run(run())
        kinds = {other.get_nowait()["kind"] for _ in range(other.qsize())}
        self.assertIn("turn", kinds)
        self.assertNotIn("turn_text", kinds)

    def test_a_spoken_turn_writes_nothing(self):
        async def run():
            async with self.writing("The window table. ", source="voice") as (cli, task):
                live, = liveturns.running.values()
                self.assertIsNone(live.writer)
                await self.finish(cli, task, "It is free.")

        asyncio.run(run())
        self.assertNotIn("turn_text", {event["kind"] for event in self.seen()})

    def test_words_before_a_step_stand_beside_the_steps(self):
        async def run():
            async with self.writing("Let me look.") as (cli, task):
                cli.emit(type="stream_event", event={"type": "content_block_start", "content_block": {"type": "tool_use"}})
                cli.emit(type="assistant", message={"content": [{"type": "tool_use", "name": "book_table", "input": {}}]})
                await self.until(lambda: next(iter(liveturns.running.values())).steps)
                return await self.finish(cli, task, "Booked.")

        out = asyncio.run(run())
        text, notes = heard(self.seen())
        self.assertEqual(notes, [(0, "Let me look.")])
        self.assertNotIn("Let me look.", text)
        stored = db.get_message(out["id"])
        self.assertEqual((stored["text"], stored["meta"]["notes"]), ("Booked.", [{"after": 0, "text": "Let me look."}]))

    def test_stop_keeps_what_he_had_written(self):
        async def run():
            async with self.writing("The window table [happy] is free — but") as (cli, task):
                await self.until(lambda: next(iter(liveturns.running.values())).text)
                self.assertTrue(await brains.stop(brains.MAIN))
                return await asyncio.wait_for(task, 5)

        out = asyncio.run(run())
        stored = db.get_message(out["id"])
        self.assertTrue(stored["meta"]["stopped"])
        self.assertTrue(stored["text"].startswith("The window table is free"), stored["text"])
        self.assertNotIn("—", stored["text"])

    def test_stop_before_a_word_leaves_no_words(self):
        async def run():
            async with self.writing() as (cli, task):
                self.assertTrue(await brains.stop(brains.MAIN))
                return await asyncio.wait_for(task, 5)

        self.assertEqual(db.get_message(asyncio.run(run())["id"])["text"], "That failed: stopped")

    def test_stopping_a_retry_leaves_the_earlier_reply(self):
        async def run():
            async with self.writing("The window table is free.") as (cli, task):
                first = await self.finish(cli, task, "")
            async with self.writing("It is", regenerates=first["id"], client_id="c2") as (cli, task):
                await self.until(lambda: next(iter(liveturns.running.values())).text)
                await brains.stop(brains.MAIN)
                with self.assertRaises(server.HTTPException) as failed:
                    await asyncio.wait_for(task, 5)
            return first["id"], failed.exception.status_code

        first, status = asyncio.run(run())
        self.assertEqual(status, 502)
        self.assertNotIn("superseded_by", db.get_message(first)["meta"])
        self.assertEqual(liveturns.running, {})

    def test_a_turn_that_breaks_before_or_after_the_reply_is_over(self):
        async def run(broken):
            with mock.patch.object(*broken, side_effect=RuntimeError("the disk is full")):
                async with self.writing("Free.") as (cli, task):
                    with self.assertRaises(RuntimeError):
                        await self.finish(cli, task, "")

        asyncio.run(run((server.cutoffs, "stored")))
        self.assertEqual(liveturns.running, {})
        self.assertEqual([event["state"] for event in self.seen() if event["kind"] == "turn"][-1], "failed")

    def test_nothing_is_shown_while_streamer_mode_is_on(self):
        streamer.on.return_value = True

        async def run():
            async with self.writing("The window table") as (cli, task):
                await asyncio.sleep(0.05)
                snap = liveturns.snapshot()
                await self.finish(cli, task, " is free.")
                return snap

        self.assertEqual(asyncio.run(run())["turns"][0]["text"], "")
        self.assertEqual(heard(self.seen()), ("", []))


class TestWriter(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch.object(events, "publish"), mock.patch.object(events, "publish_text"), mock.patch.object(streamer, "on", return_value=False)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(liveturns.running.clear)
        self.live = liveturns.Live("diablo", "web")
        self.writer = self.live.writer

    def write(self, *pieces):
        async def run():
            for piece in pieces:
                self.writer.add(piece)
                self.writer.flush()

        asyncio.run(run())

    def test_an_answer_that_no_later_one_replaces_is_no_note(self):
        self.write("Table one is free.")
        self.writer.answered()
        self.writer.stands()
        self.assertEqual((self.live.notes, self.live.text), ([], "Table one is free."))

    def test_nor_when_the_later_one_breaks_off(self):
        self.write("Table one is free.")
        self.writer.answered()
        self.write("Table two")
        self.assertEqual([note["text"] for note in self.live.notes], ["Table one is free."])
        self.writer.stands()
        self.assertEqual(self.live.notes, [])

    def test_a_long_reply_reads_as_if_shown_in_one_go(self):
        raw = ("Table one — the *big* one [happy] is free.\n\n```\na — b\n\nc — d\n```\n\n"
               "Failed to authenticate is what the door said.\n\n- one — two\n- three\n\n") * 4 + "Bye [laughs] now — or later."
        for size in (1, 7, 400):
            with self.subTest(size=size):
                self.writer.raw, self.writer.at, self.writer.settled = "", 0, ""
                self.write(*(raw[at:at + size] for at in range(0, len(raw), size)))
                self.assertEqual(self.live.text, liveturns.shown(raw))

    def test_only_the_paragraph_being_written_is_read_again(self):
        read = []
        with mock.patch.object(liveturns, "clean", side_effect=lambda raw, whole=False: read.append(len(raw)) or raw):
            self.write(*["A line of some words.\n" * 5 + "\n"] * 200, *["One more line.\n"] * 400)
        self.assertLess(max(read), liveturns.LONG + 200)


class TestShown(unittest.TestCase):
    def test_a_cue_is_never_seen_half_written(self):
        raw = "Done [laughs] and [link](https://example.com)."
        last = ""
        for end in range(1, len(raw) + 1):
            last = liveturns.shown(raw[:end])
            self.assertNotIn("[l", last.replace("[link](", ""), raw[:end])
        self.assertEqual(last, "Done and [link](https://example.com).")

    def test_the_login_error_of_the_cli_is_never_shown(self):
        raw = "Failed to authenticate. API Error: 401"
        self.assertEqual({liveturns.shown(raw[:end]) for end in range(len(raw) + 1)}, {""})
        self.assertEqual(liveturns.shown("Failed, because the example service was away all night."),
                         "Failed, because the example service was away all night.")

    def test_a_change_further_back_replaces_only_what_changed(self):
        with mock.patch.object(events, "publish"), mock.patch.object(events, "publish_text") as out:
            live = liveturns.Live("diablo", "web")
            self.addCleanup(liveturns.running.clear)
            live.write("One 🍷 two")
            live.write("One 🍷 three")
        self.assertEqual([(call.args[0]["at"], call.args[0]["add"]) for call in out.call_args_list], [(0, "One 🍷 two"), (8, "hree")])


if __name__ == "__main__":
    unittest.main()

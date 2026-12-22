import asyncio
import signal
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from hub import closing, db, events, server
from hub.parts.standby import standby
from tests.test_standby import HEADERS, STANDBY_CONFIG, TOKEN, Case, FakePi


async def _drain(body):
    return [chunk async for chunk in body]


class Closing(unittest.TestCase):
    def setUp(self):
        closing.reset()
        self.addCleanup(closing.reset)


class TestCut(Closing):
    def test_items_pass_through_and_the_stream_ends_with_its_source(self):
        async def source():
            for i in range(3):
                yield i

        async def go():
            return [item async for item in closing.cut(source())]

        self.assertEqual(asyncio.run(go()), [0, 1, 2])

    def test_a_waiting_stream_ends_when_closing_begins(self):
        cleaned = []

        async def source(queue):
            try:
                while True:
                    yield await queue.get()
            finally:
                cleaned.append(True)

        async def go():
            queue = asyncio.Queue()
            queue.put_nowait("first")
            got = []

            async def read():
                async for item in closing.cut(source(queue)):
                    got.append(item)

            reader = asyncio.create_task(read())
            await asyncio.sleep(0.01)
            closing.begin()
            await asyncio.wait_for(reader, 1)
            return got

        self.assertEqual(asyncio.run(go()), ["first"])
        self.assertEqual(cleaned, [True])

    def test_a_stream_opened_while_closing_ends_at_once(self):
        closing.begin()

        async def source():
            await asyncio.sleep(5)
            yield "never"

        async def go():
            return [item async for item in closing.cut(source())]

        self.assertEqual(asyncio.run(go()), [])

    def test_errors_from_the_source_still_surface(self):
        async def source():
            yield 1
            raise OSError("gone")

        async def go():
            return [item async for item in closing.cut(source())]

        with self.assertRaises(OSError):
            asyncio.run(go())


    def test_a_stream_that_never_pauses_still_ends(self):
        async def source():
            while True:
                await asyncio.sleep(0)
                yield "frame"

        async def go():
            count = 0
            async for _ in closing.cut(source()):
                count += 1
                if count == 10:
                    closing.begin()
            return count

        self.assertGreaterEqual(asyncio.run(asyncio.wait_for(go(), 2)), 10)


class TestInstall(Closing):
    def test_the_signal_starts_closing_before_the_old_handler_runs(self):
        seen = []
        previous = {sig: signal.getsignal(sig) for sig in closing.SIGNALS}
        self.addCleanup(lambda: [signal.signal(sig, handler) for sig, handler in previous.items()])
        for sig in closing.SIGNALS:
            signal.signal(sig, lambda signum, frame: seen.append(signum))

        async def go():
            self.assertTrue(closing.install())
            closing.install()
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
            await asyncio.sleep(0)
            return closing.closing()

        self.assertTrue(asyncio.run(go()))
        self.assertEqual(seen, [signal.SIGTERM])


class TestHubStreams(Case):
    def setUp(self):
        super().setUp()
        closing.reset()
        self.addCleanup(closing.reset)

    def test_the_event_stream_ends_when_the_hub_closes(self):
        async def go():
            response = await server.event_stream(token=TOKEN, ping=60, x_diablo_token=None)
            body = response.body_iterator
            first = await asyncio.wait_for(body.__anext__(), 1)
            closing.begin()
            rest = await asyncio.wait_for(_drain(body), 1)
            return first, rest

        first, rest = asyncio.run(go())
        self.assertIn("retry: 3000", first)
        self.assertEqual(rest, [])
        self.assertEqual(server._subs, set())

    def test_the_restarting_event_still_reaches_the_stream(self):
        async def go():
            response = await server.event_stream(token=TOKEN, ping=60, x_diablo_token=None)
            body = response.body_iterator
            await asyncio.wait_for(body.__anext__(), 1)
            events.publish({"kind": "restarting"})
            closing.begin()
            return await asyncio.wait_for(_drain(body), 1)

        rest = asyncio.run(go())
        self.assertEqual(len(rest), 1)
        self.assertIn('"restarting"', rest[0])

    def test_the_snapshot_carries_its_size(self):
        db.add_message("phone", "user", "hello", {"section": "diablo"})
        response = self.client.get("/v1/standby/snapshot", headers=HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(int(response.headers[standby.SIZE_HEADER]), len(response.content))

    def test_no_snapshot_is_started_while_closing(self):
        closing.begin()
        response = self.client.get("/v1/standby/snapshot", headers=HEADERS)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.headers[standby.RESTARTING_HEADER], "1")

    def test_a_snapshot_in_progress_stops_and_leaves_no_file(self):
        for i in range(1000):
            db.add_message("phone", "user", f"line {i}", None)
        patch = mock.patch.object(db, "SNAPSHOT_CHECK_OPS", 100)
        patch.start()
        self.addCleanup(patch.stop)
        before = set(Path(standby.tempfile.gettempdir()).glob("diablo-snapshot-*.db"))
        with self.assertRaises(sqlite3.OperationalError):
            standby.snapshot(lambda: True)
        after = set(Path(standby.tempfile.gettempdir()).glob("diablo-snapshot-*.db"))
        self.assertEqual(after - before, set())


class ShortPi(FakePi):
    def handle(self, request):
        if request.url.path == "/v1/standby/snapshot":
            data = Path(self.path).read_bytes()
            return httpx.Response(200, content=data[: len(data) // 2],
                                  headers={"ETag": '"1"', standby.SIZE_HEADER: str(len(data))})
        return super().handle(request)


class RestartingPi(FakePi):
    def handle(self, request):
        if request.url.path == "/v1/standby/snapshot":
            return httpx.Response(503, json={"detail": "restarting"}, headers={standby.RESTARTING_HEADER: "1"})
        return super().handle(request)


class TestStandbyPull(Case):
    def setUp(self):
        super().setUp()
        self.config = STANDBY_CONFIG
        self.pi = ShortPi(self.tmp.name)

    def test_a_snapshot_cut_short_is_thrown_away(self):
        db.add_message("phone", "user", "kept", None)

        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.pi.handle)) as client:
                await standby.step(client, server.MAIN_SOURCES, now=1000)

        with self.assertRaises(ValueError):
            asyncio.run(go())
        self.assertEqual([m["text"] for m in db.get_messages(10)], ["kept"])
        self.assertIn("cut short", standby._state["pull_error"])

    def test_a_restarting_pi_skips_the_pull_quietly(self):
        db.add_message("phone", "user", "kept", None)
        folder = Path(self.tmp.name) / "restarting"
        folder.mkdir()
        pi = RestartingPi(str(folder))

        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(pi.handle)) as client:
                await standby.step(client, server.MAIN_SOURCES, now=1000)

        asyncio.run(go())
        self.assertEqual([m["text"] for m in db.get_messages(10)], ["kept"])
        self.assertNotIn("pull_error", standby._state)


if __name__ == "__main__":
    unittest.main()

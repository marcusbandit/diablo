"""The ears' head start (voice/headstart.py) against the real hub (hub/headstart.py) over a real connection. Every line here is
invented, and only the claude CLI behind the hub is a stand-in."""

import asyncio
import base64
import contextlib
import json
import socket
import sys
import unittest
from pathlib import Path

import httpx
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hub import brains, db, server
from test_head_start import LINE, MORE, REPLY, Ahead, FakeClaude
from voice import headstart

LONG = "It is ninety metres tall. " + "A stone stair goes all the way up inside. " * 4 + "It opens at nine."


class Whole(Ahead):
    def setUp(self):
        super().setUp()
        headstart._client.clear()
        self.addCleanup(headstart._client.clear)

    @contextlib.asynccontextmanager
    async def hub(self, cli):
        """The hub on a port of its own, without the work it does beside answering."""
        listening = socket.create_server(("127.0.0.1", 0))
        serving = uvicorn.Server(uvicorn.Config(server.app, lifespan="off", log_level="error"))
        task = asyncio.create_task(serving.serve([listening]))
        try:
            with self.claude(cli):
                await self.until(lambda: serving.started)
                yield {"hub_url": f"http://127.0.0.1:{listening.getsockname()[1]}", "hub_token": "test-token"}
        finally:
            cli.go.set()
            client = headstart._client.pop("client", None)
            if client is not None:
                await asyncio.to_thread(client.close)
            serving.should_exit = True
            await asyncio.wait_for(task, 10)

    @staticmethod
    def head(cfg, text=LINE, client_id="desk-1", let_go=None):
        return headstart.Head(cfg, text, client_id, lambda: {"text": text, "source": "voice", "client_id": client_id, "unsaid": []},
                              voice=lambda item, persona, spec: item["say"], let_go=let_go)


class TestTheTwoTogether(Whole):
    def test_the_hub_says_it_takes_them(self):
        async def run():
            async with self.hub(FakeClaude()) as cfg:
                self.assertTrue(await asyncio.to_thread(headstart.allowed, cfg))

        asyncio.run(run())

    def test_a_kept_line_was_answered_before_he_was_done_and_is_one_turn(self):
        async def run():
            cli = FakeClaude()
            async with self.hub(cli) as cfg:
                head = self.head(cfg)
                await self.until(lambda: head.said_at is not None)
                self.assertEqual(db.get_messages(10), [])
                self.assertTrue(await asyncio.to_thread(head.keep, LINE, 900))
                lines = [json.loads(line) for line in await asyncio.to_thread(lambda: list(head.lines()))]
            self.assertEqual([line["say"] for line in lines if "say" in line], [REPLY])
            self.assertIn("done", lines[-1])
            self.assertEqual([(each["role"], each["text"]) for each in db.get_messages(10)], [("user", LINE), ("assistant", REPLY)])
            self.assertEqual(len(cli.held), 1)

        asyncio.run(run())

    def test_a_line_he_goes_on_with_leaves_nothing_and_the_whole_one_is_answered_once(self):
        async def run():
            cli, let_go = FakeClaude(LONG), []
            cli.go.clear()
            async with self.hub(cli) as cfg:
                first = self.head(cfg, let_go=let_go.append)
                await self.until(lambda: first.said_at is not None)
                first.drop()
                self.assertTrue(await asyncio.to_thread(first.settled.wait, 5))
                await self.until(lambda: not brains.busy("main"))
                self.assertEqual(len(let_go), 1)
                self.assertTrue(LONG.startswith(let_go[0]), let_go)
                self.assertEqual(cli.held, [])
                self.nothing_left()
                cli.go.set()
                whole = self.head(cfg, MORE, "desk-2")
                await self.until(lambda: whole.said_at is not None)
                self.assertTrue(await asyncio.to_thread(whole.keep, MORE, 900))
                await asyncio.to_thread(lambda: list(whole.lines()))
            self.assertEqual([(each["role"], each["text"]) for each in db.get_messages(10)], [("user", MORE), ("assistant", LONG)])
            self.assertEqual(len(cli.held), 1)

        asyncio.run(run())

    def test_ears_that_vanish_leave_nothing(self):
        async def run():
            cli = FakeClaude(LONG)
            cli.go.clear()
            async with self.hub(cli) as cfg:
                head = self.head(cfg)
                await self.until(lambda: head.said_at is not None)
                head._over = True
                await asyncio.to_thread(head._hang_up)
                await self.until(lambda: not brains.busy("main") and not cli.held)
                self.nothing_left()

        asyncio.run(run())

    def test_the_phones_own_line_is_answered_ahead_with_the_picture_it_sent_before(self):
        picture = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")

        def asks(cfg):
            with httpx.Client(base_url=cfg["hub_url"], headers={"X-Diablo-Token": cfg["hub_token"]}, timeout=20) as phone:
                ref = phone.post("/v1/chat/picture", content=picture, headers={"Content-Type": "image/png"}).json()["ref"]
                line = {"text": LINE, "source": "phone", "client": "assist", "input": "voice", "transcript": "hub", "section": "diablo", "client_id": "assist-1",
                        "where": ["Meals"], "context": ["The meals page is open"], "images": [{"ref": ref}], "stream": True, "tentative": True}
                got = []
                with phone.stream("POST", "/v1/chat", json=line) as answer:
                    for each in answer.iter_lines():
                        got.append(json.loads(each))
                        if "say" in got[-1]:
                            got.append({"kept": phone.post("/v1/chat/settle", json={"client_id": "assist-1", "keep": True, "text": LINE}).json()["state"]})
                return got

        async def run():
            cli = FakeClaude()
            async with self.hub(cli) as cfg:
                got = await asyncio.to_thread(asks, cfg)
            self.assertEqual([each["say"] for each in got if "say" in each], [REPLY])
            self.assertEqual([each["kept"] for each in got if "kept" in each], ["kept"])
            self.assertIn("done", got[-1])
            self.assertEqual(len(cli.held), 1)
            self.assertIn("image", [each.get("type") for each in cli.held[0]["text"]])

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()

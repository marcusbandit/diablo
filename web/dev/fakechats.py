"""The chat apps of the fake hub. Each is the fake of its tests (tests/fakeslack.py, tests/fakediscord.py), in this process, set up
with the tokens at the top of that file. The code of the page is sent to the bot by itself a few seconds after it is made."""

import asyncio
import sys
import time
from pathlib import Path

import httpx

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[2] / "tests")]

import fakediscord  # noqa: E402
import fakeslack  # noqa: E402

SENDS_S = 6
_kept = set()


async def pairs(app, kept, open_, send):
    """Sends the code of the app's page once it is a few seconds old, while its line is open."""
    from hub.parts.chats import pairing

    number = 0
    while not kept.done():
        await asyncio.sleep(1)
        code = pairing._codes.get(app)
        if code and open_() and time.time() > code.until - pairing.GOOD_S + SENDS_S:
            number += 1
            await send(code.code, number)


async def slack():
    from hub.parts.slack import line, wire

    fake = fakeslack.Slack()
    wire.transport = httpx.MockTransport(fake)
    really = wire.socket
    async with fake.line():
        local, fake.address = fake.address, "wss://slack.example.com/line"

        async def socket(token):
            await really(token)
            return local

        wire.socket = socket
        await pairs("slack", asyncio.create_task(line.run()), lambda: fake.socket is not None,
                    lambda code, n: fake.says("events_api", fakeslack.message(code, ts=f"17000001{n:02d}.000001")))


async def discord():
    from hub.parts.discord import line, wire

    fake = fakediscord.Discord()
    wire.transport = httpx.MockTransport(fake)
    async with fake.line():
        await pairs("discord", asyncio.create_task(line.run()), lambda: fake.socket is not None,
                    lambda code, n: fake.says("MESSAGE_CREATE", fakediscord.message(code, id=str(5000 + n))))


def start():
    for each in (slack, discord):
        task = asyncio.create_task(each())
        _kept.add(task)

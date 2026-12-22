"""The chat apps of the fake hub. Slack is tests/fakeslack.py, in this process: its tokens are the two at the
top of that file, and the code of the page is sent to the bot by itself a few seconds after it is made."""

import asyncio
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.append(str(Path(__file__).resolve().parents[2] / "tests"))

import fakeslack  # noqa: E402

SENDS_S = 6
_kept = set()


async def slack():
    from hub.parts.chats import pairing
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
        kept, number = asyncio.create_task(line.run()), 0
        while not kept.done():
            await asyncio.sleep(1)
            code = pairing._codes.get("slack")
            if code and fake.socket is not None and time.time() > code.until - pairing.GOOD_S + SENDS_S:
                number += 1
                await fake.says("events_api", fakeslack.message(code.code, ts=f"17000001{number:02d}.000001"))


def start():
    task = asyncio.create_task(slack())
    _kept.add(task)

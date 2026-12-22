"""The chat apps of the fake hub. Each is the fake of its tests (tests/fakeslack.py, tests/fakediscord.py, tests/fakewhatsapp.py, tests/fakesignal.py), in this process, set up
with the tokens at the top of that file. The code of the page is sent to the bot by itself a few seconds after it is made."""

import asyncio
import contextlib
import random
import struct
import sys
import time
import zlib
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.append(str(Path(__file__).resolve().parents[2] / "tests"))

import fakediscord  # noqa: E402
import fakeslack  # noqa: E402
import fakesignal  # noqa: E402
import fakewhatsapp  # noqa: E402

SENDS_S = 6
_kept = set()
_whatsapp, _signal = fakewhatsapp.Bridge(), fakesignal.Bridge()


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


def picture(across=33, scale=8):
    """A picture that looks like a QR code and is none."""
    dice, corners = random.Random(1), ((0, 0), (0, across - 7), (across - 7, 0))

    def dark(row, column):
        for top, left in corners:
            r, c = row - top, column - left
            if -1 <= r <= 7 and -1 <= c <= 7:
                ring = max(abs(r - 3), abs(c - 3))
                return ring in (0, 1, 3)
        return dice.random() < 0.5

    rows = [bytes(255 * (not dark(row, column)) for column in range(across) for _ in range(scale)) for row in range(across)]
    edge, side = b"\xff" * scale * 2, (across + 4) * scale
    lines = [b"\x00" + b"\xff" * side] * scale * 2
    raw = b"".join([*lines, *(b"\x00" + edge + row + edge for row in rows for _ in range(scale)), *lines])
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def programs(**each):
    """Gives each program its fake: nothing is fetched, and nothing is started."""
    from hub.parts.chats import program

    async def ready(which):
        await asyncio.sleep(1)
        return program.folder(which) / "program"

    def running(path, *args, **more):
        return each[path.parent.name].running(path, *args, **more)

    program.ready, program.running, program.room = ready, running, lambda: 2000


async def scans(app, scan):
    """His phone, which scans a code a few seconds after it is there."""
    from hub.parts.chats import keeping

    while True:
        await asyncio.sleep(0.5)
        if keeping.state(app).scan:
            await asyncio.sleep(SENDS_S)
            with contextlib.suppress(Exception):
                await scan()


async def whatsapp():
    from hub import tts
    from hub.parts.whatsapp import bridge, line

    fake = _whatsapp
    fakewhatsapp.PNG = picture()
    bridge.transport = httpx.MockTransport(fake)
    tts._ffmpeg = lambda: "/bin/true"
    _kept.add(asyncio.create_task(scans("whatsapp", fake.scans)))
    await pairs("whatsapp", asyncio.create_task(line.run()), lambda: line.now["me"],
                lambda code, n: fake.tells("message", fakewhatsapp.message(code, id=f"IN{n}")))


async def signal():
    from hub.parts.signal import line

    async def scan():
        _signal.scans()

    async def send(code, n):
        _signal.tells(fakesignal.message(code, at=1700000001000 + n))

    _kept.add(asyncio.create_task(scans("signal", scan)))
    await pairs("signal", asyncio.create_task(line.run()), lambda: line.now["me"], send)


def start():
    programs(whatsapp=_whatsapp, signal=_signal)
    for each in (slack, discord, whatsapp, signal):
        task = asyncio.create_task(each())
        _kept.add(task)

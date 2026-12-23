"""A spoken line on its way to a phone while it is still being made: frames, each a letter, its length in two bytes and
that many bytes.

    h   once, first: {"codec": "opus" or "pcm", "rate", "skip"}; skip is the samples to leave out at the start
    s   sound: one Opus packet of 20 ms, or a piece of 16 bit mono samples
    f   once, when they are known: [[share, feeling]], what the face shows and from where in the line (hub/feelings.py)
    e   the line is whole. A stream that stops without it broke off
"""

import asyncio
import json
import logging
import threading

log = logging.getLogger("diablo.speech")

TYPE = "application/x-diablo-speech"
MOST = 32000


def frame(letter, data=b""):
    return letter.encode() + len(data).to_bytes(2, "big") + data


def _sound(packets):
    return b"".join(frame("s", packet[at:at + MOST]) for packet in packets for at in range(0, len(packet), MOST))


def frames(sounds, felt, felt_last):
    """The frames of what tts.stream hands out. felt answers the feelings once they are known, felt_last after a short wait."""
    head, told = None, False
    for about, packets in sounds:
        out = b""
        if head is None:
            head = about
            out = frame("h", json.dumps(about).encode())
        found = None if told else felt()
        if found:
            told = True
            out += frame("f", json.dumps(found).encode())
        yield out + _sound(packets)
    found = None if told else felt_last()
    yield (frame("f", json.dumps(found).encode()) if found else b"") + frame("e")


class Going:
    """One line being made on a thread of its own, so a phone that hangs up ends the request to the voice at its next piece."""

    def __init__(self, sounds, felt, felt_last, over):
        self._make = lambda: frames(sounds(), felt, felt_last)
        self._over = over
        self._out = asyncio.Queue()
        self._loop = asyncio.get_running_loop()
        self._stop = threading.Event()
        threading.Thread(target=self._run, name="speech", daemon=True).start()

    def _tell(self, kind, value=None):
        try:
            self._loop.call_soon_threadsafe(self._out.put_nowait, (kind, value))
        except RuntimeError:
            self._stop.set()

    def _run(self):
        try:
            made = self._make()
            try:
                for piece in made:
                    if self._stop.is_set():
                        break
                    self._tell("piece", piece)
            finally:
                made.close()
        except Exception as error:
            self._tell("failed", error)
        else:
            self._tell("over")
        finally:
            try:
                self._over()
            except Exception:
                log.exception("what the voice said could not be kept")

    async def first(self):
        """The first piece, or what kept the voice from making one."""
        kind, value = await self._out.get()
        if kind == "failed":
            raise value
        return value or b""

    async def all(self, first):
        try:
            yield first
            while True:
                kind, value = await self._out.get()
                if kind == "failed":
                    log.warning("a spoken line broke off: %s", type(value).__name__)
                if kind != "piece":
                    return
                yield value
        finally:
            self._stop.set()

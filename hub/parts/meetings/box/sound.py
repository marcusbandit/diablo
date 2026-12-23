"""The sound of a meeting on its way between the page (sound.js) and the hub: 8000 Hz, 16 bit, mono, in pieces of 20 ms."""

import array
import asyncio
import base64
import sys
import time
from collections import deque

RATE = 8000
PIECE_S = 0.02
PIECE = int(RATE * PIECE_S) * 2
SILENCE = bytes(PIECE)
BEHIND = 10
HAND = RATE * 2
HELD = RATE * 2 * 180


def mixed(pieces):
    """Several sounds as one."""
    if len(pieces) == 1:
        return pieces[0]
    held = [array.array("h", each) for each in pieces]
    if sys.byteorder == "big":
        for each in held:
            each.byteswap()
    out = array.array("h", (max(-32768, min(32767, sum(each))) for each in zip(*held)))
    if sys.byteorder == "big":
        out.byteswap()
    return out.tobytes()


class Ears:
    """What is said in the meeting, as one stream that never stands still: a page that has nothing to play, or hangs, gives silence, so
    the hub can tell the time by the sound alone. A page may play from more than one of its frames, and those are mixed."""

    def __init__(self, tell, clock=time.monotonic):
        self.tell, self.clock = tell, clock
        self.began, self.sent = clock(), 0
        self.waiting = {}

    def late(self):
        """How many pieces the stream is behind the clock."""
        return int((self.clock() - self.began) / PIECE_S) - self.sent

    def put(self, source, piece):
        if len(piece) != PIECE:
            return
        self.waiting.setdefault(source, deque(maxlen=2 * BEHIND)).append(piece)
        first = max(self.waiting, key=lambda each: len(self.waiting[each]))
        while self.waiting.get(first):
            now = [held.popleft() for held in self.waiting.values() if held]
            if self.late() > -BEHIND:
                self.send(mixed(now))
        self.waiting = {each: held for each, held in self.waiting.items() if held or each == source}

    def send(self, piece):
        self.sent += 1
        self.tell(piece)

    def fill(self):
        """Puts silence where nothing came."""
        while self.late() > BEHIND:
            self.send(SILENCE)

    async def keep(self):
        while True:
            self.fill()
            await asyncio.sleep(PIECE_S)


class Mouth:
    """What the hub says, on its way to the page. The page asks for it (`more`) and plays it in real time, so nothing of it is ever
    in the reach of the site's own scripts under a name they could call."""

    def __init__(self):
        self.held, self.hushed, self.asker, self.page = bytearray(), False, None, 0

    def play(self, pcm):
        self.held += pcm[:max(0, HELD - len(self.held))]
        self.wake()

    def hush(self):
        """Forgets what was not heard yet."""
        self.held.clear()
        self.hushed, self.page = True, 0
        self.wake()

    def left(self):
        """How many milliseconds wait to be heard."""
        return round(len(self.held) / (RATE * 2) * 1000) + self.page

    def wake(self):
        if self.asker and not self.asker.done():
            self.asker.set_result(True)

    async def more(self):
        """The next sound for the page, once there is some. A frame that asks later takes the place of the one before it."""
        if self.asker and not self.asker.done():
            self.asker.set_result(False)
        if not self.held and not self.hushed:
            self.asker = asyncio.get_running_loop().create_future()
            if not await self.asker:
                return None
        now, self.held = bytes(self.held[:HAND]), self.held[HAND:]
        found = {"hush": self.hushed, "sound": base64.b64encode(now).decode()}
        self.hushed = False
        self.page += round(len(now) / (RATE * 2) * 1000)
        return found

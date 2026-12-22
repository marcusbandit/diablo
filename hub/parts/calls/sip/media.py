"""The sound of a call on its way: one socket for RTP and one clock that sends a frame and takes a frame every 20 ms.

We send first and never stop, silence too, which opens the way through the router and keeps it open. Their sound is taken from wherever it comes,
and ours goes back there, since a provider knows its own address better than its SDP does. On a locked call only sound under their key can move
it. In the clear it stays with the first who sent something fitting, until that one falls silent or they say in SDP that it moved. No RTCP is sent
or read."""

import asyncio
import contextlib
import logging
import secrets
import socket
from collections import deque

from ...dialogue.line import FRAME, FRAME_S, seconds
from . import sound, srtp

logger = logging.getLogger(__name__)

WELL = 500
"""How many packets are read at once at most, and how many frames one pause can be long."""
BEHIND = 3000
"""How many frames wait for somebody to hear them. The oldest go first."""
HELD = 50
"""On hold only every so many frames goes out, enough to keep the way open (RFC 6263)."""
MOVED_S = 1


def opened():
    """A socket for RTP, on an even port as old equipment expects it."""
    for _ in range(20):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setblocking(False)
        sock.bind(("0.0.0.0", 0))
        if sock.getsockname()[1] % 2 == 0:
            break
        sock.close()
    else:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setblocking(False)
        sock.bind(("0.0.0.0", 0))
    with contextlib.suppress(OSError):
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, 46 << 2)
    return sock


class Media:
    """Both ways of the sound. `on_silent` is called once when nothing of theirs came for `silent` seconds."""

    def __init__(self, silent, on_silent=None):
        self.sock = opened()
        self.port = self.sock.getsockname()[1]
        self.silent = silent
        self.on_silent = on_silent
        self.theirs = None
        self.where = None
        self.moved = 0.0
        self.named = False
        self.locks = {}
        self.lock = None
        self.unlock = None
        self.evening = sound.Evening()
        self.waiting = bytearray()
        self.frames = deque(maxlen=BEHIND)
        self.came = asyncio.Event()
        self.pressing = deque()
        self.pressed = 0
        self.number = secrets.randbelow(1 << 15)
        self.stamp = secrets.randbits(32)
        self.secrets = {}
        self.source = secrets.randbits(32)
        self.marked = True
        self.heard_at = 0.0
        self.ticks = 0
        self.pace = None
        self.timer = None
        self.loop = asyncio.get_running_loop()

    def begin(self, theirs, secrets_of_ours):
        """Starts both ways, from this moment."""
        self.secrets = secrets_of_ours
        self._drain(drop=True)
        self.change(theirs)
        self.heard_at = self.loop.time()
        self.pace = sound.Pace(self.loop.time(), FRAME_S)
        self.loop.add_reader(self.sock.fileno(), self._drain)
        self._tick()

    def change(self, theirs):
        """Takes up what they agreed to now: the address, the code, the key and who is on hold."""
        before, self.theirs = self.theirs, theirs
        if before is None or (before.host, before.port) != (theirs.host, theirs.port):
            self.where, self.moved, self.named = (theirs.host, theirs.port), 0.0, False
        if theirs.crypto is not None and (before is None or before.crypto != theirs.crypto):
            suite = theirs.crypto.suite
            if suite not in self.locks:
                self.locks[suite] = srtp.Lock(self.secrets[suite], suite)
            self.lock = self.locks[suite]
            if before is None or (before.crypto.secret, before.crypto.suite, before.crypto.mki) != (theirs.crypto.secret, suite, theirs.crypto.mki):
                self.unlock = srtp.Unlock(theirs.crypto.secret, suite, theirs.crypto.mki)
        self.heard_at = self.loop.time()

    def stop(self):
        """Ends both ways. What was heard before stays to be read."""
        if self.timer is not None:
            self.timer.cancel()
        if self.sock.fileno() >= 0:
            self.loop.remove_reader(self.sock.fileno())
            self.sock.close()
        self.pace = self.timer = None
        self.waiting.clear()
        while self.pressing:
            self._done(self.pressing.popleft(), False)
        self.came.set()

    @staticmethod
    def _done(press, worked):
        if press[2] is not None and not press[2].done():
            press[2].set_result(worked)

    def play(self, pcm):
        if self.pace is not None:
            self.waiting += pcm

    def left(self):
        return seconds(self.waiting)

    def hush(self):
        left = self.left()
        self.waiting.clear()
        return left

    async def press(self, keys):
        """Presses the keys one after the other, and what waits to be said goes on behind them. False when they take none."""
        if self.pace is None or self.theirs.keys is None or not keys or any(key not in sound.KEYS for key in keys):
            return False
        steps = [step for key in keys for step in sound.presses(key)]
        done = self.loop.create_future()
        self.pressing.extend((step[0] if step else None, bool(step and step[1]), None) for step in steps[:-1])
        self.pressing.append((None, False, done))
        return await done

    def _tick(self):
        try:
            self._drain()
            frames, skipped = self.pace.due(self.loop.time())
            for _ in range(min(frames, WELL)):
                self.frames.append(self.evening.take())
            if frames:
                self.came.set()
            if skipped:
                self.stamp += skipped * sound.STEP
                self.marked = True
            for _ in range(frames - skipped):
                self._send()
        except Exception as error:
            logger.error("call: a frame of sound failed with %s", type(error).__name__)
        if self.pace is None:
            return
        self.timer = self.loop.call_at(self.pace.next(), self._tick)
        if self.theirs.sends and self.loop.time() - self.heard_at > self.silent and self.on_silent is not None:
            tell, self.on_silent = self.on_silent, None
            tell()

    def _send(self):
        self.ticks += 1
        law, kind, data = self.theirs.law, self.theirs.kind, None
        stamp, marked = self.stamp, self.marked
        if not self.theirs.hears:
            if self.ticks % HELD or self.where[0] == "0.0.0.0":
                self.stamp += sound.STEP
                return
        elif self.pressing:
            press = self.pressing.popleft()
            data, first, _ = press if self.theirs.keys is not None else (None, False, None)
            if data is not None:
                self.pressed = stamp if first else self.pressed
                kind, stamp, marked = self.theirs.keys, self.pressed, first
            self._done(press, True)
        elif self.waiting:
            frame = bytes(self.waiting[:FRAME])
            del self.waiting[:FRAME]
            data = sound.encode(law, frame.ljust(FRAME, b"\0"))
        if data is None:
            data = sound.QUIET[law] * sound.STEP
        raw = sound.Packet(kind, self.number, stamp % sound.AROUND, self.source, data, marked).write()
        self.number = (self.number + 1) % 0x10000
        self.stamp += sound.STEP
        self.marked = False
        with contextlib.suppress(OSError):
            self.sock.sendto(self.lock(raw) if self.lock is not None else raw, self.where)

    def _drain(self, drop=False):
        """Reads everything that is there, so a pause of the loop makes nothing late that came in time."""
        for _ in range(WELL):
            try:
                raw, where = self.sock.recvfrom(4096)
            except OSError:
                return
            if not drop:
                self._take(raw, where)

    def _take(self, raw, where):
        named = where == (self.theirs.host, self.theirs.port)
        if self.lock is None and not named and (self.named or where != self.where and self.moved and self.loop.time() - self.moved < MOVED_S):
            return
        if self.unlock is not None:
            raw = self.unlock(raw)
        packet = sound.read(raw) if raw is not None else None
        if packet is None or packet.kind not in (sound.A_LAW, sound.U_LAW, sound.COMFORT, self.theirs.kind, self.theirs.keys):
            return
        self.where, self.named = where, self.named or named
        self.moved = self.heard_at = self.loop.time()
        law = self.theirs.law if packet.kind == self.theirs.kind else packet.kind
        if law in (sound.A_LAW, sound.U_LAW) and packet.kind != self.theirs.keys and packet.data:
            self.evening.put(packet, sound.decode(law, packet.data))

    async def heard(self):
        """Every frame there is, until it stops."""
        while True:
            while self.frames:
                yield self.frames.popleft()
            if self.pace is None:
                return
            self.came.clear()
            await self.came.wait()

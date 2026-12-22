"""The sound of a phone call as it travels: G.711 to and from 16 bit sound, RTP around it, a buffer that evens out what arrives unevenly,
and the keys of a phone.

Sound inside the hub is what hub/parts/dialogue/line.py says: 16 bit mono, little endian, 8000 samples a second."""

import functools
import struct
from dataclasses import dataclass

from ...dialogue.line import FRAME, RATE, SILENCE, WIDTH

STEP = FRAME // WIDTH
"""Samples in one frame, which is also how far the clock of RTP goes with it."""
A_LAW, U_LAW, COMFORT = 8, 0, 13
QUIET = {A_LAW: b"\xd5", U_LAW: b"\xff"}
KEYS = "0123456789*#"
VOLUME = 10
PRESSED, ENDS, BETWEEN = 5, 3, 5
"""How many frames a key is held, how often its end is said, and how long the quiet after it is."""
AROUND = 1 << 32
SAMPLES = 1 << 16


def _from_a(code):
    code ^= 0x55
    size, segment = (code & 15) << 4, code >> 4 & 7
    size = size + 8 if not segment else size + 0x108 << segment - 1
    return size if code & 0x80 else -size


def _from_u(code):
    code ^= 0xFF
    size = ((code & 15) << 3) + 0x84 << (code >> 4 & 7)
    return 0x84 - size if code & 0x80 else size - 0x84


def _to_a(sample):
    sample >>= 3
    mask = 0xD5 if sample >= 0 else 0x55
    size = sample if sample >= 0 else ~sample
    segment = max(0, size.bit_length() - 5)
    return (segment << 4 | size >> max(1, segment) & 15) ^ mask


def _to_u(sample):
    sample >>= 2
    mask = 0xFF if sample >= 0 else 0x7F
    size = min(abs(sample), 8159) + 33
    segment = max(0, size.bit_length() - 6)
    return (0x7F if segment > 7 else segment << 4 | size >> segment + 1 & 15) ^ mask


@functools.lru_cache
def _heard(law):
    """The low and the high byte of every code of the law."""
    sizes = [(_from_a if law == A_LAW else _from_u)(code) & 0xFFFF for code in range(256)]
    return bytes(size & 255 for size in sizes), bytes(size >> 8 for size in sizes)


@functools.lru_cache
def _said(law):
    """The code of every sample, by its 16 bits."""
    code, same = (_to_a, 8) if law == A_LAW else (_to_u, 4)
    return b"".join(bytes([code(bits - SAMPLES if bits >= SAMPLES // 2 else bits)]) * same for bits in range(0, SAMPLES, same))



def ready():
    """Builds the tables, so that the first frame of a call is as fast as the rest."""
    for law in (A_LAW, U_LAW):
        _heard(law), _said(law)


def decode(law, data):
    low, high = _heard(law)
    pcm = bytearray(len(data) * WIDTH)
    pcm[0::2] = data.translate(low)
    pcm[1::2] = data.translate(high)
    return bytes(pcm)


def encode(law, pcm):
    return bytes(map(_said(law).__getitem__, struct.unpack(f"<{len(pcm) // WIDTH}H", pcm)))


@dataclass(frozen=True)
class Packet:
    """One packet of RTP."""

    kind: int
    number: int
    stamp: int
    source: int
    data: bytes
    marked: bool = False

    def write(self):
        return struct.pack("!BBHII", 0x80, self.marked << 7 | self.kind, self.number, self.stamp, self.source) + self.data


def body_at(raw):
    """Where what an RTP packet carries begins, or 0 when it is no RTP packet."""
    if len(raw) < 12 or raw[0] >> 6 != 2:
        return 0
    at = 12 + 4 * (raw[0] & 15)
    if raw[0] & 0x10:
        if len(raw) < at + 4:
            return 0
        at += 4 + 4 * int.from_bytes(raw[at + 2:at + 4], "big")
    return at if at <= len(raw) else 0


def read(raw):
    """The packet, or None for anything that is no RTP packet with something in it."""
    at = body_at(raw)
    if not at:
        return None
    end = len(raw) - (raw[-1] if raw[0] & 0x20 else 0)
    if end < at:
        return None
    _, kind, number, stamp, source = struct.unpack_from("!BBHII", raw)
    return Packet(kind & 0x7F, number, stamp, source, bytes(raw[at:end]), bool(kind & 0x80))


class Evening:
    """What arrives unevenly comes out evenly: put() takes packets as they come, take() gives a frame every time it is asked. Sound waits 40 ms
    here, 60 when some came too late, and 40 again after ten good seconds. What is lost comes out as silence and what is late is dropped.

    The sound lies on one strip that begins at `next`, the stamp of the next sample to come out, so the order of the packets and how long
    each is do not matter."""

    LEAST, MOST = 2 * STEP, 3 * STEP
    FAR = RATE
    LOOKS, CALM = 100, 500
    ASTRAY = 5

    def __init__(self):
        self.strip = bytearray()
        self.next = None
        self.source = None
        self.wait = self.LEAST
        self.early = []
        self.good = 0
        self.astray = 0
        self.late = 0

    def _begin(self, packet):
        self.strip.clear()
        self.source = packet.source
        self.next = (packet.stamp - self.wait) % AROUND
        self.early.clear()
        self.astray = 0

    def put(self, packet, pcm):
        if self.next is None or packet.source != self.source:
            self._begin(packet)
        ahead = (packet.stamp - self.next + AROUND // 2) % AROUND - AROUND // 2
        if not 0 <= ahead <= self.FAR:
            self.late += 1
            self.astray += 1
            if self.astray < self.ASTRAY and not (packet.marked and abs(ahead) > self.FAR):
                if -self.FAR < ahead < 0:
                    self._wait_longer()
                return
            self._begin(packet)
            ahead = self.wait
        self.astray = 0
        self.good += 1
        self.early.append(ahead)
        at = ahead * WIDTH
        if len(self.strip) < at:
            self.strip.extend(bytes(at - len(self.strip)))
        self.strip[at:at + len(pcm)] = pcm
        if len(self.early) >= self.LOOKS:
            self._wait_less()

    def _wait_longer(self):
        """Only while the packets around it are not early as well: one straggler in good company is dropped and nothing else waits for it."""
        self.good = 0
        self.wait = min(self.wait + STEP, self.MOST)
        if max(self.early[-self.ASTRAY:], default=self.MOST) < self.MOST:
            self.next = (self.next - STEP) % AROUND
            self.strip[:0] = SILENCE

    def _wait_less(self):
        """The sender's clock may run faster than ours, and a pause of the net leaves everything behind it waiting too long."""
        if self.good >= self.CALM:
            self.wait, self.good = self.LEAST, 0
        over = max(0, min(self.early) - self.wait) // STEP * STEP
        self.early.clear()
        if over:
            del self.strip[:over * WIDTH]
            self.next = (self.next + over) % AROUND

    def take(self):
        if self.next is None:
            return SILENCE
        frame = bytes(self.strip[:FRAME])
        del self.strip[:FRAME]
        self.next = (self.next + STEP) % AROUND
        return frame.ljust(FRAME, b"\0")


def presses(key):
    """What one key of the phone sends, a frame at a time: (what the packet carries, whether it is the first), and None while it is quiet."""
    event = KEYS.index(key)
    for held in range(1, PRESSED + 1):
        yield struct.pack("!BBH", event, VOLUME, held * STEP), held == 1
    for _ in range(ENDS):
        yield struct.pack("!BBH", event, 0x80 | VOLUME, (PRESSED + 1) * STEP), False
    for _ in range(BETWEEN):
        yield None


class Pace:
    """Which frames are due, from one clock. After a pause it says how many were missed, so time stays right, and at most three go out at once."""

    BURST = 3

    def __init__(self, start, frame_s):
        self.start = start
        self.frame_s = frame_s
        self.done = 0

    def due(self, now):
        """(how many frames of time have gone by since the last time, how many of them are skipped when sending)."""
        frames = max(0, int((now - self.start) / self.frame_s + 1e-6) + 1 - self.done)
        self.done += frames
        return frames, max(0, frames - self.BURST)

    def next(self):
        return self.start + self.done * self.frame_s

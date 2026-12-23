"""A spoken line that comes in while it is still being said (docs/stt.md, A line that comes in as he talks).

A phone sends what it recorded every half second, each piece with the place it starts at, so a piece sent
twice changes nothing and one that was lost is asked for again. Any piece may ask for a reading of all that has come
so far, and the last one then carries only the end of the line.
"""

import struct
import threading
import time

from . import oggopus

KINDS = ("opus", "pcm")
RATE = 16000
MOST = 12
IDLE_S = 180.0

_lines = {}
_lock = threading.Lock()


class TooLong(Exception):
    """The line holds more than one clip may."""


def _prune(now):
    for key in [key for key, line in _lines.items() if now - line["at"] > IDLE_S]:
        del _lines[key]
    while len(_lines) > MOST:
        del _lines[min(_lines, key=lambda key: _lines[key]["at"])]


def add(owner, name, at, data, most, now=None):
    """How many bytes of the line are here once data, which starts at byte `at` of it, is. Less than at + len(data)
    when a piece before it is missing."""
    now = time.monotonic() if now is None else now
    with _lock:
        line = _lines.setdefault((owner, name), {"data": bytearray(), "at": now})
        line["at"] = now
        have = len(line["data"])
        if at <= have < at + len(data):
            if at + len(data) > most:
                raise TooLong
            line["data"] += data[have - at:]
        _prune(now)
        return len(line["data"])


def clip(owner, name, kind, end):
    """(the first `end` bytes of the line as a file, its name)."""
    with _lock:
        line = _lines.get((owner, name))
        data = bytes(line["data"][:end]) if line else b""
    if kind == "opus":
        packets, _ = oggopus.split(data)
        return (oggopus.ogg(packets, rate=RATE) if packets else b""), "line.ogg"
    data = data[:len(data) - len(data) % 2]
    return (struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(data), b"WAVE", b"fmt ", 16, 1, 1, RATE, RATE * 2, 2, 16,
                        b"data", len(data)) + data if data else b""), "line.wav"


def drop(owner, name=None):
    """The line has its words, so its sound goes. Without a name every line of this device does."""
    with _lock:
        for key in [key for key in _lines if key[0] == owner and name in (None, key[1])]:
            del _lines[key]

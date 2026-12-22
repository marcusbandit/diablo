"""Tells speech from quiet in their sound, by how loud it is against the quiet of this very line. It runs on every 20 ms of a call on the
hub's own loop, so it is plain arithmetic. What was said is for ears.py to tell.
"""

import array
import sys

from .line import RATE, WIDTH, seconds

FLOOR = 90.0
OVER = 3.0
STAY = 0.6
RISE, FALL = 0.01, 0.2
LOUDEST_FLOOR = 900.0
BEGIN_S = 0.06
STEP = 4


def loudness(pcm):
    """How loud a piece is: the root of the mean square of every STEP-th sample."""
    held = array.array("h", pcm[:len(pcm) - len(pcm) % WIDTH])
    if sys.byteorder == "big":
        held.byteswap()
    some = held[::STEP]
    return (sum(each * each for each in some) / len(some)) ** 0.5 if some else 0.0


class Quiet:
    """Takes the sound piece by piece. `talking` says whether somebody speaks now, `lasted` for how long without a stop, and
    `still` how long nobody has. It needs BEGIN_S of loud sound to believe that somebody began, so a click is nobody."""

    def __init__(self):
        self.floor = FLOOR
        self.talking = False
        self.lasted = self.still = 0.0
        self.loud = 0.0
        self.time = 0.0

    def feed(self, pcm):
        """How things stand after this piece: whether somebody speaks in it."""
        length, level = seconds(pcm), loudness(pcm)
        self.time += length
        over = level > max(self.floor * OVER * (STAY if self.talking else 1.0), FLOOR)
        rate = FALL if level < self.floor else RISE * (0.1 if over else 1.0)
        self.floor = min(max(self.floor + (level - self.floor) * rate, 1.0), LOUDEST_FLOOR)
        if over:
            self.loud += length
            self.still = 0.0
            if self.talking or self.loud >= BEGIN_S:
                self.lasted += length if self.talking else self.loud
                self.talking = True
        else:
            self.still += length
            self.loud = 0.0
            if self.still >= 0.1:
                self.talking, self.lasted = False, 0.0
        return self.talking


def wav(pcm, rate=RATE):
    """The sound as a wav file."""
    head = b"fmt " + (16).to_bytes(4, "little") + (1).to_bytes(2, "little") * 2 + rate.to_bytes(4, "little") + (rate * WIDTH).to_bytes(4, "little") + WIDTH.to_bytes(2, "little") + (16).to_bytes(2, "little")
    data = b"data" + len(pcm).to_bytes(4, "little") + pcm
    return b"RIFF" + (4 + len(head) + len(data)).to_bytes(4, "little") + b"WAVE" + head + data

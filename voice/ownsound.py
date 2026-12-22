"""When the ears' own audio is coming out of the speakers.

The mic hears the room, and the room includes Diablo's and Milim's voices and the chimes. The
speaker tap (voice/speakers.py) scores that audio with a second wake detector, but a score on
the digital signal says little about how the mic's detector will hear it: the same line scored
0.04 on the tap and fired the mic at 1.000 (2026-12-09, a proactive line with his name in it).
So the wake detector is not asked at all while the ears play something: whoever starts a sound
here opens an interval, and the loops that feed the detector skip every mic block stamped inside
an interval or the short tail after it.

Intervals are in monotonic seconds, the clock the mic stamps its blocks with.
"""

import threading
import time

TAIL_S = 0.35
KEEP_S = 60.0
MAX_OPEN_S = 45.0
OPEN_MARGIN_S = 5.0


class OwnSound:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._spans = []
        self._next = 0

    def open(self, at=None, expected=None):
        """A sound starts now, of `expected` seconds when that is known. Returns the token close() takes."""
        at = self._clock() if at is None else at
        with self._lock:
            self._next += 1
            self._spans.append([self._next, at, None, MAX_OPEN_S if expected is None else expected + OPEN_MARGIN_S])
            self._prune(at)
            return self._next

    def close(self, token, at=None):
        """That sound is over, or will be at `at`: the last sample leaves the speakers."""
        at = self._clock() if at is None else at
        with self._lock:
            for span in self._spans:
                if span[0] == token and span[2] is None:
                    span[2] = max(at, span[1])

    def extend(self, token, seconds):
        """That sound ends this much later than expected: it was held for a while (voice/playback.py)."""
        with self._lock:
            for span in self._spans:
                if span[0] == token and span[2] is None:
                    span[3] += max(0.0, seconds)

    def mark(self, start, end):
        """A sound of known length: a chime."""
        with self._lock:
            self._next += 1
            self._spans.append([self._next, start, max(end, start), 0.0])
            self._prune(start)

    def busy(self, at=None, tail=TAIL_S):
        """Whether a mic block stamped `at` can hold the ears' own audio: inside a sound, or no more
        than `tail` seconds after the last one ended."""
        at = self._clock() if at is None else at
        with self._lock:
            return any(start <= at and at <= (start + limit if end is None else end) + tail
                       for _, start, end, limit in self._spans)

    def ended(self):
        """When the last sound that is over ended, or None when there was none or one still plays."""
        with self._lock:
            if not self._spans or any(end is None for _, _, end, _ in self._spans[-1:]):
                return None
            return max(end for _, _, end, _ in self._spans if end is not None)

    def _prune(self, now):
        self._spans = [s for s in self._spans if (s[1] + s[3] if s[2] is None else s[2]) >= now - KEEP_S]


GATE = OwnSound()


def tail_of(cfg):
    try:
        return max(0.0, min(2.0, float((cfg or {}).get("ears.own_speech_tail_s", TAIL_S))))
    except (TypeError, ValueError):
        return TAIL_S


def gated(cfg=None, at=None, gate=None):
    """True while a mic block stamped `at` must not reach a wake detector. ears.own_speech_gate 0
    in the hub settings brings the old behaviour back."""
    value = str((cfg or {}).get("ears.own_speech_gate", "1")).strip().lower()
    if value in ("0", "false", "off", "no"):
        return False
    return (gate or GATE).busy(at, tail_of(cfg))


class Mute:
    """One per loop that feeds a wake detector: skip() says whether a mic block is left out, and
    resets the detector on the first block after, so nothing it heard from the speakers lingers.

    A block the echo canceller cleaned (voice/echo.py) is let through even inside a sound, with
    over set, so the caller can judge a name heard over its own voice more strictly. Moving
    between left out, cleaned and plain blocks resets the detector, so what is left of his own
    voice never carries into a gap where the stricter checks do not run."""

    def __init__(self, gate=None):
        self.gate = gate
        self.held = False
        self.over = False

    def skip(self, cfg, stamp, detector, cleaned=False):
        if gated(cfg, stamp, self.gate):
            if not cleaned:
                self.held, self.over = True, False
                return True
            if self.held or not self.over:
                detector.reset()
            self.held, self.over = False, True
            return False
        if self.held or self.over:
            detector.reset()
        self.held = self.over = False
        return False

"""The few places a service has for requests at the same time, the line being spoken first.

Fish Audio counts requests in flight per account and answers 429 past its limit (hub/fishaudio.py).
Every line this process has spoken takes a place here first. A line made ahead of time waits while a spoken
one does, and never takes the last `spare` places, so a line asked for now starts now. Once a spoken line has
been refused, nothing made ahead starts until it is settled (said or given up), so its next try never races one
for the place another box left free. That holds lines made ahead back for the whole retried line; the reply's
own next lines are spoken ones and are not held.
"""

import contextlib
import threading
import time


class Dropped(Exception):
    """A line made ahead was no longer wanted before its request began."""


class Turn:
    """One line's claim on a place. ahead marks one made before anybody asked to hear it."""

    def __init__(self, ahead=False):
        self.ahead = ahead
        self.dropped = False


class Slots:
    def __init__(self, size, spare=1, clock=time.monotonic):
        self.size, self.spare, self._clock = size, spare, clock
        self._changed = threading.Condition()
        self._queue, self._running, self._resting, self._pressed = [], [], [], []
        self._shut_until = 0.0

    def _may(self, turn):
        if self._clock() < self._shut_until or len(self._running) >= self.size:
            return False
        if next(each for each in self._queue if each.ahead == turn.ahead) is not turn:
            return False
        if not turn.ahead:
            return True
        return (all(each.ahead for each in (*self._queue, *self._resting, *self._pressed))
                and sum(each.ahead for each in self._running) < self.size - self.spare)

    @contextlib.contextmanager
    def place(self, turn):
        """Holds one place for the turn, waiting for it first."""
        with self._changed:
            self._queue.append(turn)
            try:
                while not turn.dropped and not self._may(turn):
                    shut = self._shut_until - self._clock()
                    self._changed.wait(shut if shut > 0 else None)
                if turn.dropped:
                    raise Dropped
                self._running.append(turn)
            finally:
                self._queue.remove(turn)
                self._changed.notify_all()
        try:
            yield
        finally:
            with self._changed:
                self._running.remove(turn)
                self._changed.notify_all()

    def rest(self, turn, seconds):
        """Waits before the turn's next try, its place given up meanwhile. No line made ahead starts
        while a spoken one rests, nor after, until it is settled."""
        until = self._clock() + seconds
        with self._changed:
            if turn not in self._pressed:
                self._pressed.append(turn)
            self._resting.append(turn)
            try:
                while not turn.dropped and (left := until - self._clock()) > 0:
                    self._changed.wait(left)
            finally:
                self._resting.remove(turn)
                self._changed.notify_all()

    def settle(self, turn):
        """The turn's line is said or given up: lines made ahead that waited behind its retries may start."""
        with self._changed:
            if turn in self._pressed:
                self._pressed.remove(turn)
                self._changed.notify_all()

    def shut(self, seconds):
        """The service named a time to come back: nothing starts before it."""
        with self._changed:
            self._shut_until = max(self._shut_until, self._clock() + seconds)

    def hurry(self, turn):
        """A line made ahead is wanted now."""
        with self._changed:
            turn.ahead = False
            self._changed.notify_all()

    def drop(self, turn):
        """A line made ahead is not wanted any more: it ends before its next request. One already
        hurried stays."""
        with self._changed:
            turn.dropped = turn.ahead
            self._changed.notify_all()

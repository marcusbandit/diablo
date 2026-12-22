"""His own hand on the mouse or the keyboard, told to the live session (voice/modules/live/live.py), which then lets go.

Reads the evdev nodes the way presence/keys.py does, without grabbing them, so everything still goes where it was
going. What is typed is never read out: a key is "escape" or it is "key", and nothing else leaves this file. The
devices our own clicks and typing come from (ydotool) are left out by name. He must be in the `input` group; with no
device to open nothing is told, and the session's own look at the pointer before a press still holds."""

import fcntl
import os
import select
import struct
import threading
import time

EVENT = struct.Struct("llHHi")
EV_KEY, EV_REL = 1, 2
ESCAPE, KEY_A, LEFT_BUTTON = 1, 30, 0x110
OURS = ("ydotool", "virtual", "uinput")
SYS, DEV = "/sys/class/input", "/dev/input"
SCAN_S = 3.0
NUDGE = 6
NUDGE_S = 0.2


def _has(caps, code):
    bits = 0
    for word in caps.split():
        bits = (bits << 64) | int(word, 16)
    return bool(bits >> code & 1)


def devices(sys=SYS, dev=DEV):
    """The paths of his keyboards and mice."""
    found = set()
    try:
        names = os.listdir(sys)
    except OSError:
        return found
    for name in names:
        if not name.startswith("event"):
            continue
        try:
            with open(f"{sys}/{name}/device/capabilities/key") as file:
                caps = file.read()
            with open(f"{sys}/{name}/device/name") as file:
                called = file.read().strip().lower()
            if not any(word in called for word in OURS) and (_has(caps, KEY_A) or _has(caps, LEFT_BUTTON)):
                found.add(f"{dev}/{name}")
        except (OSError, ValueError):
            continue
    return found


class Reading:
    """Turns raw events into what the session wants to know. A mouse lying still on a shaky desk is not a hand."""

    def __init__(self, tell, clock=time.monotonic):
        self.tell, self.clock, self.moved, self.since = tell, clock, 0, 0.0

    def event(self, kind, code, value):
        if kind == EV_KEY and value == 1:
            self.tell("click" if code >= 0x100 else "escape" if code == ESCAPE else "key")
        elif kind == EV_REL and value:
            now = self.clock()
            if now - self.since > NUDGE_S:
                self.moved, self.since = 0, now
            self.moved += abs(value)
            if self.moved >= NUDGE:
                self.moved = 0
                self.tell("mouse")


def watch(tell, stop):
    """Runs until stop is set, telling tell("mouse" | "click" | "key" | "escape")."""
    reading, held, scanned = Reading(tell), {}, 0.0
    poller = select.poll()
    while not stop.is_set():
        if time.monotonic() - scanned > SCAN_S or not scanned:
            scanned = time.monotonic()
            for path in devices() - set(held.values()):
                try:
                    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                    fcntl.fcntl(fd, fcntl.F_SETFD, fcntl.FD_CLOEXEC)
                except OSError:
                    continue
                held[fd] = path
                poller.register(fd, select.POLLIN)
        for fd, what in poller.poll(250):
            try:
                data = os.read(fd, EVENT.size * 64) if what & select.POLLIN else b""
            except BlockingIOError:
                continue
            except OSError:
                data = b""
            if not data:
                poller.unregister(fd)
                os.close(fd)
                held.pop(fd, None)
                continue
            for at in range(0, len(data) - EVENT.size + 1, EVENT.size):
                _, _, kind, code, value = EVENT.unpack_from(data, at)
                reading.event(kind, code, value)
    for fd in held:
        os.close(fd)


def start(tell, stop):
    threading.Thread(target=watch, args=(tell, stop), name="hand-watch", daemon=True).start()

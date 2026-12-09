"""Whether a Control key is held, on any keyboard, one JSON line per change: {"ctrl": true}.

shell.qml runs this while the orb is up: holding Control keeps the orb and its card where they
are while the pointer moves on. It reads the keyboards' evdev nodes the way any input reader
does, without grabbing them, so every key still goes to whatever has focus, and it needs no
window and no focus of its own. The user must be in the `input` group. It prints only Control,
nothing else that is typed. With no keyboard it can open it prints {"ctrl": null} and says why
on stderr, so the shell knows Control cannot be read.

The state at the start comes from EVIOCGKEY, so a Control already held counts. Keyboards that
come and go are picked up on the next scan, every two seconds.

Standard library only: the system python runs it, no venv.
"""

import fcntl
import json
import os
import select
import struct
import sys
import time

CTRL = (29, 97)
EV_SYN = 0
SYN_DROPPED = 3
EV_KEY = 1
EVENT = struct.Struct("llHHi")
KEY_BYTES = 96
EVIOCGKEY = (2 << 30) | (KEY_BYTES << 16) | (ord("E") << 8) | 0x18
INPUT = "/dev/input"
SYS = "/sys/class/input"


def has_ctrl(caps: str) -> bool:
    words = caps.split()
    bits = 0
    for word in words:
        bits = (bits << 64) | int(word, 16)
    return any(bits >> code & 1 for code in CTRL)


def keyboards() -> list[str]:
    found = []
    try:
        names = os.listdir(SYS)
    except OSError:
        return found
    for name in names:
        if not name.startswith("event"):
            continue
        try:
            with open(f"{SYS}/{name}/device/capabilities/key") as f:
                if has_ctrl(f.read()):
                    found.append(f"{INPUT}/{name}")
        except (OSError, ValueError):
            continue
    return sorted(found)


def held_now(fd: int) -> set[int]:
    buf = bytearray(KEY_BYTES)
    try:
        fcntl.ioctl(fd, EVIOCGKEY, buf)
    except OSError:
        return set()
    return {code for code in CTRL if buf[code // 8] >> (code % 8) & 1}


def main() -> None:
    open_fds: dict[str, int] = {}
    held: dict[int, set[int]] = {}
    said = "unsaid"

    def say():
        nonlocal said
        now = any(held.values()) if open_fds else None
        if now is None and said is not None:
            print("keys: no keyboard could be opened; is the user in the input group?", file=sys.stderr, flush=True)
        if now != said:
            said = now
            print(json.dumps({"ctrl": now}), flush=True)

    def scan():
        paths = keyboards()
        for path in list(open_fds):
            if path not in paths:
                fd = open_fds.pop(path)
                held.pop(fd, None)
                os.close(fd)
        for path in paths:
            if path in open_fds:
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                continue
            open_fds[path] = fd
            held[fd] = held_now(fd)

    def drop(fd):
        for path, f in list(open_fds.items()):
            if f == fd:
                del open_fds[path]
        held.pop(fd, None)
        try:
            os.close(fd)
        except OSError:
            pass

    scan()
    say()
    scanned = time.monotonic()
    while True:
        ready, _, _ = select.select(list(open_fds.values()), [], [], 2.0)
        if time.monotonic() - scanned >= 2.0:
            scan()
            scanned = time.monotonic()
        for fd in ready:
            try:
                data = os.read(fd, EVENT.size * 64)
            except BlockingIOError:
                continue
            except OSError:
                drop(fd)
                continue
            for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
                _, _, kind, code, value = EVENT.unpack_from(data, i)
                if kind == EV_SYN and code == SYN_DROPPED:
                    held[fd] = held_now(fd)
                    continue
                if kind != EV_KEY or code not in CTRL:
                    continue
                if value:
                    held[fd].add(code)
                else:
                    held[fd].discard(code)
        say()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, BrokenPipeError):
        sys.exit(0)

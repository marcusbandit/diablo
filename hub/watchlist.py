"""Work outside the hub that a part keeps an eye on, such as a T3 thread. A part that watches answers two
hooks: "watches" with every watch in the states asked for, newest first, and "watch" with the one of a
thread. A watch is {thread_id, env, title, conv, state, created, checked}, and open while it runs or asks."""

from . import parts

OPEN = ("open", "asking")


def rows(*states):
    """The watches in these states, newest first."""
    return [row for hook in parts.hooks("watches") for row in hook(*states)]


def running():
    """The open watches, oldest first."""
    return sorted(rows(*OPEN), key=lambda row: row["created"])


def state(thread_id):
    """What the watch of a thread is in, or "" when nothing watches it."""
    return next((row["state"] for row in (hook(thread_id) for hook in parts.hooks("watch")) if row), "")

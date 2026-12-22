"""Which session of his brain a tool call comes from, and the key such a session has.

A session of the claude CLI gets its tools from the hub by address (hub/toolroutes.py), so it needs neither the hub's token
nor its database. What it has is a key of its own: made when it starts, gone when it closes or the hub restarts, and good for
two things only, the tools and the question whether a call may run (hub/outside.py). Every other route refuses it, so nothing
in a session can say yes for him, pair a device or read what the tools do not give.

The key says who calls: the conversation, the lock guard, the turn and the persona. A caller's own word for those is never
taken. With brain.tools on "beside" a session starts the tools as a process of its own again, as before.
"""

import contextlib
import contextvars
import os
import secrets
from dataclasses import dataclass

HEADER = "X-Diablo-Session"
ENV = "DIABLO_SESSION_KEY"
WAYS = ("hub", "beside")


@dataclass(frozen=True)
class Session:
    """One session: its conversation, its lock guard, the turn beside it, the persona and the file its turns are noted in."""

    conv: str = "main"
    guard: str = "main"
    turn: str = ""
    persona: str = ""
    turn_file: str = ""


NAMES = {"DIABLO_CONVERSATION": "conv", "DIABLO_GUARD": "guard", "DIABLO_TURN": "turn", "DIABLO_PERSONA": "persona", "DIABLO_TURN_FILE": "turn_file"}
_now = contextvars.ContextVar("session", default=None)
_keys = {}
_open = {"at": ""}


def told(name):
    """What the session of this call says of itself. A session with tools beside it has it in the environment."""
    who = _now.get()
    if who is None:
        return os.environ.get(name) or ""
    return getattr(who, NAMES[name]) if name in NAMES else ""


@contextlib.contextmanager
def of(who):
    before = _now.set(who)
    try:
        yield
    finally:
        _now.reset(before)


def serve(at):
    """This process is the hub and answers at this address, or answers no more."""
    _open["at"] = at


def in_hub():
    """Whether a session that starts now gets its tools from this process."""
    from . import settings

    return bool(_open["at"]) and str(settings.get("brain.tools") or WAYS[0]).strip().lower() != "beside"


def environment(who):
    """What the hooks of a session need to ask the hub (hub/outside.py), when it has no token of the hub to do it with."""
    return {ENV: key(who), "DIABLO_HUB_URL": address().partition("/v1/")[0]} if in_hub() else {}


def address():
    return _open["at"]


def key(who):
    """The key of this session, the same one until it closes."""
    return _keys.setdefault(who, secrets.token_urlsafe(32))


def whose(given):
    """The session a key belongs to, or None."""
    given = str(given or "").encode()
    found = None
    for who, held in list(_keys.items()):
        if secrets.compare_digest(held.encode(), given):
            found = who
    return found


def close(guard):
    """The turn beside another that ran under this guard is over, and so is its key. That of a conversation's own session
    stays the same while the hub runs, since the next session of it may start before the last one is gone."""
    for who in [each for each in _keys if each.guard == guard]:
        _keys.pop(who, None)

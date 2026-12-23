"""Screenshots a phone sends ahead of the line they belong to, so the line itself stays small.

POST /v1/chat/picture keeps one for a few minutes and answers its id; `images` on a chat turn then takes
{"ref": id} in the place of the picture's bytes (server.hold_pictures). Nothing is written to disk."""

import secrets
import threading
import time
from typing import NamedTuple

KEPT_S = 600.0
MOST = 4

_shots = {}


class Shot(NamedTuple):
    data: bytes
    kind: str


_lock = threading.Lock()


def keep(data, kind, now=None):
    now = time.monotonic() if now is None else now
    ref = secrets.token_urlsafe(12)
    with _lock:
        for old in [key for key, shot in _shots.items() if now - shot[2] > KEPT_S]:
            del _shots[old]
        while len(_shots) >= MOST:
            del _shots[min(_shots, key=lambda key: _shots[key][2])]
        _shots[ref] = (data, kind, now)
    return ref


def find(ref, now=None):
    """The picture sent ahead, or None once it is gone."""
    now = time.monotonic() if now is None else now
    with _lock:
        shot = _shots.get(str(ref))
    return Shot(*shot[:2]) if shot and now - shot[2] <= KEPT_S else None

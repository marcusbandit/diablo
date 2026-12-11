"""Spoken replies Marcus cut off before they were said to the end.

At his desk he can stop Diablo or Milim mid reply by saying the name. The ears then tell the hub
(POST /v1/voice/cut) which lines he heard to the end and which one he stopped, by the client id
the spoken line was sent with. The reply carries that as meta.cut_off, and every bracket's
history (hub/context.py) says so beside the turn, so the next turn knows he never heard the
rest. A cut can come before the hub has stored the reply, since the voice speaks lines while
the turn still runs: it waits here until the reply is stored, for up to PENDING_S.
"""

import threading
import time

from . import db

PENDING_S = 900
LINE_CHARS = 300
LINES = 12

_lock = threading.Lock()
_pending = {}


def record(heard, cut_in, now=None):
    heard = [" ".join(str(line).split())[:LINE_CHARS] for line in (heard or []) if str(line or "").strip()]
    return {"heard": heard[-LINES:], "cut_in": " ".join(str(cut_in or "").split())[:LINE_CHARS],
            "at": time.time() if now is None else now}


def note(client_id, heard, cut_in, now=None):
    """Marks the reply to this client id as cut off. True when it was stored already, False when
    the mark waits for it."""
    cut = record(heard, cut_in, now)
    reply = db.reply_by_client_id(client_id)
    if reply is not None:
        db.set_message_cut(reply["id"], cut)
        return True
    with _lock:
        _prune(cut["at"])
        _pending[str(client_id)] = cut
    return False


def take(client_id, now=None):
    """The cut waiting for this client id's reply, once, or None."""
    if client_id is None:
        return None
    with _lock:
        _prune(time.time() if now is None else now)
        return _pending.pop(str(client_id), None)


def _prune(now):
    for key in [k for k, cut in _pending.items() if now - cut["at"] > PENDING_S]:
        del _pending[key]

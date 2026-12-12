"""What a voice was really sent for a reply: the text after every change, the engine and the model.

The desk says a reply line by line and reports the lines it said (POST /v1/voice/sent) by the client id
the spoken line was sent with; the phone's speech and Telegram voice notes are written down by the hub
itself. A reply can fall back to a voice that takes no cues, and this is where that shows. A report can
come in before the hub has stored the reply, since lines are said while the turn still runs, so it waits
here for up to PENDING_S.
"""

import threading
import time

from . import cues, db

PENDING_S = 900
LINES = 80
LINE_CHARS = 2000
WHOLE_CHARS = 12000

_lock = threading.Lock()
_pending = {}


def row(text, engine, model="", where="", at=None):
    return {"text": str(text or "")[:WHOLE_CHARS], "engine": str(engine or "")[:40], "model": str(model or "")[:80],
            "where": str(where or "")[:20], "at": round(time.time() if at is None else float(at), 3)}


def clean(rows):
    """The rows of a report that hold a line and the voice that said it."""
    out = []
    for item in (rows if isinstance(rows, list) else [])[:LINES]:
        if not isinstance(item, dict) or not str(item.get("text") or "").strip() or not str(item.get("engine") or "").strip():
            continue
        try:
            at = float(item.get("at") or time.time())
        except (TypeError, ValueError):
            at = time.time()
        out.append(row(str(item["text"])[:LINE_CHARS], item["engine"], item.get("model"), item.get("where"), at))
    return out


def note(client_id, rows, now=None):
    """Writes a report on the reply to this client id. True when the reply was stored already, False when
    the rows wait for it."""
    now = time.time() if now is None else now
    rows = clean(rows)
    if not rows:
        return False
    with _lock:
        reply = db.reply_by_client_id(client_id)
        if reply is not None:
            return db.add_voiced(reply["id"], rows)
        _prune(now)
        waiting = _pending.setdefault(str(client_id), {"at": now, "rows": []})
        waiting["rows"] = (waiting["rows"] + rows)[:LINES]
    return False


def stored(client_id, message_id, now=None):
    """The reply to this client id was just stored: the lines already said of it are written on it."""
    if client_id is None:
        return
    with _lock:
        _prune(time.time() if now is None else now)
        waiting = _pending.pop(str(client_id), None)
        if waiting:
            db.add_voiced(message_id, waiting["rows"])


def _prune(now):
    for key in [k for k, waiting in _pending.items() if now - waiting["at"] > PENDING_S]:
        del _pending[key]


def summary(rows):
    """{"engine", "model", "cues", "text"} for the apps: the voice that said most of the reply, whether it
    was sent any cue, and everything sent, or None when nothing was said."""
    if not rows:
        return None
    by = {}
    for item in rows:
        by.setdefault((item["engine"], item["model"]), []).append(item)
    (engine, model), _ = max(by.items(), key=lambda pair: sum(len(item["text"]) for item in pair[1]))
    return {"engine": engine, "model": model, "cues": any(cues.has(item["text"]) for item in rows),
            "text": " ".join(item["text"] for item in rows)}

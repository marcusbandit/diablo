"""What he is saying right now, word by word, for every screen that shows the chat.

The ears send the words of an utterance while he speaks (POST /v1/ears/words) and the hub passes them on
as `live_words` events. They are for the eye only: kept in memory while he speaks and never logged. The final transcript arrives on its own as POST /v1/chat with the same client id, and
takes their place: one `final` event with the text as it is stored, after which late words are dropped.

What he said never goes away unread. An utterance that came to nothing, misheard, refused, cancelled or settled at
his desk, ends in a `final` event as well, and leave() gives it to its caller to keep in the conversation it was said
in (server.keep_said()). Only sound that was nobody talking to us is taken down, as `gone`.

Every event carries ttl_s: a screen that hears nothing more for that long takes the words down itself, so
a hub or an ears that goes away never leaves a bubble behind."""

import threading
import time
from collections import OrderedDict

from . import events

KIND = "live_words"
LIVE, FINAL, GONE = "live", "final", "gone"
PRACTICE, CHAT = "practice", "diablo"
LIVE_TTL_S = 6.0
FINAL_TTL_S = 20.0
MAX_CHARS = 4000
MAX_LIVE = 8
CLOSED_KEPT = 200

_lock = threading.RLock()
_live: "OrderedDict[str, dict]" = OrderedDict()
_closed: "OrderedDict[str, None]" = OrderedDict()


def _event(entry, state=None):
    return {"kind": KIND, "id": entry["id"], "text": entry["text"], "persona": entry["persona"],
            "section": entry["section"], "state": state or entry["state"],
            "ttl_s": FINAL_TTL_S if entry["state"] == FINAL else LIVE_TTL_S, "since": entry["since"],
            **({"visuals": entry["visuals"]} if entry.get("visuals") else {})}


def _close(client_id):
    _closed[client_id] = None
    _closed.move_to_end(client_id)
    while len(_closed) > CLOSED_KEPT:
        _closed.popitem(last=False)
    return _live.pop(client_id, None)


def _prune(now):
    for client_id in [i for i, e in _live.items() if now - e["at"] > (FINAL_TTL_S if e["state"] == FINAL else LIVE_TTL_S)]:
        entry = _live.pop(client_id)
        if entry["state"] == FINAL:
            _close(client_id)


def take(client_id, text, seq, persona, section=CHAT, now=None):
    """The words so far of one utterance. False when it is over or a newer post already arrived."""
    now = time.time() if now is None else now
    client_id = str(client_id)
    with _lock:
        _prune(now)
        if client_id in _closed:
            return False
        entry = _live.get(client_id)
        if entry is None:
            while len(_live) >= MAX_LIVE:
                _live.popitem(last=False)
            entry = _live[client_id] = {"id": client_id, "since": now, "state": LIVE, "seq": seq - 1}
        if entry["state"] != LIVE or seq <= entry["seq"]:
            return False
        entry.update(text=str(text)[:MAX_CHARS], seq=seq, at=now, persona=persona,
                     section=PRACTICE if section == PRACTICE else CHAT)
        events.publish(_event(entry))
    return True


def drop(client_id):
    """It was noise, or somebody else: the words go away."""
    with _lock:
        entry = _close(str(client_id))
        if entry is not None:
            events.publish(_event(entry, GONE))


def leave(client_id, text="", persona=None, section=CHAT, now=None, outcome=""):
    """The utterance came to nothing, but he said it: the words stay. Gives what is to be kept of it, or None when
    there were none or they are kept already. text is the full transcription, when there is one by now."""
    now = time.time() if now is None else now
    client_id = str(client_id)
    with _lock:
        if client_id in _closed:
            return None
        entry = _close(client_id)
        if entry is None:
            if not str(text).strip():
                return None
            entry = {"id": client_id, "since": now, "text": "", "persona": persona or "diablo", "section": PRACTICE if section == PRACTICE else CHAT}
        entry.update(text=str(text).strip()[:MAX_CHARS] or entry["text"], state=FINAL, at=now)
        if str(outcome or "").strip():
            entry["outcome"] = str(outcome).strip()[:400]
        events.publish(_event(entry))
    return dict(entry)


def final(client_id, text, persona=None, now=None, visuals=None):
    """The full transcription is here: it takes the place of the words, and no more of them are taken,
    also when none had come yet. visuals are the pictures he sent with the line (hub/visuals.py), shown with it."""
    if client_id is None:
        return
    with _lock:
        entry = _live.get(str(client_id))
        if entry is None:
            _close(str(client_id))
        else:
            entry["persona"] = persona or entry["persona"]
            entry.update(text=str(text)[:MAX_CHARS], state=FINAL, at=time.time() if now is None else now)
            if visuals:
                entry["visuals"] = list(visuals)
            events.publish(_event(entry))


def stored(client_id):
    """His line is in the history now, under the same client id, so the screens have it from there."""
    with _lock:
        _close(str(client_id))


def message_added(message_id, source, meta):
    client_id = meta.get("client_id") if isinstance(meta, dict) else None
    if client_id is not None and str(client_id) in _live:
        stored(client_id)


def settle(client_id, practised=False):
    """The turn is over. Gives the words of a line that was kept nowhere, to be kept now, else None."""
    if client_id is None:
        return None
    if practised:
        stored(client_id)
        return None
    with _lock:
        return leave(client_id) if str(client_id) in _live else None


def snapshot(now=None):
    """The words of every utterance still going, as events, for a screen that just connected."""
    with _lock:
        _prune(time.time() if now is None else now)
        return [_event(entry) for entry in _live.values()]

"""How far into a written reply the voice got, so a chat can mark the place.

The ears report every word of a reply that was really heard (POST /v1/voice/place), by the client id the
spoken line was sent with or by the message a read aloud was asked for. The phone app reports the same for
a reply it read aloud itself, by the reply's id. A reply can stop part way: he
says the name, he stops a read aloud, or it runs long and a sum-up is said in place of the rest. Words
that are not in the written reply, such as a sum-up, an intro or a beat, move the place nowhere. The
reply then carries meta.voice_place, and loses it again once it is read to the end. A report can come
before the hub has stored the reply, so it waits here for up to PENDING_S.

The report also says how much of the reply was played: all, part (some of it was left to the chat, or no
voice could say it), short (summed up), cut (he stopped it), none, or shown when the desk is set to text only and
he was to read it (voice/textonly.py). The reply keeps that as meta.aloud, the
only thing a client may call it spoken by. A later report never takes back what was heard before. A reply
he cut off by calling the other persona goes on later (voice/floor.py): once he has heard it to its end,
and every question in it whole, it is no longer cut off (hub/cutoffs.py). Until then the mark stays, since a yes may lean on it (questions.astray).
"""

import difflib
import re
import threading
import time

from . import db

PENDING_S = 900
STATES = {"none": 0, "cut": 1, "short": 1, "part": 1, "shown": 2, "all": 3}
LINES = 200
TAIL = 6
NEAR = 4
SHORT = 3

_lock = threading.Lock()
_pending = {}


def words(text):
    """[(key, the word as written)] for the words of a text a voice would say: no code, no links."""
    text = re.sub(r"```.*?```", " ", str(text or ""), flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[*_#>|`]+", "", text)
    return [(key, token) for token in text.split() if (key := re.sub(r"[^\w]", "", token.lower()))]


def reached(keys, said):
    """How many words of the reply were heard, 0 when none of what was said is in it."""
    at = 0
    for line in said[:LINES]:
        line = [key for key, _ in words(line)]
        if not line:
            continue
        if len(line) < SHORT:
            found = next((i for i in range(at, min(at + NEAR, len(keys))) if keys[i:i + len(line)] == line), None)
            at = at if found is None else found + len(line)
            continue
        blocks = [b for b in difflib.SequenceMatcher(a=line, b=keys[at:], autojunk=False).get_matching_blocks() if b.size]
        same = sum(b.size for b in blocks)
        if same < 0.8 * len(line) or blocks[-1].b + blocks[-1].size - blocks[0].b > 1.5 * len(line) + NEAR:
            continue
        at += blocks[-1].b + blocks[-1].size
    return at


def to_the_end(text, said):
    keys = [key for key, _ in words(text)]
    return bool(keys) and reached(keys, said) >= len(keys) - 1


def questions_heard(text, said):
    """Whether he heard every question of the reply whole, in one go."""
    heard = f" {' '.join(key for line in said for key, _ in words(line))} "
    for part in re.split(r"(?<=[.!?\uff1f\u3002])\s+|\n+", re.sub(r"```.*?```", "\n", str(text or ""), flags=re.S)):
        asked = " ".join(key for key, _ in words(part))
        if asked and re.search(r"[?\uff1f]\W*$", part) and f" {asked} " not in heard:
            return False
    return True


def place(text, said):
    """{"text", "word", "words"}: the last words heard, enough of them to be found once in the reply, and how
    many of its words that is. None when nothing of it was heard, or all of it was."""
    written = words(text)
    keys = [key for key, _ in written]
    at = reached(keys, said)
    if not at or at >= len(keys) - 1:
        return None
    size = min(TAIL, at)
    while size < at and keys[at - size:at] in (keys[i:i + size] for i in range(len(keys) - size + 1) if i != at - size):
        size += 1
    return {"text": " ".join(token for _, token in written[at - size:at]), "word": at, "words": len(keys)}


def _write(message_id, said, over, now):
    """Writes the place on a stored reply. Its id when that changed something, else None."""
    message = db.get_message(message_id)
    if message is None or message["role"] != "assistant":
        return None
    found = None if over else place(message["text"], said)
    if found is None and not over and not reached([key for key, _ in words(message["text"])], said):
        return None
    had = (message["meta"] or {}).get("voice_place")
    if found is None and not had:
        return None
    if found and had and had.get("word") == found["word"]:
        return None
    db.set_voice_place(message_id, dict(found, at=now) if found else None)
    return message_id


def _restored(message_id, said):
    """Lines streamer mode scrubbed before they were spoken, matched back to the stored reply's words."""
    from . import streamer

    if not any(streamer.HIDDEN in line.lower() for line in said):
        return said
    message = db.get_message(message_id)
    text = message["text"] if message is not None else ""
    return [streamer.restore(line, text) for line in said]


def _keep(message_id, waiting, now):
    """Writes a report on a stored reply. Its id when that changed something, else None."""
    waiting = dict(waiting, said=_restored(message_id, waiting["said"]))
    placed = _write(message_id, waiting["said"], waiting["over"], now)
    return message_id if _say(message_id, waiting["state"], now, waiting["said"]) or placed is not None else None


def _say(message_id, state, now, said=()):
    message = db.get_message(message_id) if state in STATES else None
    if message is None or message["role"] != "assistant":
        return False
    had = aloud(message["meta"])
    if had == state or had and STATES[had] > STATES[state]:
        return False
    db.set_aloud(message_id, {"state": state, "at": now})
    over = state in ("all", "shown") or state == "part" and to_the_end(message["text"], said)
    if over and (message["meta"] or {}).get("cut_off") and questions_heard(message["text"], said):
        db.clear_message_cut(message_id)
    return True


def aloud(meta):
    """How much of a reply was played, from its meta, or None when nothing that plays it ever told."""
    kept = (meta or {}).get("aloud") if isinstance(meta, dict) else None
    state = kept.get("state") if isinstance(kept, dict) else None
    return state if state in STATES else None


def note(said, over, client_id="", message="", state="", now=None):
    """Keeps a report. (whether the reply was stored already, the id of the reply it changed or None)."""
    now = time.time() if now is None else now
    said = [str(line) for line in (said or []) if str(line or "").strip()]
    report = {"said": said, "over": over, "at": now, "state": state if state in STATES else ""}
    if str(message).isdecimal():
        return True, _keep(int(message), report, now)
    if not str(client_id or "").strip():
        return False, None
    with _lock:
        reply = db.reply_by_client_id(client_id)
        if reply is not None:
            return True, _keep(reply["id"], report, now)
        for key in [k for k, waiting in _pending.items() if now - waiting["at"] > PENDING_S]:
            del _pending[key]
        before = (_pending.get(str(client_id)) or {}).get("state") or ""
        if before and STATES[before] > STATES.get(report["state"], -1):
            report["state"] = before
        _pending[str(client_id)] = report
    return False, None


def stored(client_id, message_id, now=None):
    """The reply to this client id was just stored: a report waiting for it is written on it."""
    if client_id is None:
        return None
    now = time.time() if now is None else now
    with _lock:
        waiting = _pending.pop(str(client_id), None)
        if waiting is None or now - waiting["at"] > PENDING_S:
            return None
        return _keep(message_id, waiting, now)

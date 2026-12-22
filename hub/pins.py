"""Messages he pinned, so he finds them again: which ones and since when, one setting for every device.

A pin only points at a message. One that an edit withdrew, or whose room was deleted, is left out of the
list and is back when the message is.
"""

import json
import threading
import time

from fastapi import APIRouter, Depends, HTTPException

from . import db, events, personas, sections
from .web import require_token

KEY = "chat.pins"

_lock = threading.Lock()


def marks():
    """{message id: when he pinned it}"""
    try:
        stored = json.loads(db.get_setting(KEY) or "{}")
    except ValueError:
        return {}
    if not isinstance(stored, dict):
        return {}
    return {int(k): v for k, v in stored.items() if k.isdigit() and isinstance(v, (int, float)) and not isinstance(v, bool)}


def room_of(message):
    """The room that shows a message, or None: an old web chat's line is in no room."""
    meta = message["meta"] if isinstance(message["meta"], dict) else {}
    return meta.get("section") or (sections.MAIN_ID if message["source"] in db.MAIN_SOURCES else None)


def pin(message_id, on):
    """Pins a message or takes its pin off. False when no room shows such a message."""
    if on:
        message = db.get_message(message_id)
        if message is None or room_of(message) is None:
            return False
    with _lock:
        held = marks()
        if (message_id in held) == on:
            return True
        if on:
            held[message_id] = time.time()
        else:
            del held[message_id]
        db.set_setting(KEY, json.dumps(held))
    events.publish({"kind": "pins", "id": message_id, "on": on})
    return True


def replaced(message_ids, again=None):
    """Tells the pages that pinned messages are out of the conversation: an edit withdrew them. The pin of a
    reply that was given again goes to `again`, the new one."""
    with _lock:
        held = marks()
        gone = [i for i in message_ids if i in held]
        if gone and again is not None:
            held[again] = min(held.pop(i) for i in gone)
            db.set_setting(KEY, json.dumps(held))
    for i in gone:
        events.publish({"kind": "pins", "id": i, "on": False})
    if gone and again is not None:
        events.publish({"kind": "pins", "id": again, "on": True})


def listed(section=""):
    """The pinned messages, the newest pin first."""
    held = marks()
    out = []
    for message in db.messages_by_id(held):
        meta = message["meta"] if isinstance(message["meta"], dict) else {}
        room = room_of(message)
        if meta.get("superseded_by") is not None or sections.live(room or "") is None or (section and room != section):
            continue
        out.append({"id": message["id"], "ts": message["ts"], "role": message["role"], "text": message["text"],
                    "section": room, "persona": personas.of_message(message), "pinned": held[message["id"]]})
    return sorted(out, key=lambda p: p["pinned"], reverse=True)


routes = APIRouter(dependencies=[Depends(require_token)])


@routes.get("/v1/pins")
def list_pins(section: str = ""):
    return {"pins": listed(section)}


@routes.put("/v1/pins/{message_id}")
def put_pin(message_id: int):
    if not pin(message_id, True):
        raise HTTPException(status_code=404, detail="no such message")
    return {"id": message_id, "pinned": True}


@routes.delete("/v1/pins/{message_id}")
def drop_pin(message_id: int):
    pin(message_id, False)
    return {"id": message_id, "pinned": False}

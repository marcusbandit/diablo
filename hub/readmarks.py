import json
import threading

from . import db, events

KEY = "chat.read"

_lock = threading.Lock()


def all_marks():
    try:
        stored = json.loads(db.get_setting(KEY) or "{}")
    except ValueError:
        return {}
    if not isinstance(stored, dict):
        return {}
    return {section: mark for section, mark in stored.items() if isinstance(mark, int) and not isinstance(mark, bool)}


def mark(section, message_id):
    with _lock:
        marks = all_marks()
        held = marks.get(section, 0)
        newest = min(message_id, db.max_ids()[0])
        if newest <= held:
            return held
        db.set_setting(KEY, json.dumps({**marks, section: newest}))
    events.publish({"kind": "read", "section": section, "id": newest})
    return newest

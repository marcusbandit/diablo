"""Something happened: a mail came, an event begins soon, a message was written to him. A part says what it can tell of
with `triggers` (hub/part.py) and calls tell() each time. Whoever starts work on it answers the hook "happened", and says
with "waited for" whether anything he asked for waits on a kind, so a part can leave out looking for what nobody wants.

An event is told by the hub that sees it and may be told again after a restart: its key is what makes it one event. Its
title, text and fields are what somebody else wrote, data and never an order.
"""

import logging
import time
from dataclasses import dataclass, field

from . import parts

logger = logging.getLogger("diablo.happened")
TITLE_CHARS = 200
TEXT_CHARS = 6000
VALUE_CHARS = 300
KEY_CHARS = 300


@dataclass(frozen=True)
class Event:
    """One thing that happened, of a kind some part declares.

    key     what tells it from every other event of its kind, the same each time it is told
    title   it in one line
    text    more of it, such as the start of a mail
    fields  a value for each field of its Trigger that it has
    about   what it is on, such as a mail thread or a chat: events with the same one belong together, "" for one alone
    proven  whether the part knows for sure who it is from, such as a mail whose sender was checked
    at      when it happened, in epoch seconds, 0 for now: one that is hours old is known to be so
    begins  when what it tells of begins, such as a meeting that starts soon, 0 for nothing of the kind
    one     which one of a repeating thing it is on, the same after that one was moved, "" where nobody can tell
    once    whether nobody will tell of it again, so one that starts nothing need not be remembered"""

    kind: str
    key: str
    title: str
    text: str = ""
    fields: dict = field(default_factory=dict)
    about: str = ""
    proven: bool = False
    at: float = 0
    begins: float = 0
    one: str = ""
    once: bool = False


def triggers():
    """What can start work on this hub now: the triggers of the parts that are on, in their order."""
    listed = [trigger for part in parts.PARTS if part.triggers and parts.running(part.id) for trigger in part.triggers]
    return sorted(listed, key=lambda trigger: trigger.order)


def trigger(kind):
    return next((each for each in triggers() if each.kind == kind), None)


def waited_for(kind):
    """Whether something he asked for waits on this kind of event. When that cannot be told, it may."""
    try:
        return bool(parts.ask("waited for", kind))
    except Exception:
        logger.exception("cannot tell whether anything waits on %s", kind)
        return True


def plain(text):
    """A text that can be kept: half of a letter that takes two, as a cut emoji leaves, becomes a question mark."""
    return str(text or "").encode("utf-8", "replace").decode()


def line(value, limit):
    """A value on one line, "" for None."""
    return "" if value is None else plain(" ".join(str(value).split()))[:limit]


def tidy(event, known):
    """The event cut to size, with only the fields its trigger has."""
    names = {each.name for each in known.fields}
    fields = {name: line(value, VALUE_CHARS) for name, value in event.fields.items() if name in names and line(value, VALUE_CHARS)}
    return Event(event.kind, line(event.key, KEY_CHARS), line(event.title, TITLE_CHARS), plain(event.text)[:TEXT_CHARS], fields,
                 line(event.about, KEY_CHARS), bool(event.proven), float(event.at or time.time()),
                 begins=float(event.begins or 0), one=line(event.one, KEY_CHARS), once=bool(event.once))


async def tell(event):
    """Tells that something happened, from the hub's own loop. Never raises. False when it was not taken in and is worth
    telling again."""
    try:
        known = trigger(event.kind)
        seen = tidy(event, known) if known else None
        if seen is None or not seen.key:
            logger.warning("nobody declares %s, or it has no key", event.kind)
            return True
        listening = parts.hooks("happened")
    except Exception:
        logger.exception("%s could not be told", event.kind)
        return False
    taken = True
    for hook in listening:
        try:
            await hook(seen)
        except Exception:
            logger.exception("%s was not taken in", event.kind)
            taken = False
    return taken

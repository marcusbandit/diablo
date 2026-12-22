"""Something happened: a mail came, an event begins soon, a message was written to him. A part says what it can tell of
with `triggers` (hub/part.py) and calls tell() each time. Whoever starts work on it answers the hook "happened", and says
with "waited for" whether anything he asked for waits on a kind, so a part can leave out looking for what nobody wants.

An event is told by the hub that sees it and may be told again after a restart: its key is what makes it one event. Its
title, text and fields are what somebody else wrote, data and never an order.
"""

import logging
from dataclasses import dataclass, field

from . import parts

logger = logging.getLogger("diablo.happened")
TITLE_CHARS = 200
TEXT_CHARS = 6000
VALUE_CHARS = 300


@dataclass(frozen=True)
class Event:
    """One thing that happened, of a kind some part declares.

    key     what tells it from every other event of its kind, the same each time it is told
    title   it in one line
    text    more of it, such as the start of a mail
    fields  a value for each field of its Trigger that it has
    about   what it is on, such as a mail thread or a chat: events with the same one belong together, "" for one alone"""

    kind: str
    key: str
    title: str
    text: str = ""
    fields: dict = field(default_factory=dict)
    about: str = ""


def triggers():
    """What can start work on this hub now: the triggers of the parts that are on, in their order."""
    listed = [trigger for part in parts.PARTS if part.triggers and parts.running(part.id) for trigger in part.triggers]
    return sorted(listed, key=lambda trigger: trigger.order)


def trigger(kind):
    return next((each for each in triggers() if each.kind == kind), None)


def waited_for(kind):
    """Whether something he asked for waits on this kind of event."""
    return bool(parts.ask("waited for", kind))


def tidy(event, known):
    """The event cut to size, with only the fields its trigger has."""
    names = {each.name for each in known.fields}
    fields = {name: str(value)[:VALUE_CHARS] for name, value in event.fields.items() if name in names and value not in (None, "")}
    return Event(event.kind, str(event.key), " ".join(str(event.title).split())[:TITLE_CHARS], str(event.text)[:TEXT_CHARS], fields, str(event.about))


async def tell(event):
    """Tells that something happened. Never raises, so what a part does with it goes on whatever comes of this."""
    try:
        known = trigger(event.kind)
        if known is None or not str(event.key):
            logger.warning("nobody declares %s, or it has no key", event.kind)
            return
        seen = tidy(event, known)
        listening = parts.hooks("happened")
    except Exception:
        logger.exception("%s could not be told", event.kind)
        return
    for hook in listening:
        try:
            await hook(seen)
        except Exception:
            logger.exception("%s was not taken in", event.kind)

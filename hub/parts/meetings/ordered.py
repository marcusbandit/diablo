"""A meeting that a standing order may join by itself (hub/parts/orders/authority.py). All of it is fixed when he says yes to the order: which one, its link, and what may
be told there. His own sentence has to name it. A run adds nothing, so what set it off can neither send him somewhere else nor have him say anything."""

import datetime as dt
import time

from ... import owner
from . import asking, sitting
from .asking import Problem

BEFORE_S = 60
TEXTS = ("title", "link", "language", "may_say", "look_for")


def fixed(given, says):
    """The meeting as it is kept with the order. `says` tells whether his sentence has these words. Raises Problem."""
    kept = {name: str(given.get(name) or "").strip() for name in TEXTS}
    asked = asking.wanted(kept)
    if not says(asked.title):
        raise Problem("his sentence has to name the meeting, in the words of title")
    return {**kept, "title": asked.title, "link": asked.link, "language": asked.language}


def name(given):
    return given["title"]


def card(given):
    found = asking.card(given)
    return {**found, "fields": [each for each in found["fields"] if each["label"] != "When"]}


def start(given, where, begins=0):
    """Joins it now, or a minute before it begins when that is still to come. Raises Problem."""
    at = begins - BEFORE_S
    return sitting.start({**given, "at": dt.datetime.fromtimestamp(at, owner.zone()).isoformat()} if at > time.time() else given, where)

"""A meeting that a standing order may join by itself (hub/parts/orders/authority.py). All of it is fixed when he says yes to the order: which one, its link, and what may
be told there. His own sentence has to name it. A run adds nothing, so what set it off can neither send him somewhere else nor have him say anything. It says at most
when, and only as an event in his calendar that is that very meeting."""

import datetime as dt
import re
import time

from ... import owner, upcoming
from . import asking, sitting, store
from .asking import Problem
from .box import rooms

RECENT = 50
TITLE_LETTERS = 3
TEXTS = ("title", "link", "language", "may_say", "look_for")
LINKS = re.compile(r"https?://[^\s<>\"']+")


def fixed(given, sentence, before):
    """The meeting as it is kept with the order. `sentence` is his (authority.Sentence). What it had before gives it nothing. Raises Problem."""
    kept = {name: str(given.get(name) or "").strip() for name in TEXTS}
    asked = asking.wanted(kept)
    if not sentence.names(asked.title, TITLE_LETTERS):
        raise Problem("his sentence has to name the meeting, in the words of title")
    return {**kept, "title": asked.title, "link": asked.link, "language": asked.language}


def name(given):
    return given["title"]


def card(given):
    found = asking.card(given)
    return {**found, "fields": [each for each in found["fields"] if each["label"] != "When"]}


def start(given, where, event):
    """Joins it now, or for an event in his calendar a minute before that begins. Raises Problem."""
    if not event["kind"].startswith("calendar."):
        return sitting.start(given, where)
    begins = event.get("begins") or 0
    if not same(given, event):
        raise Problem("it is another event that begins, with neither its link nor its name")
    if event["fields"].get("change") == "cancelled":
        raise Problem("the event was canceled")
    if not begins:
        raise Problem("the event has no time of day")
    if begins < time.time() - sitting.LATE_S:
        raise Problem("it began too long ago")
    where = {**where, "event": event["title"], "begins": begins, "uid": event["about"], "one": event["one"]}
    for row in seats(where["conv"]):
        if where["one"] and row["asked"]["where"].get("one") == where["one"]:
            sitting.move(row, begins)
            return row["id"]
    at = max(begins - asking.BEFORE_S, time.time())
    return sitting.start({**given, "at": dt.datetime.fromtimestamp(at, owner.zone()).isoformat()}, where)


def same(given, event):
    """Whether an event is the meeting he named: it holds the very link, or he made it himself and it has the name. Anybody can send him one with that name."""
    links = {found[1].partition("?")[0] for each in LINKS.findall(event["text"]) if (found := rooms.room_for(each.rstrip(".,;:)]")))}
    return given["link"].partition("?")[0] in links or not links and not event["fields"].get("who") and upcoming.bare(event["title"]) == upcoming.bare(given["title"])


def seats(room):
    """What an order has coming."""
    return [row for row in store.in_state(store.COMING) if (row["asked"].get("where") or {}).get("conv") == room]


def began(run):
    """Whether this run of an order took a seat."""
    return any((row["asked"].get("where") or {}).get("run") == run for row in (*store.in_state(*store.OPEN, store.CALLED_OFF), *store.recent(RECENT)))


def let_go(room):
    """Calls off what an order has coming, once it is stopped or changed. Whether there was any."""
    return any([sitting.call_off(row["id"]) for row in seats(room)])

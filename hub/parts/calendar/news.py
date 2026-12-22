"""What became different in his calendars from one read to the next, for whoever waits on it (telling.py).

A repeating event is one thing however many of its times differ, a day that only came into the window is no news, and what
Diablo changed himself is left out."""

import datetime as dt
import threading
import time

from ... import owner, upcoming

MINE_S = 30 * 60
WAITING_MOST = 200
NEW, MOVED, CANCELLED, OTHER = "new", "moved", "cancelled", "other"
WHEN, WHAT = ("start", "end", "day", "last"), ("title", "place", "note")

_lock = threading.Lock()
_mine = {}
_waiting = []


def names(each):
    """What an event may be known by. A repeating one has the same series or uid at each of its times."""
    found = {each.get("series"), each.get("uid"), each.get("key")} - {None, ""}
    return {str(name) for name in found} | {title_at(each["title"], each["start"] if each["start"] is not None else each["day"])}


def title_at(title, when):
    return f"{upcoming.bare(title)} at {when}"


def mine(known):
    """These names are of something Diablo is changing now, so what comes of it is no news to him."""
    with _lock:
        now = time.time()
        for name in [name for name, until in _mine.items() if until < now]:
            del _mine[name]
        _mine.update(dict.fromkeys(known, now + MINE_S))


def _differs(old, new, fields):
    return any(old.get(name) != new.get(name) for name in fields)


def found(had, now, until, today, moment):
    """The changes between two reads of a calendar, as (change, event, how it was). `until` is the last day the earlier read reached."""
    def ahead(each):
        return each["start"] > moment if each["start"] is not None else each["last"] >= today
    fresh = sorted((each for key, each in now.items() if key not in had and ahead(each)), key=lambda each: each["day"])
    gone = [each for key, each in had.items() if key not in now and ahead(each)]
    known, left = set().union(*map(names, had.values())), set().union(*map(names, now.values()))
    out, said = [], set()

    def say(change, each, was=None):
        about = names(each) | (names(was) if was else set())
        if not about & said and each["answer"] != "no":
            out.append((change, each, was))
        said.update(about)

    for each in fresh:
        if not names(each) & known and each["day"] <= until:
            say(NEW, each)
    for was in gone:
        again = next((each for each in fresh if names(each) & names(was) and each["day"] <= until), None)
        if again:
            say(MOVED if _differs(was, again, WHEN) else OTHER, again, was)
        elif not (names(was) - {was["key"]}) & left or was["series"]:
            say(CANCELLED, was)
    for key, each in now.items():
        was = had.get(key)
        if was and ahead(each) and _differs(was, each, WHEN + WHAT):
            say(MOVED if _differs(was, each, WHEN) else OTHER, each, was)
    for each in fresh:
        if names(each) & known and each["day"] <= until:
            say(OTHER, each)
    return out


def seen(calendar, read, ahead_days):
    """Takes what store.replace says of one read. The first read of a calendar is no news, nor is one that could not be read whole."""
    if not read or not read["before"] or not read["whole"]:
        return
    zone = owner.zone()
    until = dt.datetime.fromtimestamp(read["before"], zone).date() + dt.timedelta(days=ahead_days)
    moment = time.time()
    changes = found(read["had"], read["now"], until.isoformat(), dt.datetime.fromtimestamp(moment, zone).date().isoformat(), moment)
    with _lock:
        for change, each, was in changes:
            about = names(each) | (names(was) if was else set())
            if not any(_mine.get(name, 0) > moment for name in about):
                _waiting.append({"change": change, "event": {**each, "in": calendar["name"], "calendar": calendar["id"]}, "was": was, "at": moment})
        del _waiting[:-WAITING_MOST]


def taken():
    """What waits to be told. It is taken out, and back() puts what was not taken in there again."""
    with _lock:
        out = _waiting[:]
        _waiting.clear()
    return out


def back(items):
    with _lock:
        _waiting[:0] = items


def forget():
    with _lock:
        _mine.clear()
        _waiting.clear()

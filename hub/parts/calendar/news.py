"""What became different in his calendars from one read to the next, for whoever waits on it (telling.py).

A repeating event is one thing however many of its times differ, a day that only came into the window is no news, and what
Diablo changed himself is left out."""

import collections
import datetime as dt
import re
import threading
import time

from ... import owner, upcoming
from .shape import NOTE_CHARS

MINE_S = 30 * 60
WAITING_MOST = 200
NEW, MOVED, CANCELLED, OTHER = "new", "moved", "cancelled", "other"
WHEN, WHAT = ("start", "end", "day", "last"), ("title", "place", "note")

WAY = re.compile(r"\s*https://\S+\s*$")
WAY_SPARE = 80

_lock = threading.Lock()
_mine = {}
_waiting = []


def title_at(title, when):
    return f"{upcoming.bare(title)} at {when}"


def called(each):
    """What this one time of an event is called, whatever its key is."""
    return title_at(each["title"], each["start"] if each["start"] is not None else each["day"])


def names(each):
    """What an event may be known by. A repeating one has the same series or uid at each of its times."""
    return {str(name) for name in (each.get("series"), each.get("uid"), each.get("key"), called(each)) if name}


def mine(known):
    """These names are of something Diablo is changing now, so what comes of it is no news to him."""
    with _lock:
        now = time.time()
        for name in [name for name, until in _mine.items() if until < now]:
            del _mine[name]
        _mine.update(dict.fromkeys(known, now + MINE_S))


def done(known):
    """What he changed is in the copy now, or was never changed: from here on it is somebody else who touches it."""
    with _lock:
        for name in known:
            _mine.pop(name, None)


def _differs(old, new, fields):
    return any(old.get(name) != new.get(name) and not (name == "note" and _way_added(old.get(name), new.get(name))) for name in fields)


def _way_added(old, new):
    """Whether a note only got the link to its online meeting at its end, which the hub itself writes there and cuts a long note for (shape.with_way)."""
    old, new = str(old or ""), str(new or "")
    way = WAY.search(new)
    if way is None:
        return False
    before = new[:way.start()]
    return before == old.rstrip() or len(new) >= NOTE_CHARS - WAY_SPARE and bool(before) and old.startswith(before)


def _his(had, now, marked):
    """The keys of what Diablo changed. A repeat he made is all of it, the times already over too."""
    made = {each["series"] for key, each in now.items() if key not in had and each["series"] and called(each) in marked}
    return {key for rows in (had, now) for key, each in rows.items() if names(each) & marked or each["series"] in made}


def found(had, now, until, today, moment, marked=frozenset(), whole=True):
    """The changes between two reads of a calendar, each {change, event, was, one}. `until` is the last day the earlier
    read reached, `marked` are the names of what Diablo changed. `one` says that the rest of its repeat stands as it was. When
    some of the calendar cannot be read, what is not there may still stand."""
    def ahead(each):
        return each["start"] > moment if each["start"] is not None else each["last"] >= today

    def soonest(rows):
        return sorted(rows, key=lambda each: (each["day"], each["start"] or 0))

    his = _his(had, now, marked)
    fresh = soonest(each for key, each in now.items() if key not in had and key not in his and ahead(each) and each["day"] <= until)
    gone = soonest(each for key, each in had.items() if key not in now and key not in his and ahead(each))
    known, left = set().union(*map(names, had.values())), set().union(*map(names, now.values()))
    first, same = {}, {}
    for each in fresh:
        same.setdefault(called(each), each)
        for name in names(each):
            first.setdefault(name, each)
    pairs, settled = [], set()
    for was in gone:
        again = same.get(called(was)) or next((first[name] for name in names(was) if name in first), None)
        if again is None:
            pairs.append((was, None))
        elif _differs(was, again, WHEN + WHAT):
            pairs.append((was, again))
        else:
            settled.add(again["key"])
    kept = [(had[key], each) for key, each in now.items() if key in had and key not in his and ahead(each) and _differs(had[key], each, WHEN + WHAT)]
    fresh = [each for each in fresh if each["key"] not in settled]
    touched = {(each["series"], each["key"]) for pair in (*pairs, *kept, *((each,) for each in fresh)) for each in pair if each}
    count = collections.Counter(series for series, _ in touched)
    stands = {each["series"] for key, each in now.items() if ahead(each) and (each["series"], key) not in touched}
    out, said = [], set()

    def say(change, each, was=None):
        about = names(each) | (names(was) if was else set())
        if each["answer"] == "no" or about & said:
            return
        said.update(about)
        out.append({"change": change, "event": each, "was": was, "one": bool(each["series"]) and count[each["series"]] == 1 and each["series"] in stands})

    for each in fresh:
        if not names(each) & known:
            say(NEW, each)
    for was, again in pairs:
        if again:
            say(MOVED if _differs(was, again, WHEN) else OTHER, again, was)
        elif whole and (was["series"] or not (names(was) - {was["key"]}) & left):
            say(CANCELLED, was)
    for was, each in kept:
        say(MOVED if _differs(was, each, WHEN) else OTHER, each, was)
    for each in fresh:
        if names(each) & known:
            say(OTHER, each)
    return out


def seen(calendar, read, ahead_days):
    """Takes what store.replace says of one read. The first read of a calendar is no news, nor is one of which more or less could
    be read than the time before."""
    if not read or not calendar["shown"] or not read["before"] or read["whole"] != read["was_whole"]:
        return
    zone, moment = owner.zone(), time.time()
    until = dt.datetime.fromtimestamp(read["before"], zone).date() + dt.timedelta(days=ahead_days)
    today = dt.datetime.fromtimestamp(moment, zone).date().isoformat()
    with _lock:
        marked = {name for name, late in _mine.items() if late > moment}
    changes = found(read["had"], read["now"], until.isoformat(), today, moment, marked, read["whole"])
    with _lock:
        for change in changes:
            _waiting.append({**change, "event": {**change["event"], "in": calendar["name"], "calendar": calendar["id"]}, "at": moment})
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

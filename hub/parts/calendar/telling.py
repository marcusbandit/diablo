"""Tells what happens in his calendars to whatever he asked to start on it (hub/happened.py): a new event, one that
changed, and one that begins soon. What Diablo did there himself is never told (news.py)."""

import datetime as dt
import hashlib
import logging
import time

from ... import happened, owner
from . import agenda, news
from .doing import shown, who
from .triggers import CHANGED, NEW, SOON
from .writing import times

logger = logging.getLogger(__name__)

SOON_S = 15 * 60
PEOPLE_NAMED = 20
_soon = {}


def _name(person):
    return person["name"] or person["mail"]


def _when(each):
    return shown(*times(each).values())


def _text(each, was=None):
    others = [_name(person) for person in who(each)]
    said = [f"When: {_when(each)}", was and _when(was) != _when(each) and f"It was: {_when(was)}", was and was["title"] != each["title"] and f"It was called: {was['title']}",
            each["place"] and f"Where: {each['place']}", was and was["place"] != each["place"] and f"It was at: {was['place'] or 'no place'}",
            f"Calendar: {each['in']}", others and f"With: {', '.join(others[:PEOPLE_NAMED])}{f' and {len(others) - PEOPLE_NAMED} more' if len(others) > PEOPLE_NAMED else ''}",
            each["series"] and "It repeats.", each["note"] and f"Note:\n{each['note']}"]
    return "\n".join(line for line in said if line)


def _made(kind, each, key, at, was=None, **fields):
    about = each["series"] or each["uid"] or each["key"]
    by = _name(each["host"]) if each["host"] and not each["his"] else ""
    return happened.Event(kind, hashlib.sha256(f"{about}\n{key}".encode()).hexdigest(), each["title"], _text(each, was), {"who": by, "calendar": each["in"], **fields}, about=about, at=at)


def _begins(each):
    return each["start"] if each["start"] is not None else each["day"]


def event(item):
    """The event for one change that news.py found. In two calendars it has one key, so it starts one thing."""
    each, change = item["event"], item["change"]
    if change == news.NEW:
        return _made(NEW, each, f"new {_begins(each)}", item["at"])
    now = [change, _begins(each), each["end"], each["last"], each["title"], each["place"], each["note"]]
    return _made(CHANGED, each, repr(now), item["at"], item["was"], change=change)


async def news_out():
    """Tells what changed since the last time. What was not taken in waits for the next round."""
    left = []
    for item in news.taken():
        kind = NEW if item["change"] == news.NEW else CHANGED
        if happened.waited_for(kind) and not await happened.tell(event(item)):
            left.append(item)
    news.back(left)


async def soon_out(now=None):
    """Tells of what begins within a quarter of an hour, each once."""
    now = time.time() if now is None else now
    if not happened.waited_for(SOON):
        return
    zone = owner.zone()
    first, last = (dt.datetime.fromtimestamp(at, zone).date().isoformat() for at in (now, now + SOON_S))
    for key in [key for key, start in _soon.items() if start < now]:
        del _soon[key]
    for each in agenda.between(first, last):
        if each["start"] is None or not now < each["start"] <= now + SOON_S:
            continue
        told = _made(SOON, each, f"soon {each['start']}", now)
        if told.key not in _soon and await happened.tell(told):
            _soon[told.key] = each["start"]


async def round():
    """What the loop of the calendars does each minute."""
    for part in (soon_out, news_out):
        try:
            await part()
        except Exception:
            logger.exception("could not tell what happens in the calendars")

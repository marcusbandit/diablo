"""Tells what happens in his calendars to whatever he asked to start on it (hub/happened.py): a new event, one that
changed, and one that begins soon. What Diablo did there himself is never told (news.py)."""

import collections
import datetime as dt
import hashlib
import logging
import time

from ... import happened, owner, upcoming
from . import agenda, news, store
from .doing import shown, who
from .triggers import CHANGED, NEW, SOON
from .writing import times

logger = logging.getLogger(__name__)

SOON_S = 15 * 60
PEOPLE_NAMED = 20
LAST_MOST = 500
UNKNOWN = "not known"
_soon = {}
_last = collections.OrderedDict()


def _name(person):
    """Somebody by name and address. The name alone is whatever they call themselves."""
    return f"{person['name']} <{person['mail']}>" if person["name"] and person["mail"] and person["name"] != person["mail"] else person["mail"] or person["name"]


def maker(each):
    """Who created an event, nothing when that is him. Many calendars do not say."""
    by = each["host"] if not each["his"] else each.get("maker") or each["host"]
    his = {mail.lower() for account in store.accounts() for mail in (account["user"], *account["mine"])}
    return UNKNOWN if not by else "" if by["mail"].lower() in his else _name(by)


def address(each):
    """The address of who created an event, as an order asks for it. A name is no proof of anybody, so it does not stand in."""
    by = each["host"] if not each["his"] else each.get("maker") or each["host"]
    return maker(each) and (by and by["mail"] or UNKNOWN)


def _when(each):
    return shown(*times(each).values())


def _repeats(item):
    if not item["event"]["series"]:
        return ""
    if item.get("one"):
        return "It is only this one of a repeat. The others stand as they were."
    return "It is all of a repeat that was to come, or more than one of it." if item.get("change") == news.CANCELLED else "It repeats."


def _text(item):
    each, was = item["event"], item.get("was")
    others = [_name(person) for person in who(each)]
    said = [f"When: {_when(each)}", was and _when(was) != _when(each) and f"It was: {_when(was)}", was and was["title"] != each["title"] and f"It was called: {was['title']}",
            each["place"] and f"Where: {each['place']}", was and was["place"] != each["place"] and f"It was at: {was['place'] or 'no place'}",
            f"Calendar: {each['in']}", f"Created by: {maker(each) or 'himself'}",
            others and f"With: {', '.join(others[:PEOPLE_NAMED])}{f' and {len(others) - PEOPLE_NAMED} more' if len(others) > PEOPLE_NAMED else ''}",
            _repeats(item), each["note"] and f"Note:\n{each['note']}"]
    return "\n".join(line for line in said if line)


def _begins(each):
    return each["start"] if each["start"] is not None else each["day"]


def _made(kind, item, key, at, begins=0, **fields):
    each = item["event"]
    return happened.Event(kind, hashlib.sha256(repr(key).encode()).hexdigest(), each["title"], _text(item), {"who": address(each), "calendar": each["in"], **fields}, about=each["uid"] or each["series"] or each["key"], at=at,
                          begins=begins, one=each["key"])


def event(item):
    """The event for one change that news.py found."""
    change, key = item["change"], (*_state(item), item["at"])
    begins = item["event"]["start"] or 0
    return _made(NEW, item, key, item["at"], begins) if change == news.NEW else _made(CHANGED, item, key, item["at"], begins, change=change)


def _state(item):
    """What a change left an event as, the same in each calendar that has it."""
    each = item["event"]
    return item["change"], upcoming.bare(each["title"]), _begins(each), each["end"], each["last"], each["place"], each["note"][:200]


def together(items):
    """The changes of one round with his calendars seen as one: what left a calendar and stands in another was moved there."""
    gone = {item["event"]["uid"]: item for item in items if item["change"] == news.CANCELLED and item["event"]["uid"]}
    came = {item["event"]["uid"] for item in items if item["change"] == news.NEW}
    standing = {}
    if gone:
        for each in store.events("0001-01-01", "9999-12-31"):
            standing.setdefault(each["uid"], set()).add(_begins(each))
    out = []
    for item in items:
        each, uid = item["event"], item["event"]["uid"]
        if item["change"] == news.NEW and uid in gone:
            was = gone[uid]["event"]
            if any(was[name] != each[name] for name in news.WHEN):
                out.append({**item, "change": news.MOVED, "was": was})
        elif not (item["change"] == news.CANCELLED and uid and (uid in came or _begins(each) in standing.get(uid, ()))):
            out.append(item)
    return out


async def news_out():
    """Tells what changed since the last time. What was not taken in waits for the next round. The same change in a
    second calendar is not told again."""
    left = []
    for item in together(news.taken()):
        kind, state, title = NEW if item["change"] == news.NEW else CHANGED, _state(item), upcoming.bare(item["event"]["title"])
        if _last.get(title) == state or not happened.waited_for(kind):
            continue
        if await happened.tell(event(item)):
            _last[title] = state
            _last.move_to_end(title)
            while len(_last) > LAST_MOST:
                _last.popitem(last=False)
        else:
            left.append(item)
    news.back(left)


async def soon_out(now=None):
    """Tells of what begins within a quarter of an hour, each once."""
    now = time.time() if now is None else now
    if not happened.waited_for(SOON):
        return
    zone = owner.zone()
    first, last = (dt.datetime.fromtimestamp(at, zone).date().isoformat() for at in (now, now + SOON_S))
    for key in [key for key in _soon if _soon[key] < now]:
        del _soon[key]
    for each in agenda.between(first, last):
        key = news.called(each)
        if each["start"] is None or key in _soon or not now < each["start"] <= now + SOON_S:
            continue
        if await happened.tell(_made(SOON, {"event": each}, ("soon", key), now, begins=each["start"])):
            _soon[key] = each["start"]


async def round():
    """What the loop of the calendars does each minute."""
    for part in (soon_out, news_out):
        try:
            await part()
        except Exception:
            logger.exception("could not tell what happens in the calendars")

"""What an event is on the hub, whichever calendar it came from."""

import datetime as dt
import re

from ... import owner

TITLE_CHARS, PLACE_CHARS, NOTE_CHARS, PEOPLE_MOST, LINK_CHARS = 300, 300, 4000, 200, 1000
UNSEEN = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]")


def line(text, limit):
    text = " ".join(UNSEEN.sub("", str(text or "")).split())
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def person(name, mail, answer=""):
    """Somebody in an event. answer is yes, no, maybe or nothing yet."""
    return {"name": line(name, 100), "mail": line(mail, 200), "answer": answer, "me": False}


def days(start, end):
    """The first and the last day of something on his clock. What ends at midnight is not on the day that begins then, and the
    end of a whole day is the day after it."""
    if isinstance(start, dt.datetime):
        zone = owner.zone()
        return start.astimezone(zone).date(), max(start, end - dt.timedelta(seconds=1)).astimezone(zone).date()
    return start, max(start, end - dt.timedelta(days=1))


def with_way(note, place, online):
    """The note with the link to the online meeting at its end, for calendars that keep it in a field of its own."""
    online = line(online, LINK_CHARS)
    if not online.startswith("https://") or online in note[:NOTE_CHARS] or online in str(place or ""):
        return note[:NOTE_CHARS].strip()
    return f"{note[:NOTE_CHARS - len(online) - 2].strip()}\n\n{online}".strip()


def event(*, key, title, start, end, uid="", place="", note="", people=(), host=None, his=True, series="", maybe=False, free=False, link="", ref="", answer=None, maker=None, online=""):
    """One time something happens. start and end are moments, or dates when it takes whole days, the end not in it. his says
    whether he may move it: nobody else called it. series names the event it repeats, ref is what its calendar
    calls it, and free says it leaves him free. answer is his own to an invitation, when it does not stand with the people. maker
    is who created it, where the calendar says so. online is the way into its online meeting, which then stands in the note when it is in no other place."""
    day, last = days(start, end)
    timed = isinstance(start, dt.datetime)
    others = [each for each in people if not each["me"]]
    answer = answer or next((each["answer"] or "open" for each in people if each["me"]), "")
    return {"key": str(key)[:1000], "uid": str(uid)[:1000], "title": line(title, TITLE_CHARS) or "busy", "start": start.timestamp() if timed else None, "end": end.timestamp() if timed else None,
            "day": day.isoformat(), "last": last.isoformat(), "place": line(place, PLACE_CHARS), "note": with_way(UNSEEN.sub("", str(note or "")).strip(), place, online),
            "people": list(people)[:PEOPLE_MOST], "others": len(others) + (0 if his or host is None or any(each["mail"].lower() == host["mail"].lower() for each in others) else 1),
            "host": host, "maker": maker, "his": bool(his), "series": series, "maybe": bool(maybe), "free": bool(free), "answer": "" if his else answer, "ref": str(ref),
            "link": link if str(link).startswith("https://") else ""}

"""What a meeting is asked to be, checked, and the card he says yes to."""

import datetime as dt
import time
from dataclasses import asdict, dataclass

from ... import happened, owner, parts, upcoming
from ..dialogue import holding
from ..dialogue.words import DANISH, LANGUAGES
from . import store
from .box import rooms
from .words import BRIEF, CHAT, MAY_SAY, NOTHING, SERVICES, SHOWN

TITLE_CHARS, TEXT_CHARS, NAME_CHARS = 120, 1200, 60
PAST_S, AHEAD_S = 4 * 3600, 60 * 86400
BEFORE_S = 60


class Problem(ValueError):
    """Why he does not join, in words for the one who asked."""


@dataclass(frozen=True)
class Asked:
    link: str
    service: str
    title: str
    at: float
    language: str
    may_say: str
    look_for: str

    @property
    def shown(self):
        return shown()

    @property
    def notice(self):
        return CHAT[self.language].format(name=name())

    @property
    def brief(self):
        return "\n".join((BRIEF.format(title=self.title, name=name()), MAY_SAY.format(may_say=self.may_say) if self.may_say else NOTHING.format(name=name())))

    def kept(self):
        return asdict(self)


def name():
    return owner.full_name() or owner.called()


def shown():
    """The name everybody in the meeting sees. The part that says what he is always fits."""
    return next((each for each in (SHOWN.format(name=name()), SHOWN.format(name=owner.called())) if len(each) <= NAME_CHARS), SHOWN.partition(" for")[0])


def text(arguments, key, most, needed=True):
    found = arguments.get(key)
    found = found.strip() if isinstance(found, str) else ""
    if needed and not found:
        raise Problem(f"{key} is missing")
    if len(found) > most:
        raise Problem(f"{key} is longer than {most} characters")
    return found


def moment(said, now):
    """When it begins, now without a time."""
    if not said:
        return now
    try:
        found = dt.datetime.fromisoformat(str(said).strip())
    except ValueError:
        raise Problem("at is a time such as 2026-12-22T14:00") from None
    at = (found if found.tzinfo else found.replace(tzinfo=owner.zone())).timestamp()
    if at < now - PAST_S:
        raise Problem("that time is over")
    if at > now + AHEAD_S:
        raise Problem("that is too far ahead")
    return at


def wanted(arguments, now=None):
    """The meeting. The card and the run both start here, so what he said yes to is what happens. Raises Problem."""
    now = time.time() if now is None else now
    found = rooms.room_for(arguments.get("link"))
    if found is None:
        raise Problem("the link is no Google Meet, Zoom or Teams meeting. He gives it, or it stands in the event in his calendar")
    language = arguments.get("language") or DANISH
    if language not in LANGUAGES:
        raise Problem("language is da or en")
    return Asked(found[1], found[0].id, " ".join(text(arguments, "title", TITLE_CHARS).split()), moment(arguments.get("at"), now), language,
                 text(arguments, "may_say", TEXT_CHARS, needed=False), text(arguments, "look_for", TEXT_CHARS, needed=False))


def card(arguments):
    asked = wanted(arguments)
    when = "{0:%A} {0.day} {0:%B, %H:%M}".format(dt.datetime.fromtimestamp(asked.at, owner.zone())) if arguments.get("at") else "Now"
    parts = [("Writes in the chat", asked.notice), ("May tell when asked", asked.may_say or "Nothing about you"), *([("Notes on", asked.look_for)] if asked.look_for else [])]
    return {
        "header": "Online meeting",
        "question": f"Shall I join the online meeting {asked.title}?",
        "yes": "Yes, join the meeting",
        "no": "No, don't join the meeting",
        "fields": [{"label": "Where", "value": SERVICES[asked.service]}, {"label": "Link", "value": asked.link.partition("?")[0]}, {"label": "When", "value": when},
                   {"label": "Name they see", "value": asked.shown}, {"label": "Language", "value": LANGUAGES[asked.language]}],
        "body": "\n\n".join(f"{label}:\n{words}" for label, words in parts),
    }


def begins_now(where):
    """When the event he joins for begins, now that it may have been moved. As it was when nobody can tell, None when it is gone. The others of a
    repeat are other meetings."""
    was, calendars = where.get("begins"), parts.hooks("calendar")
    if not was or not calendars:
        return was
    day = dt.datetime.fromtimestamp(was, owner.zone()).date()
    found = timed(calendars, day, day)
    if any(each["starts"] == was and (its(each, where) or upcoming.bare(each["title"]) == upcoming.bare(where["event"])) for each in found):
        return was
    mine = [each["starts"] for each in found if its(each, where)]
    if not mine:
        mine = [each["starts"] for each in timed(calendars, dt.datetime.now(owner.zone()).date(), day + dt.timedelta(seconds=AHEAD_S)) if its(each, where)]
    return min(mine, key=lambda at: abs(at - was), default=None)


def timed(calendars, first, last):
    return [each for hook in calendars for each in hook(first.isoformat(), last.isoformat()) if each.get("starts") is not None]


def its(entry, where):
    name = "one" if entry.get("repeats") else "uid"
    return bool(where.get(name)) and str(entry.get(name) or "")[:happened.KEY_CHARS] == where[name]


def stands(where):
    """Whether the event he joins for still begins then."""
    return begins_now(where) == where.get("begins")


def reserve(arguments, where):
    """Writes down a meeting he joins. Raises Problem."""
    asked = wanted(arguments)
    missing = holding.lacks()
    if missing:
        raise Problem(f"{missing[0][1]} is missing")
    try:
        return store.begin(asked.link, asked.service, asked.title, {**asked.kept(), "where": where}, asked.at)
    except store.Twice:
        raise Problem("that one is joined or planned already") from None
    except store.Full:
        raise Problem("too many meetings are waiting already") from None

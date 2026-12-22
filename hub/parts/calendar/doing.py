"""What he wants done in his calendars: worked out in full, asked about when others hear of it, then carried out.

An event only he is in is changed on his plain words. One with somebody else in it waits for his yes on a card, since they
get a mail from it. The wish is worked out again after his yes, from the event as it is then, and only what the card said is done.
"""

import datetime as dt
import hashlib
import json
import logging
import re
import uuid

from ... import deliver, doors, duty, gate, owner, personas, questions
from ..connections.wire import Problem
from . import accounts, news, store
from .outlook import MORE
from .rules import EVERY
from .shape import NOTE_CHARS, PLACE_CHARS, TITLE_CHARS, UNSEEN, line
from .words import CARD, PROBLEMS
from .writing import WRITERS, times

logger = logging.getLogger(__name__)

KIND = "calendar"
MAKE, MOVE, CANCEL, ANSWER = "make", "move", "cancel", "answer"
CARD_S = 7 * 24 * 3600
PEOPLE_MOST = 50
NAMED_MOST, APART_NAMED = 20, 5
MAIL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
HOUR, DAY = dt.timedelta(hours=1), dt.timedelta(days=1)


class Cannot(Exception):
    """Why a wish cannot be carried out, in words for Diablo."""


def id_of(calendar_id, key):
    """What an event goes by between Diablo and the hub. It stays the same when the copy is read again."""
    return f"{calendar_id}-{hashlib.sha256(key.encode()).hexdigest()[:10]}"


def named(event_id):
    """(account, calendar, event) an id stands for."""
    found = re.fullmatch(r"(\d{1,9})-([0-9a-f]{10})", str(event_id or "").strip())
    calendar = next((each for each in store.calendars() if found and each["id"] == int(found[1])), None)
    event = next((store.event(calendar["id"], key) for key in store.keys(calendar["id"]) if id_of(calendar["id"], key) == found[0]), None) if calendar else None
    if event is None:
        raise Cannot("there is no such event any more. Look it up again with calendar_find.")
    return store.account(calendar["account"]), calendar, event


def day(text, what="day"):
    try:
        return dt.date.fromisoformat(str(text).strip())
    except ValueError:
        raise Cannot(f"{what} must be a date like 2026-12-24.") from None


def clock(text, what="time"):
    found = re.fullmatch(r"([01]?\d|2[0-3])[:.]([0-5]\d)", str(text).strip())
    if not found:
        raise Cannot(f"{what} must be a time like 09:30.")
    return dt.time(int(found[1]), int(found[2]))


def span(wish, start, before):
    """How long something takes: as he says, else as before."""
    if wish.get("end"):
        end = dt.datetime.combine(start.date(), clock(wish["end"], "end"))
        naked = start.replace(tzinfo=None)
        return (end if end > naked else end + DAY) - naked
    return dt.timedelta(minutes=wish["minutes"]) if wish.get("minutes") else before


def new_times(wish):
    first = day(wish.get("day"))
    if wish.get("time"):
        start = dt.datetime.combine(first, clock(wish["time"]), owner.zone())
        return start, start + span(wish, start, HOUR)
    last = day(wish["last_day"], "last_day") if wish.get("last_day") else first
    if last < first:
        raise Cannot("last_day is before the day it starts.")
    return first, last + DAY


def other_times(wish, old):
    """(start, end) an event is to have that has `old` now, or None when they stay."""
    if not any(wish.get(name) for name in ("day", "time", "end", "minutes", "last_day", "all_day")):
        return None
    start, end = old
    whole = not isinstance(start, dt.datetime)
    if not whole:
        start, end = start.astimezone(owner.zone()), end.astimezone(owner.zone())
    length = end - start if whole else end.replace(tzinfo=None) - start.replace(tzinfo=None)
    first = day(wish["day"]) if wish.get("day") else start if whole else start.date()
    if wish.get("all_day") or whole and not wish.get("time"):
        last = day(wish["last_day"], "last_day") if wish.get("last_day") else first + length - DAY if whole else first
        if last < first:
            raise Cannot("last_day is before the day it starts.")
        return first, last + DAY
    start = dt.datetime.combine(first, clock(wish["time"]) if wish.get("time") else start.time(), owner.zone())
    return start, start + span(wish, start, HOUR if whole else length)


def people(wish, there=()):
    asked = [str(each).strip() for each in wish.get("people") or []]
    wrong = next((each for each in asked if not MAIL.match(each)), None)
    if wrong is not None:
        raise Cannot(f"{wrong!r} is no mail address. Give the address of each person.")
    known = {each["mail"].lower() for each in there}
    new = list({each.lower(): each for each in asked if each.lower() not in known}.values())
    if len(new) + len(known) > PEOPLE_MOST:
        raise Cannot(f"that is more than {PEOPLE_MOST} people.")
    return new


def chosen(name):
    """(account, calendar) a new event goes to."""
    open_ = [each for each in store.calendars() if each["writes"] and store.account(each["account"])["problem"] != "signed_out"]
    if not open_:
        raise Cannot("none of his calendars can be written to. He can connect one under Calendars.")
    if name:
        name = str(name).strip().lower()
        listed = {each["id"]: (each["name"].lower(), store.account(each["account"])["name"].lower(), store.account(each["account"])["user"].lower()) for each in open_}
        fits = [each for each in open_ if listed[each["id"]][0] == name] or [each for each in open_ if name in listed[each["id"]][1:]][:1] or [each for each in open_ if name in listed[each["id"]][0]]
        if len(fits) != 1:
            raise Cannot(f"{'more than one' if fits else 'no'} calendar he can write to is called that. There are: {', '.join(each['name'] for each in open_)}.")
        open_ = fits
    calendar = next((each for each in open_ if each["shown"] and each["main"]), None) or next((each for each in open_ if each["shown"]), open_[0])
    return store.account(calendar["account"]), calendar


def words(what, wish):
    """The title, place and note he gave."""
    for name, limit in (("title", TITLE_CHARS), ("place", PLACE_CHARS)):
        if wish.get(name) is not None:
            what[name] = line(wish[name], limit)
    if wish.get("note") is not None:
        what["note"] = UNSEEN.sub("", str(wish["note"])).strip()[:NOTE_CHARS]
    if "title" in what and not what["title"]:
        raise Cannot("it needs a title.")
    return what


def shown(start, end):
    """When something is, the way he reads it."""
    if not isinstance(start, dt.datetime):
        last = end - DAY
        return f"{_day(start)}, all day" if last <= start else f"{_day(start)} to {_day(last)}, all day"
    zone = owner.zone()
    start, end = start.astimezone(zone), end.astimezone(zone)
    return f"{_day(start)}, {start:%H:%M} to {end:%H:%M}" if (end - start) < DAY else f"{_day(start)}, {start:%H:%M} to {_day(end)}, {end:%H:%M}"


def _day(at):
    return f"{at:%A} {at.day} {at:%B}" + ("" if at.year == dt.datetime.now(owner.zone()).year else f" {at.year}")


def who(event):
    """Everybody in an event but him."""
    others = [each for each in event["people"] if not each["me"]]
    if event["host"] and not event["his"] and all(each["mail"].lower() != event["host"]["mail"].lower() for each in others):
        others.insert(0, event["host"])
    return others


def _named(people):
    return [each["mail"] or each["name"] for each in people]


class Job:
    """One wish worked out: what is done to which event, who hears of it, and what a card about it says."""

    def __init__(self, wish):
        self.do, self.every, self.event, self.what, self.whole, self.was = wish["do"], False, None, {}, None, None
        if self.do == MAKE:
            self.account, self.calendar = chosen(wish.get("calendar"))
            start, end = new_times(wish)
            self.what = words({"start": start, "end": end, "title": "", "zone": owner.zone().key}, wish)
            self.what["people"] = people(wish)
            if wish.get("repeats"):
                if wish["repeats"] not in EVERY:
                    raise Cannot(f"repeats must be one of {', '.join(EVERY)}.")
                if wish["repeats"] == "weekday" and start.weekday() > 4:
                    raise Cannot("every weekday starts on a weekday.")
                self.what.update(repeats=wish["repeats"], until=day(wish["until"], "until") if wish.get("until") else None)
                if self.what["until"] and self.what["until"] < (start.date() if isinstance(start, dt.datetime) else start):
                    raise Cannot("until is before the day it starts.")
            self.others = self.what["people"]
            self.at = (start, end)
            return
        self.account, self.calendar, known = named(wish.get("event"))
        writer = WRITERS.get(self.account["kind"])
        if writer is None or not self.calendar["writes"]:
            raise Cannot(f"the calendar {self.calendar['name']} can only be read here.")
        try:
            self.event = event = writer.fresh(self.account, self.calendar, known)
        except Problem as problem:
            if problem.code != "gone":
                raise
            event = None
        if event is None:
            raise Cannot("it is not in his calendar any more.")
        self.whole = writer.series(self.account, self.calendar, event) if event["series"] and wish.get("which") == "all" else None
        self.every = self.whole is not None
        if self.every:
            self.event = event = {**event, **{name: self.whole[name] for name in ("title", "place", "note")}, "title": line(self.whole["title"], TITLE_CHARS) or event["title"]}
        self.was = self.at = (event["slot"], event["slot"] + (self.whole["end"] - self.whole["start"])) if self.every else tuple(times(event).values())
        self.others = _named(who({**event, "people": self.whole["people"]} if self.every else event))
        invited = any(each["me"] for each in event["people"])
        if self.do == CANCEL and not event["his"]:
            self.do, wish = ANSWER, {**wish, "answer": "no"}
        if self.do == ANSWER:
            if event["his"] or not invited:
                raise Cannot("nobody invited him to that, so there is nothing to answer." if event["his"] else f"it is {self._host()}'s event and he is not on its list, so it can only be changed by them.")
            if wish.get("answer") not in ("yes", "no", "maybe"):
                raise Cannot("answer must be yes, no or maybe.")
            self.what = {"answer": wish["answer"]}
            self.others = _named([event["host"]] if event["host"] else [])
        elif self.do == MOVE:
            self._moves(wish)

    def _host(self):
        return (self.event["host"] or {}).get("name") or (self.event["host"] or {}).get("mail") or "somebody else"

    def _moves(self, wish):
        if not self.event["his"]:
            raise Cannot(f"it is {self._host()}'s event, so only they can change it. Offer to write to them.")
        what, at = words({"zone": owner.zone().key}, wish), other_times(wish, self.was)
        if "note" in what and self.event.get("online"):
            raise Cannot("the way into its online meeting stands in its note, so the note is only changed in Outlook itself.")
        if what.get("note") and (len(self.event["note"]) > NOTE_CHARS - 100 or MORE in self.event["note"]):
            raise Cannot("its note is longer than what is known of it here, and a new one would take the place of all of it. He can add to it in his calendar itself.")
        if at and self.every:
            what.update(by=self._shift(at), length=at[1].replace(tzinfo=None) - at[0].replace(tzinfo=None))
        elif at:
            what.update(start=at[0], end=at[1])
        what["people"] = people(wish, self.whole["there"] if self.every else self.event["people"])
        if not (at or what["people"] or any(name in what for name in ("title", "place", "note"))):
            raise Cannot("say what is to change.")
        self.at, self.others, self.what = at or self.at, list(dict.fromkeys([*what["people"], *self.others])), what

    def _shift(self, at):
        """How far the clock of every one of a repeat moves. They stay on their days, in the zone the repeat is kept in too."""
        old, begun, zone = self.was[0], self.whole["start"], self.whole["zone"]
        if isinstance(at[0], dt.datetime) and isinstance(old, dt.datetime):
            if zone is None:
                raise Cannot("it is not known here in which time zone that repeat is kept, so all of them can only be moved in his calendar itself.")
            by = at[0].replace(tzinfo=None) - old.astimezone(owner.zone()).replace(tzinfo=None)
            begun = begun.astimezone(zone)
            if at[0].date() == old.astimezone(owner.zone()).date() and (begun + by).date() == begun.date():
                return by
        raise Cannot("every one of a repeating event can only get another time of day. Move this one alone, or cancel all of them and make a new one.")

    @property
    def title(self):
        """What it is called now. A new name stands beside it on a card."""
        return self.event["title"] if self.event else self.what["title"]

    def fields(self):
        """What a card says, the most telling first."""
        what, was, when = self.what, shown(*self.was) if self.was else "", shown(*self.at)
        gone = [CARD[label] for label, name in (("where", "place"), ("note", "note")) if self.event and self.event[name] and what.get(name) == ""]
        told = [(CARD["what"], self.title), (CARD["new"], what["title"] if self.event and what.get("title") not in (None, self.title) else ""),
                (CARD["was"], was if was != when else ""), (CARD["when"], when), (CARD["answer"], CARD["answers"].get(what.get("answer") or "", "")),
                (CARD["repeats"], CARD["all"] if self.every else CARD["one"] if self.event and self.event["series"] else CARD["every"].get(what.get("repeats") or "", "")),
                (CARD["until"], _day(what["until"]) if what.get("until") else ""), (CARD["where"], what.get("place") or ""), (CARD["removed"], ", ".join(gone)), (CARD["calendar"], self.calendar["name"])]
        told = [(label, line(gate.spelled(value), questions.FIELD_VALUE_CHARS)) for label, value in told if value]
        return told[:questions.FIELDS_MAX], told[questions.FIELDS_MAX:]

    def _apart(self):
        """The times of a repeat that were moved before, when moving all of it may move them as well."""
        apart = self.whole["apart"] if self.every and "by" in self.what else []
        told = "; ".join(shown(*each) for each in apart[:APART_NAMED])
        return CARD["apart"].format(times=CARD["more"].format(people=told, count=len(apart) - APART_NAMED) if len(apart) > APART_NAMED else told) if apart else ""

    def body(self):
        """The rest of the card: what did not fit above, who hears of it, and a new note."""
        named = ", ".join(self.others[:NAMED_MOST])
        if len(self.others) > NAMED_MOST:
            named = CARD["more"].format(people=named, count=len(self.others) - NAMED_MOST)
        return "\n\n".join(gate.spelled(each) for each in (*(f"{label}: {value}" for label, value in self.fields()[1]), CARD["people"].format(people=named) if named else "", self._apart(), self.what.get("note") or "") if each)

    def print(self):
        """All of what he said yes to, whole, so a yes counts only while it is still that."""
        event = self.event and [self.event[name] for name in ("key", "title", "place", "note")]
        told = [self.do, self.calendar["id"], self.every, event, self.what, self.others, [each.isoformat() for each in (*(self.was or ()), *self.at)], self.whole and self.whole["apart"]]
        return hashlib.sha256(json.dumps(told, default=str).encode()).hexdigest()

    def _there(self):
        """The events in the copy by the title and time of the one that is made."""
        start = self.at[0]
        day = (start.astimezone(owner.zone()).date() if isinstance(start, dt.datetime) else start).isoformat()
        return {each["key"] for each in store.events(day, day, shown=False) if each["calendar"] == self.calendar["id"] and each["title"] == self.title and times(each)["start"] == start}

    def _names(self):
        """What this event may be known by in the next read, so that what is done here is no news."""
        start = self.at[0].timestamp() if isinstance(self.at[0], dt.datetime) else self.at[0].isoformat()
        known = news.names(self.event) if self.event else set()
        return {news.title_at(self.what.get("title") or self.title, start)} | (known if self.every or not self.event or not self.event["series"] else {self.event["key"]})

    def _sure(self, before):
        """Whether what was not answered was done after all, as far as the copy that was just read can tell."""
        if self.do == MAKE:
            return bool(self._there() - before)
        return self.do == CANCEL and store.event(self.calendar["id"], self.event["key"]) is None

    def run(self):
        """Does it. One line on what is so now. Nothing after the write may raise, or it would be done twice."""
        writer, done, before = WRITERS[self.account["kind"]], True, self._there() if self.do == MAKE else set()
        names = self._names()
        news.mine(names)
        try:
            if self.do == MAKE:
                writer.make(self.account, self.calendar, self.what)
            elif self.do == MOVE:
                writer.change(self.account, self.calendar, self.event, self.what, self.whole, tell=bool(self.others))
            elif self.do == CANCEL:
                writer.drop(self.account, self.calendar, self.event, self.whole, tell=bool(self.others))
            else:
                writer.answer(self.account, self.calendar, self.event, self.what["answer"], self.whole)
        except Problem as problem:
            if problem.code != "unsure":
                news.done(names)
                raise
            done = False
        try:
            read = accounts.refresh(self.calendar["id"])
            if done and read:
                news.done(names)
            done = done or self._sure(before)
        except Exception:
            logger.exception("a calendar could not be read after a change")
        title = self.what.get("title") or self.title
        if not done:
            return CARD["unsure"].format(title=title)
        return CARD["done"][self.what.get("answer") or self.do].format(title=title, when=shown(*self.at), calendar=self.calendar["name"])


def wanted(wish, origin="", persona=None, sure=True, room=False):
    """Carries out a wish, or puts it on a card when others hear of it: {"said"} or {"question"}. Raises Cannot. sure: whether
    somebody already held it to his words. When not, it goes on a card in any case. room: it comes from a room with several
    assistants, where no such card goes up."""
    if duty.is_standby():
        raise Cannot(PROBLEMS["standby"])
    try:
        job = Job(wish)
        if sure and not job.others:
            return {"said": job.run()}
    except Problem as problem:
        raise Cannot(PROBLEMS.get(problem.code) or PROBLEMS["strange"]) from None
    if room:
        raise Cannot(f"{doors.ELSEWHERE}.")
    return {"question": ask(job, wish, origin, persona)}


def ask(job, wish, origin, persona):
    for old in questions.pending():
        if own(old) and old["action"]["print"] == job.print():
            questions.cancel(question_id=old["id"])
    said = CARD["ask"][job.what.get("answer") or job.do]
    try:
        asked = questions.ask(f"calendar-card-{uuid.uuid4().hex[:12]}", {
            "header": CARD["header"], "question": said["question"].format(title=line(gate.spelled(job.title), 120)), "options": [{"label": said["yes"]}, {"label": CARD["no"]}], "allow_text": False,
            "approval": {"fields": [{"label": label, "value": value} for label, value in job.fields()[0]], "body": job.body(), "approve": 1},
        }, ttl_s=CARD_S, action={"kind": KIND, "wish": wish, "print": job.print()}, origin=origin, turn="", persona=persona or None, paired=True)
    except ValueError as error:
        raise Cannot(f"it does not fit on a card he can answer: {error}. Make the note or the title shorter.") from None
    deliver.store(asked["question"], KIND, [questions.public(asked)], meta={"pushed": False, "persona": personas.of(persona)})
    return asked


def own(question):
    """Whether a question is such a card (the hook "own card")."""
    return (question.get("action") or {}).get("kind") == KIND


def settled(question):
    """Carries out his answer to a card (the hook "action calendar"). What he is told. While the calendar
    cannot be reached the card stays."""
    if ((question.get("answer") or {}).get("choices") or [1])[0] != 0:
        return CARD["left"]
    try:
        job = Job(question["action"]["wish"])
    except Cannot:
        raise questions.Refused(CARD["other"]) from None
    except Problem as problem:
        raise questions.Problem(503, PROBLEMS.get(problem.code) or PROBLEMS["strange"]) from None
    if job.print() != question["action"]["print"]:
        raise questions.Refused(CARD["other"])
    try:
        return job.run()
    except Problem as problem:
        raise questions.Refused(CARD["failed"].format(why=PROBLEMS.get(problem.code) or PROBLEMS["strange"])) from None

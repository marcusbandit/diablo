"""What is planned next: on the bracket of every turn of his, and in every word about sleep.

Found on 2026-12-18: late at night Diablo told him going to bed in an hour or two would be fine, while a
one-off reminder for an important call was due early that morning. Nothing in the turn showed it. Now every
turn he writes or says, to Diablo and to Milim alike, carries an [upcoming] line (note()), and the
bedtime nudge (hub/parts/phone/bedtime.py) and a bedtime reminder (hub/parts/reminders/reminderfit.py) end on the first thing of
the morning (sleep_words()).

Two sources, each read cheaply and never allowed to break a turn. A source that could not be read is
named on the line, so it never reads as a free morning:

    reminders   the remind CLI's active reminders, read at the first use, again in the background every
                ROWS_S, and before the next turn once a reminder tool wrote (forget()). One-off
                ones always; a repeating one (bedtime, wake, the daily routine) only when it is the very
                next thing. A task is his own work for Diablo, never listed.
    calendar    what the parts that keep a calendar hold (the hook "calendar"): his exams, deadlines and
                events (hub/parts/study), and the copy of his own calendars (hub/parts/calendar), so no
                turn waits for the network. A timed entry stands at its time, one with no time on its
                day as all day. The same thing in two of them is there once.
    how far     the hook "calendars read" says whether a Google calendar is among them, whether all of it
                could be read and what was not reached for a while. Without Google the line says so, and
                the brain knows to look with its connector when it matters.

An invitation he has not answered stands there without its title: anybody can send one, and this line is in every turn.
One he said yes to has it, and the turn is then one that read somebody else's words (told()).

The window is upcoming.horizon_h hours (24). The first plan for sleep is the first timed thing within
upcoming.sleep_h hours (12) that is not a repeating reminder. upcoming.enabled off drops the line and the
sleep words.
"""

import datetime as dt
import logging
import re
import threading
import time

from . import owner, parts, settings

logger = logging.getLogger(__name__)

ZONE = owner.zone()
ROWS_S = 120
MOST = 6
TITLE_MOST = 80
SOURCE_MOST = 40
PLAIN = str.maketrans("[]", "()")
ASKED = "an invitation he has not answered"
THEIRS = "an event somebody else made"
KINDS = {"exam": "exam", "deadline": "deadline", "event": "event"}
SLEEP_RE = re.compile(r"\b(?:lights?[\s-]*(?:out|off)|bedtime|(?:go|get|head|off)\s+to\s+bed|sleep\w*|asleep)\b", re.I)
SENTENCE_RE = re.compile(r"^(.+?[.!?])(?:\s|$)")


def _number(key, default):
    try:
        return max(0.0, float(settings.get(key) or default))
    except (TypeError, ValueError):
        return float(default)


def enabled():
    return settings.is_on(settings.get("upcoming.enabled") or "on")


def horizon_s():
    return _number("upcoming.horizon_h", 24) * 3600


def sleep_s():
    return _number("upcoming.sleep_h", 12) * 3600


def clip(text, limit=TITLE_MOST):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def item(at, title, source, once=True, day=None, repeats=None, theirs=False):
    """One planned thing. at is an aware datetime, or None for one that takes its whole day. once is false for
    a repeating reminder, which is routine; a repeating calendar event is a plan and only says it repeats. theirs says somebody else gave it its title."""
    return {"at": at, "day": day or (at.astimezone(ZONE).date() if at else None), "title": clip(title),
            "source": source, "theirs": theirs, "once": once, "repeats": (not once) if repeats is None else repeats}


def bare(title):
    """A title as it is compared, so "exam: Algebra" and "Algebra exam" are one."""
    return " ".join(sorted(set(re.findall(r"\w+", str(title).lower())) - set(KINDS))) or str(title).lower()


def from_reminders(rows):
    out = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("kind") == "task" or row.get("status", "active") != "active":
            continue
        try:
            at = dt.datetime.strptime(str(row.get("next_due_utc") or ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        except ValueError:
            continue
        out.append(item(at, row.get("text"), "reminder", once=row.get("recurrence", "none") == "none"))
    return out


def ends(entry, day):
    """{"ends"} of a timed entry that says when it is over, else {}."""
    clock = re.fullmatch(r"(\d{2}):(\d{2})", str(entry.get("end") or ""))
    try:
        last = dt.date.fromisoformat(str(entry.get("until") or day))
    except ValueError:
        last = day
    return {"ends": dt.datetime(last.year, last.month, last.day, int(clock[1]), int(clock[2]), tzinfo=ZONE)} if clock else {}


def from_calendar(entries):
    out = []
    for entry in entries or []:
        try:
            day = dt.date.fromisoformat(str(entry.get("day") or ""))
        except ValueError:
            continue
        kind = KINDS.get(entry.get("kind"), "event")
        title = f"{kind}: {entry.get('title')}" if kind != "event" else entry.get("title")
        if entry.get("asked"):
            title = ASKED
        source = "calendar"
        if entry.get("source"):
            source, title = (clip(str(text).translate(PLAIN), limit) for text, limit in ((entry["source"], SOURCE_MOST), (title, TITLE_MOST)))
        repeats, theirs = bool(entry.get("repeats")), bool(entry.get("theirs"))
        over = ends(entry, day)
        if entry.get("starts") is not None:
            out.append(dict(item(dt.datetime.fromtimestamp(entry["starts"], ZONE), title, source, repeats=repeats, theirs=theirs), **over))
            continue
        clock = re.fullmatch(r"(\d{2}):(\d{2})", str(entry.get("at") or ""))
        if clock:
            at = dt.datetime(day.year, day.month, day.day, int(clock[1]), int(clock[2]), tzinfo=ZONE)
            out.append(dict(item(at, title, source, repeats=repeats, theirs=theirs), **over))
            continue
        try:
            last = dt.date.fromisoformat(str(entry.get("until") or "")) if entry.get("until") else day
        except ValueError:
            last = day
        out.append(dict(item(None, title, source, day=day, repeats=repeats, theirs=theirs), last=last))
    return out


class Behind:
    """A value read again in the background once it is older than seconds, so a turn never waits on a slow
    source it has read before. The first read and the one after forget() happen in the caller's thread.
    make() returns None when it failed: the last good value stays, and a failed first read is tried again
    after seconds."""

    def __init__(self, seconds, make, name):
        self.seconds = seconds
        self.make = make
        self.name = name
        self.lock = threading.Lock()
        self.value = None
        self.at = None
        self.busy = False
        self.round = 0

    def refresh(self, round_, owns_busy):
        try:
            found = self.make()
        except Exception as error:
            logger.info("upcoming: %s could not be read: %s", self.name, error.__class__.__name__)
            found = None
        with self.lock:
            if round_ == self.round:
                if found is not None:
                    self.value = found
                self.at = time.monotonic()
                if owns_busy:
                    self.busy = False

    def get(self):
        with self.lock:
            have = self.value is not None
            stale = self.at is None or time.monotonic() - self.at > self.seconds
            here = stale and not have
            behind = stale and not here and not self.busy
            if behind:
                self.busy = True
            round_ = self.round
        if here:
            self.refresh(round_, False)
        elif behind:
            threading.Thread(target=self.refresh, args=(round_, True), daemon=True, name=f"upcoming-{self.name}").start()
        with self.lock:
            return self.value

    def forget(self):
        with self.lock:
            self.value, self.at, self.busy, self.round = None, None, False, self.round + 1


def _read_rows():
    return next((read() for read in parts.hooks("reminders ahead")), None)


_rows = Behind(ROWS_S, lambda: _read_rows(), "the reminders")


def forget():
    """A reminder was added, changed or cancelled: the next turn reads them again before it goes on."""
    _rows.forget()


def _reminder_rows():
    """The reminders as last read, None when they never were."""
    rows = _rows.get()
    return None if rows is None else [row for row in rows if isinstance(row, dict)]


def _calendar_rows(first, last):
    """What the parts that keep a calendar have between two days."""
    return [entry for hook in parts.hooks("calendar") for entry in hook(first.isoformat(), last.isoformat())]


def dated(first, last):
    """What every part keeps for the days from first to last, soonest first. A thing two of them have is there once, his own
    exam or deadline before the same in one of his calendars."""
    rows = [entry for entry in _calendar_rows(first, last) if entry["day"] <= last.isoformat() and (entry.get("until") or entry["day"]) >= first.isoformat()]
    found = {}
    for entry in sorted(rows, key=lambda entry: (entry["day"], entry.get("at") or "", bool(entry.get("source")))):
        found.setdefault((entry["day"], entry.get("at") or "", bare(entry["title"])), entry)
    return list(found.values())


def _read_state():
    """How far the parts that read his own calendars got: {google, whole, late} of each."""
    return [hook() for hook in parts.hooks("calendars read")]


UNREAD = {"reminders": "His reminders could not be read.", "calendar": "His calendar could not be read.",
          "google": "His Google Calendar is not read here.", "part": "Not every event of his calendars is listed.",
          "late": "His calendars were last read over an hour ago."}


def gather(now=None, rows=None, entries=None, read=None):
    """(items, what could not be read, as UNREAD keys). rows, entries and read stand in for the reminders, the
    calendars and how far those were read."""
    now = time.time() if now is None else now
    today = dt.datetime.fromtimestamp(now, ZONE).date()
    last = dt.datetime.fromtimestamp(now + horizon_s(), ZONE).date()
    found, unread = [], []
    try:
        rows = _reminder_rows() if rows is None else rows
        if rows is None:
            unread.append("reminders")
        found += from_reminders(rows or [])
    except Exception:
        logger.exception("upcoming: the reminders could not be read")
        unread.append("reminders")
    try:
        found += from_calendar(_calendar_rows(today, last) if entries is None else entries)
        read = _read_state() if read is None else read
        unread += [key for key, is_so in (("google", not any(each["google"] for each in read)), ("part", not all(each["whole"] for each in read)),
                                          ("late", any(each["late"] for each in read))) if is_so]
    except Exception:
        logger.exception("upcoming: the calendar could not be read")
        unread.append("calendar")
    return found, unread


def choose(found, now):
    """The timed things in the window, soonest first, a repeating one only when it is the very first, then
    the all-day ones touching the window's days."""
    start = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    end = start + dt.timedelta(seconds=horizon_s())
    timed = sorted((f for f in found if f["at"] is not None and start < f["at"] <= end), key=lambda f: f["at"])
    timed = [f for i, f in enumerate(timed) if f["once"] or i == 0]
    today, last = start.astimezone(ZONE).date(), end.astimezone(ZONE).date()
    whole = [f for f in found if f["at"] is None and f["day"] <= last and f.get("last", f["day"]) >= today]
    seen, out = set(), []
    for f in timed + sorted(whole, key=lambda f: f["day"]):
        key = (f["at"] or f["day"], bare(f["title"]))
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out[:MOST]


def day_word(day, now):
    today = dt.datetime.fromtimestamp(now, ZONE).date()
    if day == today:
        return "today"
    if day == today + dt.timedelta(days=1):
        return "tomorrow"
    return day.strftime("%A")


def until_words(seconds):
    minutes = max(0, int(seconds // 60))
    hours, minutes = divmod(minutes, 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours} h" + (f" {minutes} min" if minutes else "")


def described(found, now):
    if found["at"] is None:
        shown = max(found["day"], dt.datetime.fromtimestamp(now, ZONE).date())
        last = found.get("last", found["day"])
        span = f" until {last.isoformat()}" if last > shown else ""
        return f"{day_word(shown, now)} all day{span}: {found['title']} ({found['source']})"
    local = found["at"].astimezone(ZONE)
    repeats = ", repeating" if found.get("repeats") else ""
    return (f"{day_word(local.date(), now)} {local:%H:%M}, in {until_words(found['at'].timestamp() - now)}: "
            f"{found['title']} ({found['source']}{repeats})")


def line(found, unread, now):
    hours = int(round(horizon_s() / 3600))
    head = f"[upcoming in the next {hours} h, local time"
    tail = "".join(" " + UNREAD[key] for key in unread)
    if not found:
        return f"{head}: {'nothing found' if unread else 'nothing planned'}.{tail}]"
    return f"{head}: " + "; ".join(described(f, now) for f in found) + "." + tail + "]"


def note(now=None, **sources):
    """The bracket's [upcoming] line, or "" when it is off."""
    return told(now, **sources)[0]


def told(now=None, **sources):
    """(that line, whether a title in it is somebody else's)."""
    if not enabled():
        return "", False
    now = time.time() if now is None else now
    try:
        found, unread = gather(now, **sources)
        chosen = choose(found, now)
        return line(chosen, unread, now), any(each["theirs"] for each in chosen)
    except Exception:
        logger.exception("upcoming: the line could not be made")
        return "", False


def first_plan(now=None, **sources):
    """(the first timed thing within upcoming.sleep_h hours that is no repeating reminder, or None; whether
    that is known). Not known when the reminders or a calendar he connected could not be read whole or lately. A Google
    Calendar that is not connected was never known to the hub."""
    now = time.time() if now is None else now
    found, unread = gather(now, **sources)
    end = now + min(sleep_s(), horizon_s())
    plan = next((f for f in choose(found, now) if f["at"] is not None and f["once"] and f["at"].timestamp() <= end), None)
    return plan, plan is not None or not {"reminders", "calendar", "part", "late"} & set(unread)


def span_words(seconds):
    """How long until then, rounded the safe way for sleep: under 5 hours, about 5 and a half hours."""
    hours = max(0.0, seconds) / 3600
    whole = int(hours)
    part = hours - whole
    if hours < 1:
        return "under an hour"
    if part >= 0.75:
        return f"under {whole + 1} hours"
    if part >= 0.25:
        return "about an hour and a half" if whole == 1 else f"about {whole} and a half hours"
    return "about an hour" if whole == 1 else f"about {whole} hours"


def short_title(title):
    title = " ".join(str(title or "").split())
    first = SENTENCE_RE.match(title)
    return (first[1] if first else title).rstrip(".!?").strip()


def sleep_words(now=None, **sources):
    """One sentence on the morning's first plan, for a word about sleep: "" when the morning is free, None when
    that is not known."""
    if not enabled():
        return ""
    now = time.time() if now is None else now
    try:
        found, known = first_plan(now, **sources)
    except Exception:
        logger.exception("upcoming: the first plan could not be read")
        return None
    if found is None:
        return "" if known else None
    local = found["at"].astimezone(ZONE)
    if day_word(local.date(), now) == "tomorrow":
        when = "tomorrow"
    else:
        when = "this morning" if local.hour < 12 else "today"
    return (f"You have {span_words(found['at'].timestamp() - now)} of sleep left before {local:%H:%M} {when}"
            + ("." if found["theirs"] else f": {short_title(found['title'])}."))


def about_sleep(text):
    """Whether a reminder's words are about going to bed."""
    return bool(SLEEP_RE.search(str(text or "")))

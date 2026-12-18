"""What is planned next: on the bracket of every turn of his, and in every word about sleep.

Found on 2026-12-18: at 03:44 Diablo told him going to bed around five would be fine, while a one-off
reminder for an important call was due at 09:45 that morning. Nothing in the turn showed it. Now every
turn he writes or says, to Diablo and to Milim alike, carries an [upcoming] line (note()), and the
bedtime nudge (hub/bedtime.py) and a bedtime reminder (hub/reminderfit.py) end on the first thing of
the morning (sleep_words()).

Three sources, each read cheaply and never allowed to break a turn:

    reminders   the remind CLI's active reminders, read at the first use, again in the background every
                ROWS_S, and before the next turn once a reminder tool wrote (forget()). One-off
                ones always; a repeating one (bedtime, wake, the daily routine) only when it is the very
                next thing. A task is his own work for Diablo, never listed.
    calendar    his Diablo calendar (db.calendar_entries): a timed entry at its time, one with no time on
                its day as all day.
    google      his Google Calendar through its private iCal address, DIABLO_CALENDAR_ICS in local.env,
                fetched at the first use and again in the background every FEED_S. Repeating and
                cancelled events are left out. Without the address the line says Google is not read, so
                the brain knows to look with its connector when it matters.

The window is upcoming.horizon_h hours (24). The first plan for sleep is the first timed one-off thing
within upcoming.sleep_h hours (12). upcoming.enabled off drops the line and the sleep words.
"""

import datetime as dt
import logging
import re
import threading
import time
import urllib.request
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import localenv, proactive, settings

logger = logging.getLogger(__name__)

COPENHAGEN = ZoneInfo("Europe/Copenhagen")
FEED_KEY = "DIABLO_CALENDAR_ICS"
FEED_S = 900
ROWS_S = 120
FEED_TIMEOUT_S = 5
FEED_MOST = 4 * 1024 * 1024
MOST = 6
TITLE_MOST = 80
KINDS = {"exam": "exam", "deadline": "deadline", "event": "event"}
SLEEP_RE = re.compile(r"\b(?:lights?[\s-]*(?:out|off)|bedtime|(?:go|get|head|off)\s+to\s+bed|sleep\w*|asleep)\b", re.I)
SENTENCE_RE = re.compile(r"^(.+?[.!?])(?:\s|$)")



def _number(key, default):
    try:
        return max(0.0, float(settings.get(key) or default))
    except (TypeError, ValueError):
        return float(default)


def enabled():
    return proactive.on(settings.get("upcoming.enabled") or "on")


def horizon_s():
    return _number("upcoming.horizon_h", 24) * 3600


def sleep_s():
    return _number("upcoming.sleep_h", 12) * 3600


def clip(text, limit=TITLE_MOST):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def item(at, title, source, once=True, day=None):
    """One planned thing. at is an aware datetime, or None for one that takes its whole day."""
    return {"at": at, "day": day or (at.astimezone(COPENHAGEN).date() if at else None), "title": clip(title),
            "source": source, "once": once}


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


def from_calendar(entries):
    out = []
    for entry in entries or []:
        try:
            day = dt.date.fromisoformat(str(entry.get("day") or ""))
        except ValueError:
            continue
        kind = KINDS.get(entry.get("kind"), "event")
        title = f"{kind}: {entry.get('title')}" if kind != "event" else entry.get("title")
        clock = re.fullmatch(r"(\d{2}):(\d{2})", str(entry.get("at") or ""))
        if clock:
            at = dt.datetime(day.year, day.month, day.day, int(clock[1]), int(clock[2]), tzinfo=COPENHAGEN)
            out.append(item(at, title, "calendar"))
            continue
        try:
            last = dt.date.fromisoformat(str(entry.get("until") or "")) if entry.get("until") else day
        except ValueError:
            last = day
        out.append(dict(item(None, title, "calendar", day=day), last=last))
    return out


def unfold(text):
    lines = []
    for raw in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def unescape(value):
    return re.sub(r"\\([\\;,nN])", lambda m: "\n" if m[1] in "nN" else m[1], value)


def ics_time(params, value):
    """(aware datetime, None) for a timed DTSTART, (None, date) for an all-day one, (None, None) when unread."""
    value = value.strip()
    try:
        if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
            return None, dt.datetime.strptime(value[:8], "%Y%m%d").date()
        moment = dt.datetime.strptime(value.rstrip("Z")[:15], "%Y%m%dT%H%M%S")
    except ValueError:
        return None, None
    if value.endswith("Z"):
        return moment.replace(tzinfo=dt.timezone.utc), None
    try:
        zone = ZoneInfo(params["TZID"]) if params.get("TZID") else COPENHAGEN
    except (ZoneInfoNotFoundError, ValueError):
        zone = COPENHAGEN
    return moment.replace(tzinfo=zone), None


def from_ics(text):
    """The one-off events of an iCalendar feed. Repeating ones, their moved occurrences and cancelled ones
    are left out: what repeats is routine, and expanding rules is not worth it here."""
    out, event = [], None
    for line in unfold(text):
        if line == "BEGIN:VEVENT":
            event = {}
            continue
        if line == "END:VEVENT":
            if event is not None and not ({"RRULE", "RECURRENCE-ID"} & event.keys()) and event.get("STATUS") != "CANCELLED":
                at, day = event.get("start", (None, None))
                if at is not None or day is not None:
                    found = item(at, event.get("SUMMARY") or "busy", "google", day=day)
                    if day is not None:
                        found["last"] = day
                    out.append(found)
            event = None
            continue
        if event is None or ":" not in line:
            continue
        head, value = line.split(":", 1)
        name, *rest = head.split(";")
        params = dict(part.split("=", 1) for part in rest if "=" in part)
        name = name.upper()
        if name == "DTSTART":
            event["start"] = ics_time({k.upper(): v.strip('"') for k, v in params.items()}, value)
        elif name == "SUMMARY":
            event["SUMMARY"] = unescape(value)
        elif name in ("RRULE", "RECURRENCE-ID"):
            event[name] = value
        elif name == "STATUS":
            event["STATUS"] = value.strip().upper()
    return out


def feed_url():
    return localenv.get(FEED_KEY).strip()


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "diablo-hub"})
    with urllib.request.urlopen(request, timeout=FEED_TIMEOUT_S) as answer:
        return from_ics(answer.read(FEED_MOST).decode("utf-8", "replace"))


class Behind:
    """A value read in the caller's thread the first time and after forget(), then again in the background
    once it is older than seconds, so a turn never waits on a slow source it has read before. make() returns
    None when it failed, and the last good value stays."""

    def __init__(self, seconds, make, name):
        self.seconds = seconds
        self.make = make
        self.name = name
        self.lock = threading.Lock()
        self.value = None
        self.at = 0.0
        self.busy = False
        self.round = 0

    def refresh(self, round_):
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
            self.busy = False

    def get(self):
        with self.lock:
            have = self.value is not None
            start = not self.busy and time.monotonic() - self.at > self.seconds
            if start:
                self.busy = True
            round_ = self.round
        if start and not have:
            self.refresh(round_)
        elif start:
            threading.Thread(target=self.refresh, args=(round_,), daemon=True, name=f"upcoming-{self.name}").start()
        with self.lock:
            return self.value

    def forget(self):
        with self.lock:
            self.value, self.at, self.round = None, 0.0, self.round + 1


def _read_feed():
    url = feed_url()
    return (url, fetch(url)) if url else None


def _read_rows():
    from .modules import reminders

    return reminders._upcoming()


_feed = Behind(FEED_S, lambda: _read_feed(), "the calendar feed")
_rows = Behind(ROWS_S, lambda: _read_rows(), "the reminders")


def forget():
    """A reminder was added, changed or cancelled: the next turn reads them again before it goes on."""
    _rows.forget()


def from_google():
    """The feed's events, or None when there is no feed or it was never read."""
    url = feed_url()
    if not url:
        return None
    found = _feed.get()
    if found is not None and found[0] != url:
        _feed.forget()
        found = _feed.get()
    return list(found[1]) if found is not None and found[0] == url else None


def _reminder_rows():
    return [row for row in _rows.get() or [] if isinstance(row, dict)]


def _calendar_rows(first, last):
    from . import db

    return db.calendar_entries(first.isoformat(), last.isoformat())


def gather(now=None, rows=None, entries=None, google=False):
    """(items, whether Google was read). google=False reads the feed; pass a list (or None) to skip it."""
    now = time.time() if now is None else now
    today = dt.datetime.fromtimestamp(now, COPENHAGEN).date()
    last = dt.datetime.fromtimestamp(now + horizon_s(), COPENHAGEN).date()
    found = []
    try:
        found += from_reminders(_reminder_rows() if rows is None else rows)
    except Exception:
        logger.exception("upcoming: the reminders could not be read")
    try:
        found += from_calendar(_calendar_rows(today, last) if entries is None else entries)
    except Exception:
        logger.exception("upcoming: the calendar could not be read")
    try:
        events = from_google() if google is False else google
    except Exception:
        logger.exception("upcoming: the calendar feed failed")
        events = None
    found += events or []
    return found, events is not None


def choose(found, now):
    """The timed things in the window, soonest first, a repeating one only when it is the very first, then
    the all-day ones touching the window's days."""
    start = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    end = start + dt.timedelta(seconds=horizon_s())
    timed = sorted((f for f in found if f["at"] is not None and start < f["at"] <= end), key=lambda f: f["at"])
    timed = [f for i, f in enumerate(timed) if f["once"] or i == 0]
    today, last = start.astimezone(COPENHAGEN).date(), end.astimezone(COPENHAGEN).date()
    whole = [f for f in found if f["at"] is None and f["day"] <= last and f.get("last", f["day"]) >= today]
    seen, out = set(), []
    for f in timed + sorted(whole, key=lambda f: f["day"]):
        key = (f["at"] or f["day"], f["title"].lower())
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out[:MOST]


def day_word(day, now):
    today = dt.datetime.fromtimestamp(now, COPENHAGEN).date()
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
        shown = max(found["day"], dt.datetime.fromtimestamp(now, COPENHAGEN).date())
        last = found.get("last", found["day"])
        span = f" until {last.isoformat()}" if last > shown else ""
        return f"{day_word(shown, now)} all day{span}: {found['title']} ({found['source']})"
    local = found["at"].astimezone(COPENHAGEN)
    repeats = "" if found["once"] else ", repeating"
    return (f"{day_word(local.date(), now)} {local:%H:%M}, in {until_words(found['at'].timestamp() - now)}: "
            f"{found['title']} ({found['source']}{repeats})")


def line(found, read_google, now):
    hours = int(round(horizon_s() / 3600))
    head = f"[upcoming in the next {hours} h, Copenhagen time"
    tail = "" if read_google else " His Google Calendar is not read here."
    if not found:
        return f"{head}: nothing planned.{tail}]"
    return f"{head}: " + "; ".join(described(f, now) for f in found) + "." + tail + "]"


def note(now=None, **sources):
    """The bracket's [upcoming] line, or "" when it is off."""
    if not enabled():
        return ""
    now = time.time() if now is None else now
    try:
        found, read_google = gather(now, **sources)
        return line(choose(found, now), read_google, now)
    except Exception:
        logger.exception("upcoming: the line could not be made")
        return ""


def first_plan(now=None, **sources):
    """The first timed one-off thing within upcoming.sleep_h hours, or None."""
    now = time.time() if now is None else now
    found, _ = gather(now, **sources)
    end = now + min(sleep_s(), horizon_s())
    return next((f for f in choose(found, now) if f["at"] is not None and f["once"] and f["at"].timestamp() <= end), None)


def span_words(seconds):
    """How long until then, rounded the safe way for sleep: under 5 hours, about 5 and a half hours."""
    hours = max(0.0, seconds) / 3600
    whole = int(hours)
    part = hours - whole
    if hours < 0.75:
        return "under an hour"
    if part >= 0.75:
        return f"under {whole + 1} hours"
    if part >= 0.25:
        return f"about {whole} and a half hours"
    return "about an hour" if whole == 1 else f"about {whole} hours"


def short_title(title):
    title = " ".join(str(title or "").split())
    first = SENTENCE_RE.match(title)
    return (first[1] if first else title).rstrip(".!?").strip()


def sleep_words(now=None, **sources):
    """One sentence on the morning's first plan, for a word about sleep, or "" when the morning is free."""
    if not enabled():
        return ""
    now = time.time() if now is None else now
    try:
        found = first_plan(now, **sources)
    except Exception:
        logger.exception("upcoming: the first plan could not be read")
        return ""
    if found is None:
        return ""
    local = found["at"].astimezone(COPENHAGEN)
    if day_word(local.date(), now) == "tomorrow":
        when = "tomorrow"
    else:
        when = "this morning" if local.hour < 12 else "today"
    return (f"You have {span_words(found['at'].timestamp() - now)} of sleep left before {local:%H:%M} {when}: "
            f"{short_title(found['title'])}.")


def about_sleep(text):
    """Whether a reminder's words are about going to bed."""
    return bool(SLEEP_RE.search(str(text or "")))

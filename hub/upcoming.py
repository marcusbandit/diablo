"""What is planned next: on the bracket of every turn of his, and in every word about sleep.

Found on 2026-12-18: late at night Diablo told him going to bed in an hour or two would be fine, while a
one-off reminder for an important call was due early that morning. Nothing in the turn showed it. Now every
turn he writes or says, to Diablo and to Milim alike, carries an [upcoming] line (note()), and the
bedtime nudge (hub/parts/phone/bedtime.py) and a bedtime reminder (hub/parts/reminders/reminderfit.py) end on the first thing of
the morning (sleep_words()).

Three sources, each read cheaply and never allowed to break a turn. A source that could not be read is
named on the line, so it never reads as a free morning:

    reminders   the remind CLI's active reminders, read at the first use, again in the background every
                ROWS_S, and before the next turn once a reminder tool wrote (forget()). One-off
                ones always; a repeating one (bedtime, wake, the daily routine) only when it is the very
                next thing. A task is his own work for Diablo, never listed.
    calendar    his Diablo calendar (hub/parts/study): a timed entry at its time, one with no time on
                its day as all day.
    google      his Google Calendar through its private iCal address, DIABLO_CALENDAR_ICS in local.env,
                fetched in the background at the first use and every FEED_S after. Daily and weekly
                repeats are expanded with their exceptions and moved occurrences; any other rule, or a
                feed over FEED_MOST, makes the line say not every Google event is listed. Cancelled
                events are left out. Without the address the line says Google is not read, so the brain
                knows to look with its connector when it matters.

The window is upcoming.horizon_h hours (24). The first plan for sleep is the first timed thing within
upcoming.sleep_h hours (12) that is not a repeating reminder. upcoming.enabled off drops the line and the
sleep words.
"""

import datetime as dt
import logging
import re
import threading
import time
import urllib.request
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import localenv, owner, parts, settings

logger = logging.getLogger(__name__)

ZONE = owner.zone()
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
    return settings.is_on(settings.get("upcoming.enabled") or "on")


def horizon_s():
    return _number("upcoming.horizon_h", 24) * 3600


def sleep_s():
    return _number("upcoming.sleep_h", 12) * 3600


def clip(text, limit=TITLE_MOST):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def item(at, title, source, once=True, day=None, repeats=None):
    """One planned thing. at is an aware datetime, or None for one that takes its whole day. once is false for
    a repeating reminder, which is routine; a repeating calendar event is a plan and only says it repeats."""
    return {"at": at, "day": day or (at.astimezone(ZONE).date() if at else None), "title": clip(title),
            "source": source, "once": once, "repeats": (not once) if repeats is None else repeats}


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
            at = dt.datetime(day.year, day.month, day.day, int(clock[1]), int(clock[2]), tzinfo=ZONE)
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
    """(aware datetime, None) for a timed value, (None, date) for an all-day one, (None, None) when unread."""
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
        zone = ZoneInfo(params["TZID"]) if params.get("TZID") else ZONE
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZONE
    return moment.replace(tzinfo=zone), None


def moment_key(at, day):
    return at.timestamp() if at is not None else day


def parse_ics(text):
    """The events of an iCalendar feed as dicts: start (at, day), end day, title, rule, the exceptions,
    the occurrence a moved one replaces (moved), uid and whether it is cancelled."""
    out, event = [], None
    for line in unfold(text):
        if line == "BEGIN:VEVENT":
            event = {"title": "busy", "rule": "", "except": set(), "uid": "", "moved": None, "cancelled": False}
            continue
        if line == "END:VEVENT":
            if event is not None and event.get("start", (None, None)) != (None, None):
                out.append(event)
            event = None
            continue
        if event is None or ":" not in line:
            continue
        head, value = line.split(":", 1)
        name, *rest = head.split(";")
        params = {k.upper(): v.strip('"') for k, v in (part.split("=", 1) for part in rest if "=" in part)}
        name = name.upper()
        if name == "DTSTART":
            event["start"] = ics_time(params, value)
        elif name == "DTEND":
            event["end"] = ics_time(params, value)[1]
        elif name == "SUMMARY":
            event["title"] = unescape(value) or "busy"
        elif name == "RRULE":
            event["rule"] = value.strip()
        elif name == "EXDATE":
            for each in value.split(","):
                event["except"].add(moment_key(*ics_time(params, each)))
        elif name == "RECURRENCE-ID":
            event["moved"] = moment_key(*ics_time(params, value))
        elif name == "UID":
            event["uid"] = value.strip()
        elif name == "STATUS":
            event["cancelled"] = value.strip().upper() == "CANCELLED"
    return out


WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
STEPS_MOST = 20000


def occurrences(event, last_day):
    """The start dates of a daily or weekly repeat up to last_day, from its first. None for any other rule."""
    rule = dict(part.split("=", 1) for part in event["rule"].upper().split(";") if "=" in part)
    if rule.get("FREQ") not in ("DAILY", "WEEKLY") or set(rule) - {"FREQ", "INTERVAL", "UNTIL", "COUNT", "BYDAY", "WKST"}:
        return None
    at, first = event["start"]
    first = first or at.date()
    try:
        every = max(1, int(rule.get("INTERVAL") or 1))
        count = int(rule["COUNT"]) if rule.get("COUNT") else None
        days = sorted({WEEKDAYS.index(d[-2:]) for d in rule["BYDAY"].split(",")}) if rule.get("BYDAY") else [first.weekday()]
    except ValueError:
        return None
    until = None
    if rule.get("UNTIL"):
        until_at, until_day = ics_time({}, rule["UNTIL"])
        until = until_day or until_at.astimezone(at.tzinfo if at is not None else ZONE).date()
    out, made, step = [], 0, 0
    while step < STEPS_MOST:
        if rule["FREQ"] == "DAILY":
            batch = [first + dt.timedelta(days=step * every)]
        else:
            week = first - dt.timedelta(days=first.weekday()) + dt.timedelta(weeks=step * every)
            batch = [week + dt.timedelta(days=d) for d in days]
        step += 1
        for day in batch:
            if day < first:
                continue
            if day > last_day or (until is not None and day > until) or (count is not None and made >= count):
                return out
            made += 1
            out.append(day)
    return out


def expand(events, now, horizon):
    """(items, whether every event could be read) for the window from now. A repeating event gives each of
    its occurrences, less its exceptions and the ones moved by another event of the same uid."""
    first_day = dt.datetime.fromtimestamp(now, ZONE).date() - dt.timedelta(days=1)
    last_day = dt.datetime.fromtimestamp(now + horizon, ZONE).date() + dt.timedelta(days=1)
    moved = {}
    for event in events:
        if event["moved"] is not None and event["uid"]:
            moved.setdefault(event["uid"], set()).add(event["moved"])
    out, whole = [], True
    for event in events:
        if event["cancelled"] and event["moved"] is None:
            continue
        at, day = event["start"]
        span = max(0, ((event.get("end") or day) - day).days - 1) if day is not None else 0
        if not event["rule"] or event["moved"] is not None:
            starts = [] if event["cancelled"] else [(at, day)]
        else:
            dates = occurrences(event, last_day)
            if dates is None:
                whole = False
                continue
            skip = event["except"] | moved.get(event["uid"], set())
            starts = []
            for each in dates:
                if each < first_day - dt.timedelta(days=span):
                    continue
                when = (dt.datetime.combine(each, at.timetz().replace(tzinfo=None)).replace(tzinfo=at.tzinfo), None) \
                    if at is not None else (None, each)
                if moment_key(*when) not in skip:
                    starts.append(when)
        for when_at, when_day in starts:
            found = item(when_at, event["title"], "google", day=when_day, repeats=bool(event["rule"]))
            if when_day is not None:
                found["last"] = when_day + dt.timedelta(days=span)
            out.append(found)
    return out, whole


def from_ics(text, now=None, horizon=None):
    """The events of an iCalendar feed in the window from now, as items."""
    now = time.time() if now is None else now
    return expand(parse_ics(text), now, horizon_s() if horizon is None else horizon)[0]


def feed_url():
    return localenv.get(FEED_KEY).strip()


def fetch(url):
    """The feed's events, or None when it is bigger than FEED_MOST: a cut feed could miss what is next."""
    request = urllib.request.Request(url, headers={"User-Agent": "diablo-hub"})
    with urllib.request.urlopen(request, timeout=FEED_TIMEOUT_S) as answer:
        body = answer.read(FEED_MOST + 1)
    if len(body) > FEED_MOST:
        logger.warning("upcoming: the calendar feed is over %d bytes, so it is not used", FEED_MOST)
        return None
    return parse_ics(body.decode("utf-8", "replace"))


class Behind:
    """A value read again in the background once it is older than seconds, so a turn never waits on a slow
    source it has read before. With wait_first, the first read and the one after forget() happen in the
    caller's thread; without, the caller gets None until the background read lands. make() returns None when
    it failed: the last good value stays, and a failed first read is tried again after seconds."""

    def __init__(self, seconds, make, name, wait_first=True):
        self.seconds = seconds
        self.make = make
        self.name = name
        self.wait_first = wait_first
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
            here = stale and not have and self.wait_first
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


def _read_feed():
    url = feed_url()
    events = fetch(url) if url else None
    return (url, events) if events is not None else None


def _read_rows():
    return next((read() for read in parts.hooks("reminders ahead")), None)


_feed = Behind(FEED_S, lambda: _read_feed(), "the calendar feed", wait_first=False)
_rows = Behind(ROWS_S, lambda: _read_rows(), "the reminders")


def forget():
    """A reminder was added, changed or cancelled: the next turn reads them again before it goes on."""
    _rows.forget()


def from_google(now=None):
    """(the feed's items in the window, whether all of them could be read), or None when there is no feed
    or it was never read."""
    url = feed_url()
    if not url:
        return None
    found = _feed.get()
    if found is not None and found[0] != url:
        _feed.forget()
        found = _feed.get()
    if found is None or found[0] != url:
        return None
    return expand(found[1], time.time() if now is None else now, horizon_s())


def _reminder_rows():
    """The reminders as last read, None when they never were."""
    rows = _rows.get()
    return None if rows is None else [row for row in rows if isinstance(row, dict)]


def _calendar_rows(first, last):
    """What the parts that keep a calendar have between two days."""
    return [entry for hook in parts.hooks("calendar") for entry in hook(first.isoformat(), last.isoformat())]


UNREAD = {"reminders": "His reminders could not be read.", "calendar": "His Diablo calendar could not be read.",
          "google": "His Google Calendar is not read here.", "google_part": "Not every Google event is listed."}


def gather(now=None, rows=None, entries=None, google=False):
    """(items, what could not be read, as UNREAD keys). rows and entries stand in for the reminders and the
    calendar; google=False reads the feed, else it is the feed's (items, whole) or None for none."""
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
    except Exception:
        logger.exception("upcoming: the calendar could not be read")
        unread.append("calendar")
    try:
        events = from_google(now) if google is False else google
    except Exception:
        logger.exception("upcoming: the calendar feed failed")
        events = None
    if events is None:
        unread.append("google")
    else:
        found += events[0]
        if not events[1]:
            unread.append("google_part")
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
        key = (f["at"] or f["day"], f["title"].lower())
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
    if not enabled():
        return ""
    now = time.time() if now is None else now
    try:
        found, unread = gather(now, **sources)
        return line(choose(found, now), unread, now)
    except Exception:
        logger.exception("upcoming: the line could not be made")
        return ""


def first_plan(now=None, **sources):
    """(the first timed thing within upcoming.sleep_h hours that is no repeating reminder, or None; whether
    that is known). Not known when the reminders or the calendar could not be read, or a Google feed that
    is set up could not be read whole. A Google Calendar that is not set up was never known to the hub."""
    now = time.time() if now is None else now
    found, unread = gather(now, **sources)
    end = now + min(sleep_s(), horizon_s())
    plan = next((f for f in choose(found, now) if f["at"] is not None and f["once"] and f["at"].timestamp() <= end), None)
    google_unknown = "google_part" in unread or ("google" in unread and feed_url())
    return plan, plan is not None or not ({"reminders", "calendar"} & set(unread) or google_unknown)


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
    return (f"You have {span_words(found['at'].timestamp() - now)} of sleep left before {local:%H:%M} {when}: "
            f"{short_title(found['title'])}.")


def about_sleep(text):
    """Whether a reminder's words are about going to bed."""
    return bool(SLEEP_RE.search(str(text or "")))

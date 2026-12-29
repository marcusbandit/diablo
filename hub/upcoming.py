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

    his word    what he said about one of them himself (hub/planwords.py) goes before all of these. One he called off is no plan: it
                is only named as off at the end of the line. One he doubts stays on the line, marked, and is never the first plan.
                One he moved counts at its new time.

The sentence about sleep is said once an evening, however many reminders and nudges there are (evening_words(), told_him()): again
only when the first plan has changed.

The window is upcoming.horizon_h hours (24). The first plan for sleep is the first timed thing within
upcoming.sleep_h hours (12) that is not a repeating reminder. upcoming.enabled off drops the line and the
sleep words.
"""

import datetime as dt
import logging
import re
import threading
import time

from . import owner, parts, planwords, settings

logger = logging.getLogger(__name__)

ZONE = owner.zone()
ROWS_S = 120
MOST = 6
TITLE_MOST = 80
SOURCE_MOST = 40
PLAIN = str.maketrans("[]", "()")
ASKED = "an invitation he has not answered"
THEIRS = "an event somebody else made"
OFFERED_MOST = 50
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


def plain(text, limit=TITLE_MOST):
    """clip() without the brackets that could close the line."""
    return clip(str(text or "").translate(PLAIN), limit)


def item(at, title, source, once=True, day=None, repeats=None, theirs=False, start=None, uid="", name=""):
    """One planned thing. at is an aware datetime, or None for one that takes its whole day. once is false for
    a repeating reminder, which is routine; a repeating calendar event is a plan and only says it repeats. theirs says somebody else gave it its title.
    start, uid and name are what his word about it is kept by (hub/planwords.py): when its source has it, and what that calls it."""
    day = day or (at.astimezone(ZONE).date() if at else None)
    return {"at": at, "day": day, "title": clip(title), "start": planwords.start_of(start or at or day), "uid": str(uid or ""), "name": bare(name or title),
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
        slot = (row.get("plan") or {}).get("slot")
        out.append(item(at, row.get("text"), planwords.REMINDER, once=row.get("recurrence", "none") == "none", uid=f"reminder {row['id']}" if row.get("id") else "",
                        start=dt.datetime.fromtimestamp(float(slot), ZONE) if slot else None))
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
            source, title = (plain(text, limit) for text, limit in ((entry["source"], SOURCE_MOST), (title, TITLE_MOST)))
        more = {"repeats": bool(entry.get("repeats")), "theirs": bool(entry.get("theirs")), "uid": entry.get("uid"), "name": entry.get("title")}
        over = ends(entry, day)
        if entry.get("starts") is not None:
            out.append(dict(item(dt.datetime.fromtimestamp(entry["starts"], ZONE), title, source, **more), **over))
            continue
        clock = re.fullmatch(r"(\d{2}):(\d{2})", str(entry.get("at") or ""))
        if clock:
            at = dt.datetime(day.year, day.month, day.day, int(clock[1]), int(clock[2]), tzinfo=ZONE)
            out.append(dict(item(at, title, source, **more), **over))
            continue
        try:
            last = dt.date.fromisoformat(str(entry.get("until") or "")) if entry.get("until") else day
        except ValueError:
            last = day
        out.append(dict(item(None, title, source, day=day, **more), last=last))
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


def heeded(found, words):
    """The items with his word about each of them, and one he moved at its new time."""
    out = []
    for each in found:
        word = planwords.about(each, words)
        if word and word["state"] == planwords.MOVED and each["at"]:
            to = dt.datetime.fromtimestamp(word["moved"], ZONE)
            each = dict(each, at=to, day=to.date(), **({"ends": each["ends"] + (to - each["at"])} if each.get("ends") else {}))
        out.append(dict(each, word=word) if word else each)
    return out


def state_of(each):
    return (each.get("word") or {}).get("state", "")


def span_with(first, last, words):
    """The days from first to last, widened to where the calendar still has what he moved."""
    days = [planwords.day_of(word) for word in words if word["state"] == planwords.MOVED]
    return min([first, *days]), max([last, *days])


def on_day(day, now=None):
    """Everything planned on a day, with his word about it."""
    words = planwords.live(now)
    found = from_reminders(_read_rows()) + from_calendar(_calendar_rows(*span_with(day, day, words)))
    return [each for each in heeded(found, words) if each["day"] <= day <= each.get("last", each["day"])]


def gather(now=None, rows=None, entries=None, read=None):
    """(items with his word about them, what could not be read, as UNREAD keys). rows, entries and read stand in for the reminders, the
    calendars and how far those were read."""
    now = time.time() if now is None else now
    today = dt.datetime.fromtimestamp(now, ZONE).date()
    last = dt.datetime.fromtimestamp(now + horizon_s(), ZONE).date()
    found, unread, words = [], [], planwords.live(now)
    try:
        rows = _reminder_rows() if rows is None else rows
        if rows is None:
            unread.append("reminders")
        found += from_reminders(rows or [])
    except Exception:
        logger.exception("upcoming: the reminders could not be read")
        unread.append("reminders")
    try:
        found += from_calendar(_calendar_rows(*span_with(today, last, words)) if entries is None else entries)
        read = _read_state() if read is None else read
        unread += [key for key, is_so in (("google", not any(each["google"] for each in read)), ("part", not all(each["whole"] for each in read)),
                                          ("late", any(each["late"] for each in read))) if is_so]
    except Exception:
        logger.exception("upcoming: the calendar could not be read")
        unread.append("calendar")
    return heeded(found, words), unread


def choose(found, now):
    """The timed things in the window, soonest first, a repeating one only when it is the very first, then
    the all-day ones touching the window's days. Nothing he called off."""
    return within([f for f in found if state_of(f) != planwords.CANCELLED], now)


def called_off(found, now):
    """What he called off in the window."""
    return within([f for f in found if state_of(f) == planwords.CANCELLED], now)


def within(found, now):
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
    heard = remark(found)
    if found["at"] is None:
        shown = max(found["day"], dt.datetime.fromtimestamp(now, ZONE).date())
        last = found.get("last", found["day"])
        span = f" until {last.isoformat()}" if last > shown else ""
        return f"{day_word(shown, now)} all day{span}: {found['title']} ({found['source']}){heard}"
    local = found["at"].astimezone(ZONE)
    repeats = ", repeating" if found.get("repeats") else ""
    return (f"{day_word(local.date(), now)} {local:%H:%M}, in {until_words(found['at'].timestamp() - now)}: "
            f"{found['title']} ({found['source']}{repeats}){heard}")


def remark(found):
    """What he said about it, as it stands behind it on the line."""
    word = found.get("word")
    if not word:
        return ""
    what = {planwords.CANCELLED: "off", planwords.UNCERTAIN: "NOT CERTAIN", planwords.MOVED: "at the time he moved it to"}[word["state"]]
    return f", {what}" + (f", he said \"{word['said']}\"" if word["said"] else "")


def line(found, unread, now, off=()):
    hours = int(round(horizon_s() / 3600))
    head = f"[upcoming in the next {hours} h, local time"
    tail = (" Called off: " + "; ".join(described(f, now) for f in off) + "." if off else "") + "".join(" " + UNREAD[key] for key in unread)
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
        chosen, off = choose(found, now), called_off(found, now)
        return line(chosen, unread, now, off), any(each["theirs"] for each in chosen + off)
    except Exception:
        logger.exception("upcoming: the line could not be made")
        return "", False


def first_plan(now=None, **sources):
    """(the first timed thing within upcoming.sleep_h hours that is no repeating reminder and that he does not doubt, or None; whether
    that is known). Not known when he doubts one and nothing else is planned, or when the reminders or a calendar he connected could not be read whole or lately. A Google
    Calendar that is not connected was never known to the hub."""
    now = time.time() if now is None else now
    found, unread = gather(now, **sources)
    end = now + min(sleep_s(), horizon_s())
    ahead = [f for f in choose(found, now) if f["at"] is not None and f["once"] and f["at"].timestamp() <= end]
    plan = next((f for f in ahead if state_of(f) != planwords.UNCERTAIN), None)
    return plan, plan is not None or not ahead and not {"reminders", "calendar", "part", "late"} & set(unread)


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
    return _sleep(now, **sources)[0]


_offered = {}


def night_of(now):
    """The evening a moment belongs to, from noon to noon, as the date it began on."""
    return (dt.datetime.fromtimestamp(now, ZONE) - dt.timedelta(hours=12)).date().isoformat()


def evening_words(by, now=None, **sources):
    """sleep_words() for one that speaks unasked, such as a reminder: None when another has told him of this plan this evening. by
    names the one that speaks, which hears the same however often it asks."""
    now = time.time() if now is None else now
    words, plan = _sleep(now, **sources)
    _offered.pop(by, None)
    if not plan:
        return words
    told = planwords.told(night_of(now))
    if told and told[0] == plan and told[1] != by:
        return None
    _offered[by] = (night_of(now), plan, words.partition(" before ")[2])
    for old in list(_offered)[:-OFFERED_MOST]:
        del _offered[old]
    return words


def told_him(by, text=None):
    """What evening_words() gave this one has reached him. text: what went out, which may have left it out."""
    night, plan, words = _offered.get(by) or ("", "", "")
    if not plan or text is not None and words not in " ".join(text.split()):
        return
    try:
        planwords.tell(night, plan, by)
    except Exception:
        logger.exception("upcoming: could not keep that he was told")


def _sleep(now=None, **sources):
    """(that sentence, which plan it names)."""
    if not enabled():
        return "", ""
    now = time.time() if now is None else now
    try:
        found, known = first_plan(now, **sources)
    except Exception:
        logger.exception("upcoming: the first plan could not be read")
        return None, ""
    if found is None:
        return "" if known else None, ""
    local = found["at"].astimezone(ZONE)
    if day_word(local.date(), now) == "tomorrow":
        when = "tomorrow"
    else:
        when = "this morning" if local.hour < 12 else "today"
    return (f"You have {span_words(found['at'].timestamp() - now)} of sleep left before {local:%H:%M} {when}"
            + ("." if found["theirs"] else f": {short_title(found['title'])}.")), f"{planwords.start_of(found['at'])} {found['name']}"


def about_sleep(text):
    """Whether a reminder's words are about going to bed."""
    return bool(SLEEP_RE.search(str(text or "")))

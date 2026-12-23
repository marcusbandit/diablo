"""iCalendar text (RFC 5545): the events in it, and each time they happen between two days.

A time stands in the zone the file names. A name nobody else knows, such as Outlook's "W. Europe Standard Time", is read
from the VTIMEZONE the file brings with it.
"""

import datetime as dt
import re
from zoneinfo import ZoneInfo

from ... import owner
from . import repeats
from .shape import NOTE_CHARS, PEOPLE_MOST, days, event, person

ANSWERS = {"ACCEPTED": "yes", "DECLINED": "no", "TENTATIVE": "maybe"}
LENGTH = re.compile(r"([+-]?)P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
ZERO = dt.timedelta(0)
STEPS_MOST, SIZE_MOST, ROW_SIZE, PERSON_SIZE, TEXT_MOST = 1_000_000, 20_000_000, 1000, 120, 20_000


class Room:
    """How much one calendar may take: the steps its rules are followed for, and the size of what comes out."""

    def __init__(self):
        self.steps, self.size = STEPS_MOST, SIZE_MOST

    def step(self):
        self.steps -= 1
        return self.steps >= 0

    def fits(self, held):
        self.size -= ROW_SIZE + min(len(held["note"]), NOTE_CHARS) + PERSON_SIZE * min(len(held["people"]), PEOPLE_MOST)
        return self.size >= 0


def unfold(text):
    lines = []
    for raw in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1].append(raw[1:])
        else:
            lines.append([raw])
    return ["".join(pieces) for pieces in lines]


def unescape(value):
    return re.sub(r"\\([\\;,nN])", lambda m: "\n" if m[1] in "nN" else m[1], value)


def split(line):
    """(name, parameters, value) of one line. A colon or a semicolon inside quotes belongs to a parameter."""
    parts, start, quoted = [], 0, False
    for at, sign in enumerate(line):
        if sign == '"':
            quoted = not quoted
        elif sign in ";:" and not quoted:
            parts.append(line[start:at])
            start = at + 1
            if sign == ":":
                break
    else:
        return line.upper(), {}, ""
    params = {key.upper(): value.strip('"') for key, _, value in (part.partition("=") for part in parts[1:])}
    return parts[0].upper(), params, line[start:]


class Zone(dt.tzinfo):
    """A zone as a file spells it out: from when each of its offsets holds, by the clock on the wall.
    The hour left out in spring counts by the clock before it, as zoneinfo has it."""

    def __init__(self, name, turns, room=None):
        self.name, self.turns, self.known, self.room = name, turns, {}, room or Room()

    def _turns(self, year):
        if year not in self.known:
            found = []
            for start, before, after, rule in self.turns:
                turned = repeats.days(rule, start.date(), dt.date(year, 12, 31), over=_until(rule, start.replace(tzinfo=dt.timezone(before))), room=self.room) if rule else [start.date()]
                found += [(dt.datetime.combine(day, start.time()), before, after) for day in turned or [start.date()]]
            self.known[year] = sorted(found)
        return self.known[year]

    def utcoffset(self, moment):
        wall, found = moment.replace(tzinfo=None), self._turns(moment.year)
        held = [turn for turn in found if turn[0] <= wall]
        if not held:
            return found[0][1] if found else ZERO
        at, before, after = held[-1]
        return before if after > before and wall < at + (after - before) else after

    def dst(self, moment):
        return ZERO

    def tzname(self, moment):
        return self.name


def _offset(text):
    found = re.fullmatch(r"([+-])(\d{2})(\d{2})(\d{2})?", text.strip())
    return (-1 if found[1] == "-" else 1) * dt.timedelta(hours=int(found[2]), minutes=int(found[3]), seconds=int(found[4] or 0)) if found else ZERO


def zones(lines):
    """The zones a file describes, by the name it gives them."""
    out, name, turns, turn, room = {}, "", [], None, Room()
    for line in lines:
        key, _, value = split(line)
        if line == "BEGIN:VTIMEZONE":
            name, turns = "", []
        elif line == "END:VTIMEZONE" and name and turns:
            out[name] = Zone(name, turns, room)
        elif line in ("BEGIN:STANDARD", "BEGIN:DAYLIGHT"):
            turn = {}
        elif line in ("END:STANDARD", "END:DAYLIGHT") and turn is not None:
            try:
                starts = [dt.datetime.strptime(each.strip()[:15], "%Y%m%dT%H%M%S") for each in (turn.get("DTSTART", ""), *filter(None, turn.get("RDATE", "").split(",")))]
                before, after = (_offset(turn.get(each, "")) for each in ("TZOFFSETFROM", "TZOFFSETTO"))
                turns += [(start, before, after, "" if at else turn.get("RRULE", "")) for at, start in enumerate(starts)]
            except ValueError:
                pass
            turn = None
        elif turn is not None:
            turn[key] = f"{turn[key]},{value}" if key == "RDATE" and key in turn else value
        elif key == "TZID":
            name = value
    return out


def known_zone(name):
    """The zone of a name everybody has, or None. One written as a path ends in it."""
    for each in (name, "/".join(name.split("/")[-2:])) if name else ():
        try:
            return ZoneInfo(each)
        except (KeyError, OSError, ValueError):
            pass
    return None


def zone_of(name, known):
    """The zone of a TZID: a known name, what the file itself says of it, else his own."""
    return known_zone(name) or known.get(name) or owner.zone()


def moment(params, value, known):
    """An aware datetime, a date for a whole day, or None for what cannot be read."""
    value = value.strip()
    try:
        if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
            return dt.datetime.strptime(value[:8], "%Y%m%d").date()
        found = dt.datetime.strptime(value.rstrip("Z")[:15], "%Y%m%dT%H%M%S")
    except ValueError:
        return None
    return found.replace(tzinfo=dt.timezone.utc if value.endswith("Z") else zone_of(params.get("TZID", ""), known))


def mark(at):
    """What names one occurrence: the moment it was to start, or its day."""
    return at.timestamp() if isinstance(at, dt.datetime) else at


def stamp(at):
    """The same as text, the way the key of an event ends."""
    return at.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") if isinstance(at, dt.datetime) else at.strftime("%Y%m%d")


def unstamp(text):
    return moment({}, text, {})


def length(text):
    found = LENGTH.match(text.strip().upper())
    if not found:
        return ZERO
    weeks, days, hours, minutes, seconds = (int(each or 0) for each in found.groups()[1:])
    try:
        return (-1 if found[1] == "-" else 1) * dt.timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds)
    except OverflowError:
        return dt.timedelta.max


def parse(text):
    """Every VEVENT of a file as a dict, with its times in the zones the file means."""
    lines = unfold(text)
    known, out, held, inside = zones(lines), [], None, 0
    for line in lines:
        if line == "BEGIN:VEVENT":
            held, inside = {"uid": "", "title": "", "place": "", "note": "", "link": "", "online": "", "rule": "", "extra": [], "except": set(), "moved": None,
                            "cancelled": False, "maybe": False, "free": False, "people": [], "host": None, "length": None, "end": None, "start": None}, 0
            continue
        if held is None:
            continue
        if line.startswith("BEGIN:"):
            inside += 1
        elif line == "END:VEVENT":
            if held["start"] is not None:
                out.append(held)
            held = None
        elif line.startswith("END:"):
            inside -= 1
        elif not inside:
            _take(held, *split(line), known)
    return out


def _take(held, name, params, value, known):
    if name in ("DTSTART", "DTEND"):
        held["start" if name == "DTSTART" else "end"] = moment(params, value, known)
    elif name in ("SUMMARY", "LOCATION", "DESCRIPTION"):
        held[{"SUMMARY": "title", "LOCATION": "place", "DESCRIPTION": "note"}[name]] = unescape(value[:TEXT_MOST])
    elif name in ("X-GOOGLE-CONFERENCE", "X-MICROSOFT-SKYPETEAMSMEETINGURL"):
        held["online"] = value.strip()
    elif name in ("UID", "URL", "RRULE"):
        held[{"UID": "uid", "URL": "link", "RRULE": "rule"}[name]] = value.strip()
    elif name == "DURATION":
        held["length"] = length(value)
    elif name == "RECURRENCE-ID":
        held["moved"] = moment(params, value, known)
    elif name in ("EXDATE", "RDATE"):
        found = [each for each in (moment(params, each.split("/")[0], known) for each in value.split(",")) if each is not None]
        held["except"].update(map(mark, found)) if name == "EXDATE" else held["extra"].extend(found)
    elif name == "STATUS":
        held["cancelled"], held["maybe"] = value.strip().upper() == "CANCELLED", value.strip().upper() == "TENTATIVE"
    elif name == "TRANSP":
        held["free"] = value.strip().upper() == "TRANSPARENT"
    elif name in ("ATTENDEE", "ORGANIZER"):
        address = re.sub(r"^mailto:", "", value.strip(), flags=re.I)
        who = person(params.get("CN", ""), address, ANSWERS.get(params.get("PARTSTAT", "").upper(), ""))
        if name == "ORGANIZER":
            held["host"] = who
        elif params.get("CUTYPE", "").upper() not in ("ROOM", "RESOURCE"):
            held["people"].append(who)


def _until(rule, start):
    """Whether a day lies past the UNTIL of a rule, for an event that starts at `start`."""
    text = repeats.parted(rule).get("UNTIL", "")
    end = moment({}, text, {}) if text else None
    if end is None:
        return None
    if isinstance(end, dt.datetime) and isinstance(start, dt.datetime):
        if not text.endswith("Z"):
            end = end.replace(tzinfo=start.tzinfo)
        return lambda day: dt.datetime.combine(day, start.timetz()).timestamp() > end.timestamp()
    last = end.date() if isinstance(end, dt.datetime) else end
    return lambda day: day > last


def _end(held, start):
    """When an occurrence that starts at `start` ends: as long after it on the clock as the event itself says."""
    whole = not isinstance(start, dt.datetime)
    first, end = held["start"], held["end"]
    if end is not None and isinstance(end, dt.datetime) == (not whole):
        if whole:
            span = end - first
        else:
            span = end.astimezone(first.tzinfo).replace(tzinfo=None) - first.replace(tzinfo=None)
    else:
        span = held["length"] if held["length"] is not None else dt.timedelta(days=1) if whole else ZERO
    return start + max(span, dt.timedelta(days=1) if whole else ZERO)


def _starts(held, moved, last_day, room):
    """(every start of an event up to last_day, whether its rule could be read)."""
    start = held["start"]
    if held["moved"] is not None or not (held["rule"] or held["extra"]):
        return [start], True
    timed = isinstance(start, dt.datetime)
    first = start.date() if timed else start
    ruled = repeats.days(held["rule"], first, last_day, over=_until(held["rule"], start), room=room) if held["rule"] else [first]
    found = [dt.datetime.combine(day, start.timetz()) if timed else day for day in ([first] if ruled is None else ruled)]
    found += [each for each in held["extra"] if isinstance(each, dt.datetime) == timed]
    gone = held["except"] | moved.get(held["uid"], set())
    alone = {}
    for each in found:
        if mark(each) not in gone and (each.date() if timed else each) not in held["except"]:
            alone.setdefault(mark(each), each)
    return list(alone.values()), ruled is not None


def _touches(start, end, first_day, last_day):
    day, last = days(start, end)
    return last >= first_day and day <= last_day


def expand(events, first_day, last_day, me=(), room=None):
    """(what happens between two days, whether all of it could be read). me are his own addresses. room is what the calendar has
    left, for one that comes in several files."""
    room = room or Room()
    moved, out, whole = {}, [], True
    mine = {each.lower() for each in me}
    for held in events:
        if held["moved"] is not None and held["uid"]:
            moved.setdefault(held["uid"], set()).add(mark(held["moved"]))
    for held in events:
        if held["cancelled"]:
            continue
        repeating, name = bool(held["rule"] or held["extra"] or held["moved"] is not None), held["uid"] or held["title"]
        try:
            starts, read = _starts(held, moved, last_day, room)
            spans = [(start, end) for start, end in ((start, _end(held, start)) for start in starts) if _touches(start, end, first_day, last_day)]
        except (OverflowError, ValueError):
            whole = whole and not repeating and held["start"].year in (dt.MINYEAR, dt.MAXYEAR)
            continue
        whole = whole and read
        people = [dict(each, me=each["mail"].lower() in mine) for each in held["people"]]
        host = held["host"]
        for start, end in spans:
            if not room.fits(held):
                return out, False
            asked = held["moved"] if held["moved"] is not None else start
            named = stamp(asked)
            out.append(event(
                key=f"{name}/{named}" if repeating else held["uid"] or f"{held['title']}/{named}", uid=held["uid"], title=held["title"], start=start, end=end, place=held["place"], note=held["note"],
                people=people, host=host, his=host is None or host["mail"].lower() in mine, series=name if repeating else "",
                maybe=held["maybe"], free=held["free"], link=held["link"], online=held["online"]))
    return out, whole

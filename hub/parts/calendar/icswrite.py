"""Changes iCalendar text for a CalDAV server, touching only what is meant: whatever else a file holds stays as it was."""

import datetime as dt
import re

from . import ics
from .rules import rule_of

LINE_BYTES = 74
ANSWERS = {"yes": "ACCEPTED", "no": "DECLINED", "maybe": "TENTATIVE"}
SET = {"title": "SUMMARY", "place": "LOCATION", "note": "DESCRIPTION"}
STAMPS = ("DTSTART", "DTEND", "EXDATE", "RDATE", "RECURRENCE-ID")
UTC = dt.timezone.utc


def escape(text):
    return str(text).replace("\\", "\\\\").replace("\r", "").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def folded(lines):
    out = []
    for line in lines:
        piece, size = "", 0
        for sign in line:
            wide = len(sign.encode())
            if size + wide > LINE_BYTES:
                out.append(piece)
                piece, size = " ", 1
            piece, size = piece + sign, size + wide
        out.append(piece)
    return "\r\n".join(out) + "\r\n"


def _name(line):
    return re.match(r"[^:;]*", line)[0].upper()


def _zone_lines(zone, start):
    """A VTIMEZONE with every change of the hour of a zone from the year before an event until ten years on."""
    lines, year = ["BEGIN:VTIMEZONE", f"TZID:{zone.key}"], start.year - 1
    at = dt.datetime(year, 1, 1, tzinfo=UTC)
    was = at.astimezone(zone).utcoffset()
    turns = [(at.astimezone(zone).replace(tzinfo=None), was, was, at.astimezone(zone).dst())]
    for _ in range(12 * 366):
        after = at + dt.timedelta(days=1)
        now = after.astimezone(zone).utcoffset()
        if now != was:
            low, high = at, after
            while high - low > dt.timedelta(minutes=1):
                middle = low + (high - low) / 2
                low, high = (middle, high) if middle.astimezone(zone).utcoffset() == was else (low, middle)
            turn = high.replace(second=0, microsecond=0)
            turns.append(((turn + was).replace(tzinfo=None), was, now, turn.astimezone(zone).dst()))
            was = now
        at = after
    for wall, before, after, summer in turns:
        kind = "DAYLIGHT" if summer else "STANDARD"
        lines += [f"BEGIN:{kind}", f"DTSTART:{wall:%Y%m%dT%H%M%S}", f"TZOFFSETFROM:{_offset(before)}", f"TZOFFSETTO:{_offset(after)}", f"END:{kind}"]
    return [*lines, "END:VTIMEZONE"]


def _offset(held):
    minutes = int(held.total_seconds() // 60)
    return f"{'-' if minutes < 0 else '+'}{abs(minutes) // 60:02d}{abs(minutes) % 60:02d}"


def _time(name, at, like="", known=None):
    """A line with a moment or a day, in the zone the line it stands for names."""
    params = ics.split(like)[1] if like else {}
    if not isinstance(at, dt.datetime):
        return f"{name};VALUE=DATE:{at:%Y%m%d}"
    if params.get("TZID"):
        named = params["TZID"] if re.fullmatch(r"[\w/+-]+", params["TZID"]) else f'"{params["TZID"]}"'
        return f"{name};TZID={named}:{at.astimezone(ics.zone_of(params['TZID'], known or {})):%Y%m%dT%H%M%S}"
    return f"{name}:{at.astimezone(UTC):%Y%m%dT%H%M%SZ}"


def make(what, uid, host, now):
    """The file of a new event."""
    start, end, rule = what["start"], what["end"], rule_of(what)
    zoned = rule and isinstance(start, dt.datetime)
    like = f"X;TZID={start.tzinfo.key}:" if zoned else ""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Diablo//Calendar//EN", *(_zone_lines(start.tzinfo, start) if zoned else []),
             "BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{now:%Y%m%dT%H%M%SZ}", _time("DTSTART", start, like), _time("DTEND", end, like), f"SUMMARY:{escape(what['title'])}"]
    lines += [f"{SET[name]}:{escape(what[name])}" for name in ("place", "note") if what.get(name)] + ([f"RRULE:{rule}"] if rule else [])
    lines += _invited(what.get("people") or (), host)
    return folded([*lines, "END:VEVENT", "END:VCALENDAR"])


def _invited(people, host, called=False):
    return ([] if called or not people else [f"ORGANIZER:mailto:{host}", f"ATTENDEE;PARTSTAT=ACCEPTED:mailto:{host}"]) + [
        f"ATTENDEE;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:{each}" for each in people]


class File:
    """A file taken apart: the lines before its events, each event, the lines after. An event is its own lines."""

    def __init__(self, text):
        self.lines = [line for line in ics.unfold(text) if line]
        self.known, self.parts, held = ics.zones(self.lines), [], None
        for line in self.lines:
            if line.upper() == "BEGIN:VEVENT":
                held = []
                self.parts.append(held)
            (held if held is not None else self.parts).append(line)
            if line.upper() == "END:VEVENT":
                held = None

    def text(self):
        return folded([line for part in self.parts for line in (part if isinstance(part, list) else [part])])

    def events(self):
        return [part for part in self.parts if isinstance(part, list)]

    def own(self, event):
        """(place, line) of what the event says itself, not its alarms."""
        inside = 0
        for at, line in enumerate(event[1:-1], 1):
            if line.upper().startswith("END:"):
                inside -= 1
            elif line.upper().startswith("BEGIN:"):
                inside += 1
            elif not inside:
                yield at, line

    def line(self, event, name):
        return next((line for _, line in self.own(event) if _name(line) == name), "")

    def moment(self, event, name):
        held = self.line(event, name)
        return ics.moment(*ics.split(held)[1:], self.known) if held else None

    def drop(self, event, *names):
        for at in reversed([at for at, line in self.own(event) if _name(line) in names]):
            del event[at]

    def put(self, event, *lines):
        event[1:1] = lines

    def main(self):
        return next((event for event in self.events() if not self.line(event, "RECURRENCE-ID")), None)

    def apart(self, stamp):
        """The event that stands for one occurrence, made out of the repeat when it was as the others so far. None when there is no repeat."""
        event, main = self.one(stamp), self.main()
        if event is not None or main is None:
            return event
        event = list(main)
        self.drop(event, "RRULE", "RDATE", "EXDATE")
        self.put(event, _time("RECURRENCE-ID", ics.unstamp(stamp), self.line(main, "DTSTART"), self.known))
        self.parts.insert(max(at for at, part in enumerate(self.parts) if isinstance(part, list)) + 1, event)
        return event

    def span(self, event):
        """(start, end) of an event as the file has it."""
        start, end = self.moment(event, "DTSTART"), self.moment(event, "DTEND")
        if start is not None and end is None:
            held = self.line(event, "DURATION")
            end = start + (ics.length(ics.split(held)[2]) if held else dt.timedelta(0 if isinstance(start, dt.datetime) else 1))
        return start, end

    def one(self, stamp):
        """The event that stands for one occurrence that was changed before."""
        return next((event for event in self.events() if self.line(event, "RECURRENCE-ID") and ics.stamp(self.moment(event, "RECURRENCE-ID")) == stamp), None)

    def follow(self, event, old, length):
        """Puts an occurrence that was changed before at the clock time the others have now, on the day it was."""
        slot, (start, end) = self.moment(event, "RECURRENCE-ID"), old
        if not all(isinstance(each, dt.datetime) for each in (slot, start, end)):
            return
        like = {name: self.line(event, name) for name in ("DTSTART", "DTEND")}
        begins = dt.datetime.combine(start.astimezone(slot.tzinfo).date(), slot.time(), slot.tzinfo)
        self.drop(event, "DTSTART", "DTEND", "DURATION")
        self.put(event, _time("DTSTART", begins, like["DTSTART"], self.known), _time("DTEND", begins + length, like["DTEND"] or like["DTSTART"], self.known))

    def touched(self, event, now):
        number = re.fullmatch(r"\d{1,6}", ics.split(self.line(event, "SEQUENCE"))[2] if self.line(event, "SEQUENCE") else "0")
        self.drop(event, "SEQUENCE", "DTSTAMP", "LAST-MODIFIED")
        self.put(event, f"SEQUENCE:{int(number[0]) + 1 if number else 1}", f"DTSTAMP:{now:%Y%m%dT%H%M%SZ}", f"LAST-MODIFIED:{now:%Y%m%dT%H%M%SZ}")

    def write(self, event, what, host):
        """Puts what is meant into one event."""
        if "start" in what:
            like = {name: self.line(event, name) for name in ("DTSTART", "DTEND")}
            self.drop(event, "DTSTART", "DTEND", "DURATION")
            self.put(event, _time("DTSTART", what["start"], like["DTSTART"], self.known), _time("DTEND", what["end"], like["DTEND"] or like["DTSTART"], self.known))
        for name, line in SET.items():
            if name in what:
                self.drop(event, line)
                self.put(event, *([f"{line}:{escape(what[name])}"] if what[name] else []))
        there = {_mail(line) for _, line in self.own(event) if _name(line) == "ATTENDEE"}
        new = [each for each in what.get("people") or () if each.lower() not in there]
        if new:
            event[-1:-1] = _invited(new, host, called=bool(self.line(event, "ORGANIZER")))


def changed(text, stamp, what, host, now, every=False):
    """The file with one event changed: the only one, one occurrence of a repeat by its stamp, or every one of them. For an
    occurrence `what` holds its start and end, moved or not. For every one of them "by" is how far their clock moves and
    "length" how long each takes that took as long as the others. An occurrence that was moved before follows when the clock moves."""
    file = File(text)
    main = file.main()
    event = file.apart(stamp) if stamp and not every else main
    if event is None:
        return None
    if every and "by" in what:
        begun, ended = file.span(main)
        for each in file.events():
            old, slot = file.span(each), file.moment(each, "RECURRENCE-ID")
            for at, line in list(file.own(each)):
                if _name(line) in STAMPS or _name(line) == "RRULE":
                    each[at] = shifted(line, what["by"])
            if each is not main and (what["by"] or old[0] == slot):
                file.follow(each, old, what["length"] if ended - begun == old[1] - old[0] else old[1] - old[0])
        file.drop(main, "DTEND", "DURATION")
        begun = file.moment(main, "DTSTART")
        file.put(main, _time("DTEND", begun + what["length"], file.line(main, "DTSTART"), file.known))
        what = {name: value for name, value in what.items() if name not in ("start", "end")}
    for each in file.events() if every else [event]:
        file.write(each, what, host)
        file.touched(each, now)
    return file.text()


def shifted(line, by):
    """A line with its clock times moved. An UNTIL in a rule moves along."""
    def move(found):
        return f"{dt.datetime.strptime(found[0], '%Y%m%dT%H%M%S') + by:%Y%m%dT%H%M%S}"

    head, sign, value = line.rpartition(":") if _name(line) != "RRULE" else ("", "", line)
    return head + sign + re.sub(r"\d{8}T\d{6}", move, value)


def without(text, stamp, now):
    """The file without one occurrence of its repeat."""
    file = File(text)
    main, one = file.main(), file.one(stamp)
    if one is not None:
        file.parts.remove(one)
    if main is None:
        return file.text() if file.events() else None
    file.put(main, _time("EXDATE", ics.unstamp(stamp), file.line(main, "DTSTART"), file.known))
    file.touched(main, now)
    return file.text()


def answered(text, mine, answer, stamp="", times=None):
    """The file with his answer to an invitation: in the one occurrence of a repeat that `stamp` names, which `times` says
    when it is, else in every event he is asked to."""
    file, mine = File(text), {each.lower() for each in mine}
    found = False
    if stamp:
        one = file.apart(stamp)
        if one is not None:
            file.write(one, times, "")
    for event in file.events() if not stamp else [] if one is None else [one]:
        for at, line in list(file.own(event)):
            if _name(line) == "ATTENDEE" and _mail(line) in mine:
                head = line[:len(line) - len(ics.split(line)[2]) - 1]
                event[at] = f"{re.sub(r';(PARTSTAT|RSVP)=[^;:]*', '', head, flags=re.I)};PARTSTAT={ANSWERS[answer]}:{ics.split(line)[2]}"
                found = True
    return file.text() if found else None


def _mail(line):
    return re.sub(r"^mailto:", "", ics.split(line)[2].strip(), flags=re.I).lower()


def whole(text):
    """All of a repeat: when it began, in which zone, each of its events with the one they come from first, and the time the
    repeat has for each next to its own. None when the file only holds single ones, as after an invitation to one of them."""
    file = File(text)
    main = file.main()
    if main is None:
        return None
    start, end = file.span(main)
    listed = sorted(ics.parse(text), key=lambda each: each["moved"] is not None)
    spans = [(file.moment(event, "RECURRENCE-ID"), *file.span(event)) for event in file.events() if event is not main]
    return {"start": start, "end": end, "zone": start.tzinfo if isinstance(start, dt.datetime) else None, "listed": listed, "spans": spans}

"""Due-time logic: parsing, local wall times, recurrence and DST.

Every reminder keeps its time as a wall clock time in the owner's zone
(DIABLO_TIMEZONE in local.env, else this box's own), so a daily reminder at 13:00
stays at 13:00 across the switch to and from summer time. The UTC instant is
derived from the wall time each time it is needed.

Recurrences, as stored: none, hourly, daily, weekdays, weekly, manual (only when
he says run it), "every 3h" (minutes, hours or days) and "cron 0 9 * * 1-5".

DST edge cases, decided once here:
- A wall time that does not exist (the spring gap, 02:00 to 03:00 on the last
  Sunday of March) fires at the same distance past the gap: 02:30 becomes 03:30.
- A wall time that happens twice (the autumn overlap, 02:00 to 03:00 on the
  last Sunday of October) fires once, at the first of the two, summer time.
- An interval of an hour or less counts real time, so it also runs in the hour
  that comes twice. A longer one keeps its clock times.
"""

import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

LOCAL_ENV = Path.home() / ".config" / "diablo" / "local.env"


def _known(name):
    try:
        ZoneInfo(name)
    except (OSError, ValueError, LookupError):
        return ""
    return name


def _from_local_env():
    try:
        lines = Path(os.environ.get("DIABLO_LOCAL_ENV") or LOCAL_ENV).read_text().splitlines()
    except OSError:
        return ""
    for line in lines:
        key, _, value = line.strip().removeprefix("export ").partition("=")
        if key.strip() == "DIABLO_TIMEZONE":
            return value.strip().strip("\"'")
    return ""


def _box_zone():
    try:
        target = str(Path("/etc/localtime").resolve())
    except OSError:
        return ""
    return target.split("zoneinfo/", 1)[1] if "zoneinfo/" in target else ""


def zone_name():
    """The owner's zone. The unit gets it as an environment variable; the CLI run by hand reads the same file."""
    for wanted in (os.environ.get("DIABLO_TIMEZONE", "").strip(), _from_local_env(), _box_zone()):
        if wanted and _known(wanted):
            return wanted
    return "UTC"


def zone(name):
    return ZoneInfo(name) if name and _known(name) else None


TZ_NAME = zone_name()
TZ = ZoneInfo(TZ_NAME)
RECURRENCES = ("none", "hourly", "daily", "weekdays", "weekly", "manual")
SHAPES = RECURRENCES + ("every 3h", "cron 0 9 * * 1-5")
CLOSEST = timedelta(minutes=15)
FARTHEST_DAYS = 366
CRON_YEARS = 8
WALL_FORMAT = "%Y-%m-%dT%H:%M"
EVENING = 18
HOME_UNTIL = 21

_RELATIVE = re.compile(r"^\+\s*((?:\d+\s*[mhd]\s*)+)$")
_RELATIVE_PART = re.compile(r"(\d+)\s*([mhd])")
_CLOCK = re.compile(r"^(\d{1,2}):(\d{2})$")
_UNIT = {"m": 60, "h": 3600, "d": 86400}
_EVERY = re.compile(r"^every (\d{1,5})? ?(m|min|minutes?|h|hours?|d|days?)$")
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = (
    "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December",
)


def to_utc(wall):
    """UTC instant of a naive wall time in the owner's zone, with the DST rules above.

    A wall time from to_wall keeps its fold, so the second 02:30 of the autumn
    overlap stays the second one. Wall times read back from the store have
    fold 0 and resolve to the first.
    """
    return wall.replace(tzinfo=TZ).astimezone(timezone.utc)


def to_wall(instant):
    """Naive wall time in the owner's zone of an aware instant."""
    return instant.astimezone(TZ).replace(tzinfo=None)


def epoch(wall):
    return to_utc(wall).timestamp()


def format_wall(wall):
    return wall.strftime(WALL_FORMAT)


def parse_wall(text):
    return datetime.strptime(text, WALL_FORMAT)


def held_until(wall):
    """When an occurrence that is only for when Marcus is home is given up: 21:00 on the day it came due, or
    the end of that day for one due at 21:00 or later."""
    day = datetime(wall.year, wall.month, wall.day)
    return to_utc(day + (timedelta(hours=HOME_UNTIL) if wall.hour < HOME_UNTIL else timedelta(days=1)))


def normalize_recurrence(value):
    """The recurrence as it is stored. Raises ValueError with what is wrong."""
    value = " ".join(str(value or "none").strip().lower().split())
    aliases = {"": "none", "once": "none", "never": "none", "hour": "hourly", "day": "daily", "week": "weekly", "weekday": "weekdays"}
    value = aliases.get(value, value)
    if value in RECURRENCES:
        return value
    if value.startswith("cron "):
        cron = Cron(value[5:])
        cron.check()
        return f"cron {cron.text}"
    found = _EVERY.match(value)
    if not found:
        raise ValueError(f"recurrence must be one of {', '.join(SHAPES)}, not {value!r}")
    count, unit = int(found.group(1) or 1), found.group(2)[0]
    step = timedelta(seconds=count * _UNIT[unit])
    if step < CLOSEST:
        raise ValueError(f"it can run at most every {CLOSEST.seconds // 60} minutes")
    if step > timedelta(days=FARTHEST_DAYS):
        raise ValueError(f"it can be at most {FARTHEST_DAYS} days apart")
    return f"every {count}{unit}"


def interval(recurrence):
    """The step of an hourly or "every" recurrence, else None."""
    if recurrence == "hourly":
        return timedelta(hours=1)
    found = _EVERY.match(recurrence)
    return timedelta(seconds=int(found.group(1) or 1) * _UNIT[found.group(2)[0]]) if found else None


_NAMES = (
    {}, {}, {},
    {name: n for n, name in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)},
    {name: n for n, name in enumerate(("sun", "mon", "tue", "wed", "thu", "fri", "sat"))},
)
_BOUNDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


class Cron:
    """Five fields: minute, hour, day of the month, month, day of the week. As cron itself does, a day matches
    either day field when both are given."""

    def __init__(self, text):
        self.text = " ".join(str(text or "").lower().split())
        parts = self.text.split(" ")
        if len(parts) != 5:
            raise ValueError("a cron line has five fields: minute, hour, day of the month, month and day of the week")
        fields = [self._field(part, *_BOUNDS[i], _NAMES[i]) for i, part in enumerate(parts)]
        self.minutes, self.hours = sorted(fields[0]), sorted(fields[1])
        self.days, self.months = fields[2], fields[3]
        self.weekdays = {day % 7 for day in fields[4]}
        self.either = not parts[2].startswith("*") and not parts[4].startswith("*")

    @staticmethod
    def _field(part, low, high, names):
        def number(word):
            value = names.get(word, word)
            if not str(value).isdigit() or not low <= int(value) <= high:
                raise ValueError(f"{word!r} does not fit in that place of a cron line")
            return int(value)

        found = set()
        for piece in part.split(","):
            span, slash, step = piece.partition("/")
            if slash and (not step.isdigit() or int(step) < 1):
                raise ValueError(f"{piece!r} does not fit in that place of a cron line")
            if span == "*":
                first, last = low, high
            elif "-" in span:
                first, last = (number(word) for word in span.split("-", 1))
            else:
                first = number(span)
                last = high if slash else first
            if last < first:
                raise ValueError(f"{piece!r} runs backwards in a cron line")
            found.update(range(first, last + 1, int(step) if slash else 1))
        return found

    def on(self, day):
        in_month, in_week = day.day in self.days, (day.weekday() + 1) % 7 in self.weekdays
        return day.month in self.months and (in_month or in_week if self.either else in_month and in_week)

    def after(self, instant):
        """The first wall time strictly after the aware instant, or None when no day ever matches."""
        start = to_wall(instant).date()
        for ahead in range(CRON_YEARS * 366):
            day = start + timedelta(days=ahead)
            if not self.on(day):
                continue
            for hour in self.hours:
                for minute in self.minutes:
                    wall = datetime(day.year, day.month, day.day, hour, minute)
                    if to_utc(wall) > instant:
                        return wall
        return None

    def check(self):
        """Refuses a line that never comes, or that comes closer together than CLOSEST."""
        walls = [hour * 60 + minute for hour in self.hours for minute in self.minutes]
        least = CLOSEST.seconds // 60
        day_after = any(self.on(date(2024, 1, 1) + timedelta(days=n)) and self.on(date(2024, 1, 2) + timedelta(days=n))
                        for n in range(CRON_YEARS * 366))
        gaps = [later - earlier for earlier, later in zip(walls, walls[1:])] + ([walls[0] + 24 * 60 - walls[-1]] if day_after else [])
        if gaps and min(gaps) < least:
            raise ValueError(f"it can run at most every {least} minutes")
        if self.after(datetime(2024, 1, 1, tzinfo=timezone.utc)) is None:
            raise ValueError("no day ever matches that cron line")


def parse_due(text, now):
    """Turn a due string into a naive wall time in the owner's zone, minute precision.

    Accepted: ISO 8601 date and time ("2026-11-08T13:00", "2026-11-08 13:00",
    with seconds or an offset such as "+01:00" or "Z"), a bare clock time
    ("13:00", the next time it comes round) and a relative time ("+20m",
    "+1h30m", "+2d"). A time without an offset is in the owner's zone.
    now is an aware datetime.
    """
    text = str(text or "").strip()
    if not text:
        raise ValueError("no due time given")
    relative = _RELATIVE.match(text.lower())
    if relative:
        seconds = sum(int(n) * _UNIT[u] for n, u in _RELATIVE_PART.findall(relative.group(1)))
        if seconds <= 0:
            raise ValueError("a relative time must be in the future")
        instant = now + timedelta(seconds=seconds)
        if instant.second or instant.microsecond:
            instant = instant.replace(second=0, microsecond=0) + timedelta(minutes=1)
        return to_wall(instant)
    clock = _CLOCK.match(text)
    if clock:
        hour, minute = int(clock.group(1)), int(clock.group(2))
        if hour > 23 or minute > 59:
            raise ValueError(f"impossible time of day: {text}")
        today = to_wall(now).date()
        wall = datetime(today.year, today.month, today.day, hour, minute)
        if to_utc(wall) <= now:
            wall += timedelta(days=1)
        return wall
    candidate = text.replace(" ", "T", 1) if len(text) > 10 and text[10] == " " else text
    if candidate.endswith(("Z", "z")):
        candidate = candidate[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        raise ValueError(
            f"cannot read a time from {text!r}; use ISO like 2026-11-08T13:00, a clock time like 13:00, or +20m"
        ) from None
    if len(candidate) <= 10:
        raise ValueError(f"{text!r} has a date but no time of day; add one, like {candidate}T09:00")
    if parsed.tzinfo is not None:
        parsed = to_wall(parsed)
    return _minute(parsed)


def _minute(wall):
    return wall.replace(second=0, microsecond=0)


def _valid_day(day, recurrence, anchor):
    if recurrence == "weekly":
        return day.weekday() == anchor.weekday()
    if recurrence == "weekdays":
        return day.weekday() < 5
    return True


def first_occurrence(wall, recurrence):
    """The first real occurrence of a new reminder. Weekdays skips a weekend start."""
    if recurrence == "weekdays":
        while wall.weekday() >= 5:
            wall += timedelta(days=1)
    return wall


def _stepped(anchor, step, after):
    """The next time of an interval. Up to an hour it counts real time; a longer one keeps its clock times."""
    if step <= timedelta(hours=1):
        start = to_utc(anchor)
        return to_wall(start + ((after - start) // step + 1) * step)
    count = max(0, (to_wall(after).replace(fold=0) - anchor) // step)
    while True:
        wall = anchor + count * step
        if to_utc(wall) > after:
            return wall
        count += 1


def next_after(anchor, recurrence, after):
    """First occurrence of the series strictly after the aware instant after.

    anchor is the naive wall time of the first occurrence. Returns a naive wall
    time, or None when a one-off reminder has no occurrence left, and always for
    one that only runs by hand.
    """
    if recurrence == "manual":
        return None
    if recurrence.startswith("cron "):
        return Cron(recurrence[5:]).after(max(after, to_utc(anchor) - timedelta(minutes=1)))
    if to_utc(anchor) > after:
        return anchor
    if recurrence == "none":
        return None
    step = interval(recurrence)
    if step:
        return _stepped(anchor, step, after)
    day = max(anchor.date(), to_wall(after).date() - timedelta(days=8))
    while True:
        if _valid_day(day, recurrence, anchor):
            wall = datetime.combine(day, anchor.time())
            if wall >= anchor and to_utc(wall) > after:
                return wall
        day += timedelta(days=1)


def occurrences_between(anchor, recurrence, start, end, limit=10000):
    """Occurrences in the instants (start, end]: (how many, wall time of the last or None). Past the limit it skips
    to the last days, so the last one is always right and only the count falls short."""
    count = 0
    cursor = start
    last = None
    while True:
        if count == limit:
            cursor = max(cursor, end - timedelta(days=8))
        wall = next_after(anchor, recurrence, cursor)
        if wall is None or to_utc(wall) > end:
            break
        count += 1
        last = wall
        cursor = to_utc(wall)
    return count, last


def moved(anchor, text, recurrence, now):
    """The new first time when he gives an existing one another time. A bare clock time ("08:00") on a
    repeating one keeps its day, so a weekly one stays on its weekday."""
    clock = _CLOCK.match(str(text or "").strip())
    if not clock or recurrence == "none":
        return parse_due(text, now)
    if recurrence.startswith("cron ") or recurrence == "manual":
        raise ValueError("it has no clock time of its own to move; change how it repeats instead")
    hour, minute = int(clock.group(1)), int(clock.group(2))
    if hour > 23 or minute > 59:
        raise ValueError(f"impossible time of day: {text}")
    return anchor.replace(hour=hour, minute=minute, fold=0)


def effective(wall):
    """The wall time a reminder really fires at: 02:30 in the spring gap is 03:30."""
    return to_wall(to_utc(wall))


def describe(wall, now=None, with_year=None):
    """Human words for when a wall time fires: "Sunday 8 November at 13:00"."""
    wall = effective(wall)
    if with_year is None:
        current = to_wall(now).year if now is not None else date.today().year
        with_year = wall.year != current
    day = f"{_WEEKDAYS[wall.weekday()]} {wall.day} {_MONTHS[wall.month - 1]}"
    if with_year:
        day += f" {wall.year}"
    return f"{day} at {wall.strftime('%H:%M')}"


def coming(wall, now):
    """Plain words for the day a reminder comes next: "tomorrow", "tonight", "on Thursday", "next Monday".

    The one helper for every line Marcus hears or reads about it. Days are counted on the owner's calendar,
    so 23:59 and 00:01 are a day apart and a clock change never moves one. It never says the clock time;
    describe() is for where the exact date and time are needed. None once the time has been reached. now is an
    aware datetime.
    """
    if to_utc(wall) <= now:
        return None
    wall = effective(wall)
    days = (wall.date() - to_wall(now).date()).days
    if days == 0:
        return "tonight" if wall.hour >= EVENING else "later today"
    if days == 1:
        return "tomorrow"
    if days < 7:
        return f"on {_WEEKDAYS[wall.weekday()]}"
    if days == 7:
        return f"next {_WEEKDAYS[wall.weekday()]}"
    year = f" {wall.year}" if days >= 365 else ""
    return f"on {wall.day} {_MONTHS[wall.month - 1]}{year}"


def earlier(wall, now):
    """Plain words for a time that has passed: "at 17:08", "yesterday at 17:08", "on Thursday at 17:08"."""
    wall = effective(wall)
    days = (to_wall(now).date() - wall.date()).days
    clock = f"at {wall.strftime('%H:%M')}"
    if days <= 0:
        return clock
    if days == 1:
        return f"yesterday {clock}"
    return f"on {_WEEKDAYS[wall.weekday()] if days < 7 else f'{wall.day} {_MONTHS[wall.month - 1]}'} {clock}"


def describe_recurrence(recurrence, anchor):
    if recurrence == "daily":
        return f"every day at {anchor.strftime('%H:%M')}"
    if recurrence == "weekly":
        return f"every {_WEEKDAYS[anchor.weekday()]} at {anchor.strftime('%H:%M')}"
    if recurrence == "weekdays":
        return f"every weekday at {anchor.strftime('%H:%M')}"
    if recurrence == "manual":
        return "only when you run it"
    if recurrence.startswith("cron "):
        return f"on {recurrence}"
    step = interval(recurrence)
    if step:
        count, unit = (1, "h") if recurrence == "hourly" else (int(recurrence[6:-1]), recurrence[-1])
        name = {"m": "minute", "h": "hour", "d": "day"}[unit]
        words = f"every {name}" if count == 1 else f"every {count} {name}s"
        return f"{words} at {anchor.strftime('%H:%M')}" if unit == "d" else f"{words}, from {anchor.strftime('%H:%M')}"
    return "once"

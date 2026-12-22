"""How often a new event comes back, as each service writes it."""

import datetime as dt

from .repeats import WEEKDAYS

EVERY = {"day": "FREQ=DAILY", "weekday": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "week": "FREQ=WEEKLY", "two weeks": "FREQ=WEEKLY;INTERVAL=2", "month": "FREQ=MONTHLY", "year": "FREQ=YEARLY"}
NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _first(start):
    return start.date() if isinstance(start, dt.datetime) else start


def rule_of(what):
    """The RRULE of a new event, or nothing. It ends with the last day he named, on his clock."""
    if not what.get("repeats"):
        return ""
    rule, until = EVERY[what["repeats"]], what.get("until")
    if until is None:
        return rule
    if not isinstance(what["start"], dt.datetime):
        return f"{rule};UNTIL={until:%Y%m%d}"
    return f"{rule};UNTIL={dt.datetime.combine(until, dt.time(23, 59, 59), what['start'].tzinfo).astimezone(dt.timezone.utc):%Y%m%dT%H%M%SZ}"


def pattern_of(what):
    """The same as Graph has it."""
    if not what.get("repeats"):
        return None
    every, first = what["repeats"], _first(what["start"])
    if every == "day":
        pattern = {"type": "daily", "interval": 1}
    elif every in ("week", "two weeks", "weekday"):
        pattern = {"type": "weekly", "interval": 2 if every == "two weeks" else 1, "daysOfWeek": list(NAMES[:5]) if every == "weekday" else [NAMES[first.weekday()]], "firstDayOfWeek": "monday"}
    elif every == "month":
        pattern = {"type": "absoluteMonthly", "interval": 1, "dayOfMonth": first.day}
    else:
        pattern = {"type": "absoluteYearly", "interval": 1, "dayOfMonth": first.day, "month": first.month}
    until = what.get("until")
    return {"pattern": pattern, "range": {"type": "endDate" if until else "noEnd", "startDate": first.isoformat(), **({"endDate": until.isoformat()} if until else {}), "recurrenceTimeZone": what["zone"]}}

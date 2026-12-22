"""The days a repeating event falls on, by its RRULE (RFC 5545).

Rules by the day, week, month and year are read, with BYDAY, BYMONTHDAY, BYMONTH and BYSETPOS. `days` gives None for any
other rule, so whoever asks can say that not everything is there.
"""

import calendar
import datetime as dt

WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
READ = {"FREQ", "INTERVAL", "UNTIL", "COUNT", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST"}
STEPS_MOST = 20000


def parted(rule):
    return dict(part.split("=", 1) for part in str(rule or "").upper().split(";") if "=" in part)


def _numbers(text):
    return [int(each) for each in text.split(",")] if text else []


def _named(text):
    """BYDAY as (which one of the period, 0 for each, weekday)."""
    return [(int(each[:-2] or 0), WEEKDAYS.index(each[-2:])) for each in text.split(",")] if text else []


def _of_period(first, last, named):
    """The weekdays named, inside one month or year."""
    out = set()
    for which, weekday in named:
        found = [first + dt.timedelta(days=ahead) for ahead in range((weekday - first.weekday()) % 7, (last - first).days + 1, 7)]
        if not which:
            out.update(found)
        elif abs(which) <= len(found):
            out.add(found[which - 1 if which > 0 else which])
    return out


def _of_month(year, month, first, by_day, by_monthday):
    length = calendar.monthrange(year, month)[1]
    out = {dt.date(year, month, day if day > 0 else length + day + 1) for day in by_monthday if day and abs(day) <= length}
    if by_day:
        named = _of_period(dt.date(year, month, 1), dt.date(year, month, length), by_day)
        return out & named if by_monthday else named
    if not by_monthday and first.day <= length:
        out.add(first.replace(year=year, month=month))
    return out


def _periods(first, rule, every, by_day, by_monthday, by_month):
    """The days of each period of the rule, one set after the other."""
    freq = rule["FREQ"]
    for step in range(STEPS_MOST):
        try:
            if freq == "DAILY":
                day = first + dt.timedelta(days=step * every)
                yield day, {day} if not by_day or day.weekday() in {weekday for _, weekday in by_day} else set()
            elif freq == "WEEKLY":
                back = (first.weekday() - WEEKDAYS.index(rule.get("WKST", "MO"))) % 7
                week = first - dt.timedelta(days=back) + dt.timedelta(weeks=step * every)
                weekdays = {weekday for _, weekday in by_day} or {first.weekday()}
                yield week, {day for day in (week + dt.timedelta(days=ahead) for ahead in range(7)) if day.weekday() in weekdays}
            elif freq == "MONTHLY":
                year, month = divmod(first.year * 12 + first.month - 1 + step * every, 12)
                yield dt.date(year, month + 1, 1), _of_month(year, month + 1, first, by_day, by_monthday)
            else:
                year = first.year + step * every
                if by_day and not by_month and not by_monthday:
                    yield dt.date(year, 1, 1), _of_period(dt.date(year, 1, 1), dt.date(year, 12, 31), by_day)
                else:
                    months = by_month or (range(1, 13) if by_monthday else [first.month])
                    yield dt.date(year, 1, 1), set().union(*(_of_month(year, month, first, by_day, by_monthday) for month in months))
        except (OverflowError, ValueError):
            return


def days(rule, first, last_day, over=None, room=None):
    """The days from `first` to last_day the rule names, or None for a rule that is not read. over(day) says whether a day
    lies past the UNTIL of the rule. room.step() says whether there is still time for one more period."""
    rule = parted(rule)
    if rule.get("FREQ") not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY") or set(rule) - READ or rule.get("WKST", "MO") not in WEEKDAYS:
        return None
    try:
        every, count = max(1, int(rule.get("INTERVAL") or 1)), int(rule["COUNT"]) if rule.get("COUNT") else None
        by_day, by_monthday, by_month, places = _named(rule.get("BYDAY")), _numbers(rule.get("BYMONTHDAY")), _numbers(rule.get("BYMONTH")), _numbers(rule.get("BYSETPOS"))
    except ValueError:
        return None
    if any(not 1 <= month <= 12 for month in by_month) or rule["FREQ"] == "WEEKLY" and by_monthday:
        return None
    out, made = [], 0
    for start, found in _periods(first, rule, every, by_day, by_monthday, by_month):
        if start > last_day:
            return out
        if room is not None and not room.step():
            return None
        found = sorted(day for day in found if (not by_month or day.month in by_month) and (rule["FREQ"] != "DAILY" or not by_monthday or day.day in by_monthday
                       or day.day - calendar.monthrange(day.year, day.month)[1] - 1 in by_monthday))
        if places:
            found = sorted({found[place - 1 if place > 0 else place] for place in places if place and abs(place) <= len(found)})
        for day in found:
            if day < first:
                continue
            if day > last_day or (over is not None and over(day)) or (count is not None and made >= count):
                return out
            made += 1
            out.append(day)
    return None

"""The days of the food log, eaten beside burned: a row for each, and the last finished ones that his targets (goals) and his
pace (deficit) rest on."""

import datetime as dt

from ... import clock, parts
from . import store
from .entries import KEYS, MEAL, day_sums, shape

WINDOW = 28
BURN_LATE_S = 2 * 3600
DAY_KCAL_MIN = 800


def day_row(day, rows, now):
    """One day of the history. state is none with nothing logged, running for today, part when the log plainly
    misses something (an entry without calories, only snacks and drinks, or under DAY_KCAL_MIN in all), else
    whole. have counts the entries that carry each nutrient. balance is eaten minus burned, only where both
    sides are whole, or both are still running and the burn is read up to about now."""
    health = parts.other("health", "health")
    sums = day_sums(rows)
    if day == clock.day_of(now):
        state = "running"
    elif not rows:
        state = "none"
    else:
        state = "part" if sums["without_kcal"] or not sums["kinds"][MEAL] or sums["kcal"] < DAY_KCAL_MIN else "whole"
    burned = health and health.burn_on(day, now)
    kcal = sums["kcal"] if any(m["kcal"] is not None for m in rows) else None
    even = burned and kcal is not None and state in ("whole", "running") and burned["state"] == state
    even = even and (state == "whole" or now - burned["until"] <= BURN_LATE_S)
    return {
        "day": day.isoformat(), "state": state, "kcal": kcal, "entries": len(rows), "kinds": sums["kinds"],
        "without_kcal": sums["without_kcal"], "nutrients": sums["nutrients"],
        "have": {key: count for key in KEYS if (count := sum(1 for m in rows if key in (m["nutrients"] or {})))},
        "burned": burned, "balance": kcal - burned["kcal"] if even else None,
    }


def day_rows(asked, now):
    """day_row() for each of the dates asked, which follow one another."""
    by_day = {}
    if asked:
        for row in store.meals(since=clock.start_of(asked[0]), until=min(now, clock.start_of(asked[-1] + dt.timedelta(days=1)))):
            by_day.setdefault(clock.day_of(row["ts"]), []).append(shape(row))
    return [day_row(day, by_day.get(day, []), now) for day in asked]


def recent_days(now):
    """day_row() for the last WINDOW finished days, what targets and pace rest on."""
    today = clock.day_of(now)
    return day_rows([today - dt.timedelta(days=i) for i in range(WINDOW, 0, -1)], now)

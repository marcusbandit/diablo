"""Claude's daily limit, worked out from its weekly window.

Claude reports no daily window, so each day gets an equal share of the week and turns over at 05:00
Copenhagen time. What a day leaves unused is there the next day, and what it overruns is taken from
the days after. The rule and its rounding are those of banditshell's AI limits widget
(`dailyWindowFromWeekly` in its services/agent-limits.js), so both show the same number.
"""

import datetime
import math
from zoneinfo import ZoneInfo

COPENHAGEN = ZoneInfo("Europe/Copenhagen")
TURNS_AT = 5
DAY_S = 86400
WEEK_MINUTES = 7 * 24 * 60


def whole(value):
    """Halves go up, as JavaScript's Math.round does it."""
    return math.floor(value + 0.5)


def next_reset(now):
    """The next 05:00 after `now`, as unix time."""
    day = datetime.datetime.fromtimestamp(now, COPENHAGEN).date()
    for date in (day, day + datetime.timedelta(days=1)):
        reset = datetime.datetime.combine(date, datetime.time(TURNS_AT), COPENHAGEN).timestamp()
        if reset > now:
            break
    return reset


def from_weekly(used, resets, now, minutes=WEEK_MINUTES):
    """{"used", "overuse", "resets_at"} of today, from the percent of the week that is used and when the
    week starts over, or None when either is missing. `overuse` counts days: 1.0 is one whole day's
    share over."""
    if used is None or not resets:
        return None
    used, resets = max(0.0, min(100.0, float(used))), float(resets)
    days = max(1, whole(minutes / 1440))
    reset = next_reset(now)
    ahead = max(0, min(days - 1, whole((resets - reset) / DAY_S)))
    share = 100 / days
    left = (days - ahead) * share - used
    return {
        "used": whole((1 - max(0.0, min(1.0, left / share))) * 1000) / 10,
        "overuse": whole(-left / share * 10000) / 10000 if left < 0 else 0.0,
        "resets_at": reset,
    }

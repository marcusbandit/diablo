"""Health: what he burned, walked and trained today, as his phone reads it from Health Connect.

The Diablo app on his phone reads Health Connect (where Google Fit, Fitbit and a Pixel Watch write)
and posts the day's totals to POST /v1/activity when it opens and every half hour in the
background. The day starts at 04:00 on the phone, the same as the meal log here, so burned and
eaten line up. Only the latest report per day is kept, for 60 days.

Every other Health Connect record (sleep, heart rate, weight, nutrition and the rest) arrives at
POST /v1/health/records and is read by health_query; that side lives in healthdata.py.
"""

import datetime as dt
import re
import time
from zoneinfo import ZoneInfo

from .. import owner
from . import deficit, healthdata, meals
from ..parts.health import store

ID = "health"
TITLE = "Health"
CACHES = ()

MAX_KCAL = 20000
MAX_STEPS = 200000
MAX_MIN = 24 * 60
MAX_SESSIONS = 20
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
BURN_GAP_S = 3600
READS = ("total", "active", "steps", "exercise")

NO_REPORT = (
    "No health report from his phone yet. The Diablo app on his phone reads Health Connect once he "
    "allows it: Settings in the app, Health data."
)

S = {
    "burned": "Burned",
    "active": "Active",
    "steps": "Steps",
    "none": "no report",
}

TOOLS = owner.fill_all([
    {
        "name": "health_status",
        "description": (
            "{owner}'s activity today from his phone's Health Connect (Google Fit, Fitbit, Pixel Watch): calories "
            "burned in total (resting plus active) and active, steps, exercise sessions, how fresh the report is, "
            "and what he ate today with eaten minus burned so far, which is never the day's result: he eats in the "
            "evening. Then his average deficit or surplus over the finished days and the estimated kilos a week, the "
            "numbers the app's Meals room shows, with how long his goal takes when he set one. The day starts at 04:00. "
            "Use it when he asks how much he burned, walked, moved or trained, whether he is in a deficit, or how losing "
            "weight is going; answer that from the finished days. It needs no weight, so never ask him for one. Also gives "
            "last night's sleep in one line and names the other health data health_query can read."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "health_query",
        "description": (
            "{owner}'s full Health Connect history from his phone, any kind over any range: sleep (nights, stages, "
            "bed and wake times), heart rate, resting heart rate, HRV, blood oxygen, breathing rate, temperature, "
            "weight, body fat and other body measurements, blood pressure, blood glucose, VO2 max, steps, distance, "
            "floors, calories, water, exercise sessions with distance and route, meditation, nutrition, and cycle "
            "tracking. Answers with per-day totals or averages, min, max, latest value and how fresh the data is. "
            "Use it for anything health_status does not cover: \"how did I sleep this week\", \"what is my weight "
            "trend\", \"my heart rate today\". type list (or no type) says which kinds have data."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "description": "the kind, like sleep, heart rate, weight, steps, water, blood pressure, nutrition, exercise, cycle; list for what has data"},
                "days": {"type": "integer", "description": "calendar days ending today, each from 04:00 on his phone; default 1 (today), at most 400"},
                "since": {"type": "string", "description": "first day, YYYY-MM-DD"},
                "until": {"type": "string", "description": "last day, YYYY-MM-DD"},
                "detail": {"type": "boolean", "description": "more sessions, every reading and every nutrient"},
            },
        },
    },
])


class ReportError(ValueError):
    pass


def _num(value, high, name):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ReportError(f"{name} must be a number")
    if number != number or not 0 <= number <= high:
        raise ReportError(f"{name} out of range")
    return int(round(number))


def _stamp(value, name, required=True):
    if value is None and not required:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ReportError(f"{name} must be a time in seconds")
    if number > 1e12:
        number /= 1000.0
    if not 1e9 <= number <= 1e11:
        raise ReportError(f"{name} out of range")
    return number


def _text(value, limit):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit].strip() or None


def clean(report):
    """The report as the hub keeps it, every number checked; raises ReportError on nonsense."""
    if not isinstance(report, dict):
        raise ReportError("the report must be an object")
    day = str(report.get("day") or "")
    if not DAY_RE.match(day):
        raise ReportError("day must be YYYY-MM-DD")
    since = _stamp(report.get("since"), "since")
    until = _stamp(report.get("until"), "until")
    day_end = _stamp(report.get("day_end"), "day_end", required=False) or since + 86400
    if not since <= until <= day_end + 3600:
        raise ReportError("until must fall inside the day")
    listed = report.get("exercise")
    granted = report.get("granted")
    listed = [] if listed is None else listed
    granted = [] if granted is None else granted
    if not isinstance(listed, list) or not isinstance(granted, list):
        raise ReportError("exercise and granted must be lists")
    sessions = []
    for item in listed[:MAX_SESSIONS]:
        if not isinstance(item, dict):
            continue
        start = _stamp(item.get("start"), "exercise start")
        end = _stamp(item.get("end"), "exercise end")
        minutes = _num(item.get("minutes"), MAX_MIN, "exercise minutes")
        sessions.append({
            "type": _text(item.get("type"), 40) or "exercise",
            "title": _text(item.get("title"), 60),
            "start": start,
            "end": max(start, end),
            "minutes": minutes if minutes is not None else int(round(max(0, end - start) / 60)),
        })
    granted = [g for g in granted if isinstance(g, str) and g in READS]
    kinds = report.get("kinds")
    if kinds is not None and not isinstance(kinds, list):
        raise ReportError("kinds must be a list")
    kept = {
        "day": day,
        "since": since,
        "until": until,
        "day_end": day_end,
        "tz": _text(report.get("tz"), 64),
        "granted": granted,
        "total_kcal": _num(report.get("total_kcal"), MAX_KCAL, "total_kcal"),
        "active_kcal": _num(report.get("active_kcal"), MAX_KCAL, "active_kcal"),
        "steps": _num(report.get("steps"), MAX_STEPS, "steps"),
        "exercise_min": _num(report.get("exercise_min"), MAX_MIN, "exercise_min"),
        "exercise": sessions,
    }
    if kinds is not None:
        kept["kinds"] = sorted({k for k in kinds if isinstance(k, str) and k in healthdata.KINDS})
    return kept


def record(report, device=None, now=None):
    now = time.time() if now is None else now
    kept = clean(report)
    if device:
        kept["device"] = _text(device, 60)
    store.put_activity(kept["day"], kept, received=now)
    if "kinds" in kept:
        healthdata.remember_kinds(kept["kinds"], now)
    return kept


def latest():
    row = store.activity()
    if row is None:
        return None
    return dict(row["report"], received=row["received"])


def current(now=None):
    """Today's report while its day lasts, else None, with what he burned from the best source (burn)."""
    now = time.time() if now is None else now
    report = latest()
    if report is None or now >= report.get("day_end", report["since"] + 86400):
        return None
    return with_burn(report, now)


def burn(since, end, report=None, now=None):
    """What he burned in total, resting and active, between since and end: {kcal, until, state}, or None when
    nothing says. The phone's records are read per app, and the app that covers the most of the day is
    believed, the larger one when two cover it alike; the day's report stands in when it covers more than
    an hour beyond them. state is running until the day is over, then whole when at most an hour of
    it is missing, else part. Active calories alone are never used: they would leave resting out."""
    now = time.time() if now is None else now
    length = end - since
    found = []
    for row in store.health_totals("total_calories", "kcal", since, min(end, now)):
        kcal, seconds = row["total"] or 0, row["seconds"] or 0
        if kcal > 0 and seconds > 0:
            found.append((seconds, kcal, row["until"]))
    if report is not None and report.get("total_kcal"):
        covered = min(report["until"], end) - since
        if covered > max((f[0] for f in found), default=0) + BURN_GAP_S:
            found = [(covered, report["total_kcal"], min(report["until"], end))]
    if not found:
        return None
    most = max(f[0] for f in found)
    covered, kcal, until = max((f for f in found if f[0] >= most - BURN_GAP_S), key=lambda f: f[1])
    state = "running" if now < end else "whole" if covered >= length - BURN_GAP_S else "part"
    return {"kcal": int(round(kcal)), "until": until, "state": state}


def with_burn(report, now=None):
    found = burn(report["since"], report.get("day_end", report["since"] + 86400), report, now)
    return dict(report, total_kcal=found["kcal"], until=found["until"]) if found else report


def burn_on(day, now=None):
    """burn() for one meal day, a date."""
    row = store.activity(day.isoformat())
    return burn(meals.start_of(day), meals.start_of(day + dt.timedelta(days=1)), (row or {}).get("report"), now)


def clock(ts, tz=None):
    """A time of day in the phone's own zone when it said which, else the hub's."""
    try:
        zone = ZoneInfo(tz) if tz else None
    except (KeyError, ValueError):
        zone = None
    if zone is None:
        return time.strftime("%H:%M", time.localtime(ts))
    return dt.datetime.fromtimestamp(ts, zone).strftime("%H:%M")


def burned_line(report):
    parts = []
    granted = report.get("granted") or READS
    if report.get("total_kcal") is not None:
        parts.append(f"burned {report['total_kcal']} kcal in total (resting plus active)")
    elif "total" in granted:
        parts.append("no total calories recorded")
    if report.get("active_kcal") is not None:
        parts.append(f"{report['active_kcal']} kcal active")
    elif "active" in granted:
        parts.append("no active calories recorded")
    if report.get("steps") is not None:
        parts.append(f"{report['steps']} steps")
    elif "steps" in granted:
        parts.append("no steps recorded")
    missing = [name for name in READS if name not in granted]
    line = ", ".join(parts) if parts else "nothing recorded"
    if missing:
        line += f" ({', '.join(missing)} not shared)"
    return line


def exercise_line(report):
    sessions = report.get("exercise") or []
    if not sessions:
        if "exercise" in (report.get("granted") or READS):
            return "No exercise sessions."
        return None
    total = report.get("exercise_min")
    head = f"Exercise {total} min: " if total is not None else "Exercise: "
    rows = []
    for s in sessions:
        name = s["type"] + (f" \"{s['title']}\"" if s.get("title") else "")
        tz = report.get("tz")
        rows.append(f"{name} {clock(s['start'], tz)} to {clock(s['end'], tz)} ({s['minutes']} min)")
    return head + "; ".join(rows) + "."


def eaten(report=None, now=None):
    """What he ate in the report's own day, from 04:00 on the phone, so burned and eaten cover the same
    hours wherever he is; without a report, the hub's day."""
    rows = eaten_rows(report, now)
    return sum(m["kcal"] or 0 for m in rows), len(rows)


def eaten_rows(report=None, now=None):
    now = time.time() if now is None else now
    if report is None:
        return meals.today_meals(now)
    until = min(now, report.get("day_end", report["since"] + 86400))
    return [meals.shape(r) for r in meals.store.meals(since=report["since"], until=until)]


def net(report, rows, now):
    """Eaten minus burned so far today, or None while nothing is logged or the burn is read too long ago to
    stand against the food, as in the app."""
    if report.get("total_kcal") is None or now - report["until"] > meals.BURN_LATE_S:
        return None
    known = [m["kcal"] for m in rows if m["kcal"] is not None]
    return sum(known) - report["total_kcal"] if known else None


def net_line(report, now=None):
    now = time.time() if now is None else now
    rows = eaten_rows(report, now)
    if not rows:
        return "Nothing he ate is logged yet today, so there is no deficit to give for today."
    line = f"Eaten today: {sum(m['kcal'] or 0 for m in rows)} kcal over {meals.counted(rows)}."
    so_far = net(report, rows, now)
    if so_far is not None:
        often = meals.usual(now)
        when = f" and he usually eats around {meals.usual_clock(often)}" if often is not None else ""
        line += f" Eaten minus burned so far: {so_far:+d} kcal. Not the day's result: the day runs to 04:00{when}."
    return line


def status_text(now=None):
    now = time.time() if now is None else now
    report = latest()
    sleep = healthdata.sleep_line(now, healthdata.phone_zone())
    more = healthdata.available_line()
    if report is None:
        if sleep is None and more is None:
            return NO_REPORT
        lines = ["No activity report from his phone yet today."]
    elif now >= report.get("day_end", report["since"] + 86400):
        age = meals.since_text(now - report["received"])
        lines = [f"No report from his phone yet today; the last one, {age} old, was for {report['day']}: "
                 f"{burned_line(with_burn(report, now))}."]
    else:
        report = with_burn(report, now)
        age = meals.since_text(now - report["received"])
        read_at = clock(report["until"], report.get("tz"))
        lines = [f"Today since 04:00, read on his phone at {read_at} ({age} ago): {burned_line(report)}."]
        exercise = exercise_line(report)
        if exercise:
            lines.append(exercise)
        lines.append(net_line(report, now))
    lines.extend(deficit.status_lines(now))
    lines.extend(line for line in (sleep, more) if line)
    return "\n".join(lines)


def meals_line(now=None):
    """One line for meal_status about what he burned, when today's report is in."""
    report = current(now)
    if report is None or report.get("total_kcal") is None:
        return None
    now = time.time() if now is None else now
    line = f"Burned today: {report['total_kcal']} kcal in total"
    if report.get("active_kcal") is not None:
        line += f", {report['active_kcal']} active"
    line += f" (his phone, {meals.since_text(now - report['received'])} ago)."
    so_far = net(report, eaten_rows(report, now), now)
    return line if so_far is None else line + f" Eaten minus burned so far: {so_far:+d} kcal."


def call(name, arguments):
    if name == "health_status":
        return status_text()
    if name == "health_query":
        return healthdata.query(arguments)
    raise LookupError(name)


def act(action, args):
    if action == "status":
        return status_text()
    raise ValueError(f"health has no action {action}")


def panel(section):
    report = current()
    if report is None:
        return [{"kind": "stats", "title": TITLE, "items": [{"label": S["burned"], "value": S["none"], "icon": "flame"}]}]
    items = []
    if report.get("total_kcal") is not None:
        items.append({"label": S["burned"], "value": str(report["total_kcal"]), "unit": "kcal", "icon": "flame"})
    if report.get("active_kcal") is not None:
        items.append({"label": S["active"], "value": str(report["active_kcal"]), "unit": "kcal", "icon": "flame"})
    if report.get("steps") is not None:
        items.append({"label": S["steps"], "value": str(report["steps"]), "icon": "clock"})
    return [{"kind": "stats", "title": TITLE, "items": items}]

"""Health: what he burned, walked and trained today, as his phone reads it from Health Connect.

The Diablo app on his phone reads Health Connect (where Google Fit, Fitbit and a Pixel Watch write)
and posts the day's totals to POST /v1/activity when it opens and every half hour in the
background. The day starts at 04:00 on the phone, the same as the meal log here, so burned and
eaten line up. Only the latest report per day is kept, for 60 days.
"""

import re
import time

from .. import db
from . import meals

ID = "health"
TITLE = "Health"
WRITES = ()
CACHES = ()

MAX_KCAL = 20000
MAX_STEPS = 200000
MAX_MIN = 24 * 60
MAX_SESSIONS = 20
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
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

TOOLS = [
    {
        "name": "health_status",
        "description": (
            "Marcus's activity today from his phone's Health Connect (Google Fit, Fitbit, Pixel Watch): calories "
            "burned in total (resting plus active) and active, steps, exercise sessions, how fresh the report is, "
            "and what he ate today with eaten minus burned. The day starts at 04:00. Use it when he asks how much "
            "he burned, walked, moved or trained, or whether he is in a deficit."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
]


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
    sessions = []
    for item in (report.get("exercise") or [])[:MAX_SESSIONS]:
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
    granted = [g for g in (report.get("granted") or []) if g in READS]
    return {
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


def record(report, device=None, now=None):
    now = time.time() if now is None else now
    kept = clean(report)
    if device:
        kept["device"] = _text(device, 60)
    db.put_activity(kept["day"], kept, received=now)
    return kept


def latest():
    row = db.activity()
    if row is None:
        return None
    return dict(row["report"], received=row["received"])


def current(now=None):
    """Today's report while its day lasts, else None."""
    now = time.time() if now is None else now
    report = latest()
    if report is None or now >= report.get("day_end", report["since"] + 86400):
        return None
    return report


def clock(ts):
    return time.strftime("%H:%M", time.localtime(ts))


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
        rows.append(f"{name} {clock(s['start'])} to {clock(s['end'])} ({s['minutes']} min)")
    return head + "; ".join(rows) + "."


def eaten(now=None):
    now = time.time() if now is None else now
    return meals.today_total(now), len(meals.today_meals(now))


def net_line(report, now=None):
    kcal, count = eaten(now)
    line = f"Eaten today: {kcal} kcal over {count} meal{'s' * (count != 1)}."
    if report.get("total_kcal") is not None:
        net = kcal - report["total_kcal"]
        line += f" Eaten minus burned so far: {net:+d} kcal."
    return line


def status_text(now=None):
    now = time.time() if now is None else now
    report = latest()
    if report is None:
        return NO_REPORT
    age = meals.since_text(now - report["received"])
    read_at = clock(report["until"])
    if now >= report.get("day_end", report["since"] + 86400):
        return (f"No report from his phone yet today; the last one, {age} old, was for {report['day']}: "
                f"{burned_line(report)}.")
    lines = [f"Today since 04:00, read on his phone at {read_at} ({age} ago): {burned_line(report)}."]
    exercise = exercise_line(report)
    if exercise:
        lines.append(exercise)
    lines.append(net_line(report, now))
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
    net = meals.today_total(now) - report["total_kcal"]
    return line + f" (his phone, {meals.since_text(now - report['received'])} ago). Eaten minus burned: {net:+d} kcal."


def call(name, arguments):
    if name == "health_status":
        return status_text()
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

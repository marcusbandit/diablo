"""Every Health Connect record the phone shares, one row per record, and what health_query reads from them.

The phone posts records to POST /v1/health/records; the contract, every kind and its fields, is in
docs/health.md. A day runs from 04:00 on the phone, the same as the meal log and the activity report.
"""

import contextlib
import datetime as dt
import json
import logging
import math
import re
import time
from zoneinfo import ZoneInfo

from .. import clock, parts, settings
from ..parts.health import store

log = logging.getLogger(__name__)

MAX_RECORDS = 1000
MAX_DELETED = 1000
MAX_BYTES = 6 * 1024 * 1024
MAX_ID = 128
MAX_ORIGIN = 100
MAX_TEXT = 300
MAX_LIST = 6000
MAX_DEPTH = 4
MAX_KEY = 64
MAX_ROUTE = 600
MAX_OFFSET = 18 * 3600
KEEP_DAYS = 400
MAX_DAYS = 400
DAY_HOUR = 4
SESSIONS = 10
SESSIONS_DETAIL = 30
DAY_ROWS = 14
DAY_ROWS_DETAIL = 60
ENVELOPE = ("kind", "id", "start", "end", "off", "origin")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LB_PER_KG = 2.20462
MGDL_PER_MMOL = 18.016


class RecordsError(ValueError):
    pass


class QueryError(ValueError):
    pass


def _kind(style, name, field=None, unit=""):
    return {"style": style, "name": name, "field": field, "unit": unit}


KINDS = {
    "sleep": _kind("session", "sleep"),
    "exercise": _kind("session", "exercise"),
    "planned_exercise": _kind("session", "planned exercise"),
    "mindfulness": _kind("session", "mindfulness"),
    "steps": _kind("sum", "steps", "count", "steps"),
    "distance": _kind("sum", "distance", "m", "m"),
    "floors": _kind("sum", "floors climbed", "floors", "floors"),
    "elevation": _kind("sum", "elevation gained", "m", "m"),
    "active_calories": _kind("sum", "active calories", "kcal", "kcal"),
    "total_calories": _kind("sum", "total calories burned", "kcal", "kcal"),
    "wheelchair_pushes": _kind("sum", "wheelchair pushes", "count", "pushes"),
    "hydration": _kind("sum", "water", "l", "l"),
    "heart_rate": _kind("series", "heart rate", "bpm", "bpm"),
    "speed": _kind("series", "speed", "mps", "m/s"),
    "power": _kind("series", "power", "w", "W"),
    "steps_cadence": _kind("series", "step cadence", "spm", "steps a minute"),
    "cycling_cadence": _kind("series", "cycling cadence", "rpm", "rpm"),
    "skin_temperature": _kind("series", "skin temperature change", "delta_c", "°C"),
    "resting_heart_rate": _kind("point", "resting heart rate", "bpm", "bpm"),
    "hrv": _kind("point", "heart rate variability", "ms", "ms"),
    "spo2": _kind("point", "blood oxygen", "pct", "%"),
    "respiratory_rate": _kind("point", "breathing rate", "rpm", "breaths a minute"),
    "body_temperature": _kind("point", "body temperature", "c", "°C"),
    "basal_body_temperature": _kind("point", "basal body temperature", "c", "°C"),
    "weight": _kind("point", "weight", "kg", "kg"),
    "height": _kind("point", "height", "m", "m"),
    "body_fat": _kind("point", "body fat", "pct", "%"),
    "lean_mass": _kind("point", "lean mass", "kg", "kg"),
    "bone_mass": _kind("point", "bone mass", "kg", "kg"),
    "body_water": _kind("point", "body water", "kg", "kg"),
    "bmr": _kind("point", "basal metabolic rate", "kcal_day", "kcal a day"),
    "vo2_max": _kind("point", "VO2 max", "ml_kg_min", "ml/kg/min"),
    "blood_pressure": _kind("point", "blood pressure", None, "mmHg"),
    "blood_glucose": _kind("point", "blood glucose", "mmol_l", "mmol/l"),
    "nutrition": _kind("nutrition", "nutrition"),
    "menstruation_period": _kind("cycle", "period"),
    "menstruation_flow": _kind("cycle", "menstruation flow", "flow"),
    "intermenstrual_bleeding": _kind("cycle", "spotting between periods"),
    "cervical_mucus": _kind("cycle", "cervical mucus"),
    "ovulation_test": _kind("cycle", "ovulation test", "result"),
    "sexual_activity": _kind("cycle", "sexual activity"),
}
CYCLE = tuple(k for k, v in KINDS.items() if v["style"] == "cycle")
SERIES_FIELD = "samples"

ALIASES = {
    "heart": "heart_rate", "pulse": "heart_rate", "hr": "heart_rate", "bpm": "heart_rate",
    "resting heart rate": "resting_heart_rate", "resting pulse": "resting_heart_rate", "rhr": "resting_heart_rate",
    "resting hr": "resting_heart_rate",
    "heart rate variability": "hrv",
    "oxygen": "spo2", "blood oxygen": "spo2", "oxygen saturation": "spo2", "o2": "spo2", "sp02": "spo2",
    "breathing": "respiratory_rate", "breathing rate": "respiratory_rate", "respiration": "respiratory_rate",
    "temperature": "body_temperature", "temp": "body_temperature", "fever": "body_temperature",
    "basal temperature": "basal_body_temperature",
    "skin temperature": "skin_temperature",
    "weigh": "weight", "mass": "weight", "body weight": "weight",
    "fat": "body_fat", "body fat percentage": "body_fat",
    "lean body mass": "lean_mass", "muscle": "lean_mass",
    "water": "hydration", "drink": "hydration", "drinks": "hydration", "fluid": "hydration", "fluids": "hydration",
    "body water mass": "body_water",
    "bp": "blood_pressure", "pressure": "blood_pressure",
    "glucose": "blood_glucose", "blood sugar": "blood_glucose", "sugar": "blood_glucose",
    "basal metabolic rate": "bmr", "metabolism": "bmr",
    "vo2": "vo2_max", "vo2max": "vo2_max", "fitness": "vo2_max", "cardio fitness": "vo2_max",
    "step": "steps", "walking": "steps", "walk": "steps",
    "km": "distance", "kilometers": "distance", "kilometres": "distance",
    "stairs": "floors", "floors climbed": "floors",
    "climb": "elevation", "elevation gained": "elevation", "altitude": "elevation",
    "calories": "total_calories", "burned": "total_calories", "calories burned": "total_calories",
    "total calories burned": "total_calories", "energy": "total_calories",
    "active": "active_calories", "active energy": "active_calories",
    "pushes": "wheelchair_pushes", "wheelchair": "wheelchair_pushes",
    "workout": "exercise", "workouts": "exercise", "training": "exercise", "run": "exercise", "runs": "exercise",
    "exercises": "exercise", "sessions": "exercise",
    "planned workout": "planned_exercise", "planned workouts": "planned_exercise", "plan": "planned_exercise",
    "meditation": "mindfulness", "meditate": "mindfulness", "breathwork": "mindfulness",
    "nap": "sleep", "naps": "sleep", "night": "sleep", "nights": "sleep", "bedtime": "sleep",
    "food": "nutrition", "meals": "nutrition", "meal": "nutrition", "diet": "nutrition", "eaten": "nutrition",
    "protein": "nutrition", "macros": "nutrition",
    "cadence": "steps_cadence", "pace": "speed", "watts": "power",
    "flow": "menstruation_flow", "spotting": "intermenstrual_bleeding", "ovulation": "ovulation_test",
    "mucus": "cervical_mucus", "sex": "sexual_activity",
}
GROUPS = {
    "cycle": CYCLE, "period": CYCLE, "periods": CYCLE, "menstruation": CYCLE, "menstrual cycle": CYCLE,
    "cycle tracking": CYCLE,
}
LIST_WORDS = {"", "list", "all", "kinds", "types", "everything", "what", "available"}
STAGES = ("awake", "sleeping", "out_of_bed", "light", "deep", "rem", "awake_in_bed", "unknown")
STAGE_NAMES = (("deep", ("deep",)), ("light", ("light",)), ("rem", ("rem",)),
               ("asleep", ("sleeping",)), ("awake", ("awake", "awake_in_bed", "out_of_bed")))

NO_RECORDS = (
    "No health records from his phone yet. The Diablo app sends them once Health Connect allows it: "
    "Settings in the app, Health data."
)


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _stamp(value):
    number = _number(value)
    if number is None:
        return None
    if number > 1e12:
        number /= 1000.0
    return number if 1e9 <= number <= 1e11 else None


_DROP = object()


def scrub(value, depth=0):
    """Only plain data survives: short strings, finite numbers, bools, None, and lists and dicts
    nested at most four deep; anything else is dropped."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value if _number(value) is not None else _DROP
    if isinstance(value, str):
        return value[:MAX_TEXT]
    if depth >= MAX_DEPTH:
        return _DROP
    if isinstance(value, list):
        out = []
        for item in value[:MAX_LIST]:
            kept = scrub(item, depth + 1)
            if kept is not _DROP:
                out.append(kept)
        return out
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if not isinstance(key, str) or not key or len(key) > MAX_KEY:
                continue
            kept = scrub(item, depth + 1)
            if kept is not _DROP:
                out[key] = kept
        return out
    return _DROP


def clean_record(item):
    """The record as the hub keeps it, or None when it cannot be stored."""
    if not isinstance(item, dict):
        return None
    kind = item.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        return None
    record_id = item.get("id")
    if not isinstance(record_id, str) or not record_id.strip() or len(record_id) > MAX_ID:
        return None
    start = _stamp(item.get("start"))
    end = _stamp(item.get("end"))
    if start is None or end is None or end < start:
        return None
    off = _number(item.get("off"))
    off = int(off) if off is not None and abs(off) <= MAX_OFFSET else None
    origin = item.get("origin")
    origin = origin.strip() if isinstance(origin, str) and origin.strip() and len(origin) <= MAX_ORIGIN else None
    data = scrub({k: v for k, v in item.items() if k not in ENVELOPE})
    if isinstance(data.get("route"), list):
        data["route"] = data["route"][:MAX_ROUTE]
    return {"kind": kind, "id": record_id, "start": start, "end": end, "off": off, "origin": origin, "data": data}


def keep_days():
    try:
        days = int(float(settings.get("health.keep_days") or KEEP_DAYS))
    except (TypeError, ValueError):
        days = KEEP_DAYS
    return max(1, min(3650, days))


def remember_kinds(kinds, now=None):
    """The kinds the phone may read right now, as it last said, with when."""
    now = time.time() if now is None else now
    valid = sorted({k for k in kinds if isinstance(k, str) and k in KINDS})
    settings.set_setting("health.kinds", json.dumps({"kinds": valid, "at": now}))
    return valid


def shared_kinds():
    try:
        stored = json.loads(settings.get("health.kinds") or "null")
    except ValueError:
        stored = None
    if not isinstance(stored, dict) or not isinstance(stored.get("kinds"), list):
        return None, None
    return {k for k in stored["kinds"] if isinstance(k, str)}, _number(stored.get("at"))


def ingest(body, now=None):
    """One POST /v1/health/records body: upserts, deletions and the kinds the phone may read. An id in both was
    deleted and written again, since Health Connect makes it from the app's own id, so the record wins."""
    now = time.time() if now is None else now
    if not isinstance(body, dict):
        raise RecordsError("the body must be an object")
    records = body.get("records")
    deleted = body.get("deleted")
    kinds = body.get("kinds")
    records = [] if records is None else records
    deleted = [] if deleted is None else deleted
    if not isinstance(records, list) or not isinstance(deleted, list):
        raise RecordsError("records and deleted must be lists")
    if kinds is not None and not isinstance(kinds, list):
        raise RecordsError("kinds must be a list")
    if len(records) > MAX_RECORDS:
        raise RecordsError(f"at most {MAX_RECORDS} records a request")
    if len(deleted) > MAX_DELETED:
        raise RecordsError(f"at most {MAX_DELETED} deleted ids a request")
    kept, skipped = [], 0
    for item in records:
        record = clean_record(item)
        if record is None:
            skipped += 1
        else:
            kept.append(record)
    ids = [d for d in deleted if isinstance(d, str) and 0 < len(d) <= MAX_ID]
    back = {r["id"] for r in kept}
    ids = [d for d in ids if d not in back]
    mealsync = parts.other("meals", "mealsync")
    with mealsync.turn if mealsync else contextlib.nullcontext():
        stored, removed = store.put_health_records(kept, ids, received=now, keep_days=keep_days())
        if mealsync:
            mealsync.follow(kept, ids, now)
    if kinds is not None:
        remember_kinds(kinds, now)
    return {"ok": True, "stored": stored, "deleted": removed, "skipped": skipped}


async def meals_loop():
    """Keeps the meal log and Health Connect the same, on a hub that has both."""
    mealsync = parts.other("meals", "mealsync")
    if mealsync:
        await mealsync.run()


def _zone(name):
    if not isinstance(name, str) or not name:
        return None
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError):
        return None


def phone_zone():
    """The phone's zone from its last activity report, else from its last phone report, else None (the hub's)."""
    row = store.activity()
    zone = _zone((row or {}).get("report", {}).get("tz")) if row else None
    if zone is not None:
        return zone
    try:
        report = json.loads(settings.get("phone.report") or "null")
    except ValueError:
        report = None
    if isinstance(report, dict) and isinstance(report.get("time"), dict):
        return _zone(report["time"].get("tz"))
    return None


def zone_of(record, zone):
    off = record.get("off") if isinstance(record, dict) else None
    if isinstance(off, int) and abs(off) <= MAX_OFFSET:
        return dt.timezone(dt.timedelta(seconds=off))
    return zone


def _local(ts, zone):
    return dt.datetime.fromtimestamp(ts, zone) if zone is not None else dt.datetime.fromtimestamp(ts)


def hm(ts, zone=None):
    return _local(ts, zone).strftime("%H:%M")


def day_name(day):
    return f"{day:%a} {day.day} {day:%b}"


def day_of(ts, zone=None):
    return (_local(ts, zone) - dt.timedelta(hours=DAY_HOUR)).date()


def day_label(ts, zone=None):
    return day_name(_local(ts, zone).date())


def day_start(day, zone=None):
    moment = dt.datetime.combine(day, dt.time(DAY_HOUR))
    if zone is not None:
        moment = moment.replace(tzinfo=zone)
    return moment.timestamp()


def length(seconds):
    minutes = int(round(max(0, seconds or 0) / 60))
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def ago(seconds):
    seconds = max(0, seconds or 0)
    if seconds < 3600:
        return f"{int(seconds // 60)}m ago"
    if seconds < 36 * 3600:
        return f"{int(seconds // 3600)}h ago"
    return f"{max(2, int(round(seconds / 86400)))} days ago"


def num(value, digits=1):
    text = f"{value:.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def signed(value, digits=1):
    text = num(value, digits)
    return text if text.startswith("-") or text == "0" else "+" + text


def name_of(kind):
    return KINDS[kind]["name"] if kind in KINDS else kind.replace("_", " ")


def _text(value, limit=80):
    if not isinstance(value, str):
        return None
    text = re.sub(r"\s+", " ", value).strip()
    return text[:limit] or None


def resolve(wanted):
    key = re.sub(r"[^a-z0-9]+", " ", str(wanted or "").lower()).strip()
    if key in GROUPS:
        return list(GROUPS[key])
    snake = key.replace(" ", "_")
    if snake in KINDS:
        return [snake]
    for candidate in (key, key[:-1] if key.endswith("s") else None):
        if not candidate:
            continue
        if candidate in ALIASES:
            return [ALIASES[candidate]]
        if candidate.replace(" ", "_") in KINDS:
            return [candidate.replace(" ", "_")]
        for kind, info in KINDS.items():
            if info["name"].lower() == candidate:
                return [kind]
    return []


def span(args, now, zone):
    """since..until in seconds for the asked calendar days, each from 04:00 on the phone."""
    try:
        days = int(float(args.get("days") or 1))
    except (TypeError, ValueError, OverflowError):
        days = 1
    days = max(1, min(MAX_DAYS, days))
    today = day_of(now, zone)
    first, last = _date(args.get("since"), "since"), _date(args.get("until"), "until")
    last = min(last or today, today)
    if first is None:
        first = last - dt.timedelta(days=days - 1)
    if first > last:
        first, last = last, first
    if (last - first).days >= MAX_DAYS:
        first = last - dt.timedelta(days=MAX_DAYS - 1)
    count = (last - first).days + 1
    since = day_start(first, zone)
    until = min(now, day_start(last + dt.timedelta(days=1), zone))
    if count == 1 and last == today:
        label = "today since 04:00"
    elif count == 1:
        label = f"on {day_name(last)}"
    else:
        label = f"{first.isoformat()} to {last.isoformat()} ({count} days)"
    return {"since": since, "until": until, "first": first, "last": last, "days": count, "label": label}


def _date(value, name):
    if value in (None, ""):
        return None
    text = str(value).strip()
    if not DATE_RE.match(text):
        raise QueryError(f"{name} must be a date like 2026-03-10")
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        raise QueryError(f"{name} must be a date like 2026-03-10")


def _duration(record):
    return max(0.0, (record.get("end") or 0) - (record.get("start") or 0))


def stage_totals(record):
    totals = {}
    stages = record.get("data", {}).get("stages")
    if not isinstance(stages, list):
        return totals
    for stage in stages:
        if not isinstance(stage, dict):
            continue
        start, end = _number(stage.get("start")), _number(stage.get("end"))
        name = stage.get("stage")
        if start is None or end is None or end <= start or not isinstance(name, str):
            continue
        totals[name] = totals.get(name, 0.0) + (end - start)
    return totals


def stage_text(record, wanted=("deep", "rem")):
    totals = stage_totals(record)
    parts = []
    for label, names in STAGE_NAMES:
        if label not in wanted:
            continue
        seconds = sum(totals.get(n, 0.0) for n in names)
        if seconds >= 60:
            parts.append(f"{label} {length(seconds)}")
    return parts


def sleep_line(now=None, zone=None):
    """One line on last night's sleep for health_status, or None without sleep records."""
    now = time.time() if now is None else now
    recent = [r for r in store.health_records(["sleep"], since=now - 36 * 3600) if r["end"] <= now + 600]
    if not recent:
        newest = store.health_records(["sleep"], limit=1)
        if not newest:
            return None
        r = newest[0]
        z = zone_of(r, zone)
        return (f"Last sleep: {length(_duration(r))}, {hm(r['start'], z)} to {hm(r['end'], z)}, "
                f"ended {ago(now - r['end'])}.")
    main = max(recent, key=_duration)
    z = zone_of(main, zone)
    line = f"Last sleep: {length(_duration(main))}, {hm(main['start'], z)} to {hm(main['end'], z)} (ended {ago(now - main['end'])})"
    stages = stage_text(main)
    if stages:
        line += ", " + ", ".join(stages)
    naps = [length(_duration(r)) for r in sorted(recent, key=lambda r: r["start"])
            if r is not main and r["end"] >= now - 24 * 3600 and _duration(r) < _duration(main) and _duration(r) >= 60]
    if len(naps) == 1:
        line += f", plus a nap of {naps[0]}"
    elif naps:
        line += f", plus naps of {', '.join(naps[:-1])} and {naps[-1]}"
    return line + "."


def available_line(skip=()):
    have = store.health_kinds()
    kinds = [k for k in KINDS if k in have and k not in skip]
    if not kinds:
        return None
    names = [name_of(k) for k in kinds]
    if len(names) > 12:
        names = names[:12] + [f"{len(names) - 12} more"]
    return "More through health_query: " + ", ".join(names) + "."


def query(args=None, now=None):
    """health_query's answer; never raises on odd stored data."""
    now = time.time() if now is None else now
    args = args if isinstance(args, dict) else {}
    try:
        return _query(args, now)
    except QueryError as error:
        return str(error)
    except Exception:
        log.exception("health_query failed")
        return "The health records could not be read just now."


def _flag(value):
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes", "on")
    return bool(value)


def _query(args, now):
    wanted = str(args.get("type") or "").strip()
    detail = _flag(args.get("detail"))
    zone = phone_zone()
    counts = store.health_kinds()
    shared, shared_at = shared_kinds()
    if wanted.lower() in LIST_WORDS:
        return list_text(counts, shared, shared_at, now, zone, detail)
    kinds = resolve(wanted)
    if not kinds:
        have = [name_of(k) for k in KINDS if k in counts]
        return (f"There is no health data called \"{wanted[:40]}\". "
                + (f"Recorded: {', '.join(have)}." if have else NO_RECORDS))
    window = span(args, now, zone)
    style = KINDS[kinds[0]]["style"]
    until = window["until"]
    if style == "session" and "planned_exercise" in kinds and window["last"] == day_of(now, zone):
        until = now + 30 * 86400
    rows = store.health_records(kinds, since=window["since"], until=until)
    title = name_of(kinds[0]) if len(kinds) == 1 else "cycle tracking"
    note = None
    if shared is not None and not any(k in shared for k in kinds):
        note = f"His phone does not share {title} with Diablo: Health Connect does not let the app read it."
        if not rows:
            return note
    if not rows:
        return nothing_text(kinds, title, window, counts, now, zone)
    received = max((_number(r.get("received")) or 0) for r in rows)
    head = f"{title.capitalize()}, {window['label']}, synced {clock.since_text(now - received)} ago."
    if style == "session":
        body = session_text(kinds[0], rows, window, now, zone, detail)
    elif style == "sum":
        body = sum_text(kinds[0], rows, window, zone, detail)
    elif style == "point":
        body = point_text(kinds[0], rows, window, now, zone, detail)
    elif style == "series":
        body = series_text(kinds[0], rows, window, now, zone, detail)
    elif style == "nutrition":
        body = nutrition_text(rows, window, zone, detail)
    else:
        body = cycle_text(rows, zone, detail)
    lines = [note, head] if note else [head]
    lines.extend(body)
    return "\n".join(line for line in lines if line)


def list_text(counts, shared, shared_at, now, zone, detail):
    if not counts:
        return NO_RECORDS
    received = max((_number(c.get("received")) or 0) for c in counts.values())
    lines = [f"Health records from his phone, synced {clock.since_text(now - received)} ago, newest first:"]
    order = sorted((k for k in counts if k in KINDS), key=lambda k: -(_number(counts[k].get("newest")) or 0))
    for kind in order:
        newest = _number(counts[kind].get("newest"))
        when = ""
        if newest:
            relative = f"in {ago(newest - now)[:-4]}" if newest > now + 60 else ago(now - newest)
            when = f", newest {day_label(newest, zone)} {hm(newest, zone)} ({relative})"
        count = counts[kind].get("count", 0)
        lines.append(f"- {name_of(kind)}: {count} record{'s' * (count != 1)}{when}")
    if shared is not None:
        age = f" (as of {clock.since_text(now - shared_at)} ago)" if shared_at else ""
        lines.append(f"His phone shares {len(shared)} of the {len(KINDS)} kinds with Diablo{age}.")
        if detail:
            missing = [name_of(k) for k in KINDS if k not in shared]
            if missing:
                lines.append("Not shared: " + ", ".join(missing) + ".")
    return "\n".join(lines)


def nothing_text(kinds, title, window, counts, now, zone):
    newest = None
    for kind in kinds:
        stamp = _number((counts.get(kind) or {}).get("newest"))
        if stamp is not None and (newest is None or stamp > newest):
            newest = stamp
    if newest is None:
        return f"Nothing recorded for {title} {window['label']}: his phone has not sent any {title} records."
    line = f"Nothing recorded for {title} {window['label']}. The newest is from {day_label(newest, zone)} ({ago(now - newest)})"
    if KINDS[kinds[0]]["style"] == "point":
        latest = store.health_records(kinds[:1], limit=1)
        value = point_value(kinds[0], latest[0]) if latest else None
        if value:
            line += f": {value}"
    return line + "."


def _span_text(record, zone):
    z = zone_of(record, zone)
    return f"{day_label(record['start'], z)} {hm(record['start'], z)} to {hm(record['end'], z)}"


def _named(data, fallback):
    kind = _text(data.get("type"), 40) or fallback
    title = _text(data.get("title"), 60)
    return kind.replace("_", " ") + (f" \"{title}\"" if title else "")


def _distance(record, distances):
    laps = record["data"].get("laps")
    if isinstance(laps, list):
        total = sum(_number(lap.get("m")) or 0 for lap in laps if isinstance(lap, dict))
        if total > 0:
            return total
    by_origin = {}
    for d in distances:
        if d["start"] >= record["start"] - 60 and d["end"] <= record["end"] + 60:
            meters = _number(d["data"].get("m"))
            if meters is not None and meters >= 0:
                by_origin[d.get("origin") or ""] = by_origin.get(d.get("origin") or "", 0) + meters
    return max(by_origin.values()) if by_origin else None


def _meters(value):
    return f"{num(value / 1000, 2)} km" if value >= 1000 else f"{num(value, 0)} m"


def session_text(kind, rows, window, now, zone, detail):
    rows = sorted(rows, key=lambda r: r["start"], reverse=True)
    cap = SESSIONS_DETAIL if detail else SESSIONS
    distances = store.health_records(["distance"], since=window["since"], until=window["until"]) if kind == "exercise" else []
    lines = []
    if kind == "sleep" and window["days"] > 1:
        lines.append(sleep_average(rows, zone))
    for r in rows[:cap]:
        data = r["data"]
        if kind == "sleep":
            parts = stage_text(r, ("deep", "light", "rem", "asleep", "awake"))
            title = _text(data.get("title"), 60)
            line = f"- {_span_text(r, zone)}, {length(_duration(r))}" + (f": {', '.join(parts)}" if parts else "")
            if title:
                line += f" (\"{title}\")"
        elif kind == "exercise":
            line = f"- {_span_text(r, zone)}, {length(_duration(r))}, {_named(data, 'exercise')}"
            meters = _distance(r, distances)
            if meters:
                line += f", {_meters(meters)}"
            route, status = data.get("route"), data.get("route_status")
            if isinstance(route, list) and route:
                line += ", route recorded"
            elif status == "consent":
                line += ", route not shared"
            if detail:
                segments, laps = data.get("segments"), data.get("laps")
                if isinstance(segments, list) and segments:
                    line += f", {len(segments)} segments"
                if isinstance(laps, list) and laps:
                    line += f", {len(laps)} laps"
        elif kind == "mindfulness":
            line = f"- {_span_text(r, zone)}, {length(_duration(r))}, {_named(data, 'mindfulness')}"
        else:
            z = zone_of(r, zone)
            planned = "planned" if r["start"] > now else "was planned"
            line = f"- {day_label(r['start'], z)} {hm(r['start'], z)}, {planned}: {_named(data, 'exercise')}"
            minutes = _number(data.get("minutes"))
            if minutes:
                line += f", {num(minutes, 0)} min"
        notes = _text(data.get("notes"), 120)
        if detail and notes:
            line += f". Notes: {notes}"
        lines.append(line)
    if len(rows) > cap:
        lines.append(f"({len(rows) - cap} older left out)")
    return lines


def _clock_mean(stamps, zone_for):
    if not stamps:
        return None
    x = y = 0.0
    for ts, z in zip(stamps, zone_for):
        moment = _local(ts, z)
        angle = (moment.hour * 60 + moment.minute) / 1440 * 2 * math.pi
        x += math.cos(angle)
        y += math.sin(angle)
    minutes = int(round((math.atan2(y, x) / (2 * math.pi)) * 1440)) % 1440
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def sleep_average(rows, zone):
    nights = {}
    for r in rows:
        day = day_of(r["end"], zone_of(r, zone))
        if day not in nights or _duration(r) > _duration(nights[day]):
            nights[day] = r
    main = list(nights.values())
    average = sum(_duration(r) for r in main) / len(main)
    zones = [zone_of(r, zone) for r in main]
    bed = _clock_mean([r["start"] for r in main], zones)
    up = _clock_mean([r["end"] for r in main], zones)
    count = len(main)
    return (f"Average {length(average)} a night over {count} night{'s' * (count != 1)}, "
            f"to bed around {bed}, up around {up}.")


def sum_value(kind, value):
    if kind == "distance":
        return _meters(value)
    if kind == "hydration":
        return f"{num(value, 2)} l"
    if kind in ("active_calories", "total_calories"):
        return f"{num(value, 0)} kcal"
    if kind == "elevation":
        return f"{num(value, 0)} m"
    return f"{num(value, 0)} {KINDS[kind]['unit']}"


def per_day(kind, rows, window, zone):
    field = KINDS[kind]["field"]
    days = {}
    for r in rows:
        if not window["since"] <= r["start"] < window["until"]:
            continue
        value = _number(r["data"].get(field))
        if value is None or value < 0:
            continue
        day = day_of(r["start"], zone_of(r, zone))
        origins = days.setdefault(day, {})
        origins[r.get("origin") or ""] = origins.get(r.get("origin") or "", 0) + value
    return {day: max(origins.values()) for day, origins in days.items()}


def sum_text(kind, rows, window, zone, detail):
    days = per_day(kind, rows, window, zone)
    if not days:
        return ["Nothing counted in that range."]
    total = sum(days.values())
    if window["days"] == 1:
        return [f"Total {sum_value(kind, total)}."]
    count = len(days)
    lines = [f"Total {sum_value(kind, total)}, on average {sum_value(kind, total / count)} a day over "
             f"{count} day{'s' * (count != 1)} with data."]
    cap = DAY_ROWS_DETAIL if detail else DAY_ROWS
    ordered = sorted(days, reverse=True)
    lines.append("Per day, newest first: " + "; ".join(f"{day_name(d)} {sum_value(kind, days[d])}" for d in ordered[:cap])
                 + ("; older days left out." if len(ordered) > cap else "."))
    return lines


def point_number(kind, record):
    field = KINDS[kind]["field"]
    return _number(record["data"].get(field)) if field else None


def point_value(kind, record):
    data = record.get("data") or {}
    if kind == "blood_pressure":
        sys_, dia = _number(data.get("sys")), _number(data.get("dia"))
        if sys_ is None or dia is None:
            return None
        return f"{num(sys_, 0)}/{num(dia, 0)} mmHg"
    value = point_number(kind, record)
    if value is None:
        return None
    return point_format(kind, value)


def point_format(kind, value):
    if kind == "weight":
        return f"{num(value, 1)} kg ({num(value * LB_PER_KG, 1)} lb)"
    if kind == "height":
        return f"{num(value, 2)} m"
    if kind == "blood_glucose":
        return f"{num(value, 1)} mmol/l ({num(value * MGDL_PER_MMOL, 0)} mg/dl)"
    unit = KINDS[kind]["unit"]
    digits = 0 if kind in ("resting_heart_rate", "bmr", "hrv") else 1
    joiner = "" if unit == "%" else " "
    return f"{num(value, digits)}{joiner}{unit}"


def _extras(kind, data):
    keys = {"vo2_max": ("method",), "body_temperature": ("location",), "basal_body_temperature": ("location",),
            "blood_pressure": ("position", "location"), "blood_glucose": ("specimen", "meal", "relation")}
    parts = [_text(data.get(k), 30) for k in keys.get(kind, ())]
    return ", ".join(p.replace("_", " ") for p in parts if p and p != "unknown")


def _stats(values, fmt):
    low, high = min(values), max(values)
    average = sum(values) / len(values)
    return f"min {fmt(low)}, max {fmt(high)}, average {fmt(average)}"


def point_text(kind, rows, window, now, zone, detail):
    readings = [r for r in rows if point_value(kind, r)]
    if not readings:
        return ["The stored readings in that range have no usable value."]
    readings.sort(key=lambda r: r["start"])
    latest = readings[-1]
    z = zone_of(latest, zone)
    extra = _extras(kind, latest["data"])
    lines = [f"Latest: {point_value(kind, latest)} at {day_label(latest['start'], z)} {hm(latest['start'], z)} "
             f"({ago(now - latest['start'])}){f', {extra}' if extra else ''}."]
    if len(readings) > 1:
        first = readings[0]
        when = day_label(first["start"], zone_of(first, zone))
        if kind == "blood_pressure":
            systolic = [_number(r["data"].get("sys")) for r in readings]
            diastolic = [_number(r["data"].get("dia")) for r in readings]
            fmt = lambda v: num(v, 0)
            lines.append(f"{len(readings)} readings. Systolic {_stats(systolic, fmt)}; diastolic {_stats(diastolic, fmt)} mmHg. "
                         f"Change since the first on {when}: {signed(systolic[-1] - systolic[0], 0)}/"
                         f"{signed(diastolic[-1] - diastolic[0], 0)} mmHg.")
        else:
            values = [point_number(kind, r) for r in readings]
            fmt = lambda v: point_format(kind, v)
            change = values[-1] - values[0]
            unit = KINDS[kind]["unit"]
            change_text = f"{signed(change, 1)} {unit}" if unit != "%" else f"{signed(change, 1)} points"
            if kind == "weight":
                change_text += f" ({signed(change * LB_PER_KG, 1)} lb)"
            lines.append(f"{len(readings)} readings: {_stats(values, fmt)}. Change since the first on {when}: {change_text}.")
    if detail and len(readings) > 1:
        for r in list(reversed(readings))[:SESSIONS_DETAIL]:
            z = zone_of(r, zone)
            lines.append(f"- {day_label(r['start'], z)} {hm(r['start'], z)}: {point_value(kind, r)}")
    return lines


def samples(rows, window):
    out = []
    for r in rows:
        listed = r["data"].get(SERIES_FIELD)
        if not isinstance(listed, list):
            continue
        for pair in listed:
            if not isinstance(pair, list) or len(pair) < 2:
                continue
            ts, value = _stamp(pair[0]), _number(pair[1])
            if ts is None or value is None or not window["since"] <= ts <= window["until"]:
                continue
            out.append((ts, value, r))
    out.sort(key=lambda s: s[0])
    return out


def series_format(kind, value):
    if kind == "speed":
        return f"{num(value, 1)} m/s ({num(value * 3.6, 1)} km/h)"
    if kind == "skin_temperature":
        return f"{signed(value, 1)} °C"
    digits = 1 if kind == "power" else 0
    return f"{num(value, digits)} {KINDS[kind]['unit']}"


def series_text(kind, rows, window, now, zone, detail):
    found = samples(rows, window)
    if not found:
        return ["No usable samples in that range."]
    values = [v for _, v, _ in found]
    fmt = lambda v: series_format(kind, v)
    ts, value, record = found[-1]
    z = zone_of(record, zone)
    lines = [f"{len(values)} samples: {_stats(values, fmt)}.",
             f"Latest {fmt(value)} at {day_label(ts, z)} {hm(ts, z)} ({ago(now - ts)})."]
    if kind == "heart_rate" and not store.health_records(["resting_heart_rate"], since=window["since"], until=window["until"], limit=1):
        low = sorted(values)[:max(1, len(values) // 10)]
        lines.append(f"Resting estimate around {num(sum(low) / len(low), 0)} bpm, from the lowest tenth of the readings.")
    if kind == "skin_temperature":
        baselines = [(r["start"], _number(r["data"].get("baseline"))) for r in rows]
        baselines = [b for b in baselines if b[1] is not None]
        if baselines:
            lines.append(f"Baseline {num(max(baselines)[1], 1)} °C.")
    if window["days"] > 1:
        by_day = {}
        for ts, v, r in found:
            by_day.setdefault(day_of(ts, zone_of(r, zone)), []).append(v)
        cap = DAY_ROWS_DETAIL if detail else DAY_ROWS
        ordered = sorted(by_day, reverse=True)
        lines.append("Per day average, newest first: "
                     + "; ".join(f"{day_name(d)} {fmt(sum(by_day[d]) / len(by_day[d]))}" for d in ordered[:cap])
                     + ("; older days left out." if len(ordered) > cap else "."))
    return lines


def _nutrient_name(key):
    return key[:-2].replace("_", " ") if key.endswith("_g") else key.replace("_", " ")


def _grams(value):
    return f"{num(value * 1000, 0)} mg" if 0 < value < 1 else f"{num(value, 0)} g"


def _nutrients(data):
    listed = data.get("nutrients")
    out = {}
    if not isinstance(listed, dict):
        return out
    for key, value in listed.items():
        number = _number(value)
        if number is not None and number >= 0 and (key == "energy_kcal" or key.endswith("_g")):
            out[key] = number
    return out


def nutrition_summary(totals, keys=("protein_g", "carbs_g", "fat_g")):
    parts = []
    if "energy_kcal" in totals:
        parts.append(f"{num(totals['energy_kcal'], 0)} kcal")
    for key in keys:
        if key in totals:
            parts.append(f"{_nutrient_name(key)} {_grams(totals[key])}")
    return parts


def nutrition_text(rows, window, zone, detail):
    days = {}
    meals_by_day = {}
    for r in rows:
        if not window["since"] <= r["start"] < window["until"]:
            continue
        day = day_of(r["start"], zone_of(r, zone))
        totals = days.setdefault(day, {})
        for key, value in _nutrients(r["data"]).items():
            totals[key] = totals.get(key, 0) + value
        meals_by_day.setdefault(day, []).append(r)
    if not days:
        return ["Nothing logged in that range."]
    lines = []
    cap = DAY_ROWS_DETAIL if detail else DAY_ROWS
    ordered = sorted(days, reverse=True)
    if len(days) > 1:
        energy = [days[d].get("energy_kcal") for d in days if days[d].get("energy_kcal") is not None]
        if energy:
            lines.append(f"Average {num(sum(energy) / len(energy), 0)} kcal a day over {len(energy)} days with food logged.")
    for day in ordered[:cap]:
        count = len(meals_by_day[day])
        keys = sorted(k for k in days[day] if k.endswith("_g")) if detail else ("protein_g", "carbs_g", "fat_g")
        parts = nutrition_summary(days[day], keys)
        lines.append(f"{day_name(day)}: {', '.join(parts) if parts else 'no amounts'} over {count} meal{'s' * (count != 1)}.")
    if len(ordered) > cap:
        lines.append("(older days left out)")
    if detail:
        for r in sorted(rows, key=lambda r: r["start"], reverse=True)[:SESSIONS_DETAIL]:
            z = zone_of(r, zone)
            data = r["data"]
            label = " ".join(p for p in (_text(data.get("meal"), 20), f"\"{_text(data.get('name'), 60)}\"" if _text(data.get("name"), 60) else None) if p)
            parts = nutrition_summary(_nutrients(data))
            lines.append(f"- {day_label(r['start'], z)} {hm(r['start'], z)}{' ' + label if label else ''}: {', '.join(parts) or 'no amounts'}")
    return lines


def cycle_line(record, zone):
    kind = record["kind"]
    data = record["data"]
    z = zone_of(record, zone)
    first, last = day_label(record["start"], z), day_label(record["end"], z)
    when = first if first == last else f"{first} to {last}"
    if kind == "menstruation_flow":
        what = f"menstruation flow {_text(data.get('flow'), 20) or 'unknown'}"
    elif kind == "cervical_mucus":
        bits = [_text(data.get("appearance"), 20), _text(data.get("sensation"), 20)]
        what = "cervical mucus" + (f" {', '.join(b for b in bits if b)}" if any(bits) else "")
    elif kind == "ovulation_test":
        what = f"ovulation test {_text(data.get('result'), 20) or 'without a result'}"
    elif kind == "sexual_activity":
        protection = _text(data.get("protection"), 20)
        what = "sexual activity" + (f", protection {protection}" if protection else "")
    else:
        what = name_of(kind)
    return f"- {when}: {what.replace('_', ' ')}"


def cycle_text(rows, zone, detail):
    rows = sorted(rows, key=lambda r: r["start"], reverse=True)
    cap = SESSIONS_DETAIL if detail else SESSIONS
    lines = [cycle_line(r, zone) for r in rows[:cap]]
    if len(rows) > cap:
        lines.append(f"({len(rows) - cap} older left out)")
    return lines

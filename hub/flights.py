"""The flight object: a booking with its legs, drawn in the app as a boarding pass.

emit_object kind flight carries it. problem() says why one cannot be shown, clean() gives the
form that is stored with the reply: codes in capitals, statuses from a fixed set, the booking's
status the worst of its own and its legs', so a cancelled leg is never under an on time chip.
"""

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

STATUSES = ("on_time", "changed", "delayed", "cancelled")
TONES = ("fail", "warn", "info")
MAX_LEGS = 8
MAX_NOTICES = 6
MAX_OPTIONS = 4

_IATA = re.compile(r"^[A-Z]{3}$")
_SPOKEN = {
    "on_time": "on_time", "ontime": "on_time", "scheduled": "on_time", "confirmed": "on_time", "as_planned": "on_time",
    "changed": "changed", "rescheduled": "changed", "schedule_change": "changed", "time_change": "changed", "moved": "changed",
    "delayed": "delayed", "late": "delayed", "delay": "delayed",
    "cancelled": "cancelled", "canceled": "cancelled", "cancelation": "cancelled", "cancellation": "cancelled",
}


def _text(value, limit=200):
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def status(value):
    """A status in any of the ways the airline or the model writes it, as one of STATUSES, or ''."""
    key = re.sub(r"[\s\-]+", "_", _text(value).lower()).strip("_")
    return _SPOKEN.get(key, "")


def _airport(value):
    if isinstance(value, str):
        value = {"code": value}
    if not isinstance(value, dict):
        return {}
    out = {"code": _text(value.get("code") or value.get("iata"), 8).upper()}
    for key in ("city", "terminal", "gate"):
        text = _text(value.get(key), 80)
        if text:
            out[key] = text
    return out


def problem(arguments):
    """Why a flight object cannot be shown, or an empty string when it can."""
    legs = arguments.get("legs")
    if not isinstance(legs, list) or not legs:
        return "kind flight needs legs, one per flight in the booking"
    if len(legs) > MAX_LEGS:
        return f"kind flight takes at most {MAX_LEGS} legs"
    for number, leg in enumerate(legs, 1):
        if not isinstance(leg, dict):
            return f"leg {number} is not an object"
        for end in ("from", "to"):
            code = _airport(leg.get(end)).get("code", "")
            if not code:
                return f"leg {number} needs {end} with an IATA code"
            if not _IATA.match(code):
                return f"leg {number}: {code} is not a three letter IATA code"
    return ""


def _option(value):
    if not isinstance(value, dict):
        return None
    label = _text(value.get("label"), 40)
    if not label:
        return None
    out = {"label": label}
    url = _text(value.get("url"), 2000)
    if url.startswith("https://"):
        out["url"] = url
    say = _text(value.get("say"), 400)
    if say:
        out["say"] = say
    return out


def _notice(value):
    if not isinstance(value, dict):
        return None
    out = {key: _text(value.get(key), limit) for key, limit in (("title", 120), ("text", 600), ("deadline", 40))}
    out = {k: v for k, v in out.items() if v}
    if not out.get("title") and not out.get("text"):
        return None
    tone = _text(value.get("tone")).lower()
    out["tone"] = tone if tone in TONES else "warn"
    given = value.get("options")
    options = [o for o in (_option(v) for v in given) if o][:MAX_OPTIONS] if isinstance(given, list) else []
    if options:
        out["options"] = options
    return out


def _leg(value):
    out = {"from": _airport(value.get("from")), "to": _airport(value.get("to"))}
    for key, limit in (("flight", 16), ("airline", 60), ("date", 20), ("depart", 10), ("arrive", 10),
                       ("depart_tz", 40), ("arrive_tz", 40), ("arrive_date", 20), ("duration", 20),
                       ("seat", 40), ("was_depart", 10), ("was_arrive", 10)):
        text = _text(value.get(key), limit)
        if text:
            out[key] = text.upper() if key == "flight" else text
    said = status(value.get("status"))
    if said:
        out["status"] = said
    return out


def worst(statuses):
    """The status that matters most of several: cancelled over delayed over changed over on time."""
    ranked = [s for s in ("cancelled", "delayed", "changed", "on_time") if s in statuses]
    return ranked[0] if ranked else ""


def clean(arguments):
    """The flight object as it is stored with the reply. Call problem() first."""
    out = {"kind": "flight"}
    for key, limit in (("title", 120), ("airline", 60), ("booking", 20)):
        text = _text(arguments.get(key), limit)
        if text:
            out[key] = text.upper() if key == "booking" else text
    passengers = arguments.get("passengers")
    if isinstance(passengers, str):
        passengers = [passengers]
    names = [_text(p, 80) for p in passengers] if isinstance(passengers, list) else []
    if any(names):
        out["passengers"] = [n for n in names if n][:9]
    out["legs"] = [_leg(leg) for leg in arguments["legs"]]
    overall = worst({status(arguments.get("status"))} | {leg.get("status") for leg in out["legs"]})
    if overall:
        out["status"] = overall
    notices = arguments.get("notices")
    kept = [n for n in (_notice(v) for v in notices) if n][:MAX_NOTICES] if isinstance(notices, list) else []
    if kept:
        out["notices"] = kept
    return out



_ZONES = {
    "UTC": 0, "GMT": 0, "Z": 0, "WET": 0, "WEST": 1, "BST": 1, "IST": 5.5, "CET": 1, "CEST": 2, "EET": 2, "EEST": 3,
    "MSK": 3, "TRT": 3, "GST": 4, "PKT": 5, "ICT": 7, "WIB": 7, "SGT": 8, "HKT": 8, "AWST": 8, "JST": 9, "KST": 9,
    "ACST": 9.5, "AEST": 10, "AEDT": 11, "NZST": 12, "NZDT": 13, "HST": -10, "AKST": -9, "AKDT": -8,
    "PST": -8, "PDT": -7, "MST": -7, "MDT": -6, "CST": -6, "CDT": -5, "EST": -5, "EDT": -4, "ADT": -3,
}
_OFFSET = re.compile(r"^(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d{2}))?$")
_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_TIME = re.compile(r"^\s*(\d{1,2})(?:[:.h](\d{2})|(\d{2})\b|(?=\s*[ap]\.?m\b))", re.I)
SHOWN_AFTER_S = 3600
LOOKBACK_S = 180 * 86400


def _zone(name):
    name = (name or "").strip()
    if "/" in name:
        try:
            return ZoneInfo(name)
        except Exception:
            return timezone.utc
    if name.upper() in _ZONES:
        return timezone(timedelta(hours=_ZONES[name.upper()]))
    m = _OFFSET.match(name.upper())
    if m:
        minutes = int(m.group(2)) * 60 + int(m.group(3) or 0)
        return timezone(timedelta(minutes=minutes if m.group(1) == "+" else -minutes))
    return timezone.utc


def departs(leg):
    """When a leg leaves, in unix seconds, from its date, time and zone. A leg with no time counts
    as leaving at the end of its day; one with no readable date gives None."""
    m = _DATE.match(str(leg.get("date") or ""))
    if not m:
        return None
    t = _TIME.match(str(leg.get("depart") or ""))
    hour, minute = (int(t.group(1)), int(t.group(2) or t.group(3) or 0)) if t else (23, 59)
    meridiem = re.search(r"\b([ap])\.?m\b", str(leg.get("depart") or ""), re.I)
    if t and meridiem and hour <= 12:
        hour = hour % 12 + (12 if meridiem.group(1).lower() == "p" else 0)
    try:
        at = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), min(hour, 23), min(minute, 59), tzinfo=_zone(leg.get("depart_tz")))
    except ValueError:
        return None
    return at.timestamp()


def _key(flight):
    booking = flight.get("booking")
    if booking:
        return ("booking", booking)
    return ("legs", tuple((leg.get("flight", ""), leg.get("date", "")) for leg in flight.get("legs") or []))


def next_trip(replies, now):
    """The nearest flight still to leave among his replies (id, ts, meta), newest first: the
    newest card of each booking counts, and a leg stays next until an hour after it left.
    Returns the flight, the reply it came in, the leg that is next and when it leaves, or None."""
    seen, best = set(), None
    for message_id, _, meta in replies:
        for obj in meta.get("objects") or []:
            if not isinstance(obj, dict) or obj.get("kind") != "flight" or not obj.get("legs"):
                continue
            key = _key(obj)
            if key in seen:
                continue
            seen.add(key)
            for index, leg in enumerate(obj["legs"]):
                at = departs(leg)
                if at is None or at < now - SHOWN_AFTER_S:
                    continue
                if best is None or at < best["departs"]:
                    best = {"flight": obj, "message": message_id, "section": meta.get("section") or "", "leg": index, "departs": at}
                break
    return best

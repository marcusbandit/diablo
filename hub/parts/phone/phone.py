"""Phone: his trip in Google Maps, commands his phone runs, and the hooks its apps offer.

Trip: the Diablo app reads Maps' ongoing navigation notification and posts it to
POST /v1/phone/trip while a trip runs, and once more with active false when it ends. The latest
trip is kept in the settings phone.trip and phone.trip_received.

Commands: the phone only knows how to fire a generic intent spec. Named built-ins and the recipes
Diablo saves himself expand into specs here, so a new app integration is a hub change, never an app
release. The hub holds the queue in memory: POST /v1/phone/commands publishes a phone_command event
and waits for the phone to claim it and post its result.

Hooks: the phone uploads an audit of every installed app's deep links, exported components,
shortcuts and App Actions to POST /v1/phone/hooks; phone_hooks reads it.

Recipes and the hook audit live as files in the phone folder beside the database.
"""

import asyncio
import gzip
import hashlib
import json
import math
import os
import re
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import quote

from ... import clock, db, owner, settings

ID = "phone"
TITLE = "Phone"
CACHES = ()

TRIP_KEY = "phone.trip"
TRIP_AT = "phone.trip_received"
HOOKS_AT = "phone.hooks_at"
STALE_S = 600
PANEL_S = 1800
RECENT_S = 4 * 3600
MAX_LINES = 8
LINE_CHARS = 200
TRIP_TEXT = {
    "app": 120, "destination": 200, "eta": 20, "remaining_distance": 40, "remaining_time": 40,
    "next": 200, "next_distance": 40, "tz": 64,
}
APPS = {"com.google.android.apps.maps": "Google Maps", "com.waze": "Waze"}

SEND_WAIT_S = 15
COMMAND_TTL_S = 120
CALL_TTL_S = 20
KEEP_FINISHED_S = 600
WAIT_DEFAULT_S = 8
WAIT_MAX_S = 15

HOOKS_FILE = "phone-hooks.json.gz"
RECIPES_FILE = "phone-recipes.json"
HOOKS_GZIP_BYTES = 8 * 1024 * 1024
HOOKS_JSON_BYTES = 64 * 1024 * 1024
OVERVIEW_BYTES = 40 * 1024
APP_BYTES = 60 * 1024
QUERY_LIMIT = 50
QUERY_MAX = 200
KINDS = ("activities", "services", "receivers", "providers")

S = {
    "trip": "Trip",
    "trip_to": "Trip to {place}",
    "arrive": "Arrive",
    "left": "Left",
    "distance": "Distance",
    "running": "Running",
    "next": "Next: {text}",
}

NO_TRIP = "No trip is running on his phone."
NO_HOOKS = "His phone has not uploaded an audit of its apps yet."


class TripError(ValueError):
    pass


class CommandError(ValueError):
    pass


class HooksError(ValueError):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def folder():
    """The phone's files on the hub: DIABLO_HUB_PHONE, else phone/ beside the database."""
    base = os.environ.get("DIABLO_HUB_PHONE")
    if base:
        return Path(base)
    where = db.path() or os.environ.get("DIABLO_HUB_DB") or os.path.expanduser("~/diablo-hub/diablo.db")
    return Path(where).resolve().parent / "phone"


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temp.write_bytes(data)
    os.replace(temp, path)


def _text(value, limit):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit].strip() or None


def _stamp(value, name):
    if value is None:
        return None
    if isinstance(value, bool):
        raise TripError(f"{name} must be a time in seconds")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise TripError(f"{name} must be a time in seconds")
    if number > 1e12:
        number /= 1000.0
    if not 1e9 <= number <= 1e11:
        raise TripError(f"{name} out of range")
    return number


def _count(value, high, name):
    if value is None:
        return None
    if isinstance(value, bool):
        raise TripError(f"{name} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise TripError(f"{name} must be a number")
    if number != number or not 0 <= number <= high:
        raise TripError(f"{name} out of range")
    return int(round(number))


def clean_trip(body, now=None):
    """The trip as the hub keeps it, every field checked and capped; raises TripError on nonsense."""
    now = time.time() if now is None else now
    if not isinstance(body, dict):
        raise TripError("the trip must be an object")
    if not isinstance(body.get("active"), bool):
        raise TripError("active must be true or false")
    trip = {"active": body["active"]}
    for key, limit in TRIP_TEXT.items():
        value = body.get(key)
        if value is not None and not isinstance(value, str):
            raise TripError(f"{key} must be text")
        trip[key] = _text(value, limit)
    lines = body.get("lines")
    if lines is None:
        lines = []
    if not isinstance(lines, list):
        raise TripError("lines must be a list of text")
    trip["lines"] = [t for t in (_text(line, LINE_CHARS) for line in lines if isinstance(line, str)) if t][:MAX_LINES]
    trip["eta_ts"] = _stamp(body.get("eta_ts"), "eta_ts")
    trip["remaining_s"] = _count(body.get("remaining_s"), 7 * 86400, "remaining_s")
    updated = _stamp(body.get("updated"), "updated") or now
    updated = min(updated, now)
    started = _stamp(body.get("started"), "started") or updated
    if started > updated + 60:
        raise TripError("started must come before updated")
    trip["started"] = min(started, updated)
    trip["updated"] = updated
    return trip


def stored_trip():
    raw = settings.get(TRIP_KEY)
    if not raw:
        return None, 0.0
    try:
        trip = json.loads(raw)
    except ValueError:
        return None, 0.0
    try:
        received = float(settings.get(TRIP_AT) or 0)
    except ValueError:
        received = 0.0
    return (trip if isinstance(trip, dict) else None), received


def record_trip(body, device=None, now=None):
    """Keeps the posted trip. An ended trip keeps what the running one knew, with the time it ended."""
    now = time.time() if now is None else now
    trip = clean_trip(body, now)
    if not trip["active"]:
        before, _ = stored_trip()
        if before and before.get("active"):
            for key, value in before.items():
                if key not in ("active", "updated", "ended", "device") and trip.get(key) in (None, []):
                    trip[key] = value
            trip["started"] = before.get("started") or trip["started"]
        elif before and not before.get("active") and before.get("ended"):
            return before
        trip["ended"] = trip["updated"]
    if device:
        trip["device"] = _text(device, 60)
    settings.set_setting(TRIP_KEY, json.dumps(trip))
    settings.set_setting(TRIP_AT, str(now))
    return trip


def heard_at(trip, received):
    updated = trip.get("updated") or received
    return min(updated, received) if received else updated


def current_trip(now=None, within=STALE_S):
    """The running trip when the phone spoke of it within the last `within` seconds, else None."""
    now = time.time() if now is None else now
    trip, received = stored_trip()
    if not trip or not trip.get("active") or now - heard_at(trip, received) > within:
        return None
    return trip


def under_way(now=None):
    """Whether he navigates somewhere right now."""
    return current_trip(now) is not None


def _lower(text):
    if len(text) > 1 and text[0].isupper() and text[1].islower():
        return text[0].lower() + text[1:]
    return text


def _app_name(trip):
    return APPS.get(trip.get("app") or "", "navigation")


def _minutes(seconds):
    minutes = max(1, int(round(seconds / 60)))
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    return f"{hours} h {rest} min" if rest else f"{hours} h"


def trip_line(now=None):
    """One or two plain lines about his trip, to speak from."""
    now = time.time() if now is None else now
    trip, received = stored_trip()
    if trip is None:
        return NO_TRIP
    tz = trip.get("tz")
    dest = trip.get("destination")
    if not trip.get("active"):
        ended = trip.get("ended") or heard_at(trip, received)
        if now - ended > RECENT_S:
            return NO_TRIP
        to = f" to {dest}" if dest else ""
        return f"No trip is running on his phone. The last one{to} ended at {clock.time_of_day(ended, tz)}, {clock.fmt_age(now - ended)} ago."
    app = _app_name(trip)
    article = "an" if app[:1].lower() in "aeiou" else "a"
    head = f"On {article} {app} trip" + (f" to {dest}" if dest else "")
    facts = []
    if trip.get("eta"):
        facts.append(f"arriving {trip['eta']}")
    elif trip.get("eta_ts"):
        facts.append(f"arriving {clock.time_of_day(trip['eta_ts'], tz)}")
    if trip.get("remaining_time"):
        facts.append(f"in {trip['remaining_time']}")
    elif trip.get("remaining_s") is not None:
        facts.append(f"in {_minutes(trip['remaining_s'])}")
    if trip.get("remaining_distance"):
        facts.append(f"{trip['remaining_distance']} left")
    line = head + (": " + ", ".join(facts) if facts else "") + "."
    lines = trip.get("lines") or []
    if lines and (not dest or not facts):
        line += " The notification says: " + "; ".join(lines[:3]) + "."
    if trip.get("next"):
        line += f" Next: {_lower(trip['next'])}" + (f" in {trip['next_distance']}" if trip.get("next_distance") else "") + "."
    age = max(0, now - heard_at(trip, received))
    if age > STALE_S:
        line += f"\nLast heard {clock.fmt_age(age)} ago, so the trip may be over."
    else:
        line += f" Read {clock.fmt_age(age)} ago."
    return line


def fresh_trip_line(now=None):
    """The trip line for phone_status, only while a trip runs and the phone spoke of it lately."""
    return trip_line(now) if current_trip(now) else None


def panel(section):
    trip = current_trip(within=PANEL_S)
    if trip is None:
        return []
    items = []
    if trip.get("eta"):
        items.append({"label": S["arrive"], "value": trip["eta"], "icon": "clock"})
    elif trip.get("eta_ts"):
        items.append({"label": S["arrive"], "value": clock.time_of_day(trip["eta_ts"], trip.get("tz")), "icon": "clock"})
    if trip.get("remaining_time"):
        items.append({"label": S["left"], "value": trip["remaining_time"], "icon": "trend"})
    elif trip.get("remaining_s") is not None:
        items.append({"label": S["left"], "value": _minutes(trip["remaining_s"]), "icon": "trend"})
    if trip.get("remaining_distance"):
        items.append({"label": S["distance"], "value": trip["remaining_distance"], "icon": "run"})
    if not items:
        items.append({"label": S["trip"], "value": S["running"], "icon": "run"})
    title = S["trip_to"].format(place=trip["destination"]) if trip.get("destination") else S["trip"]
    block = {"kind": "stats", "title": title, "items": items}
    if trip.get("next"):
        nxt = trip["next"] + (f", {trip['next_distance']}" if trip.get("next_distance") else "")
        block["caption"] = S["next"].format(text=nxt)
    return [block]


OPS = ("activity", "broadcast", "service", "media_key", "call", "front", "notify")
QUICK_OPS = ("call", "front", "notify")
FLAGS = ("NEW_TASK", "CLEAR_TOP", "CLEAR_TASK", "SINGLE_TOP", "NO_HISTORY", "REORDER_TO_FRONT", "EXCLUDE_FROM_RECENTS")
KEYS = ("play_pause", "play", "pause", "next", "previous", "stop")
TYPED = ("string", "int", "long", "bool", "double", "float", "string_array", "int_array", "uri")
SPEC_KEYS = ("op", "action", "data", "type", "package", "component", "categories", "flags", "extras", "key", "name", "number", "title", "text",
             "label", "question", "choices")
MAX_EXTRAS = 32
MAX_LIST = 64
EXTRA_TEXT = 4000
LIST_TEXT = 1000
SPEC_BYTES = 16 * 1024
INT32 = 2 ** 31
INT64 = 2 ** 63

NAME_RE = re.compile(r"^[A-Za-z_][\w$]*(\.[A-Za-z_][\w$]*)*$")
PACKAGE_RE = re.compile(r"^[A-Za-z][\w]*(\.[A-Za-z_][\w]*)+$")
CLASS_RE = re.compile(r"^\.?[A-Za-z_][\w$]*(\.[A-Za-z_][\w$]*)*$")
URI_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:[^\s\x00-\x1f\x7f]+$")
MIME_RE = re.compile(r"^[\w.+\-]+/[\w.+\-*]+$")
EXTRA_KEY_RE = re.compile(r"^[\w.$:\-]{1,200}$")
WHOLE_RE = re.compile(r"^-?[0-9]{1,18}$")
NUMBER_RE = re.compile(r"^\+?[0-9*#]{2,32}$")
CALL_NAME = 100
NOTE_CHOICES = 3
NOTE_CHOICE = 40
QUESTION_RE = re.compile(r"^q[0-9a-f]{8}$")
NOTE_TITLE = 60
NOTE_TEXT = 400
DETAIL_CHARS = 1000


def _name(value, field, pattern=NAME_RE, limit=200):
    if not isinstance(value, str) or not value or len(value) > limit or not pattern.match(value):
        raise CommandError(f"{field} is not a valid name: {str(value)[:80]!r}")
    return value


def _uri(value, field="data"):
    if not isinstance(value, str) or len(value) > 2000 or not URI_RE.match(value):
        raise CommandError(f"{field} must be a URI with a scheme and no spaces, like https://example.com or geo:0,0?q=Example")
    return value


def _int(value, low, high, field):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value < high:
        raise CommandError(f"{field} must be a whole number in range")
    return value


def _typed(key, typed):
    if set(typed) != {"type", "value"}:
        raise CommandError(f"extra {key}: a typed extra is {{\"type\", \"value\"}}")
    kind, value = typed["type"], typed["value"]
    if kind not in TYPED:
        raise CommandError(f"extra {key}: type must be one of {', '.join(TYPED)}")
    if kind == "string" and isinstance(value, str) and len(value) <= EXTRA_TEXT:
        return typed
    if kind == "uri":
        _uri(value, f"extra {key}")
        return typed
    if kind == "int":
        _int(value, -INT32, INT32, f"extra {key}")
        return typed
    if kind == "long":
        _int(value, -INT64, INT64, f"extra {key}")
        return typed
    if kind == "bool" and isinstance(value, bool):
        return typed
    if kind in ("double", "float") and not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value):
        return typed
    if kind == "string_array" and isinstance(value, list) and len(value) <= MAX_LIST and all(
            isinstance(v, str) and len(v) <= LIST_TEXT for v in value):
        return typed
    if kind == "int_array" and isinstance(value, list) and len(value) <= MAX_LIST:
        for v in value:
            _int(v, -INT32, INT32, f"extra {key}")
        return typed
    raise CommandError(f"extra {key}: the value does not fit type {kind}")


def _extra(key, value):
    if not isinstance(key, str) or not EXTRA_KEY_RE.match(key):
        raise CommandError(f"extra key {str(key)[:80]!r} is not valid")
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        if len(value) > EXTRA_TEXT:
            raise CommandError(f"extra {key} is too long")
        return value
    if isinstance(value, int):
        return _int(value, -INT64, INT64, f"extra {key}")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CommandError(f"extra {key} must be a finite number")
        return value
    if isinstance(value, list):
        if len(value) > MAX_LIST or not all(isinstance(v, str) and len(v) <= LIST_TEXT for v in value):
            raise CommandError(f"extra {key}: a list must hold up to {MAX_LIST} strings")
        return list(value)
    if isinstance(value, dict):
        return _typed(key, value)
    raise CommandError(f"extra {key} must be text, a number, true or false, a list of text, or {{\"type\", \"value\"}}")


def _strings(value, field, check, limit=8):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > limit:
        raise CommandError(f"{field} must be a list of up to {limit}")
    return [check(v) for v in value]


def _default_label(spec):
    if spec["op"] == "call":
        return f"call {spec['name']}"[:120]
    if spec["op"] == "media_key":
        return f"media {spec['key'].replace('_', '/')}"
    if spec["op"] == "front":
        return "read the app in front"
    if spec["op"] == "notify":
        return f"notify {spec['text']}"[:120]
    what = spec.get("data") or spec.get("component") or spec.get("package") or spec.get("action") or spec["op"]
    return f"{spec['op']} {what}"[:120]


def _buttons(question, choices):
    if not isinstance(question, str) or not QUESTION_RE.match(question):
        raise CommandError("buttons need the id of the question they answer")
    if not isinstance(choices, list) or not 0 < len(choices) <= NOTE_CHOICES \
            or not all(isinstance(c, str) and 0 < len(c) <= NOTE_CHOICE for c in choices):
        raise CommandError(f"choices are one to {NOTE_CHOICES} short labels")
    return {"question": question, "choices": list(choices)}


def validate_spec(spec):
    """The spec as the phone gets it, every field checked; raises CommandError naming what is wrong."""
    if not isinstance(spec, dict):
        raise CommandError("the intent must be an object")
    unknown = [k for k in spec if k not in SPEC_KEYS]
    if unknown:
        raise CommandError(f"unknown intent fields: {', '.join(map(str, unknown))[:200]}")
    op = spec.get("op")
    if op not in OPS:
        raise CommandError(f"op must be one of {', '.join(OPS)}")
    out = {"op": op}
    label = spec.get("label")
    if label is not None and not isinstance(label, str):
        raise CommandError("label must be text")
    if op == "call":
        extra = [k for k in spec if k not in ("op", "name", "number", "label")]
        if extra:
            raise CommandError(f"call takes only name, number and label, not {', '.join(extra)}")
        name = _text(spec.get("name"), CALL_NAME + 1) if isinstance(spec.get("name"), str) else ""
        if not name or len(name) > CALL_NAME:
            raise CommandError(f"a call needs the contact's name, up to {CALL_NAME} characters")
        out["name"] = name
        if spec.get("number") is not None:
            out["number"] = _number({"number": spec["number"]})
    elif op == "front":
        extra = [k for k in spec if k not in ("op", "label")]
        if extra:
            raise CommandError(f"front takes only label, not {', '.join(extra)}")
    elif op == "notify":
        extra = [k for k in spec if k not in ("op", "title", "text", "label", "question", "choices")]
        if extra:
            raise CommandError(f"notify takes only title, text, label, question and choices, not {', '.join(extra)}")
        text = _text(spec.get("text"), NOTE_TEXT + 1) if isinstance(spec.get("text"), str) else ""
        if not text or len(text) > NOTE_TEXT:
            raise CommandError(f"a notification needs its text, up to {NOTE_TEXT} characters")
        out["text"] = text
        title = _text(spec.get("title"), NOTE_TITLE) if isinstance(spec.get("title"), str) else ""
        if title:
            out["title"] = title
        if spec.get("question") is not None or spec.get("choices") is not None:
            out.update(_buttons(spec.get("question"), spec.get("choices")))
    elif op == "media_key":
        extra = [k for k in spec if k not in ("op", "key", "label")]
        if extra:
            raise CommandError(f"media_key takes only key and label, not {', '.join(extra)}")
        if spec.get("key") not in KEYS:
            raise CommandError(f"key must be one of {', '.join(KEYS)}")
        out["key"] = spec["key"]
    else:
        if "key" in spec:
            raise CommandError("key is only for op media_key")
        if "name" in spec or "number" in spec:
            raise CommandError("name and number are only for op call")
        if any(key in spec for key in ("title", "text", "question", "choices")):
            raise CommandError("title, text, question and choices are only for op notify")
        if spec.get("action") is not None:
            out["action"] = _name(spec["action"], "action")
        if spec.get("data") is not None:
            out["data"] = _uri(spec["data"])
        if spec.get("type") is not None:
            out["type"] = _name(spec["type"], "type", MIME_RE, 100)
        if spec.get("package") is not None:
            out["package"] = _name(spec["package"], "package", PACKAGE_RE)
        if spec.get("component") is not None:
            component = spec["component"]
            pkg, slash, cls = component.partition("/") if isinstance(component, str) else ("", "", "")
            if not slash:
                raise CommandError("component must be package/class, like com.example.app/.MainActivity")
            _name(pkg, "component package", PACKAGE_RE)
            _name(cls, "component class", CLASS_RE, 300)
            out["component"] = component
        categories = _strings(spec.get("categories"), "categories", lambda v: _name(v, "category"))
        if categories:
            out["categories"] = categories
        flags = _strings(spec.get("flags"), "flags", lambda v: v if v in FLAGS else _bad_flag(v))
        if flags:
            out["flags"] = list(dict.fromkeys(flags))
        extras = spec.get("extras")
        if extras is not None:
            if not isinstance(extras, dict) or len(extras) > MAX_EXTRAS:
                raise CommandError(f"extras must be an object with up to {MAX_EXTRAS} keys")
            if extras:
                out["extras"] = {key: _extra(key, value) for key, value in extras.items()}
        if op in ("activity", "broadcast") and not (out.get("action") or out.get("component")):
            raise CommandError(f"an {op} needs an action or a component")
        if op == "service" and not (out.get("component") or out.get("package")):
            raise CommandError("a service needs a component or a package, Android starts only explicit services")
    out["label"] = _text(label, 120) or _default_label(out)
    if len(json.dumps(out)) > SPEC_BYTES:
        raise CommandError("the intent is too big")
    return out


def _bad_flag(value):
    raise CommandError(f"flag {str(value)[:40]!r} is not one of {', '.join(FLAGS)}")


MAPS = "com.google.android.apps.maps"
VIEW = "android.intent.action.VIEW"
ALARM = "android.intent.extra.alarm."
MODES = {
    "drive": ("d", "driving"),
    "walk": ("w", "walking"),
    "bike": ("b", "bicycling"),
    "transit": ("r", "transit"),
    "two_wheeler": ("l", "two-wheeler"),
}
MAX_STOPS = 9


def _arg(args, name, limit=300, required=True):
    value = args.get(name)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise CommandError(f"{name} is missing")
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise CommandError(f"{name} must be text")
    text = _text(value, limit + 1)
    if len(text) > limit:
        raise CommandError(f"{name} is too long")
    return text


def _whole(args, name, low, high, required=True):
    value = args.get(name)
    if value is None and not required:
        return None
    if isinstance(value, str) and WHOLE_RE.match(value.strip()):
        value = int(value.strip())
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise CommandError(f"{name} must be a whole number from {low} to {high}")
    return value


def _mode(args):
    mode = str(args.get("mode") or "drive").strip().lower().replace("-", "_").replace(" ", "_")
    if mode not in MODES:
        raise CommandError(f"mode must be one of {', '.join(MODES)}")
    return mode


def _number(args):
    raw = _arg(args, "number", 40)
    number = re.sub(r"[^0-9+*#]", "", raw)
    number = number[:1] + number[1:].replace("+", "")
    if not NUMBER_RE.match(number):
        raise CommandError("number must be a phone number")
    return number


def _q(text):
    return quote(str(text), safe="")


def _navigate(args):
    place = _arg(args, "place")
    mode = _mode(args)
    return {"op": "activity", "action": VIEW, "data": f"google.navigation:q={_q(place)}&mode={MODES[mode][0]}",
            "package": MAPS, "label": f"navigation to {place}"}


def _route(args):
    destination = _arg(args, "destination")
    origin = _arg(args, "origin", required=False)
    stops = args.get("stops") or []
    if isinstance(stops, str):
        stops = [stops]
    if not isinstance(stops, list) or len(stops) > MAX_STOPS:
        raise CommandError(f"stops must be a list of up to {MAX_STOPS} places")
    stops = [_arg({"stop": s}, "stop") for s in stops]
    mode = _mode(args)
    parts = ["api=1"]
    if origin:
        parts.append(f"origin={_q(origin)}")
    parts.append(f"destination={_q(destination)}")
    if stops:
        parts.append("waypoints=" + "%7C".join(_q(s) for s in stops))
    parts += [f"travelmode={MODES[mode][1]}", "dir_action=navigate"]
    label = f"route to {destination}" + (f" via {', '.join(stops)}" if stops else "")
    return {"op": "activity", "action": VIEW, "data": "https://www.google.com/maps/dir/?" + "&".join(parts),
            "package": MAPS, "label": label[:120]}


def _alarm(args):
    hour = _whole(args, "hour", 0, 23)
    minute = _whole(args, "minute", 0, 59, required=False) or 0
    label = _arg(args, "label", 120, required=False)
    days = args.get("days")
    extras = {ALARM + "HOUR": {"type": "int", "value": hour}, ALARM + "MINUTES": {"type": "int", "value": minute}}
    if label:
        extras[ALARM + "MESSAGE"] = label
    if days is not None:
        if not isinstance(days, list) or not days:
            raise CommandError("days must be a list of weekdays, 1 for Sunday to 7 for Saturday")
        days = sorted({_whole({"day": d}, "day", 1, 7) for d in days})
        extras[ALARM + "DAYS"] = {"type": "int_array", "value": days}
    extras[ALARM + "SKIP_UI"] = {"type": "bool", "value": True}
    return {"op": "activity", "action": "android.intent.action.SET_ALARM", "extras": extras,
            "label": f"alarm at {hour:02d}:{minute:02d}" + (f" ({label})" if label else "")}


def _timer(args):
    seconds = _whole(args, "seconds", 1, 86400)
    label = _arg(args, "label", 120, required=False)
    extras = {ALARM + "LENGTH": {"type": "int", "value": seconds}}
    if label:
        extras[ALARM + "MESSAGE"] = label
    extras[ALARM + "SKIP_UI"] = {"type": "bool", "value": True}
    span = f"{seconds} s" if seconds < 60 else _minutes(seconds)
    return {"op": "activity", "action": "android.intent.action.SET_TIMER", "extras": extras,
            "label": f"timer for {span}" + (f" ({label})" if label else "")}


def _open_url(args):
    url = _arg(args, "url", 2000)
    _uri(url, "url")
    if url.split(":", 1)[0].lower() in ("javascript", "file"):
        raise CommandError("that kind of link cannot be opened on the phone")
    return {"op": "activity", "action": VIEW, "data": url, "label": f"open {url}"[:120]}


def _open_app(args):
    package = _name(_arg(args, "package", 200), "package", PACKAGE_RE)
    return {"op": "activity", "action": "android.intent.action.MAIN", "categories": ["android.intent.category.LAUNCHER"],
            "package": package, "label": f"open {package}"}


def _call(args):
    name = _arg(args, "name", CALL_NAME, required=False)
    if name:
        spec = {"op": "call", "name": name, "label": f"call {name}"}
        if _arg(args, "number", 40, required=False):
            spec["number"] = _number(args)
        return spec
    number = _number(args)
    return {"op": "activity", "action": "android.intent.action.DIAL", "data": "tel:" + quote(number, safe="+*"),
            "label": f"call draft for {number}"}


def _message(args):
    number = _number(args)
    text = _arg(args, "text", 2000, required=False)
    spec = {"op": "activity", "action": "android.intent.action.SENDTO", "data": "smsto:" + quote(number, safe="+*"),
            "label": f"message draft to {number}"}
    if text:
        spec["extras"] = {"sms_body": text}
    return spec


def _media(args):
    key = str(args.get("key") or "").strip().lower()
    if key not in KEYS:
        raise CommandError(f"key must be one of {', '.join(KEYS)}")
    return {"op": "media_key", "key": key, "label": f"media {key.replace('_', '/')}"}


BUILTINS = {
    "navigate": {"args": "place, mode?", "build": _navigate},
    "route": {"args": "destination, stops?, origin?, mode?", "build": _route},
    "alarm": {"args": "hour, minute, label?, days?", "build": _alarm},
    "timer": {"args": "seconds, label?", "build": _timer},
    "open_url": {"args": "url", "build": _open_url},
    "open_app": {"args": "package", "build": _open_app},
    "call": {"args": "name or number, number? with a name", "build": _call},
    "message": {"args": "number, text?", "build": _message},
    "media": {"args": "key", "build": _media},
}

RECIPE_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")
PARAM_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]{0,31})\}")
MAX_RECIPES = 300
MAX_PARAMS = 12
NUMERIC = {"int": int, "long": int, "double": float, "float": float}
_recipe_lock = threading.Lock()


def recipes_path():
    return folder() / RECIPES_FILE


def load_recipes():
    try:
        data = json.loads(recipes_path().read_text())
    except (OSError, ValueError):
        return {}
    found = data.get("recipes") if isinstance(data, dict) else None
    return found if isinstance(found, dict) else {}


def _store_recipes(recipes):
    write_atomic(recipes_path(), json.dumps({"recipes": recipes}, indent=1, sort_keys=True).encode())


def _placeholders(node):
    if isinstance(node, str):
        return set(PLACEHOLDER.findall(node))
    if isinstance(node, dict):
        return set().union(set(), *(_placeholders(v) for v in node.values()))
    if isinstance(node, list):
        return set().union(set(), *(_placeholders(v) for v in node))
    return set()


def _plain(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (str, int, float)):
        return str(value)
    raise CommandError("recipe arguments must be text or numbers")


def _fill(node, args, encode=False):
    if isinstance(node, str):
        def swap(match):
            name = match.group(1)
            if name not in args or args[name] is None:
                raise CommandError(f"{name} is missing")
            text = _plain(args[name])
            return _q(text) if encode else text
        return PLACEHOLDER.sub(swap, node)
    if isinstance(node, dict):
        return {key: _fill(value, args) for key, value in node.items()}
    if isinstance(node, list):
        return [_fill(value, args) for value in node]
    return node


def _coerce(spec):
    """Typed number and bool extras whose value was a placeholder get the right type back."""
    extras = spec.get("extras")
    if not isinstance(extras, dict):
        return spec
    for value in extras.values():
        if not isinstance(value, dict):
            continue
        kind, raw = value.get("type"), value.get("value")
        if isinstance(raw, str) and kind in NUMERIC:
            try:
                number = float(raw.strip())
            except ValueError:
                continue
            value["value"] = int(number) if NUMERIC[kind] is int and number.is_integer() else number
        elif isinstance(raw, str) and kind == "bool" and raw.strip().lower() in ("true", "false"):
            value["value"] = raw.strip().lower() == "true"
        elif isinstance(raw, list) and kind == "int_array":
            value["value"] = [int(v) if isinstance(v, str) and WHOLE_RE.match(v.strip()) else v for v in raw]
    return spec


def substitute(intent, args):
    """The recipe's intent with its placeholders filled: URL-encoded inside data, plain elsewhere."""
    args = args if isinstance(args, dict) else {}
    filled = {key: _fill(value, args, encode=(key == "data")) for key, value in intent.items()}
    return _coerce(filled)


def clean_recipe(body):
    if not isinstance(body, dict):
        raise CommandError("a recipe must be an object")
    name = str(body.get("name") or "").strip().lower()
    if not RECIPE_RE.match(name):
        raise CommandError("name must be 2 to 48 lower case letters, digits or underscores, starting with a letter")
    if name in BUILTINS:
        raise CommandError(f"{name} is a built-in command")
    app = _name(str(body.get("app") or "").strip(), "app", PACKAGE_RE)
    description = _text(body.get("description"), 400)
    if not description:
        raise CommandError("say in a description what the recipe does")
    params = body.get("params") or []
    if not isinstance(params, list) or len(params) > MAX_PARAMS or not all(isinstance(p, str) and PARAM_RE.match(p) for p in params):
        raise CommandError(f"params must be a list of up to {MAX_PARAMS} lower case names")
    params = list(dict.fromkeys(params))
    intent = body.get("intent")
    if not isinstance(intent, dict):
        raise CommandError("intent must be an intent spec")
    used = _placeholders(intent)
    stray = sorted(used - set(params))
    if stray:
        raise CommandError(f"the intent uses {', '.join('{' + s + '}' for s in stray)}, which params do not list")
    validate_spec(substitute(json.loads(json.dumps(intent)), {p: "1" for p in params}))
    recipe = {"name": name, "app": app, "description": description, "params": params, "intent": intent}
    hook = _text(body.get("hook"), 300)
    if hook:
        recipe["hook"] = hook
    return recipe


def _write_recipe(recipe, now):
    """Store one cleaned recipe. The caller holds _recipe_lock. A replaced recipe keeps the hook tag it had."""
    recipe["saved"] = time.time() if now is None else now
    recipes = load_recipes()
    if recipe["name"] not in recipes and len(recipes) >= MAX_RECIPES:
        raise CommandError(f"there are already {MAX_RECIPES} recipes; forget one first")
    old = recipes.get(recipe["name"])
    replaced = old is not None
    if replaced and old.get("hook") and "hook" not in recipe:
        recipe["hook"] = old["hook"]
    recipes[recipe["name"]] = recipe
    _store_recipes(recipes)
    return recipe, replaced


def save_recipe(body, now=None):
    recipe = clean_recipe(body)
    with _recipe_lock:
        return _write_recipe(recipe, now)


def forget_recipe(name):
    name = str(name or "").strip().lower()
    with _recipe_lock:
        recipes = load_recipes()
        if name not in recipes:
            return False
        del recipes[name]
        _store_recipes(recipes)
    return True


def hook_recipe_name(title, app, hook, recipes):
    """A recipe name from a hook's plain title: the title in snake case, with a short tag of the hook when another one has it."""
    for existing in recipes.values():
        if existing.get("app") == app and existing.get("hook") == hook:
            return existing["name"]
    slug = re.sub(r"[^a-z0-9]+", "_", str(title or "").lower()).strip("_")
    if not slug or not slug[0].isalpha():
        slug = "hook_" + slug
    slug = slug[:48].rstrip("_")
    if len(slug) < 2:
        slug = "hook"
    if slug in BUILTINS or slug in recipes:
        tag = hashlib.sha1(f"{app}|{hook}".encode()).hexdigest()[:6]
        slug = f"{slug[:41].rstrip('_')}_{tag}"
    return slug


def save_hook_recipe(body, now=None):
    """What POST /v1/phone/recipes does: one hook of an app saved as a recipe named after its plain title."""
    if not isinstance(body, dict):
        raise CommandError("the body must be an object")
    title = _text(body.get("title"), 120)
    hook = str(body.get("hook") or "").strip()
    if not title or not hook:
        raise CommandError("a hook recipe needs the hook's id and its title")
    if len(hook) > 300:
        raise CommandError("the hook's id is too long to save")
    app = str(body.get("app") or "").strip()
    with _recipe_lock:
        name = hook_recipe_name(title, app, hook, load_recipes())
        recipe = clean_recipe({"name": name, "app": app, "description": title, "params": body.get("params") or [],
                               "intent": body.get("intent"), "hook": hook})
        return _write_recipe(recipe, now)


def hook_recipes(app=None):
    """The recipes that came from a hook row: name, app, hook id and title."""
    rows = [r for r in load_recipes().values() if r.get("hook") and (not app or r.get("app") == app)]
    return [{"name": r["name"], "app": r.get("app"), "hook": r["hook"], "description": r.get("description")}
            for r in sorted(rows, key=lambda r: (r.get("app", ""), r["name"]))]


def expand(command, args=None):
    """A built-in or a recipe by name, with its arguments, as a checked intent spec."""
    name = str(command or "").strip().lower()
    args = args if isinstance(args, dict) else {}
    if name in BUILTINS:
        return validate_spec(BUILTINS[name]["build"](args))
    recipe = load_recipes().get(name)
    if recipe is None:
        raise CommandError(f"no command or recipe named {name or 'that'}; phone_recipes lists the recipes")
    missing = [p for p in recipe.get("params") or [] if args.get(p) is None]
    if missing:
        raise CommandError(f"{name} needs {', '.join(missing)}")
    spec = substitute(json.loads(json.dumps(recipe["intent"])), args)
    spec.setdefault("label", recipe.get("description") or name)
    return validate_spec(spec)


def parse_request(body):
    """What POST /v1/phone/commands asks for: the spec to send and how long to wait."""
    if not isinstance(body, dict):
        raise CommandError("the body must be an object")
    if body.get("intent") is not None:
        if body.get("command"):
            raise CommandError("give a command or an intent, not both")
        spec = validate_spec(body["intent"])
    elif body.get("command"):
        args = body.get("args")
        if args is not None and not isinstance(args, dict):
            raise CommandError("args must be an object")
        spec = expand(body["command"], args)
    else:
        raise CommandError("give a command with its args, or an intent")
    wait = body.get("wait", WAIT_DEFAULT_S)
    if isinstance(wait, bool) or not isinstance(wait, (int, float)) or not math.isfinite(wait):
        raise CommandError("wait must be a number of seconds")
    return spec, max(0.0, min(float(wait), WAIT_MAX_S))


class Commands:
    """Commands waiting for the phone, in the hub process only."""

    def __init__(self):
        self.items = {}
        self.lock = threading.Lock()

    def add(self, spec, now=None):
        now = time.time() if now is None else now
        ttl = CALL_TTL_S if spec.get("op") in QUICK_OPS else COMMAND_TTL_S
        record = {"id": uuid.uuid4().hex, "spec": spec, "created": now, "expires": now + ttl,
                  "claimed": None, "claimed_by": None, "state": "pending", "detail": "", "waiters": []}
        with self.lock:
            self.prune(now)
            self.items[record["id"]] = record
        return record

    def prune(self, now):
        for key in [k for k, r in self.items.items() if now > r["expires"] + KEEP_FINISHED_S]:
            del self.items[key]

    def get(self, command_id):
        return self.items.get(str(command_id or ""))

    def pending(self, now=None):
        now = time.time() if now is None else now
        with self.lock:
            self.prune(now)
            rows = [r for r in self.items.values() if r["state"] == "pending" and r["claimed"] is None and now <= r["expires"]]
        return [{"id": r["id"], "spec": r["spec"], "created": r["created"], "expires": r["expires"]}
                for r in sorted(rows, key=lambda r: r["created"])]

    def claim(self, command_id, device=None, now=None):
        """The spec for the first claimer; LookupError when unknown or expired, PermissionError when taken."""
        now = time.time() if now is None else now
        with self.lock:
            record = self.get(command_id)
            if record is None or (record["claimed"] is None and now > record["expires"]):
                raise LookupError(command_id)
            if record["claimed"] is not None or record["state"] != "pending":
                raise PermissionError(command_id)
            record["claimed"] = now
            record["claimed_by"] = _text(device, 60)
        return record["spec"]

    def finish(self, command_id, ok, detail="", now=None):
        now = time.time() if now is None else now
        with self.lock:
            record = self.get(command_id)
            if record is None or (record["claimed"] is None and now > record["expires"]):
                raise LookupError(command_id)
            if record["state"] != "pending":
                raise PermissionError(command_id)
            record["state"] = "done" if ok else "failed"
            record["detail"] = _text(detail, DETAIL_CHARS) or ""
            record["finished"] = now
            waiters = list(record["waiters"])
        for loop, event in waiters:
            try:
                loop.call_soon_threadsafe(event.set)
            except RuntimeError:
                pass
        return record

    async def wait(self, command_id, seconds):
        record = self.get(command_id)
        if record is None or seconds <= 0:
            return record
        event = asyncio.Event()
        waiter = (asyncio.get_running_loop(), event)
        with self.lock:
            if record["state"] != "pending":
                return record
            record["waiters"].append(waiter)
        try:
            await asyncio.wait_for(event.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass
        finally:
            with self.lock:
                if waiter in record["waiters"]:
                    record["waiters"].remove(waiter)
        return record

    def answer(self, record, now=None):
        now = time.time() if now is None else now
        state = record["state"]
        detail = record["detail"]
        if state == "pending" and now > record["expires"]:
            state = "expired"
            detail = detail or ("the phone took it and never said how it went" if record["claimed"] else "no phone picked it up in time")
        elif state == "pending":
            detail = "the phone took it and has not said how it went" if record["claimed"] else "waiting for the phone to pick it up"
        return {"id": record["id"], "state": state, "detail": detail, "spec": record["spec"],
                "claimed": record["claimed"] is not None, "expires": record["expires"]}


queue = Commands()


async def send(spec, wait=SEND_WAIT_S, checked=False):
    """Queues a spec for the phone, tells it over the event stream, and waits for its answer."""
    from ... import events

    record = queue.add(spec if checked else validate_spec(spec))
    events.publish({"kind": "phone_command", "id": record["id"], "spec": record["spec"], "expires": record["expires"]})
    return queue.answer(await queue.wait(record["id"], wait))


def command_line(answer):
    """The hub's answer to a command, as one line for Diablo."""
    spec = answer.get("spec") or {}
    label = spec.get("label") or "the command"
    detail = str(answer.get("detail") or "").strip().rstrip(".")
    state = answer.get("state")
    if state == "done":
        return f"Started on his phone: {label}." + (f" The phone said: {detail}." if detail else "")
    if state == "failed" and spec.get("op") == "call":
        if detail.startswith("unknown op"):
            return "Nobody was called: Diablo next on his phone is too old for calls by name and needs its update."
        return f"Nobody was called ({label}): {detail or 'no reason given'}."
    if state == "failed":
        return f"His phone could not run it ({label}): {detail or 'no reason given'}."
    if state == "expired":
        return f"Nothing ran: {detail or 'no phone picked it up in time'}."
    if spec.get("op") == "call":
        if answer.get("claimed"):
            return f"His phone took the call ({label}) but has not said yet whether it rang; do not send it again."
        return (f"Not called yet ({label}): his phone has not picked it up, it may be asleep or offline. It is dropped "
                f"{CALL_TTL_S} s after it was sent so it never rings late; do not send it again before then.")
    if answer.get("claimed"):
        return f"His phone took it ({label}) but has not said yet whether it worked."
    if spec.get("op") in QUICK_OPS:
        return (f"Sent ({label}), but the phone has not picked it up yet; it may be asleep or offline. "
                f"It is dropped {CALL_TTL_S} s after it was sent.")
    return (f"Sent ({label}), but the phone has not picked it up yet; it may be asleep or offline. "
            f"It stays queued for {COMMAND_TTL_S // 60} min.")


def send_command(body, post=None):
    """Through the hub's POST /v1/phone/commands, which holds the queue, from any process."""
    import httpx

    from ... import devices
    from ...config import get_config

    post = post or httpx.post
    token = str(get_config().get("hub_token") or "")
    wait = WAIT_DEFAULT_S
    try:
        response = post(f"{devices.public_url()}/v1/phone/commands", headers={"X-Diablo-Token": token},
                        json=dict(body, wait=wait), timeout=wait + 10)
    except httpx.HTTPError as error:
        return f"The hub did not answer, so nothing was sent to his phone: {error}"
    if response.status_code == 400:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = response.text[:300]
        return f"Not sent: {detail}"
    if response.status_code != 200:
        return f"The hub refused the command ({response.status_code}): {response.text[:200]}"
    try:
        return command_line(response.json())
    except ValueError:
        return "The hub answered something unreadable; the command may or may not have run."


def recipes_text(app=None):
    recipes = load_recipes()
    wanted = str(app or "").strip().lower()
    rows = [r for r in recipes.values() if not wanted or wanted in r.get("app", "").lower() or wanted in r["name"]]
    builtins = "Built-in commands: " + "; ".join(f"{name}({meta['args']})" for name, meta in BUILTINS.items()) + "."
    if not rows:
        return builtins + ("\nNo saved recipes" + (f" for {app}" if wanted else "") + " yet.")
    lines = [builtins, f"Saved recipes ({len(rows)}):"]
    for r in sorted(rows, key=lambda r: (r.get("app", ""), r["name"])):
        params = ", ".join(r.get("params") or []) or "none"
        lines.append(f"- {r['name']} ({r.get('app')}): {r.get('description')} Params: {params}. Intent: "
                     + json.dumps(r.get("intent"), separators=(",", ":")))
    return "\n".join(lines)


def hooks_path():
    return folder() / HOOKS_FILE


def _gunzip(data, cap):
    import zlib

    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        out = inflater.decompress(data, cap + 1)
    except zlib.error as error:
        raise HooksError(400, f"the gzip body is broken: {error}")
    if len(out) > cap or inflater.unconsumed_tail:
        raise HooksError(413, f"the audit is over {cap // (1024 * 1024)} MB unpacked")
    return out


def store_hooks(raw, gzipped=False, now=None):
    """Keeps an uploaded audit, gzipped, and answers how many apps it holds."""
    now = time.time() if now is None else now
    if not raw:
        raise HooksError(400, "the audit is empty")
    if len(raw) > HOOKS_GZIP_BYTES and (gzipped or raw[:2] == b"\x1f\x8b"):
        raise HooksError(413, "the audit is over 8 MB packed")
    if gzipped or raw[:2] == b"\x1f\x8b":
        raw = _gunzip(raw, HOOKS_JSON_BYTES)
    elif len(raw) > HOOKS_JSON_BYTES:
        raise HooksError(413, "the audit is over 64 MB")
    try:
        audit = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HooksError(400, "the audit must be JSON")
    if not isinstance(audit, dict) or not isinstance(audit.get("apps"), list):
        raise HooksError(400, "the audit must be an object with an apps list")
    audit["apps"] = [app for app in audit["apps"] if isinstance(app, dict) and isinstance(app.get("package"), str)]
    audit["uploaded"] = now
    write_atomic(hooks_path(), gzip.compress(json.dumps(audit, separators=(",", ":")).encode(), 6))
    settings.set_setting(HOOKS_AT, str(now))
    _hooks_cache.clear()
    return len(audit["apps"])


_hooks_cache = {}


def load_hooks():
    path = hooks_path()
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    if _hooks_cache.get("stamp") == stamp:
        return _hooks_cache["audit"]
    try:
        audit = json.loads(gzip.decompress(path.read_bytes()))
    except (OSError, ValueError, EOFError):
        return None
    _hooks_cache.clear()
    _hooks_cache.update(stamp=stamp, audit=audit)
    return audit


def _list(value):
    return value if isinstance(value, list) else []


def _links(app):
    schemes, hosts = [], []
    for kind in ("activities", "receivers", "services"):
        for component in _list(app.get(kind)):
            if not isinstance(component, dict):
                continue
            for flt in _list(component.get("filters")):
                for data in _list(flt.get("data") if isinstance(flt, dict) else None):
                    if not isinstance(data, dict):
                        continue
                    if data.get("scheme") and data["scheme"] not in schemes:
                        schemes.append(str(data["scheme"]))
                    if data.get("host") and data["host"] not in hosts:
                        hosts.append(str(data["host"]))
    return schemes, hosts


def _summary(app, cap=10):
    row = {"package": app.get("package"), "label": app.get("label")}
    if app.get("system"):
        row["system"] = True
    if app.get("launchable") is False:
        row["launchable"] = False
    for kind in KINDS + ("shortcuts", "capabilities"):
        count = len(_list(app.get(kind)))
        if count:
            row[kind] = count
    schemes, hosts = _links(app)
    if schemes:
        row["schemes"] = schemes[:cap] + ([f"+{len(schemes) - cap} more"] if len(schemes) > cap else [])
    if hosts:
        row["hosts"] = hosts[:cap] + ([f"+{len(hosts) - cap} more"] if len(hosts) > cap else [])
    return row


def _hooked(app):
    return any(_list(app.get(kind)) for kind in KINDS + ("shortcuts", "capabilities"))


def _size(value):
    return len(json.dumps(value, separators=(",", ":")))


def overview(audit):
    apps = sorted(_list(audit.get("apps")), key=lambda a: (bool(a.get("system")), str(a.get("label") or a.get("package")).lower()))
    head = {"generated": audit.get("generated"), "uploaded": audit.get("uploaded"), "device": audit.get("device"),
            "sdk": audit.get("sdk"), "apps_total": len(apps)}
    rows = [_summary(app) for app in apps]
    out = dict(head, apps=rows)
    if _size(out) <= OVERVIEW_BYTES:
        return out
    rows = [_summary(app, 3) for app in apps if not app.get("system") or _hooked(app)]
    left = len(apps) - len(rows)
    out = dict(head, apps=rows)
    while rows and _size(out) > OVERVIEW_BYTES:
        rows.pop()
        left += 1
        out = dict(head, apps=rows)
    out["note"] = (f"cut to stay small: {left} apps left out, system apps without hooks first. "
                   "Ask phone_hooks with app or query to see the rest.")
    return out


def find_apps(audit, wanted):
    wanted = str(wanted or "").strip().lower()
    apps = [a for a in _list(audit.get("apps")) if isinstance(a, dict)]
    exact = [a for a in apps if str(a.get("package") or "").lower() == wanted]
    if exact:
        return exact
    return [a for a in apps if wanted in str(a.get("package") or "").lower() or wanted in str(a.get("label") or "").lower()]


def _trim_lists(node, cap):
    if isinstance(node, list):
        kept = [_trim_lists(v, cap) for v in node[:cap]]
        if len(node) > cap:
            kept.append(f"+{len(node) - cap} more")
        return kept
    if isinstance(node, dict):
        return {k: _trim_lists(v, cap) for k, v in node.items()}
    return node


def trim_app(app):
    """The whole app when it fits; else every component kept and its long lists cut."""
    if _size(app) <= APP_BYTES:
        return app
    for cap in (12, 6, 3, 1):
        trimmed = dict(app)
        for kind in KINDS:
            trimmed[kind] = [dict(c, filters=_trim_lists(c.get("filters"), cap)) if isinstance(c, dict) else c
                             for c in _list(app.get(kind))]
        for kind in ("shortcuts", "capabilities"):
            trimmed[kind] = _trim_lists(_list(app.get(kind)), max(cap * 4, 8))
        trimmed["trimmed"] = f"long lists cut to {cap} items to stay under {APP_BYTES // 1024} KB"
        if _size(trimmed) <= APP_BYTES:
            return trimmed
    bare = dict(app)
    for kind in KINDS:
        bare[kind] = [{"name": c.get("name"), "permission": c.get("permission"), "filters": len(_list(c.get("filters")))}
                      for c in _list(app.get(kind)) if isinstance(c, dict)]
    for kind in ("shortcuts", "capabilities"):
        bare[kind] = [{k: s.get(k) for k in ("id", "name", "label")} for s in _list(app.get(kind)) if isinstance(s, dict)]
    bare["trimmed"] = "filters left out to stay small; ask phone_hooks with query to see the filters of one component"
    return bare


def _hits(value, needle):
    if isinstance(value, str):
        return needle in value.lower()
    if isinstance(value, dict):
        return any(_hits(v, needle) for v in value.values())
    if isinstance(value, list):
        return any(_hits(v, needle) for v in value)
    return False


def _component_hit(component, needle):
    if needle in str(component.get("name") or "").lower() or needle in str(component.get("authority") or "").lower():
        return True
    for flt in _list(component.get("filters")):
        if not isinstance(flt, dict):
            continue
        if _hits(flt.get("actions"), needle) or _hits(flt.get("categories"), needle) or _hits(flt.get("data"), needle):
            return True
    return False


def search(audit, query, apps=None, limit=QUERY_LIMIT):
    needle = str(query or "").strip().lower()
    found = []
    total = 0
    for app in apps if apps is not None else _list(audit.get("apps")):
        if not isinstance(app, dict):
            continue
        where = {"package": app.get("package"), "label": app.get("label")}
        for kind in KINDS:
            for component in _list(app.get(kind)):
                if isinstance(component, dict) and _component_hit(component, needle):
                    total += 1
                    if len(found) < limit:
                        found.append(dict(where, kind=kind[:-1] if kind != "activities" else "activity",
                                          component=_trim_lists(component, 8)))
        for shortcut in _list(app.get("shortcuts")):
            if isinstance(shortcut, dict) and _hits({k: shortcut.get(k) for k in ("id", "label", "long_label", "intents")}, needle):
                total += 1
                if len(found) < limit:
                    found.append(dict(where, kind="shortcut", shortcut=_trim_lists(shortcut, 8)))
        for capability in _list(app.get("capabilities")):
            if isinstance(capability, dict) and _hits(capability.get("name"), needle):
                total += 1
                if len(found) < limit:
                    found.append(dict(where, kind="capability", capability=_trim_lists(capability, 8)))
    out = {"query": query, "matches": found, "total": total}
    if total > len(found):
        out["note"] = f"showing {len(found)} of {total}; narrow it with app or a longer query"
    return out


def hooks_view(app=None, query=None, limit=None, full=False):
    """The latest audit as the tool and GET /v1/phone/hooks give it: overview, one app, or matches."""
    audit = load_hooks()
    if audit is None:
        return {"error": NO_HOOKS}
    if full:
        return audit
    try:
        limit = max(1, min(int(limit or QUERY_LIMIT), QUERY_MAX))
    except (TypeError, ValueError):
        limit = QUERY_LIMIT
    apps = None
    if app:
        apps = find_apps(audit, app)
        if not apps:
            return {"error": f"no app matching {app!r} in the audit", "generated": audit.get("generated")}
        if not query:
            if len(apps) > 1:
                return {"matches": [{"package": a.get("package"), "label": a.get("label")} for a in apps[:limit]],
                        "note": "more than one app matches; ask again with the package"}
            return dict(trim_app(apps[0]), generated=audit.get("generated"))
    if query:
        return dict(search(audit, query, apps, limit), generated=audit.get("generated"))
    return overview(audit)


TOOLS = owner.fill_all([
    {
        "name": "phone_trip",
        "description": (
            "{owner}'s trip in Google Maps on his phone right now, read from Maps' navigation notification: where "
            "to, when he arrives, how long and how far is left, his next turn, and how fresh that is; or that no "
            "trip runs and when the last one ended. Use it for \"when do I arrive\", \"how long left\", \"how far "
            "is it\", \"what's my next turn\"."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "phone_command",
        "description": (
            "Make {owner}'s phone do something by firing an Android intent there, and say how it went. Built-ins: "
            "navigate {place, mode?: drive|walk|bike|transit|two_wheeler} starts Google Maps navigation and "
            "replaces any trip that runs, so it is also how to change his trip or destination; route {destination, "
            "stops?: [places], origin?, mode?} navigates with stops on the way; alarm {hour, minute, label?, days?: "
            "[1..7, Sunday 1]}; timer {seconds, label?}; open_url {url} (https or any deep link); open_app {package}; "
            "call {name} looks the name up in the contacts on his phone, spelled any way, and places the call "
            "when one contact and number fits; when several fit it calls nobody and lists them with their numbers: ask "
            "him which with ask_user, then call {name, number} with the pick. Use call {name} for every \"call X\", "
            "never a contacts search; call {number} alone opens the dialer with the number, he presses call; message {number, text?} opens a text "
            "draft; media {key: play_pause|play|pause|next|previous|stop}. A saved recipe runs by its name with its "
            "params in args. Anything else: pass a whole intent spec in intent ({op: activity|broadcast|service|"
            "media_key|call, action?, data?, type?, package?, component?, categories?, flags?, extras?, key?, "
            "name? and number? for call, label}). For an app the built-ins do not cover, read its hooks with phone_hooks (deep "
            "links, exported components, shortcuts) and save a recipe with phone_recipe_save."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "a built-in or a saved recipe's name"},
                "args": {"type": "object", "description": "the command's arguments"},
                "intent": {"type": "object", "description": "a whole intent spec instead of a command"},
            },
        },
    },
    {
        "name": "phone_recipe_save",
        "description": (
            "Save a named intent template for phone_command, so an app on {owner}'s phone gets a new action with "
            "no app update. Find the app's deep links and exported components with phone_hooks first. intent is a "
            "spec as phone_command takes it, with {param} placeholders in its text fields; a placeholder inside "
            "data is URL-encoded, elsewhere it goes in as given. Saving a name again replaces it."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "lower case with underscores, like spotify_search"},
                "app": {"type": "string", "description": "the app's package, like com.example.music"},
                "description": {"type": "string", "description": "what it does, in a line"},
                "params": {"type": "array", "items": {"type": "string"}},
                "intent": {"type": "object"},
            },
            "required": ["name", "app", "description", "intent"],
        },
    },
    {
        "name": "phone_recipes",
        "description": "List phone_command's built-ins and the recipes saved for apps on {owner}'s phone, with their params and intents. app filters by package.",
        "inputSchema": {"type": "object", "properties": {"app": {"type": "string"}}},
    },
    {
        "name": "phone_recipe_forget",
        "description": "Remove a saved phone_command recipe by name.",
        "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
    },
    {
        "name": "phone_hooks",
        "description": (
            "The latest audit {owner}'s phone uploaded of every installed app's deep links, exported activities, "
            "services, receivers and providers, shortcuts and App Actions, as JSON. No arguments: an overview of "
            "every app with its counts and link schemes and hosts. app (package or part of its name): that app in "
            "full. query: matching components, links, shortcuts and capabilities across apps. Use it to read what "
            "an app offers, to suggest ideas, and to build phone_command recipes. When {owner} asks for an app to be added to you, read its hooks here and save recipes for them; that never needs an app change. Only when a hook cannot be reached by a plain intent (a bound service, a special permission, a result you must read back) say so and hand the app change to a T3 thread."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "app": {"type": "string"},
                "query": {"type": "string", "description": "words to match in actions, schemes, hosts, paths, names and labels"},
                "limit": {"type": "integer"},
            },
        },
    },
])


def call(name, arguments):
    arguments = arguments or {}
    if name == "phone_trip":
        return trip_line()
    if name == "phone_command":
        body = {key: arguments[key] for key in ("command", "args", "intent") if arguments.get(key) is not None}
        if not body.get("command") and not body.get("intent"):
            return "Give a command with its args, or an intent."
        return send_command(body)
    if name == "phone_recipe_save":
        try:
            recipe, replaced = save_recipe(arguments)
        except CommandError as error:
            return f"Not saved: {error}"
        return f"{'Replaced' if replaced else 'Saved'} {recipe['name']} for {recipe['app']}; run it with phone_command."
    if name == "phone_recipes":
        return recipes_text(arguments.get("app"))
    if name == "phone_recipe_forget":
        return "Forgotten." if forget_recipe(arguments.get("name")) else "No recipe by that name."
    if name == "phone_hooks":
        view = hooks_view(arguments.get("app"), arguments.get("query"), arguments.get("limit"))
        return json.dumps(view, separators=(",", ":"), ensure_ascii=False)
    raise LookupError(name)

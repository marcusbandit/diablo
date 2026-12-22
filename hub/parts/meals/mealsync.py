"""The meal log and Health Connect, both ways: docs/meals.md, "Google Health".

Google Health shows the food other apps keep in Health Connect and keeps its own there, and only the phone
can reach it. So the hub decides and the phone carries:

Out: every meal logged here has a row in meal_out with a version, raised whenever what the phone should write
changes, and kept as gone when the meal is removed. The phone posts the last version it wrote to
POST /v1/health/meals and gets what came after it, so a change made while it was offline waits by itself,
and asking again from zero only writes the same records over themselves. The log is compared with meal_out on
each ask, so no writer of meals, in whichever process, has to remember to report a change.

In: nutrition records of other apps arrive with the rest at POST /v1/health/records. Each becomes a meal of
its own with detail.health, linked by the record's id in meal_in, and follows it when it changes or goes. The
link outlives a meal he removes here, so it does not come back. An entry he corrected here is his from then
on: the other app no longer changes or removes it. Nothing is estimated for these and no model sees them to
sort them.

The phone never sends the records it wrote itself, and meals that came in never go out, so nothing goes round.
A copy of one of our own records under another app's name is known by its exact second, name and calories and
left alone. Anything less certain is kept twice and flagged (meals.twins).
"""

import asyncio
import datetime as dt
import hashlib
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from ... import db, events, loops, parts, settings
from . import entries, meals

log_ = logging.getLogger(__name__)

LIMIT = 200
CATCH_UP_S = 6 * 3600
STATE = "meals.health"
SALT_PER_SODIUM = 2.5
WATER_KCAL = 20
MAX_WATER_L = 5
LONG_S = 12 * 3600
ECHO_S = 1.0
TYPE_HOUR = {"breakfast": 8, "lunch": 12, "dinner": 18, "snack": 15}
FILLING = ("breakfast", "lunch", "dinner")

NUTRIENTS = (
    ("protein_g", "protein_g", 1),
    ("carbs_g", "carbs_g", 1),
    ("fat_g", "fat_g", 1),
    ("saturated_fat_g", "saturated_fat_g", 1),
    ("fibre_g", "fiber_g", 1),
    ("sugar_g", "sugar_g", 1),
    ("salt_g", "sodium_g", 1 / SALT_PER_SODIUM),
    ("calcium_mg", "calcium_g", 0.001),
    ("iron_mg", "iron_g", 0.001),
    ("potassium_mg", "potassium_g", 0.001),
    ("vitamin_c_mg", "vitamin_c_g", 0.001),
)

APPS = {
    "com.fitbit.FitbitMobile": "Google Health",
    "com.google.android.apps.fitness": "Google Fit",
    "com.google.android.apps.healthdata": "Health Connect",
    "com.myfitnesspal.android": "MyFitnessPal",
    "com.cronometer.android.gold": "Cronometer",
    "com.sec.android.app.shealth": "Samsung Health",
    "com.lifesum.android": "Lifesum",
    "com.sillens.shapeupclub": "Lifesum",
    "com.yazio.android": "Yazio",
}

VOLUME_RE = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(ml|cl|dl|l|lit(?:er|re)s?)\b", re.IGNORECASE)
LITRES = {"ml": 0.001, "cl": 0.01, "dl": 0.1}
COUNT_RE = re.compile(r"\b(?:\d+\s*[x×]|[x×]\s*\d+|two|three|four|five|six|half|to|tre|fire|halv)\b|^\s*\d+\s+(?!ml|cl|dl|l\b|lit)",
                      re.IGNORECASE)


turn = threading.Lock()
"""Held while records and the meals they stand for change together, so a catch-up never brings back a record
deleted meanwhile."""


class SyncError(ValueError):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:32]


def meal_type(kind, ts):
    """Health Connect's meal type: a snack or a drink is a snack, a meal goes by the hour he had it."""
    if kind != entries.MEAL:
        return "snack"
    hour = dt.datetime.fromtimestamp(ts).hour
    return "breakfast" if 4 <= hour < 11 else "lunch" if 11 <= hour < 16 else "dinner"


def water(meal):
    """Litres of water in an entry that is one plain drink with its volume said, like "500 ml water"."""
    if meal["kind"] != entries.DRINK or meal["kcal"] is None or meal["kcal"] > WATER_KCAL:
        return None
    found = VOLUME_RE.findall(meal["text"])
    named = entries.parts_of(VOLUME_RE.sub(" ", meal["text"]))
    if len(found) != 1 or len(named) != 1 or not entries.is_drink(named[0]) or COUNT_RE.search(meal["text"]):
        return None
    litres = float(found[0][0].replace(",", ".")) * LITRES.get(found[0][1].lower(), 1)
    return round(litres, 3) if 0 < litres <= MAX_WATER_L else None


def outgoing(row):
    """What the phone writes for a meal, only what the log knows, or None for one that came from another app."""
    if entries.imported(row):
        return None
    meal = entries.shape(row)
    out = {"ts": round(meal["ts"], 3), "name": meal["what"], "meal": meal_type(meal["kind"], meal["ts"])}
    if meal["kcal"] is not None:
        out["kcal"] = meal["kcal"]
    held = meal["nutrients"] or {}
    nutrients = {theirs: round(held[ours] * factor, 6) for ours, theirs, factor in NUTRIENTS if held.get(ours) is not None}
    if nutrients:
        out["nutrients"] = nutrients
    litres = water(meal)
    if litres:
        out["water_l"] = litres
    return out


def describe(row):
    out = outgoing(row)
    return None if out is None else (digest(out), "water_l" in out)


def _state():
    try:
        kept = json.loads(settings.get(STATE) or "{}")
    except ValueError:
        kept = {}
    return kept if isinstance(kept, dict) else {}


def _whole(value, name):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < 2 ** 62:
        raise SyncError(f"{name} must be a whole number")
    return value


def changes(body, now=None):
    """One ask from the phone: after is the last version it wrote, the answer is what came next. held is how
    many of our records Health Connect holds, counted by the phone once nothing was left to write."""
    now = time.time() if now is None else now
    if not isinstance(body, dict):
        raise SyncError("the body must be an object")
    after = _whole(body.get("after", 0), "after")
    held = body.get("held")
    back_up(now)
    meals.store.refresh_meal_out(describe, now)
    rows = meals.store.meal_out(after, LIMIT + 1)
    out = []
    for row in rows[:LIMIT]:
        change = {"id": row["meal_id"], "v": row["v"]}
        wanted = outgoing(row["meal"]) if row["meal"] and not row["gone"] else None
        if wanted is None:
            change["gone"] = True
        else:
            change.update(wanted)
        if row["water"] and (wanted is None or "water_l" not in wanted):
            change["no_water"] = True
        out.append(change)
    state = dict(_state(), cursor=after, at=now)
    if held is not None:
        state["held"] = _whole(held, "held")
    settings.set_setting(STATE, json.dumps(state))
    return {"changes": out, "cursor": out[-1]["v"] if out else after, "more": len(rows) > LIMIT}


def app_name(origin):
    if origin in APPS:
        return APPS[origin]
    parts = [p for p in str(origin or "").split(".") if p not in ("com", "org", "net", "io", "app", "android", "mobile")]
    return parts[0].capitalize() if parts else "Health Connect"


def eaten_at(record, now):
    """When it was eaten. Some apps know only the date, or write a day's food as one record: an entry at
    exactly midnight gets the hour its meal type suggests and one over half a day its middle, so both count
    for the day they belong to."""
    start, end = record["start"], record["end"]
    if end - start >= LONG_S:
        return max(start, min((start + end) / 2, now))
    zone = dt.timezone(dt.timedelta(seconds=record["off"])) if record.get("off") is not None else None
    local = dt.datetime.fromtimestamp(start, zone)
    if (local.hour, local.minute, local.second) != (0, 0, 0):
        return start
    hour = TYPE_HOUR.get(record["data"].get("meal"), 12)
    return max(start, min(start + hour * 3600, now))


def incoming(record, now):
    """The meal a nutrition record stands for. What the record does not say stays unknown."""
    data = record["data"]
    listed = data.get("nutrients") if isinstance(data.get("nutrients"), dict) else {}
    kcal = meals._int(listed.get("energy_kcal"), 0, meals.MAX_AMOUNT)
    nutrients = meals.amounts({ours: listed[theirs] / factor for ours, theirs, factor in NUTRIENTS
                               if isinstance(listed.get(theirs), (int, float)) and not isinstance(listed[theirs], bool)})
    said = data.get("meal") if data.get("meal") in TYPE_HOUR else None
    name = entries.short(data.get("name"))
    what = name or (said or "food").capitalize()
    if name:
        kind = entries.judge(name, kcal=kcal)
        if said in FILLING and kind != entries.DRINK:
            kind = entries.MEAL
        elif said == "snack" and kind == entries.MEAL:
            kind = entries.SNACK
    else:
        kind = entries.SNACK if said == "snack" or said is None and kcal is not None and kcal < entries.SMALL_KCAL else entries.MEAL
    food = meals.item({"name": what, "kcal": kcal, "n": nutrients})
    detail = {"what": what, "items": [food] if food else [], "estimated": False, "from": "health", "kind": kind, "kind_by": "health",
              "health": {"id": record["id"], "app": app_name(record.get("origin")), "start": record["start"],
                         "end": record["end"], **({"meal": said} if said else {})}}
    if nutrients:
        detail["nutrients"] = nutrients
    return {"ts": eaten_at(record, now), "text": what, "kcal": kcal, "detail": detail, "source": "health", "created": now}


def his_now(row):
    """Whether he changed the foods of an entry from another app here."""
    return bool(row["detail"].get("edited") or row["detail"].get("estimated"))


def echo(made, record):
    """Whether a record is one of our own come back under another app's name."""
    for row in meals.store.meals(since=record["start"] - ECHO_S, until=record["start"] + ECHO_S):
        ours = outgoing(row)
        if ours and ours["name"].casefold() == made["detail"]["what"].casefold() and ours.get("kcal") == made["kcal"]:
            return True
    return False


def take(record, now=None):
    """One nutrition record of another app into the log. True when the log changed."""
    now = time.time() if now is None else now
    made = incoming(record, now)
    ours = echo(made, record)

    def build(row):
        if ours and row is None or row is not None and his_now(row):
            return None
        if row is not None:
            if row["detail"].get("settled"):
                made["detail"]["settled"] = True
            if row["detail"].get("kind_by") == "him":
                made["detail"].update(kind=row["detail"]["kind"], kind_by="him")
        return made

    seen = {key: record.get(key) for key in ("start", "end", "off", "origin", "data")}
    seen["at"] = round(made["ts"])
    return meals.store.import_meal(record["id"], digest(seen), build)


def drop(record_id):
    """A record deleted in the app it came from. True when the log changed."""
    def keep(row):
        return dict(row["detail"], health=dict(row["detail"]["health"], gone=True)) if his_now(row) else None

    return meals.store.drop_imported(record_id, keep)


def follow(records, deleted, now=None):
    """What one post from the phone means for the log. The records are stored by then, so one that fails here
    is taken in by the next catch_up. Only the open panels hear of it: nothing is said and nothing is sent."""
    changed = False
    for record_id in deleted:
        try:
            changed = drop(record_id) or changed
        except Exception as error:
            log_.error("a deleted Health Connect record did not reach the meal log: %s", type(error).__name__)
    food = [r for r in records if r["kind"] == "nutrition"]
    if food:
        back_up(now)
    for record in food:
        try:
            changed = take(record, now) or changed
        except Exception as error:
            log_.error("a nutrition record did not reach the meal log: %s", type(error).__name__)
    if changed:
        events.publish({"kind": "panel", "modules": [meals.ID, "today"]})
    return changed


def catch_up(now=None):
    """Takes in the nutrition the hub already holds. Running it again changes nothing."""
    with turn:
        health = parts.other("health", "store")
        return follow(health.health_records(["nutrition"]) if health else [], (), now)


def backup_file():
    return Path(db.path()).parent / "meals-before-health.json"


def back_up(now=None):
    """A copy of the whole meal log beside the database, made once, before the first meal goes either way."""
    target = backup_file()
    if target.exists():
        return target
    part = target.with_suffix(f".{os.getpid()}.{time.monotonic_ns()}.part")
    with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
        json.dump({"at": time.time() if now is None else now, "meals": meals.store.meals()}, handle)
    os.replace(part, target)
    return target


def status():
    state = _state()
    rows = [entries.shape(r) for r in meals.store.meals()]
    out = meals.store.meal_out_counts(state.get("cursor") or 0)
    return {
        "logged": sum(1 for m in rows if not m["app"]),
        "written": out["written"],
        "waiting": out["waiting"],
        "held": state.get("held"),
        "read": sum(1 for m in rows if m["app"]),
        "maybe_twice": len(meals.twins(rows)),
        "asked_at": state.get("at"),
        "now": time.time(),
    }


async def run():
    """The main hub's loop: the nutrition already stored at start, then anything a post left behind."""
    while True:
        try:
            await asyncio.to_thread(catch_up)
        except Exception as error:
            log_.warning("the meal log could not catch up with Health Connect: %s", type(error).__name__)
        if not await loops.rest(CATCH_UP_S):
            return

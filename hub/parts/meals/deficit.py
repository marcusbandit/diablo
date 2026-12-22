"""His calorie deficit over the finished days, and the weight change it suggests.

One summary for every place that says it: GET /v1/meals/days carries it as `pace` for the app and
health_status reads the same numbers out. It rests only on full days of the last four weeks, the ones
whose food log and burn are both whole, so a day without food logged is never a huge deficit. The
kilos are an estimate at 7,700 kcal a kilo and need no weight. A goal in kilos, a weight and a waist are
optional: he enters them by hand, and a weight from Health Connect counts the same.
"""

import time

from ... import clock, parts, settings
from . import store
from .mealdays import WINDOW, recent_days
from ...modules.common import Wrong

KCAL_PER_KG = 7700
ROUGH_DAYS = 14
WEEKS_MAX = 12
MONTHS_MAX = 24
WEEKS_PER_MONTH = 365.25 / 12 / 7
GOAL_MAX = 200
HAND = "hand"
MEASURES = {"weight": ("kg", "kg", 20, 400), "waist": ("cm", "cm", 40, 250)}
GOAL_KG = "weight.goal_kg"
GOAL_AT = "weight.goal_at"


def _kg(value):
    return f"{value:.1f}".removesuffix(".0")


def _number(value, low, high, name, unit="kg"):
    try:
        number = float(str(value).strip().replace(",", "."))
    except ValueError:
        raise Wrong(f"{name} must be a number in {unit}")
    if not low <= number <= high:
        raise Wrong(f"{name} must be between {_kg(low)} and {_kg(high)} {unit}")
    return round(number, 1)


def _empty(value):
    return value is None or not str(value).strip()


def checked_goal(kg):
    return None if _empty(kg) else _number(kg, 0.1, GOAL_MAX, "the goal")


def set_body(args, now=None):
    """What he changed of waist, weight and goal. All of it is checked before any of it is kept."""
    for kind in MEASURES:
        if kind in args:
            checked_measure(kind, args[kind])
    if "goal" in args:
        checked_goal(args["goal"])
    for kind in MEASURES:
        if kind in args:
            set_measure(kind, args[kind], now)
    if "goal" in args:
        set_goal(args["goal"], now)


def set_goal(kg, now=None):
    """How many kilos he wants to lose, counted from now. An empty one takes the goal away."""
    now = time.time() if now is None else now
    goal = checked_goal(kg)
    settings.set_setting(GOAL_KG, "" if goal is None else _kg(goal))
    settings.set_setting(GOAL_AT, "" if goal is None else str(now))
    return goal


def _health():
    """Where his weight and waist are kept, or None on a hub without his health data."""
    return parts.other("health", "store")


def checked_measure(kind, value):
    """The number he typed for a weight or waist, None for an emptied one, or Wrong saying what is wrong. Only a
    newest one he typed himself can be emptied: the phone's would come back with its next sync."""
    _field, unit, low, high = MEASURES[kind]
    if not _empty(value):
        return _number(value, low, high, f"the {kind}", unit)
    health = _health()
    newest = health.health_records([kind], limit=1) if health else []
    if newest and newest[0]["origin"] != HAND:
        raise Wrong(f"that {kind} came from your phone, so remove it there")
    return None


def set_measure(kind, value, now=None):
    """A weight or waist he typed, kept as a health record like the ones from Health Connect, one a day. An empty
    one takes the one he typed last away again."""
    now = time.time() if now is None else now
    number = checked_measure(kind, value)
    health = _health()
    if health is None:
        raise Wrong(f"this hub keeps no health data, so it cannot keep a {kind}")
    keep_days = parts.other("health", "healthdata").keep_days()
    if number is None:
        newest = [r["id"] for r in health.health_records([kind], limit=1)]
        health.put_health_records([], newest, received=now, keep_days=keep_days)
        return None
    field = MEASURES[kind][0]
    record = {"kind": kind, "id": f"{HAND}-{kind}-{clock.day_of(now).isoformat()}", "start": now, "end": now,
              "origin": HAND, "data": {field: number}}
    health.put_health_records([record], received=now, keep_days=keep_days)
    return number


def measured(kind, now):
    """Every weight or waist on record up to now, oldest first: {value, ts}."""
    field, _unit, low, high = MEASURES[kind]
    found = []
    health = _health()
    for row in reversed(health.health_records([kind], until=now) if health else []):
        value = row["data"].get(field)
        if isinstance(value, (int, float)) and low <= value <= high:
            found.append({"value": round(float(value), 1), "ts": row["start"]})
    return found


def latest(kind, now):
    """The newest one with its change since the first: {value, ts, change, since}, or None."""
    known = measured(kind, now)
    if not known:
        return None
    first, last = known[0], known[-1]
    change = round(last["value"] - first["value"], 1) if len(known) > 1 else None
    return dict(last, change=change, since=first["ts"] if len(known) > 1 else None)


def goal(known):
    """{kg, left}: what he set, less what the weights since then say is gone. It starts from the last weight of
    the day he set it or before, so a weight corrected that same day is still the start. Without one and a later
    one, all of it is left."""
    try:
        kg, at = float(settings.get(GOAL_KG) or 0), float(settings.get(GOAL_AT) or 0)
    except ValueError:
        return None
    if kg <= 0:
        return None
    start = next((w for w in reversed(known) if clock.day_of(w["ts"]) <= clock.day_of(at)), None) or (known[0] if known else None)
    lost = start["value"] - known[-1]["value"] if start else 0
    return {"kg": kg, "left": round(max(0.0, kg - lost), 1)}


def takes(kg, a_week):
    """How long kg takes at a_week lost: {n, unit}, in weeks, then months, then years; None when nothing is lost."""
    if kg <= 0 or a_week <= 0:
        return None
    weeks = kg / a_week
    if round(weeks) <= WEEKS_MAX:
        return {"n": max(1, round(weeks)), "unit": "week"}
    months = round(weeks / WEEKS_PER_MONTH)
    return {"n": months, "unit": "month"} if months <= MONTHS_MAX else {"n": round(months / 12), "unit": "year"}


def full(row):
    """A finished day whose food log and burn are both whole."""
    return row["state"] == "whole" and row["balance"] is not None


def energy(rows):
    """The mean of the full days: {days, eaten, burned, balance}, or None with none. balance is negative in a deficit."""
    used = [row for row in rows if full(row)]
    if not used:
        return None
    eaten = round(sum(row["kcal"] for row in used) / len(used))
    burned = round(sum(row["burned"]["kcal"] for row in used) / len(used))
    return {"days": len(used), "eaten": eaten, "burned": burned, "balance": eaten - burned}


def pace(rows, now=None):
    """The average over the full days of the last finished ones (mealdays.recent_days) and what it suggests.
    balance and kg_week are negative while he loses; both are None with no full day. incomplete counts the
    finished days since the log began that were left out."""
    now = time.time() if now is None else now
    oldest = store.first_meal()
    first = clock.day_of(oldest).isoformat() if oldest is not None else None
    logged = [row for row in rows if first is not None and row["day"] >= first]
    found = energy(logged) or {"days": 0, "eaten": None, "burned": None, "balance": None}
    a_week = (found["balance"] or 0) * 7 / KCAL_PER_KG
    aim = goal(measured("weight", now))
    if aim:
        aim["takes"] = takes(aim["left"], -a_week) if round(a_week, 1) < 0 else None
    return {**found, "window": WINDOW, "incomplete": len(logged) - found["days"], "rough": found["days"] < ROUGH_DAYS,
            "kcal_per_kg": KCAL_PER_KG, "kg_week": (round(a_week, 1) or 0.0) if found["days"] else None,
            "goal": aim, "weight": latest("weight", now), "waist": latest("waist", now)}


def way(balance):
    return "deficit" if balance < 0 else "surplus" if balance > 0 else "balance"


def takes_text(found):
    return f"about {found['n']} {found['unit']}{'s' * (found['n'] != 1)}"


def status_lines(now=None):
    """The finished days and the pace for health_status, in the app's own numbers."""
    now = time.time() if now is None else now
    found = pace(recent_days(now), now)
    aim = found["goal"]
    lines = []
    left_out = f"; {found['incomplete']} incomplete left out" if found["incomplete"] else ""
    if found["days"]:
        days = f"{found['days']} full day{'s' * (found['days'] != 1)}"
        lines.append(f"Finished days: on average a {way(found['balance'])} of {abs(found['balance'])} kcal a day (eaten "
                     f"{found['eaten']}, burned {found['burned']}) over {days} of the last {WINDOW}, today not counted{left_out}.")
        rough = ", only a rough guess with so few days" if found["rough"] else ""
        a_week = found["kg_week"]
        change = f"about {_kg(abs(a_week))} kg {'lost' if a_week < 0 else 'gained'} a week" if a_week else "his weight about steady"
        lines.append(f"Estimated pace at {KCAL_PER_KG} kcal a kilo: {change}{rough}.")
    elif found["incomplete"]:
        lines.append(f"Finished days: none of the last {WINDOW} has both food and burn logged in full, so there is no average or pace yet.")
    if aim:
        line = f"His goal: {_kg(aim['kg'])} kg to lose"
        if aim["left"] != aim["kg"]:
            line += f", {_kg(aim['left'])} kg left" if aim["left"] else ", reached"
        if aim["takes"]:
            line += f", {takes_text(aim['takes'])} at that pace"
        elif found["days"] and aim["left"]:
            line += ", not getting closer at that pace"
        lines.append(line + ".")
    for kind, (_field, unit, _low, _high) in MEASURES.items():
        last = found[kind]
        if last:
            line = f"Last {kind}: {_kg(last['value'])} {unit} on {clock.day_of(last['ts']).isoformat()}"
            if last["change"] is not None:
                line += f", {last['change']:+g} {unit} since {clock.day_of(last['since']).isoformat()}"
            lines.append(line + ".")
    return lines

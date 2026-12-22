"""One-off backfills for the creatine figures (docs/meals.md, Creatine). Both only look unless apply is true, both
can be run again and then change nothing: a day that has doses and an entry that was read are skipped.

doses(): for every day creatine was ticked or logged, a dose in ml as an estimate. The days are the answers
the tick log holds as yes (a later withdrawn answer cancels it) and the days of meals that name creatine. The
newest `recent` of them up to `until` get recent_doses, the earlier ones earlier_doses. Run from the hub's
directory, for example python3 -c "from hub import db; from hub.parts.meals import creatinefill; db.init('diablo.db');
print(creatinefill.doses('2026-01-31', 3, (6.5,), (5, 5), apply=True))" with invented values here.

food(): reads each entry's stored text and foods again with the model and adds the creatine of the food as a
nutrient, per food and in the entry's sum. An entry that has it already is skipped.
"""

import datetime as dt
import logging
import subprocess

from ... import clock, parts, think
from . import entries, meals

log = logging.getLogger(__name__)

SOURCE = "backfill"
BATCH = 30
FOOD_SYSTEM = (
    "You get entries from someone's food log, one per line: an id, what it was, and the foods in it, each with "
    "its weight. Give every id back with creatine_g: one number for each food listed, in the order listed, or "
    f"a single number for the whole entry when no foods are listed. {meals.CREATINE_RULE}"
)
FOOD_SCHEMA = {
    "type": "object",
    "properties": {"entries": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "creatine_g": {"type": "array", "items": {"type": "number"}}},
        "required": ["id", "creatine_g"],
    }}},
    "required": ["entries"],
}


def ticked_days():
    """The days the tick log ends on yes: the newest yes, no or withdrawn answer of a day decides."""
    checkins = parts.other("desktop", "checkins")
    last = {}
    for entry in sorted(checkins.creatine_log(days=100000) if checkins else (), key=lambda e: e.get("at") or 0):
        if entry.get("answer") in ("yes", "no", "withdrawn") and isinstance(entry.get("day"), str):
            last[entry["day"]] = entry["answer"]
    return {day for day, answer in last.items() if answer == "yes"}


def logged_days():
    """The days of meals that name creatine."""
    checkins = parts.other("desktop", "checkins")
    found = set()
    for row in meals.store.meals() if checkins else ():
        meal = entries.shape(row)
        if checkins.meal_has_creatine(meal):
            found.add(clock.day_of(meal["ts"]).isoformat())
    return found


def creatine_days(until=None):
    days = sorted(ticked_days() | logged_days())
    return [day for day in days if until is None or day <= until]


def noon(day):
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(12)).timestamp()


def doses(until, recent, recent_doses, earlier_doses, apply=False):
    """Fills in doses, in ml each, for the days creatine was ticked or logged up to and including until. Returns
    what it did: the days that got recent_doses, the days that got earlier_doses, and the days that had doses
    already. Nothing is written unless apply."""
    days = creatine_days(until)
    newest = days[max(len(days) - recent, 0):] if recent > 0 else []
    have = {d["day"] for d in meals.store.creatine_doses()}
    out = {"recent": [], "earlier": [], "had": [d for d in days if d in have], "applied": bool(apply)}
    for day in days:
        if day in have:
            continue
        which = "recent" if day in newest else "earlier"
        out[which].append(day)
        if apply:
            for ml in (recent_doses if which == "recent" else earlier_doses):
                meals.store.add_creatine_dose(day, noon(day), float(ml), SOURCE, estimated=True)
    out["filled"] = len(out["recent"]) + len(out["earlier"])
    return out


def entry_line(meal):
    foods = ", ".join(f"{f['name']} {f['grams']} g" if f.get("grams") else f["name"] for f in meal["items"])
    return f"{meal['id']}: {meal['what']}; foods: {foods}" if foods else f"{meal['id']}: {meal['what']} ({meal['text'] or meal['what']})"


def waiting():
    return [m for m in (entries.shape(row) for row in meals.store.meals()) if not has_creatine(m)]


def has_creatine(meal):
    return "creatine_g" in (meal["nutrients"] or {}) or any("creatine_g" in (f.get("n") or {}) for f in meal["items"])


def read(batch):
    """The model's creatine_g list for each entry of a batch, by id; an entry whose list does not match its foods is left out."""
    try:
        out = think.ask(FOOD_SYSTEM, "\n".join(entry_line(m) for m in batch), FOOD_SCHEMA, meals.MODEL, meals.EFFORT,
                            timeout=meals.ESTIMATE_TIMEOUT)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError):
        log.exception("the creatine of %s entries could not be read", len(batch))
        return {}
    got = {}
    for entry in (out or {}).get("entries") or ():
        if isinstance(entry, dict) and isinstance(entry.get("creatine_g"), list):
            got[entry.get("id")] = entry["creatine_g"]
    result = {}
    for meal in batch:
        found = got.get(meal["id"])
        want = len(meal["items"]) or 1
        if found is None or len(found) != want:
            continue
        values = [meals._amount(v, 2) for v in found]
        if None not in values:
            result[meal["id"]] = values
    return result


def store(meal_id, values):
    """Writes the creatine of an entry's foods into its stored detail, nothing else in it changes."""
    row = meals.store.meal(meal_id)
    if row is None:
        return False
    detail = dict(row["detail"] or {})
    items = [dict(item) for item in detail.get("items") or ()]
    if items and len(items) == len(values):
        for item, value in zip(items, values):
            item["n"] = dict(item.get("n") or {}, creatine_g=value)
        detail["items"] = items
    total = round(sum(values), 1)
    detail["nutrients"] = dict(detail.get("nutrients") or {}, creatine_g=total)
    detail["creatine_read"] = True
    return meals.store.update_meal(meal_id, row["kcal"], detail)


def food(apply=False, batch=BATCH):
    """Adds the food's creatine to every entry that has none. Returns how many entries it read and how many it could not."""
    todo = [m for m in waiting() if not meals.store.meal(m["id"])["detail"].get("creatine_read")]
    out = {"entries": len(todo), "read": 0, "missed": 0, "applied": bool(apply), "grams": 0.0}
    if not apply:
        return out
    for start in range(0, len(todo), batch):
        part = todo[start:start + batch]
        found = read(part)
        for meal in part:
            values = found.get(meal["id"])
            if values is None or not store(meal["id"], values):
                out["missed"] += 1
                continue
            out["read"] += 1
            out["grams"] = round(out["grams"] + sum(values), 1)
    return out

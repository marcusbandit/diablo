"""His daily target for everything the food log estimates: what it is, why, and how a day stands against it.

The one source for the Meals room (GET /v1/meals/days, /v1/meals/goal) and for meal_status, so the app and
both voices say the same numbers. A floor is reached, a ceiling is stayed under and a range is landed in.
A target is his own when he set one, else worked out here for what he is after: losing fat while building muscle.
All of them are estimates.

Where the figures come from:

- Calories: what he burns on an average day, less 200 to 500 kcal. Lean mass stops growing near 500 kcal
  a day under: Murphy and Koehler 2022, doi 10.1111/sms.14075.
- Protein: 120 g, a fair start while no weight is known. With one, 1.6 g a kilo, past which more protein added
  no muscle: Morton et al. 2018, doi 10.1136/bjsports-2017-097608.
- Carbohydrate 45 to 60 E%, fat 25 to 40 E%, saturated fat under 10 E%, fibre from 35 g, and calcium 950 mg,
  iron 9 mg, potassium 3500 mg and vitamin C 110 mg for a man of 25 to 50: Nordic Nutrition Recommendations
  2023, doi 10.6027/nord2023-003.
- Salt under 5 g: WHO, healthy diet fact sheet.
- Sugar: 90 g in 2,000 kcal, the reference intake for all sugars on EU food labels, Regulation (EU) 1169/2011,
  Annex XIII. The log estimates all sugar, fruit and milk included, so the 10 E% limits for free sugars do not fit it.
"""

import time

from ... import clock, parts, settings
from . import deficit, mealdays
from .entries import NUTRIENTS
from ...modules.common import Wrong

FLOOR, CEILING, RANGE = "floor", "ceiling", "range"
KCAL = "kcal"
CUT_MIN, CUT_MAX = 200, 500
KCAL_FLOOR = 1500
KCAL_REFERENCE = 2000
BURN_DAYS_MIN = 7
PROTEIN_G, PROTEIN_PER_KG, PROTEIN_RANGE = 120, 1.6, (90, 200)
SUGAR_PER_2000 = 90
KCAL_ROOM = 100
HIM, MEASURED, LOW_BURN, REFERENCE, WEIGHT, GUIDE = "him", "measured", "low_burn", "reference", "weight", "guide"
FOODS = 5
PROTEIN_FIRST = 0.25

NNR = {"name": "Nordic Nutrition Recommendations 2023", "url": "https://doi.org/10.6027/nord2023-003"}
WHO = {"name": "WHO, Healthy diet", "url": "https://www.who.int/news-room/fact-sheets/detail/healthy-diet"}
EU = {"name": "EU food label reference intakes", "url": "https://eur-lex.europa.eu/eli/reg/2011/1169/oj"}
CUT = {"name": "Murphy and Koehler, 2022", "url": "https://doi.org/10.1111/sms.14075"}
MUSCLE = {"name": "Morton et al., 2018", "url": "https://doi.org/10.1136/bjsports-2017-097608"}

KINDS = {
    KCAL: RANGE, "protein_g": FLOOR, "carbs_g": RANGE, "fat_g": RANGE, "fibre_g": FLOOR, "sugar_g": CEILING,
    "salt_g": CEILING, "saturated_fat_g": CEILING, "potassium_mg": FLOOR, "calcium_mg": FLOOR, "iron_mg": FLOOR,
    "vitamin_c_mg": FLOOR,
}
MAIN = tuple(KINDS)[:7]
WORDS = {KCAL: ("calories", "kcal"), **{key: (word, unit) for key, word, unit in NUTRIENTS}}
PRIORITY = ("protein_g", "fibre_g", KCAL, "salt_g", "sugar_g", "carbs_g", "fat_g")
TOP = {KCAL: 10000, "potassium_mg": 20000, "calcium_mg": 5000, "vitamin_c_mg": 5000}

WHY = {
    (KCAL, MEASURED): "You burn about {burn} kcal a day. Eating 200 to 500 kcal less loses fat and still lets muscle grow.",
    (KCAL, LOW_BURN): "You burn about {burn} kcal a day. The target never starts under 1,500 kcal, so the deficit is smaller.",
    (KCAL, REFERENCE): "Not enough full days of burned calories yet, so this uses the adult reference intake.",
    ("protein_g", GUIDE): "120 g is a fair start for building muscle while you lose fat. Once you add your weight, it becomes 1.6 g a kilo.",
    ("protein_g", WEIGHT): "1.6 g for each of your {kg} kg. More than that added no extra muscle in studies.",
    ("carbs_g", GUIDE): "45 to 60% of your calories, to fuel your training.",
    ("fat_g", GUIDE): "25 to 40% of your calories. Your body needs some, but fat has the most calories per gram.",
    ("fibre_g", GUIDE): "35 g a day is recommended for men. It keeps you full on fewer calories.",
    ("sugar_g", GUIDE): "This counts all sugar, including fruit and milk. It follows the reference on food labels, scaled to your calories.",
    ("salt_g", GUIDE): "Under 5 g a day helps keep blood pressure down.",
    ("saturated_fat_g", GUIDE): "Under 10% of your calories is better for your heart.",
    ("potassium_mg", GUIDE): "3,500 mg a day is recommended for adults. It helps counter the effect of salt on blood pressure.",
    ("calcium_mg", GUIDE): "950 mg a day is recommended for adults. Your bones need it.",
    ("iron_mg", GUIDE): "9 mg a day is recommended for men. Your blood needs it to carry oxygen.",
    ("vitamin_c_mg", GUIDE): "110 mg a day is recommended for men. It also helps your body absorb iron.",
}
SOURCES = {(KCAL, MEASURED): CUT, (KCAL, LOW_BURN): CUT, (KCAL, REFERENCE): EU, ("protein_g", GUIDE): MUSCLE, ("protein_g", WEIGHT): MUSCLE,
           ("sugar_g", GUIDE): EU, ("salt_g", GUIDE): WHO}


def to(value, step):
    return int(round(value / step) * step)


def shown(value):
    """A value as it is written everywhere, so what he reads is what is judged."""
    return round(value, 1) if value < 10 else round(value)


def burn_average(rows):
    """What he burns on an average day: the mean of the finished days whose burn is whole, food logged or not."""
    known = [row["burned"]["kcal"] for row in rows if row["burned"] and row["burned"]["state"] == "whole"]
    return sum(known) / len(known) if len(known) >= BURN_DAYS_MIN else None


def derived(key, burn, calories, kg):
    """(low, high, by) as worked out for him, without anything he set."""
    middle = sum(calories) / 2
    if key == KCAL:
        if burn is None:
            return KCAL_REFERENCE - (CUT_MAX - CUT_MIN), KCAL_REFERENCE, REFERENCE
        low, high = to(burn - CUT_MAX, 50), to(burn - CUT_MIN, 50)
        if low >= KCAL_FLOOR:
            return low, high, MEASURED
        return KCAL_FLOOR, max(KCAL_FLOOR + KCAL_ROOM, high), LOW_BURN
    if key == "protein_g":
        if kg is None:
            return PROTEIN_G, None, GUIDE
        return min(max(to(kg * PROTEIN_PER_KG, 5), PROTEIN_RANGE[0]), PROTEIN_RANGE[1]), None, WEIGHT
    low, high = {
        "carbs_g": (to(middle * 0.45 / 4, 5), to(middle * 0.60 / 4, 5)),
        "fat_g": (to(middle * 0.25 / 9, 5), to(middle * 0.40 / 9, 5)),
        "fibre_g": (35, None),
        "sugar_g": (None, to(middle * SUGAR_PER_2000 / 2000, 5)),
        "salt_g": (None, 5),
        "saturated_fat_g": (None, round(middle * 0.10 / 9)),
        "potassium_mg": (3500, None),
        "calcium_mg": (950, None),
        "iron_mg": (9, None),
        "vitamin_c_mg": (110, None),
    }[key]
    return low, high, GUIDE


def _positive(text):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return shown(value) if 0 < value < 1e6 else None


def his(key):
    """(low, high) he set himself, or None: meals.target.<key>, one number or two with a dash for a range.
    food.target_kcal, the older calorie setting, is the top of his calories."""
    kind = KINDS[key]
    numbers = [_positive(number) for number in str(settings.get(f"meals.target.{key}") or "").split("-")]
    if None in numbers:
        numbers = []
    if not numbers and key == KCAL and (older := parts.other("food", "target")) and (top := _positive(older.kcal())):
        numbers = [top]
    if not numbers or len(numbers) > 2:
        return None
    if kind == FLOOR:
        return numbers[0], None
    if kind == CEILING:
        return None, numbers[-1]
    if len(numbers) == 2:
        return min(numbers), max(numbers)
    return (max(0, numbers[0] - (CUT_MAX - CUT_MIN)) if key == KCAL else shown(numbers[0] * 0.8)), numbers[0]


def every(rows, now=None):
    """Every target in the order they are shown. rows are the last finished days (mealdays.day_rows)."""
    burn = burn_average(rows)
    known = deficit.measured("weight", time.time() if now is None else now)
    kg = known[-1]["value"] if known else None
    calories = his(KCAL) or derived(KCAL, burn, (0, 0), kg)[:2]
    out = {}
    for key, kind in KINDS.items():
        low, high, by = derived(key, burn, calories, kg)
        own = his(key)
        source = SOURCES.get((key, by), NNR)
        out[key] = {
            "key": key, "kind": kind, "unit": WORDS[key][1], "main": key in MAIN,
            "low": own[0] if own else low, "high": own[1] if own else high, "by": HIM if own else by,
            "suggested": {"low": low, "high": high},
            "why": WHY[key, by].format(burn=f"{to(burn, 50):,}" if burn else "", kg=f"{kg:g}" if kg else ""),
            "source": source,
        }
    return out


def _wanted(value, key):
    if value is None or not str(value).strip():
        return None
    number = _positive(str(value).strip().replace(",", "."))
    if number is None or number > TOP.get(key, 1000):
        raise Wrong("a target is a number above zero")
    return number


def set_target(key, low=None, high=None):
    """A target of his own; with neither number the worked out one comes back."""
    if key not in KINDS:
        raise Wrong(f"no target called {key}")
    kind, low, high = KINDS[key], _wanted(low, key), _wanted(high, key)
    values = {FLOOR: [low], CEILING: [high], RANGE: [low, high]}[kind]
    if not any(values):
        values = []
    elif None in values:
        raise Wrong("a range needs both its numbers")
    elif len(values) == 2 and low >= high:
        raise Wrong("the lower number has to be under the higher one")
    settings.set_setting(f"meals.target.{key}", "-".join(f"{value:g}" for value in values))
    if key == KCAL and (older := parts.other("food", "target")):
        older.keep(f"{high:g}" if values else "")


def judge(goal, value, running=False, short=False):
    """How a value stands: {state, by}. hit; over the top by so much; short of the bottom on a finished day
    or open while the day still runs; room left under a ceiling while it runs; unknown when nobody can say,
    with short for a value some entry did not carry, which is then only a lower bound."""
    if value is None:
        return {"state": "unknown", "by": None}
    value, low, high = shown(value), goal["low"], goal["high"]
    if high is not None and value > high:
        return {"state": "over", "by": shown(value - high)}
    if low is not None and value >= low and (high is None or not short):
        return {"state": "hit", "by": None}
    if short and not running:
        return {"state": "unknown", "by": None}
    if low is not None and value < low:
        return {"state": "open" if running else "short", "by": shown(low - value)}
    if low is None and running:
        return {"state": "room", "by": shown(high - value)}
    return {"state": "hit", "by": None}


def value_of(row, key):
    """(value, short) of one day. Before anything is logged today it is zero so far, not unknown."""
    if row["state"] == "running" and not row["entries"]:
        return 0, False
    if key == KCAL:
        return row["kcal"], bool(row["without_kcal"])
    return row["nutrients"].get(key), row["have"].get(key, 0) < row["entries"]


def marks(row, goals):
    """Every target against one day; nothing for a day without food or plainly missing some of it."""
    if row["state"] not in ("running", "whole"):
        return {}
    out = {}
    for key, goal in goals.items():
        value, short = value_of(row, key)
        out[key] = judge(goal, value, row["state"] == "running", short)
    return out


def focus(found, goals, running=False):
    """The one that matters most: {key, state, by}. What is over or short by the largest share of its target, of
    the main ones. While the day runs, something already over comes first and then protein, which his muscle
    hangs on, until three quarters of it is in. A state of hit when every one is met, None when nothing is off but some
    of them are unknown."""
    off = []
    for key in PRIORITY:
        mark = found.get(key) or {}
        if mark.get("state") in ("over", "short", "open"):
            bound = goals[key]["high"] if mark["state"] == "over" else goals[key]["low"]
            off.append((round(mark["by"] / bound, 2), {"key": key, **mark}))
    if not off:
        if any(found.get(key, {}).get("state", "unknown") == "unknown" for key in MAIN):
            return None
        return {"key": None, "state": "hit", "by": None}
    if running:
        over = [one for one in off if one[1]["state"] == "over"]
        protein = [one for one in off if one[1]["key"] == "protein_g" and one[0] >= PROTEIN_FIRST]
        off = over or protein or off
    return max(off, key=lambda one: one[0])[1]


def average(rows, goals):
    """The full days of rows together: each nutrient's mean with the days behind it, how it stands, how many
    days hit, the energy of those days and the one thing furthest off."""
    whole = [row for row in rows if row["state"] == "whole"]
    values, stand, hits = {}, {}, {}
    for key, goal in goals.items():
        found = [(value, short) for value, short in (value_of(row, key) for row in whole) if value is not None]
        if not found:
            continue
        short = any(one[1] for one in found)
        mean = shown(sum(one[0] for one in found) / len(found))
        values[key] = {"value": mean, "over": len(found), "short": short}
        stand[key] = judge(goal, mean, short=short)
        states = [judge(goal, one[0], short=one[1])["state"] for one in found]
        known = [state for state in states if state != "unknown"]
        hits[key] = {"hit": known.count("hit"), "of": len(known)}
    return {"days": len(whole), "values": values, "marks": stand, "hits": hits, "energy": deficit.energy(rows),
            "focus": focus(stand, goals)}


def foods(key, rows):
    """(foods, total): which logged foods gave the most of one nutrient, biggest first, the same food added up.
    An entry without numbers per food counts as a whole."""
    found, total = {}, 0
    for meal in rows:
        parts = [(food["name"], food["kcal"] if key == KCAL else (food["n"] or {}).get(key)) for food in meal["items"]]
        if not any(amount is not None for _, amount in parts):
            parts = [(meal["what"], meal["kcal"] if key == KCAL else (meal["nutrients"] or {}).get(key))]
        for name, amount in parts:
            if not amount:
                continue
            total += amount
            one = found.setdefault(name.strip().casefold(), {"name": name.strip(), "amount": 0, "times": 0})
            one["amount"] += amount
            one["times"] += 1
    top = sorted(found.values(), key=lambda one: -one["amount"])[:FOODS]
    return [dict(one, amount=shown(one["amount"]), share=round(one["amount"] / total, 3)) for one in top], shown(total)


def bounds(goal):
    """"at least 120 g", "at most 5 g", "2050 to 2350 kcal"."""
    if goal["kind"] == FLOOR:
        return f"at least {goal['low']} {goal['unit']}"
    if goal["kind"] == CEILING:
        return f"at most {goal['high']} {goal['unit']}"
    return f"{goal['low']} to {goal['high']} {goal['unit']}"


def stands(goal, mark):
    unit, by = goal["unit"], mark["by"]
    return {"hit": "hit", "over": f"over by {by} {unit}", "short": f"short by {by} {unit}", "open": f"{by} {unit} to go",
            "room": f"{by} {unit} left under it", "unknown": "not known, some food has no number for it"}[mark["state"]]


def focus_text(found, goals):
    if found is None:
        return None
    if found["state"] == "hit":
        return "Every main target is met."
    return f"{WORDS[found['key']][0]}, {stands(goals[found['key']], found)}"


def status_lines(now=None):
    """The targets for meal_status: today's eaten, left and state for each, the one that matters most, and the
    last seven finished days."""
    now = time.time() if now is None else now
    recent = mealdays.recent_days(now)
    goals = every(recent, now)
    [today] = mealdays.day_rows([clock.day_of(now)], now)
    found = marks(today, goals)
    parts = []
    for key in MAIN:
        value = value_of(today, key)[0]
        parts.append(f"{WORDS[key][0]} {'unknown' if value is None else shown(value)} of {bounds(goals[key])}, {stands(goals[key], found[key])}")
    lines = ["Targets today, estimates, so far because the day runs to 04:00: " + "; ".join(parts) + "."]
    most = focus_text(focus(found, goals, True), goals)
    if most:
        lines.append(f"What matters most now: {most.rstrip('.')}.")
    week = average(recent[-7:], goals)
    if week["days"]:
        parts = [f"{WORDS[key][0]} {week['values'][key]['value']} {goals[key]['unit']} a day, {stands(goals[key], week['marks'][key])}, "
                 f"hit {week['hits'][key]['hit']} of {week['hits'][key]['of']}" for key in MAIN if key in week["values"]]
        left_out = 7 - week["days"]
        lines.append(f"Last 7 finished days, average of the {week['days']} logged in full"
                     + (f" ({left_out} incomplete left out)" if left_out else "") + ": " + "; ".join(parts) + ".")
    return lines

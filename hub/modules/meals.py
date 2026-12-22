"""Meals: what he ate and when, with calories and nutrients, in the hub's database.

A meal is logged from free text, typed or dictated: in chat or by voice through meal_log, from the
app through act, and from the desktop's meal card through POST /v1/meals. A model reads the text and
gives each food with its weight, calories and nutrients (protein, carbohydrate, fat, saturated fat,
fibre, sugar and salt in grams, calcium, iron, potassium and vitamin C in milligrams), a clean
summary, and how long ago he ate when he said so. Every number is an estimate, and the meal's detail
says so (estimated true). When the estimate fails the meal is kept anyway, with no calories, so a
log is never lost.

A meal can also come from a photo (docs/meals.md): the app stores it with POST /v1/files, POST
/v1/meals/photo has Claude name each food on it with its weight, judged from the plate, cutlery and
hands around it, and nothing is logged until he confirms or corrects that list in the app. An item
whose name he kept keeps its numbers per gram, scaled to the weight he set; a new or renamed item is
estimated again. A logged meal is corrected the same way (act edit).

Meals logged before nutrients have none and count as such in the day's sums; act reestimate reads
their text again when he asks. The day rolls at 04:00 local time, so a late snack counts for the
evening it belongs to.

Every entry is a meal, a snack or a drink (kind), judged by what the food is and its calories. All of
them count in the day's sums; only a real meal counts as having eaten, so last() and every "how long
since he ate" skip the rest. The estimate gives the kind with the numbers. Where it gave none (an old
entry, a failed estimate, foods confirmed in the app) judge() reads it from the words at once, and the
sorter has the model settle it within a minute. kind_by says who decided: rule, model or him, and
nothing overrules him (meal_kind). usual() is when he eats, from the real meals of the last weeks; when he may be asked about food also goes by
his last meal and when he got up (hub/checkins.py, meal_from).

Food another app wrote to Health Connect, Google Health above all, comes in as entries of its own and the
ones logged here go out to it: mealsync.py. Those that came in carry detail.health and the app's name. One
that looks like an entry he logged himself is kept beside it and flagged (twins), never merged.
"""

import asyncio
import base64
import bisect
import concurrent.futures
import datetime as dt
import json
import logging
import re
import statistics
import subprocess
import time
from pathlib import Path

from .. import creatine, owner, settings
from ..parts.meals import store
from .common import ActFailed

log_ = logging.getLogger(__name__)

ID = "meals"
TITLE = "Meals"
CACHES = ()

MODEL = "claude-opus-5-6"
EFFORT = "medium"
ESTIMATE_TIMEOUT = 90
PHOTO_TIMEOUT_S = 90
PHOTO_EDGE = 1568
PHOTO_KEEP_BYTES = 1_200_000
PHOTO_MAX_BYTES = 3_750_000
DAY_ROLL_H = 4
MAX_TEXT = 400
MAX_WHAT = 60
MAX_KCAL = 10000
MAX_GRAMS = 5000
MAX_AMOUNT = 100000
MAX_ITEMS = 20
MAX_AGO_MIN = 48 * 60
RECENT = 8
ROOM_MEALS = 60
MAX_DAYS = 120
BURN_LATE_S = 2 * 3600
DAY_KCAL_MIN = 800
MEAL, SNACK, DRINK = KINDS = ("meal", "snack", "drink")
SMALL_KCAL = 200
LOOK_BACK = 200
RHYTHM_DAYS = 21
RHYTHM_MIN_DAYS = 3
SORT_S = 60
SORT_RETRY_S = 1800
SORT_BATCH = 40

NUTRIENTS = (
    ("protein_g", "protein", "g"),
    ("carbs_g", "carbs", "g"),
    ("fat_g", "fat", "g"),
    ("saturated_fat_g", "saturated fat", "g"),
    ("fibre_g", "fibre", "g"),
    ("sugar_g", "sugar", "g"),
    ("salt_g", "salt", "g"),
    ("calcium_mg", "calcium", "mg"),
    ("iron_mg", "iron", "mg"),
    ("potassium_mg", "potassium", "mg"),
    ("vitamin_c_mg", "vitamin C", "mg"),
    ("creatine_g", "creatine", "g"),
)
KEYS = tuple(key for key, _, _ in NUTRIENTS)
MACROS = KEYS[:7]
NO_TARGET = ("creatine_g",)
TWIN_S = 2 * 3600
TWIN_STOP = {"and", "with", "the", "for", "from", "med", "til", "some", "food", "meal", "snack", "drink", "breakfast",
             "lunch", "dinner"}
SPOKEN = ("protein_g", "carbs_g", "fat_g", "fibre_g", "sugar_g", "salt_g")
CONFIDENCE = ("high", "medium", "low")

S = {
    "since": "Since last meal",
    "today": "Today",
    "protein": "Protein",
    "creatine": "Creatine",
    "list": "Meals",
    "empty": "No meals logged yet, sir.",
    "remove": "Remove",
    "add": "Log a meal",
    "none": "nothing logged",
}

AMOUNTS = (
    "kcal and nutrients from typical food composition data for that weight: protein_g, carbs_g "
    "(all carbohydrate, sugar included), fat_g, saturated_fat_g, fibre_g, sugar_g and salt_g in grams, "
    "calcium_mg, iron_mg, potassium_mg and vitamin_c_mg in milligrams, and creatine_g in grams"
)

CREATINE_RULE = (
    "creatine_g is the creatine the food itself holds, in grams, for the weight as eaten: about 4.5 g per kg "
    "of raw red meat (beef, lamb, veal, game), about 3.5 g per kg of raw pork and poultry, about 4 g per kg of "
    "raw fish, and a third less once cooked, so cooked beef is about 3 g per kg and cooked chicken about 2.3 g. "
    "Plant food, eggs and dairy hold close to none, so 0. A dish counts the meat or fish in it by its weight. A "
    "creatine supplement he stirs in or takes is not food: its creatine_g is 0."
)

KIND_RULE = (
    "meal, snack or drink, judged by what the food is together with its calories. A meal is real food that "
    "fills a plate or a bowl or stands in for lunch or dinner, at any hour. A snack is sweets, "
    "chocolate, cake, crisps, nuts, fruit or a few bites, however many calories. A drink is anything drunk, a "
    "filling latte, smoothie or shake too, also with a supplement stirred in. Food with a drink goes by the "
    "food. A supplement on its own is a snack."
)

ESTIMATE_SYSTEM = (
    "You read a short note about a meal someone ate, typed or dictated, so words may be misheard. "
    "Estimate what it holds. items lists each food with its weight in grams as eaten, for a typical adult "
    f"portion when no amount is given, and its {AMOUNTS}. kcal is the total, your best single number, "
    "and the items' kcal add up to it. minutes_ago is how long ago it was eaten when the note says so "
    "(\"two hours ago\" is 120, \"at breakfast\" with no clock time is your best guess from the words, "
    "\"just had\" is 0), and 0 when it does not say. what is a short clean summary of the meal, sentence "
    f"case, at most 60 characters, without calories or times. kind is {KIND_RULE} {CREATINE_RULE} "
    "creatine_ml is the ml of creatine powder he took, all scoops added up (\"two 5 ml scoops\" is 10), only "
    "when the note says so, else 0; the volume of a drink is never creatine_ml."
)

SORT_SYSTEM = (
    "You get entries from someone's food log, one per line: an id, what it was, its calories when known, and "
    f"the foods in it. Give every id back with its kind: {KIND_RULE}"
)

ITEMS_SYSTEM = (
    "You get foods someone ate, one per line, most with a weight in grams. Give one item per line, in the "
    "same order: its name as given, its weight in grams (as given, or a typical adult portion when the line "
    f"has none), and its {AMOUNTS}. {CREATINE_RULE}"
)

PHOTO_SYSTEM = (
    "You look at a photo of a meal someone is eating or just ate, and list what is on it so it can be "
    "logged. Give each distinct food or drink as one item: a short name in sentence case that says what "
    "it is and how it is cooked, with a count where you can count pieces (\"2 fried eggs\", \"3 slices of "
    "salami\"), and its weight in grams as served. Judge weight from the scale in the picture: a dinner "
    "plate is about 26 cm across, a side plate 20 cm, a cereal bowl 15 cm, a fork 19 cm long, a teaspoon "
    "14 cm, a drinks can 6.6 cm wide, a hand about 9 cm across the knuckles. Count sauces, dressings, oil "
    f"and drinks you can see. For each item give its {AMOUNTS}, and confidence high, medium or low for "
    f"how sure you are of both what it is and how much there is. {CREATINE_RULE} what is a short summary of the meal, "
    "sentence case, at most 60 characters. seen says in a few words what the photo shows. food is false "
    "when the photo shows no food or drink, and then items is empty.\n\n"
    "Answer with one JSON object and nothing else:\n"
    "{\"food\": true, \"what\": \"...\", \"seen\": \"...\", \"items\": [{\"name\": \"...\", \"grams\": 150, "
    "\"kcal\": 200, \"protein_g\": 4.5, \"carbs_g\": 40, \"fat_g\": 1.2, \"saturated_fat_g\": 0.3, "
    "\"fibre_g\": 0.6, \"sugar_g\": 0.1, \"salt_g\": 0, \"calcium_mg\": 15, \"iron_mg\": 0.3, "
    "\"potassium_mg\": 55, \"vitamin_c_mg\": 0, \"creatine_g\": 0, \"confidence\": \"high\"}]}"
)

ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "grams": {"type": "integer"},
        "kcal": {"type": "integer"},
        **{key: {"type": "number"} for key in KEYS},
    },
    "required": ["name", "grams", "kcal", *MACROS, "creatine_g"],
}

ESTIMATE_SCHEMA = {
    "type": "object",
    "properties": {
        "kcal": {"type": "integer"},
        "items": {"type": "array", "items": ITEM_SCHEMA},
        "minutes_ago": {"type": "integer"},
        "what": {"type": "string"},
        "kind": {"type": "string", "enum": list(KINDS)},
        "creatine_ml": {"type": "number"},
    },
    "required": ["kcal", "items", "minutes_ago", "what", "kind"],
}

SORT_SCHEMA = {
    "type": "object",
    "properties": {"entries": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "kind": {"type": "string", "enum": list(KINDS)}},
        "required": ["id", "kind"],
    }}},
    "required": ["entries"],
}

ITEMS_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": ITEM_SCHEMA}},
    "required": ["items"],
}

TOOLS = owner.fill_all([
    {
        "name": "meal_log",
        "description": (
            "Log what {owner} ate or drank. Call it whenever he says he ate, is eating or just had something, in chat "
            "or by voice: \"I just had a sandwich\" is meal_log with text \"a sandwich\". Put his words in text, "
            "amounts included. minutes_ago only when he said when (\"pasta two hours ago\" is 120); left out, "
            "the time is read from his words or taken as now. Calories and nutrients are estimated for you, and so is "
            "whether it was a meal, a snack or a drink: everything counts for the day, only a real meal counts as "
            "having eaten. kind only when he says which it was. Creatine is measured in ml of level scoops, so log it with its ml in text, "
            "\"creatine 6.5 ml\" or \"two 5 ml scoops of creatine\", or inside what he had it in, \"matcha latte with creatine "
            "6.5 ml\"; the hub turns the ml into estimated grams and adds every dose of the day. When he does not say how "
            "many ml, ask him before you log it. Logging creatine ticks the day's creatine for you and the other voice. "
            "When he sends a photo of what he ate, put what you see in text with amounts in grams (\"about 150 g "
            "rice and 120 g grilled chicken\"). Say what you logged and the calories in one short line, never a "
            "lecture about food."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "what he ate, in his words, like \"two eggs and toast\""},
                "minutes_ago": {"type": "integer", "description": "how many minutes ago he ate it, when he said"},
                "kind": {"type": "string", "enum": list(KINDS), "description": "only when he said it was a meal, a snack or a drink"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "meal_status",
        "description": (
            "{owner}'s meals: how long since his last real meal and what it was, any snack or drink since then, when "
            "he usually eats, from when he may be asked whether he ate, whether today's creatine is taken with its ml and estimated grams (supplement, food and total), today's calories and estimated nutrients "
            "(protein, carbohydrate, fat, fibre, sugar and salt; the day starts at 04:00), his daily target for each "
            "with eaten, left and whether it is hit, what matters most now and the last seven days' average, the same "
            "numbers as the app's Meals room, and the last entries "
            "with their kind and their ids for meal_kind and meal_remove. Entries he made in Google Health are in it too, "
            "marked with the app's name. How long since he ate is always the "
            "last real meal, never a snack or a drink. Read it before you ask whether he ate or took his creatine."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "meal_kind",
        "description": (
            "Correct what an entry on the meal log was, when he says so: \"that was a meal\" is kind meal, \"that was "
            "only a snack\" is kind snack. Without an id it is the entry logged last; give the id from meal_status when "
            "he means another one. His word stands from then on, and how long since he ate follows it."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": list(KINDS)},
                "id": {"type": "integer", "description": "the entry's id from meal_status, left out for the newest"},
            },
            "required": ["kind"],
        },
    },
    {
        "name": "meal_remove",
        "description": (
            "Take a meal off the log by its id from meal_status, when he says it was wrong or logged twice. One logged here "
            "leaves Google Health too; one that came from another app stays in that app."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer", "description": "the meal's id from meal_status"}},
            "required": ["id"],
        },
    },
])


class MealError(ValueError):
    pass


PART_RE = re.compile(r"[,;+&/()]|\b(?:and|with|og|med)\b", re.IGNORECASE)
ADDITIVE_RE = re.compile(r"^(?:\S+ )?(?:creatine|kreatin|sugar|sukker|honey|syrup|sweetener|ice|cream|protein powder|collagen)$")
DRINK_RE = re.compile(
    r"\b(?:latte|macchiato|cappuccino|espresso|americano|cortado|flat white|mocha|frapp[eé]|coffee|kaffe|tea|chai|matcha|"
    r"juice|smoothie|milkshake|shake|soda|cola|coke|pepsi|fanta|sprite|lemonade|water|vand|milk|mælk|cocoa|kakao|"
    r"hot chocolate|kombucha|beer|øl|wine|vin|cider|cocktail|energy drink|red bull|drink)"
    r"(?:\s+(?:zero|light|max|free|black|iced|cold|hot|powder))*$")
SNACK_RE = re.compile(
    r"\b(?:licorice|liquorice|lakrids|cand(?:y|ies)|sweets|slik|chocolates?|chokolade|crisps|chips|popcorn|\w*nuts?|"
    r"almonds?|cashews?|pretzels?|crackers?|cookies?|biscuits?|brownies?|muffins?|(?<!fish )(?<!crab )cakes?|kage|"
    r"ice ?cream|gumm(?:y|ies)|gum|(?:protein|granola|energy|snack|muesli) bars?|apples?|bananas?|oranges?|pears?|"
    r"grapes|\w*berr(?:y|ies)|fruit|frugt)"
    r"(?:\s+(?:bars?|pieces?|slices?|chunks?|bits?))*$")
AMOUNT_RE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:g|kg|ml|cl|dl|l|mg|grams?|gram)?\b")


def parts_of(text):
    """The separate foods named in a line, in lower case, without amounts and what is only stirred in."""
    text = re.sub(r"\([^)]*\)", " ", str(text or "").lower())
    found = [re.sub(r"\s+", " ", AMOUNT_RE.sub(" ", part)).strip(" .!?:") for part in PART_RE.split(text)]
    return [part for part in found if part and not ADDITIVE_RE.search(part)]


def is_drink(part):
    return bool(DRINK_RE.search(part)) and " in " not in part


def judge(text, foods=(), kcal=None):
    """Meal, snack or drink from the words and the calories alone, for an entry no model has judged."""
    names = [food.get("name") for food in foods or () if isinstance(food, dict) and food.get("name")]
    parts = [part for name in (names or [text]) for part in parts_of(name)]
    other = [part for part in parts if not is_drink(part) and not SNACK_RE.search(part)]
    if not parts:
        return SNACK
    if other:
        return SNACK if kcal is not None and kcal < SMALL_KCAL else MEAL
    return DRINK if all(is_drink(part) for part in parts) else SNACK


def kind_of(detail, text, kcal):
    """The kind an entry carries, or the one its words give while nobody has judged it."""
    if detail.get("kind") in KINDS:
        return detail["kind"]
    return judge(detail.get("what") or text, detail.get("items"), kcal)


def wanted_kind(kind):
    if kind in (None, ""):
        return None
    word = str(kind).strip().lower()
    if word not in KINDS:
        raise MealError("kind is meal, snack or drink")
    return word


def settle_kind(detail, text, kcal, said=None, model=None):
    """Writes the kind into a detail about to be stored: his word first, then one he gave it before,
    then the model's, then the words'."""
    if said:
        detail.update(kind=said, kind_by="him")
    elif detail.get("kind_by") in ("him", "health"):
        return
    elif model in KINDS:
        detail.update(kind=model, kind_by="model")
    else:
        detail.pop("kind", None)
        detail.update(kind=kind_of(detail, text, kcal), kind_by="rule")


def clean(text, limit=MAX_TEXT):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text[:limit].strip()


def short(text):
    text = clean(text, MAX_WHAT).strip(".,;: ")
    return text[:1].upper() + text[1:] if text else ""


def _key(name):
    return re.sub(r"[^\w]+", " ", str(name or "").lower()).strip()


def _int(value, low, high):
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return None
    return number if low <= number <= high else None


def _amount(value, places=1):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or not 0 <= number <= MAX_AMOUNT:
        return None
    return round(number, places)


def _places(key):
    return 2 if key == "creatine_g" else 1


def amounts(source):
    """The nutrients in a dict, only the known keys with sane numbers, or None when there are none."""
    if not isinstance(source, dict):
        return None
    out = {}
    for key in KEYS:
        value = _amount(source.get(key), _places(key))
        if value is not None:
            out[key] = value
    return out or None


def item(raw):
    """One food as stored: name, grams, kcal and its nutrients under n, or None when it has no name."""
    if not isinstance(raw, dict) or not clean(raw.get("name"), MAX_WHAT):
        return None
    out = {"name": short(raw.get("name")), "kcal": _int(raw.get("kcal"), 0, MAX_KCAL)}
    grams = _int(raw.get("grams"), 1, MAX_GRAMS)
    if grams is not None:
        out["grams"] = grams
    found = amounts(raw.get("n") if isinstance(raw.get("n"), dict) else raw)
    if found:
        out["n"] = found
    if raw.get("confidence") in CONFIDENCE:
        out["confidence"] = raw["confidence"]
    return out


def items_of(raw):
    return [x for x in (item(r) for r in (raw or [])[:MAX_ITEMS]) if x]


def sum_amounts(rows):
    """The nutrients of several items or meals added up, or None when none of them has any."""
    total, seen = {}, False
    for row in rows:
        found = row.get("n") if "n" in row else row.get("nutrients")
        if not found:
            continue
        seen = True
        for key in KEYS:
            if key in found:
                total[key] = round(total.get(key, 0) + found[key], _places(key))
    return total if seen else None


def sum_kcal(rows):
    known = [r["kcal"] for r in rows if r.get("kcal") is not None]
    return sum(known) if known else None


def scale(food, grams):
    """The same food at another weight: its numbers per gram kept."""
    if not food.get("grams") or grams == food["grams"]:
        return dict(food, grams=grams or food.get("grams"))
    factor = grams / food["grams"]
    out = {"name": food["name"], "grams": grams,
           "kcal": None if food.get("kcal") is None else min(round(food["kcal"] * factor), MAX_KCAL)}
    if food.get("n"):
        out["n"] = {k: round(min(v * factor, MAX_AMOUNT), _places(k)) for k, v in food["n"].items()}
    if food.get("confidence"):
        out["confidence"] = food["confidence"]
    return out


def estimate(text):
    """The model's reading of a meal note, or None when it failed, timed out or made no sense."""
    from .. import mailbox

    try:
        out = mailbox.think(ESTIMATE_SYSTEM, text, ESTIMATE_SCHEMA, MODEL, EFFORT, timeout=ESTIMATE_TIMEOUT)
    except Exception:
        log_.exception("the meal estimate failed")
        return None
    if not isinstance(out, dict):
        return None
    kcal = _int(out.get("kcal"), 0, MAX_KCAL)
    if kcal is None:
        return None
    return {
        "kcal": kcal,
        "items": items_of(out.get("items")),
        "minutes_ago": _int(out.get("minutes_ago"), 0, MAX_AGO_MIN) or 0,
        "what": short(out.get("what")),
        "kind": out.get("kind") if out.get("kind") in KINDS else None,
        "creatine_ml": _amount(out.get("creatine_ml")) or 0,
    }


def estimate_items(foods):
    """Each (name, grams) as an item with its numbers, in order; None for any the model left out."""
    from .. import mailbox

    if not foods:
        return []
    text = "\n".join(f"{name}, {grams} g" if grams else name for name, grams in foods)
    try:
        out = mailbox.think(ITEMS_SYSTEM, text, ITEMS_SCHEMA, MODEL, EFFORT, timeout=ESTIMATE_TIMEOUT)
    except Exception:
        log_.exception("the item estimate failed")
        return [None] * len(foods)
    got = (out or {}).get("items") if isinstance(out, dict) else None
    got = got if isinstance(got, list) else []
    result = []
    for index, (name, grams) in enumerate(foods):
        found = item(dict(got[index], name=name)) if index < len(got) and isinstance(got[index], dict) else None
        if found and grams and found.get("grams") and found["grams"] != grams:
            found = scale(found, grams)
        elif found and grams:
            found["grams"] = grams
        result.append(found)
    return result


def settle(raw_items):
    """The foods he confirmed, each with its numbers. One that still carries the name of the item it came
    from (base) keeps that item's numbers, per gram at its new weight or as they are without one; a new or
    renamed one is estimated again, all of them in one call. One the estimate missed is kept with unknown calories."""
    ready, ask = [], []
    for raw in (raw_items or [])[:MAX_ITEMS]:
        if not isinstance(raw, dict):
            continue
        name = short(raw.get("name"))
        if not name:
            continue
        grams = _int(raw.get("grams"), 1, MAX_GRAMS)
        base = item(raw.get("base"))
        if base and _key(base["name"]) == _key(name) and base.get("grams") and base.get("kcal") is not None:
            ready.append(scale(dict(base, name=name), grams or base["grams"]))
        elif base and _key(base["name"]) == _key(name) and not grams and base.get("kcal") is not None:
            ready.append(dict(base, name=name))
        else:
            ask.append((len(ready), name, grams))
            ready.append(None)
    if ask:
        found = estimate_items([(name, grams) for _, name, grams in ask])
        for (index, name, grams), got in zip(ask, found):
            ready[index] = got or {"name": name, "kcal": None, **({"grams": grams} if grams else {})}
    return [x for x in ready if x], bool(ask)


def partial(foods):
    """True when some foods have no calories, so the meal's total is short."""
    return any(f.get("kcal") is None for f in foods)


def already(client_id, now):
    """The meal a client already logged under this id, so a retry after a lost answer adds nothing."""
    if not client_id:
        return None
    for row in store.meals(since=now - 2 * 86400 - MAX_AGO_MIN * 60):
        if (row.get("detail") or {}).get("client_id") == client_id:
            return shape(row)
    return None


def _ago(ago_min):
    if ago_min is None:
        return None
    try:
        return min(max(int(round(float(ago_min))), 0), MAX_AGO_MIN)
    except (TypeError, ValueError, OverflowError):
        raise MealError("minutes_ago must be a number of minutes")


def _client(client_id):
    return str(client_id or "").strip()[:64] or None


def log(text, source="diablo", now=None, ago_min=None, client_id=None, kind=None):
    now = time.time() if now is None else now
    text = clean(text)
    if not text:
        raise MealError("nothing to log: say what he ate")
    kind = wanted_kind(kind)
    client_id = _client(client_id)
    seen = already(client_id, now)
    if seen:
        return seen
    ago_min = _ago(ago_min)
    guess = estimate(text)
    ago = ago_min
    if ago is None:
        ago = guess["minutes_ago"] if guess else 0
    what = (guess and guess["what"]) or short(text)
    foods = guess["items"] if guess else []
    detail = {"what": what, "items": foods, "estimated": guess is not None, "from": "text"}
    if guess:
        detail["model"] = MODEL
        found = sum_amounts(foods)
        if found:
            detail["nutrients"] = found
    if client_id:
        detail["client_id"] = client_id
    kcal = guess["kcal"] if guess else None
    settle_kind(detail, text, kcal, kind, (guess or {}).get("kind"))
    meal_id = store.add_meal(now - ago * 60, text, kcal, detail, source, created=now)
    note_creatine(meal_id, now - ago * 60, text, guess)
    return shape(store.meal(meal_id))


def note_creatine(meal_id, ts, text, guess=None):
    """The creatine doses in ml a logged text holds. The words are read first; the estimate's reading counts only
    when the text names creatine and gives an amount or a scoop. A text with no amount leaves the meal's doses as they were."""
    doses = creatine.parse(text)
    if not doses and guess and guess.get("creatine_ml") and creatine.CREATINE.search(text) and creatine.AMOUNT_HINT.search(text):
        doses = [guess["creatine_ml"]]
    return creatine.note_meal(meal_id, ts, doses)


def foods_text(foods):
    return ", ".join(f"{f['name']} {f['grams']} g" if f.get("grams") else f["name"] for f in foods)


def log_items(raw_items, source="app", now=None, ago_min=None, client_id=None, what=None, photo=None, kind=None):
    """A meal from a list of foods he confirmed, from a photo or typed in the app."""
    now = time.time() if now is None else now
    kind = wanted_kind(kind)
    client_id = _client(client_id)
    seen = already(client_id, now)
    if seen:
        return seen
    ago = _ago(ago_min) or 0
    foods, asked = settle(raw_items)
    if not foods:
        raise MealError("nothing to log: name at least one food")
    what = short(what) or short(", ".join(f["name"] for f in foods))
    detail = {"what": what, "items": foods, "estimated": True, "from": "photo" if photo else "items",
              "partial": partial(foods)}
    model = MODEL if asked else (photo_model()[0] if photo else None)
    if model:
        detail["model"] = model
    found = sum_amounts(foods)
    if found:
        detail["nutrients"] = found
    if photo:
        detail["photo"] = str(photo)[:64]
    if client_id:
        detail["client_id"] = client_id
    text = clean(foods_text(foods)) or what
    settle_kind(detail, text, sum_kcal(foods), kind)
    meal_id = store.add_meal(now - ago * 60, text, sum_kcal(foods), detail, source, created=now)
    return shape(store.meal(meal_id))


def _row(meal_id):
    number = _int(str(meal_id if meal_id is not None else "").strip().lstrip("#") or None, 1, 2 ** 62)
    if number is None:
        raise MealError("give the meal's id from meal_status")
    row = store.meal(number)
    if row is None:
        raise MealError(f"no meal {number}")
    return row


def edit(meal_id, raw_items, what=None, now=None):
    """He corrected a logged meal's foods: the same rules as a confirmed photo."""
    _row(meal_id)
    foods, asked = settle(raw_items)
    if not foods:
        raise MealError("a meal needs at least one food; remove it instead")
    row = _row(meal_id)
    detail = dict(row.get("detail") or {})
    detail.update({"items": foods, "estimated": True, "partial": partial(foods),
                   "edited": time.time() if now is None else now})
    if asked:
        detail["model"] = MODEL
    detail["what"] = short(what) or detail.get("what") or short(", ".join(f["name"] for f in foods))
    found = sum_amounts(foods)
    if found:
        detail["nutrients"] = found
    else:
        detail.pop("nutrients", None)
    text = clean(foods_text(foods))
    settle_kind(detail, text, sum_kcal(foods))
    store.update_meal(row["id"], sum_kcal(foods), detail, text=text)
    return shape(store.meal(row["id"]))


def reestimate(meal_id):
    """Reads a meal's text again, for a meal from before nutrients or one whose estimate failed."""
    row = _row(meal_id)
    guess = estimate(row["text"])
    if guess is None:
        raise MealError("the estimate failed, try again in a moment")
    row = _row(meal_id)
    detail = dict(row.get("detail") or {})
    detail.update({"items": guess["items"], "estimated": True, "model": MODEL, "partial": False})
    detail["what"] = detail.get("what") or guess["what"] or short(row["text"])
    found = sum_amounts(guess["items"])
    if found:
        detail["nutrients"] = found
    settle_kind(detail, row["text"], guess["kcal"], model=guess.get("kind"))
    store.update_meal(row["id"], guess["kcal"], detail)
    note_creatine(row["id"], row["ts"], row["text"], guess)
    return shape(store.meal(row["id"]))


def set_kind(kind, meal_id=None):
    """He said what an entry was; without an id, the one logged last."""
    kind = wanted_kind(kind)
    if kind is None:
        raise MealError("kind is meal, snack or drink")
    if meal_id in (None, ""):
        rows = [r for r in store.meals(limit=LOOK_BACK) if not imported(r)]
        if not rows:
            raise MealError("nothing is logged yet")
        row = max(rows, key=lambda r: (r["created"] or 0, r["id"]))
    else:
        row = _row(meal_id)
    if not store.set_meal_kind(row["id"], kind, "him"):
        raise MealError(f"no meal {row['id']}")
    return shape(store.meal(row["id"]))


def sort_line(meal):
    foods = foods_text(meal["items"])
    kcal = f", {meal['kcal']} kcal" if meal["kcal"] is not None else ""
    return f"{meal['id']}: {meal['what']}{kcal}" + (f"; foods: {foods}" if foods else "")


def sort_waiting():
    """Has the model judge the entries only judged by their words so far, old ones included. How many it
    settled; raises when the model could not be asked. One it left out keeps what its words gave, and one that
    changed while it looked waits for the next look."""
    from .. import mailbox

    rows = store.meals_to_sort(SORT_BATCH)
    if not rows:
        return 0
    waiting = [shape(row) for row in rows]
    out = mailbox.think(SORT_SYSTEM, "\n".join(sort_line(m) for m in waiting), SORT_SCHEMA, MODEL, EFFORT,
                        timeout=ESTIMATE_TIMEOUT)
    entries = out.get("entries") if isinstance(out, dict) else None
    if not isinstance(entries, list):
        raise MealError("the sorting gave no entries")
    said = {e.get("id"): e.get("kind") for e in entries if isinstance(e, dict) and e.get("kind") in KINDS}
    for row, meal in zip(rows, waiting):
        store.set_meal_kind(meal["id"], said.get(meal["id"], meal["kind"]), "model", judged=row)
    log_.info("sorted %s meal log entries into meals, snacks and drinks", len(waiting))
    return len(waiting)


async def sorter():
    """The hub's loop that settles the kind of new and old entries, started on the main hub only."""
    while True:
        wait = SORT_S
        try:
            if await asyncio.to_thread(sort_waiting):
                from .. import events

                events.publish({"kind": "panel", "modules": [ID, "today"]})
        except Exception as error:
            log_.warning("the meal log could not be sorted: %s", error)
            wait = SORT_RETRY_S
        await asyncio.sleep(wait)


def imported(row):
    """Whether an entry came from another app through Health Connect."""
    return isinstance((row.get("detail") or {}).get("health"), dict)


def shape(row):
    if row is None:
        return None
    detail = row.get("detail") or {}
    return {
        "id": row["id"],
        "ts": row["ts"],
        "what": detail.get("what") or short(row["text"]),
        "kind": kind_of(detail, row["text"], row["kcal"]),
        "kcal": row["kcal"],
        "items": detail.get("items") or [],
        "nutrients": detail.get("nutrients") or None,
        "estimated": bool(detail.get("estimated")),
        "partial": bool(detail.get("partial")),
        "photo": detail.get("photo"),
        "text": row["text"],
        "source": row["source"],
        "app": (detail["health"].get("app") or "Health Connect") if imported(row) else None,
        "settled": bool(detail.get("settled")),
    }


def twin_words(meal):
    names = [meal["what"], *(i.get("name") for i in meal["items"])]
    words = {w for name in names for w in re.findall(r"[^\W\d_]{3,}", str(name or "").lower())}
    return words - TWIN_STOP


def alike(one, other):
    """Whether two entries may be the same food: a word in common, the same calories, or too little to tell."""
    words, others = twin_words(one), twin_words(other)
    if words & others:
        return True
    a, b = one["kcal"], other["kcal"]
    if not words or not others:
        return a is None or b is None or abs(a - b) <= 0.15 * max(a, b)
    return a is not None and b is not None and max(a, b) >= 100 and abs(a - b) <= 0.03 * max(a, b)


def twins(rows):
    """{id of an entry from another app: id of the one logged here that may be the same food}, for shaped rows.
    Both stay and both count until he says which to drop; settled means he said to keep both."""
    ours = sorted((m for m in rows if not m["app"]), key=lambda m: m["ts"])
    at = [m["ts"] for m in ours]
    out = {}
    for meal in rows:
        if not meal["app"] or meal["settled"]:
            continue
        close = ours[bisect.bisect_left(at, meal["ts"] - TWIN_S):bisect.bisect_right(at, meal["ts"] + TWIN_S)]
        near = [m for m in close if alike(meal, m)]
        if near:
            out[meal["id"]] = min(near, key=lambda m: abs(m["ts"] - meal["ts"]))["id"]
    return out


def keep_both(meal_id):
    """He said two entries that look the same are two meals."""
    row = _row(meal_id)
    store.update_meal(row["id"], row["kcal"], dict(row["detail"], settled=True))
    return shape(store.meal(row["id"]))


def _ffmpeg():
    from .. import tts

    return tts._ffmpeg()


def shrink(data):
    """A photo small enough to send fast: its long edge at most PHOTO_EDGE, as a JPEG. A small one is
    kept as it is; when ffmpeg fails, the original goes if it fits."""
    from . import pizza

    size = pizza.image_size(data)
    if len(data) <= PHOTO_KEEP_BYTES and size and max(size) <= PHOTO_EDGE and pizza.media_type(data):
        return data
    fit = f"scale='if(gt(iw,ih),min({PHOTO_EDGE},iw),-2)':'if(gt(iw,ih),-2,min({PHOTO_EDGE},ih))'"
    try:
        done = subprocess.run([_ffmpeg(), "-v", "error", "-i", "pipe:0", "-frames:v", "1", "-vf", fit, "-q:v", "4",
                               "-f", "image2", "-c:v", "mjpeg", "pipe:1"], input=data, capture_output=True, timeout=30)
        if done.returncode == 0 and done.stdout[:2] == b"\xff\xd8":
            return done.stdout
        log_.warning("ffmpeg could not shrink the meal photo: %s", done.stderr.decode(errors="replace")[-200:])
    except (OSError, subprocess.SubprocessError):
        log_.exception("ffmpeg could not shrink the meal photo")
    if len(data) <= PHOTO_MAX_BYTES and pizza.media_type(data):
        return data
    raise MealError("the photo could not be read; try another one")


def parse(text):
    text = str(text or "")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise MealError("the photo could not be read; try again")
    try:
        found = json.loads(text[start:end + 1])
    except ValueError:
        raise MealError("the photo could not be read; try again")
    if not isinstance(found, dict):
        raise MealError("the photo could not be read; try again")
    return found


def photo_model():
    return str(settings.get("meals.photo_model") or MODEL), str(settings.get("meals.photo_effort") or EFFORT)


def look(data):
    """What Claude sees on the plate, through the claude CLI on the subscription."""
    from .. import threads
    from . import pizza

    kind = pizza.media_type(data)
    if not kind:
        raise MealError("that is not a photo I can read")
    model, effort = photo_model()
    quick = threads.Quick(PHOTO_SYSTEM, model=model, effort=effort)
    content = [
        {"type": "image", "source": {"type": "base64", "media_type": kind, "data": base64.b64encode(data).decode()}},
        {"type": "text", "text": "What is on this plate, and how much?"},
    ]

    async def ask():
        try:
            return await asyncio.wait_for(quick.ask(content), PHOTO_TIMEOUT_S)
        finally:
            await asyncio.sleep(0.2)

    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        try:
            answer = pool.submit(asyncio.run, ask()).result()
        except Exception as error:
            log_.warning("the meal photo look failed: %s", error)
            raise MealError("I could not look at the photo just now; try again")
    return parse(answer)


def recognise(file_id, vision=None):
    """A draft meal from a stored photo: what Claude saw, each food with its weight and numbers. Nothing
    is logged; the app shows it for him to correct and confirm."""
    from .. import files

    record = files.get(file_id)
    if record is None:
        raise MealError("no such photo; send it again")
    if not str(record.get("media_type") or "").startswith("image/"):
        raise MealError("that file is not a photo")
    data = shrink(Path(record["path"]).read_bytes())
    found = (vision or look)(data)
    foods = items_of(found.get("items"))
    if found.get("food") is False or not foods:
        raise MealError("I see no food in that photo")
    return {
        "what": short(found.get("what")) or short(", ".join(f["name"] for f in foods)),
        "seen": clean(found.get("seen"), 160),
        "items": foods,
        "kcal": sum_kcal(foods),
        "nutrients": sum_amounts(foods),
        "estimated": True,
        "photo": record["id"],
        "model": photo_model()[0],
    }


def last(now=None):
    """The last real meal. Snacks and drinks never count as having eaten."""
    return next((m for m in (shape(r) for r in store.meals(until=now, limit=LOOK_BACK)) if m["kind"] == MEAL), None)


def small_since(meal, now=None):
    """The snacks and drinks since a meal, newest first; today's when there is no meal to count from."""
    now = time.time() if now is None else now
    since = meal["ts"] if meal else day_start(now)
    return [m for m in (shape(r) for r in store.meals(since=since, until=now)) if m["kind"] != MEAL]


def usual(now=None):
    """When he eats, as minutes after the day's 04:00 start: the middle of each day's biggest real meal over
    the last RHYTHM_DAYS, or None with fewer than RHYTHM_MIN_DAYS of them."""
    now = time.time() if now is None else now
    since = day_start(day_start(now) - RHYTHM_DAYS * 86400)
    days = {}
    for meal in (shape(r) for r in store.meals(since=since, until=now)):
        day = day_start(meal["ts"])
        if meal["kind"] == MEAL and (day not in days or (meal["kcal"] or 0) > (days[day]["kcal"] or 0)):
            days[day] = meal
    if len(days) < RHYTHM_MIN_DAYS:
        return None
    times = [dt.datetime.fromtimestamp(m["ts"]) for m in days.values()]
    return round(statistics.median((t.hour * 60 + t.minute - DAY_ROLL_H * 60) % 1440 for t in times))


def usual_clock(minutes):
    hours, minutes = divmod((minutes + DAY_ROLL_H * 60) % 1440, 60)
    return f"{hours:02d}:{minutes:02d}"


def day_start(now=None):
    return start_of(day_of(time.time() if now is None else now))


def day_of(ts):
    """The meal day a moment counts for, as a date."""
    return (dt.datetime.fromtimestamp(ts) - dt.timedelta(hours=DAY_ROLL_H)).date()


def start_of(day):
    return dt.datetime.combine(day, dt.time(DAY_ROLL_H)).timestamp()


def today_meals(now=None):
    now = time.time() if now is None else now
    return [shape(r) for r in store.meals(since=day_start(now), until=now)]


def today_total(now=None):
    return sum(m["kcal"] or 0 for m in today_meals(now))


def has_nutrients(meal):
    """Whether an entry has nutrients worth the name: the creatine alone, which a backfill may have added to an
    old entry, does not make it estimated."""
    return any(key != "creatine_g" for key in meal.get("nutrients") or ())


def day_sums(rows):
    """A day's meals added up: kcal, the nutrients of the meals that have them, and how many have none."""
    with_n = [m for m in rows if has_nutrients(m)]
    return {
        "kcal": sum(m["kcal"] or 0 for m in rows),
        "meals": len(rows),
        "kinds": {kind: sum(1 for m in rows if m["kind"] == kind) for kind in KINDS},
        "nutrients": sum_amounts([m for m in rows if m.get("nutrients")]) or {},
        "with_nutrients": len(with_n),
        "without_nutrients": len(rows) - len(with_n),
        "without_kcal": sum(1 for m in rows if m["kcal"] is None or m["partial"]),
        "estimated": True,
    }


def today_sums(now=None):
    return day_sums(today_meals(now))


def recent(limit=RECENT):
    return [shape(r) for r in store.meals(limit=limit)]


def remove(meal_id):
    row = _row(meal_id)
    if not store.remove_meal(row["id"]):
        raise MealError(f"no meal {row['id']}")
    return shape(row)


def since_text(seconds):
    minutes = max(0, int(seconds // 60))
    days, rest = divmod(minutes, 24 * 60)
    hours, minutes = divmod(rest, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def clock(ts):
    return time.strftime("%H:%M", time.localtime(ts))


def kcal_text(kcal):
    return f"about {kcal} kcal" if kcal is not None else "calories unknown"


def number(value):
    return f"{value:.1f}".rstrip("0").rstrip(".") if value < 10 else str(round(value))


def nutrients_text(found, keys=SPOKEN):
    """"protein 32 g, carbs 80 g, fat 20 g" for the keys that are there."""
    if not found:
        return ""
    units = {key: (word, unit) for key, word, unit in NUTRIENTS}
    return ", ".join(f"{units[k][0]} {number(found[k])} {units[k][1]}" for k in keys if k in found)


def counted(rows):
    """"1 meal, 2 snacks and 1 drink", in that order, for entries of any kind."""
    parts = []
    for kind in KINDS:
        count = sum(1 for m in rows if m["kind"] == kind)
        if count:
            parts.append(f"{count} {kind}{'s' * (count != 1)}")
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts) or "0 meals"


def logged_text(meal, now=None):
    total = today_total(now)
    what = meal["what"] + (f" as a {meal['kind']}" if meal["kind"] != MEAL else "")
    if meal["kcal"] is None:
        return f"Logged {what}, but the calorie estimate failed. Today {total} kcal so far."
    said = nutrients_text(meal["nutrients"], ("protein_g", "carbs_g", "fat_g"))
    extra = f" ({said})" if said else ""
    return f"Logged {what}, {kcal_text(meal['kcal'])}{extra}. Today {total} kcal so far."


def creatine_today(now=None, sums=None):
    """Today's creatine as creatine.summary gives it: the powder's ml and estimated grams, the food's, the total."""
    now = time.time() if now is None else now
    sums = sums or today_sums(now)
    return creatine.summary(day_of(now).isoformat(), sums["nutrients"].get("creatine_g", 0))


def creatine_amounts(found):
    return f"{number(found['ml'])} ml in {found['doses']} dose{'s' * (found['doses'] != 1)}, about {number(found['supplement_g'])} g"


def creatine_line(found, taken):
    """The creatine line of meal_status: whether it is taken, how much, and the food's share. All estimates."""
    food = f"about {number(found['food_g'])} g"
    if found["ml"]:
        return (f"Creatine: taken today. Powder {creatine_amounts(found)} (estimate at {number(found['density'])} g/ml); "
                f"food {food}; total about {number(found['total_g'])} g.")
    if taken:
        return "Creatine: taken today. Amount not logged." + (f" Food {food}." if found["food_g"] else "")
    return "Creatine: not taken yet today." + (f" Food so far {food}." if found["food_g"] else "")


def creatine_logged_text(meal):
    """What meal_log adds when the text names creatine: the dose it read, and the day's powder so far, or what to do when it gave no ml."""
    if not creatine.CREATINE.search(meal["text"] or ""):
        return ""
    doses = creatine.meal_doses(meal["id"])
    if not doses:
        return (f" No ml came with the creatine, so no dose is counted: ask him how many ml, then log it again with the ml "
                f"and take this entry off with meal_remove {meal['id']}.")
    found = creatine.summary(creatine.day_of(meal["ts"]))
    return (f" Creatine {number(sum(doses))} ml, about {number(creatine.grams(sum(doses)))} g. That day's powder so far: "
            f"{creatine_amounts(found)}, estimated.")


def since_meal_text(now=None):
    now = time.time() if now is None else now
    latest = last(now)
    if latest is None:
        return "No real meal logged yet."
    return f"Last real meal: {latest['what']}, {since_text(now - latest['ts'])} ago."


def recent_line(meal):
    line = f"[{meal['id']}] {time.strftime('%a %H:%M', time.localtime(meal['ts']))} {meal['what']} ({meal['kind']})"
    line += f" from {meal['app']}" if meal["app"] else ""
    line += f" {meal['kcal']} kcal" if meal["kcal"] is not None else ""
    if meal["nutrients"] and "protein_g" in meal["nutrients"]:
        line += f", {number(meal['nutrients']['protein_g'])} g protein"
    return line


def twins_text(rows):
    """One line on the entries that may be the same food logged here and in another app, or None."""
    by_id = {m["id"]: m for m in rows}
    pairs = [f"[{a}] {by_id[a]['what']} from {by_id[a]['app']} and [{b}] {by_id[b]['what']}" for a, b in twins(rows).items()]
    if not pairs:
        return None
    return ("Maybe the same food logged twice: " + "; ".join(pairs[:3]) + ". Both are kept and both count; "
            "meal_remove takes one off, only when he says which.")


def status_text(now=None):
    now = time.time() if now is None else now
    latest = last(now)
    lines = []
    if latest is None:
        lines.append("No real meal logged yet.")
    else:
        lines.append(f"Last meal: {latest['what']}, {since_text(now - latest['ts'])} ago at {clock(latest['ts'])}, "
                     f"{kcal_text(latest['kcal'])}.")
    small = small_since(latest, now)
    if small:
        lines.append(("Since then" if latest else "Today") + " only " + ", ".join(
            f"{m['what']} ({m['kind']}, {since_text(now - m['ts'])} ago)" for m in small[:RECENT]) + ".")
    often = usual(now)
    if often is not None:
        lines.append(f"He usually eats around {usual_clock(often)}.")
    from .. import checkins

    lines.append(checkins.meal_ask_line(now))
    rows = today_meals(now)
    sums = day_sums(rows)
    line = f"Today since {DAY_ROLL_H:02d}:00: {sums['kcal']} kcal over {counted(rows)}"
    lines.append(line + (f", {sums['without_kcal']} without an estimate." if sums["without_kcal"] else "."))
    if any(key in sums["nutrients"] for key in SPOKEN):
        line = f"Nutrients today, estimated: {nutrients_text(sums['nutrients'])}"
        missing = sums["without_nutrients"]
        lines.append(line + (f"; {missing} {'entries' if missing != 1 else 'entry'} without nutrients." if missing else "."))
    from . import goals, health

    lines.extend(goals.status_lines(now))
    burned = health.meals_line(now)
    if burned:
        lines.append(burned)
    found = creatine_today(now, sums)
    lines.append(creatine_line(found, bool(found["ml"] or checkins.creatine_done(now, keep=False))))
    rows = recent()
    if rows:
        lines.append("Recent: " + "; ".join(recent_line(m) for m in rows))
        same = twins_text(rows)
        if same:
            lines.append(same)
    return "\n".join(lines)


def card_state(now=None):
    now = time.time() if now is None else now
    latest = last(now)
    sums = today_sums(now)
    return {
        "last": {k: latest[k] for k in ("id", "ts", "what", "kcal")} if latest else None,
        "today_kcal": sums["kcal"],
        "today": sums,
        "now": now,
    }


def call(name, arguments):
    arguments = arguments or {}
    try:
        if name == "meal_log":
            meal = log(arguments.get("text"), source="diablo", ago_min=arguments.get("minutes_ago"),
                       kind=arguments.get("kind"))
            return logged_text(meal) + creatine_logged_text(meal)
        if name == "meal_status":
            return status_text()
        if name == "meal_kind":
            meal = set_kind(arguments.get("kind"), arguments.get("id"))
            return f"{meal['what']} is a {meal['kind']} now. {since_meal_text()}"
        if name == "meal_remove":
            meal = remove(arguments.get("id"))
            return f"Removed {meal['what']} from {time.strftime('%a %H:%M', time.localtime(meal['ts']))}."
    except MealError as error:
        return f"not done: {error}"
    raise LookupError(name)


def act(action, args):
    from . import deficit, goals

    source = str(args.get("source") or "app")[:20]
    try:
        if action == "log":
            if args.get("items"):
                meal = log_items(args.get("items"), source=source, ago_min=args.get("minutes_ago"),
                                 client_id=args.get("client_id"), what=args.get("what"), photo=args.get("photo"),
                                 kind=args.get("kind"))
            else:
                meal = log(args.get("text"), source=source, ago_min=args.get("minutes_ago"),
                           client_id=args.get("client_id"), kind=args.get("kind"))
            return f"{meal['what']}, {kcal_text(meal['kcal'])}."
        if action == "edit":
            meal = edit(args.get("id"), args.get("items"), what=args.get("what"))
            return f"{meal['what']}, {kcal_text(meal['kcal'])}."
        if action == "kind":
            meal = set_kind(args.get("kind"), args.get("id"))
            return f"{meal['what']}, {meal['kind']}."
        if action == "keep":
            return f"Both kept: {keep_both(args.get('id'))['what']}."
        if action == "reestimate":
            meal = reestimate(args.get("id"))
            return f"{meal['what']}, {kcal_text(meal['kcal'])}."
        if action == "remove":
            return f"Removed {remove(args.get('id'))['what']}."
        if action == "target":
            goals.set_target(args.get("key"), args.get("low"), args.get("high"))
            return "Target saved."
        if action == "body":
            deficit.set_body(args)
            return "Saved."
        if action == "status":
            return status_text()
    except MealError as error:
        raise ActFailed(str(error))
    raise ValueError(f"meals has no action {action}")


def room(now=None, sums=None):
    """The app's Meals room: today's sums and the latest meals with their foods, each with the start of
    the meal day it counts for, so the app groups them by the hub's own 04:00 roll."""
    now = time.time() if now is None else now
    rows = [shape(r) for r in store.meals(limit=ROOM_MEALS)]
    same = twins(rows)
    return {
        "kind": "meals", "title": TITLE,
        "day_start": day_start(now),
        "today": sums or today_sums(now),
        "creatine": creatine_today(now, sums),
        "meals": [dict(m, day=day_start(m["ts"]), twin=same.get(m["id"])) for m in rows],
        "keys": [{"key": k, "label": w, "unit": u} for k, w, u in NUTRIENTS],
        "now": now,
    }


def targets():
    """The daily targets he has set, by key; none is ever made up: food.target_kcal and meals.target.<nutrient>."""
    asked = [("kcal", settings.get("food.target_kcal"))] + [(key, settings.get(f"meals.target.{key}")) for key in KEYS if key not in NO_TARGET]
    return {key: value for key, value in ((key, _amount(raw)) for key, raw in asked) if value}


def day_row(day, rows, now):
    """One day of the history. state is none with nothing logged, running for today, part when the log plainly
    misses something (an entry without calories, only snacks and drinks, or under DAY_KCAL_MIN in all), else
    whole. have counts the entries that carry each nutrient. balance is eaten minus burned, only where both
    sides are whole, or both are still running and the burn is read up to about now."""
    from . import health

    sums = day_sums(rows)
    if day == day_of(now):
        state = "running"
    elif not rows:
        state = "none"
    else:
        state = "part" if sums["without_kcal"] or not sums["kinds"][MEAL] or sums["kcal"] < DAY_KCAL_MIN else "whole"
    burned = health.burn_on(day, now)
    kcal = sums["kcal"] if any(m["kcal"] is not None for m in rows) else None
    even = burned and kcal is not None and state in ("whole", "running") and burned["state"] == state
    even = even and (state == "whole" or now - burned["until"] <= BURN_LATE_S)
    return {
        "day": day.isoformat(), "state": state, "kcal": kcal, "entries": len(rows), "kinds": sums["kinds"],
        "without_kcal": sums["without_kcal"], "nutrients": sums["nutrients"],
        "have": {key: count for key in KEYS if (count := sum(1 for m in rows if key in (m["nutrients"] or {})))},
        "burned": burned, "balance": kcal - burned["kcal"] if even else None,
    }


def wanted_days(since, until, today):
    """since and until as dates, until at most today; raises MealError on anything else."""
    try:
        first, last_day = dt.date.fromisoformat(str(since)), min(dt.date.fromisoformat(str(until)), today)
    except ValueError:
        raise MealError("since and until are dates like 2026-03-10")
    if (last_day - first).days >= MAX_DAYS:
        raise MealError(f"at most {MAX_DAYS} days at a time")
    return [first + dt.timedelta(days=i) for i in range((last_day - first).days + 1)]


def day_rows(asked, now):
    """day_row() for each of the dates asked, which follow one another."""
    by_day = {}
    if asked:
        for row in store.meals(since=start_of(asked[0]), until=min(now, start_of(asked[-1] + dt.timedelta(days=1)))):
            by_day.setdefault(day_of(row["ts"]), []).append(shape(row))
    return [day_row(day, by_day.get(day, []), now) for day in asked]


def recent_days(now):
    """day_row() for the last deficit.WINDOW finished days, what targets and pace rest on."""
    from . import deficit

    today = day_of(now)
    return day_rows([today - dt.timedelta(days=i) for i in range(deficit.WINDOW, 0, -1)], now)


def days(since, until, detail=None, average=None, now=None):
    """The history the app draws: a row per day from since to until, days without food included, each with its
    marks against his targets (goals), the pace of the last finished days (deficit.pace), with detail the entries
    of that one day and what matters most on it, and with average the means of the full days from that date on."""
    from . import deficit, goals

    now = time.time() if now is None else now
    today = day_of(now)
    asked = wanted_days(since, until, today)
    recent = recent_days(now)
    aims = goals.every(recent, now)
    rows = [dict(row, marks=goals.marks(row, aims)) for row in day_rows(asked, now)]
    oldest = store.first_meal()
    out = {
        "today": today.isoformat(), "first": day_of(oldest).isoformat() if oldest is not None else None,
        "targets": targets(), "estimated": True, "now": now,
        "days": rows, "goals": list(aims.values()), "pace": deficit.pace(recent, now),
    }
    if detail:
        [day] = wanted_days(detail, detail, today) or [None]
        row = next((row for row in rows if row["day"] == detail), None)
        listed = day_meals(day, now) if day else []
        out["detail"] = {"day": detail, "meals": listed,
                         "focus": goals.focus(row["marks"], aims, row["state"] == "running") if row else None,
                         "creatine": creatine.summary(detail, day_sums(listed)["nutrients"].get("creatine_g", 0))}
    if average:
        wanted_days(average, average, today)
        out["average"] = goals.average([row for row in rows if row["day"] >= average], aims)
    return out


def goal_detail(key, since, until, now=None):
    """One target with the foods that gave the most of it from since to until."""
    from . import goals

    now = time.time() if now is None else now
    if key not in goals.KINDS:
        raise MealError(f"no target called {key}")
    asked = wanted_days(since, until, day_of(now))
    rows = [shape(r) for r in store.meals(since=start_of(asked[0]), until=min(now, start_of(asked[-1] + dt.timedelta(days=1)) - 1e-3))] if asked else []
    found, total = goals.foods(key, rows)
    return {"goal": goals.every(recent_days(now), now)[key], "foods": found, "total": total}


def day_meals(day, now):
    """One day's entries newest first, each with the entry near it that may be the same food."""
    start, end = start_of(day), min(now, start_of(day + dt.timedelta(days=1)))
    near = [shape(r) for r in store.meals(since=start - TWIN_S, until=end + TWIN_S)]
    same = twins(near)
    return [dict(m, day=start, twin=same.get(m["id"])) for m in near if day_of(m["ts"]) == day and m["ts"] <= now]


def panel(section):
    now = time.time()
    latest = last(now)
    sums = today_sums(now)
    stats = [
        {"label": S["since"], "value": since_text(now - latest["ts"]) if latest else S["none"], "icon": "clock"},
        {"label": S["today"], "value": str(sums["kcal"]), "unit": "kcal", "icon": "flame"},
    ]
    if "protein_g" in sums["nutrients"]:
        stats.append({"label": S["protein"], "value": number(sums["nutrients"]["protein_g"]), "unit": "g", "icon": "insights"})
    found = creatine_today(now, sums)
    if found["total_g"]:
        stats.append({"label": S["creatine"], "value": number(found["total_g"]), "unit": "g est.", "icon": "insights"})
    blocks = [room(now, sums), {"kind": "stats", "title": TITLE, "items": stats}]

    def detail(m):
        parts = [f"{m['kcal']} kcal"] if m["kcal"] is not None else []
        if m["nutrients"]:
            parts.append(nutrients_text(m["nutrients"], ("protein_g", "carbs_g", "fat_g")))
        return ", ".join(parts)

    blocks.append({"kind": "list", "title": S["list"], "icon": "clock", "empty": S["empty"], "items": [{
        "title": m["what"],
        "detail": detail(m),
        "trailing": time.strftime("%a %H:%M", time.localtime(m["ts"])),
        "actions": [{"label": S["remove"], "danger": True, "act": {"module": ID, "action": "remove", "args": {"id": m["id"]}}}],
    } for m in recent()]})
    blocks.append({"kind": "actions", "items": [{"label": S["add"], "icon": "add", "say": "I ate ", "send": False}]})
    return blocks

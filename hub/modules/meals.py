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
"""

import asyncio
import base64
import concurrent.futures
import datetime as dt
import json
import logging
import re
import subprocess
import time
from pathlib import Path

from .. import db, settings
from .common import ActFailed

log_ = logging.getLogger(__name__)

ID = "meals"
TITLE = "Meals"
WRITES = ("meal_log", "meal_remove")
CACHES = ()

MODEL = "claude-opus-5-5"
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
ROOM_MEALS = 30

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
)
KEYS = tuple(key for key, _, _ in NUTRIENTS)
MACROS = KEYS[:7]
SPOKEN = ("protein_g", "carbs_g", "fat_g", "fibre_g", "sugar_g", "salt_g")
CONFIDENCE = ("high", "medium", "low")

S = {
    "since": "Since last meal",
    "today": "Today",
    "protein": "Protein",
    "list": "Meals",
    "empty": "No meals logged yet, sir.",
    "remove": "Remove",
    "add": "Log a meal",
    "none": "nothing logged",
}

AMOUNTS = (
    "kcal and nutrients from typical food composition data for that weight: protein_g, carbs_g "
    "(all carbohydrate, sugar included), fat_g, saturated_fat_g, fibre_g, sugar_g and salt_g in grams, "
    "calcium_mg, iron_mg, potassium_mg and vitamin_c_mg in milligrams"
)

ESTIMATE_SYSTEM = (
    "You read a short note about a meal someone ate, typed or dictated, so words may be misheard. "
    "Estimate what it holds. items lists each food with its weight in grams as eaten, for a typical adult "
    f"portion when no amount is given, and its {AMOUNTS}. kcal is the total, your best single number, "
    "and the items' kcal add up to it. minutes_ago is how long ago it was eaten when the note says so "
    "(\"two hours ago\" is 120, \"at breakfast\" with no clock time is your best guess from the words, "
    "\"just had\" is 0), and 0 when it does not say. what is a short clean summary of the meal, sentence "
    "case, at most 60 characters, without calories or times."
)

ITEMS_SYSTEM = (
    "You get foods someone ate, one per line, most with a weight in grams. Give one item per line, in the "
    "same order: its name as given, its weight in grams (as given, or a typical adult portion when the line "
    f"has none), and its {AMOUNTS}."
)

PHOTO_SYSTEM = (
    "You look at a photo of a meal someone is eating or just ate, and list what is on it so it can be "
    "logged. Give each distinct food or drink as one item: a short name in sentence case that says what "
    "it is and how it is cooked, with a count where you can count pieces (\"2 fried eggs\", \"3 slices of "
    "salami\"), and its weight in grams as served. Judge weight from the scale in the picture: a dinner "
    "plate is about 26 cm across, a side plate 20 cm, a cereal bowl 15 cm, a fork 19 cm long, a teaspoon "
    "14 cm, a drinks can 6.6 cm wide, a hand about 9 cm across the knuckles. Count sauces, dressings, oil "
    f"and drinks you can see. For each item give its {AMOUNTS}, and confidence high, medium or low for "
    "how sure you are of both what it is and how much there is. what is a short summary of the meal, "
    "sentence case, at most 60 characters. seen says in a few words what the photo shows. food is false "
    "when the photo shows no food or drink, and then items is empty.\n\n"
    "Answer with one JSON object and nothing else:\n"
    "{\"food\": true, \"what\": \"...\", \"seen\": \"...\", \"items\": [{\"name\": \"...\", \"grams\": 150, "
    "\"kcal\": 200, \"protein_g\": 4.5, \"carbs_g\": 40, \"fat_g\": 1.2, \"saturated_fat_g\": 0.3, "
    "\"fibre_g\": 0.6, \"sugar_g\": 0.1, \"salt_g\": 0, \"calcium_mg\": 15, \"iron_mg\": 0.3, "
    "\"potassium_mg\": 55, \"vitamin_c_mg\": 0, \"confidence\": \"high\"}]}"
)

ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "grams": {"type": "integer"},
        "kcal": {"type": "integer"},
        **{key: {"type": "number"} for key in KEYS},
    },
    "required": ["name", "grams", "kcal", *MACROS],
}

ESTIMATE_SCHEMA = {
    "type": "object",
    "properties": {
        "kcal": {"type": "integer"},
        "items": {"type": "array", "items": ITEM_SCHEMA},
        "minutes_ago": {"type": "integer"},
        "what": {"type": "string"},
    },
    "required": ["kcal", "items", "minutes_ago", "what"],
}

ITEMS_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": ITEM_SCHEMA}},
    "required": ["items"],
}

TOOLS = [
    {
        "name": "meal_log",
        "description": (
            "Log a meal Marcus ate. Call it whenever he says he ate, is eating or just had something, in chat "
            "or by voice: \"I just had a sandwich\" is meal_log with text \"a sandwich\". Put his words in text, "
            "amounts included. minutes_ago only when he said when (\"pasta two hours ago\" is 120); left out, "
            "the time is read from his words or taken as now. Calories and nutrients are estimated for you. "
            "When he sends a photo of what he ate, put what you see in text with amounts in grams (\"about 150 g "
            "rice and 120 g grilled chicken\"). Say what you logged and the calories in one short line, never a "
            "lecture about food."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "what he ate, in his words, like \"two eggs and toast\""},
                "minutes_ago": {"type": "integer", "description": "how many minutes ago he ate it, when he said"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "meal_status",
        "description": (
            "Marcus's meals: how long since he last ate, what it was, today's calories and estimated nutrients "
            "(protein, carbohydrate, fat, fibre, sugar and salt; the day starts at 04:00), and the last meals "
            "with their ids for meal_remove."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "meal_remove",
        "description": "Take a meal off the log by its id from meal_status, when he says it was wrong or logged twice.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer", "description": "the meal's id from meal_status"}},
            "required": ["id"],
        },
    },
]


class MealError(ValueError):
    pass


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


def _amount(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or not 0 <= number <= MAX_AMOUNT:
        return None
    return round(number, 1)


def amounts(source):
    """The nutrients in a dict, only the known keys with sane numbers, or None when there are none."""
    if not isinstance(source, dict):
        return None
    out = {}
    for key in KEYS:
        value = _amount(source.get(key))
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
                total[key] = round(total.get(key, 0) + found[key], 1)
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
        out["n"] = {k: round(min(v * factor, MAX_AMOUNT), 1) for k, v in food["n"].items()}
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
    from (base) keeps that item's numbers per gram at its new weight; a new or renamed one is estimated
    again, all of them in one call. One the estimate missed is kept with unknown calories."""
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
    for row in db.meals(since=now - 2 * 86400 - MAX_AGO_MIN * 60):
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


def log(text, source="diablo", now=None, ago_min=None, client_id=None):
    now = time.time() if now is None else now
    text = clean(text)
    if not text:
        raise MealError("nothing to log: say what he ate")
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
    meal_id = db.add_meal(now - ago * 60, text, kcal, detail, source, created=now)
    return shape(db.meal(meal_id))


def foods_text(foods):
    return ", ".join(f"{f['name']} {f['grams']} g" if f.get("grams") else f["name"] for f in foods)


def log_items(raw_items, source="app", now=None, ago_min=None, client_id=None, what=None, photo=None):
    """A meal from a list of foods he confirmed, from a photo or typed in the app."""
    now = time.time() if now is None else now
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
    meal_id = db.add_meal(now - ago * 60, text, sum_kcal(foods), detail, source, created=now)
    return shape(db.meal(meal_id))


def _row(meal_id):
    number = _int(str(meal_id if meal_id is not None else "").strip().lstrip("#") or None, 1, 2 ** 62)
    if number is None:
        raise MealError("give the meal's id from meal_status")
    row = db.meal(number)
    if row is None:
        raise MealError(f"no meal {number}")
    return row


def edit(meal_id, raw_items, what=None, now=None):
    """He corrected a logged meal's foods: the same rules as a confirmed photo."""
    row = _row(meal_id)
    foods, asked = settle(raw_items)
    if not foods:
        raise MealError("a meal needs at least one food; remove it instead")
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
    db.update_meal(row["id"], sum_kcal(foods), detail, text=clean(foods_text(foods)))
    return shape(db.meal(row["id"]))


def reestimate(meal_id):
    """Reads a meal's text again, for a meal from before nutrients or one whose estimate failed."""
    row = _row(meal_id)
    guess = estimate(row["text"])
    if guess is None:
        raise MealError("the estimate failed, try again in a moment")
    detail = dict(row.get("detail") or {})
    detail.update({"items": guess["items"], "estimated": True, "model": MODEL, "partial": False})
    detail["what"] = detail.get("what") or guess["what"] or short(row["text"])
    found = sum_amounts(guess["items"])
    if found:
        detail["nutrients"] = found
    db.update_meal(row["id"], guess["kcal"], detail)
    return shape(db.meal(row["id"]))


def shape(row):
    if row is None:
        return None
    detail = row.get("detail") or {}
    return {
        "id": row["id"],
        "ts": row["ts"],
        "what": detail.get("what") or short(row["text"]),
        "kcal": row["kcal"],
        "items": detail.get("items") or [],
        "nutrients": detail.get("nutrients") or None,
        "estimated": bool(detail.get("estimated")),
        "partial": bool(detail.get("partial")),
        "photo": detail.get("photo"),
        "text": row["text"],
        "source": row["source"],
    }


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


def last():
    rows = db.meals(limit=1)
    return shape(rows[0]) if rows else None


def day_start(now=None):
    now = time.time() if now is None else now
    day = (dt.datetime.fromtimestamp(now) - dt.timedelta(hours=DAY_ROLL_H)).date()
    return dt.datetime.combine(day, dt.time(DAY_ROLL_H)).timestamp()


def today_meals(now=None):
    now = time.time() if now is None else now
    return [shape(r) for r in db.meals(since=day_start(now), until=now)]


def today_total(now=None):
    return sum(m["kcal"] or 0 for m in today_meals(now))


def day_sums(rows):
    """A day's meals added up: kcal, the nutrients of the meals that have them, and how many have none."""
    with_n = [m for m in rows if m.get("nutrients")]
    return {
        "kcal": sum(m["kcal"] or 0 for m in rows),
        "meals": len(rows),
        "nutrients": sum_amounts(with_n) or {},
        "with_nutrients": len(with_n),
        "without_nutrients": len(rows) - len(with_n),
        "without_kcal": sum(1 for m in rows if m["kcal"] is None or m["partial"]),
        "estimated": True,
    }


def today_sums(now=None):
    return day_sums(today_meals(now))


def recent(limit=RECENT):
    return [shape(r) for r in db.meals(limit=limit)]


def remove(meal_id):
    row = _row(meal_id)
    if not db.remove_meal(row["id"]):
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


def logged_text(meal, now=None):
    total = today_total(now)
    if meal["kcal"] is None:
        return f"Logged {meal['what']}, but the calorie estimate failed. Today {total} kcal so far."
    said = nutrients_text(meal["nutrients"], ("protein_g", "carbs_g", "fat_g"))
    extra = f" ({said})" if said else ""
    return f"Logged {meal['what']}, {kcal_text(meal['kcal'])}{extra}. Today {total} kcal so far."


def recent_line(meal):
    line = f"[{meal['id']}] {time.strftime('%a %H:%M', time.localtime(meal['ts']))} {meal['what']}"
    line += f" {meal['kcal']} kcal" if meal["kcal"] is not None else ""
    if meal["nutrients"] and "protein_g" in meal["nutrients"]:
        line += f", {number(meal['nutrients']['protein_g'])} g protein"
    return line


def status_text(now=None):
    now = time.time() if now is None else now
    latest = last()
    lines = []
    if latest is None:
        lines.append("No meal logged yet.")
    else:
        lines.append(f"Last meal: {latest['what']}, {since_text(now - latest['ts'])} ago at {clock(latest['ts'])}, "
                     f"{kcal_text(latest['kcal'])}.")
    sums = today_sums(now)
    count = sums["meals"]
    line = f"Today since {DAY_ROLL_H:02d}:00: {sums['kcal']} kcal over {count} meal{'s' * (count != 1)}"
    lines.append(line + (f", {sums['without_kcal']} without an estimate." if sums["without_kcal"] else "."))
    if sums["nutrients"]:
        line = f"Nutrients today, estimated: {nutrients_text(sums['nutrients'])}"
        missing = sums["without_nutrients"]
        lines.append(line + (f"; {missing} meal{'s' * (missing != 1)} without nutrients." if missing else "."))
    from . import health

    burned = health.meals_line(now)
    if burned:
        lines.append(burned)
    rows = recent()
    if rows:
        lines.append("Recent: " + "; ".join(recent_line(m) for m in rows))
    return "\n".join(lines)


def card_state(now=None):
    now = time.time() if now is None else now
    latest = last()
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
            meal = log(arguments.get("text"), source="diablo", ago_min=arguments.get("minutes_ago"))
            return logged_text(meal)
        if name == "meal_status":
            return status_text()
        if name == "meal_remove":
            meal = remove(arguments.get("id"))
            return f"Removed {meal['what']} from {time.strftime('%a %H:%M', time.localtime(meal['ts']))}."
    except MealError as error:
        return f"not done: {error}"
    raise LookupError(name)


def act(action, args):
    source = str(args.get("source") or "app")[:20]
    try:
        if action == "log":
            if args.get("items"):
                meal = log_items(args.get("items"), source=source, ago_min=args.get("minutes_ago"),
                                 client_id=args.get("client_id"), what=args.get("what"), photo=args.get("photo"))
            else:
                meal = log(args.get("text"), source=source, ago_min=args.get("minutes_ago"),
                           client_id=args.get("client_id"))
            return f"{meal['what']}, {kcal_text(meal['kcal'])}."
        if action == "edit":
            meal = edit(args.get("id"), args.get("items"), what=args.get("what"))
            return f"{meal['what']}, {kcal_text(meal['kcal'])}."
        if action == "reestimate":
            meal = reestimate(args.get("id"))
            return f"{meal['what']}, {kcal_text(meal['kcal'])}."
        if action == "remove":
            return f"Removed {remove(args.get('id'))['what']}."
        if action == "status":
            return status_text()
    except MealError as error:
        raise ActFailed(str(error))
    raise ValueError(f"meals has no action {action}")


def room(now=None, sums=None):
    """The app's Meals room: today's sums and the latest meals with their foods, each with the start of
    the meal day it counts for, so the app groups them by the hub's own 04:00 roll."""
    now = time.time() if now is None else now
    return {
        "kind": "meals", "title": TITLE,
        "day_start": day_start(now),
        "today": sums or today_sums(now),
        "meals": [dict(m, day=day_start(m["ts"])) for m in (shape(r) for r in db.meals(limit=ROOM_MEALS))],
        "keys": [{"key": k, "label": w, "unit": u} for k, w, u in NUTRIENTS],
        "now": now,
    }


def panel(section):
    now = time.time()
    latest = last()
    sums = today_sums(now)
    stats = [
        {"label": S["since"], "value": since_text(now - latest["ts"]) if latest else S["none"], "icon": "clock"},
        {"label": S["today"], "value": str(sums["kcal"]), "unit": "kcal", "icon": "flame"},
    ]
    if "protein_g" in sums["nutrients"]:
        stats.append({"label": S["protein"], "value": number(sums["nutrients"]["protein_g"]), "unit": "g", "icon": "insights"})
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

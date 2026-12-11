"""Meals: what he ate and when, with a calorie estimate, in the hub's database.

A meal is logged from free text, typed or dictated: in chat or by voice through meal_log, from the
app through act, and from the desktop's meal card through POST /v1/meals. A model reads the text
and gives the calories with a short breakdown, a clean summary, and how long ago he ate when he
said so. When the estimate fails the meal is kept anyway, with no calories, so a log is never lost.
The day rolls at 04:00 local time, so a late snack counts for the evening it belongs to.
"""

import datetime as dt
import logging
import re
import time

from .. import db, owner
from .common import ActFailed

log_ = logging.getLogger(__name__)

ID = "meals"
TITLE = "Meals"
WRITES = ("meal_log", "meal_remove")
CACHES = ()

MODEL = "claude-opus-5-5"
EFFORT = "medium"
ESTIMATE_TIMEOUT = 60
DAY_ROLL_H = 4
MAX_TEXT = 400
MAX_WHAT = 60
MAX_KCAL = 10000
MAX_AGO_MIN = 48 * 60
RECENT = 8

S = {
    "since": "Since last meal",
    "today": "Today",
    "list": "Meals",
    "empty": f"No meals logged yet, {owner.title()}.",
    "remove": "Remove",
    "add": "Log a meal",
    "none": "nothing logged",
}

ESTIMATE_SYSTEM = (
    "You read a short note about a meal someone ate, typed or dictated, so words may be misheard. "
    "Estimate its calories. kcal is the total, your best single number, for a typical adult portion when "
    "no amount is given. items lists each food with its own kcal, and they add up to kcal. minutes_ago is "
    "how long ago it was eaten when the note says so (\"two hours ago\" is 120, \"at breakfast\" with no "
    "clock time is your best guess from the words, \"just had\" is 0), and 0 when it does not say. what "
    "is a short clean summary of the meal, sentence case, at most 60 characters, without calories or times."
)

ESTIMATE_SCHEMA = {
    "type": "object",
    "properties": {
        "kcal": {"type": "integer"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "kcal": {"type": "integer"}},
                "required": ["name", "kcal"],
            },
        },
        "minutes_ago": {"type": "integer"},
        "what": {"type": "string"},
    },
    "required": ["kcal", "items", "minutes_ago", "what"],
}

TOOLS = [
    {
        "name": "meal_log",
        "description": (
            f"Log a meal {owner.called()} ate. Call it whenever he says he ate, is eating or just had something, in chat "
            "or by voice: \"I just had a sandwich\" is meal_log with text \"a sandwich\". Put his words in text, "
            "amounts included. minutes_ago only when he said when (\"pasta two hours ago\" is 120); left out, "
            "the time is read from his words or taken as now. Calories are estimated for you. Say what you "
            "logged and the calories in one short line, never a lecture about food."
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
            f"{owner.cap()}'s meals: how long since he last ate, what it was, today's calories (the day starts at "
            "04:00), and the last meals with their ids for meal_remove."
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


def _int(value, low, high):
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return None
    return number if low <= number <= high else None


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
    items = []
    for item in out.get("items") or []:
        if isinstance(item, dict) and clean(item.get("name"), MAX_WHAT):
            items.append({"name": short(item.get("name")), "kcal": _int(item.get("kcal"), 0, MAX_KCAL)})
    return {
        "kcal": kcal,
        "items": items,
        "minutes_ago": _int(out.get("minutes_ago"), 0, MAX_AGO_MIN) or 0,
        "what": short(out.get("what")),
    }


def already(client_id, now):
    """The meal a client already logged under this id, so a retry after a lost answer adds nothing."""
    if not client_id:
        return None
    for row in db.meals(since=now - 2 * 86400 - MAX_AGO_MIN * 60):
        if (row.get("detail") or {}).get("client_id") == client_id:
            return shape(row)
    return None


def log(text, source="diablo", now=None, ago_min=None, client_id=None):
    now = time.time() if now is None else now
    text = clean(text)
    if not text:
        raise MealError("nothing to log: say what he ate")
    client_id = str(client_id or "").strip()[:64] or None
    seen = already(client_id, now)
    if seen:
        return seen
    if ago_min is not None:
        try:
            ago_min = min(max(int(round(float(ago_min))), 0), MAX_AGO_MIN)
        except (TypeError, ValueError, OverflowError):
            raise MealError("minutes_ago must be a number of minutes")
    guess = estimate(text)
    ago = ago_min
    if ago is None:
        ago = guess["minutes_ago"] if guess else 0
    what = (guess and guess["what"]) or short(text)
    detail = {"what": what, "items": guess["items"] if guess else [], "estimated": guess is not None}
    if guess:
        detail["model"] = MODEL
    if client_id:
        detail["client_id"] = client_id
    kcal = guess["kcal"] if guess else None
    meal_id = db.add_meal(now - ago * 60, text, kcal, detail, source, created=now)
    return shape(db.meal(meal_id))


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
        "text": row["text"],
        "source": row["source"],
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


def recent(limit=RECENT):
    return [shape(r) for r in db.meals(limit=limit)]


def remove(meal_id):
    number = _int(str(meal_id if meal_id is not None else "").strip().lstrip("#") or None, 1, 2 ** 62)
    if number is None:
        raise MealError("give the meal's id from meal_status")
    row = db.meal(number)
    if row is None or not db.remove_meal(number):
        raise MealError(f"no meal {number}")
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


def logged_text(meal, now=None):
    total = today_total(now)
    if meal["kcal"] is None:
        return f"Logged {meal['what']}, but the calorie estimate failed. Today {total} kcal so far."
    return f"Logged {meal['what']}, {kcal_text(meal['kcal'])}. Today {total} kcal so far."


def recent_line(meal):
    line = f"[{meal['id']}] {time.strftime('%a %H:%M', time.localtime(meal['ts']))} {meal['what']}"
    return line + (f" {meal['kcal']} kcal" if meal["kcal"] is not None else "")


def status_text(now=None):
    now = time.time() if now is None else now
    latest = last()
    lines = []
    if latest is None:
        lines.append("No meal logged yet.")
    else:
        lines.append(f"Last meal: {latest['what']}, {since_text(now - latest['ts'])} ago at {clock(latest['ts'])}, "
                     f"{kcal_text(latest['kcal'])}.")
    meals_today = today_meals(now)
    unknown = sum(1 for m in meals_today if m["kcal"] is None)
    line = f"Today since {DAY_ROLL_H:02d}:00: {today_total(now)} kcal over {len(meals_today)} meal{'s' * (len(meals_today) != 1)}"
    lines.append(line + (f", {unknown} without an estimate." if unknown else "."))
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
    return {
        "last": {k: latest[k] for k in ("id", "ts", "what", "kcal")} if latest else None,
        "today_kcal": today_total(now),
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
    try:
        if action == "log":
            meal = log(args.get("text"), source=str(args.get("source") or "app")[:20], ago_min=args.get("minutes_ago"))
            return f"{meal['what']}, {kcal_text(meal['kcal'])}."
        if action == "remove":
            return f"Removed {remove(args.get('id'))['what']}."
        if action == "status":
            return status_text()
    except MealError as error:
        raise ActFailed(str(error))
    raise ValueError(f"meals has no action {action}")


def panel(section):
    now = time.time()
    latest = last()
    blocks = [{"kind": "stats", "title": TITLE, "items": [
        {"label": S["since"], "value": since_text(now - latest["ts"]) if latest else S["none"], "icon": "clock"},
        {"label": S["today"], "value": str(today_total(now)), "unit": "kcal", "icon": "flame"},
    ]}]
    blocks.append({"kind": "list", "title": S["list"], "icon": "clock", "empty": S["empty"], "items": [{
        "title": m["what"],
        "detail": f"{m['kcal']} kcal" if m["kcal"] is not None else "",
        "trailing": time.strftime("%a %H:%M", time.localtime(m["ts"])),
        "actions": [{"label": S["remove"], "danger": True, "act": {"module": ID, "action": "remove", "args": {"id": m["id"]}}}],
    } for m in recent()]})
    blocks.append({"kind": "actions", "items": [{"label": S["add"], "icon": "add", "say": "I ate ", "send": False}]})
    return blocks

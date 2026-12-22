"""Groceries: one shopping list in the hub's database that the phone, the desktop and Diablo share.

An item is a row that moves through states: need (on the list), got (ticked in the shop), home
(cleared off the list, bought and in the kitchen), then used or tossed; dropped is an item taken
off the list without buying it. The rows stay, so the counts of what he buys, uses and throws out
come from his own history and nothing else. Often bought suggests the things he rebuys, leaving
out the ones he throws out more than he uses.
"""

import re
import time

from .. import owner
from ..parts.groceries import store
from .common import ActFailed

ID = "groceries"
TITLE = "Groceries"
CACHES = ()

OPEN = ("need", "got")
AT_HOME = ("got", "home")
MAX_NAME = 60
MAX_ADD = 30
OFTEN_DAYS = 120
OFTEN_MIN = 2
OFTEN_LIMIT = 8
HOME_DAYS = 30
HOME_LIMIT = 20

S = {
    "list": "Groceries",
    "empty": "Nothing to buy, sir.",
    "home": "At home",
    "bought": "Bought",
    "remove": "Remove",
    "used": "Used up",
    "tossed": "Thrown away",
    "clear": "Clear bought",
    "add": "Add item",
    "unbought": "Mark not bought",
    "tile": "To buy",
}

ACTIONS = ("bought", "unbought", "used", "tossed", "remove")

TOOLS = owner.fill_all([
    {
        "name": "grocery_add",
        "description": (
            "Put things on {owner}'s shopping list, the one his phone and desktop show. \"Add milk to the list\" "
            "is grocery_add with items [\"milk\"]. An item already on the list is not added twice. Before adding "
            "something new, check grocery_list's often bought: he wants to rebuy the same things and waste less. "
            "Say what you added in one short line."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "items": {"type": "array", "items": {"type": "string"}, "description": "one name per item, like \"oat milk\" or \"6 eggs\""},
            },
            "required": ["items"],
        },
    },
    {
        "name": "grocery_list",
        "description": (
            "{owner}'s shopping list: what is to buy, what he ticked in the shop, what is bought and at home "
            "waiting to be used, the things he buys often with how many times, and the ones he often throws out."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "grocery_mark",
        "description": (
            "Change an item on the shopping list by its name or id. bought ticks it, unbought unticks it, remove "
            "takes it off without buying it, used and tossed close an item that is at home (used up, or thrown "
            "out). action clear moves every ticked item off the list to at home and needs no item."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "item": {"type": "string", "description": "the item's name or id from grocery_list"},
                "action": {"type": "string", "enum": [*ACTIONS, "clear"]},
            },
            "required": ["action"],
        },
    },
])


class GroceryError(ValueError):
    pass


def clean(name):
    text = re.sub(r"\s+", " ", str(name or "")).strip().strip(".,;:")
    text = text[:MAX_NAME].strip()
    return text[:1].upper() + text[1:] if text else ""


def key_of(name):
    return re.sub(r"[^\w ]+", "", clean(name).lower()).strip()


def add(names, source="diablo", now=None):
    now = time.time() if now is None else now
    if isinstance(names, str):
        names = [names]
    wanted = []
    for raw in list(names or [])[:MAX_ADD]:
        name = clean(raw)
        key = key_of(name)
        if key and key not in {k for _, k in wanted}:
            wanted.append((name, key))
    if not wanted:
        raise GroceryError("nothing to add: give at least one item name")
    added, already = [], []
    for name, key in wanted:
        outcome, shown = store.add_grocery(name, key, source, now)
        (already if outcome == "already" else added).append(shown)
    return added, already


def _ref(item):
    text = str(item if item is not None else "").strip().lstrip("#")
    return int(text) if text.isdigit() else None, key_of(text)


def find(item, states):
    item_id, key = _ref(item)
    if item_id is not None:
        row = store.grocery(item_id)
        return row if row and row["state"] in states else None
    if not key:
        return None
    rows = sorted(store.groceries(states), key=lambda r: -r["id"])
    words = key.split()
    for match in (lambda k: k == key, lambda k: all(w in k.split() for w in words)):
        for row in rows:
            if match(row["key"]):
                return row
    return None


FROM = {"bought": ("need",), "unbought": ("got",), "remove": OPEN, "used": AT_HOME, "tossed": AT_HOME}


def mark(item, action, now=None):
    now = time.time() if now is None else now
    if action == "clear":
        rows = store.groceries(("got",))
        for row in rows:
            store.set_grocery(row["id"], state="home")
        return [row["name"] for row in rows]
    if action not in FROM:
        raise GroceryError(f"no action {action!r}; use one of {', '.join([*ACTIONS, 'clear'])}")
    row = find(item, FROM[action])
    if row is None:
        where = "on the list" if action in ("bought", "unbought", "remove") else "at home"
        raise GroceryError(f"no {clean(item) or 'such item'} {where}")
    if action == "bought":
        store.set_grocery(row["id"], state="got", bought=now)
    elif action == "unbought":
        store.set_grocery(row["id"], state="need", bought=None)
    elif action == "remove":
        store.set_grocery(row["id"], state="dropped", bought=None, ended=now)
    else:
        store.set_grocery(row["id"], state=action, ended=now)
    return [row["name"]]


def history(now=None):
    now = time.time() if now is None else now
    counts = {}
    for row in store.groceries(since=now - OFTEN_DAYS * 86400):
        if row["bought"] is None:
            continue
        entry = counts.setdefault(row["key"], {"key": row["key"], "name": row["name"], "bought": 0, "used": 0, "tossed": 0, "last": 0.0})
        entry["bought"] += 1
        if row["state"] in ("used", "tossed"):
            entry[row["state"]] += 1
        if row["bought"] >= entry["last"]:
            entry["last"] = row["bought"]
            entry["name"] = row["name"]
    return counts


def wasted(entry):
    return entry["tossed"] >= 2 and entry["tossed"] > entry["used"]


def often(now=None, listed=()):
    skip = set(listed)
    rows = [e for e in history(now).values() if e["bought"] >= OFTEN_MIN and e["key"] not in skip and not wasted(e)]
    rows.sort(key=lambda e: (-(e["bought"] + e["used"]), -e["last"], e["name"]))
    return rows[:OFTEN_LIMIT]


def state(now=None):
    now = time.time() if now is None else now
    rows = store.groceries((*OPEN, "home"))
    need = [r for r in rows if r["state"] == "need"]
    got = sorted((r for r in rows if r["state"] == "got"), key=lambda r: -(r["bought"] or 0))
    home = sorted((r for r in rows if r["state"] == "home" and (r["bought"] or r["added"]) >= now - HOME_DAYS * 86400),
                  key=lambda r: -(r["bought"] or 0))[:HOME_LIMIT]
    listed = {r["key"] for r in need + got}
    return {"need": need, "got": got, "home": home, "often": often(now, listed)}


def _names(names):
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def list_text(now=None):
    now = time.time() if now is None else now
    data = state(now)
    lines = []
    lines.append(f"To buy ({len(data['need'])}): " + (", ".join(f"{r['name']} [{r['id']}]" for r in data["need"]) or "nothing"))
    if data["got"]:
        lines.append("Ticked in the shop: " + ", ".join(f"{r['name']} [{r['id']}]" for r in data["got"]))
    if data["home"]:
        lines.append("Bought and at home: " + ", ".join(
            f"{r['name']} [{r['id']}] {max(0, int((now - (r['bought'] or now)) // 86400))} d" for r in data["home"]))
    if data["often"]:
        lines.append("Often bought, not on the list: " + ", ".join(f"{e['name']} {e['bought']}x" for e in data["often"]))
    tossed = [e for e in history(now).values() if wasted(e)]
    if tossed:
        lines.append("Often thrown out: " + ", ".join(f"{e['name']} {e['tossed']} of {e['bought']}" for e in tossed))
    return "\n".join(lines)


def call(name, arguments):
    arguments = arguments or {}
    try:
        if name == "grocery_add":
            items = arguments.get("items")
            if items is None and arguments.get("item"):
                items = [arguments["item"]]
            added, already = add(items or [], source="diablo")
            parts = []
            if added:
                parts.append(f"Added {_names(added)} to the shopping list.")
            if already:
                parts.append(f"{_names(already)} {'was' if len(already) == 1 else 'were'} already on it.")
            return " ".join(parts)
        if name == "grocery_list":
            return list_text()
        if name == "grocery_mark":
            action = str(arguments.get("action") or "")
            done = mark(arguments.get("item"), action)
            if action == "clear":
                return f"Moved {_names(done)} off the list." if done else "Nothing was ticked."
            return f"{done[0]}: {action}."
    except GroceryError as error:
        return f"not done: {error}"
    raise LookupError(name)


def act(action, args):
    try:
        if action == "add":
            names = args.get("names") or [args.get("name")]
            added, already = add(names, source="app")
            return f"Added {_names(added)}." if added else f"{_names(already)} is already on the list."
        if action in (*ACTIONS, "clear"):
            done = mark(args.get("id") if args.get("id") is not None else args.get("name"), action)
            return _names(done) or "Nothing was ticked."
    except GroceryError as error:
        raise ActFailed(str(error))
    raise ValueError(f"groceries has no action {action}")


def _row(row):
    return {"id": row["id"], "name": row["name"]}


def _act(action, row=None):
    return {"module": ID, "action": action, "args": {"id": row["id"]} if row else {}}


def panel(section):
    data = state()
    blocks = [{
        "kind": "groceries", "title": TITLE,
        "need": [_row(r) for r in data["need"]],
        "got": [_row(r) for r in data["got"]],
        "home": [_row(r) for r in data["home"] if r["state"] == "home"],
        "often": [{"name": e["name"], "times": e["bought"]} for e in data["often"]],
    }]
    to_buy = [{
        "title": r["name"],
        "actions": [{"label": S["bought"], "act": _act("bought", r)},
                    {"label": S["remove"], "danger": True, "act": _act("remove", r)}],
    } for r in data["need"]] + [{
        "title": r["name"], "trailing": S["bought"],
        "actions": [{"label": S["unbought"], "act": _act("unbought", r)}],
    } for r in data["got"]]
    blocks.append({"kind": "list", "title": S["list"], "icon": "cart", "empty": S["empty"], "items": to_buy})
    home = [r for r in data["home"] if r["state"] == "home"]
    if home:
        blocks.append({"kind": "list", "title": S["home"], "icon": "home", "items": [{
            "title": r["name"],
            "actions": [{"label": S["used"], "act": _act("used", r)},
                        {"label": S["tossed"], "act": _act("tossed", r)}],
        } for r in home]})
    chips = [{"label": S["add"], "icon": "add", "say": "Add ", "send": False}]
    if data["got"]:
        chips.append({"label": S["clear"], "icon": "done", "act": _act("clear")})
    blocks.append({"kind": "actions", "items": chips})
    return blocks


def summary():
    count = len(store.groceries(("need",)))
    if not count:
        return None
    return {"label": S["tile"], "value": str(count), "icon": "cart"}

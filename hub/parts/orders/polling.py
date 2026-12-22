"""Orders that start on something new in a connection: the hub calls one of its tools every so often, compares what it lists
with what it knew, and starts the order on each new thing. No model is called until something is new.

An order's `look` says what to call: {tool, arguments, every, key, changed}. `every` is in minutes and never under LEAST, and
the looks of a day are counted against what that makes of a day. The first look, also after an edit or a pause, only learns
what is there already.
"""

import asyncio
import datetime as dt
import logging
import time

from ... import closing, components, deliver, happened, loops, owner, parts
from ..reminders import schedules
from ..reminders.schedules import Problem
from . import finding, store, taking
from .words import LOOK, SAID

logger = logging.getLogger(__name__)
KIND = "connection.poll"
LEAST, MOST = 5, 24 * 60
EVERY = 15
DAY_MINUTES = 24 * 60
ROUND_S = 15
AT_ONCE = 50
TOLD_AFTER = 3
SLOWEST = 4
CALLED = "mcp__connections__"


def tools():
    looking = parts.other("connections", "looking")
    return looking.tools() if looking and components.on("connections") else {}


def clean(given, old=None):
    """A look as it is kept. One that did not change is not checked again, since its tool may be away now. Raises Problem."""
    given = {**(old or {}), **{name: value for name, value in (given or {}).items() if value is not None}}
    if old and given == old:
        return old
    name = str(given.get("tool") or "").removeprefix(CALLED)
    known = tools()
    if name not in known:
        raise Problem(400, f"look.tool is one of the tools of his connections that he always allows: {', '.join(known) or 'there is none now'}")
    try:
        every = int(given.get("every") or EVERY)
    except (TypeError, ValueError):
        raise Problem(400, "look.every is a number of minutes") from None
    if not LEAST <= every <= MOST:
        raise Problem(400, f"look.every is from {LEAST} to {MOST} minutes")
    key = " ".join(str(given.get("key") or "").split())
    if len(key) > finding.KEY_CHARS:
        raise Problem(400, "look.key is the name of one field")
    return {"tool": name, "arguments": asked(given.get("arguments"), known[name]["schema"]), "every": every, "key": key, "changed": bool(given.get("changed"))}


def asked(given, schema):
    """What the tool is called with. Words from a form become what its schema takes."""
    if given and not isinstance(given, dict):
        raise Problem(400, "look.arguments is an object")
    given = {name: value for name, value in (given or {}).items() if value not in (None, "")}
    known = schema.get("properties")
    if known is None:
        return given
    for name in given:
        if name not in known:
            raise Problem(400, f"that tool takes no {name}; it takes {', '.join(known) or 'nothing'}")
    missing = [name for name in schema.get("required") or [] if name not in given]
    if missing:
        raise Problem(400, f"that tool also needs {', '.join(missing)}")
    return {name: typed(name, value, known[name]) for name, value in given.items()}


def typed(name, value, shape):
    kind = shape.get("type") if isinstance(shape, dict) else None
    if not isinstance(value, str) or kind in (None, "string"):
        return value
    try:
        if kind == "integer":
            return int(value)
        if kind == "number":
            return float(value)
    except ValueError:
        raise Problem(400, f"{name} is a number") from None
    if kind == "boolean":
        return value.strip().lower() in ("true", "yes", "on", "1")
    if kind == "array":
        return [each.strip() for each in value.split(",") if each.strip()]
    return value


def tool_words(look):
    tool = tools().get(look["tool"])
    return f"{tool['name']}, {tool['title']}" if tool else look["tool"]


def words(look):
    """What it looks at, in words: Task board, List the cards, every 15 minutes."""
    return LOOK["changed" if look["changed"] else "new"].format(tool=tool_words(look), count=look["every"])


def inputs(look):
    return ", ".join(f"{name}: {value}" for name, value in look["arguments"].items())


def most(look):
    return DAY_MINUTES // look["every"]


def today():
    return dt.datetime.now(owner.zone()).date().isoformat()


def public(order):
    """How its looks go, for the page."""
    if order["kind"] != KIND or not order["look"]:
        return None
    state = store.look_of(order["id"])
    return {"count": state["count"] if state["day"] == today() else 0, "cap": most(order["look"]), "at": state["at"], "error": state["error"]}


def choices():
    """What a form can offer: the tools and what each takes."""
    return {"least": LEAST, "tools": [
        {"tool": called, "title": f"{tool['name']}, {tool['title']}", "required": tool["schema"].get("required") or [],
         "inputs": [name for name in tool["schema"].get("properties") or {}]} for called, tool in tools().items()]}


def due(state, print_now, now):
    return state["print"] != print_now or now >= state["next"]


async def tick(now=None):
    now = time.time() if now is None else now
    for order in await asyncio.to_thread(store.waiting_on, KIND):
        state = await asyncio.to_thread(store.look_of, order["id"])
        if due(state, finding.print_of(order["look"]), now):
            try:
                await look(order, state, now)
            except Exception:
                logger.exception("the look for standing order %s failed", order["id"])


async def look(order, state, now):
    wanted, mark, day = order["look"], finding.print_of(order["look"]), today()
    count = state["count"] if state["day"] == day else 0
    if state["print"] != mark:
        state = {**state, "ready": 0, "fails": 0, "error": "", "told": 0}
        store.keep_look(order["id"], print=mark, ready=0, fails=0, error="", told=0)
    if count >= most(wanted):
        store.keep_look(order["id"], next=taking.midnight() + 86400)
        return
    store.keep_look(order["id"], day=day, count=count + 1, at=now, next=now + wanted["every"] * 60)
    looking = parts.other("connections", "looking")
    try:
        result = await asyncio.to_thread(looking.read, wanted["tool"], wanted["arguments"])
        found = await asyncio.to_thread(finding.found, result, wanted["key"])
    except looking.Unread as error:
        failed(order, state, str(error), now)
        return
    order = store.get(order["id"])
    if order is None or order["status"] != store.ACTIVE or order["look"] != wanted:
        return
    compared(order, found, state["ready"], now)
    store.keep_look(order["id"], ready=1, fails=0, error="", told=0)
    if state["error"] or not state["ready"]:
        schedules.changed()


def failed(order, state, why, now):
    """Looks less often while it fails, and says once in his room that it cannot see."""
    fails = state["fails"] + 1
    tell = fails >= TOLD_AFTER and not state["told"]
    store.keep_look(order["id"], fails=fails, error=why, told=int(state["told"] or tell), next=now + order["look"]["every"] * 60 * min(fails, SLOWEST))
    if tell:
        deliver.store(SAID["blind"].format(tool=tool_words(order["look"]), title=order["title"], why=why), taking.KIND,
                      meta={"schedule": {"id": -order["id"], "title": order["title"]}})
    if why != state["error"]:
        schedules.changed()


def compared(order, found, ready, now):
    """Starts the order on what is new, or changed when it wants that. Each is known only once it was taken in, so a restart
    in between tells it again, and its key keeps that from starting it twice. What is over AT_ONCE waits for the next look."""
    had = store.things(order["id"])
    if not ready:
        store.know(order["id"], {key: each["print"] for key, each in found.items()}, now)
        first = next((event for event in (event_of(order, key, each, now) for key, each in found.items()) if taking.fits(order, event)), None)
        if first:
            store.change(order["id"], newest=first)
        return
    fresh = [key for key, each in found.items() if key not in had or order["look"]["changed"] and had[key] != each["print"]]
    for key in fresh[:AT_ONCE]:
        taking.take(order, event_of(order, key, found[key], now, changed=key in had))
        store.know(order["id"], {key: found[key]["print"]}, now)
    store.know(order["id"], {key: found[key]["print"] for key in found if key not in fresh}, now)


def event_of(order, key, each, now, changed=False):
    tool, trigger = order["look"]["tool"], happened.trigger(KIND)
    known = tools().get(tool)
    about = f"{tool}:{key}"
    return {"kind": KIND, "key": f"{about}:{each['print']}" if changed else about, "title": f"{known['name'] if known else tool}: {finding.title(each['thing'])}",
            "text": finding.text(each["thing"]), "fields": {}, "about": about, "proven": False, "at": now, "own": trigger.own, "who": trigger.who,
            "trigger": trigger.title, "look": {name: order["look"][name] for name in ("tool", "arguments", "key")}}


async def run():
    while True:
        try:
            if components.main_hub() and components.on("connections") and not closing.closing():
                await tick()
        except Exception:
            logger.exception("the looks of the standing orders failed")
        if not await loops.rest(ROUND_S):
            return

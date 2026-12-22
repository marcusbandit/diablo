"""Orders that start on something new in a connection: the hub calls one of its tools every so often, compares what it lists
with what it knew, and starts the order on each new thing. No model is called until something is new.

An order's `look` says what to call: {tool, arguments, every, key, changed}. `every` is in minutes and never under LEAST, and
the looks of a day are counted against what that makes of a day. The first look, also after an edit or a pause, only learns
what is there already.
"""

import asyncio
import datetime as dt
import json
import logging
import math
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
TOLD_AGAIN_S = 86400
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
        return kept(given)
    for name in given:
        if name not in known:
            raise Problem(400, f"that tool takes no {name}; it takes {', '.join(known) or 'nothing'}")
    missing = [name for name in schema["required"] if name not in given]
    if missing:
        raise Problem(400, f"that tool also needs {', '.join(missing)}")
    return kept({name: typed(name, value, known[name]) for name, value in given.items()})


def kept(arguments):
    try:
        json.dumps(arguments, allow_nan=False)
    except ValueError:
        raise Problem(400, "look.arguments holds a number that is none") from None
    return arguments


def typed(name, value, shape):
    kind = shape.get("type") if isinstance(shape, dict) else None
    if not isinstance(value, str) or kind in (None, "string"):
        return value
    try:
        if kind == "integer":
            return int(value)
        if kind == "number":
            number = float(value)
            if not math.isfinite(number):
                raise ValueError(value)
            return number
        if kind in ("array", "object") and value.lstrip()[:1] in ("[", "{"):
            return finding.load(value)
    except ValueError:
        raise Problem(400, f"{name} is no {kind}") from None
    if kind == "boolean":
        return value.strip().lower() in ("true", "yes", "on", "1")
    if kind == "array":
        return [typed(name, each.strip(), shape.get("items")) for each in value.split(",") if each.strip()]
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
        {"tool": called, "title": f"{tool['name']}, {tool['title']}", "required": tool["schema"]["required"],
         "inputs": [name for name in tool["schema"].get("properties") or {}]} for called, tool in tools().items()]}


def mark_of(order, since):
    """What its looks learned is about: the same tool of the same connection, asked the same."""
    return finding.print_of([order["look"][name] for name in ("tool", "arguments", "key")] + [since])


async def tick():
    for order in await asyncio.to_thread(store.waiting_on, KIND):
        try:
            await look(order["id"])
        except Exception:
            logger.exception("the look for standing order %s failed", order["id"])


def standing(number, look=None):
    """The order while it stands, and still looks there."""
    order = store.get(number)
    return order if order and order["status"] == store.ACTIVE and order["kind"] == KIND and look in (None, order["look"]) else None


async def look(number):
    """One look, when it is due. Never sooner after the last than LEAST, whatever he changed in between."""
    now, day = time.time(), today()
    order, state = standing(number), store.look_of(number)
    if order is None or now < max(state["next"], state["at"] + LEAST * 60):
        return
    wanted, count = order["look"], state["count"] if state["day"] == day else 0
    if count >= most(wanted):
        store.keep_look(number, next=taking.midnight() + 86400)
        return
    store.keep_look(number, day=day, count=count + 1, at=now, next=now + wanted["every"] * 60)
    looking = parts.other("connections", "looking")
    try:
        known = (await asyncio.to_thread(looking.tools)).get(wanted["tool"])
        mark = mark_of(order, known["since"]) if known else state["print"]
        if state["print"] != mark:
            await asyncio.to_thread(store.unknow, number)
            state = {**state, "print": mark, "ready": 0, "fails": 0, "error": "", "shape": ""}
            store.keep_look(number, **{name: state[name] for name in ("print", "ready", "fails", "error", "shape")})
        elif state["ready"] and now - state["good"] > store.AWAY_S:
            state = {**state, "ready": 0, "shape": ""}
        form, found = await asyncio.to_thread(looking.read, wanted["tool"], wanted["arguments"], lambda result: finding.found(result, wanted["key"]))
        news = await asyncio.to_thread(news_of, order, form, found, state, known["name"] if known else wanted["tool"], now)
    except (looking.Unread, finding.Unreadable) as error:
        failed(number, wanted, state, str(error), now)
        return
    except Exception as error:
        logger.warning("standing order %s cannot read what %s answered: %s", number, wanted["tool"], type(error).__name__)
        failed(number, wanted, state, LOOK["odd"], now)
        return
    order = standing(number, wanted)
    if order is None:
        return
    if news["newest"]:
        store.change(number, newest=news["newest"])
    for key, mark, event in news["events"]:
        taking.take(order, event)
        store.know(number, {key: mark}, now)
    await asyncio.to_thread(store.know, number, news["known"], now)
    store.keep_look(number, ready=news["ready"], shape=news["shape"], good=now, fails=0, error="")
    if state["error"] or not state["ready"]:
        schedules.changed()


def failed(number, wanted, state, why, now):
    """Looks less often while it fails, and says in his room that it cannot see, at most once a day."""
    order = standing(number, wanted)
    if order is None:
        return
    fails = state["fails"] + 1
    tell = fails >= TOLD_AFTER and now - state["told"] >= TOLD_AGAIN_S
    store.keep_look(number, fails=fails, error=why, told=now if tell else state["told"], next=now + wanted["every"] * 60 * min(fails, SLOWEST))
    if tell:
        deliver.store(SAID["blind"].format(tool=tool_words(wanted), title=order["title"], why=why), taking.KIND,
                      meta={"schedule": {"id": -number, "title": order["title"]}})
    if why != state["error"]:
        schedules.changed()


def news_of(order, form, found, state, name, now):
    """What a look brought: {events, known, newest, ready, shape}. The first one only learns. A lone object, plain words or
    nothing said in words can be an error too, so those count from the second in a row, and words that read as an error never do.
    An answer of another form than before shows nothing and says so: raises Unreadable. Only a list may follow anything. A lone
    object is one thing, new each time it reads differently.
    Each event is known only once it was taken in, so a restart in between tells it again, and its key keeps that from starting
    it twice. What is over AT_ONCE waits for the next look."""
    ready, had, sure = bool(state["ready"]), state["shape"], form in finding.SURE
    out = {"events": [], "known": {}, "newest": None, "ready": int(ready), "shape": form}
    if form == finding.NONE:
        return {**out, "ready": int(ready or had == form), "shape": had if ready else form}
    if not ready and finding.reads_as_fault(form, found):
        raise finding.Unreadable(LOOK["error"])
    if not ready and not sure and had != form:
        return out
    if ready and had not in (form, finding.NONE) and not (had in finding.LOOSE and sure):
        raise finding.Unreadable(LOOK["other"])
    trigger, asked = happened.trigger(KIND), mark_of(order, "")[:8]
    if not ready:
        events = (event_of(order, key, each, now, name, trigger, asked) for key, each in found.items())
        return {**out, "ready": 1, "known": {key: each["print"] for key, each in found.items()}, "newest": next((event for event in events if taking.fits(order, event)), None)}
    known = store.things(order["id"], list(found))
    fresh = [key for key, each in found.items() if key not in known or (order["look"]["changed"] or form == finding.ONE) and known[key]["print"] != each["print"]]
    return {**out, "known": {key: found[key]["print"] for key in found if key not in set(fresh)}, "events": [
        (key, found[key]["print"], event_of(order, key, found[key], now, name, trigger, asked, known.get(key))) for key in fresh[:AT_ONCE]]}


def event_of(order, key, each, now, name, trigger, asked, before=None):
    """One thing as something that happened. A change is told apart by what it was before, so going back and forth counts each time."""
    about, wanted = f"{order['look']['tool']}:{asked}:{key}", order["filters"].get("text")
    return {"kind": KIND, "key": f"{about}:{each['print']}:{before['at']}" if before else about, "title": f"{name}: {finding.title(each['thing'])}",
            "text": finding.text(each["thing"]), "fields": {}, "about": about, "proven": False, "at": now, "own": trigger.own, "who": trigger.who,
            "trigger": trigger.title, "look": {part: order["look"][part] for part in ("tool", "arguments", "key")},
            "holds": wanted if wanted and taking.meets(finding.words(each["thing"]), wanted, False) else ""}


async def run():
    while True:
        try:
            if components.main_hub() and components.on("connections") and not closing.closing():
                await tick()
        except Exception:
            logger.exception("the looks of the standing orders failed")
        if not await loops.rest(ROUND_S):
            return

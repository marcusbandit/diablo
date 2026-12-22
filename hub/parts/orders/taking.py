"""Something happened (hub/happened.py): which standing orders start on it.

Each order takes an event once, by its key, across a restart too. It leaves out what any order made itself, and what comes
back within COOL_S on something it already acted on where others see it, such as a machine's answer to its mail or the next
failed build of the work it started. It runs at most `cap` times a day, and one with a condition looks at no more than
LOOKS_MOST things a day. A run in which nothing came of a call or a meeting does not count, and there are TRIES_MOST a day of these.
"""

import datetime as dt
import hashlib
import json
import re
import time
from dataclasses import asdict

from ... import components, deliver, happened as events, owner, watchlist
from ..reminders import schedules
from . import authority, store
from .words import SAID, WHY

KIND = "order"
COOL_S = 6 * 3600
LOOKS_MOST = 200
TRIES_MOST = 10


def waited_for(kind):
    return bool(store.waiting_on(kind))


async def happened(event):
    if not components.main_hub():
        return
    known = events.trigger(event.kind)
    found = {**asdict(event), "own": known.own, "who": known.who, "trigger": known.title}
    for order in store.waiting_on(event.kind):
        take(order, found)


def print_of(event):
    return hashlib.sha256(f"{event['kind']}\n{event['key']}".encode()).hexdigest()[:20]


def run_id(order, event):
    return f"order-{order['id']}-{print_of(event)}"


def take(order, event):
    """Starts a run when the order fits and has not had this event. True when it did."""
    if event["at"] < order["created"] or not fits(order, event):
        return False
    client_id = run_id(order, event)
    if schedules.get_run(client_id) or store.seen(order["id"], print_of(event)):
        return False
    if store.caused([event["key"], event["about"]]):
        store.see(order["id"], print_of(event))
        return False
    store.change(order["id"], newest=event)
    why = acted(order, event)
    if why:
        return left(order, event, client_id, why)
    if order["only_if"]:
        if store.seen_since(order["id"], midnight()) + len(started(order)) >= LOOKS_MOST:
            return over(order, event, client_id, LOOKS_MOST)
    elif today(order) >= order["cap"]:
        return over(order, event, client_id, order["cap"])
    elif len(started(order)) >= max(TRIES_MOST, order["cap"]):
        return over(order, event, client_id, max(TRIES_MOST, order["cap"]))
    return start(order, event, client_id)


def start(order, event, client_id, manual=False):
    return schedules.line_up(row_of(order, event, client_id, manual))


def row_of(order, event, client_id, manual=False):
    return {"client_id": client_id, "schedule": -order["id"], "kind": KIND, "title": order["title"], "text": order["text"],
            "note": json.dumps(event, ensure_ascii=False), "options": schedules.options_of(order["options"]), "due": time.time(),
            "manual": int(manual)}


def left(order, event, client_id, why):
    schedules._add_run({**row_of(order, event, client_id), "state": "did_not_run", "error": why, "finished": time.time(), "hub": schedules.host()})
    schedules.changed()
    return False


def over(order, event, client_id, most):
    """The day's runs are used up, also for a run that stands there and only now turned out to fit. He hears it once a day, and
    only the first one left out stands in the history."""
    why, stands = WHY["cap"].format(cap=most), schedules.get_run(client_id)
    if schedules._runs("schedule = ? AND state = 'did_not_run' AND error = ? AND due >= ?", (-order["id"], why, midnight())):
        if not event.get("once"):
            store.see(order["id"], print_of(event))
        if stands:
            schedules.drop(client_id)
        return False
    if stands:
        schedules._set_run(client_id, state="did_not_run", error=why, finished=time.time())
    else:
        left(order, event, client_id, why)
    deliver.store(SAID["cap"].format(title=order["title"], cap=most), KIND, meta={"schedule": {"id": -order["id"], "title": order["title"]}})
    return False


def midnight():
    return dt.datetime.now(owner.zone()).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def started(order):
    return schedules._runs("schedule = ? AND state != 'did_not_run' AND manual = 0 AND due >= ?", (-order["id"], midnight()))


def begun(order, but=""):
    """How many runs of today got to work, another one left out. running.turn() marks each with the condition it met."""
    return len([run for run in started(order) if "met" in run["options"] and run["client_id"] != but])


def today(order):
    """How many runs of today count: those that got to work, and those sure to when there is no condition to meet."""
    sure = [] if order["only_if"] else [run for run in started(order) if "met" not in run["options"] and run["state"] in schedules.LIVE]
    return begun(order) + len(sure)


def acted(order, event, but=""):
    """Why this comes of what the order did itself, or "". What the run `but` did is left out."""
    since = time.time() - schedules.KEEP_DAYS * 86400
    before = [each for each in store.acted_on(order["id"], event["kind"], event["about"], since) if each["tool"] in authority.OUTWARD and each["run"] != but]
    if any(each["tool"] == authority.START and watchlist.state(each["ref"]) in watchlist.OPEN for each in before):
        return WHY["going"]
    return WHY["again"] if any(time.time() - each["at"] < COOL_S for each in before) else ""


def fits(order, event):
    """Whether this is what the order starts on, as the order is now. A trigger with a field `text` is narrowed by all of its text,
    what a look found by all of its words (`holds`), and that counts only while the order looks there."""
    has = {"text": event.get("text", ""), **event["fields"]}
    if event["kind"] != order["kind"] or any(order["look"].get(name) != value for name, value in (event.get("look") or {}).items()):
        return False
    return all(name == "text" and event.get("holds") == wanted or meets(has.get(name, ""), wanted, name == event["who"]) for name, wanted in order["filters"].items())


def meets(value, wanted, who):
    """Whether a value is one of those asked for, by commas. Who something is from has to be that very name or address, or an
    address at that domain; anything else only has to hold the words."""
    value = plain(value)
    for each in filter(None, map(plain, str(wanted).split(","))):
        if who:
            domain = value.rpartition("@")[2] if "@" in value else ""
            if value == each or "@" not in each and domain and (domain == each or domain.endswith(f".{each}")):
                return True
        elif re.search(rf"(?<!\w){re.escape(each)}(?!\w)", value):
            return True
    return False


def plain(value):
    return " ".join(str(value or "").split()).casefold()

"""The turn of a run: one claude session with his sentence, what happened as data, and the tools of gateway.py alone. The
history of scheduled work (hub/parts/reminders/schedules.py) starts it, tries it again and keeps how it went."""

import asyncio
import datetime as dt
import json
import logging
import secrets
import sys
import time

from ... import brains, claudecli, finalwords, outside, owner, persona, settings, think
from ..reminders import schedules
from . import authority, doing, gateway, quiet, store, taking
from .words import JUDGE, ORDER, RULES, SAID, WHY

logger = logging.getLogger(__name__)
WORK_S = 900
REPLY_CHARS = 1200
NOTHING = "NOTHING"
FITS = {"type": "object", "properties": {"fits": {"type": "boolean"}}, "required": ["fits"]}


def way():
    """How the history runs one of these: turn() and ping()."""
    return sys.modules[__name__]


async def turn(row, resumed):
    """The run's brains.Turn, or None when it is over without one: what ran while it waited may have handled the same thing,
    used up the day, or changed the order."""
    order, event = store.get(-row["schedule"]), json.loads(row["note"])
    if order is None or order["status"] != store.ACTIVE and not row["manual"]:
        schedules._set_run(row["client_id"], state="did_not_run", error=WHY["paused" if order else "deleted"], finished=time.time())
        return None
    why = WHY["changed"] if not taking.fits(order, event) else "" if row["manual"] else taking.acted(order, event, row["client_id"])
    if why:
        schedules._set_run(row["client_id"], state="did_not_run", error=why, finished=time.time())
        return None
    try:
        if row["options"].get("met") != order["only_if"]:
            if order["only_if"] and not await asyncio.to_thread(meets, order, event):
                return passed(row, order, event)
            full = None if row["manual"] else taking.full(order, row["client_id"])
            if full:
                taking.over(order, event, row["client_id"], full)
                return None
            row = {**row, "options": {**row["options"], "met": order["only_if"]}}
            schedules._set_run(row["client_id"], options=row["options"])
        return await worked(row, order, event, resumed)
    except think.SignInNeeded as error:
        return brains.Turn(error=str(error), auth=True)
    except Exception as error:
        logger.warning("standing order %s: %s", order["id"], error)
        return brains.Turn(error=str(error) or type(error).__name__)


def meets(order, event):
    """Whether what happened is what his condition asks for. It gets no tools and says only yes or no."""
    model, effort = settings.get("orders.judge.model"), settings.get("orders.judge.effort")
    found = think.ask(owner.fill(JUDGE), prompt({"text": order["only_if"]}, event), FITS, model, effort)
    return found.get("fits") is True


def passed(row, order, event):
    """It did not fit: a try says so, and any other leaves no trace in the history."""
    if row["manual"]:
        schedules._set_run(row["client_id"], state="did_not_run", error=WHY["unfit"], finished=time.time())
    else:
        store.see(order["id"], taking.print_of(event))
        schedules.drop(row["client_id"])
    return None


async def worked(row, order, event, resumed):
    run = gateway.Run(row["client_id"], order, event, bool(row["manual"]))
    model, effort = order["options"].get("model") or claudecli.model(), order["options"].get("effort") or claudecli.effort()
    system = "\n\n".join(filter(None, (persona.persona_text(), owner.fill(RULES))))
    done = store.made_by(run.id) if resumed or row["attempt"] > 1 else []
    run.lines = {do: doing.what_came(do, order, run.id) for do in done if do in authority.WHOLE}
    asked = prompt(order, event, authority.words(order["may"]), done=done)
    outside.end(doing.room(order))
    outside.mark(doing.room(order), doing.source(order, event))
    key, servers = gateway.begin(run)
    text, error = "", ""
    try:
        text = await asyncio.to_thread(think.work, system, asked, model, effort, servers, WORK_S)
    except think.SignInNeeded:
        if not run.acted:
            raise
        error = WHY["signed_out"]
    except Exception as problem:
        logger.warning("standing order %s: %s", order["id"], problem)
        error = str(problem) or type(problem).__name__
    finally:
        gateway.end(key)
    source = doing.of(order) if outside.marks(doing.room(order)) else ""
    outside.end(doing.room(order))
    dropped = store.held("run = ? AND what = 'whole' AND state = 'dropped'", (run.id,))
    lines, options = [line for do, line in run.lines.items() if line and not any(each["data"]["do"] == do for each in dropped)], row["options"]
    if lines:
        options = {**options, "lands": "room", "vain": not store.made_by(run.id)}
    if text.strip(" .\n*`").upper() == NOTHING:
        text = "" if lines else SAID["nothing"]
        options = options if lines else {**options, "lands": "history", "notify": False}
    elif not error and finalwords.writes_after(model):
        text = await finalwords.whole(None, asked, text)
    if options is not row["options"]:
        schedules._set_run(run.id, options=options)
    return brains.Turn(text="\n".join([*filter(None, [text[:REPLY_CHARS]]), *lines]), steps=run.steps, model=model, error=error, acted=run.acted, brought=source)


def prompt(order, event, may=(), done=()):
    """His words, and what happened between two marks nobody can guess."""
    return ORDER.format(text=order["text"], may="; ".join(may) or ORDER_NONE, now=f"{dt.datetime.now(owner.zone()):%A %d %B %Y %H:%M}",
                        done=f"\n\nBegun already in this run, not to be done again: {', '.join(done)}." if done else "",
                        event=doing.fenced(doing.event_text(event), secrets.token_hex(8)))


ORDER_NONE = "nothing by yourself; he is asked about each thing"


async def ping(row, text):
    """Rings his phone about a run that asked for it, once his quiet hours are over."""
    at = quiet.after()
    if at <= time.time():
        await schedules.ping(row, text)
    else:
        store.hold(-row["schedule"], row["client_id"], "ping", {"text": text}, at)

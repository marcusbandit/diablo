"""What a run left for after it: the cards of what it may not do on its own, the ring of his phone, and a call that had to wait for the morning or
for the line. None goes out in his quiet hours, and no card before the run has said what it did."""

import asyncio
import logging
import time

from ... import closing, components, deliver, loops, questions
from ..reminders import schedules
from . import authority, cards, doing, gateway, quiet, store, taking
from .words import SAID, STEP

logger = logging.getLogger(__name__)
LOOK_S = 15
PRUNE_S = 86400
LOST_S = 2 * 86400


async def run():
    pruned = 0.0
    while True:
        try:
            now = time.time()
            if components.main_hub() and not closing.closing():
                await lost(now)
                await due(now)
                if now - pruned >= PRUNE_S:
                    pruned = now
                    await asyncio.to_thread(store.prune, now)
        except Exception:
            logger.exception("the standing orders loop failed")
        if not await loops.rest(LOOK_S):
            return


async def lost(now):
    """Tells him of a call or a seat that a stop of the hub cut off right when it was to be made, and that no run is left to tell of. The run itself tells of
    the ones it finds (running.py)."""
    for each in await asyncio.to_thread(store.claims, authority.WHOLE, now - LOST_S):
        run, order, part = schedules.get_run(each["run"]), store.get(each["order_id"]), authority.doer(each["tool"])
        waited = store.held("run = ? AND what = 'whole'", (each["run"],))
        if order is None or part is None or gateway.going(each["run"]) or run and run["state"] in schedules.LIVE or any(row["state"] == "held" for row in waited):
            continue
        if (waited or run and run["state"] != "done") and not part.began(each["run"]):
            await tell(order, SAID["unsure"][each["tool"]].format(to=authority.whole_name(order, each["tool"])), f"order-lost-{each['run']}")


async def tell(order, line, name):
    await deliver.deliver(line, taking.KIND, client_id=name, meta={"schedule": {"id": -order["id"], "title": order["title"]}})


async def due(now):
    rows = store.held("state = 'held' AND at <= ?", (now,))
    if rows and quiet.after(now) > now:
        return
    for row in rows:
        held_by = schedules.get_run(row["run"])
        if gateway.going(row["run"]) or held_by and held_by["state"] in schedules.LIVE:
            continue
        if row["what"] == "ping":
            if store.move(row["id"], "held", "done") and held_by:
                await schedules.ping(held_by, row["data"]["text"])
        elif row["what"] == "whole":
            if store.move(row["id"], "held", "done"):
                await whole(row)
        elif store.move(row["id"], "held", "asked"):
            await put_up(row, held_by)


async def whole(row):
    """Makes the call that had to wait, or tells him that none will come. When it has to wait once more, that is put by anew."""
    order, do = store.get(row["order_id"]), row["data"]["do"]
    if order is None or not authority.given(order, do) or order["status"] != store.ACTIVE and not store.by_hand(row["run"]):
        return store.release(row["run"], do, do)
    try:
        await asyncio.to_thread(doing.begin, do, order, row["data"]["event"], row["run"])
    except doing.Missed as missed:
        await tell(order, missed.line, f"order-whole-{row['id']}")


async def put_up(row, held_by):
    asked = cards.ask_step(row)
    source = doing.source(store.get(row["order_id"]), row["data"]["event"])
    store.move(row["id"], "asked", "asked", question=asked["id"])
    if held_by:
        schedules._set_run(row["run"], asked=[*held_by["asked"], asked["id"]])
    await deliver.deliver(asked["question"], cards.KIND, objects=[questions.public(asked)],
                          meta={"brought": source} if source else None)


def take(question):
    """His answer to the card of one thing: it is done exactly as the card shows it, once."""
    found = store.held("id = ?", (question["action"]["id"],))
    row = found[0] if found else None
    order = store.get(row["order_id"]) if row else None
    if order is None or row["question"] != question["id"]:
        raise questions.Refused(STEP["gone"])
    if not cards.said_yes(question):
        store.move(row["id"], "asked", "dropped")
        return STEP["left"]
    do, given, event = row["data"]["do"], row["data"]["arguments"], row["data"]["event"]
    try:
        doing.allowed("mail_send" if do == authority.SEND else do)
        if not store.move(row["id"], "asked", "done"):
            raise questions.Refused(STEP["gone"])
        if do == authority.SEND:
            doing.send(given, order, event, row["run"], question["id"])
            return STEP["sent"].format(to=given["address"])
        if do == authority.START:
            doing.start(given["project"], given["title"], order, event, row["run"], question["id"])
            return STEP["started"].format(project=given["project"])
        return doing.act(do, given, order, event, row["run"])
    except doing.Undone as error:
        raise questions.Refused(str(error)) from None

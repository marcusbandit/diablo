"""Every reminder is planned again when his day slips, and judged once more when it comes due.

The loop (run) looks every TICK_S:

    purpose   a reminder nobody has read yet is read (planner.read_purposes), one from before there were purposes included.
              Until then it comes at its time, as set. One read before it was asked where he can do it is read for that alone
    the day   once something in it changed (day.changed: a log, a plan, his bedtime, a new reminder) and has been
              quiet for SETTLE_S, every reminder of the day that may move is judged again, and so is what is still open on his
              screen. New talk counts as a change when Jev says it bears on the day
    the next  what comes due within LEAD_S is judged ahead of its minute, so nothing waits when it is due

Judging one that has just come due is judging.py. A reminder he has not answered yet, or one kept while he slept, is taken back when
the judgement moves or drops it (withdraw).
"""

import asyncio
import json
import logging
import threading
import time

from ... import gatekeeper, jev, loops
from . import day, duereminders, judging, planner, reminders

logger = logging.getLogger(__name__)

TICK_S = 20
SETTLE_S = 45
GAP_S = 180
LEAD_S = 10 * 60
FAILED_S = 300
LULL_S = 60
READ_MOST = 6
READ_TRIES = 3
BEARS = 0.6

TALK = {"bears": {
    "type": "choice",
    "instructions": "Does anything he says himself here change how the rest of his day goes",
    "criteria": {
        "yes": "he tells of a changed plan, when he goes to bed or gets up, where he is going, something he ate, took or finished, or something he will not do",
        "no": "none of that: questions, orders to the assistant, small talk, work on a project",
    },
}}

_looking = threading.Lock()
_tries = {}
_loop = {"changed_at": None, "judged_at": 0.0, "failed_at": 0.0, "line": None, "read_at": 0.0}


def forget():
    """Clears what is kept in memory."""
    judging.forget()
    _tries.clear()
    _loop.update(changed_at=None, judged_at=0.0, failed_at=0.0, line=None, read_at=0.0)


def slot_of(row):
    return float((row.get("plan") or {}).get("slot") or row["next_due"])


def ahead(rows, now):
    """The reminders still to come today as they are judged, soonest first."""
    end = day.last_minute(now) + 60
    found = [planner.item(row, row["next_due"], slot_of(row), planner.AHEAD, int((row.get("plan") or {}).get("moves") or 0))
             for row in rows if row.get("status") == "active" and planner.known(row) and row.get("next_due") and now < row["next_due"] < end]
    return sorted(found, key=lambda each: each["at"])


def still_open(rows, now):
    """What came and waits for an answer, as it is judged. One he may be answering right now is left alone."""
    by_id, out = {row["id"]: row for row in rows}, []
    for found in duereminders.open_ones(now):
        row = by_id.get(found.get("reminder"))
        if row is None or not planner.known(row) or now - float(found.get("spoken_at") or 0) <= duereminders.REPLY_S:
            continue
        slot, moves = judging.came(row, float(found["due"]))
        out.append(planner.item(row, found["at"], slot, planner.OPEN, moves, found["client_id"]))
    return out


def no_longer(kept):
    """Why a reminder kept while he slept need not reach him any more (hub/gatekeeper.py), or "". One judgement serves all that
    were kept."""
    client_id = kept.get("client_id")
    if kept.get("kind") != duereminders.KIND or not (duereminders.entry(client_id) or {}).get("purposed"):
        return ""
    now = time.time()
    rows = judging.stored()
    waiting = still_open(rows, now)
    each = next((each for each in waiting if each["client_id"] == client_id), None)
    if each is None:
        return ""
    look = day.look(rows, now)
    if judging.ready(each, look) is None and now - _loop["failed_at"] >= FAILED_S and not judging.judge(waiting, look):
        _loop["failed_at"] = now
    return withdraw(each, look, now)


def withdraw(each, look, now):
    """Takes back an open reminder that the ruling drops or moves. Why, or ""."""
    ruling = judging.ready(each, look)
    if ruling is None:
        return ""
    end = planner.settle(ruling, each, look)
    found = duereminders.still_open(each["client_id"])
    if found is None or end["do"] == planner.SAY or end["do"] == planner.MOVE and not judging.move(each, end["at"], end["why"]):
        judging.settled(each["client_id"], look)
        return ""
    why = end["why"] if end["do"] == planner.DROP else f"moved to {day.clock_text(end['at'])}: {end['why']}"
    duereminders.close(found, "dropped" if end["do"] == planner.DROP else "moved", why, now, because=why)
    gatekeeper.log(gatekeeper.DROP, duereminders.KIND, each["text"], why, now)
    return why


def tick(now=None):
    """One look. Blocking, in a worker thread."""
    now = time.time() if now is None else now
    with _looking:
        rows = judging.stored()
        if not rows:
            return
        if learn(rows, now):
            rows = judging.stored()
        coming, waiting = ahead(rows, now), still_open(rows, now)
        look = day.look(rows, now)
        marks, before = day.marks(look), judging.seen()
        if not coming and not waiting:
            keep_if_new(marks, before)
            _loop.update(changed_at=None, line=look["line"])
            return
        if day.changed(before, marks, now):
            _loop["changed_at"] = _loop["changed_at"] or now
        elif bears(look, now):
            _loop["changed_at"] = now - SETTLE_S
        if now - _loop["failed_at"] < FAILED_S:
            return
        anew = _loop["changed_at"] is not None and now - _loop["changed_at"] >= SETTLE_S and now - _loop["judged_at"] >= GAP_S
        items = [each for each in coming if planner.movable(each)] + waiting if anew else []
        items += [each for each in coming if each not in items and each["at"] - now <= LEAD_S and judging.stale(each, look, GAP_S)]
        if items and not judging.judge(items, look):
            _loop["failed_at"] = now
            return
        if anew:
            _loop.update(changed_at=None, judged_at=now, line=look["line"])
            judging.keep(marks)
        for each in items:
            if each["state"] == planner.OPEN:
                withdraw(each, look, now)
                continue
            end = planner.settle(judging.ready(each, look), each, look)
            if end["do"] == planner.MOVE:
                judging.move(each, end["at"], end["why"])


def keep_if_new(marks, before):
    if marks != before:
        judging.keep(marks)


def bears(look, now):
    """Whether what he said since the last judgement changes his day, by Jev, once he has been quiet for LULL_S. No answer is a no:
    the talk is read again when a reminder comes due."""
    if _loop["line"] is None:
        _loop["line"] = look["line"]
    his = [m for m in look["talk"] if m["role"] == "user" and m["id"] > _loop["line"]]
    if not his or now - float(his[-1]["ts"]) < LULL_S:
        return False
    since = [m for m in look["talk"] if m["id"] >= his[0]["id"]]
    _loop["line"] = his[-1]["id"]
    return jev.sure(jev.choose(day.said(since), TALK, origin="jev replan"), "bears", BEARS) == "yes"


def learn(rows, now):
    """Reads what the reminders nobody has read yet are there for. Whether any was."""
    active = [row for row in rows if row.get("status") == "active" and "purpose" in row]
    fresh = [row for row in active if not planner.known(row)][:READ_MOST]
    if now - _loop["read_at"] < FAILED_S:
        return False
    if not fresh:
        return learn_places(active, now)
    try:
        found = planner.read_purposes(fresh, active, now, day.bedtime(rows, now))
    except Exception as error:
        logger.warning("what the reminders are for could not be read: %s", error)
        _loop["read_at"] = now
        return False
    kept = 0
    for row in fresh:
        purpose = found.get(row["id"])
        if purpose is None and count(row["id"]) < READ_TRIES:
            continue
        given = (row.get("purpose") or {}).get("why") or ""
        plain = {"why": given, "by": "read"}
        reply = reminders.run(["why", str(row["id"]), "--set", json.dumps({**purpose, **({"why": given} if given else {})} if purpose else plain)])
        if not reply.get("ok") and count(row["id"]) >= READ_TRIES:
            reply = reminders.run(["why", str(row["id"]), "--set", json.dumps(plain)])
        if reply.get("ok"):
            kept += 1
        else:
            logger.warning("what reminder %s is for could not be kept: %s", row["id"], reply.get("error"))
    if not kept:
        _loop["read_at"] = now
    return bool(kept)


def learn_places(active, now):
    """Reads where he has to be for the reminders that were read before that was asked. Until then their words are gone by. Whether
    any was kept."""
    fresh = [row for row in active if not row["purpose"].get("place") and _tries.get(f"place {row['id']}", 0) < READ_TRIES][:READ_MOST]
    if not fresh:
        return False
    try:
        found = planner.read_places(fresh, now)
    except Exception as error:
        logger.warning("where the reminders can be done could not be read: %s", error)
        _loop["read_at"] = now
        return False
    kept = 0
    for row in fresh:
        count(f"place {row['id']}")
        if row["id"] in found:
            reply = reminders.run(["why", str(row["id"]), "--set", json.dumps({**row["purpose"], **found[row["id"]]})])
            kept += bool(reply.get("ok"))
            if not reply.get("ok"):
                logger.warning("where reminder %s can be done could not be kept: %s", row["id"], reply.get("error"))
    return bool(kept)


def count(reminder_id):
    _tries[reminder_id] = _tries.get(reminder_id, 0) + 1
    return _tries[reminder_id]


async def run():
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:
            logger.exception("could not plan the reminders again")
        if not await loops.rest(TICK_S):
            return

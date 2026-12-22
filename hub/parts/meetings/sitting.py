"""Sits in the meetings he said yes to, one at a time: a tool writes the row (asking.py), and the loop here waits for its time, takes a seat (seats.py),
has the conversation (hub/parts/dialogue), leaves, and gives him the notes (notes.py)."""

import asyncio
import json
import logging
import time

from ... import deliver, events, loops, settings
from ..browser.link import Problem as Gone
from ..dialogue import holding
from ..dialogue import store as said
from . import asking, notes, seats, store
from .asking import Asked
from .tools import THEIRS
from .words import CUT, KEPT, MORE, NAMES, SILENT, STOPPED, UNKEPT, UNREAD, WHY_NOT
from .words import said as worded

log = logging.getLogger("diablo.meetings")

BORN = time.time()
LATE_S = 1800
LIVE_S = 6
HOURS_MOST = 8
_going = {"loop": None, "wake": None, "meeting": "", "talk": None, "joining": None, "stopped": False}


def most_hours():
    try:
        return max(min(float(settings.get("meetings.most_hours")), HOURS_MOST), 0.5)
    except (TypeError, ValueError):
        return 3


def changed():
    events.publish({"kind": "meetings"})


def start(arguments, where):
    """Has him join a meeting he said yes to, now or when it begins. Raises asking.Problem while nothing was done."""
    meeting = asking.reserve(arguments, where)
    changed()
    wake()
    return meeting


def wake():
    loop = _going["loop"]
    if loop is not None and not loop.is_closed():
        loop.call_soon_threadsafe(_going["wake"].set)


def unfinished():
    """Whether he sits in one, which the loop finishes with the part off too."""
    return bool(store.in_state(store.JOINING, store.THERE))


async def keep():
    """The loop of the part."""
    _going.update(loop=asyncio.get_running_loop(), wake=asyncio.Event())
    await recover()
    while True:
        _going["wake"].clear()
        coming = await asyncio.to_thread(store.in_state, store.COMING)
        if coming and coming[0]["at"] <= time.time():
            await one(coming[0])
            continue
        if not await loops.rest(min(coming[0]["at"] - time.time(), 3600) if coming else None, until=_going["wake"]):
            return


async def recover():
    """Ends what a hub before this one was in the middle of. The notes hold what was said until then."""
    for row in await asyncio.to_thread(store.in_state, store.JOINING, store.THERE):
        if row["created"] < BORN:
            await seats.let_go()
            await over(row, store.DONE if row["state"] == store.THERE else store.FAILED, CUT)


async def one(row):
    """Sits in one meeting, whatever goes wrong."""
    _going.update(meeting=row["id"], stopped=False)
    try:
        if await said.written(store.take, row["id"]):
            changed()
            await hold(row)
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("a meeting broke off")
        await over(await said.written(store.get, row["id"]), store.FAILED, WHY_NOT["crashed"])
    finally:
        _going.update(meeting="", talk=None, joining=None)


async def hold(row):
    asked = Asked(**{key: value for key, value in row["asked"].items() if key != "where"})
    if not seats.ready():
        return await over(row, store.FAILED, WHY_NOT["off"])
    if time.time() - asked.at > LATE_S and row["created"] < asked.at:
        return await over(row, store.FAILED, WHY_NOT["late"])
    dialogue = await asyncio.to_thread(said.begin, "meeting", asked.title, asked.title, asked.language)
    row["dialogue"] = dialogue
    await said.written(store.note, row["id"], dialogue=dialogue)
    changed()
    try:
        talk = _going["talk"] = await holding.hold(dialogue, asked.language, asking.name(), asked.brief, "", more=MORE, named=NAMES, most_s=most_hours() * 3600, greeted=False,
                                                   place="meeting", live_s=LIVE_S)
    except Exception as error:
        log.warning("he could not get ready for a meeting: %s", type(error).__name__)
        return await over(row, store.FAILED, WHY_NOT["head"])
    try:
        line = await joined(asked)
    except BaseException:
        await talk.close()
        raise
    if isinstance(line, str):
        await talk.close()
        return await over(row, store.FAILED, line)
    row["joined"] = time.time()
    line.on_chat = talk.typed
    await said.written(store.note, row["id"], state=store.THERE, joined=row["joined"])
    await said.written(said.note, dialogue, began=row["joined"])
    changed()
    why = await talk.run(line)
    row["people"] = line.names
    await over(row, store.DONE, WHY_NOT["removed"] if line.state == "removed" else "", why)


async def joined(asked):
    """The line, once somebody let him in, or in words why nobody did."""
    if _going["stopped"]:
        return STOPPED
    joining = _going["joining"] = asyncio.create_task(seats.join(asked.link, asked.shown, asked.notice, on_state=lambda _: changed()))
    try:
        return await joining
    except Gone as problem:
        return worded(problem.code, seats.box(), WHY_NOT, "crashed")
    except asyncio.CancelledError:
        if asyncio.current_task().cancelling():
            joining.cancel()
            raise
        return STOPPED


async def over(row, state, problem, why=""):
    """Closes a meeting and gives him the notes."""
    now = time.time()
    if row["dialogue"]:
        await said.written(said.note, row["dialogue"], state=said.OVER, ended=now, why=why or "cut")
    await said.written(store.note, row["id"], state=state, problem=problem, ended=now, people=json.dumps(row["people"], ensure_ascii=False))
    changed()
    found = artifact = None
    if state == store.DONE:
        found = await notes.read(row)
        artifact = await asyncio.to_thread(notes.keep, row, found, now) if found else None
    begin = f"I was in {row['title']}." if state == store.DONE else f"I did not get into {row['title']}."
    text = " ".join(each for each in (begin, problem, found["result"] if found else unsaid(row, state), KEPT if artifact else "") if each)
    await said.written(store.note, row["id"], result=text, artifact=artifact["id"] if artifact else "")
    if row["dialogue"]:
        await said.written(said.note, row["dialogue"], result=text)
    changed()
    await deliver.deliver(text, "report", objects=[notes.shown(artifact)] if artifact else None, origin=(row["asked"].get("where") or {}).get("origin") or "",
                          client_id=f"meeting-{row['id']}", meta={"brought": THEIRS} if found else None)


def unsaid(row, state):
    """What to tell him when there are no notes."""
    if state != store.DONE:
        return ""
    if not (said.get(row["dialogue"]) or {}).get("kept", True):
        return UNKEPT
    return UNREAD if any(line["who"] == said.THEY for line in said.lines(row["dialogue"])) else SILENT


async def stop():
    """Leaves the one that goes on. False when he sits in none."""
    talk, joining = _going["talk"], _going["joining"]
    if talk is not None and talk.line is not None:
        await talk.stop()
        return True
    if joining is not None and not joining.done():
        joining.cancel()
        return True
    _going["stopped"] = bool(_going["meeting"])
    return _going["stopped"]


def call_off(meeting):
    """Takes one out that has not begun."""
    done = store.call_off(meeting)
    if done:
        changed()
        wake()
    return done

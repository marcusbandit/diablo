"""Sits in the meetings he said yes to, one at a time: a tool writes the row (asking.py), and the loop here waits for its time, takes a seat (seats.py),
has the conversation (hub/parts/dialogue), leaves, and gives him the notes (notes.py).

Nothing that goes wrong with one meeting ends the loop. What could not be written down is closed at the next round, and what came of one is
told again for TELL_S, until he has it."""

import asyncio
import datetime as dt
import json
import logging
import time

from ... import deliver, events, loops, owner, settings
from ..browser.link import Problem as Gone
from ..dialogue import holding
from ..dialogue import store as said
from . import asking, notes, objecting, seats, setup, store
from .asking import Asked
from .tools import THEIRS
from .words import BROKE, CUT, KEPT, LONGEST, MORE, NAMES, SILENT, STOPPED, UNKEPT, UNREAD, WHY_NOT
from .words import said as worded

log = logging.getLogger("diablo.meetings")

ROUND_S = 30
CLOSING_S = 3
LATE_S = 1800
FOLLOW_S = 300
LIVE_S = 6
HOURS_MOST = 8
TELL_S = 24 * 3600
TELLING_S = 600
_going = {"loop": None, "wake": None, "meeting": "", "talk": None, "joining": None, "stopped": "", "leaving": None}
_telling = {}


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
    """Whether he sits in one or has yet to say how one went, which the loop finishes with the part off too."""
    return bool(store.in_state(store.JOINING, store.THERE) or store.untold(time.time() - TELL_S))


def restart_reasons():
    return ["he sits in a meeting or writes its notes"] if store.there() or store.untold(time.time() - TELLING_S) else []


async def keep():
    """The loop of the part."""
    _going.update(loop=asyncio.get_running_loop(), wake=asyncio.Event())
    while True:
        _going["wake"].clear()
        try:
            await tidy()
            await asyncio.to_thread(follow)
            coming = await asyncio.to_thread(store.in_state, store.COMING)
            if coming and coming[0]["at"] <= time.time() and await one(coming[0]):
                continue
            pause = max(min(coming[0]["at"] - time.time(), 3600), ROUND_S if coming[0]["at"] <= time.time() else 0) if coming else None
            if any(begins(row) for row in coming):
                pause = min(pause, FOLLOW_S)
            if await asyncio.to_thread(unfinished):
                pause = ROUND_S
        except Exception:
            log.exception("could not look after the meetings")
            pause = ROUND_S
        if not await loops.rest(pause, until=_going["wake"]):
            return


def begins(row):
    """When the event in his calendar begins that a seat was taken for, or nothing."""
    return (row["asked"].get("where") or {}).get("begins")


def follow():
    """Moves a seat along with its event. One whose event is gone, or was moved to a time that is over, stays, and he hears why nobody joins it."""
    for row in store.in_state(store.COMING):
        try:
            at = begins(row) and asking.begins_now(row["asked"]["where"])
        except Exception:
            log.exception("could not see whether a meeting was moved")
            continue
        if at and at > time.time() - LATE_S:
            move(row, at)


def move(row, at):
    """Has him join when the event begins now."""
    if at != begins(row) and store.move(row["id"], {**row["asked"], "at": at - asking.BEFORE_S, "where": {**row["asked"]["where"], "begins": at}}, at - asking.BEFORE_S):
        changed()
        wake()


async def tidy():
    """Ends what is left of meetings that are over: at a round of the loop he sits in none. The notes hold what was said until then."""
    for row in await asyncio.to_thread(store.in_state, store.JOINING, store.THERE):
        mine = row["run"] == store.RUN
        if not mine:
            await seats.let_go()
        await over(row, store.DONE if row["state"] == store.THERE else store.FAILED, WHY_NOT["crashed"] if mine else CUT)
    await asyncio.to_thread(store.without_people)
    for row in await asyncio.to_thread(store.untold, time.time() - TELL_S):
        tell_beside(row, row["state"], row["problem"], row["ended"])


async def one(row):
    """Sits in one meeting and gives him the notes. What goes wrong ends here. False when it could not begin or be closed yet."""
    try:
        if not await said.surely(store.take, row["id"]):
            return True
        _going.update(meeting=row["id"], stopped="")
        changed()
        try:
            ended = await hold(row)
        except Exception:
            log.exception("a meeting broke off")
            ended = store.DONE if row["joined"] else store.FAILED, WHY_NOT["crashed"], ""
        finally:
            _going.update(meeting="", talk=None, joining=None, stopped="")
        await over(row, *ended)
        return True
    except Exception:
        log.exception("a meeting could not be closed")
        return False


async def hold(row):
    """The meeting itself: how it ended, what went wrong, and why the talk ended."""
    asked = Asked(**{key: value for key, value in row["asked"].items() if key != "where"})
    if not seats.ready():
        return store.FAILED, WHY_NOT["off"], ""
    if not await asyncio.to_thread(asking.stands, row["asked"].get("where") or {}):
        return store.FAILED, WHY_NOT["gone"], ""
    await asyncio.to_thread(setup.settled)
    if time.time() - asked.at > LATE_S and row["created"] < asked.at:
        return store.FAILED, WHY_NOT["late"], ""
    row["dialogue"] = await said.surely(said.begin, "meeting", asked.title, asked.title, asked.language)
    await said.surely(store.note, row["id"], dialogue=row["dialogue"])
    try:
        talk = await holding.hold(row["dialogue"], asked.language, asking.name(), asked.brief, "", more=MORE, named=NAMES, most_s=most_hours() * 3600, greeted=False, place="meeting", live_s=LIVE_S, notice=asked.notice, doubts=objecting)
    except Exception as error:
        log.warning("he could not get ready for a meeting: %s", type(error).__name__)
        return store.FAILED, WHY_NOT["head"], ""
    _going["talk"] = talk
    talk.rings(stop)
    changed()
    line = None
    try:
        line = await joined(row, asked)
        if isinstance(line, str):
            return store.FAILED, line, ""
        if _going["stopped"] == row["id"]:
            await line.hang_up("he")
            return store.FAILED, STOPPED, ""
        row["joined"], line.on_chat, line.on_unwritten = time.time(), talk.typed, talk.aloud.append
        noting = asyncio.create_task(let_in(row))
        why = await talk.run(line)
        row["people"] = line.names
        await noting
        return store.DONE, cut_short(line, why), why
    finally:
        if line is not None and not isinstance(line, str) and not line.ended:
            await line.hang_up("lost")
        await talk.close()


def cut_short(line, why):
    """Why he did not hear all of it, when he did not."""
    if line.state == "removed":
        return WHY_NOT["removed"]
    words = LONGEST if why == "limit" else BROKE if why == "lost" or line.state == "crashed" else ""
    return words.format(time=f"{dt.datetime.now(owner.zone()):%H:%M}")


async def let_in(row):
    """Notes that he is in, beside the talk, which waits for nothing."""
    try:
        await said.surely(store.note, row["id"], state=store.THERE, joined=row["joined"])
        await said.surely(said.note, row["dialogue"], began=row["joined"])
    except Exception:
        log.exception("could not note that he is in a meeting")
    changed()


async def joined(row, asked):
    """The line, once somebody let him in, or in words why nobody did."""
    if _going["stopped"] == row["id"]:
        return STOPPED
    if not seats.ready():
        return WHY_NOT["off"]
    joining = _going["joining"] = asyncio.create_task(seats.join(asked.link, asked.shown, asked.notice, on_state=lambda _: changed()))
    try:
        return await joining
    except Gone as problem:
        return worded(problem.code, seats.box(), WHY_NOT, "crashed")
    except asyncio.CancelledError:
        if asyncio.current_task().cancelling():
            joining.cancel()
            await asyncio.wait({joining}, timeout=CLOSING_S)
            raise
        return STOPPED


async def over(row, state, problem, why=""):
    """Closes a meeting and has him given the notes. Only the closing may fail, and then the next round does it."""
    now = time.time()
    if row["dialogue"]:
        await said.surely(said.note, row["dialogue"], state=said.OVER, ended=now, why=why or "cut")
        if not (await asyncio.to_thread(said.get, row["dialogue"]) or {}).get("kept", True):
            row["people"] = []
    await said.surely(store.note, row["id"], state=state, problem=problem, ended=now, people=json.dumps(row["people"], ensure_ascii=False))
    changed()
    tell_beside(row, state, problem, now)


def tell_beside(row, state, problem, now):
    """Writes the notes and tells him beside the loop, since that takes minutes and the next meeting may begin."""
    if row["id"] not in _telling:
        _telling[row["id"]] = task = asyncio.create_task(told(row, state, problem, now))
        task.add_done_callback(lambda _: _telling.pop(row["id"], None))


async def all_told():
    """Waits until he was told of every meeting that is over."""
    await asyncio.gather(*_telling.values(), return_exceptions=True)


async def told(row, state, problem, now):
    try:
        await tell(row, state, problem, now)
        await said.surely(store.note, row["id"], told=time.time())
    except Exception:
        log.exception("he could not be told how a meeting went")


async def tell(row, state, problem, now):
    found, artifact, text = None, await asyncio.to_thread(notes.kept, row), row["result"]
    if not text and state == store.DONE:
        found = await notes.read(row)
        artifact = await said.surely(notes.keep, row, found, now) if found else None
    begin = f"I was in {row['title']}." if state == store.DONE else f"I did not get into {row['title']}."
    text = text or " ".join(each for each in (begin, problem, found["result"] if found else await said.surely(unsaid, row, state), KEPT if artifact else "") if each)
    await said.surely(store.note, row["id"], result=text, artifact=artifact["id"] if artifact else "")
    if row["dialogue"]:
        await said.surely(said.note, row["dialogue"], result=text)
    changed()
    await said.patient(lambda: deliver.deliver(text, "report", objects=[notes.shown(artifact)] if artifact else None, origin=(row["asked"].get("where") or {}).get("origin") or "",
                                               client_id=f"meeting-{row['id']}", meta={"brought": THEIRS} if state == store.DONE else None))


def unsaid(row, state):
    """What to tell him when there are no notes."""
    if state != store.DONE:
        return ""
    if not (said.get(row["dialogue"]) or {}).get("kept", True):
        return UNKEPT
    return UNREAD if any(line["who"] == said.THEY for line in said.lines(row["dialogue"])) else SILENT


def turn_back():
    """Stops joining, while nobody has let him in. False when he is not joining."""
    talk, joining = _going["talk"], _going["joining"]
    if not _going["meeting"] or talk is not None and talk.line is not None:
        return False
    _going["stopped"] = _going["meeting"]
    if joining is not None:
        joining.cancel()
    return True


def setting(key):
    """He switched meetings, or a part they cannot do without, off: he leaves the one he sits in or is joining. Any thread may ask."""
    if key in ("meetings.use", "components.meetings", "components.dialogue", "components.browser") and not seats.ready():
        turned_off()


def turned_off():
    loop = _going["loop"]
    if loop is not None and not loop.is_closed():
        loop.call_soon_threadsafe(lambda: _going.update(leaving=loop.create_task(stop())))


async def stop():
    """Leaves the one that goes on. False when he sits in none."""
    talk = _going["talk"]
    if talk is not None and talk.line is not None and not talk.line.ended:
        await talk.stop()
        return True
    return turn_back()


def call_off(meeting):
    """Takes one out that has not begun."""
    done = store.call_off(meeting)
    if done:
        changed()
        wake()
    return done

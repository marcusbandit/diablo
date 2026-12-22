"""Makes the calls he said yes to, one at a time: a tool writes the row (asking.py), and the loop here takes it, dials, has the conversation
(hub/parts/dialogue), hangs up and tells him what came of it.

The longest a call takes is held four times over: the conversation says goodbye before it, the line ends at it, a hub that starts again ends what the one before it left open, and
the phone company drops a call whose hub is gone, since nobody answers its session timer.
"""

import asyncio
import json
import logging
import time

from ... import deliver, events, loops, settings
from ..dialogue import holding, summing
from ..dialogue import store as said
from . import asking, providers, store
from .asking import Asked
from .tools import THEIRS

log = logging.getLogger("diablo.calls")

BORN = time.time()
SCHEMA = {
    "type": "object",
    "properties": {
        "result": {"type": "string", "description": "one to three plain sentences: what came of it, with every day, time, price and name that was agreed"},
        "left": {"type": "string", "description": "what he has to do or confirm himself, in one sentence, or empty"},
    },
    "required": ["result", "left"],
}
TASK = "Say how this phone call went."
WHY_NOT = {
    "busy": "The line was busy.", "no_answer": "Nobody answered.", "refused": "The call was turned away.", "unknown_number": "The number does not exist.",
    "password": "The phone account did not accept the password.", "away": "The phone company could not be reached.", "money": "There is no money left on the phone account.",
    "failed": "The call did not go through.",
}
CUT = "The hub restarted in the middle of it."
STOPPED = "You stopped it before anybody answered."
_going = {"loop": None, "wake": None, "call": "", "talk": None, "dialling": None, "stopped": False}


def phone():
    """The line calls go out on."""
    from .sip import calling as sip

    return sip


def ready():
    """Whether he turned calls on and there is an account to call from."""
    return settings.is_on(settings.get("calls.use")) and providers.keyed() and bool(settings.get("calls.user"))


def changed():
    events.publish({"kind": "calls"})


def start(arguments, where):
    """Has a call made that he said yes to. Raises Problem while nothing was done."""
    call = asking.reserve(arguments, where)
    changed()
    wake()
    return call


def wake():
    loop = _going["loop"]
    if loop is not None and not loop.is_closed():
        loop.call_soon_threadsafe(_going["wake"].set)


def unfinished():
    """Whether a call waits or goes on, which the loop finishes with the part off too."""
    return bool(store.open_ones())


async def keep():
    """The loop of the part."""
    _going.update(loop=asyncio.get_running_loop(), wake=asyncio.Event())
    await recover()
    while True:
        _going["wake"].clear()
        for row in await asyncio.to_thread(store.open_ones):
            await one(row)
        if not await loops.rest(until=_going["wake"]):
            return


async def recover():
    """Ends what a hub before this one left open. Nobody knows how long such a call took, so it counts at its highest price."""
    for row in await asyncio.to_thread(store.open_ones):
        if row["created"] >= BORN:
            continue
        if row["state"] == store.WAITING:
            await over(row, store.FAILED, 0.0, "The hub restarted before it was made.")
            continue
        if row["kept"]:
            account = providers.account()
            gone = account is not None and await phone().let_go(account, json.loads(row["kept"]))
            log.info("a call from before the restart is %s", "over" if gone else "not known to be over")
        await over(row, store.FAILED if row["state"] == store.CALLING else store.DONE, None, CUT)


async def one(row):
    """Makes one call, whatever goes wrong."""
    _going.update(call=row["id"], stopped=False)
    try:
        await hold(row)
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("a call broke off")
        await over(await said.written(store.get, row["id"]), store.FAILED, None, WHY_NOT["failed"])
    finally:
        _going.update(call="", talk=None, dialling=None)


async def hold(row):
    asked, account = Asked(**{key: value for key, value in row["asked"].items() if key != "where"}), providers.account()
    if not ready() or account is None:
        return await over(row, store.FAILED, 0.0, "Calls were turned off.")
    dialogue = await asyncio.to_thread(said.begin, "call", asked.who, asked.why, asked.language)
    row["dialogue"] = dialogue
    await said.written(store.note, row["id"], state=store.CALLING, dialogue=dialogue)
    changed()
    seconds = asked.minutes * 60
    try:
        talk = _going["talk"] = await holding.hold(dialogue, asked.language, asking.name(), asked.brief, asked.opening, agree=asked.may_agree, more=asking.MORE, most_s=seconds)
    except Exception as error:
        log.warning("he could not get ready for a call: %s", type(error).__name__)
        return await over(row, store.FAILED, 0.0, "I had no voice or no head for it, so I did not call.")
    try:
        line = await dialled(row, account, asked, seconds)
    except BaseException:
        await talk.close()
        raise
    if isinstance(line, str):
        await talk.close()
        return await over(row, store.FAILED, providers.cost(asked.phone, 0, talk.characters), line)
    clock, answered = asyncio.get_running_loop().time, time.time()
    began = clock()
    await said.written(store.note, row["id"], state=store.TALKING, answered=answered)
    await said.written(said.note, dialogue, began=answered)
    changed()
    why = await talk.run(line)
    await over(row, store.DONE, providers.cost(asked.phone, clock() - began, talk.characters), "", why)


async def dialled(row, account, asked, seconds):
    """The line, once somebody answered, or in words why nobody did."""
    if _going["stopped"]:
        return STOPPED
    sip = phone()
    keeping = lambda kept: said.later(store.note, row["id"], kept=json.dumps(kept) if kept else "")
    dialling = _going["dialling"] = asyncio.create_task(sip.dial(account, asked.number, seconds, on_kept=keeping))
    try:
        return await dialling
    except sip.Problem as problem:
        return WHY_NOT.get(problem.code, WHY_NOT["failed"])
    except asyncio.CancelledError:
        if asyncio.current_task().cancelling():
            dialling.cancel()
            raise
        return STOPPED


async def over(row, state, cost, problem, why=""):
    """Closes a call and tells him what came of it."""
    now = time.time()
    if row["dialogue"]:
        await said.written(said.note, row["dialogue"], state=said.OVER, ended=now, why=why or "cut")
    await said.written(store.note, row["id"], state=state, cost=cost, problem=problem, ended=now)
    changed()
    found = None
    if row["dialogue"] and state == store.DONE:
        asked = row["asked"]
        found = await summing.read(row["dialogue"], asking.name(), f"A call to {row['who']} about {asked['why']}.\n{asked['task']}", SCHEMA, TASK)
    text = " ".join(each for each in (f"I called {row['who']}.", problem, *((found["result"], found["left"]) if found else [await said.written(unsaid, row, state)])) if each)
    await said.written(store.note, row["id"], result=text)
    if row["dialogue"]:
        await said.written(said.note, row["dialogue"], result=text)
    changed()
    await deliver.deliver(text, "report", origin=row["asked"].get("where", {}).get("origin") or "", client_id=f"call-{row['id']}", meta={"brought": THEIRS} if found else None)


def unsaid(row, state):
    """What to tell him when nobody could sum the call up."""
    if state != store.DONE:
        return ""
    if not (said.get(row["dialogue"]) or {}).get("kept", True):
        return "They did not want it written down, so I deleted it and hung up. You have to call yourself."
    return "What was said is on the Calls page."


async def stop():
    """Hangs up whatever is going on. False when nothing is."""
    talk, dialling = _going["talk"], _going["dialling"]
    if talk is not None and talk.line is not None:
        await talk.stop()
        return True
    if dialling is not None and not dialling.done():
        dialling.cancel()
        return True
    _going["stopped"] = bool(_going["call"])
    return _going["stopped"]


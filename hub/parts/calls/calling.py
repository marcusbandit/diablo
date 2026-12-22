"""Makes the calls he said yes to, one at a time: a tool writes the row (asking.py), and the loop here takes it, dials, has the conversation
(hub/parts/dialogue), hangs up and tells him what came of it.

Nothing that goes wrong with one call ends the loop. What could not be written down is closed at the next round, and a call the phone company never said was over is
let go again for LET_GO_S, and counts at its highest price until then. What came of a call is told again for TELL_S, until he has it.

The longest a call takes is held four times over: the conversation says goodbye before it, the line ends at it, a hub that starts again ends what the one before it left open, and
the phone company drops a call whose hub is gone, since nobody answers its session timer.
"""

import asyncio
import json
import logging
import time

from ... import components, deliver, events, loops, settings
from ..dialogue import holding, summing
from ..dialogue import store as said
from . import asking, providers, store
from .asking import Asked
from .tools import THEIRS

log = logging.getLogger("diablo.calls")

TRIES = (1, 5, 15)
ROUND_S = 30
GRACE_S = 45
LET_GO_S = 3600
CLOSING_S = 3
TELL_S = 24 * 3600
TELLING_S = 600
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
BROKE = "The call broke off in the middle."
CUT = "The hub restarted in the middle of it."
OFF = "Calls were turned off."
STOPPED = "You stopped it before anybody answered."
STOPPED_LATE = "You stopped it as somebody answered."
_going = {"loop": None, "wake": None, "call": "", "talk": None, "dialling": None, "stopped": ""}


def phone():
    """The line calls go out on."""
    from .sip import calling as sip

    return sip


def ready():
    """Whether he turned calls on and there is an account to call from."""
    return components.wanted(components.BY_ID["calls"]) and settings.is_on(settings.get("calls.use")) and providers.keyed() and bool(settings.get("calls.user"))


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


def restart_reasons():
    return ["he is making a phone call"] if store.open_ones() or store.untold(time.time() - TELLING_S) else []


def on_the_line():
    """Whether a call waits, goes on or may still be on the line, which nobody could end without the account."""
    return bool(store.open_ones() or store.hanging(time.time() - LET_GO_S))


def unfinished():
    """Whether there is a call to make, to end or to tell him about, which the loop finishes with the part off too."""
    return on_the_line() or bool(store.untold(time.time() - TELL_S))


async def keep():
    """The loop of the part."""
    _going.update(loop=asyncio.get_running_loop(), wake=asyncio.Event())
    while True:
        _going["wake"].clear()
        try:
            await tidy()
            for row in await asyncio.to_thread(store.open_ones):
                await one(row)
            again = await asyncio.to_thread(unfinished)
        except Exception:
            log.exception("could not look after the calls")
            again = True
        if not await loops.rest(ROUND_S if again else None, until=_going["wake"]):
            return


async def tidy():
    """Ends what is left of calls that are over: at a round of the loop nothing goes on. Nobody knows how long a call took that a restart cut off, so it counts at
    its highest price."""
    now = time.time()
    for row in await asyncio.to_thread(store.hanging, now - LET_GO_S):
        if row["run"] != store.RUN or row["ended"] is None or now - row["ended"] > GRACE_S:
            await let_go(row)
    for row in await asyncio.to_thread(store.open_ones):
        mine = row["run"] == store.RUN
        if row["state"] == store.WAITING:
            if not mine:
                await over(row, store.FAILED, 0.0, "The hub restarted before it was made.")
        else:
            await over(row, store.FAILED if row["state"] == store.CALLING else store.DONE, None, CUT if not mine else WHY_NOT["failed"] if row["state"] == store.CALLING else BROKE)
    for row in await asyncio.to_thread(store.untold, now - TELL_S):
        await told(row, row["state"], row["problem"])


async def let_go(row):
    """Ends a call that may still be on the line. Once it is over it costs the most it can, since nobody saw when it ended."""
    account = providers.account()
    if account is None or not await phone().let_go(account, json.loads(row["kept"])):
        log.info("a call is not known to be over")
        return
    await surely(store.note, row["id"], kept="", cost=None)
    changed()


async def surely(work, *details, **fields):
    """Writes something down, and tries again when the database is busy."""
    for pause in (*TRIES, None):
        try:
            return await said.written(work, *details, **fields)
        except Exception:
            if pause is None:
                raise
            log.warning("could not write about a call, once more in %s s", pause)
        await asyncio.sleep(pause)


async def one(row):
    """Makes one call and tells him what came of it. What goes wrong ends here."""
    try:
        if not await surely(store.take, row["id"], store.CALLING):
            return
        _going.update(call=row["id"], stopped="")
        try:
            ended = await hold(row)
        except Exception:
            log.exception("a call broke off")
            ended = (store.DONE, None, BROKE, "") if row["answered"] else (store.FAILED, None, WHY_NOT["failed"], "")
        finally:
            _going.update(call="", talk=None, dialling=None, stopped="")
        await over(row, *ended)
    except Exception:
        log.exception("a call could not be closed")


async def hold(row):
    """The call itself: how it ended, what it cost, what went wrong, and why the talk ended."""
    asked, account = Asked(**{key: value for key, value in row["asked"].items() if key != "where"}), providers.account()
    if not ready() or account is None:
        return store.FAILED, 0.0, OFF, ""
    row["dialogue"] = await surely(said.begin, "call", asked.who, asked.why, asked.language)
    await surely(store.note, row["id"], dialogue=row["dialogue"])
    changed()
    seconds = asked.minutes * 60
    try:
        talk = await holding.hold(row["dialogue"], asked.language, asking.name(), asked.brief, asked.opening, agree=asked.may_agree, more=asking.MORE, most_s=seconds)
    except Exception as error:
        log.warning("he could not get ready for a call: %s", type(error).__name__)
        return store.FAILED, 0.0, "I had no voice or no head for it, so I did not call.", ""
    _going["talk"] = talk
    talk.rings(stop)
    changed()
    line = None
    try:
        line = await dialled(row, account, asked, seconds)
        if isinstance(line, str):
            return store.FAILED, providers.cost(row["price"], 1 if row["answered"] else 0, talk.characters), line, ""
        if _going["stopped"] == row["id"]:
            await line.hang_up("he")
            return store.FAILED, providers.cost(row["price"], 1, talk.characters), STOPPED_LATE, ""
        clock, row["answered"] = asyncio.get_running_loop().time, time.time()
        began, noting = clock(), asyncio.create_task(answered(row))
        why = await talk.run(line)
        lasted = clock() - began
        await noting
        return store.DONE, providers.cost(row["price"], lasted, talk.characters), "", why
    finally:
        if line is not None and not isinstance(line, str) and not line.ended:
            await line.hang_up("lost")
        await talk.close()


async def answered(row):
    """Notes that somebody is on the line, beside the talk, which waits for nothing."""
    try:
        await surely(store.note, row["id"], state=store.TALKING, answered=row["answered"])
        await surely(said.note, row["dialogue"], began=row["answered"])
    except Exception:
        log.exception("could not note that somebody answered")
    changed()


async def dialled(row, account, asked, seconds):
    """The line, once somebody answered, or in words why nobody did."""
    if _going["stopped"] == row["id"]:
        return STOPPED
    if not ready():
        return OFF
    sip = phone()
    keeping = lambda kept: said.later(store.note, row["id"], kept=json.dumps(kept) if kept else "")
    dialling = _going["dialling"] = asyncio.create_task(sip.dial(account, asked.number, seconds, on_kept=keeping))
    try:
        return await dialling
    except sip.Problem as problem:
        row["answered"] = time.time() if problem.answered else None
        return WHY_NOT.get(problem.code, WHY_NOT["failed"])
    except asyncio.CancelledError:
        if asyncio.current_task().cancelling():
            dialling.cancel()
            await asyncio.wait({dialling}, timeout=CLOSING_S)
            raise
        return STOPPED


async def over(row, state, cost, problem, why=""):
    """Closes a call and tells him what came of it. Only the closing may fail, and then the next round does it."""
    now = time.time()
    if row["dialogue"]:
        await surely(said.note, row["dialogue"], state=said.OVER, ended=now, why=why or "cut")
    await surely(store.note, row["id"], state=state, cost=cost, problem=problem, ended=now)
    changed()
    await told(row, state, problem)


async def told(row, state, problem):
    try:
        await tell(row, state, problem)
        await surely(store.note, row["id"], told=time.time())
    except Exception:
        log.exception("he could not be told how a call went")


async def tell(row, state, problem):
    found, text = None, row["result"]
    if not text and row["dialogue"] and state == store.DONE:
        asked = row["asked"]
        found = await summing.read(row["dialogue"], asking.name(), f"A call to {row['who']} about {asked['why']}.\n{asked['task']}", SCHEMA, TASK)
    text = text or " ".join(each for each in (f"I called {row['who']}.", problem, *((found["result"], found["left"]) if found else [await surely(unsaid, row, state)])) if each)
    await surely(store.note, row["id"], result=text)
    if row["dialogue"]:
        await surely(said.note, row["dialogue"], result=text)
    changed()
    for pause in (*TRIES, None):
        try:
            return await deliver.deliver(text, "report", origin=row["asked"].get("where", {}).get("origin") or "", client_id=f"call-{row['id']}", meta={"brought": THEIRS} if state == store.DONE else None)
        except Exception:
            if pause is None:
                raise
            log.warning("could not tell him about a call, once more in %s s", pause)
        await asyncio.sleep(pause)


def unsaid(row, state):
    """What to tell him when nobody could sum the call up."""
    if state != store.DONE:
        return ""
    if not (said.get(row["dialogue"]) or {}).get("kept", True):
        return "They did not want it written down, so I deleted it and hung up. You have to call yourself."
    return "What was said is on the Calls page."


def call_off():
    """Ends the call that nobody has answered yet. False when there is none."""
    talk, dialling = _going["talk"], _going["dialling"]
    if not _going["call"] or talk is not None and talk.line is not None:
        return False
    _going["stopped"] = _going["call"]
    if dialling is not None:
        dialling.cancel()
    return True


def setting(key):
    """He switched calls, or the whole part, off: one that nobody has answered yet is called off. Any thread may ask."""
    if key in ("calls.use", "components.calls", "components.dialogue") and not ready():
        turned_off()


def turned_off():
    loop = _going["loop"]
    if loop is not None and not loop.is_closed():
        loop.call_soon_threadsafe(call_off)


async def stop():
    """Hangs up what goes on, or calls off what is dialled or waits. False when there is nothing."""
    talk = _going["talk"]
    if talk is not None and talk.line is not None and not talk.line.ended:
        await talk.stop()
        return True
    if call_off():
        return True
    waiting = [row for row in await asyncio.to_thread(store.open_ones) if row["state"] == store.WAITING]
    taken = [row for row in waiting if await said.written(store.take, row["id"], store.FAILED)]
    for row in taken:
        await over(row, store.FAILED, 0.0, STOPPED)
    return bool(taken) or call_off()

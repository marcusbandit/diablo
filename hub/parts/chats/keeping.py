"""Keeps the line to a chat app open while it is set up, and says how it stands."""

import asyncio
import logging

from ... import chatapps, events, loops
from .words import PROBLEMS

logger = logging.getLogger(__name__)

WAITS_S = (2, 5, 15, 60, 300)
GOOD_S = 120
_states = {}
_wakes = {}


class Refused(chatapps.Refused):
    """The app will not have what he typed any more: no use in trying again before he changes it."""


class Later(Exception):
    """It does not work right now, with why in words for him. It is tried again by itself, after wait_s when that is known."""

    def __init__(self, words, wait_s=None):
        super().__init__(words)
        self.wait_s = wait_s


def state(app):
    return _states.get(app) or chatapps.State()


def say(app, is_, problem="", name="", link="", scan=""):
    """How the app stands from now on, told to whoever looks at the page."""
    before = state(app)
    now = chatapps.State(is_, problem, name or (before.name if is_ != "off" else ""), link or (before.link if is_ != "off" else ""), scan)
    _states[app] = now
    if now != before:
        changed()


def changed():
    events.publish({"kind": "chats"})


def wake(app):
    """Has the app look again at what he set up. Any thread may call it."""
    held = _wakes.get(app)
    if held is not None and not held[0].is_closed():
        held[0].call_soon_threadsafe(held[1].set)


async def keep(app, name, configured, session):
    """The loop of an app's part. configured() gives what it is set up with, or nothing; session(with it) stays while the line
    is open, says "on" itself, and raises Refused when there is no use in trying again."""
    woken = asyncio.Event()
    _wakes[app] = (asyncio.get_running_loop(), woken)
    failed = 0
    try:
        while True:
            woken.clear()
            given = await asyncio.to_thread(configured)
            if not given:
                say(app, "off")
                if not await loops.rest(until=woken):
                    return
                continue
            if state(app).is_ not in ("problem", "on"):
                say(app, "starting")
            began = asyncio.get_running_loop().time()
            line = asyncio.create_task(session(given), name=f"{app} line")
            stay = asyncio.create_task(loops.rest(until=woken))
            await asyncio.wait({line, stay}, return_when=asyncio.FIRST_COMPLETED)
            if not line.done():
                await ended(line)
                if not stay.result():
                    return
                failed = 0
                continue
            await ended(stay)
            wait = None
            error = None if line.cancelled() else line.exception()
            if isinstance(error, chatapps.Refused):
                say(app, "problem", str(error))
            else:
                failed = 0 if asyncio.get_running_loop().time() - began > GOOD_S else failed
                wait = WAITS_S[min(failed, len(WAITS_S) - 1)]
                failed += 1
                if error is None and wait == WAITS_S[0]:
                    wait = 0
                if error is not None:
                    logger.warning("the line to %s broke: %s", app, type(error).__name__)
                    if isinstance(error, Later):
                        say(app, "problem", str(error))
                        wait = error.wait_s or wait
                    elif failed > 1:
                        say(app, "problem", PROBLEMS["broke"].format(name=name))
            if not await loops.rest(wait, until=woken):
                return
    finally:
        _wakes.pop(app, None)
        say(app, "off")


async def ended(task):
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, Exception):
        pass

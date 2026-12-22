"""The background work of the parts (Loop in hub/part.py), started and stopped as they come on and go off.

keep() looks when a setting changed what is on, and every LOOK_S for what changes outside the hub. A loop starts once
its part is on. When he switches the part off, or one it cannot do without, the loop finishes what it is at and ends
where it rests: rest() then answers False. It is never cut in the middle, and never runs beside its old self. A loop with something
unfinished goes on until that is done, also with its part off and after a restart (Loop.unfinished), and
it ends as soon as its part is not on, whatever the reason. A need
that goes away by itself, such as a machine that sleeps, stops nothing. One that ended by itself stays ended until its
part was off and is on again.
"""

import asyncio
import contextvars
import logging

from . import components, parts

logger = logging.getLogger(__name__)

LOOK_S = 30
STOP_S = 10
running = {}
_offs = {}
_leaving = set()
_mine = contextvars.ContextVar("the part of this loop is off", default=None)
_waiting = {"loop": None, "event": None}


def look():
    """Has keep() look now. Any thread may ask."""
    loop = _waiting["loop"]
    if loop is not None and not loop.is_closed():
        loop.call_soon_threadsafe(_waiting["event"].set)


components.changed.append(look)


async def rest(seconds=None, until=None):
    """Where a loop of a part waits: for so many seconds, or for good without them, and no longer than the event
    `until`. False once its part is switched off, and then the loop returns. True on every other end of the wait."""
    off = _mine.get()
    if off is None and until is None and seconds is not None:
        await asyncio.sleep(seconds)
        return True
    waits = [asyncio.ensure_future(event.wait()) for event in (off, until) if event is not None]
    try:
        await asyncio.wait(waits or [asyncio.get_running_loop().create_future()], timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for wait in waits:
            wait.cancel()
    return off is None or not off.is_set()


def _start(part, loop):
    off = asyncio.Event()
    context = contextvars.copy_context()
    context.run(_mine.set, off)
    task = context.run(asyncio.create_task, part.load(loop.run)(), name=loop.name)

    def ended(task):
        if not task.cancelled() and task.exception() is not None:
            logger.error("%s ended", loop.name, exc_info=task.exception())
        if off.is_set():
            look()

    task.add_done_callback(ended)
    return task, off


async def settle(standby):
    """Starts and stops what has to be. The names of what it started and of what it stopped."""
    await asyncio.to_thread(components.states)
    here = {(part.id, loop.name): (part, loop) for part, loop in parts.loops_of(standby)}
    kept_up = await asyncio.to_thread(lambda: {key for key, (part, loop) in here.items() if parts.kept_up(part, loop)})
    for key in [key for key in _leaving if running[key].done()]:
        _leaving.discard(key)
        del running[key], _offs[key]
    started, stopped = [], []
    for key, (part, loop) in here.items():
        if key in running:
            if key not in _leaving and key not in kept_up and (not components.wanted(part) or loop.unfinished and not components.on(part.id)):
                _offs[key].set()
                _leaving.add(key)
                stopped.append(key)
        elif key in kept_up or components.on(part.id):
            running[key], _offs[key] = _start(part, loop)
            started.append(key)
    if stopped:
        await asyncio.wait([running[key] for key in stopped], timeout=STOP_S)
        logger.info("stopped with their part: %s", ", ".join(name for _, name in stopped))
    return started, stopped


async def end(most=4):
    """The hub goes down: every loop ends now and has a moment to let go of what it holds outside the hub, such as a phone call."""
    going = [task for task in running.values() if not task.done()]
    for task in going:
        task.cancel()
    if going:
        await asyncio.wait(going, timeout=most)


async def keep(standby, changed):
    """The hub's own loop over all of them. `changed` is awaited when other parts are on than at the last look."""
    for held in (running, _offs, _leaving):
        held.clear()
    _waiting.update(loop=asyncio.get_running_loop(), event=asyncio.Event())
    before = None
    while True:
        _waiting["event"].clear()
        try:
            await settle(standby)
            now = {part.id for part in parts.PARTS if parts.running(part.id)}
            if before is not None and now != before:
                await changed()
            before = now
        except Exception:
            logger.exception("could not settle the background work")
        try:
            await asyncio.wait_for(_waiting["event"].wait(), LOOK_S)
        except asyncio.TimeoutError:
            pass

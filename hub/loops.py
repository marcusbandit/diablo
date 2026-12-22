"""The background work of the parts (Loop in hub/part.py), started and stopped as they come on and go off.

keep() looks when a setting changed what is on, and every LOOK_S for what changes outside the hub. A loop starts once
its part is on. It is cut where it stands, as a restart of the hub cuts it, when he switches the part off or one it
cannot do without. A need that goes away by itself, such as a machine that sleeps, stops nothing. One that ended by
itself stays ended until its part was off and is on again.
"""

import asyncio
import logging

from . import components, parts

logger = logging.getLogger(__name__)

LOOK_S = 30
STOP_S = 10
running = {}
_cut = set()
_waiting = {"loop": None, "event": None}


def look():
    """Has keep() look now. Any thread may ask."""
    loop = _waiting["loop"]
    if loop is not None and not loop.is_closed():
        loop.call_soon_threadsafe(_waiting["event"].set)


components.changed.append(look)


def _ended(name):
    def told(task):
        if not task.cancelled() and task.exception() is not None:
            logger.error("%s ended", name, exc_info=task.exception())
    return told


async def settle(standby):
    """Starts and stops what has to be. The names of what it started and of what it stopped."""
    await asyncio.to_thread(components.states)
    here = {(part.id, loop.name): (part, loop) for part, loop in parts.loops_of(standby)}
    for key in [key for key in _cut if running[key].done()]:
        _cut.discard(key)
        del running[key]
    started, stopped = [], []
    for key, (part, loop) in here.items():
        if key in running:
            if key not in _cut and not loop.always and not components.wanted(part):
                running[key].cancel()
                _cut.add(key)
                stopped.append(key)
        elif loop.always or components.on(part.id):
            running[key] = asyncio.create_task(part.load(loop.run)(), name=loop.name)
            running[key].add_done_callback(_ended(loop.name))
            started.append(key)
    if stopped:
        await asyncio.wait([running[key] for key in stopped], timeout=STOP_S)
        logger.info("stopped with their part: %s", ", ".join(name for _, name in stopped))
    return started, stopped


async def keep(standby, changed):
    """The hub's own loop over all of them. `changed` is awaited when other parts are on than at the last look."""
    running.clear()
    _cut.clear()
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

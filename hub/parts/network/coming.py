"""Tells when a device of his goes offline or comes back (hub/happened.py). It looks only while something waits on that, and
takes a change for real once it held for some looks, so a phone that naps or a box that restarts is no news."""

import asyncio
import json
import logging
import time

from ... import happened, loops, settings
from . import network

logger = logging.getLogger(__name__)
KIND = "network.device"
KEY = "network.devices_seen"
LOOK_S = 60
HELD = 4
_changed = {}


def held():
    try:
        return json.loads(settings.get(KEY) or "{}")
    except ValueError:
        return {}


def look(data, now):
    """The devices whose change held: [(name, online, since when it was the other way)]. The first look at one says nothing."""
    before, after, found = held(), {}, []
    for row in network.devices(data, now):
        name, online = row["name"], row["online"]
        known = before.get(name)
        if known is None or known["online"] == online:
            _changed.pop(name, None)
            after[name] = known or {"online": online, "since": int(now)}
            continue
        _changed[name] = _changed.get(name, 0) + 1
        if _changed[name] < HELD:
            after[name] = known
            continue
        _changed.pop(name)
        found.append((name, online, known["since"]))
        after[name] = {"online": online, "since": int(now)}
    return found, after


async def tick(now=None):
    if not await asyncio.to_thread(happened.waited_for, KIND):
        if settings.get(KEY):
            settings.set_setting(KEY, "")
        return
    now = now or time.time()
    data = await asyncio.to_thread(network.status)
    if not data:
        return
    found, after = look(data, now)
    for name, online, since in found:
        state = "online" if online else "offline"
        await happened.tell(happened.Event(KIND, key=f"{name} {state} {since}", title=f"{name} {'came back online' if online else 'went offline'}",
                                           fields={"device": name, "state": state}, about=name))
    if after != held():
        settings.set_setting(KEY, json.dumps(after))


async def run():
    while True:
        try:
            await tick()
        except Exception:
            logger.exception("the look at his devices failed")
        if not await loops.rest(LOOK_S):
            return

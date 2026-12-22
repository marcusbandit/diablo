"""Puts the seat service beside his browser, on the same box, and keeps it the same as the hub's copy of it. The browser's installer does the
carrying (hub/parts/browser/setup.py); which files go along stands in box/parcel.py."""

import asyncio
import logging
import threading

from ... import events, loops, settings
from ..browser import link as browser
from ..browser import setup as browser_setup
from ..browser.link import Problem
from ..connections import keyring
from . import seats
from .box import parcel

log = logging.getLogger("diablo.meetings")

STAGE = ".cache/diablo-meeting"
START_S = 60
FIRST_S, EVERY_S = 90, 600
SOON_S, SETTLE_S = 900, 600
STEPS = ("install", "try")

_lock = threading.Lock()
_now = {"step": "", "problem": ""}


def install(name):
    """Puts it on a box and starts its browser there once. Only when that worked is it the one in use. Raises Problem."""
    step("install")
    found = browser_setup.run(name, parcel=parcel.files(), stage=STAGE)
    step("try")
    seats.ask("/start", {}, wait=START_S, at=(found["address"], found["key"]))
    keyring.put(seats.KEYS, found["address"], found["key"])
    for key, value in {"meetings.box": name, "meetings.address": found["address"], "meetings.version": parcel.version()}.items():
        settings.set_setting(key, value)


def step(name="", problem=""):
    _now.update(step=name, problem=problem)
    events.publish({"kind": "meetings"})


def begin():
    """Starts setting it up in the background, beside the browser. Raises Problem when that is under way already, or while he sits in a meeting, which it would end."""
    from . import sitting

    if sitting.there():
        raise Problem("sitting")
    if not _lock.acquire(blocking=False):
        raise Problem("busy")
    step("install")
    threading.Thread(target=_work, args=(browser.box(),), name="meetings setup", daemon=True).start()


def _work(name):
    problem = ""
    try:
        install(name)
    except Problem as found:
        problem = found.code
    except Exception:
        log.exception("the seat for meetings could not be set up")
        problem = "failed"
    finally:
        _lock.release()
    changed(problem)


def changed(problem=""):
    from ... import components

    components.forget()
    step(problem=problem)
    events.publish({"kind": "sections"})


def state():
    return _now["step"], _now["problem"], seats.box() or browser.box()


def outdated():
    return bool(seats.key()) and str(settings.get("meetings.version") or "") != parcel.version()


def renew():
    """Sends the service again when the hub has a newer one, unless he sits in a meeting or one begins soon. A box that is off gets it once it is back."""
    from . import sitting

    if not outdated() or sitting.there() or sitting.begins_within(SOON_S) or not _lock.acquire(blocking=False):
        return
    try:
        install(seats.box())
        log.info("the seat for meetings was brought up to date")
    except Problem as problem:
        log.info("the seat for meetings was not brought up to date: %s", problem.code)
    finally:
        _lock.release()
        step()


def settled():
    """Waits until nothing is being set up, so that no meeting is joined through a service that is about to stop."""
    if _lock.acquire(timeout=SETTLE_S):
        _lock.release()


async def keep():
    if not await loops.rest(FIRST_S):
        return
    while True:
        try:
            await asyncio.to_thread(renew)
        except Exception:
            log.exception("could not bring the seat for meetings up to date")
        if not await loops.rest(EVERY_S):
            return

"""Puts the browser service on its box and keeps it the same as the hub's copy of it.

He asks for it once on the Browser page. The hub copies box/ there over ssh, as it does everything on his other machines, and
runs its install.sh, which answers with the address and the key. After an update of the hub the copy is sent again.
"""

import asyncio
import hashlib
import io
import json
import logging
import subprocess
import tarfile
import threading
from pathlib import Path

from ... import events, fleet, loops, settings
from ..connections import keyring
from . import link
from .link import Problem

log = logging.getLogger("diablo.browser")

BOX = Path(__file__).resolve().parent / "box"
KINDS = (".py", ".sh", ".txt", ".socket", ".service")
STAGE = ".cache/diablo-browser"
UNPACK = 'set -e; cd; rm -rf {0}; mkdir -p {0}; tar xzf - -C {0}; exec sh {0}/install.sh'
INSTALL_S, START_S = 420, 60
FIRST_S, EVERY_S = 60, 600
STEPS = ("install", "try")

_lock = threading.Lock()
_now = {"step": "", "problem": "", "box": ""}


def files():
    return sorted(each for each in BOX.iterdir() if each.is_file() and each.suffix in KINDS)


def version():
    """The same sum the service makes of its files (box/service.py)."""
    found = hashlib.sha256()
    for path in files():
        found.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return found.hexdigest()[:16]


def packed(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for path in files:
            tar.add(path, arcname=path.name, filter=lambda info: info.replace(uid=0, gid=0, uname="", gname="", deep=False))
    return out.getvalue()


def boxes():
    """The machines it can run on: the one it runs on by default first."""
    first = fleet.by_role("standby")
    return list(dict.fromkeys([*([first] if first else []), *fleet.hosts()]))


def his(name):
    return link.here(name) or name in fleet.hosts()


def run(name, run=subprocess.run, *, parcel=None, stage=STAGE):
    """Runs the installer in a parcel of files on a box, by default the browser's. What it answered. Raises Problem."""
    if not his(name):
        raise Problem("unknown_box")
    command = ["sh", "-c", f"{UNPACK.format(stage)} 127.0.0.1"] if link.here(name) else ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", name, UNPACK.format(stage)]
    try:
        done = run(command, input=packed(parcel or files()), capture_output=True, timeout=INSTALL_S)
    except (OSError, subprocess.TimeoutExpired):
        raise Problem("failed") from None
    if done.returncode == 255 and not link.here(name):
        raise Problem("box_away")
    lines = done.stdout.decode(errors="replace").strip().splitlines()
    try:
        found = json.loads(lines[-1])
    except (IndexError, ValueError):
        found = None
    if done.returncode or not isinstance(found, dict):
        log.error("the installer ended with %s: %s", done.returncode, done.stderr.decode(errors="replace")[-1000:])
        raise Problem("failed")
    if found.get("problem"):
        raise Problem(str(found["problem"]))
    if not str(found.get("address") or "").startswith("http://") or not found.get("key"):
        raise Problem("failed")
    return found


def install(name):
    """Puts it on a box and starts the browser there once. Only when that worked is it the one in use. Raises Problem."""
    step("install")
    found = run(name)
    step("try")
    link.ask("/start", {}, wait=START_S, at=(found["address"], found["key"]))
    settings.set_setting("browser.box", name)
    keyring.put(link.KEYS, found["address"], found["key"])
    settings.set_setting("browser.address", found["address"])
    settings.set_setting("browser.version", version())


def step(name="", problem=""):
    _now.update(step=name, problem=problem)
    events.publish({"kind": "browser"})


def begin(name):
    """Starts setting it up in the background. Raises Problem when that is under way already or the box is not his."""
    if not his(name):
        raise Problem("unknown_box")
    if not _lock.acquire(blocking=False):
        raise Problem("busy")
    _now["box"] = name
    step("install")
    threading.Thread(target=_work, args=(name,), name="browser setup", daemon=True).start()


def _work(name):
    problem = ""
    try:
        install(name)
    except Problem as found:
        problem = found.code
    except Exception:
        log.exception("could not set the browser up")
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
    """(what the setup does now, why the last one failed, the box it is about)."""
    return _now["step"], _now["problem"], _now["box"] or link.box()


def outdated():
    return link.paired() and str(settings.get("browser.version") or "") != version()


def renew():
    """Sends the service again when the hub has a newer one. A box that is off gets it once it is back."""
    if not outdated() or not _lock.acquire(blocking=False):
        return
    try:
        install(link.box())
        log.info("the browser was brought up to date")
    except Problem as problem:
        log.info("the browser was not brought up to date: %s", problem.code)
    finally:
        _lock.release()
        step()


async def keep():
    if not await loops.rest(FIRST_S):
        return
    while True:
        try:
            await asyncio.to_thread(renew)
        except Exception:
            log.exception("could not bring the browser up to date")
        if not await loops.rest(EVERY_S):
            return


def stop():
    """Ends the browser at once, with every page in it."""
    link.ask("/stop", {}, wait=30)


def switched(key):
    """He switched the browser or the whole part off: what runs ends now."""
    if key in ("browser.use", "components.browser") and link.paired() and not settings.is_on(settings.get(key) or "on"):
        threading.Thread(target=_stop_quietly, name="browser stop", daemon=True).start()


def _stop_quietly():
    try:
        stop()
    except Problem as problem:
        log.info("the browser was not stopped: %s", problem.code)

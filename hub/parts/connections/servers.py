"""The open links to his servers, and what the hub does when one is slow or gone."""

import hashlib
import json
import logging
import threading
import time

from ... import events
from . import catalog, keyring, signin, store, wire
from .wire import Problem

logger = logging.getLogger(__name__)

CHECK_S = 12
REST_S = 60
FAILS = 2
AT_ONCE = 4
IDLE_S = 600
DOWN = ("away", "slow", "stopped", "no_program", "busy")

transport = None
_lock = threading.Lock()
_open = {}
_rest = {}
_slots = {}


def command_print(command):
    return hashlib.sha256(json.dumps(command).encode()).hexdigest()


def headers(auth, header, secret):
    if auth == signin.OAUTH:
        secret = secret["access"]
    if auth in ("bearer", signin.OAUTH):
        return {"Authorization": f"Bearer {secret}"}
    return {header: secret} if auth == "header" else {}


def link(connection, secret):
    """A new link to a server. A program runs only with the very command he said yes to."""
    if connection["kind"] == store.STDIO:
        if connection["approved"] != command_print(connection["command"]):
            raise Problem("unasked")
        folder = keyring.path().parent / "connections" / connection["id"]
        return wire.Program(connection["command"], folder, {connection["header"]: secret} if connection["auth"] == "header" else None)
    return wire.Http(connection["address"], headers(connection["auth"], connection["header"], secret), transport)


def _of(connection, deadline):
    """The link that is open for it, or a new one when anything about it changed."""
    secret = keyring.get(connection["id"], connection["address"]) if connection["auth"] != "none" else ""
    if secret and connection["auth"] == signin.OAUTH:
        secret = {"access": signin.access(connection, deadline, transport)}
    if connection["auth"] != "none" and not secret:
        raise Problem("key")
    state = hashlib.sha256(json.dumps([connection["kind"], connection["address"], connection["auth"], connection["header"], secret]).encode()).hexdigest()
    with _lock:
        had, found = _open.get(connection["id"], (None, None))
        if had == state:
            return found
        fresh = link(connection, secret)
        _open[connection["id"]] = (state, fresh)
    if found:
        found.close()
    return fresh


def _asked(connection, work, deadline):
    """What the work with its link comes to. A token the server no longer takes is renewed once; nothing ran with the old one."""
    link_now = _of(connection, deadline)
    try:
        return work(link_now)
    except Problem as problem:
        if problem.code != "key" or connection["auth"] != signin.OAUTH:
            raise
    signin.access(connection, deadline, transport, refused=link_now.client.headers["authorization"].partition(" ")[2])
    try:
        return work(_of(connection, deadline))
    except Problem as problem:
        raise Problem("signed_out") if problem.code == "key" else problem from None


def drop(connection_id):
    with _lock:
        _, found = _open.pop(connection_id, (None, None))
        _rest.pop(connection_id, None)
    if found:
        found.close()


def drop_idle(now=None):
    """Ends the programs nobody used for a while."""
    now = time.monotonic() if now is None else now
    with _lock:
        idle = [cid for cid, (_, found) in _open.items() if isinstance(found, wire.Program) and now - found.used > IDLE_S]
    for connection_id in idle:
        drop(connection_id)


def resting(connection_id):
    """Whether it failed so lately and so often that nobody waits for it now."""
    fails, until = _rest.get(connection_id, (0, 0))
    return fails >= FAILS and time.monotonic() < until


def _went(connection_id, code):
    with _lock:
        if code in DOWN:
            _rest[connection_id] = (_rest.get(connection_id, (0, 0))[0] + 1, time.monotonic() + REST_S)
        else:
            _rest.pop(connection_id, None)


def run(connection, tool, arguments, seconds):
    """The answer of one call. Raises Problem."""
    if resting(connection["id"]):
        raise Problem("resting")
    with _lock:
        slot = _slots.setdefault(connection["id"], threading.BoundedSemaphore(AT_ONCE))
    if not slot.acquire(blocking=False):
        raise Problem("busy")
    try:
        deadline = wire.Deadline(seconds)
        found = _asked(connection, lambda link: link.call("tools/call", {"name": tool, "arguments": arguments}, deadline), deadline)
    except Problem as problem:
        _went(connection["id"], problem.code)
        raise
    finally:
        slot.release()
    _went(connection["id"], "")
    return found


def look(connection, secret, seconds=CHECK_S):
    """The tools of a server with this key, over a link of its own that is closed again. Raises Problem."""
    found = link(connection, secret)
    try:
        return catalog.of(connection, found.tools(wire.Deadline(seconds)))
    finally:
        found.close()


def check(connection_id, seconds=CHECK_S):
    """Reads a connection's tools again. What it had stays when the server cannot be reached."""
    connection = store.get(connection_id)
    if connection is None or connection["question"]:
        return connection
    deadline = wire.Deadline(seconds)
    try:
        listed, code = catalog.of(connection, _asked(connection, lambda link: link.tools(deadline), deadline)), ""
    except Problem as problem:
        listed, code = None, problem.code
    _went(connection_id, code)
    now = store.get(connection_id)
    if now is None or (now["address"], now["auth"], now["header"]) != (connection["address"], connection["auth"], connection["header"]):
        return now
    changed = store.keep_tools(connection_id, listed) if listed is not None else False
    store.change(connection_id, problem=code, checked=time.time())
    if changed or code != connection["problem"]:
        logger.info("connection %s: %s", connection_id, code or "ok")
        changed_now()
    return store.get(connection_id)


def changed_now():
    events.publish({"kind": "connections"})

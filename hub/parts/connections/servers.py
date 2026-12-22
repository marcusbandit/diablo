"""The open links to his servers, and what the hub does when one is slow or gone."""

import hashlib
import ipaddress
import json
import logging
import re
import socket
import threading
import time
from urllib.parse import parse_qsl, urlsplit

from ... import events
from . import catalog, keyring, store, wire
from .wire import Problem

logger = logging.getLogger(__name__)

CHECK_S = 12
REST_S = 60
FAILS = 2
AT_ONCE = 4
IDLE_S = 600
DOWN = ("away", "slow", "stopped", "no_program", "busy")

NUMBERS = re.compile(r"^(0x[0-9a-f]*|\d+)(\.(0x[0-9a-f]*|\d+)){0,3}$")
KEYS = {"pass", "passwd", "pwd", "auth", "authorization", "credential", "credentials", "signature", "sig", "pat", "jwt", "bearer"}
KEY_END = re.compile(r"(?:key|token|secret|password)s?$", re.I)
UUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", re.I)
WORD = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")

transport = None
_lock = threading.Lock()
_open = {}
_rest = {}
_slots = {}


def command_print(command):
    return hashlib.sha256(json.dumps(command).encode()).hexdigest()


def headers(auth, header, secret):
    if auth == "bearer":
        return {"Authorization": f"Bearer {secret}"}
    return {header: secret} if auth == "header" else {}


def link(connection, secret):
    """A new link to a server. A program runs only with the very command he said yes to."""
    if connection["kind"] == store.STDIO:
        if connection["approved"] != command_print(connection["command"]):
            raise Problem("unasked")
        return wire.Program(connection["command"], keyring.home_of(connection["id"]), {connection["header"]: secret} if connection["auth"] == "header" else None)
    return wire.Http(connection["address"], headers(connection["auth"], connection["header"], secret), transport)


def _of(connection):
    """The link that is open for it, or a new one when anything about it changed."""
    secret = keyring.get(connection["id"], connection["address"]) if connection["auth"] != "none" else ""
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
        found.finish()
    return fresh


def drop(connection_id):
    with _lock:
        _, found = _open.pop(connection_id, (None, None))
        _rest.pop(connection_id, None)
    if found:
        found.finish()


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
        found = _of(connection).call("tools/call", {"name": tool, "arguments": arguments}, wire.Deadline(seconds))
    except Problem as problem:
        _went(connection["id"], problem.code)
        raise
    finally:
        slot.release()
    _went(connection["id"], "")
    return found


def look(connection, secret, seconds=CHECK_S):
    """What a server lists with this key, over a link of its own that is closed again. Raises Problem."""
    found = link(connection, secret)
    try:
        return found.tools(wire.Deadline(seconds))
    finally:
        found.finish()


def check(connection_id, seconds=CHECK_S):
    """Reads a connection's tools again. What it had stays when the server cannot be reached."""
    connection = store.get(connection_id)
    if connection is None or connection["question"] or not connection["enabled"]:
        return connection
    try:
        listed, code = catalog.of(connection, _of(connection).tools(wire.Deadline(seconds))), ""
    except Problem as problem:
        listed, code = None, problem.code
    with store.changing:
        now = store.get(connection_id)
        if now is None or not now["enabled"] or any(now[key] != connection[key] for key in ("address", "auth", "header")):
            return now
        _went(connection_id, code)
        changed = store.keep_tools(connection_id, listed) if listed is not None else False
        store.change(connection_id, problem=code, checked=time.time())
    if changed or code != connection["problem"]:
        logger.info("connection %s: %s", connection_id, code or "ok")
        changed_now()
    return store.get(connection_id)


def changed_now():
    events.publish({"kind": "connections"})


def private_host(host):
    """Whether an address stays on his own network, where it may be plain http."""
    host = (host or "").rstrip(".").lower()
    try:
        address = ipaddress.ip_address(socket.inet_ntoa(socket.inet_aton(host)) if NUMBERS.match(host) else host)
        address = getattr(address, "ipv4_mapped", None) or address
    except (ValueError, OSError):
        if NUMBERS.match(host):
            return False
        return "." not in host or host.endswith((".local", ".lan", ".internal", ".home.arpa", ".localhost", ".ts.net"))
    return address.is_loopback or address.is_private or address in ipaddress.ip_network("100.64.0.0/10")


def keyed(query):
    """Whether an address carries what looks like a key behind its question mark, also one without a name."""
    for name, value in parse_qsl(query, keep_blank_values=True):
        words = [name.lower(), *(word.lower() for word in WORD.findall(name))]
        if value and (name.lower() == "code" or any(word in KEYS or KEY_END.search(word) for word in words)):
            return True
        if any(len(each) >= 32 and re.fullmatch(r"[A-Za-z0-9_.~+/=-]+", each) and re.search(r"\d", each) and not UUID.match(each) for each in (name, value)):
            return True
    return False


def address(text):
    """An address as it is kept. Raises Problem for one no key may be sent to."""
    text = str(text or "").strip()
    try:
        found = urlsplit(text)
        port = found.port
    except ValueError:
        raise Problem("address") from None
    if found.scheme not in ("http", "https") or not found.hostname or found.username or found.password or not text.isascii() or not text.isprintable() or " " in text or len(text) > 2000:
        raise Problem("address")
    if found.scheme == "http" and not private_host(found.hostname):
        raise Problem("open_line")
    if keyed(found.query):
        raise Problem("address_key")
    netloc = f"[{found.hostname}]" if ":" in found.hostname else found.hostname
    return found._replace(netloc=f"{netloc}:{port}" if port else netloc, fragment="").geturl()

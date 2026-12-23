"""Which hub this is, the main one or its standby, and what a standby lets through.

A standby mirrors the main hub (hub/parts/standby/standby.py) and answers only while the main hub is down. The
rest of the hub asks here, never the mirror."""

import contextlib

from . import fleet, parts
from .config import get_config

WRITABLE = {
    ("POST", "/v1/chat"),
    ("POST", "/v1/chat/ready"),
    ("POST", "/v1/chat/settle"),
    ("PUT", "/v1/sections"),
    ("POST", "/v1/facts"),
    ("POST", "/v1/messages"),
    ("POST", "/v1/act"),
    ("POST", "/v1/speech"),
    ("POST", "/v1/speech/stream"),
    ("POST", "/v1/feeling"),
    ("POST", "/v1/gate/check"),
    ("POST", "/v1/session/tools"),
    ("POST", "/v1/session/hook/rules"),
    ("POST", "/v1/session/hook/outside"),
}

ENDING = {("POST", "/v1/gate/check"), ("POST", "/v1/session/tools")}
"""What a turn that was going when the main hub came back still needs to end well."""

now = {"state": "mirror"}
_writes = {"open": 0}


def main_hub():
    return fleet.by_role("hub") or "the main hub"


def primary_url():
    table = get_config().get("standby")
    if not isinstance(table, dict):
        return ""
    return str(table.get("primary") or "").rstrip("/")


def is_standby():
    return bool(primary_url())


def role():
    return "standby" if is_standby() else "primary"


def state():
    return now["state"] if is_standby() else "primary"


def serving():
    return not is_standby() or now["state"] == "active"


def open_writes():
    return _writes["open"]


@contextlib.contextmanager
def writing():
    _writes["open"] += 1
    try:
        yield
    finally:
        _writes["open"] -= 1


def allowed(method, path):
    if not is_standby() or path in parts.always_open():
        return True
    if now["state"] == "draining" and (method, path) in ENDING:
        return True
    if now["state"] != "active":
        return False
    open_to = WRITABLE | parts.writable()
    return method in ("GET", "HEAD") or (method, path) in open_to or any(way == "*" and path.startswith(under) for way, under in open_to)

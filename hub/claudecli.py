"""The claude CLI on this box as a session of the hub runs it: the program, the model he picked and the MCP servers it gets."""

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from . import lockguard, parts, personas, session, settings
from .skillbook import HUB_ROOT


def model():
    return str(settings.get("brain.claude.model") or "claude-sonnet-5-5")


def effort():
    return str(settings.get("brain.claude.effort") or "medium")


def executable(name):
    for candidate in (shutil.which(name), str(Path.home() / ".local" / "bin" / name), f"/usr/bin/{name}"):
        if candidate and os.access(candidate, os.X_OK):
            return candidate
    return None


@dataclass(frozen=True)
class Session:
    """The session a part's own MCP servers are for: its conversation, its lock guard, the turn beside it, the persona, and its key
    with the hub when its tools come from there."""

    conv: str = "main"
    guard: str = "main"
    turn: str = ""
    persona: str = ""
    key: str = ""


def mcp_config(conv, turn_key="main", persona=None, asks=None, key=None):
    """The MCP servers a session starts with. key is the one it has with the hub (hub/session.py); left out, a new one is made."""
    who = identity(conv, turn_key, persona, asks)
    if session.in_hub():
        key = session.start(who) if key is None else key
        servers = {"diablo": {"type": "http", "url": session.address(), "headers": {session.HEADER: key}}}
    else:
        key, servers = "", {"diablo": beside(who)}
    servers.update(part_servers(Session(conv, who.guard, who.turn, who.persona, key)))
    return {"mcpServers": servers}


def identity(conv, turn_key="main", persona=None, asks=None):
    asking = asks if asks is not None else "" if turn_key == "main" else turn_key
    return session.Session(conv, lockguard.guard_key(conv, turn_key), asking, personas.of(persona), str(lockguard.turn_path(conv, turn_key)))


def beside(who):
    """The hub's own tools as a process beside the session, which reads the hub's token and database itself."""
    env = {key: value for key, value in os.environ.items() if key.startswith("DIABLO_")}
    env.update({
        "DIABLO_HUB_DB": os.environ.get("DIABLO_HUB_DB", str(HUB_ROOT / "diablo.db")),
        **{name: getattr(who, field) for name, field in session.NAMES.items()},
        "PYTHONPATH": str(HUB_ROOT),
    })
    return {"type": "stdio", "command": sys.executable, "args": ["-m", "hub.mcp_server"], "env": env}


def part_servers(session=Session()):
    """The MCP servers the parts give a session beside the hub's own."""
    return {name: server for hook in parts.hooks("session servers") for name, server in hook(session).items()}


def write_private(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    os.chmod(tmp, 0o600)
    tmp.replace(path)

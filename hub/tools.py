"""Every tool of the hub, found in its parts (hub/parts/<id>/tools.py) and in the core (hub/coretools.py).

A tool is declared once, with all that is known of it: what a step of it is called on his screen, whether
a locked desk or a stream holds it back, whether it is loaded from the start. The lock guard and streamer
mode read that from a bare subprocess, so this file and the declarations import nothing heavy; the tool's
description and its handler are read from the file that runs it when they are needed.
"""

from dataclasses import replace
from fnmatch import fnmatchcase

from . import coretools, parts


def found():
    """Every tool by name. Two parts never share one."""
    by_name = {}
    for owner, listed in (("brain", coretools.TOOLS), *((part.id, part.tools) for part in parts.PARTS)):
        for tool in listed:
            if tool.name in by_name:
                raise ValueError(f"{owner} declares the tool {tool.name}, which the core or another part already has")
            by_name[tool.name] = tool if owner == "brain" else replace(tool, package=f"{parts.__name__}.{owner}")
            OWNERS[tool.name] = owner
    return by_name


def short(name):
    """A tool's own name, from Claude's mcp__server__tool."""
    return str(name or "").rsplit("__", 1)[-1]


def get(name):
    return BY_NAME.get(short(name))


def part_of(name):
    """The id of the part a tool belongs to, or nothing for one the hub does not have."""
    return OWNERS.get(short(name), "")


def spec(name):
    return get(name).spec()


def names(brain):
    return [tool.name for tool in LISTED if tool.brain in ("", brain)]


def always_loaded():
    """The tools a session has from the start, in the order the charter names them."""
    return [tool.name for tool in sorted((tool for tool in LISTED if tool.loaded), key=lambda tool: tool.loaded)]


def private():
    """The tools that streamer mode may hold back at the desk."""
    return {tool.name for tool in LISTED if tool.private}


def marked(flag, name, arguments=None):
    """Whether the tool with this very name carries the flag, `locked` or `private`, for these arguments."""
    tool = BY_NAME.get(str(name or ""))
    held = getattr(tool, flag) if tool else False
    return bool(held(arguments if isinstance(arguments, dict) else {})) if callable(held) else bool(held)


def shell(name):
    """Where a tool runs its `command` as a shell line: "here", "host" for the machine its `host` names, or nothing.
    Bash is a claude session's own."""
    tool = get(name)
    return tool.shell if tool else "here" if short(name) == "Bash" else ""


def plain(name):
    """A tool's own name, out of the one a session calls it by, such as mcp__diablo__emit_object or diablo_emit_object."""
    short = str(name or "").rsplit("__", 1)[-1]
    return max((own for own in BY_NAME if short == own or short.endswith("_" + own)), key=len, default=short)


def refreshes(name):
    """The panel that shows what the tool changes."""
    tool = get(name)
    return tool.refreshes if tool else ""


OWNERS = {}
BY_NAME = found()
LISTED = tuple(sorted(BY_NAME.values(), key=lambda tool: tool.order))


def step(name):
    """What the parts call a step with this name (Part.steps), or None."""
    return next((step for part in parts.PARTS for step in part.steps if fnmatchcase(name, step.names)), None)

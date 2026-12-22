"""What he lets each tool do: always allow, ask or never, on top of what the tool itself says it does (hub/gate.py).

A tool that changes something of his is allowed until he says otherwise, and one that speaks for him, pays, publishes or signs in
asks. He can make any of them stricter. The second kind never becomes Allow as a whole: for one address or site there is
Always on a card. Reading never asks, so tools that only read are not listed. The gate and `held` in hub/toolcall.py hold it for
every brain. Tools of a connection have their own in hub/parts/connections.
"""

import json
import threading

from . import components, settings, tools
from .part import ACT, READ

ALLOW, ASK, NEVER = "allow", "ask", "never"
KEY = "gate.tools"
_lock = threading.Lock()
REFUSED = "refused: he set {tool} to Blocked in Permissions, so it does not run. Tell him that in a line when he asked for it; do not reach the same end another way."


class Problem(ValueError):
    """A choice that a tool does not have."""


def kept():
    try:
        found = json.loads(settings.get(KEY) or "{}")
    except (TypeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def usual(tool):
    """What a tool has by itself. One that changes something only after a card of its own asks too."""
    return ALLOW if callable(tool.does) or tool.does == ACT and not tool.asks else ASK


def ways(tool):
    return [ALLOW, ASK, NEVER] if usual(tool) == ALLOW else [ASK, NEVER]


def of(tool):
    """What he chose for this tool, or what it has by itself."""
    chosen = kept().get(tool.name)
    return chosen if chosen in ways(tool) else usual(tool)


def asks(tool):
    """Whether he wants to be asked about a tool that is allowed by itself."""
    return usual(tool) == ALLOW and of(tool) == ASK


def blocked(name):
    tool = tools.BY_NAME.get(name)
    return tool is not None and of(tool) == NEVER


def refusal(tool, arguments):
    """Why a call does not run when he blocked its tool. One that only looks something up still does, but for a tool that finds out
    on the way whether it has to ask, such as a click on a page."""
    if not blocked(tool.name):
        return None
    try:
        looks = callable(tool.does) and not tool.asks and tool.does(arguments) == READ
    except Exception:
        looks = False
    return None if looks else REFUSED.format(tool=tool.name)


def choosable(tool):
    """Whether he can choose for a tool. One that only the API brain has, such as its shell, is left out: the claude CLI does
    the same with a tool of its own, so Blocked would not hold."""
    return tool is not None and tool.does != READ and tool.brain != "api"


def title(name):
    return name.replace("_", " ").capitalize()


def listed():
    """The tools that do something, by the part they belong to."""
    groups = {}
    for tool in tools.LISTED:
        if not choosable(tool):
            continue
        owner = tools.OWNERS.get(tool.name) or "brain"
        if not components.on(owner):
            continue
        group = groups.setdefault(owner, {"id": owner, "title": components.BY_ID[owner].title if owner in components.BY_ID else "Diablo", "tools": []})
        group["tools"].append({"name": tool.name, "title": title(tool.name), "gate": of(tool), "ways": ways(tool)})
    return list(groups.values())


def choose(name, gate):
    tool = tools.BY_NAME.get(name)
    if not choosable(tool):
        raise KeyError(name)
    if gate not in ways(tool):
        raise Problem(f"{name} can be {' or '.join(ways(tool))}")
    with _lock:
        chosen = {each: value for each, value in kept().items() if each != name}
        if gate != usual(tool):
            chosen[name] = gate
        settings.set_setting(KEY, json.dumps(chosen, sort_keys=True))

"""The claude.ai connectors a session of the hub goes without: those never wanted, and those a part does the work of itself.

A part names its own through the hook "connectors left out", which answers {the connector: what to use instead}, or {} while
the connector is still needed. One is not loaded, not named in a pack, and refused by a hook if it shows up all the same.
"""

import logging
import re
import shlex

from . import parts

logger = logging.getLogger(__name__)

NEVER = ("claude.ai Claude Docs", "claude.ai Google Slides", "claude.ai Gmail")


def replaced():
    """{connector: what to use instead} of the parts that are on. One that cannot tell keeps its connector."""
    out = {}
    for hook in parts.hooks("connectors left out"):
        try:
            out.update(hook())
        except Exception:
            logger.exception("cannot tell which connectors are left out")
    return out


def left_out():
    return (*NEVER, *replaced())


def prefix(name):
    """What every tool of a connector starts with."""
    return f"mcp__{re.sub(r'[^A-Za-z0-9_-]', '_', name)}__"


def wanted(tools):
    """These tools without those of a connector that is left out."""
    gone = tuple(prefix(name) for name in left_out())
    return [tool for tool in tools if not tool.startswith(gone)]


def refusals():
    """The PreToolUse entries that refuse what a part took over."""
    return [{"matcher": f"{prefix(name)}.*", "hooks": [{"type": "command", "command": f"cat >/dev/null; printf '%s\\n' {shlex.quote(f'refused: {instead}')} >&2; exit 2"}]}
            for name, instead in replaced().items()]

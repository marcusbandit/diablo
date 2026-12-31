"""Runs a tool for a turn: the Claude session's, through the hub's MCP server, or the api brain's (hub/tools.py)."""

import inspect
from dataclasses import dataclass, field

from . import character, components, doors, events, gate, lockguard, outside, permissions, reading, streamer, tools


@dataclass
class Call:
    """The turn a tool is called from. `brain` is session or api. A session's tools run in a process
    beside the hub, so it brings its own ways to the hub: ask (his question tools), ask_card (a card the
    hub built), save_task, write_fact, hub, which has the hub run a call that waits for his yes (hub/gate.py),
    and check, which only asks it whether a call may run here.
    Without them a tool does the work here."""

    brain: str = "api"
    conv: str = "main"
    guard: str = "main"
    persona: str = None
    turn: object = None
    message: object = None
    workspace: str = ""
    spoken: bool = False
    objects: list = field(default_factory=list)
    ask: object = None
    ask_card: object = None
    save_task: object = None
    write_fact: object = None
    hub: object = None
    check: object = None


def offered(brain, persona=""):
    """The tools a brain gets, without those of components that are off."""
    return [tool for tool in tools.LISTED if tool.offered_to(brain, persona) and components.tool_on(tool.name)]


def off(name):
    """Why the tool is off, or nothing when it is on."""
    return "" if components.tool_on(name) else components.why_off(name)


def held(name, guard, arguments, where):
    """Why this turn may not run the tool at all: it is off, his desk is locked, guests are over, he streams, or it takes
    a yes that is not given in a room with several assistants."""
    tool = tools.BY_NAME.get(name)
    if tool and tool.asks and not tool.rooms and doors.room(guard):
        return f"not done: {doors.ELSEWHERE}."
    return (off(name) or lockguard.refusal(name, guard, where, arguments) or character.refusal(name, guard, arguments, where)
            or streamer.refusal(name, guard, arguments, where))


def brought(tool, arguments):
    """Where the text this call answers with comes from, when that is outside."""
    if tool.shell and reading.brings(arguments.get("command")):
        return outside.PAGE
    return tool.brings(arguments) if callable(tool.brings) else tool.brings


def run(name, arguments, ctx=None):
    """The tool's answer as text. Its handler is given what it names: name, arguments, ctx."""
    ctx = ctx or Call()
    tool = tools.BY_NAME.get(name)
    if tool is None or (tool.brain and tool.brain != ctx.brain):
        return f"unknown tool {name}"
    if not components.tool_on(name):
        return components.why_off(name)
    arguments = arguments or {}
    refused = permissions.refusal(tool, arguments)
    if refused:
        return refused
    if ctx.hub is not None and gate.asks(tool, arguments):
        return ctx.hub(name, arguments)
    cleared = ctx.check(name, arguments) if ctx.check is not None and gate.waits(tool, arguments, ctx.guard) else gate.clear(tool, arguments, ctx)
    if not cleared.run:
        return cleared.said
    outside.mark(ctx.guard, brought(tool, arguments))
    handler = tool.handler()
    given = {"name": tool.name, "arguments": arguments, "ctx": ctx}
    try:
        said = handler(**{key: given[key] for key in inspect.signature(handler).parameters if key in given})
    except gate.NotDone as why:
        if cleared.yes:
            gate.give_back(cleared.yes)
        return f"not done: {why}"
    gate.noted(tool, arguments, ctx, cleared, said)
    if tool.refreshes:
        events.publish({"kind": "panel", "modules": [tool.refreshes, "today"]})
    return said

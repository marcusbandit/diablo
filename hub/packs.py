"""The rules and tools that load only when a line needs them, with Jev as the gate (#600).

Everything in the charter is paid for with every message, so it keeps what holds on any turn. What
belongs to one kind of work is a pack of the part it is about (Pack in hub/part.py): its rules and
the exact tools it needs, so one tool search gets them all. A pack goes into the turn's message,
never into the system prompt or the tool list, so the prompt cache holds. A session gets each pack
once (`session.seen`), and again when it starts over or was compacted.

Three things hand out a pack:

    the state of things   forced(): coach mode or a [japanese] note, an open workout, a T3 event,
                          or wake event, work the router hands over, and a line that reports a
                          meal, a drink or a set. Certain, whatever Jev says
    Jev                   questions(): asked in the call he already gets for the line, never in one of
                          its own. Slow or down, the turn goes ahead as it always did
    Diablo himself        the load_pack tool, from the index that is always in the charter

A pick only ever adds: every tool stays behind tool search whatever was picked. What may never wait
for a pick (the locked screen, buying, guests, asking before sending or deleting, his privacy,
languages and manner) stands in the charter itself.
"""

import fnmatch

from . import parts, settings

PACKS = {pack.name: pack for pack in parts.packs()}
INDEX = {name: pack.what for name, pack in PACKS.items()}
WHEN = {name: pack.when for name, pack in PACKS.items() if pack.when}

YES = "yes"
PREFIX = "pack_"
CONFIDENCE = 0.5


def enabled():
    return str(settings.get("packs.enabled") or "on").strip().lower() not in ("0", "off", "false", "no")


def index():
    """The packs whose components are on (hub/components.py), each with what it is for."""
    from . import components

    return {name: what for name, what in INDEX.items() if components.pack_on(name)}


def questions(live=None):
    """What Jev is asked beside the rest of the line: yes or no for each pack, and what a part asks
    about its own. live is the list of T3's tools, read from its servers when it is not given."""
    on = index()
    asked = {
        PREFIX + name: {"type": "choice", "instructions": f"Does answering the new line need this: {INDEX[name]}",
                        "criteria": {YES: when, "no": "it does not"}}
        for name, when in WHEN.items() if name in on
    }
    for hook in parts.hooks("pack questions"):
        asked.update(hook(on, live))
    return asked


def picked(answer):
    """The packs Jev picked, [] when he gave no answer."""
    if not answer:
        return []
    on = index()

    def sure(question):
        return float(answer.get(f"{question}_confidence") or 0) >= CONFIDENCE

    names = [name for name in WHEN if name in on and answer.get(PREFIX + name) == YES and sure(PREFIX + name)]
    for hook in parts.hooks("pack picks"):
        names += hook(on, answer, sure, names)
    return names


def forced(text="", machine=False, **state):
    """The packs the state of things calls for, whatever Jev says: each part says when its own are
    needed. A turn the hub wrote itself, a machine one, reports no meal and no set."""
    names = [name for hook in parts.hooks("packs needed") for name in hook(str(text), machine, state)]
    on = index()
    return [name for name in names if name in on]


def house_tools(name):
    from . import mcp_server

    listed = [tool["name"] for tool in mcp_server.tools() if not tool.get("_meta")]
    found = [tool for pattern in PACKS[name].tools for tool in listed if fnmatch.fnmatch(tool, pattern)]
    return [f"mcp__diablo__{tool}" for tool in dict.fromkeys(found)]


def render(name, live=None):
    """One pack as it goes into a turn, or "" for a name nobody knows."""
    from . import charter

    if name not in index():
        return ""
    pack = PACKS[name]
    if pack.render:
        return pack.load(pack.render)(name, live)
    tools = house_tools(name) + list(pack.connected)
    load = f"\nIts tools, in one tool search: select:{','.join(tools)}" if tools else ""
    return f"(Pack {name}, part of your standing rules and it holds for the rest of this session.\n{charter.packed().get(name, '')}{load})"


def for_turn(names, seen=()):
    """(text, keys) for a turn: the named packs this session was not given yet, and what to note in
    its seen (hub/rolling.py carried) once the turn ran."""
    on = index()
    fresh = [name for name in dict.fromkeys(names) if name in on and ("pack", name) not in seen]
    return "\n".join(render(name) for name in fresh), [("pack", name) for name in fresh]


def named(arguments):
    """The names a load_pack call asks for, as the packs spell them."""
    names = (arguments or {}).get("names") or []
    return [str(name).strip().lower() for name in ([names] if isinstance(names, str) else names)]


def tool(arguments):
    """load_pack: the packs he asks for himself."""
    names, on = named(arguments), index()
    unknown = [name for name in names if name not in on]
    said = [render(name) for name in names if name in on]
    if unknown or not said:
        said.append(f"No pack called {', '.join(unknown) or 'that'}. There are: {', '.join(on)}.")
    return "\n".join(said)


TOOL = {
    "name": "load_pack",
    "description": "Read the rules and exact tool names of one or more packs from your instructions when the turn did not bring them.",
    "inputSchema": {
        "type": "object",
        "properties": {"names": {"type": "array", "items": {"type": "string", "enum": list(INDEX)}}},
        "required": ["names"],
    },
}


def tool_specs():
    """load_pack as offered now: only the packs whose components are on."""
    names = list(index())
    return [dict(TOOL, inputSchema={"type": "object", "properties": {"names": {"type": "array", "items": {"type": "string", "enum": names}}},
                                    "required": ["names"]})]


TOOLS = tool_specs

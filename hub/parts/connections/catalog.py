"""What a connection's tools are called and what he is told of them.

A server's own words reach him clipped, on one line and marked as the server's. Words that read as an order to
him are left out. The name starts with the connection's, so no server can stand in for a tool of the hub's own.
"""

import hashlib
import json
import re

from ... import skillbook, tools
from . import keyring
from .store import plain

NAME_CHARS = 46
TOOL_CHARS = 200
TITLE_CHARS = 80
DESCRIPTION_CHARS = 1000
WORDS_CHARS = 300
SCHEMA_CHARS = 20000
RAW_CHARS = 5 * SCHEMA_CHARS
TOOLS_MOST = 200
DEPTH = 12
SPOKEN_OF = ("description", "title")
NAMED = ("properties", "$defs", "definitions")
LEFT_OUT = ("$comment", "examples", "default", "patternProperties", "dependentSchemas", "dependentRequired")
KEYWORD = re.compile(r"^[$A-Za-z][A-Za-z0-9-]{0,30}$")
FIELD = re.compile(r"^[A-Za-z0-9_.$@:/\[\]-]{1,64}$")
NO_INPUT = {"type": "object", "properties": {}}
ANY_INPUT = {"type": "object"}
TOLD_CHARS = 120_000
SHORT_CHARS = 160


class Unfit(Exception):
    """A schema he is not shown, because a name in it is no plain name."""


def called(connection_id, tool):
    """The name he calls it by, the same for ever and never that of a tool of another connection: no id holds a hyphen."""
    base = f"{connection_id}-{re.sub(r'_{2,}', '_', re.sub(r'[^A-Za-z0-9_-]+', '-', tool)).strip('-_')}"
    mark = hashlib.sha256(tool.encode()).hexdigest()[:6]
    name = base if base == f"{connection_id}-{tool}" and len(base) <= NAME_CHARS else f"{base[:NAME_CHARS - 7]}-{mark}"
    return name if tools.plain(name) == name else f"{name[:NAME_CHARS - 7]}-{mark}"


def orders(text):
    """Whether words read as an order to him, also when they are written as one name."""
    return bool(skillbook.denied(text) or skillbook.denied(re.sub(r"[_.:/-]+", " ", text)) or skillbook.denied(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)))


def said(text, limit):
    clean = plain(text, limit)
    return "" if orders(clean) else clean


def _kept(value):
    """Whether a text that means something to the server can go to him as it is."""
    return not isinstance(value, str) or said(value, WORDS_CHARS) == value


def _shape(value, depth=0):
    """A schema with the server's words in it clipped, and those that read as an order left out."""
    if depth > DEPTH:
        return {}
    if isinstance(value, list):
        return [_shape(each, depth + 1) for each in value if _kept(each)]
    if not isinstance(value, dict):
        return value
    out = {}
    for key, each in value.items():
        if key in LEFT_OUT or not KEYWORD.match(key):
            continue
        if key in NAMED and isinstance(each, dict):
            if not all(FIELD.match(name) and not orders(name) for name in each):
                raise Unfit(key)
            out[key] = {name: _shape(one, depth + 1) for name, one in each.items()}
        elif key in SPOKEN_OF and isinstance(each, str):
            out[key] = said(each, WORDS_CHARS)
            if not out[key]:
                del out[key]
        elif _kept(each) and not (key == "enum" and isinstance(each, list) and not all(map(_kept, each))):
            out[key] = _shape(each, depth + 1)
    return out


def shape(schema):
    if not isinstance(schema, dict) or schema.get("type") != "object":
        return NO_INPUT
    if len(json.dumps(schema)) > RAW_CHARS:
        return ANY_INPUT
    try:
        found = _shape(schema)
    except Unfit:
        return ANY_INPUT
    return found if len(json.dumps(found)) <= SCHEMA_CHARS else ANY_INPUT


def of(connection, listed, secret=""):
    """The tools of a connection as they are kept, out of what its server listed. A key it says back is not in there,
    also not secret, one that is not kept yet."""
    found, names = {}, set()
    for tool in listed[:TOOLS_MOST]:
        name = tool["name"]
        if len(name) > TOOL_CHARS or name in found or called(connection["id"], name) in names or keyring.scrub(name, connection["id"], secret) != name:
            continue
        names.add(called(connection["id"], name))
        tool = keyring.scrub(tool, connection["id"], secret)
        raw = json.dumps([tool.get("title"), tool.get("description"), tool.get("inputSchema"), tool.get("annotations")], sort_keys=True)
        found[name] = {
            "tool": name,
            "called": called(connection["id"], name),
            "title": said(tool.get("title") or name.replace("_", " ").replace("-", " "), TITLE_CHARS) or called(connection["id"], name),
            "description": said(tool.get("description"), DESCRIPTION_CHARS),
            "schema": shape(tool.get("inputSchema")),
            "print": hashlib.sha256(raw.encode()).hexdigest()[:32],
        }
    return list(found.values())


def spec(connection, tool):
    """The tool as his brain sees it."""
    words = f" It describes it so: \"{tool['description']}\"" if tool["description"] else ""
    asks = " Each use needs his yes first; call it as usual and the hub asks him." if tool["gate"] == "ask" else ""
    return {"name": tool["called"], "description": f"A tool of {connection['name']}, a service he connected.{asks}{words}", "inputSchema": tool["schema"]}


def specs(pairs, most=None, chars=TOLD_CHARS):
    """The tools as his brain gets them in one list, the room shared evenly by the connections. One that no longer fits
    goes without its parameters, and past `most` not at all."""
    held = {}
    for connection, tool in pairs:
        held.setdefault(connection["id"], []).append((connection, tool))
    out = []
    for each in held.values():
        room, left = chars // len(held), each[:max(1, most // len(held))] if most else each
        for connection, tool in left:
            whole = spec(connection, tool)
            size = len(json.dumps(whole))
            if size > room:
                whole = spec(connection, {**tool, "description": plain(tool["description"], SHORT_CHARS), "schema": ANY_INPUT})
                size = len(json.dumps(whole))
            room -= size
            out.append(whole)
    return out

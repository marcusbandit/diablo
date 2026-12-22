"""What a connection's tools are called and what he is told of them.

A server's own words reach him clipped, on one line and marked as the server's. Words that read as an order to
him are left out. The name starts with the connection's, so no server can stand in for a tool of the hub's own.
"""

import hashlib
import json
import re

from ... import skillbook, tools
from .store import plain

NAME_CHARS = 46
TITLE_CHARS = 80
DESCRIPTION_CHARS = 1000
WORDS_CHARS = 300
SCHEMA_CHARS = 20000
TOOLS_MOST = 200
DEPTH = 12
SPOKEN_OF = ("description", "title")
NO_INPUT = {"type": "object", "properties": {}}


def called(connection_id, tool):
    """The name he calls it by, the same for ever and never that of another tool."""
    base = f"{connection_id}-{re.sub(r'_{2,}', '_', re.sub(r'[^A-Za-z0-9_-]+', '-', tool)).strip('-_')}"
    mark = hashlib.sha256(tool.encode()).hexdigest()[:6]
    name = base if base == f"{connection_id}-{tool}" and len(base) <= NAME_CHARS else f"{base[:NAME_CHARS - 7]}-{mark}"
    return name if tools.plain(name) == name else f"{name[:NAME_CHARS - 7]}-{mark}"


def said(text, limit):
    clean = plain(text, limit)
    return "" if skillbook.denied(clean) else clean


def _shape(value, depth=0):
    """A schema with the server's words in it clipped, and those that read as an order left out."""
    if depth > DEPTH:
        return {}
    if isinstance(value, list):
        return [_shape(each, depth + 1) for each in value]
    if isinstance(value, str):
        return plain(value, WORDS_CHARS)
    if not isinstance(value, dict):
        return value
    out = {}
    for key, each in value.items():
        if key in SPOKEN_OF and isinstance(each, str):
            each = said(each, WORDS_CHARS)
            if not each:
                continue
        elif key in ("$comment", "examples", "default") and depth:
            continue
        out[key] = _shape(each, depth + 1)
    return out


def shape(schema):
    if not isinstance(schema, dict) or schema.get("type") != "object":
        return NO_INPUT
    found = _shape(schema)
    size = len(json.dumps(found))
    return found if size <= SCHEMA_CHARS else {"type": "object"}


def of(connection, listed):
    """The tools of a connection as they are kept, out of what its server listed."""
    found = {}
    for tool in listed[:TOOLS_MOST]:
        name = tool["name"][:200]
        raw = json.dumps([tool.get("title"), tool.get("description"), tool.get("inputSchema"), tool.get("annotations")], sort_keys=True)
        found.setdefault(name, {
            "tool": name,
            "called": called(connection["id"], name),
            "title": said(tool.get("title") or name.replace("_", " ").replace("-", " "), TITLE_CHARS) or called(connection["id"], name),
            "description": said(tool.get("description"), DESCRIPTION_CHARS),
            "schema": shape(tool.get("inputSchema")),
            "print": hashlib.sha256(raw.encode()).hexdigest()[:32],
        })
    return list(found.values())


def spec(connection, tool):
    """The tool as his brain sees it."""
    words = f" It describes it so: \"{tool['description']}\"" if tool["description"] else ""
    asks = " Each use needs his yes first; call it as usual and the hub asks him." if tool["gate"] == "ask" else ""
    return {"name": tool["called"], "description": f"A tool of {connection['name']}, a service he connected.{asks}{words}", "inputSchema": tool["schema"]}

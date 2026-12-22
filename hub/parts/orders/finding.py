"""What a tool of a connection answered, as a list of single things: the events of a calendar, the cards of a board. An answer
is structured, or text that holds JSON, or lines in words. Each thing gets a key that stays the same from look to look."""

import hashlib
import json
import re

from ... import happened

LISTS = ("items", "results", "data", "events", "entries", "records", "rows", "issues", "messages", "tasks")
ONE = ("id", "uid", "uuid", "key", "iCalUID", "ical_uid", "guid")
KEYS = (*ONE, "number", "url", "link", "href")
TITLES = ("title", "summary", "subject", "name", "text", "description", "message")
MOST = 500
KEY_CHARS = 80
POINT = re.compile(r"^\s*(?:[-*\u2022]|\d{1,4}[.)])\s+(.*\S)")
NOTHING = re.compile(r"^(no|none|nothing|0)\b", re.IGNORECASE)


def print_of(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]


def rows(value):
    """The single things in a value: the list it is or holds, else the value itself."""
    if isinstance(value, list):
        return value
    if not isinstance(value, dict):
        return [] if value is None else [value]
    lists = {name: each for name, each in value.items() if isinstance(each, list)}
    named = next((lists[name] for name in LISTS if name in lists), None)
    if named is not None:
        return named
    if any(value.get(name) not in (None, "") for name in ONE):
        return [value]
    if lists:
        return max(lists.values(), key=lambda each: (any(isinstance(one, dict) for one in each), len(each)))
    inside = [each for each in value.values() if isinstance(each, dict)]
    if len(inside) == 1 and any(isinstance(each, list) for each in inside[0].values()):
        return rows(inside[0])
    return [value] if value else []


def said(text):
    """The single things in an answer in words: its points, else its paragraphs, else its lines."""
    try:
        return rows(json.loads(text))
    except ValueError:
        pass
    lines = [line.strip() for line in text.splitlines()]
    points = [found.group(1) for found in map(POINT.match, lines) if found]
    if points:
        return points
    parts = [" ".join(part.split()) for part in re.split(r"\n\s*\n", text) if part.strip()]
    parts = parts if len(parts) > 1 else [line for line in lines if line]
    return [] if len(parts) == 1 and NOTHING.match(parts[0]) else parts


def things(result):
    held = result.get("structuredContent")
    if isinstance(held, dict) and len(held) == 1 and isinstance(next(iter(held.values())), str):
        return said(next(iter(held.values())))
    if held is not None:
        return rows(held)
    found = []
    for block in result.get("content") if isinstance(result.get("content"), list) else []:
        words = block.get("text") if isinstance(block, dict) and block.get("type") == "text" else None
        if isinstance(words, str) and words.strip():
            found += said(words)
    return found


def at(thing, path):
    """A value inside a thing by its name, or by names with dots between them."""
    for name in path.split("."):
        thing = thing.get(name) if isinstance(thing, dict) else None
    return thing


def key_of(thing, named=""):
    for name in (named, *KEYS) if named else KEYS:
        value = at(thing, name)
        if isinstance(value, (str, int, float)) and not isinstance(value, bool) and str(value).strip():
            return print_of([name, str(value)])
    return print_of(thing)


def found(result, named=""):
    """{key: {print, thing}} in the order they came. Those that share a key, such as the days of one event, are one thing."""
    out = {}
    for thing in things(result)[:MOST]:
        key = key_of(thing, named)
        if key in out:
            out[key]["print"] = print_of([out[key]["print"], print_of(thing)])
        else:
            out[key] = {"print": print_of(thing), "thing": thing}
    return out


def title(thing):
    if isinstance(thing, dict):
        words = [thing.get(name) for name in TITLES] + list(thing.values())
        thing = next((each for each in words if isinstance(each, str) and each.strip()), "")
    return happened.line(thing, happened.TITLE_CHARS)


def text(thing):
    if not isinstance(thing, dict):
        return str(thing)[:happened.TEXT_CHARS]
    lines = (f"{name}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}" for name, value in thing.items() if value not in (None, "", [], {}))
    return "\n".join(lines)[:happened.TEXT_CHARS]

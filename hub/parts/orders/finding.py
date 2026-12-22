"""What a tool of a connection answered, as a list of single things: the events of a calendar, the cards of a board. An answer
is structured, or text that holds JSON, or lines in words. Each thing gets a key that stays the same from look to look, and
whether something is one of the things never hangs on how many there are."""

import hashlib
import json
import re

from ... import happened
from .words import LOOK

LISTS = ("items", "results", "data", "events", "entries", "records", "rows", "issues", "messages", "tasks", "cards", "files", "pages", "threads")
ONE = ("id", "uid", "uuid", "key", "iCalUID", "ical_uid", "guid")
KEYS = (*ONE, "number", "url", "link", "href")
TITLES = ("title", "summary", "subject", "name", "text", "description", "message")
MOST = 5000
KEY_CHARS = 80
POINT = re.compile(r"^(\s*)(?:[-*\u2022]|\d{1,4}[.)])\s+(.*\S)")
COUNTED = re.compile(r"^(found|showing|listing|total)\b.*\d", re.IGNORECASE)
NOTHING = re.compile(r"^(no|none|nothing|0)\b", re.IGNORECASE)


class Unreadable(ValueError):
    """The answer is none the hub can compare, in words for him."""


def load(text):
    """JSON in a text, of nothing but what can be kept. Raises ValueError."""
    try:
        value = json.loads(text)
        if "\\ud" in text.lower():
            value = json.loads(json.dumps(value, ensure_ascii=False).encode("utf-16", "surrogatepass").decode("utf-16", "replace"))
    except RecursionError:
        raise ValueError("nested too deep") from None
    return value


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
        held = [one for each in lists.values() for one in each]
        return [one for one in held if isinstance(one, dict)] or held
    inside = [each for each in value.values() if isinstance(each, dict)]
    if len(inside) == 1 and any(isinstance(each, list) for each in inside[0].values()):
        return rows(inside[0])
    return [value] if value else []


def said(text):
    """The single things in an answer in words: its points, each with what stands under it, else its paragraphs, else its lines.
    A line that only introduces or counts them is none."""
    try:
        return rows(load(text))
    except ValueError:
        pass
    lines = text.expandtabs().splitlines()
    points = [found for found in map(POINT.match, lines) if found]
    if points:
        return pointed(lines, min(len(found.group(1)) for found in points))
    parts = [" ".join(part.split()) for part in re.split(r"\n\s*\n", text) if part.strip()]
    parts = parts if len(parts) > 1 else [line.strip() for line in lines if line.strip()]
    if parts and (parts[0].endswith(":") or COUNTED.match(parts[0])):
        parts = parts[1:]
    return [] if len(parts) == 1 and NOTHING.match(parts[0]) else parts


def pointed(lines, least):
    """The points furthest to the left, each with the lines under it."""
    out = []
    for line in lines:
        found = POINT.match(line)
        if found and len(found.group(1)) <= least:
            out.append(found.group(2))
        elif out and line.strip():
            out[-1] += f"\n{line.strip()}"
    return out


def text_of(block):
    held = block.get("resource") if block.get("type") == "resource" else block if block.get("type") == "text" else None
    return held["text"] if isinstance(held, dict) and isinstance(held.get("text"), str) else None


def things(result):
    held = result.get("structuredContent")
    if isinstance(held, dict) and len(held) == 1 and isinstance(next(iter(held.values())), str):
        return said(next(iter(held.values())))
    if held is not None:
        return rows(held)
    blocks = [block for block in result.get("content") or [] if isinstance(block, dict)] if isinstance(result.get("content"), list) else []
    texts = [text for text in map(text_of, blocks) if text is not None]
    if blocks and not texts:
        raise Unreadable(LOOK["no_text"])
    return [each for text in texts if text.strip() for each in said(text)]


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
    return print_of(thing.partition("\n")[0] if isinstance(thing, str) else thing)


def found(result, named=""):
    """{key: {print, thing}} in the order they came. Those that share a key, such as the days of one event, are one thing; words
    that begin alike are told apart by their number. Raises Unreadable."""
    listed, prints, out, alike = things(result), {}, {}, {}
    if len(listed) > MOST:
        raise Unreadable(LOOK["too_long"].format(count=MOST))
    for thing in listed:
        key = key_of(thing, named)
        if isinstance(thing, str):
            alike[key] = alike.get(key, 0) + 1
            key = key if alike[key] == 1 else print_of([key, alike[key]])
        prints.setdefault(key, []).append(print_of(thing))
        out.setdefault(key, {"thing": thing})
    return {key: {"print": print_of(sorted(prints[key])), "thing": each["thing"]} for key, each in out.items()}


def in_words(found):
    """Whether an answer was words and no things with names in them, as an error in plain words is too."""
    return bool(found) and all(isinstance(each["thing"], str) for each in found.values())


def words(value):
    """All the texts in a thing, whole."""
    if isinstance(value, dict):
        return " ".join(map(words, value.values()))
    if isinstance(value, list):
        return " ".join(map(words, value))
    return "" if value is None else str(value)


def title(thing):
    if isinstance(thing, dict):
        words = [thing.get(name) for name in TITLES] + list(thing.values())
        thing = next((each for each in words if isinstance(each, str) and each.strip()), "")
    elif isinstance(thing, str):
        thing = thing.partition("\n")[0]
    return happened.line(thing, happened.TITLE_CHARS)


def text(thing):
    if not isinstance(thing, dict):
        return str(thing)[:happened.TEXT_CHARS]
    lines = (f"{name}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}" for name, value in thing.items() if value not in (None, "", [], {}))
    return "\n".join(lines)[:happened.TEXT_CHARS]

"""What a tool of a connection answered, as a list of single things: the events of a calendar, the cards of a board. An answer
is structured, or text that holds JSON, or lines in words. Each thing gets a key that stays the same from look to look, and
whether something is one of the things never hangs on how many there are."""

import hashlib
import json
import re

from ... import happened
from .words import LOOK

LISTS = ("items", "results", "data", "events", "entries", "records", "rows", "issues", "messages", "tasks", "cards", "files", "pages", "threads")
IDS = ("id", "uid", "uuid", "key", "iCalUID", "ical_uid", "guid")
KEYS = (*IDS, "number", "url", "link", "href")
TITLES = ("title", "summary", "subject", "name", "text", "description", "message")
MOST = 5000
KEY_CHARS = 80
NONE, LIST, POINTS, ONE, WORDS = "none", "list", "points", "one", "words"
SURE, LOOSE = (LIST, POINTS), (ONE, WORDS)
POINT = re.compile(r"^(\s*)(?:[-*\u2022]|\d{1,4}[.)])\s+(.*\S)")
COUNTED = re.compile(r"^(found|showing|listing|total)\b.*\d", re.IGNORECASE)
COUNTS = re.compile(r"^((you have|there are|there is)\b.*\d|\d+ \w+( found| listed| in total)?[.:]?$)", re.IGNORECASE)
NOTHING = re.compile(r"^((there (are|is|were|was)|you have|found) )?((currently|still) )?(no|none|nothing|0)\b", re.IGNORECASE)
TROUBLE = re.compile(r"\bno (such|valid|access|permissions?|connection|response|token|auth\w*|route|network|internet)\b", re.IGNORECASE)
FAULT = re.compile(r"\b(fail(ed|ure)?|limit(ed)?|denied|expired|invalid|unauthori[sz]ed|forbidden|unavailable|timed? ?out|try again|retry|sign in|log ?in|cannot|could not|unable)\b", re.IGNORECASE)
ERROR = re.compile(r"^(error|exception|traceback)\b[^:(]{0,40}[:(]", re.IGNORECASE)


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
    """What form a value has and the single things in it: those of the list it is or holds, or the value itself. Raises
    Unreadable when it tells of an error and lists nothing."""
    if isinstance(value, list):
        return LIST, value
    if value in (None, "", {}) or isinstance(value, dict) and all(each is None for each in value.values()):
        return NONE, []
    if not isinstance(value, dict):
        return (WORDS if isinstance(value, str) else ONE), [value]
    if went_wrong(value):
        raise Unreadable(LOOK["error"])
    if any(value.get(name) not in (None, "") for name in IDS) and not any(isinstance(value.get(name), list) for name in LISTS):
        return LIST, [value]
    lists = {name: each for name, each in value.items() if isinstance(each, list)}
    named = next((lists[name] for name in LISTS if name in lists), None)
    if named is not None:
        return LIST, named
    if lists:
        held = [one for each in lists.values() for one in each]
        return LIST, [one for one in held if isinstance(one, dict)] or held
    inside = [each for each in value.values() if isinstance(each, dict)]
    if len(inside) == 1 and any(isinstance(each, list) for each in inside[0].values()):
        return rows(inside[0])
    return ONE, [value]


def went_wrong(value):
    if any(isinstance(each, list) and each for name, each in value.items() if name != "errors"):
        return False
    return bool(value.get("error") or value.get("errors")) or str(value.get("status")).lower() == "error" or value.get("success") is False or value.get("ok") is False


def json_in(text):
    """The JSON a text is, or ends with under a heading or between code marks. Raises ValueError."""
    start = re.search(r"^[ \t]*[\[{]", text, re.MULTILINE)
    return load(text[start.end() - 1:].rstrip().removesuffix("```") if start else text)


def said(text):
    """The same for an answer in words: its points, each with what stands under it, else its paragraphs, else its lines. A line
    that only introduces or counts them is none. Raises Unreadable when it only tells of an error."""
    try:
        return rows(json_in(text))
    except Unreadable:
        raise
    except ValueError:
        pass
    lines = text.expandtabs().splitlines()
    points = [found for found in map(POINT.match, lines) if found]
    if points:
        return POINTS, pointed(lines, min(len(found.group(1)) for found in points))
    parts = [" ".join(part.split()) for part in re.split(r"\n\s*\n", text) if part.strip()]
    parts = parts if len(parts) > 1 else [line.strip() for line in lines if line.strip()]
    if parts and ERROR.match(parts[0]):
        raise Unreadable(LOOK["error"])
    if parts and (parts[0].endswith(":") or COUNTED.match(parts[0]) or len(parts) > 1 and COUNTS.match(parts[0])):
        parts = parts[1:]
    if not parts or len(parts) == 1 and NOTHING.match(parts[0]) and not TROUBLE.search(parts[0]):
        return NONE, []
    return WORDS, parts


def pointed(lines, least):
    """The points furthest to the left, each with the lines under it. A line beside them that counts them is part of none."""
    out = []
    for line in lines:
        found = POINT.match(line)
        if found and len(found.group(1)) <= least:
            out.append(found.group(2))
        elif out and line.strip() and not (len(line) - len(line.lstrip()) <= least and (COUNTED.match(line.strip()) or COUNTS.match(line.strip()))):
            out[-1] += f"\n{line.strip()}"
    return out


def text_of(block):
    held = block.get("resource") if block.get("type") == "resource" else block if block.get("type") == "text" else None
    return held["text"] if isinstance(held, dict) and isinstance(held.get("text"), str) else None


def things(result):
    """The form of an answer and the single things in it. A list counts before words that stand beside it."""
    held = result.get("structuredContent")
    if isinstance(held, dict) and len(held) == 1 and isinstance(next(iter(held.values())), str):
        return said(next(iter(held.values())))
    if held is not None:
        return rows(held)
    blocks = [block for block in result.get("content") or [] if isinstance(block, dict)] if isinstance(result.get("content"), list) else []
    texts = [text for text in map(text_of, blocks) if text is not None]
    if blocks and not texts:
        raise Unreadable(LOOK["no_text"])
    parts = [part for part in (said(text) for text in texts if text.strip()) if part[0] != NONE]
    form = next((form for form in (LIST, POINTS, WORDS, ONE) if any(part[0] == form for part in parts)), NONE)
    if form == ONE and len(parts) > 1:
        form, parts = LIST, [(LIST, listed) for _, listed in parts]
    return form, [each for part, listed in parts if part == form or form == WORDS for each in listed]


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
    """The form of an answer and {key: {print, thing}} in the order they came. Those that share a key, such as the days of one event, are one thing; words
    that begin alike are told apart by their number. Raises Unreadable."""
    (form, listed), prints, out, alike = things(result), {}, {}, {}
    if len(listed) > MOST:
        raise Unreadable(LOOK["too_long"].format(count=MOST))
    for thing in listed:
        key = key_of(thing, named) if form != ONE else ONE
        if isinstance(thing, str):
            alike[key] = alike.get(key, 0) + 1
            key = key if alike[key] == 1 else print_of([key, alike[key]])
        prints.setdefault(key, []).append(print_of(thing))
        out.setdefault(key, {"thing": thing})
    return form, {key: {"print": print_of(sorted(prints[key])), "thing": each["thing"]} for key, each in out.items()}


def reads_as_fault(form, found):
    """Whether a lone line in words may well be an error, which nothing marks as one."""
    return form == WORDS and len(found) == 1 and all(FAULT.search(str(each["thing"])) or TROUBLE.search(str(each["thing"])) for each in found.values())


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

"""What came of a meeting, as a document of his."""

import datetime as dt
import re

from ... import owner, parts
from ..dialogue import summing
from .words import SERVICES

WAIT_S = 300
LIST = {"type": "array", "items": {"type": "string"}}
SCHEMA = {
    "type": "object",
    "properties": {
        "result": {"type": "string", "description": "one to three plain sentences for him: what matters most, and what he has to do himself"},
        "decisions": {**LIST, "description": "what was decided, one sentence each, with every number, day and name. Empty when nothing was"},
        "todo": {
            "type": "array",
            "description": "who does what",
            "items": {
                "type": "object",
                "properties": {"who": {"type": "string", "description": "the name, or empty when nobody was named"}, "what": {"type": "string"}, "by": {"type": "string", "description": "until when, or empty"}},
                "required": ["who", "what", "by"],
            },
        },
        "open": {**LIST, "description": "questions that were left open"},
        "topics": {
            "type": "array",
            "description": "the notes, in the order it was talked about",
            "items": {"type": "object", "properties": {"title": {"type": "string"}, "points": LIST}, "required": ["title", "points"]},
        },
    },
    "required": ["result", "decisions", "todo", "open", "topics"],
}
SIGNS, BEGINS = re.compile(r"([\\`*_\[\]<>|~&])"), re.compile(r"^(\d*)([#+.)=-])")
LINKS, APART = re.compile(r"(?<=:)(?=//)|(?<=www)(?=\.)|(?<=@)(?=\w)", re.I), "\u2060"
TASK = "Write the notes of this online meeting. Say who said something where that is known and matters, and leave out small talk."


async def read(row):
    """The notes, or None when nothing was said or nobody could read it."""
    asked = row["asked"]
    about = f"The online meeting \"{row['title']}\"." + (f"\nHe wants notes on this above all: {asked['look_for']}" if asked.get("look_for") else "")
    return await summing.read(row["dialogue"], owner.full_name() or owner.called(), about, SCHEMA, TASK, wait=WAIT_S)


def plain(text):
    """A piece of the notes as words alone. It comes from what strangers said and what they call themselves, so no sign in it may make a link or a heading. A bare
    address is a link by itself, also with its signs escaped, so it gets a joiner nobody sees."""
    return BEGINS.sub(r"\1\\\2", LINKS.sub(APART, SIGNS.sub(r"\\\1", " ".join(str(text or "").split()))))


def bullets(lines):
    return "\n".join(f"- {line}" for line in lines if line)


def task(each):
    who, what, by = (plain(each.get(name)) for name in ("who", "what", "by"))
    return (f"**{who}**: {what}" if who else what) + (f" ({by})" if by else "")


def written(row, found, ended):
    """The document."""
    zone = owner.zone()
    began, over = (dt.datetime.fromtimestamp(each, zone) for each in (row["joined"] or row["at"], ended))
    head = f"{began:%A} {began.day} {began:%B %Y, %H:%M} to {over:%H:%M}, {SERVICES[row['service']]}"
    parts_ = [("", "\n\n".join(each for each in (head, ", ".join(map(plain, row["people"]))) if each)), ("Decisions", bullets(map(plain, found["decisions"]))),
              ("Who does what", bullets(task(each) for each in found["todo"] if plain(each.get("what")))), ("Open", bullets(map(plain, found["open"]))),
              ("Notes", "\n\n".join(f"### {plain(each['title'])}\n\n{points}" for each in found["topics"] if (points := bullets(map(plain, each["points"])))))]
    return "\n\n".join(f"## {title}\n\n{words}" if title else words for title, words in parts_ if words)


def keep(row, found, ended):
    """Puts the document among his artifacts, and gives it, or None with that part off."""
    shelf = parts.other("artifacts", "artifacts")
    if shelf is None:
        return None
    return shelf.create("markdown", row["title"], written(row, found, ended), conv=(row["asked"].get("where") or {}).get("conv") or "")


def kept(row):
    """The notes of a meeting that were written before, or None, also when he deleted them since."""
    shelf = parts.other("artifacts", "artifacts") if row["artifact"] else None
    try:
        return shelf.get(row["artifact"]) if shelf else None
    except shelf.ArtifactProblem:
        return None


def shown(artifact):
    return parts.other("artifacts", "artifacts").block(artifact)

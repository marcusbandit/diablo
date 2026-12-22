"""Who is in the group room: Diablo and Milim with all they know and may do, and assistants he adds, which only talk."""

import json
import re
import secrets
from dataclasses import dataclass

from ... import owner, personas, settings
from .words import PROBLEMS

KEY = "group.members"
LEAST, MOST = 2, 6
BRIEF_MOST = 600
NAME = re.compile(r"[^\W\d_][\w-]{0,19}")
EVERYONE = re.compile(r"\s*(?:(?:hey|hi|hello|ok|okay|hej)\W+)?@?(?:everyone|everybody|both of you|all of you|you all|you two|alle|allesammen|begge to)\b", re.I)
GOOD_AT = {
    personas.DIABLO: "serious work: code, his computers, projects, mail, money, school, research and anything that needs care",
    personas.MILIM: "the everyday: reminders, meals, shopping, the lights, errands, how he feels, small talk",
}


class Refused(ValueError):
    """What he asked for cannot be, with the words he is shown."""


@dataclass(frozen=True)
class Member:
    """`own` is one of the hub's own two, which has tools and a memory. One he added has neither."""

    id: str
    name: str
    brief: str = ""
    own: bool = False

    @property
    def good_at(self):
        return GOOD_AT.get(self.id) or self.brief


def persona(which):
    return Member(which, personas.name(which), own=True)


def listed():
    """The assistants in the room, in the order he put them. Until he changes anything it is the hub's own two."""
    try:
        stored = json.loads(settings.get(KEY) or "[]")
        found = [persona(each["id"]) if personas.valid(each["id"]) else Member(str(each["id"]), str(each["name"]), str(each.get("brief") or "")) for each in stored]
    except (ValueError, KeyError, TypeError):
        found = []
    return found if LEAST <= len(found) <= MOST else [persona(each) for each in personas.PERSONAS]


def keep(members):
    if len(members) < LEAST:
        raise Refused(PROBLEMS["few"])
    if len(members) > MOST:
        raise Refused(PROBLEMS["many"])
    settings.set_setting(KEY, json.dumps([{"id": each.id} if each.own else {"id": each.id, "name": each.name, "brief": each.brief} for each in members]))
    return members


def away():
    """Which of the hub's own two he took out of the room."""
    here = {each.id for each in listed()}
    return [persona(each) for each in personas.PERSONAS if each not in here]


def add(name, brief=""):
    """One of the hub's own two comes back by its name; any other name makes a new assistant."""
    name, members = " ".join(str(name or "").split()), listed()
    back = personas.valid(name)
    if name.lower() in {owner.called().lower(), *(each.name.lower() for each in members)}:
        raise Refused(PROBLEMS["taken"])
    if back:
        return keep([*members, persona(back)])
    brief = str(brief or "").strip()
    if not NAME.fullmatch(name) or personas.said(name) or EVERYONE.fullmatch(name):
        raise Refused(PROBLEMS["name"])
    if not brief or len(brief) > BRIEF_MOST:
        raise Refused(PROBLEMS["brief"])
    return keep([*members, Member("a-" + secrets.token_hex(4), name, brief)])


def remove(which):
    members = listed()
    left = [each for each in members if each.id != which]
    if len(left) == len(members):
        raise Refused(PROBLEMS["member"])
    return keep(left)


def pattern(member):
    """The name as it is written, or for the hub's own two as Whisper hears it too."""
    return personas.SAID[member.id].pattern if member.own else rf"\b{re.escape(member.name)}\b"


def opened(text, members):
    """Those whose names open a line, in the order they stand: "Milim and Diablo, ..." is both."""
    return split(text, members)[0]


def said(text, members):
    """A line of his without the names it opens with."""
    found, rest = split(text, members)
    return rest.lstrip(" ,:;.!") if found else str(text or "")


def split(text, members):
    found, rest = [], re.sub(rf"^\s*{personas.CALLS}", "", str(text or ""), flags=re.I)
    while True:
        rest = re.sub(r"^\s*(?:(?:,|&|and\b|og\b)\s*)?@?", "", rest, flags=re.I) if found else re.sub(r"^\s*@?", "", rest)
        for member in members:
            hit = re.match(pattern(member), rest, re.I)
            if hit and member not in found:
                found.append(member)
                rest = rest[hit.end():]
                break
        else:
            return found, rest


def tagged(text, members):
    """Those named with an @ anywhere in it, outside code."""
    text = re.sub(r"```.*?(?:```|$)|`[^`\n]*`", " ", str(text or ""), flags=re.S)
    places = [(hit.start(), member) for member in members if (hit := re.search(rf"(?<![\w@.])@(?:{pattern(member)})", text, re.I))]
    return [member for _, member in sorted(places, key=lambda one: one[0])]


def named(text, members):
    """Whom a line of his is for by its words, or nobody."""
    if EVERYONE.match(str(text or "")):
        return list(members)
    found = opened(text, members)
    return found + [each for each in tagged(text, members) if each not in found]

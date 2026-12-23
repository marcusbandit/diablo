"""What the parts add to a turn's bracket: a line on how things stand, and news he has not heard.

`turn note` is asked in every turn and answers with a Note. `news` is asked only where news fits: he is
part of the turn, nobody else can hear it, and this hub answers for real. Each piece of news is named
in one turn only, so it is told whether that turn answered him. A part that fails leaves nothing.
"""

import logging
from dataclasses import dataclass

from . import duty, parts, upcoming

logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class Asked:
    """The turn a note is for. his: the line is no work of the hub's or of a schedule. guest: guests are
    over and may be the ones talking or listening, so a note says nothing private. aloud: it is answered
    by voice. machine: the hub wrote it. tentative: he may not be done with his line yet, so a hook writes nothing down."""

    conv: str = "main"
    text: str = ""
    persona: str = ""
    machine: bool = False
    his: bool = False
    aloud: bool = False
    guest: bool = False
    tentative: bool = False


@dataclass(frozen=True)
class Note:
    """One line of the bracket. order is its place among the others, and about says what it is on, for the
    packs it calls for (hub/packs.py forced). brought: where its words are from when somebody else wrote them."""

    text: str
    order: int = 100
    about: str = ""
    brought: str = ""


def ahead(asked):
    """What is planned next (hub/upcoming.py)."""
    if not asked.his or asked.guest:
        return None
    text, theirs = upcoming.told()
    return Note(text, 30, brought=upcoming.THEIRS if theirs else "")


def gather(asked):
    """The notes of this turn, in their order."""
    found = []
    for hook in (ahead, *parts.hooks("turn note")):
        try:
            note = hook(asked)
        except Exception:
            logger.exception("a note for the turn failed")
            continue
        if note and note.text:
            found.append(note)
    return sorted(found, key=lambda note: note.order)


class News:
    """What the turn tells him unasked: the lines, and for each a function that takes whether he got it, and where
    its words are from when somebody else wrote them."""

    def __init__(self, found=()):
        self.found = list(found)

    @property
    def text(self):
        return "\n".join(line for line, *_ in self.found)

    @property
    def sources(self):
        """Where the lines hold somebody else's words from, for a turn that has to know (hub/outside.py)."""
        return [each[2] for each in self.found if len(each) > 2]

    def heard(self, said):
        """After the turn: what it named counts as heard when it answered, and comes back next turn when it did not."""
        for _, told, *_ in self.found:
            try:
                told(said)
            except Exception:
                logger.exception("could not record the news the turn named")


def news(conv, machine, guard):
    """Never on a locked screen, where someone else may hear it, never on the standby, and never in a turn
    the hub or a mail started."""
    if machine or guard.restricted or str(conv).startswith("mail-") or duty.is_standby():
        return News()
    found = []
    for hook in parts.hooks("news"):
        try:
            each = hook()
        except Exception:
            logger.exception("the news for the turn failed")
            continue
        if each:
            found.append(each)
    return News(found)

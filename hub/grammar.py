"""The small words of Japanese, は, を, に and the rest: which of them stand in a line, and how well he has each.

The owner asked on 2026-12-14 to have the grammar of the sentences in practice explained until he gets it. That holds
for every session from then on (the setting japanese.grammar). The tutor (hub/tutor.py) is told which small words stand in
the line that was just talked about and where he is with each, and says what it explained and what he showed he
understands:

  new      nobody has explained it to him yet
  told     it was explained, and he has not used or explained it rightly often enough
  known    he has shown it SHOWN times, on more than one day or long after it was last explained: it is left alone

So a word is explained in a clause the first times, gets a few words after that, and falls silent once he has it."""

import time

from . import answers, db, furigana, green, settings
from .lang import ja

NEW, TOLD, KNOWN = "new", "told", "known"
SHOWN = 3
LATER_S = 600
TOLD_SHOWN = 4
POINTS = ("は", "が", "を", "に", "で", "へ", "と", "も", "の", "から", "まで", "や", "か", "ね", "よ")

DOES = {
    "は": "what you are talking about", "が": "who or what does it", "を": "what it is done to", "に": "where, when, or to whom",
    "で": "where it happens or how", "へ": "in the direction of", "と": "and, with, or quoting", "も": "also, as well",
    "の": "of, or belonging to", "から": "from, or because", "まで": "up to, or until", "や": "things like, and so on",
    "か": "makes it a question", "ね": "checking you agree", "よ": "letting you know",
}
LEARNING_SHOWN = 3


def on(get=settings.get):
    return str(get("japanese.grammar") or "on").strip().lower() not in ("off", "0", "false", "no")


def points(*texts):
    """The small words in the Japanese of these lines, each once, in the order they come."""
    out = []
    for text in texts:
        for run in answers.SCRIPT_RUN.findall(str(text or "")):
            out += [word for word in furigana.particles(run) if word in POINTS and word not in out]
    return out


def standing(point, rows=None):
    """NEW, TOLD or KNOWN for a small word."""
    rows = [row for row in (db.japanese_grammar(ja.PROFILE.code) if rows is None else rows) if row["point"] == point]
    told = [row["at"] for row in rows if row["how"] == "told"]
    shown = [row["at"] for row in rows if row["how"] == "shown"]
    if len(shown) >= SHOWN and (len({green.day(at) for at in shown}) > 1 or shown[-1] - max(told, default=0) >= LATER_S):
        return KNOWN
    return TOLD if told or shown else NEW


def note(told=(), shown=(), now=None):
    """Keeps what the tutor explained and what he showed he understands. Others than POINTS are no small words."""
    now = time.time() if now is None else now
    for how, found in (("told", told), ("shown", shown)):
        for point in dict.fromkeys(answers.kana_only(one) for one in found or ()):
            if point in POINTS:
                db.japanese_grammar_add(point, how, now, ja.PROFILE.code)


def brief(*texts):
    """What the tutor is told about the small words in these lines, or ""."""
    if not on():
        return ""
    rows, found = db.japanese_grammar(ja.PROFILE.code), {}
    for point in points(*texts):
        found.setdefault(standing(point, rows), []).append(point)
    said = []
    if found.get(NEW):
        said.append(f"New to him, so explain {found[NEW][0]} now, in one short clause that says what it does in that line"
                    + (f", and leave {', '.join(found[NEW][1:TOLD_SHOWN])} for another time" if found[NEW][1:] else "") + ".")
    if found.get(TOLD):
        said.append(f"Explained before, so a few words at most, or let him say what it does: {', '.join(found[TOLD])}.")
    if found.get(KNOWN):
        said.append(f"He has these, say nothing about them: {', '.join(found[KNOWN])}.")
    return " ".join(said)


def learning(line):
    """The small words in a line that he does not have yet, with what they do, for a screen: [{word, does}]."""
    if not on():
        return []
    rows = db.japanese_grammar(ja.PROFILE.code)
    return [{"word": point, "does": DOES[point]} for point in points(line) if standing(point, rows) != KNOWN][:LEARNING_SHOWN]

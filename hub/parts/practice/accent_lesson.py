"""What practice teaches about how he said a word: which one thing, when, in which words, and the drawing beside it.

Everything here is worked out from what was measured (accent/judge.py); no model writes any of it. One thing at a time, the one
that changes the word most, at a gap between questions, and only when it was off before or is beyond doubt: never more than
once in GAP_QUESTIONS questions and GAP_S seconds. He hears what was off, how to put it right, and the line said
right, and may try it. The try is looked at like any other clip, and what came of it is said at the next gap.

Where the voice falls is in his voice and not in his mouth, so no line tells him to press or to move his tongue for it.
Sounds that come out wrong, such as an r or an f, are not measured, so nothing is said about them."""

from statistics import median

from ... import answers
from .practice_lines import vary
from .practice_tones import FIX, LINES, OFF

GAP_S = 90.0
GAP_QUESTIONS = 4
FRESH_S = 240.0
CLEAR = 0.97
SOURCE_EVERY = 3
PRAISE_EVERY = 8
STEP = 5.0
ROOM = (-0.7, 1.7)
PITCH = ("no fall", "fall", "early", "late")
WEIGHT = {"no fall": 4, "fall": 4, "early": 3, "late": 3, "stress": 3.5, "short": 2.5, "long": 2}
BROUGHT_BACK = 3


def kana(phrase):
    return [mora for mora, _ in phrase["moras"]]


def accent_of(phrase):
    """The mora the voice falls after, 0 when it never does."""
    steps = [high for _, high in phrase["moras"]]
    if phrase.get("drop"):
        return len(steps)
    return next((at for at in range(1, len(steps)) if steps[at - 1] and not steps[at]), 0)


def problem(found, own="", contour=()):
    """The one thing to say, or None. own is the word a line of his own was about: what is off elsewhere in such a line
    is let be, since speech to text may have written another word there."""
    ready = [one for one in found.get("problems") or () if one.get("kind") in WEIGHT]
    if own:
        ready = [one for one in ready if own in "".join(kana(contour[one["phrase"]]))]
    return max(ready, key=lambda one: WEIGHT[one["kind"]] * one.get("sure", 0), default=None)


def drawing(contour, found, wrong=None):
    """What a screen draws: every phrase with its steps, his voice on the same scale, and the mora that is off. 0 is the low
    line and 1 the high one, a step of STEP semitones, and only his middle is moved to fit, never his range."""
    phrases = []
    for number, (phrase, heard) in enumerate(zip(contour, found.get("phrases") or ())):
        his = heard.get("his") or []
        off = [height - STEP * high for points, (_, high) in zip(his, phrase["moras"]) for _, height in points]
        middle = median(off) if off else 0.0
        steps = [[[place, round(min(max((height - middle) / STEP, ROOM[0]), ROOM[1]), 2)] for place, height in points] for points in his]
        phrases.append({"moras": phrase["moras"], "drop": phrase["drop"], "his": steps, "held": heard.get("held") or [],
                        "off": _off(wrong, phrase, number)})
    return {"phrases": phrases, "kind": wrong["kind"] if wrong else ""}


def _off(wrong, phrase, number):
    """The morae of a phrase that are marked: where the voice went another way than it should, or the one held wrong."""
    if not wrong or wrong["phrase"] != number:
        return []
    count, accent = len(phrase["moras"]), accent_of(phrase)
    fell = wrong.get("said") or 0
    if wrong["kind"] == "no fall":
        return list(range(accent, count))[:2]
    if wrong["kind"] == "fall":
        return list(range(fell, count))[:2]
    if wrong["kind"] == "early":
        return list(range(fell, min(accent, count)))
    if wrong["kind"] == "late":
        return list(range(accent, min(fell, count)))
    return [wrong["mora"]]


def words(wrong, contour):
    """What the lines about a problem are filled in with."""
    phrase = contour[wrong["phrase"]]
    morae, accent, at = kana(phrase), accent_of(phrase), wrong["mora"]
    out = {"line": "".join(morae), "mora": morae[at], "next": "", "was": ""}
    if wrong["kind"] in PITCH:
        fell = wrong.get("said") or 0
        out.update(mora=morae[accent - 1] if accent else "", next=morae[accent] if accent < len(morae) else "", was=morae[fell - 1] if fell else "")
    elif wrong["kind"] == "short" and wrong.get("of") == "long" and at:
        out["mora"] = morae[at - 1] + morae[at]
    return out


def says(wrong, contour, recent, rng, source=False):
    """[what was off and how to put it right] in words to say."""
    kind = f"short {wrong.get('of') or 'long'}" if wrong["kind"] == "short" else wrong["kind"]
    filled = words(wrong, contour)
    told = f"{vary(OFF[kind], recent, rng, **filled)} {vary(FIX[kind], recent, rng, **filled)}"
    return [f"{told} {vary(LINES['source'], recent, rng)}" if source and wrong["kind"] in PITCH else told]


def line(name, recent, rng, **filled):
    return vary(LINES[name], recent, rng, **filled)


def due(state, wrong, before, now, whole=False):
    """Whether this is worth a break in the questions: the same thing was off before or it is beyond doubt, and the last
    break is long enough ago. before is how the word stood (accent.standing()). Nothing in a whole sentence is beyond doubt."""
    last = state.get("toned") or {"at": state["started"] - GAP_S, "count": state["count"] - GAP_QUESTIONS}
    if now - last["at"] < GAP_S or state["count"] - last["count"] < GAP_QUESTIONS:
        return False
    return not whole and wrong.get("sure", 0) >= CLEAR or bool(before) and before["off"] > 0 and before["problem"] == wrong["kind"]


def compared(before, found):
    """What a second try came to beside the first: better, closer, same, or "" when it could not be told."""
    if found["verdict"] == "right":
        return "better"
    again = next((one for one in found.get("problems") or () if one["kind"] == before["kind"]), None)
    if again is None:
        moved = [one for one in found.get("problems") or () if one["kind"] in PITCH]
        return "closer" if before["kind"] in PITCH and moved and _far(moved[0]) < _far(before) else ""
    return "closer" if _far(again) < 0.6 * _far(before) else "same"


def _far(wrong):
    """How far off a problem is: in morae for a fall, in share of the time for a length."""
    if wrong["kind"] in ("early", "late"):
        return abs(wrong["said"] - wrong["accent"])
    if wrong["kind"] in ("short", "long"):
        return abs(1 - wrong.get("share", 0))
    return 9


def item(tone, rng, identity):
    """The question that invites him to say it again. It is one he repeats, and no word of his cards hangs on it."""
    return {"id": identity, "kind": answers.SAY_AFTER, "line": tone["line"], "reading": tone["reading"], "meaning": tone["meaning"], "level": 0,
            "words": [], "answer": "", "accept": [tone["line"], tone["reading"]], "target": "", "new": False, "colour": tone["colour"], "if_known": False,
            "tries": 0, "fails": 0, "rounds": 0, "hinted": False, "guessing": False, "unclear": False, "shown": 0, "tone": tone}


def shown(tone):
    """A tone as a screen gets it."""
    if not tone:
        return None
    return {**{key: tone.get(key) for key in ("line", "reading", "meaning", "colour", "word", "kind", "phrases", "model", "result", "before")},
            "take": tone.get("take") or ""}

"""How long each mora is held, beside what it should be.

A long vowel, っ and ん are a beat of their own, so a syllable with one takes about twice the time of one without. What
is timed is the part that carries the beat: the vowel with what holds it, or for っ the silence with the consonant after
it. It is only ever held against the other morae of the same line, never against a clock, so a line said slowly is not
wrong for that. The last mora of a line is drawn out more than any other, by everyone and by as much as they please, so it only
counts beside another one. beats.json holds that share in native speech with the beat and without it (evals/accent), and beats()
weighs the two. A line with no other mora to go by gets nothing said about it."""

import json
from pathlib import Path

import numpy as np

from . import sounds

FILE = Path(__file__).with_name("beats.json")
LONG, NASAL, STOP = "long", "nasal", "stop"
FEW = 2
FINAL = 1.42
OPENING_S = 0.08
GLIDES = ("r", "y", "w")


def _length(spans):
    return spans[-1][2] - spans[0][1]


def held(said):
    """How long every mora was held, in seconds. The silence before a line runs into the closure of a consonant that opens
    it, so no more than OPENING_S of that one counts."""
    out = [_length(spans) for _, spans in said]
    if said and len(said[0][1]) > 1:
        out[0] -= max(0.0, _length(said[0][1][:-1]) - OPENING_S)
    return out


def _vowel(spans):
    return spans[-1][2] - spans[-1][1]


def parts(said):
    """Everything in a line that can be timed: {mora, kind, beat, time, pace, last, few, alone}. mora is the one that holds, or the
    plain one; beat says whether a beat is written there, pace how long the other morae are, paces the shortest and the longest of them, and few that there is only one
    of those; alone says the same where a last mora was cut down to the only other one. said is [(mora, [(phoneme, start, end), ...]), ...]."""
    morae = [mora for mora, _ in said]
    holding = sounds.holds(morae)
    lengths = held(said)
    out = []

    def add(mora, kind, beat, time, within):
        rest = [length for at, length in enumerate(lengths[:-1]) if at not in within]
        if rest and len(said) - 1 not in within:
            rest.append(min(lengths[-1] / FINAL, max(rest)))
        if rest and time > 0:
            out.append({"mora": mora, "kind": kind, "beat": beat, "time": time, "pace": float(np.median(rest)), "paces": (min(rest), max(rest)), "last": max(within) == len(said) - 1,
                        "few": len(rest) < FEW, "alone": len(set(rest)) < 2})

    for at, mora in enumerate(morae):
        ahead = at + 1 < len(morae)
        if mora == "っ":
            if ahead and len(said[at + 1][1]) > 1:
                add(at, STOP, True, lengths[at] + said[at + 1][1][0][2] - said[at + 1][1][0][1], {at, at + 1})
        elif holding[at] and at and not (at > 1 and holding[at - 1]) and not (ahead and holding[at + 1]):
            add(at, NASAL if mora == "ん" else LONG, True, _vowel(said[at - 1][1]) + lengths[at], {at - 1, at})
        elif not holding[at] and not (ahead and holding[at + 1]):
            spans = said[at][1]
            if spans[-1][0] in sounds.VOWELS:
                add(at, LONG, False, _vowel(spans), {at})
            if at and not holding[at - 1] and len(spans) > 1 and spans[0][0] in sounds.VOICELESS and spans[0][0] not in ("h", "hy", "f"):
                add(at, STOP, False, spans[0][2] - spans[0][1], {at})
    return out


def load(path=FILE):
    return json.loads(Path(path).read_text())["fits"]


def fit_of(kind, beat, few):
    return f"{kind} {'with' if beat else 'without'}{' few' if few else ''}"


def _away(fit, part):
    """How many spreads the time lies above what is usual with this fit."""
    return (np.log(part["time"] / part["pace"]) - fit["base"] - fit["last"] * part["last"]) / fit["spread"]


def chance(plain, held, part):
    """How likely it is that a beat was held there. More than is usual with one does not speak against it, nor does less
    than is usual without."""
    above, below = _away(held, part), _away(plain, part)
    gap = 0.5 * min(above, 0.0) ** 2 + np.log(held["spread"]) - 0.5 * max(below, 0.0) ** 2 - np.log(plain["spread"])
    return float(1 / (1 + np.exp(np.clip(gap, -50, 50))))


def held_for(plain, held, part):
    """chance(), but no surer than even when one of the other morae alone tells it otherwise: a mora that was drawn out
    makes the ones beside it look short."""
    sure, (low, high) = chance(plain, held, part), part["paces"]
    other = chance(plain, held, {**part, "pace": low if sure < 0.5 else high})
    return sure if (other < 0.5) == (sure < 0.5) else 0.5


def beats(said, fits):
    """parts() with sure, the chance that a beat was held there, and share, the time beside what is usual for what is
    written."""
    out = []
    for part in parts(said):
        plain = fits.get(fit_of(LONG if part["kind"] == NASAL else part["kind"], False, part["few"]))
        held = fits.get(fit_of(part["kind"], True, part["few"]))
        if plain and held:
            own = held if part["beat"] else plain
            out.append({**part, "sure": held_for(plain, held, part), "share": float(np.exp(_away(own, part) * own["spread"]))})
    return out

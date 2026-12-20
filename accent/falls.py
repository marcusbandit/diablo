"""After which mora the pitch falls, with how sure that is.

In Tokyo Japanese the one thing that tells accents apart is where the voice drops. For every mora of a phrase falls()
gives the chance that the drop comes after it, and the chance that there is none. Each possible place is scored from the
heights around it by a small network (falls.json), and the scores are weighed against each other. evals/accent trained it
on native recordings and on the same ones with the pitch changed, and says how often it is right."""

import json
from pathlib import Path

import numpy as np

FILE = Path(__file__).with_name("falls.json")
SCALE = 4.0
MIDDLE = 165.0
AROUND = range(-2, 4)
PLACE, NONE = 15 + 4 * len(AROUND), 12


def filled(heights):
    """heights, (middle, start, end) of each mora in semitones, with the morae that have no voice drawn in between
    their neighbours, and which ones those were. None when fewer than two can be read."""
    heights = np.asarray(heights, float)
    known = np.isfinite(heights).all(axis=1)
    if known.sum() < 2:
        return None, ~known
    at = np.arange(len(heights))
    return np.stack([np.interp(at, at[known], heights[known, one]) for one in range(3)], 1), ~known


def marks(heights, voice=MIDDLE):
    """(what speaks for a fall after each mora but the last, what speaks for none)."""
    whole, silent = filled(heights)
    middle, start, end = whole.T
    count = len(middle)
    steps = middle[:-1] - middle[1:]
    tone = SCALE * float(np.clip(np.log2(max(voice, 1.0) / MIDDLE), -1.5, 1.5))
    rows = []
    for at in range(count - 1):
        after = at + 1
        around = []
        for away in AROUND:
            there = min(max(at + away, 0), count - 1)
            around += [*(whole[there] - middle[at]), 0.0 if 0 <= at + away < count else SCALE]
        rows.append([*around,
            steps[at], middle[at] - end[after], end[at] - end[after],
            steps[after] if after < count - 1 else 0.0, steps[at - 1] if at else 0.0,
            middle[:after].max() - middle[at], middle[:after].mean() - middle[after:].mean(),
            middle[at] - middle[after:].min(), start[at] - end[at], start[after] - end[after],
            float(at == 0), float(after == count - 1), float(silent[at]), float(silent[after]), tone])
    drops = sorted(steps)
    line = np.polyfit(np.arange(count), middle, 1)[0]
    none = [drops[-1], drops[-2] if count > 2 else 0.0, middle.max() - middle[-1], middle.max() - end[-1], middle[0] - middle[-1], line,
            middle.max() - middle.min(), float(count == 2), float(silent.sum()), float(np.max(start - end)), middle[-1] - end[-1], tone]
    return np.array(rows), np.array(none)


def _net(weights, rows):
    return np.tanh(np.clip(rows / SCALE, -3, 3) @ weights["in"] + weights["bias"]) @ weights["out"] + weights["base"]


def load(path=FILE):
    found = json.loads(Path(path).read_text())
    return {name: {key: np.array(value) for key, value in net.items()} for name, net in found["nets"].items()}


def falls(heights, weights, voice=MIDDLE):
    """[chance of no fall, after the first mora, after the second, ...], or None when too little can be read."""
    if len(heights) < 2 or filled(heights)[0] is None:
        return None
    place, none = marks(heights, voice)
    scores = np.concatenate([_net(weights["none"], none[None]), _net(weights["place"], place)])
    chance = np.exp(scores - scores.max())
    return chance / chance.sum()

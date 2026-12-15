"""Learns accent/falls.json and accent/beats.json.

The place of the fall is learned from the native words, the same words with another pitch laid over them, and the
sentences. A dictionary is not what a speaker did: a label that a model trained on the other words finds
absurd is left out, and so is one of a sentence, whose accents are Open JTalk's guess. Natives let the voice fall late,
often within the mora after the accent, and a learner copies the steps on the card, so those are learned as well.
Nothing of the held-out fifth of the words is used, for the pitch or for the lengths."""

import inspect
import json
import pickle
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from accent import align, beats, falls, judge, sounds, track, voice
from accent import alter as altering

from . import alter, data

HIDDEN = 28
TOLD, VOICED = 0.1, 0.6
ALTERED = 4400
ENOUGH = 60
DRAWN, WHISPERED, LATE = 3000, 0.35, 0.6


@dataclass
class Voice:
    """What fit() asks of a recording that was only drawn."""

    middle: float


def _word(job):
    path, word, morae, accents = job
    found = data.read(data.load(path), data.one_phrase(morae, accents[0]), path=path, word=word, accents=accents)
    return found and {**found, "who": "low" if found["track"].middle < data.LOW_VOICE else "high"}


def _sentence(job):
    path, text, contour = job
    return data.read(data.load(path), contour, word=text, who="sentence")


def _altered(job):
    one, donor, accent, seed = job
    rng = np.random.default_rng(seed)
    pitch, depth = alter.contour(donor["said"], donor["track"]), rng.uniform(0.55, 1.15)
    audio = alter.alter(data.load(one["path"]), alter.edges(one["said"]), lambda place: pitch(place) * depth,
                        one["track"].middle * 2 ** (rng.uniform(-5, 5) / 12), size=rng.uniform(0.88, 1.14))
    return data.read(audio, one["contour"], path=one["path"], word=one["word"], accents=[accent], real=one["accents"], who=f"altered {one['who']}")


def _all(work, jobs):
    with ProcessPoolExecutor(5) as pool:
        return [one for one in pool.map(work, jobs, chunksize=20) if one]


def _measured():
    """A name for how recordings are measured now: the code that does it and the phoneme model."""
    files = [Path(one.__file__) for one in (align, sounds, track, altering, alter)] + [data.MODELS / "phonemes.onnx"]
    parts = [file.read_bytes() for file in files] + [inspect.getsource(one).encode() for one in (judge.heights, judge._rhyme, data.read, data.one_phrase)]
    return f"{zlib.crc32(b''.join(parts)):08x}"


def kept(name, make):
    """What make() gives, from the cache when it was made before with the same measuring."""
    file = data.CACHE / f"{name}-{_measured()}.pickle"
    if not file.exists():
        file.write_bytes(pickle.dumps(make()))
    return pickle.loads(file.read_bytes())


def phrases(found):
    """(heights, the accents that are right, the recording) of every phrase that can be read."""
    out = []
    for one in found:
        if one["misfit"] > data.FITS:
            continue
        at = 0
        for phrase in one["contour"]:
            count = len(phrase["moras"])
            high = one["high"][at:at + count]
            at += count
            if count > 1 and falls.filled(high)[0] is not None and np.isfinite(high[:, 0]).mean() >= VOICED:
                out.append((high, {data.flat(accent, count) for accent in one.get("accents") or [judge.accent_of(phrase)]}, one))
    return out


def _moved(high, rng):
    """The same phrase with another range and slope and a little shake, as another speaker would give."""
    count = len(high)
    return high * rng.uniform(0.45, 1.25) + (rng.uniform(-0.35, 0.15) * np.arange(count))[:, None] + rng.normal(0, 0.35, (count, 1)) + rng.normal(0, 0.15, high.shape)


def fit(examples, spread, steps):
    """The two small networks, learned from phrases with one right accent. spread holds their weights down."""
    from scipy.optimize import minimize

    rng = np.random.default_rng(0)
    places, nones, owner, label, sort = [], [], [], [], []
    for high, right, one in examples:
        if len(right) != 1:
            continue
        accent = next(iter(right))
        for shape in (high, _moved(high, rng)):
            place, none = falls.marks(shape, one["track"].middle)
            owner += [len(nones)] * len(place)
            places.append(place)
            nones.append(none)
            label.append(accent)
            sort.append((min(len(high), 6), min(accent, 3)))
    often = Counter(sort)
    weight = np.array([often[one] ** -0.5 for one in sort])
    weight /= weight.mean()
    owner, label, count = np.array(owner), np.array(label), len(nones)
    place, none = (np.clip(np.concatenate(rows) / falls.SCALE, -3, 3) for rows in (places, [row[None] for row in nones]))
    first = np.r_[0, np.flatnonzero(np.diff(owner)) + 1]
    goal, fell = first + label - 1, label > 0
    sizes = [(name, width) for name, width in (("place", falls.PLACE), ("none", falls.NONE))]

    def nets(flat):
        out, at = {}, 0
        for name, width in sizes:
            held = np.split(flat[at:at + (width + 2) * HIDDEN + 1], [width * HIDDEN, (width + 1) * HIDDEN, (width + 2) * HIDDEN])
            out[name] = {"in": held[0].reshape(width, HIDDEN), "bias": held[1], "out": held[2], "base": held[3][0]}
            at += (width + 2) * HIDDEN + 1
        return out

    def loss(flat):
        net, layer, score = nets(flat), {}, {}
        for name, rows in (("place", place), ("none", none)):
            layer[name] = np.tanh(rows @ net[name]["in"] + net[name]["bias"])
            score[name] = layer[name] @ net[name]["out"] + net[name]["base"]
        top = np.maximum(np.maximum.reduceat(score["place"], first), score["none"])
        falling, staying = np.exp(score["place"] - top[owner]), np.exp(score["none"] - top)
        whole = staying + np.add.reduceat(falling, first)
        falling, staying = falling / whole[owner], staying / whole
        good = np.where(fell, falling[np.maximum(goal, 0)], staying)
        pull = {"place": falling * weight[owner], "none": staying * weight - np.where(fell, 0, weight)}
        np.subtract.at(pull["place"], goal[fell], weight[fell])
        slope = []
        for name, rows in (("place", place), ("none", none)):
            by = pull[name] / count
            back = (by[:, None] * net[name]["out"]) * (1 - layer[name] ** 2)
            slope += [(rows.T @ back).ravel(), back.sum(0), layer[name].T @ by, [by.sum()]]
        return spread * (flat @ flat) - (weight * np.log(good + 1e-12)).mean(), np.concatenate(slope) + 2 * spread * flat

    start = rng.normal(0, 0.3, sum((width + 2) * HIDDEN + 1 for _, width in sizes))
    return nets(minimize(loss, start, jac=True, method="L-BFGS-B", options={"maxiter": steps}).x)


def told(one, nets):
    """The chance a model gives to what the label of a phrase says."""
    high, right, of = one
    chance = falls.falls(high, nets, of["track"].middle)
    return float(sum(chance[accent] for accent in right))


def agreed(examples, least):
    """The phrases whose label a model that learned from the other half of these words finds likely enough."""
    halves = [[one for one in examples if zlib.crc32(one[2]["word"].encode()) % 2 == half] for half in (0, 1)]
    others = [fit(halves[1 - half], 1e-3, 350) for half in (0, 1)]
    return [one for half in (0, 1) for one in halves[half] if told(one, others[half]) > least]


def lengths(found):
    """How long a mora is with a beat and without, from lines that are said as they are written."""
    timed = defaultdict(list)
    for one in found:
        if one["misfit"] <= data.FITS:
            for part in beats.parts(one["said"]):
                timed[beats.fit_of(part["kind"], part["beat"], part["few"])].append(part)
    fits = {}
    for name, parts in sorted(timed.items()):
        if len(parts) < ENOUGH:
            continue
        rows = np.array([[1, part["last"]] for part in parts], float)
        time = np.log([part["time"] / part["pace"] for part in parts])
        near = np.ones(len(time), bool)
        for _ in range(4):
            line = np.linalg.lstsq(rows[near], time[near], rcond=None)[0]
            left = time - rows @ line
            spread = 1.4826 * np.median(np.abs(left[near] - np.median(left[near])))
            near = np.abs(left) < 3.5 * spread
        fits[name] = dict(zip(("base", "last"), (round(float(one), 4) for one in line)), spread=round(float(max(spread, left[near].std())), 4))
    return fits


def recordings():
    """{name: what was measured in every recording}, made once and kept in the cache."""
    words = kept("words", lambda: _all(_word, data.words()))
    return {"words": words, **{part: kept(part, lambda: _all(_sentence, data.sentences(part))) for part in ("train", "dev", "test")}}


def steps(count, accent, rng, late=LATE):
    """(places, heights) of the steps on the card, as steep and as late as a learner may say them."""
    places, heights = voice.tune(data.one_phrase(["か"] * count, accent))
    return places + np.tile([rng.uniform(-0.25, 0.1), rng.uniform(-0.15, 0.15)], count) + rng.uniform(-0.1, late), heights


def drawn(many, seed=3):
    """Phrases said as the card draws them: (heights, the accent, the voice). The steps are wide or narrow, steep or
    gentle, on time or up to LATE morae late, the voice sinks more or less along the way, and a mora may be whispered:
    without its pitch a fall there cannot be told."""
    rng, out = np.random.default_rng(seed), []
    for _ in range(many):
        count = int(rng.integers(2, 8))
        accent = int(rng.integers(0, count))
        places, heights = steps(count, accent, rng)
        wide, sinks = rng.uniform(0.5, 1.7), rng.uniform(-0.3, 0.25)

        def height(start, end):
            at = np.linspace(start, end, 9)
            return float(np.median(np.interp(at, places, heights) * wide + sinks * at))

        vowels = [(at + onset, at + 1, (1 - onset) / 3) for at, onset in enumerate(rng.uniform(0.2, 0.45, count))]
        high = np.array([[height(start, end), height(start, start + third), height(end - third, end)] for start, end, third in vowels])
        high -= np.median(high[:, 0])
        if count > 2 and rng.random() < WHISPERED:
            high[count - 1 if rng.random() < 0.5 else rng.integers(count)] = np.nan
        out.append((high, {accent}, {"track": Voice(float(np.exp(rng.uniform(np.log(85), np.log(260)))))}))
    return out


def altered(examples, nets):
    """The native words once more, each with the pitch of another word laid over it whose accent is certain."""
    rng = np.random.default_rng(5)
    donors = defaultdict(list)
    for one in examples:
        if len(one[1]) == 1 and told(one, nets) > 0.8:
            donors[one[2]["who"], len(one[0]), next(iter(one[1]))].append(one[2])
    jobs = []
    for at in rng.permutation(len(examples))[:ALTERED]:
        high, right, one = examples[at]
        ready = [key for key, held in donors.items() if key[:2] == (one["who"], len(high)) and len(held) >= 4]
        if ready and len(high) <= 6 and len(right) == 1:
            key = ready[rng.integers(len(ready))]
            jobs.append((one, donors[key][rng.integers(len(donors[key]))], key[2], int(rng.integers(1e9))))
    return _all(_altered, jobs)


def learnt_from():
    return {name: [one for one in held if name in ("train", "dev") or not data.held_out(one["word"])] for name, held in recordings().items() if name != "test"}


def write_lengths(learn):
    beats.FILE.write_text(json.dumps({"fits": lengths(learn["words"] + learn["train"] + learn["dev"])}, indent=1) + "\n")


def main():
    learn = learnt_from()
    native = agreed(phrases(learn["words"]), TOLD)
    first = fit(native, 6e-4, 350)
    native += phrases(kept("altered", lambda: altered(native, first)))
    second = fit(native, 2e-3, 400)
    said = [one for one in phrases(learn["train"] + learn["dev"]) if told(one, second) > TOLD / 2]
    nets = fit(native + said + drawn(DRAWN), 2e-4, 1200)
    falls.FILE.write_text(json.dumps({"nets": {name: {key: np.round(value, 4).tolist() for key, value in net.items()} for name, net in nets.items()}}, separators=(",", ":")) + "\n")
    write_lengths(learn)
    print(f"learned from {len(native)} words and {len(said)} phrases of sentences and {DRAWN} drawn phrases")

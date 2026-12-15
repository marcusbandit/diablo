import sys
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from accent import accents, beats, falls, judge, sounds, voice
from hub import pitch, practice_words

from . import alter, data, train

MOST = 400
NOISES = (20, 10, 5, 0)
ASKED = {"fall moved": ("no fall", "fall", "early", "late"), "beat cut": ("short",), "mora held": ("long", "stress"), "stressed": ("stress", "long")}
IN_ROOM = ", in a quiet room"
ROOMS = {IN_ROOM: (), ", with more of it": (1.5,), ", in a louder one": (alter.ROOM_S, 17)}


def _tools():
    aligner, tracker = data.ears()
    return judge.Tools(aligner, tracker, falls.load(), beats.load())


def _judged(audio, contour, right=None):
    return judge.judge(audio, contour, _tools(), [right] if right is not None else None)


def _result(case, found, asked=None):
    """What came of one recording. asked is (kind, phrase, mora) of the mistake that was put in."""
    kinds = [(one["kind"], one["phrase"], one["mora"]) for one in found["problems"]]
    if asked:
        meant = ASKED[case.removesuffix(IN_ROOM)]
        mine = [one for one in kinds if one[0] in meant]
        return {"case": case, "verdict": found["verdict"], "caught": bool(mine), "placed": any(one[1:] == asked for one in mine),
                "other": sorted({one[0] for one in kinds if one[0] not in meant})}
    return {"case": case, "verdict": found["verdict"], "why": found["why"], "kinds": sorted({one[0] for one in kinds})}


def _both(case, audio, contour, right, asked, seed):
    """A mistake as the file has it, and again in a quiet room."""
    return [_result(case + within, _judged(sound, contour, right), asked) for within, sound in (("", audio), (IN_ROOM, alter.room(audio, seed)))]


def _word(one):
    """Every test made from one native word that training never saw."""
    seed = zlib.crc32(one["path"].encode())
    rng = np.random.default_rng(seed)
    audio, contour, said = data.load(one["path"]), one["contour"], one["said"]
    morae, right, out = [mora for mora, _ in said], one["accents"], []
    count, at, middle = len(morae), alter.edges(said), one["track"].middle
    out.append(_result(f"native, {one['who']} voice", _judged(audio, contour, right)))
    if one["misfit"] > data.FITS:
        return out
    for within, room in ROOMS.items():
        out.append(_result("native" + within, _judged(alter.room(audio, seed, *room), contour, right)))
    for above in NOISES:
        out.append(_result(f"noise {above} dB", _judged(alter.noisy(audio, above, rng), contour, right)))
    level = np.sqrt(np.mean(audio ** 2))
    out.append(_result("only noise", _judged(rng.normal(0, level, len(audio)).astype(np.float32), contour, right)))
    out.append(_result("silence", _judged(np.zeros(len(audio), np.float32), contour, right)))
    out.append(_result("cut off", _judged(audio[: int((at[0] + (at[-1] - at[0]) * 0.4) * alter.RATE)], contour, right)))
    if not np.isfinite(one["high"][:, 0]).mean() >= judge.READ:
        return out
    tune = alter.contour(said, one["track"])
    again = alter.alter(audio, at, tune, middle)
    out.append(_result("said again by WORLD", _judged(again, contour, right)))
    holding = sounds.holds(morae)
    cut = [spot for spot in range(1, count) if holding[spot]]
    if cut:
        spot, stretch = int(rng.choice(cut)), np.ones(count)
        stretch[spot] = 0.12
        stretch[spot - 1] = 0.9
        out += _both("beat cut", alter.alter(audio, at, tune, middle, stretch=stretch), contour, right, (0, spot), seed)
    plain = [spot for spot in range(count - 1) if not holding[spot] and not holding[spot + 1] and said[spot][1][-1][0] in sounds.VOWELS]
    if plain:
        spot, stretch = int(rng.choice(plain)), np.ones(count)
        stretch[spot] = rng.uniform(2.2, 2.8)
        out += _both("mora held", alter.alter(audio, at, tune, middle, stretch=stretch), contour, right, (0, spot), seed)
        stretch[spot], gain = rng.uniform(1.7, 2.1), np.zeros(count)
        gain[spot] = rng.uniform(7, 10)
        up = rng.uniform(2, 4)
        louder = alter.alter(audio, at, lambda place: tune(place) + up * np.exp(-((place - spot - 0.5) / 0.6) ** 2), middle, stretch=stretch, gain=gain)
        out += _both("stressed", louder, contour, right, (0, spot), seed)
    return out


def _moved(one):
    """A native word with the pitch of another accent: judged for what it should have been, and for what it now is."""
    made = train._altered(one["job"])
    if not made:
        return []
    job, donor, accent, seed = one["job"]
    count, real = len(job["said"]), {data.flat(accent, len(job["said"])) for accent in job["accents"]}
    rng = np.random.default_rng(seed)
    tune, depth = alter.contour(donor["said"], donor["track"]), rng.uniform(0.55, 1.15)
    audio = alter.alter(data.load(job["path"]), alter.edges(job["said"]), lambda place: tune(place) * depth, job["track"].middle)
    morae = [mora for mora, _ in job["said"]]
    out = []
    for within, sound in (("", audio), (IN_ROOM, alter.room(audio, seed))):
        out.append(_result("another accent, and right" + within, _judged(sound, data.one_phrase(morae, accent), [accent])))
        if accent not in real and data.flat(accent, count) not in real:
            out.append(_fell("fall moved" + within, _judged(sound, job["contour"], job["accents"]), data.flat(accent, count)))
    return out


def _fell(case, found, accent):
    """What came of a fall that was put in the wrong place, after the mora accent."""
    said = found["phrases"][0]["said"] if found["phrases"] else None
    return {"case": case, "verdict": found["verdict"], "caught": any(one["kind"] in ASKED["fall moved"] for one in found["problems"]), "placed": said == accent,
            "other": sorted({one["kind"] for one in found["problems"] if one["kind"] not in ASKED["fall moved"]})}


def _drawn(one):
    """A native word with the steps of the card for its pitch, as a learner copies them: those of its own accent and of a wrong one."""
    seed = zlib.crc32(one["path"].encode())
    rng, count, morae = np.random.default_rng(seed), len(one["said"]), [mora for mora, _ in one["said"]]
    real = {data.flat(accent, count) for accent in one["accents"]}
    if one["misfit"] > data.FITS or count < 2 or not np.isfinite(one["high"][:, 0]).mean() >= judge.READ:
        return []

    def said(accent):
        places, heights = voice.tune(data.one_phrase(morae, accent))
        wide, middle = rng.uniform(0.6, 1.5), one["track"].middle * 2 ** (rng.uniform(-5, 5) / 12)
        return alter.room(alter.alter(data.load(one["path"]), alter.edges(one["said"]), lambda place: np.interp(place, places, heights) * wide, middle), seed)

    out = [_result("the steps of the card" + IN_ROOM, _judged(said(one["accents"][0]), one["contour"], one["accents"]))]
    other = [accent for accent in range(count) if accent not in real]
    if other:
        accent = int(rng.choice(other))
        out.append(_fell("the steps of another accent" + IN_ROOM, _judged(said(accent), one["contour"], one["accents"]), accent))
    return out


def _other(pair):
    """A native word held against the line of another one."""
    one, other = pair
    audio, seed = data.load(one["path"]), zlib.crc32(one["path"].encode())
    sounds_as = {"": audio, **{within: alter.room(audio, seed, *room) for within, room in ROOMS.items()}}
    return [_result("another word" + within, _judged(sound, other["contour"], other["accents"])) for within, sound in sounds_as.items()]


def _sentence(one):
    path, _, contour = one
    return [_result("sentence", judge.judge(data.load(path), contour, _tools()))]


def _all(work, jobs):
    with ProcessPoolExecutor(5) as pool:
        return [one for some in pool.map(work, jobs, chunksize=5) for one in some]


def score():
    rng = np.random.default_rng(11)
    found = train.recordings()
    words = [one for one in found["words"] if data.held_out(one["word"])]
    few = [words[at] for at in rng.permutation(len(words))]
    nets = falls.load()
    sure = [part[2] for part in train.phrases(words) if len(part[1]) == 1 and train.told(part, nets) > 0.8]
    jobs = []
    for one in (part[2] for part in train.phrases(few)):
        ready = [donor for donor in sure if donor["who"] == one["who"] and len(donor["said"]) == len(one["said"])]
        if ready and len(one["said"]) <= 6:
            donor = ready[rng.integers(len(ready))]
            jobs.append({"job": (one, donor, data.flat(donor["accents"][0], len(donor["said"])), int(rng.integers(1e9)))})
    rows = _all(_word, few[:MOST]) + _all(_moved, jobs[:MOST]) + _all(_drawn, few[:MOST]) + _all(_other, list(zip(few[:MOST], few[MOST:])))
    rows += _all(_sentence, data.sentences("test"))
    report(rows)


def report(rows):
    print(f"{'':44}{'n':>5}{'right':>8}{'wrong':>8}{'silent':>8}")
    for case in dict.fromkeys(row["case"] for row in rows):
        mine = [row for row in rows if row["case"] == case]
        share = Counter(row["verdict"] for row in mine)
        line = f"{case:44}{len(mine):5}{share['right'] / len(mine):8.1%}{share['off'] / len(mine):8.1%}{share['none'] / len(mine):8.1%}"
        if "caught" in mine[0]:
            caught = [row for row in mine if row["caught"]]
            line += f"   caught {len(caught) / len(mine):.1%}, in the right place {sum(row['placed'] for row in caught) / max(1, len(caught)):.1%}"
        print(line, dict(Counter(kind for row in mine for kind in row.get("kinds", row.get("other", [])))) or "", dict(Counter(row.get("why") for row in mine if row.get("why"))) or "")


def bank():
    """Holds the accent of every practice line against the dictionaries."""
    import pyopenjtalk

    listed = accents.Accents(data.MODELS / "accents.txt")
    backed, rest, alone = 0, [], []
    for one in (*practice_words.BANK, *practice_words.PROMPTS):
        contour = pitch.contour(pyopenjtalk.run_frontend(one["line"]), one["reading"])
        if not contour:
            alone.append(one["line"])
            continue
        for phrase, right in zip(contour, listed.accepted(one["line"], contour, judge.accent_of)):
            backed += right is not None
            if right is None:
                rest.append(f"{one['line']}: {''.join(mora for mora, _ in phrase['moras'])} {judge.accent_of(phrase)}")
    print(f"{backed} phrases backed, {len(rest)} not, so never called wrong, {len(alone)} lines without a contour {alone}")
    print("\n".join(rest))


if __name__ == "__main__":
    {"fetch": data.fetch, "train": train.main, "bank": bank, "score": score}[sys.argv[1] if len(sys.argv) > 1 else "score"]()

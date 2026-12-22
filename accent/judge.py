"""Compares how a line was said with how it is said in Tokyo, and says what is wrong only when that is sure.

judge() takes a recording and the contour the hub shows for the line (hub/parts/practice/pitch.py). It gives a verdict: right, off, or
none with the reason. A wrong correction is worse than none, so every doubt ends in none: a recording that is short,
quiet or noisy, words that do not fit the line, trackers that do not agree, a place of the fall that two readings share.
What is off is one of a few kinds, all of them measured:

  no fall     the voice stayed up where it should fall
  fall        the voice fell where it should stay up
  early, late it fell, after another mora than it should
  short       a long vowel, っ or ん got no beat of its own
  long        a plain mora was held for two
  stress      one mora was louder and longer than the rest, as in English or Danish

A phrase that ends in its fall says nothing about it until something follows, so 橋 and 端 alone are both right either
way. Where a dictionary gives a word two accents, both are right (accent/accents.py)."""

from dataclasses import dataclass

import numpy as np

from . import beats, falls, sounds

RIGHT, OFF, NONE = "right", "off", "none"
SHORT_S, LONG_S = 0.2, 15.0
QUIET_DB, NOISE_DB = -50.0, 12.0
AGREE = 0.75
MISFIT = 1.0
READ = 0.6
SURE, OFF_SURE, OFF_MOST = 0.8, 0.9, 0.02
SURE_LINE, OFF_SURE_LINE, OFF_MOST_LINE = 0.9, 0.998, 0.001
LONG_PHRASE = 7
SHORT_SURE, SHORT_SURE_LINE, LONG_SURE = 0.97, 0.998, 0.997
LENGTH_DOUBT = 0.8
FRAME, LOUDEST, ABOVE_ROOM, UNDER_VOICE, MARGIN_S = 160, 15, 6.0, (45.0, 12.0), 0.05
STRESS, STRESS_DOUBT, STRESS_RISE = (9.0, 1.5), (4.0, 1.35), 1.0
USUAL_DB = {"a": 1.6, "e": 0.8, "o": 0.6, "i": -2.2, "u": -2.4, "N": -2.0}


@dataclass
class Tools:
    aligner: object
    tracker: object
    falls: dict
    beats: dict


def accent_of(phrase):
    """The mora the voice falls after, 0 when it never does, out of the steps of a phrase."""
    steps = [high for _, high in phrase["moras"]]
    if phrase.get("drop"):
        return len(steps)
    if steps[0]:
        return 1 if len(steps) > 1 else 0
    return next((at for at in range(1, len(steps)) if steps[at - 1] and not steps[at]), 0)


def _rhyme(spans):
    last = spans[-1]
    return last if last[0] in sounds.VOWELS or last[0] == sounds.NASAL else None


def heights(said, track):
    """(middle, start, end) of every mora in semitones from his own middle, nan where it has no voice."""
    out = []
    for _, spans in said:
        rhyme = _rhyme(spans)
        read = track.height[(track.at >= rhyme[1]) & (track.at <= rhyme[2])] if rhyme else np.array([])
        read = read[np.isfinite(read)]
        if len(read) < 2:
            out.append((np.nan,) * 3)
            continue
        third = max(1, len(read) // 3)
        out.append((float(np.median(read)), float(np.median(read[:third])), float(np.median(read[-third:]))))
    return np.array(out)


def curve(said, track):
    """His pitch as a screen draws it: for every mora up to three [place in the mora 0 to 1, semitones]."""
    out = []
    for _, spans in said:
        start, end = spans[0][1], spans[-1][2]
        inside = (track.at >= start) & (track.at <= end) & np.isfinite(track.height)
        at, read = (track.at[inside] - start) / max(end - start, 1e-6), track.height[inside]
        points = []
        for low in (0.0, 1 / 3, 2 / 3):
            part = (at >= low) & (at < low + 1 / 3 + 1e-9)
            if part.any():
                points.append([round(float(np.mean(at[part])), 2), round(float(np.median(read[part])), 2)])
        out.append(points)
    return out


def _loud(said, track):
    """How loud every mora is beside the rest of the line, in dB, less what its vowel always is."""
    out = []
    for _, spans in said:
        rhyme = _rhyme(spans)
        read = track.loud[(track.at >= rhyme[1]) & (track.at <= rhyme[2])] if rhyme else np.array([])
        out.append(float(np.max(read)) - USUAL_DB[rhyme[0]] if len(read) else np.nan)
    return np.array(out)


def _stressed(said, track, high, timed):
    """(the mora that was said with stress, or None, and whether one may have been): much louder than the others, long for
    what it is, and high. A man's voice is that much louder by itself on the mora it falls after, so it takes a lot."""
    loud = _loud(said, track)
    if np.isfinite(loud).sum() < 3:
        return None, False
    at = int(np.nanargmax(loud))
    louder = loud[at] - np.nanmean(np.delete(loud, at))
    share = next((part["share"] for part in timed if part["mora"] == at and part["kind"] == beats.LONG and not part["beat"]), 0.0)
    pitch = high[:, 0]
    if not np.isfinite(pitch[at]) or pitch[at] < np.nanmedian(pitch) + STRESS_RISE:
        return None, False
    over = [louder >= least and share >= longer for least, longer in (STRESS, STRESS_DOUBT)]
    return at if over[0] else None, over[1]


def spoken(audio):
    """(start, end) of the voice in samples, by how far it stands above the room. The room before a word is otherwise taken for the
    opening of its first vowel, which then seems held for three beats."""
    frames = audio[: len(audio) // FRAME * FRAME].reshape(-1, FRAME)
    loud = 20 * np.log10(np.sqrt(np.mean(np.square(frames), axis=1)) + 1e-6)
    voice, room = np.sort(loud)[-LOUDEST], np.percentile(loud, 10)
    over = loud >= min(max(room + ABOVE_ROOM, voice - UNDER_VOICE[0]), voice - UNDER_VOICE[1])
    held = np.flatnonzero(over[:-2] & over[1:-1] & over[2:])
    if not len(held):
        return 0, len(audio)
    margin = int(MARGIN_S * 16000)
    return max(0, int(held[0]) * FRAME - margin), min(len(audio), (int(held[-1]) + 3) * FRAME + margin)


def hushed(audio, start, end):
    """audio with the room before start and after end faded to nothing."""
    fade = int(MARGIN_S * 16000) // 2
    sides = [float(not start), 1.0, 1.0, float(end == len(audio))]
    return audio * np.interp(np.arange(len(audio)), [start - 1, start + fade, end - fade, end], sides).astype(np.float32)


def _noise(track, said):
    """How far the voice stands above what is around it, in dB, or None for a recording cut so close that nothing is."""
    start, end = said[0][1][0][1], said[-1][1][-1][2]
    inside = (track.at >= start) & (track.at <= end)
    around = track.loud[(track.at < start - 0.05) | (track.at > end + 0.05)]
    voice = track.loud[inside & np.isfinite(track.height)]
    if not len(voice):
        return 0.0
    return round(float(np.median(voice) - np.percentile(around, 25)), 1) if len(around) >= 4 else None


def _none(why, **more):
    return {"verdict": NONE, "why": why, "problems": [], "phrases": [], **more}


def judge(audio, contour, tools, accepted=None, strict=False):
    """The verdict on a recording (float32, 16 kHz) of the line with this contour. accepted gives, phrase by phrase, the
    accents that are right beside the contour's own, or None where no dictionary backs that one: such a phrase is never
    called wrong. strict asks for more certainty: it is on for
    a line of several phrases, where the fall is harder to place, and where nothing around the voice tells the noise."""
    seconds = len(audio) / 16000
    if seconds < SHORT_S:
        return _none("short")
    if seconds > LONG_S:
        return _none("long")
    if 20 * np.log10(np.sqrt(np.mean(np.square(audio))) + 1e-9) < QUIET_DB:
        return _none("quiet")
    morae = [mora for phrase in contour for mora, _ in phrase["moras"]]
    try:
        start, end = spoken(audio)
        heard = tools.aligner.hear(hushed(audio, start, end))
        said, score = tools.aligner.align(heard, morae)
    except sounds.Unknown:
        return _none("sounds")
    if said is None:
        return _none("short")
    _, best = tools.aligner.free(heard)
    misfit = round((best - score) * len(heard[1]) * FRAME / (end - start), 3)
    if misfit > MISFIT:
        return _none("words", misfit=misfit)
    track = tools.tracker.track(audio)
    if not np.isfinite(track.height).any():
        return _none("quiet", misfit=misfit)
    clear = _noise(track, said)
    measured = {"misfit": misfit, "clear": clear, "agree": round(track.agree, 2), "voice": round(track.middle, 1)}
    if clear is not None and clear < NOISE_DB or track.agree < AGREE:
        return _none("noise", **measured)

    strict = strict or len(contour) > 1 or clear is None
    high, line = heights(said, track), curve(said, track)
    timed, held = beats.beats(said, tools.beats), beats.held(said)
    stressed, doubt = _stressed(said, track, high, timed)
    doubt = doubt or any(_doubtful(part) for part in timed)
    sure_at, off_sure, off_at = (SURE_LINE, OFF_SURE_LINE, OFF_MOST_LINE) if strict else (SURE, OFF_SURE, OFF_MOST)
    phrases, problems, at = [], [], 0
    for number, phrase in enumerate(contour):
        count, accent = len(phrase["moras"]), accent_of(phrase)
        own = high[at:at + count]
        others = accepted[number] if accepted else ()
        right = {one if one < count else 0 for one in (accent, *(others or ()))}
        found = {"accent": accent, "said": None, "sure": 0.0, "verdict": NONE, "his": line[at:at + count],
                 "held": [round(one, 3) for one in held[at:at + count]]}
        chance = falls.falls(own, tools.falls, track.middle) if count > 1 and np.isfinite(own[:, 0]).mean() >= READ else None
        if chance is not None:
            top, good = int(np.argmax(chance)), float(sum(chance[one] for one in right))
            found.update(said=top, sure=round(float(chance[top]), 3))
            if good >= sure_at:
                found["verdict"] = RIGHT
            elif good <= off_at and chance[top] >= off_sure and count <= LONG_PHRASE and others is not None:
                found["verdict"] = OFF
                kind = "fall" if not accent or accent == count else "no fall" if not top else "early" if top < accent else "late"
                problems.append({"kind": kind, "phrase": number, "mora": (top or accent) - 1, "accent": accent, "said": top, "sure": found["sure"],
                                 "size": round(float(_size(own, top or accent)), 1)})
        phrases.append(found)
        at += count
    problems += _lengths(timed, contour, strict)
    if stressed is not None and not strict:
        phrase, mora = _placed(contour, stressed)
        problems.append({"kind": "stress", "phrase": phrase, "mora": mora, "sure": 0.9})
    known = [one for one in phrases if one["verdict"] != NONE]
    verdict = OFF if problems else RIGHT if known and not doubt and all(one["verdict"] == RIGHT for one in phrases if one["accent"] is not None and len(one["his"]) > 1) else NONE
    return {"verdict": verdict, "why": "" if verdict != NONE else "unsure", "phrases": phrases, "problems": problems, "times": times(said), **measured}


def times(said):
    """[start, end] in seconds of the recording of every mora, in the order of the kana, so a screen can play one alone."""
    return [[round(max(0.0, float(spans[0][1])), 3), round(max(0.0, float(spans[-1][2])), 3)] for _, spans in said]


def _size(high, accent):
    """How far the voice drops over the mora after the fall, in semitones."""
    whole, _ = falls.filled(high)
    return whole[accent - 1, 0] - whole[accent:, 2].min()


def _placed(contour, mora):
    for number, phrase in enumerate(contour):
        if mora < len(phrase["moras"]):
            return number, mora
        mora -= len(phrase["moras"])
    raise IndexError(mora)


def _doubtful(part):
    """Whether a length may be off without being sure enough to say so: then the line is not called right either."""
    if part["last"]:
        return False
    return (1 - part["sure"] if part["beat"] else part["sure"]) >= LENGTH_DOUBT


def _lengths(timed, contour, strict):
    """The beats that were not held, and the plain morae that were, beside two others at least: one that was clipped makes the next
    look long. Where an ん at the very end dies away is not heard
    sharply enough to call it short, and in a whole sentence speakers draw out a mora as they please."""
    found = []
    for part in timed:
        if part["kind"] == beats.NASAL and part["last"]:
            continue
        if part["beat"] and 1 - part["sure"] >= (SHORT_SURE_LINE if strict else SHORT_SURE):
            kind, sure = "short", 1 - part["sure"]
        elif not part["beat"] and not strict and not part["last"] and not part["alone"] and part["sure"] >= LONG_SURE:
            kind, sure = "long", part["sure"]
        else:
            continue
        phrase, mora = _placed(contour, part["mora"])
        found.append({"kind": kind, "phrase": phrase, "mora": mora, "of": part["kind"], "share": round(part["share"], 2), "sure": round(sure, 3)})
    return found

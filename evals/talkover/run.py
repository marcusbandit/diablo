"""The scenes and what comes of them.

A cut-in is the owner starting to talk at some moment of a reply; it is caught when the reply stops within LATE_S. An
answer is the same just after one ended. Everything else is a stretch of replies with something else in the room, in
which any stop, and any answer taken after one, is a false one, as is a stop before the owner has said a word, or one for
somebody else who talks just after the owner said a word. Every scene draws its own room, how loud the speakers are in the
mic and how much they distort, how much the mic hisses, where in the reply it begins, and when the mic loses a bit of sound,
about once a minute, as the desk box does when it is crowded.
"""

import collections
import difflib
import re

import numpy as np

from voice.modules.talkover import talkover

from . import replay, room

RATE = room.RATE
LATE_S = 4.0
ECHO_OVER_HISS_DB = (4.0, 22.0)
BEND = (1.0, 3.0)
FLOOR_DB = (-66.0, -50.0)
OVER_HISS_DB = (17.0, 36.0)
START_S = 0.3
BEFORE_S = 0.5
SOON_S = 0.5
ASIDE_S = 0.2
SAME_S = 0.6
GAP_EVERY_S = 60.0


def heard_words(text):
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", str(text or "").lower().replace("’", "'"))


def first_kept(reference, found, most=3):
    """How many of the first words of the reference stand in what was found, of how many."""
    said, got = heard_words(reference), heard_words(found)
    blocks = difflib.SequenceMatcher(a=said, b=got, autojunk=False).get_matching_blocks()
    first = min(most, len(said))
    return sum(1 for a, _, size in blocks for at in range(a, a + size) if at < first), first


def speakers_in(rng, reply, hiss, response=None):
    """A room for this scene, scaled so the reply comes back into the mic somewhat over its hiss: a mic turned up brings more
    of both."""
    ir = room.response(int(rng.integers(1 << 31)), rt60=rng.uniform(0.2, 0.5), direct=rng.uniform(0.3, 0.8)) if response is None else response
    if response is not None:
        return ir
    return ir * 10.0 ** ((hiss + rng.uniform(*ECHO_OVER_HISS_DB) - room.talk_db(reply)) / 20.0)


def cut_in(rng, replies, clip, onset_s, vad, voice, read, delay, response=None, bed=None, media=None, seconds=7.0, wary=False):
    """One cut-in: the clip, whose first word starts onset_s in, begins anywhere from the reply's second word on."""
    return _he_talks(rng, replies, clip, onset_s, START_S + rng.uniform(0.4, 6.0), vad, voice, read, delay, response, bed, media, seconds, wary=wary)


def answer(rng, replies, clip, onset_s, vad, voice, read, delay, response=None, bed=None, media=None, seconds=7.0):
    """The same around the end of a reply of its first line or two, from 0.6 s before it to 3 s after."""
    lines, long = [], 0
    for each in replies:
        lines.append(each["audio"])
        long += len(each["audio"])
        if long >= 5 * RATE:
            break
    said = {"audio": np.concatenate(lines), "words": []}
    at = START_S + long / RATE + rng.uniform(-0.6, 3.0)
    return _he_talks(rng, [said], clip, onset_s, at, vad, voice, read, delay, response, bed, media, seconds, reply_s=1.0, earlier=replies)


def _hiss(rng, clip):
    """How loud the mic's own noise is in this scene: as in the recording of the talk, or for a computer voice, which has none,
    as far under it as the desk's mic has it under the owner."""
    pieces = clip[:len(clip) // room.STEP * room.STEP].reshape(-1, room.STEP)
    quiet = float(np.percentile(10.0 * np.log10(np.mean(np.square(pieces), axis=1) + 1e-12), 5))
    return quiet if quiet > -75.0 else room.talk_db(clip) - rng.uniform(*OVER_HISS_DB)


def _gaps(rng, seconds):
    """When the mic loses sound, and how many pieces of 20 ms."""
    return [(float(rng.uniform(0.0, seconds)), int(rng.integers(1, 6))) for _ in range(rng.poisson(seconds / GAP_EVERY_S))]


def _he_talks(rng, replies, clip, onset_s, at, vad, voice, read, delay, response, bed, media, seconds, **how):
    near = np.zeros(int((at + seconds) * RATE), dtype=np.float32) if bed is None else bed[:int((at + seconds) * RATE)].copy()
    hiss = _hiss(rng, clip)
    clip = clip[max(0, int((onset_s - BEFORE_S) * RATE)):]
    start = int((at - min(onset_s, BEFORE_S)) * RATE)
    piece = clip[:len(near) - start]
    near[start:start + len(piece)] += piece
    played = replay.play(replies, near, vad, voice, read, speakers_in(rng, replies[0]["audio"], hiss, response), delay, stop_at_cut=True, media=media,
                         seed=int(rng.integers(1 << 31)), bend=rng.uniform(*BEND), floor_db=hiss, gaps=_gaps(rng, len(near) / RATE), **how)
    stops = (talkover.CUT, replay.ANSWER)
    hush = next((t for t, what, _ in played.events if what == talkover.HUSH and t >= at), None)
    stop = next((t for t, what, _ in played.events if what in stops and t >= at), None)
    caught = stop is not None and stop - at <= LATE_S
    row = {"caught": caught, "early": any(t < at for t, _, _ in played.events),
           "stopped_early": any(t < at for t, what, _ in played.events if what in stops), "stopped": bool(played.leads),
           "at_once": caught and not any(what == talkover.GO_ON and at <= t < stop for t, what, _ in played.events),
           "quiet_s": None if hush is None else hush - at, "stop_s": None if stop is None else stop - at,
           "at": at, "events": [(round(t - at, 2), what, why) for t, what, why in played.events]}
    if row["caught"]:
        stamp, lead, last = played.leads[-1]
        row.update(score=last.score, lead=lead, said=near[int(max(0.0, at - 0.3) * RATE):int(stamp * RATE)], text=last.text)
    return row


def and_then(rng, replies, his, theirs, vad, voice, read, delay, response=None, seconds=12.0, wary=False, theirs_first=False):
    """A word or a "yeah" of the owner's over a reply and somebody else talking after it, or theirs_first, the owner after a few
    words of theirs. Half of the time the second begins within half a second, as an answer comes, and else up to 4 s later. How
    often he stopped for what they said: more than ASIDE_S of their talk was judged with the owner's, and the owner's word does
    not bring it about with nobody else there."""
    at = START_S + rng.uniform(0.4, 4.0)
    alone, hiss = np.zeros(int((at + seconds) * RATE), dtype=np.float32), _hiss(rng, his)
    theirs = _until_quiet(theirs[:int(rng.uniform(0.5, 2.0) * RATE)] if theirs_first else theirs)
    begin = at + len(theirs if theirs_first else _until_quiet(his)) / RATE + (rng.uniform(0.0, SOON_S) if rng.random() < 0.5 else rng.uniform(SOON_S, 4.0))
    _add(alone, his, begin if theirs_first else at)
    both, start = alone.copy(), at if theirs_first else begin
    _add(both, theirs, start)
    scene = dict(seed=int(rng.integers(1 << 31)), bend=rng.uniform(*BEND), floor_db=hiss, gaps=_gaps(rng, len(both) / RATE), wary=wary)
    speakers = speakers_in(rng, replies[0]["audio"], hiss, response)
    played = replay.play(replies, both, vad, voice, read, speakers, delay, **scene)
    judged = [last for _, _, last in played.leads if min(last.upto, start + len(theirs) / RATE) - max(last.since, start) > ASIDE_S]
    own = [last.upto for _, _, last in replay.play(replies, alone, vad, voice, read, speakers, delay, **scene).leads] if judged else []
    return {"stops": sum(not any(abs(last.upto - each) <= SAME_S for each in own) for last in judged),
            "dips": sum(what == talkover.HUSH for _, what, _ in played.events), "begin": begin - at,
            "events": [(round(t - at, 2), what, why) for t, what, why in played.events]}


def _until_quiet(clip):
    """The clip up to the last of what is said in it."""
    return clip[:np.flatnonzero(np.abs(clip) >= 0.1 * np.max(np.abs(clip)))[-1] + 1]


def _add(near, clip, start):
    piece = clip[:max(0, len(near) - int(start * RATE))]
    near[int(start * RATE):int(start * RATE) + len(piece)] += piece


def others(rng, replies, near, vad, voice, read, delay, response=None, media=None):
    """A stretch with something else in the room: how often he went quiet for it, and how often he stopped."""
    first, hiss = replies[0]["audio"], rng.uniform(*FLOOR_DB)
    played = replay.play(replies, near, vad, voice, read, speakers_in(rng, first, hiss, response), delay, media=media,
                         seed=int(rng.integers(1 << 31)), bend=rng.uniform(*BEND), floor_db=hiss, gaps=_gaps(rng, len(near) / RATE))
    count = collections.Counter(what for _, what, _ in played.events)
    return {"seconds": played.over, "off_guard": played.off_guard, "after": played.after, "hushes": count[talkover.HUSH], "cuts": count[talkover.CUT],
            "answers": count[replay.ANSWER], "looks": played.looks,
            "why": collections.Counter(why for _, what, why in played.events if what == talkover.GO_ON),
            "said": [(round(t, 1), last.score, last.text) for t, _, last in played.leads],
            "held": sum(b - a for (a, what, _), (b, _, _) in zip(played.events, played.events[1:]) if what == talkover.HUSH)}

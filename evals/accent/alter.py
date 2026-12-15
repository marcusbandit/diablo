"""What the tests of the check do to a native recording, beside what accent/alter.py can."""

import numpy as np

from accent.alter import RATE, alter, edges

ROOM_S, ROOM_DB = 0.35, 30

__all__ = ["alter", "contour", "edges", "noisy", "room"]


def contour(said, track):
    """The pitch of a recording in semitones, as a function of the mora it is at."""
    from scipy.ndimage import median_filter

    at = edges(said)
    read = np.isfinite(track.height) & (track.at >= at[0]) & (track.at <= at[-1])
    place, height = np.interp(track.at[read], at, np.arange(len(at))), median_filter(track.height[read], 3)
    return lambda where: np.interp(where, place, height)


def noisy(audio, above, rng):
    """audio in room noise that lies above dB under it."""
    from scipy.signal import lfilter

    noise = lfilter([1.0], [1.0, -0.9], rng.normal(size=len(audio)))
    return (audio + noise * np.sqrt(np.mean(audio ** 2) / np.mean(noise ** 2) / 10 ** (above / 10))).astype(np.float32)


def room(audio, seed, seconds=ROOM_S, under=ROOM_DB):
    """audio as a microphone brings it: a quiet room before and after the voice, that many dB under it."""
    rng, still = np.random.default_rng(seed), np.zeros(int(seconds * RATE), np.float32)
    hiss = np.sqrt(np.mean(audio ** 2)) / 10 ** (under / 20)
    out = np.concatenate([still, audio, still])
    return (out + rng.normal(0, hiss, len(out))).astype(np.float32)

"""A recording said again with one thing changed: the pitch, the length of a mora, or how loud it is, through WORLD."""

import numpy as np

RATE, FRAME_MS = 16000, 5.0


def edges(said):
    """Where the morae of an aligned line start and end, in seconds."""
    return np.array([said[0][1][0][1]] + [spans[-1][2] for _, spans in said])


def alter(audio, at, pitch=None, middle=0.0, stretch=None, gain=None, size=1.0):
    """audio with the morae that lie between the edges at changed. pitch is a function like contour() gives, laid around
    middle Hz; stretch and gain have a factor and a level in dB for every mora; size moves the formants."""
    import pyworld

    audio = audio.astype(np.float64)
    f0, times = pyworld.harvest(audio, RATE, f0_floor=60, f0_ceil=500, frame_period=FRAME_MS)
    f0 = pyworld.stonemask(audio, f0, times, RATE)
    shape, breath = pyworld.cheaptrick(audio, f0, times, RATE), pyworld.d4c(audio, f0, times, RATE)
    count, step = len(at) - 1, FRAME_MS / 1000
    when = np.arange(len(f0)) * step
    place = np.interp(when, at, np.arange(count + 1))
    if pitch is not None:
        inside = (when >= at[0] - 0.05) & (when <= at[-1] + 0.05)
        f0 = np.where((f0 > 0) & inside, middle * 2 ** (pitch(place) / 12), f0)
    if stretch is not None:
        moved = np.concatenate([[at[0]], at[0] + np.cumsum(np.diff(at) * stretch)])
        end = moved[-1] + when[-1] - at[-1]
        source = np.interp(np.arange(0, end, step), np.r_[0, moved, end], np.r_[0, at, when[-1]])
        frames = np.clip(np.round(source / step).astype(int), 0, len(f0) - 1)
        f0, shape, breath, place = f0[frames], shape[frames], breath[frames], np.interp(source, at, np.arange(count + 1))
    if gain is not None:
        shape = shape * (10 ** (np.interp(place - 0.5, np.arange(count), gain) / 10))[:, None]
    if size != 1.0:
        bins = shape.shape[1]
        source = np.clip(np.arange(bins) / size, 0, bins - 1)
        low = source.astype(int)
        part = source - low
        shape = shape[:, low] * (1 - part) + shape[:, np.minimum(low + 1, bins - 1)] * part
    out = pyworld.synthesize(*(np.ascontiguousarray(one) for one in (f0, shape, breath)), RATE, FRAME_MS)
    return (out / max(1e-6, np.abs(out).max()) * 0.6).astype(np.float32)

"""The pitch of a recording in semitones, from two trackers that have to agree.

SwiftF0 (MIT) says where there is a voice and how high it is, and WORLD's Harvest (MIT) is asked the same. A frame
where they differ by more than a semitone is an octave error of one of them, creak or noise, and nothing is read from
it. Heights are in semitones from the speaker's own middle, so a deep voice and a high one read alike."""

from dataclasses import dataclass

import numpy as np

RATE = 16000
LOWEST, HIGHEST = 60.0, 500.0
VOICED = 0.5
APART = 1.0
JUMP = 4.0


@dataclass
class Track:
    at: np.ndarray
    height: np.ndarray
    loud: np.ndarray
    agree: float
    middle: float


class Tracker:
    def __init__(self, threads=1):
        from swift_f0 import SwiftF0

        self.swift = SwiftF0(threads=threads, spin=False)

    def track(self, audio):
        """The Track of a recording at RATE. height is nan where nothing can be read."""
        import pyworld

        found = self.swift.detect(audio, RATE, fmin=LOWEST, fmax=HIGHEST)
        other, when = pyworld.harvest(audio.astype(np.float64), RATE, f0_floor=LOWEST, f0_ceil=HIGHEST, frame_period=5.0)
        voiced = found.confidence >= VOICED
        height = np.where(voiced, 12 * np.log2(np.maximum(found.pitch_hz, 1.0)), np.nan)
        near = np.clip(np.round(found.timestamps / 0.005).astype(int), 0, len(other) - 1)
        second = np.where(other[near] > 0, 12 * np.log2(np.maximum(other[near], 1.0)), np.nan)
        same = np.abs(height - second) <= APART
        agree = float(same[voiced].mean()) if voiced.any() else 0.0
        height[~same] = np.nan
        middle = float(np.nanmedian(height)) if same.any() else 0.0
        return Track(found.timestamps, height - middle, found.loudness_db, agree, float(2 ** (middle / 12)) if middle else 0.0)

"""The correct version of a line, to hear after his own.

A speech model picks an accent by itself and is now and then wrong, which is the one thing this sound must never be. So it
is a recording of a native speaker when there is one of that word (WaniKani and Tofugu, CC BY-SA 4.0, fetched by
deploy/accent-install.sh), and else Open JTalk's voice (HTS Mei, CC BY 3.0, MMDAgent project team, Nagoya Institute of
Technology) with its pitch drawn anew from the steps on the screen. Either way the check listens to it first, the same
way it listens to him, and what it does not find right is not played."""

import io
import unicodedata
import wave
from pathlib import Path

import numpy as np

from . import alter, judge

SPEED = 0.85
LOUD = 0.7
ROOM_S = 0.12
MIDDLE = 190.0
LOW, HIGH, FALLEN = -2.5, 2.5, -4.0
SINKS = 0.35


class Unsaid(ValueError):
    """There is no version of the line that is sure to be right."""


def tune(contour):
    """(places, heights) in morae and semitones of how a line is said in Tokyo: up after the first mora unless the voice
    falls there, down after the accent, and slowly sinking all along."""
    places, heights, at = [], [], 0
    for number, phrase in enumerate(contour):
        accent, count = judge.accent_of(phrase), len(phrase["moras"])
        top = HIGH - 1.0 * min(number, 2)
        for mora in range(count):
            fallen = accent and mora >= accent
            height = (FALLEN if fallen else LOW if not mora and accent != 1 else top) - SINKS * mora
            places += [at + mora + 0.4, at + mora + 0.8]
            heights += [height, height - (0.8 if fallen else 0.0)]
        at += count
    return np.array(places), np.array(heights)


def drawn(audio, said, contour):
    """A recording of the line, laid along its morae, with the pitch of tune()."""
    places, heights = tune(contour)
    return alter.alter(audio, alter.edges(said), lambda place: np.interp(place, places, heights), MIDDLE)


class Voice:
    def __init__(self, natives):
        self.natives = Path(natives)
        self.jtalk = self.engine = None

    def native(self, line, kana):
        """The recording of a word by a native speaker at 16 kHz, or None."""
        path = next((one for form in ("NFC", "NFD") if (one := self.natives / unicodedata.normalize(form, f"{line}【{kana}】.ogg")).is_file()), None)
        if path is None or path.parent != self.natives:
            return None
        import soundfile

        samples, rate = soundfile.read(path, dtype="float32")
        return resampled(samples.mean(1) if samples.ndim > 1 else samples, rate)

    def made(self, line, speed=SPEED):
        """The line in Open JTalk's voice at 16 kHz. Its pitch is not to be trusted."""
        if self.engine is None:
            import pyopenjtalk
            from pyopenjtalk.htsengine import HTSEngine

            self.jtalk = pyopenjtalk
            self.engine = HTSEngine(str(Path(pyopenjtalk.__file__).parent / "htsvoice/mei_normal.htsvoice").encode())
        self.engine.set_speed(speed)
        samples = self.engine.synthesize([label.encode() for label in self.jtalk.make_label(self.jtalk.run_frontend(line))])
        self.engine.refresh()
        return resampled(samples.astype(np.float32) / 32768, self.engine.get_sampling_frequency())

    def say(self, line, contour, tools):
        """(samples at 16 kHz, native or drawn) of the line with the accent of the contour."""
        morae = [mora for phrase in contour for mora, _ in phrase["moras"]]
        recorded = self.native(line, "".join(morae))
        if recorded is not None and judge.judge(recorded, contour, tools)["verdict"] == judge.RIGHT:
            return trimmed(recorded), "native"
        base = self.made(line)
        said, _ = tools.aligner.align(tools.aligner.hear(base), morae)
        if said is None:
            raise Unsaid
        samples = drawn(base, said, contour)
        if judge.judge(samples, contour, tools)["verdict"] != judge.RIGHT:
            raise Unsaid
        return trimmed(samples), "drawn"


def resampled(samples, rate, to=alter.RATE):
    """samples at another rate, with what lies above half of it taken out first."""
    if rate == to:
        return samples.astype(np.float32)
    count = round(len(samples) * to / rate)
    bins = np.fft.rfft(samples, len(samples))
    kept = np.zeros(count // 2 + 1, bins.dtype)
    most = min(len(bins), len(kept))
    kept[:most] = bins[:most]
    return (np.fft.irfft(kept, count) * to / rate).astype(np.float32)


def trimmed(samples):
    """The line with a little room around it, all of them as loud."""
    heard = np.flatnonzero(np.abs(samples) > 0.02 * np.abs(samples).max())
    room = int(ROOM_S * alter.RATE)
    samples = samples[max(0, heard[0] - room):heard[-1] + room]
    return samples / np.abs(samples).max() * LOUD


def wav(samples, rate=alter.RATE):
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes((samples * 32767).astype("<i2").tobytes())
    return out.getvalue()

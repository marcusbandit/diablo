"""The desk in numbers: his voice from the speakers through a room to the mic, whatever else is in the room, and
the mic's own path, the echo canceller and the noise filter, block by block as the ears run them."""

import ctypes

import numpy as np

from voice import echo

RATE = 16000
STEP = 320
BLOCK = 1280


def db(audio):
    return 10.0 * float(np.log10(float(np.mean(np.square(audio))) + 1e-12)) if len(audio) else -120.0


def talk_db(audio):
    """How loud the talk in it is: the level of the 80 ms blocks a fifth of the way from the top."""
    blocks = audio[:len(audio) // BLOCK * BLOCK].reshape(-1, BLOCK)
    return float(np.percentile(10.0 * np.log10(np.mean(np.square(blocks), axis=1) + 1e-12), 80)) if len(blocks) else db(audio)


def at_level(audio, level):
    return (audio * 10.0 ** ((level - talk_db(audio)) / 20.0)).astype(np.float32)


def response(seed=0, rt60=0.35, direct=0.6, delay_ms=4.0):
    """An invented room: the direct sound, then a tail of noise that dies away."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(0.45 * RATE)) / RATE
    tail = rng.standard_normal(len(t)) * 10.0 ** (-3.0 * t / rt60)
    tail[:int(0.002 * RATE)] = 0.0
    tail *= np.sqrt(1.0 - direct ** 2) / np.linalg.norm(tail)
    tail[0] += direct
    return np.concatenate([np.zeros(int(delay_ms / 1000.0 * RATE)), tail]).astype(np.float32)


class Convolver:
    """A signal through a room, STEP samples at a time."""

    def __init__(self, ir):
        self.size = 1 << int(np.ceil(np.log2(len(ir) + STEP)))
        self.ir = np.fft.rfft(ir, self.size)
        self.tail = np.zeros(self.size, dtype=np.float64)

    def step(self, piece):
        if np.any(piece):
            self.tail += np.fft.irfft(np.fft.rfft(piece, self.size) * self.ir, self.size)
        out = self.tail[:STEP].copy()
        self.tail[:-STEP] = self.tail[STEP:]
        self.tail[-STEP:] = 0.0
        return out.astype(np.float32)


class NoiseFilter:
    """RNNoise as voice/denoise.py runs it, with a resampler that keeps up with a replay (76 dB from the same)."""

    def __init__(self):
        from pyrnnoise import rnnoise
        from scipy.signal import firwin

        self.lib, self.state = rnnoise, rnnoise.create()
        self.taps = firwin(61, 1.0 / 3.0, window=("kaiser", 5.0)).astype(np.float64)
        self.up, self.down = np.zeros(60), np.zeros(60)
        self.waiting = np.zeros(0, dtype=np.float32)

    def _filter(self, x, kept):
        joined = np.concatenate([kept, x])
        return np.convolve(joined, self.taps, mode="valid"), joined[-60:]

    def step(self, piece):
        wide = np.zeros(len(piece) * 3)
        wide[::3] = piece * 3.0
        wide, self.up = self._filter(wide, self.up)
        frames = np.ascontiguousarray(np.clip(wide, -1.0, 1.0) * 32767.0, dtype=np.float32)
        for at in range(0, len(frames), 480):
            spot = frames[at:at + 480].ctypes.data_as(ctypes.POINTER(ctypes.c_float))
            self.lib.lib.rnnoise_process_frame(self.state, spot, spot)
        back, self.down = self._filter(frames.astype(np.float64) / 32768.0, self.down)
        return back[::3].astype(np.float32)

    def close(self):
        self.lib.destroy(self.state)


class Bypass:
    def step(self, piece):
        return piece

    def close(self):
        pass


def noise_filter():
    try:
        return NoiseFilter()
    except ImportError:
        return Bypass()


class MicPath:
    """What the ears hear: the speakers through the room, plus the room's own sound, cleaned as voice/ears.py Mic does.
    bend is how much the speakers distort (2 puts it about 30 dB under a loud line), which no canceller takes out."""

    def __init__(self, ir, floor_db=-67.0, seed=0, canceller=None, bend=0.0):
        self.room, self.rng, self.bend = Convolver(ir), np.random.default_rng(seed), bend
        self.floor = 10.0 ** (floor_db / 20.0)
        self.canceller = echo.Speex() if canceller is None else canceller
        self.filter = noise_filter()
        self.lead = int(echo.LEAD_S * RATE)
        self.late = np.zeros(self.lead, dtype=np.float32)
        self.block = []

    def step(self, far, near):
        """One 20 ms step. The mic runs LEAD_S behind the reference, as the ears line them up. A block of 80 ms, or None."""
        heard = self.room.step(np.tanh(self.bend * far) / self.bend if self.bend else far) + near + self.floor * self.rng.standard_normal(STEP).astype(np.float32)
        self.late = np.concatenate([self.late, np.clip(heard, -1.0, 1.0)])
        mic, self.late = self.late[:STEP], self.late[STEP:]
        self.block.append(self.filter.step(self.canceller.process(mic, far)))
        if len(self.block) < BLOCK // STEP:
            return None
        block, self.block = np.concatenate(self.block), []
        return block

    def close(self):
        self.filter.close()
        self.canceller.close()

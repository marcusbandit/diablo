"""Lightweight real-time clap, double-clap, and finger-snap detector for 16 kHz mono audio."""

import time

import numpy as np

RATE = 16000
SUBFRAME = 160
FFT_SIZE = 512
MIN_PEAK = 0.08
MIN_RMS = 0.032
SPIKE_RATIO = 5.5
DECAY_RATIO = 0.35
MAX_BURST_SUBFRAMES = 10
COOLDOWN_S = 0.32
DOUBLE_MIN_S = 0.14
DOUBLE_MAX_S = 0.55
SNAP_CENTROID_HZ = 2800.0
SNAP_MAX_SUBFRAMES = 2
HIGH_BAND_MIN = 0.52
LOW_BAND_MAX = 0.28


def classify_impulse(window, burst_subframes, rate=RATE):
    """Returns 'snap', 'clap', or None based on spectral distribution of a sharp transient."""
    samples = np.asarray(window, dtype=np.float32)
    if len(samples) < 128:
        return None
    if len(samples) < FFT_SIZE:
        samples = np.pad(samples, (0, FFT_SIZE - len(samples)))
    else:
        samples = samples[:FFT_SIZE]
    peak = float(np.max(np.abs(samples)))
    if peak < MIN_PEAK:
        return None
    win = samples * np.hanning(len(samples)).astype(np.float32)
    mag = np.abs(np.fft.rfft(win))
    power = mag * mag
    total = float(np.sum(power)) + 1e-12
    freqs = np.fft.rfftfreq(len(samples), 1.0 / rate)
    low_ratio = float(np.sum(power[freqs < 500.0])) / total
    high_ratio = float(np.sum(power[(freqs >= 1000.0) & (freqs <= 7500.0)])) / total
    centroid = float(np.sum(freqs * power)) / total
    if low_ratio > LOW_BAND_MAX or high_ratio < HIGH_BAND_MIN:
        return None
    if burst_subframes <= SNAP_MAX_SUBFRAMES and centroid >= SNAP_CENTROID_HZ:
        return "snap"
    return "clap"


class ClapDetector:
    """Streams 16 kHz float32 mic blocks and emits 'clap', 'double_clap', or 'snap' events."""

    def __init__(self, rate=RATE, clock=time.monotonic):
        self.rate = int(rate)
        self.clock = clock
        self._buf = np.zeros(0, dtype=np.float32)
        self._floor = 0.004
        self._active = False
        self._burst = []
        self._peak_rms = 0.0
        self._last_fire = 0.0
        self._last_clap = 0.0

    def reset(self):
        self._buf = np.zeros(0, dtype=np.float32)
        self._active = False
        self._burst = []
        self._peak_rms = 0.0

    def feed(self, block, suppressed=False):
        """Processes a mic block and returns a list of detected event names."""
        if suppressed:
            self.reset()
            return []
        samples = np.asarray(block, dtype=np.float32).reshape(-1)
        if not len(samples):
            return []
        self._buf = np.concatenate([self._buf, samples])
        events = []
        while len(self._buf) >= SUBFRAME:
            sub = self._buf[:SUBFRAME]
            self._buf = self._buf[SUBFRAME:]
            rms = float(np.sqrt(np.mean(sub * sub)))
            peak = float(np.max(np.abs(sub)))
            if not self._active:
                if rms >= MIN_RMS and peak >= MIN_PEAK and rms >= max(self._floor * SPIKE_RATIO, MIN_RMS):
                    self._active = True
                    self._burst = [sub]
                    self._peak_rms = rms
                else:
                    self._floor = 0.96 * self._floor + 0.04 * max(rms, 0.0015)
                continue
            self._burst.append(sub)
            if rms > self._peak_rms:
                self._peak_rms = rms
            if len(self._burst) > MAX_BURST_SUBFRAMES:
                self._active = False
                self._burst = []
                self._peak_rms = 0.0
                continue
            if rms <= self._peak_rms * DECAY_RATIO:
                window = np.concatenate(self._burst)
                kind = classify_impulse(window, len(self._burst), self.rate)
                self._active = False
                self._burst = []
                self._peak_rms = 0.0
                if kind is not None:
                    now = self.clock()
                    if kind == "clap" and DOUBLE_MIN_S <= now - self._last_clap <= DOUBLE_MAX_S:
                        self._last_clap = 0.0
                        self._last_fire = now
                        events.append("double_clap")
                    elif now - self._last_fire >= COOLDOWN_S:
                        self._last_fire = now
                        if kind == "clap":
                            self._last_clap = now
                        events.append(kind)
        return events

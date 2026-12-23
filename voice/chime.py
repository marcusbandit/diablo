"""The two sounds of a voice turn: one when he hears his name, one when he stops listening.

Both are soft bell tones made here from sine partials, so nothing is downloaded and the
pitch can be tuned in code. Listening rises a fifth, done falls back down it, which is the
same up-then-down shape phones use for "mic on" and "mic off". Never is a short low note
for a wake that heard nothing.

A player started for every sound takes 70 to 330 ms to be heard. The ears keep a silent stream of their own open
for a while around each turn instead (install, ready): a chime goes into it and is out with the next buffer. No
stream open, or one that takes nothing in LATE_S, and the player says it as before.
"""

import functools
import logging
import threading
import time
import wave
from pathlib import Path

import numpy as np

from . import ownsound, platform

log = logging.getLogger("diablo.chime")

RATE = 48000
DIR = Path.home() / ".local/share/diablo/chimes"
# Bump when a sound changes so the cached files are written again.
VERSION = 6

# (frequency in Hz, start in seconds) per note. A5 and E6, a perfect fifth.
SOUNDS = {
    "listen": [(880.0, 0.0), (1318.5, 0.085)],
    "done": [(1318.5, 0.0), (880.0, 0.085)],
    "never": [(659.3, 0.0)],
    # The setup's cue to speak: 90 ms, so the take starts before Marcus does.
    "tick": [(1760.0, 0.0)],
    # A thing he asked for is done: two quick rising notes, shorter than the listening chime.
    "ok": [(1318.5, 0.0), (1760.0, 0.055)],
    # Walked back (undo, go back, reopen): the same two notes falling, a fourth lower.
    "back": [(1318.5, 0.0), (987.8, 0.055)],
    # Speech control: three rising notes going on, the same three falling going off.
    "mode_on": [(659.3, 0.0), (880.0, 0.075), (1318.5, 0.15)],
    "mode_off": [(1318.5, 0.0), (880.0, 0.075), (659.3, 0.15)],
    # Dictation: a lower, softer pair, D5 and A5, so it never sounds like a command.
    "dictate_on": [(587.3, 0.0), (880.0, 0.09)],
    "dictate_off": [(880.0, 0.0), (587.3, 0.09), (1174.7, 0.2)],
    # Each dictated piece landed: one very quiet tap, there to be felt more than heard.
    "piece": [(1174.7, 0.0)],
    # An answer went to the background: a soft low lift, "hm", and he can talk again.
    "thinking": [(523.3, 0.0), (659.3, 0.11)],
}
SHORT = {"tick": (0.09, 40.0), "ok": (0.16, 22.0), "back": (0.16, 22.0), "piece": (0.07, 50.0),
         "mode_on": (0.3, 12.0), "mode_off": (0.3, 12.0), "thinking": (0.3, 14.0),
         "dictate_on": (0.32, 12.0), "dictate_off": (0.32, 12.0)}
# Sounds quieter than the rest.
LEVELS = {"piece": 0.09, "thinking": 0.14, "dictate_on": 0.17, "dictate_off": 0.17}
LEVEL = 0.22


def _note(freq, seconds=0.55, decay=7.0):
    t = np.arange(int(seconds * RATE)) / RATE
    # A bell: the fundamental plus two quieter partials that die faster.
    tone = (
        np.sin(2 * np.pi * freq * t) * np.exp(-t * decay)
        + 0.32 * np.sin(2 * np.pi * freq * 2.0 * t) * np.exp(-t * 12.0)
        + 0.12 * np.sin(2 * np.pi * freq * 3.01 * t) * np.exp(-t * 18.0)
    )
    attack = np.minimum(t / 0.006, 1.0)
    return tone * attack


def render(name):
    """The named sound as float samples at RATE."""
    notes = SOUNDS[name]
    seconds, decay = SHORT.get(name, (0.55, 7.0))
    length = int((max(start for _, start in notes) + seconds + 0.05) * RATE)
    out = np.zeros(length)
    for freq, start in notes:
        note = _note(freq, seconds, decay)
        begin = int(start * RATE)
        out[begin:begin + len(note)] += note[: length - begin]
    out /= np.max(np.abs(out)) + 1e-9
    return out * LEVELS.get(name, LEVEL)


def seconds(name):
    return max(start for _, start in SOUNDS[name]) + SHORT.get(name, (0.55, 7.0))[0] + 0.05


def path(name):
    target = DIR / f"{name}-v{VERSION}.wav"
    if not target.exists():
        DIR.mkdir(parents=True, exist_ok=True)
        pcm = (np.clip(render(name), -1, 1) * 32767).astype("<i2")
        tmp = target.with_suffix(".tmp")
        with wave.open(str(tmp), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(RATE)
            handle.writeframes(pcm.tobytes())
        tmp.replace(target)
    return target


# Every sound Diablo plays carries this app name. The sound hold leaves it alone, and
# PipeWire remembers its volume apart from any other pw-play: a chime dimmed by the hold once
# left "pw-play" saved at 0.000064 and every later chime and reply played silent (2026-11-11).
APP = "Diablo"
START_S = 0.35
PLAYER = ["pw-play", "-P", '{ application.name = "%s" }' % APP]


IDLE_S = 30.0
LATE_S = 0.4
_output = None


def install(output):
    """The playback.Output the chimes go into from now on, None for the player alone."""
    global _output
    _output = output


def ready():
    """Has the stream open by the time a chime is wanted. On a thread, so nobody waits for the device."""
    output = _output
    if output is None or output.ready:
        return

    def run():
        try:
            output.prime(RATE)
        except Exception:
            log.exception("the chimes have no stream, a player says them")

    threading.Thread(target=run, daemon=True, name="chime-ready").start()


@functools.lru_cache(maxsize=None)
def _samples(name):
    return np.clip(render(name), -1, 1).astype(np.float32)


class InStream:
    """A chime in the stream, with the player's wait(). One still ringing makes way for it."""

    def __init__(self, output, name):
        self.output, self.name = output, name
        before = output.playing()
        if before is not None:
            output.cut(before)
        self.clip = output.play(_samples(name), RATE)
        threading.Thread(target=self._watch, daemon=True, name="chime-watch").start()

    def _watch(self):
        if self.clip.started.wait(LATE_S) and (self.clip.heard_at is not None or self.clip.cut):
            return
        log.warning("the chimes' stream takes nothing, a player says this one")
        self.output.close()
        try:
            _player(self.name)
        except OSError:
            log.exception("no chime")

    def wait(self, timeout=None):
        self.clip.finished.wait(LATE_S + seconds(self.name) if timeout is None else timeout)
        return 0


def play(name, wait=False):
    """Plays a sound. Returns what a caller can wait on, None on a platform that cannot play one."""
    output = _output
    if output is not None and output.ready:
        try:
            sound = InStream(output, name)
        except Exception:
            log.exception("the chimes' stream failed, a player says this one")
        else:
            if wait:
                sound.wait()
            return sound
    ready()
    return _player(name, wait)


def _player(name, wait=False):
    now = time.monotonic()
    try:
        proc = platform.standing().audio.play_file(path(name))
    except platform.Unsupported as error:
        log.info("no chime: %s", error)
        return None
    ownsound.GATE.mark(now, now + START_S + seconds(name))
    if wait:
        proc.wait()
    return proc

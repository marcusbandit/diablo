"""His voice, played in this process, so the voice knows when each sample reaches the speakers.

A player started as a separate process (pw-play) says nothing about when its sound starts: on
the desktop box that took 67 to 330 ms from the spawn, the most when the sink had gone to sleep. Here
one PipeWire stream is kept open through a reply and its callback learns, for every buffer, the
time its first sample leaves the converter (PortAudio's outputBufferDacTime, which counts the
stream's and the device's latency). Each clip gets the moment its first sample is heard and the
moment its last one is, on time.monotonic and on the wall clock, so the mouth and the face run
on the playback clock instead of on when the audio arrived.

Measured with the interface's own mic hearing the speakers, the predicted time lands 0 to 5 ms
before the sound (tests/live_tts_sync.py).

The stream opens on prime(), which the speaker calls when it starts fetching a reply, so a
sleeping sink wakes during the fetch. It closes IDLE_S after the last clip, so the sink can go
back to sleep; once primed it waits up to PRIMED_S for the first clip, since a reply can take
that long to fetch. It plays as application.name "Diablo", the name the sound hold leaves alone,
on pipewire-alsa and on the PulseAudio plugin alike (stream_env).

hold() makes the voice go quiet within FADE_OUT_S and keeps its place; go_on() picks the clip up
again from a sample at or before the one it stopped on (voice/modules/talkover/). A clip that went
on is anchored anew: heard_at and heard_wall are moved so that sample `pos` is still heard at
heard_at + pos / rate, and whoever follows the clip takes the new anchor.

A clip may still be growing: play(growing=True) starts it on the samples there are, add() gives it more
and whole() says that was all. One that runs out of samples fades out over DRY_S, waits until it has
REFILL_S more, and goes on from where the fade began, anchored anew as after a hold, so a network that
falls behind costs a pause and never a click or a word.
"""

import collections
import logging
import os
import threading
import time

import numpy as np

from . import ownsound

log = logging.getLogger("diablo.playback")

RATE = 24000
IDLE_S = 4.0
PRIMED_S = 20.0
LATENCY_S = 0.04
FADE_OUT_S = 0.06
FADE_IN_S = 0.03
WORD_S = 1.0
BACK_S = 0.4
NEAR_S = 0.06
DRY_S = 0.01
REFILL_S = 0.25
APP = "Diablo"
_env_lock = threading.Lock()


class Unavailable(Exception):
    """The stream could not play a clip; the caller plays it another way."""


class Clip:
    """One clip queued on the stream. heard_at and ended_at are monotonic seconds, heard_wall
    the wall clock; each is set once the callback has placed that sample. held_at and held_wall are
    when it went quiet in a hold, and None again once it goes on. growing while more samples may come;
    dry while it waits for them."""

    def __init__(self, samples, rate, growing=False):
        self.samples = samples
        self.rate = rate
        self.growing = growing
        self.dry = False
        self.dries = 0
        self.pos = 0
        self.cut = False
        self.heard_at = None
        self.heard_wall = None
        self.ended_at = None
        self.held_at = None
        self.held_wall = None
        self.hushed = None
        self.back_to = None
        self.starts = []
        self.started = threading.Event()
        self.finished = threading.Event()
        self.sound = None

    @property
    def seconds(self):
        return len(self.samples) / self.rate

    def refilled(self):
        """Whether a clip that ran dry has enough to go on."""
        return not self.growing or len(self.samples) - self.pos >= REFILL_S * self.rate

    def word_start(self):
        """The sample to pick the clip up from after a hold: the start of the word it went quiet on, at the
        quietest moment around it. A word that began over WORD_S before gives BACK_S instead."""
        if not self.hushed:
            return 0
        at = self.hushed / self.rate
        begun = [start for start in self.starts if start <= at]
        start = begun[-1] if begun and at - begun[-1] <= WORD_S else at - BACK_S
        step, reach = max(1, self.rate // 100), int(NEAR_S * self.rate)
        middle = int(max(0.0, start) * self.rate)
        places = range(max(0, middle - reach), min(self.hushed, middle + reach // 2) + 1, step)
        return min(places, key=lambda p: float(np.mean(np.square(self.samples[p:p + step]))) if p < len(self.samples) else 1.0,
                   default=middle)


def stream_env(pid=None):
    """The names the voice stream carries, for both ways the ALSA default can reach PipeWire:
    pipewire-alsa reads PIPEWIRE_PROPS, the PulseAudio plugin reads PULSE_PROP_OVERRIDE. The
    plugin sets application.name to "ALSA plug-in [python3.12]" itself, which plain PULSE_PROP
    does not replace. They sit in the environment only while the stream opens, under
    _env_lock; launch_env() takes the environment under the same lock, so an app started
    meanwhile never inherits them."""
    pid = os.getpid() if pid is None else pid
    return {
        "PIPEWIRE_PROPS": '{ application.name = "%s" node.name = "diablo-voice" application.process.id = %d }' % (APP, pid),
        "PULSE_PROP_OVERRIDE": "application.name='%s' node.name='diablo-voice' application.process.id='%d'" % (APP, pid),
    }


def launch_env():
    """The environment for an app the ears start, as it is outside a stream opening, so an app
    launched while a reply opens its stream never plays as Diablo."""
    with _env_lock:
        return dict(os.environ)


def _open_stream(rate, callback):
    import sounddevice as sd

    with _env_lock:
        env = stream_env()
        before = {key: os.environ.get(key) for key in env}
        os.environ.update(env)
        try:
            stream = sd.OutputStream(samplerate=rate, channels=1, dtype="float32", latency=LATENCY_S,
                                     callback=callback)
        finally:
            for key, value in before.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
    stream.start()
    return stream


class Output:
    """The stream and its queue of clips. play() returns a Clip whose events say when it is
    heard and when it is over; cut() silences one from the next buffer on."""

    grows = True

    def __init__(self, opener=_open_stream, clock=time.monotonic, wall=time.time, idle_s=IDLE_S, own=None):
        self._own = own or ownsound.GATE
        self._opener = opener
        self._clock = clock
        self._wall = wall
        self._idle_s = idle_s
        self._lock = threading.Lock()
        self._queue = collections.deque()
        self._stream = None
        self._rate = None
        self._closer = None
        self._held = False
        self._gain = 1.0

    @property
    def held(self):
        return self._held

    @property
    def ready(self):
        """Whether the stream is open, so a clip handed over now is heard with the next buffer."""
        return self._stream is not None

    def hold(self):
        """Quiet from the next buffer on, the place kept. False when no stream is open to hold."""
        if self._stream is None:
            return False
        self._held = True
        return True

    def playing(self):
        """The clip at the head of the queue, or None."""
        with self._lock:
            return self._queue[0] if self._queue else None

    def go_on(self, back_to=None):
        """Goes on after a hold. back_to(clip) is the sample the clip is picked up from; without it
        the one it went quiet on."""
        if not self._held:
            return
        clip = self.playing()
        if clip is not None and clip.hushed is not None and back_to is not None:
            clip.back_to = max(0, min(int(back_to(clip)), clip.hushed))
        self._held = False

    def prime(self, rate=RATE):
        """Opens the stream now, playing silence, so the device is awake when the clip comes. A
        stream already open stays as it is, whatever its rate, so a clip playing is never cut."""
        with self._lock:
            if self._stream is None:
                self._ensure(rate)
            if not self._queue:
                self._schedule_close(PRIMED_S)

    def play(self, samples, rate, growing=False):
        clip = Clip(np.asarray(samples, dtype=np.float32), rate, growing)
        with self._lock:
            self._ensure(rate)
            self._cancel_close()
            ahead = sum((len(c.samples) - c.pos) / c.rate for c in self._queue)
            clip.sound = self._own.open(expected=ahead + clip.seconds)
            self._queue.append(clip)
        return clip

    def add(self, clip, samples):
        """All the samples of a growing clip so far, those it had and the new ones."""
        more = (len(samples) - len(clip.samples)) / clip.rate
        self._own.extend(clip.sound, more)
        clip.samples = np.asarray(samples, dtype=np.float32)

    def whole(self, clip, samples):
        """The last samples of a growing clip are in. They are set before it stops growing, since the callback
        reads the two the other way round."""
        self.add(clip, samples)
        clip.growing = False

    def cut(self, clip):
        clip.cut = True

    def release(self):
        """The reply is over: close once nothing has played for IDLE_S. Nothing is held any more."""
        self._held = False
        with self._lock:
            self._schedule_close()

    def close(self):
        with self._lock:
            self._cancel_close()
            self._shut()

    def _ensure(self, rate):
        """Call with the lock held."""
        if self._stream is not None and self._rate == rate:
            return
        self._shut()
        self._stream = self._opener(rate, self._callback)
        self._rate = rate

    def _shut(self):
        """Call with the lock held. Anything still queued ends here."""
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                log.exception("closing the voice stream failed")
        now = self._clock()
        while self._queue:
            clip = self._queue.popleft()
            clip.cut = True
            self._finish(clip, now)

    def _cancel_close(self):
        if self._closer is not None:
            self._closer.cancel()
            self._closer = None

    def _schedule_close(self, after=None):
        self._cancel_close()
        self._closer = threading.Timer(self._idle_s if after is None else after, self._close_if_idle)
        self._closer.daemon = True
        self._closer.start()

    def _close_if_idle(self):
        with self._lock:
            if self._closer is not threading.current_thread():
                return
            if self._queue:
                self._schedule_close()
                return
            self._closer = None
            self._shut()

    def _finish(self, clip, at):
        """A clip taken off the queue early. One that never played keeps heard_at None."""
        clip.ended_at = at
        self._own.close(clip.sound, at)
        clip.started.set()
        clip.finished.set()

    def _callback(self, out, frames, ti, status):
        now, wall = self._clock(), self._wall()
        lead = ti.outputBufferDacTime - ti.currentTime
        if not 0.0 <= lead < 1.0:
            lead = LATENCY_S
        out.fill(0)
        rate = self._rate or RATE
        filled = 0
        if not self._queue:
            self._gain = 0.0 if self._held else 1.0
        while filled < frames and self._queue:
            clip = self._queue[0]
            at = lead + filled / rate
            if clip.cut:
                self._queue.popleft()
                self._finish(clip, now + at if clip.held_at is None else clip.held_at)
                continue
            if self._held:
                if clip.hushed is None:
                    clip.hushed = clip.pos
                if clip.pos == 0:
                    self._gain = 0.0
                if self._gain <= 0.0:
                    if clip.held_at is None:
                        clip.held_at, clip.held_wall = now + at, wall + at
                    break
            elif clip.hushed is not None:
                self._pick_up(clip, now + at, wall + at)
            elif clip.dry:
                if not clip.refilled():
                    break
                if clip.pos < len(clip.samples):
                    self._refill(clip, now + at, wall + at)
            growing = clip.growing
            samples = clip.samples
            left = max(0, len(samples) - clip.pos)
            if clip.heard_at is None:
                clip.heard_at, clip.heard_wall = now + at, wall + at
                clip.started.set()
            if not left:
                if growing:
                    self._run_dry(clip, now + at, wall + at)
                    break
                self._queue.popleft()
                clip.ended_at = now + at if clip.held_at is None else clip.held_at
                self._own.close(clip.sound, clip.ended_at)
                clip.finished.set()
                continue
            n = min(frames - filled, left)
            step = -1.0 / (FADE_OUT_S * rate) if self._held else 1.0 / (FADE_IN_S * rate)
            spare = max(1, int(DRY_S * rate))
            low = growing and not self._held and left <= spare
            if low:
                step = -1.0 / spare
            elif growing and not self._held:
                n = min(n, left - spare)
            if self._held:
                n = min(n, max(1, int(np.ceil(self._gain / -step))))
            piece = samples[clip.pos:clip.pos + n]
            if self._held or low or self._gain < 1.0:
                ramp = np.clip(self._gain + step * np.arange(1, n + 1, dtype=np.float32), 0.0, 1.0)
                piece, self._gain = piece * ramp, float(ramp[-1]) if n else self._gain
            out[filled:filled + n, 0] = piece
            clip.pos += n
            filled += n
            if clip.pos >= len(samples) and not growing:
                self._queue.popleft()
                clip.ended_at = now + lead + filled / rate
                self._own.close(clip.sound, clip.ended_at)
                clip.finished.set()

    def _pick_up(self, clip, at, wall_at):
        """The clip goes on: from back_to when it had gone quiet, straight on when the hold ended first."""
        if clip.held_at is not None:
            if clip.back_to is not None:
                clip.pos = clip.back_to
            if clip.heard_at is not None:
                late = at - clip.pos / clip.rate - clip.heard_at
                clip.heard_at += late
                clip.heard_wall = wall_at - clip.pos / clip.rate
            else:
                late = at - clip.held_at
            self._own.extend(clip.sound, late)
        clip.held_at = clip.held_wall = clip.hushed = clip.back_to = None
        clip.dry = False

    def _run_dry(self, clip, at, wall_at):
        """Nothing left to play and more to come: quiet from here until it has REFILL_S more."""
        self._gain = 0.0
        clip.dry = True
        clip.dries += 1
        if clip.held_at is None:
            clip.held_at, clip.held_wall = at, wall_at

    def _refill(self, clip, at, wall_at):
        """The samples it was waiting for are in: it goes on from where it began to fade."""
        clip.pos = max(0, clip.pos - int(DRY_S * clip.rate))
        self._gain = 0.0
        late = at - clip.pos / clip.rate - clip.heard_at
        clip.heard_at += late
        clip.heard_wall = wall_at - clip.pos / clip.rate
        self._own.extend(clip.sound, late)
        clip.held_at = clip.held_wall = None
        clip.dry = False

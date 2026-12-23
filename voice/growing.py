"""A line played while its voice is still making it.

Fish has the first half second of a line ready in about 130 ms and makes the rest five to eight times
faster than it is spoken, so the first sentence of a reply starts on that first piece instead of on the
whole line. Speaker._fish hands a Growing out once START_S of sound is in, and its own thread goes on
filling it: every piece goes to the clip that plays (playback.Output.add), and the face and the captions
are worked out again from the sound and the word times so far (`face`, `version`), then once more from the
whole line, by the mouth aligner.

A line that breaks off after it began is made once more and goes on from the first word that was not all
there (`rest_of`), so nothing he was going to say is lost.
"""

import io
import logging
import re
import threading
import wave

import numpy as np

from hub import speechjoin

log = logging.getLogger("diablo.growing")

START_S = 0.3
TAIL_KEEP_S = 0.06
HEAD_KEEP_S = 0.02
AHEAD_S = 0.1
SEAM_S = 0.02
LAST_S = 0.1


def on(cfg):
    return str((cfg or {}).get("tts.grow", "1")).strip().lower() not in ("0", "false", "off", "no")


def as_wav(pcm, rate):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm)
    return buf.getvalue()


def samples_of(pcm):
    return np.frombuffer(pcm[:len(pcm) - len(pcm) % 2], dtype="<i2").astype(np.float32) / 32768


def without_silence(pcm, rate, words=None, head=True):
    """(pcm, words) without the silence around the line: HEAD_KEEP_S stays before the first sound and
    TAIL_KEEP_S after the last. A clip with nothing above the floor is left as it is."""
    lead, tail = speechjoin.edges(pcm, rate)
    total = len(pcm) // 2 / rate
    if lead >= total:
        return pcm, words
    start = max(0, int((lead - HEAD_KEEP_S) * rate)) if head else 0
    end = len(pcm) // 2 - max(0, int((tail - TAIL_KEEP_S) * rate))
    if words and start:
        gone = start / rate
        words = [(word, max(0.0, at - gone), max(0.0, until - gone)) for word, at, until in words]
    return pcm[2 * start:2 * end], words


def _norm(word):
    return re.sub(r"[^\w]", "", str(word).lower())


def rest_of(pcm, words, played, again, words_again, rate):
    """(pcm, words) of a line that broke off, gone on with from a second take of it: from the first word the
    broken one did not have all of, or from its start when the words do not say. played is how many samples
    may have been heard, which stay as they are."""
    total = len(pcm) // 2
    words = words or []
    whole = [word for i, word in enumerate(words)
             if (word[2] + (SEAM_S if i + 1 < len(words) else LAST_S)) * rate <= total]
    count = min(len(whole), len(words_again or []))
    while count and _norm(whole[count - 1][0]) != _norm(words_again[count - 1][0]):
        count -= 1
    if not count:
        whole = []
    elif count == len(words_again):
        return pcm, words
    until = min(total, max(played, int(whole[count - 1][2] * rate) if count else total))
    begin = max(0, int((words_again[count][1] - SEAM_S) * rate)) if count else 0
    out, starts = speechjoin.joined([pcm[:2 * until], again[2 * begin:]], rate)
    moved = starts[1] - begin / rate
    return out, [*whole[:count], *((word, at + moved, end + moved) for word, at, end in (words_again or [])[count:])]


class Growing:
    """The line so far. face is its face track, worked out anew by `measure` with every piece, version how
    many times that has happened."""

    local = standin = False
    model = None

    def __init__(self, rate=speechjoin.RATE):
        self.rate = rate
        self.pcm, self.words = b"", []
        self.sent = None
        self.face, self.version = {}, 0
        self.whole = None
        self.ready = threading.Event()
        self.over = threading.Event()
        self.error = None
        self._lock, self._looking = threading.Lock(), threading.Lock()
        self._output = self._clip = None
        self._measure = self._then = None

    @property
    def engine(self):
        return (self.sent or {}).get("engine")

    @property
    def seconds(self):
        return len(self.pcm) // 2 / self.rate

    def add(self, pcm, words):
        """All the sound and the words so far."""
        with self._lock:
            self.pcm, self.words = pcm, words
            if self._clip is not None:
                self._output.add(self._clip, samples_of(pcm))
        if self.seconds >= START_S:
            self.ready.set()
        self._look()

    def played(self):
        """How many samples may have been heard by now."""
        with self._lock:
            return int(self._clip.pos + AHEAD_S * self.rate) if self._clip is not None else 0

    def finish(self, wav, pcm):
        """The line is whole: wav as it is kept, pcm its samples."""
        with self._lock:
            self.whole, self.pcm, self.words = wav, pcm, getattr(wav, "words", None) or []
            wav.local, wav.standin = self.local, self.standin
            if self._clip is not None:
                self._output.whole(self._clip, samples_of(pcm))
        self.over.set()
        self.ready.set()
        self._look()
        then, self._then = self._then, None
        if then is not None:
            then(wav)

    def failed(self, error):
        """Nothing came that could be played."""
        self.error = error
        self.over.set()
        self.ready.set()

    def play(self, output):
        """The clip of it on this output, fed until the line is whole."""
        with self._lock:
            clip = output.play(samples_of(self.pcm), self.rate, growing=self.whole is None)
            if self.whole is None:
                self._output, self._clip = output, clip
            return clip

    def follow(self, measure, then=None):
        """measure(self) gives the face track of the line so far, asked now and after every piece. then(wav)
        runs once with the whole line."""
        self._measure = measure
        self._look()
        with self._lock:
            waits = self.whole is None
            if waits:
                self._then = then
        if not waits and then is not None:
            then(self.whole)

    def _look(self):
        if self._measure is None:
            return
        with self._looking:
            try:
                self.face = self._measure(self)
                self.version += 1
            except Exception:
                log.exception("the face of a line still being made could not be worked out")

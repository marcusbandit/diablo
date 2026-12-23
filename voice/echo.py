"""His own voice taken out of the mic, so Marcus can cut him off with the name while he talks.

The mic hears the room, and while a reply plays the room is mostly Diablo. A score the wake
detector gives that mix says little: his own line with his name in it fired the mic at 1.000
(2026-12-09), which is why voice/ownsound.py closes the detector while the ears play. This
module opens it again for the one case that matters, Marcus saying the name over a reply.

The reference is the speaker tap (voice/speakers.py), the default sink's monitor: exactly what
goes out, his voice and anything else playing. Both it and the mic are PipeWire streams on the
same graph clock, so once the two are lined up they stay lined up sample for sample. Speex's
echo canceller (libspeexdsp, through ctypes) learns the path from the speakers to the mic and
subtracts it; its preprocessor takes out what is left of the echo. The canceller keeps what it
learned between replies, since the room does not move.

Echo.feed(piece, at) takes a raw mic piece, before the noise filter, and gives back the pieces that
are done, each with the speakers taken out or marked as not cleaned (no tap, no libspeexdsp, not lined
up yet). The mic then marks the block as not cleaned and the gate stays shut for it, as before.
"""

import collections
import ctypes
import ctypes.util
import logging
import threading

import numpy as np

log = logging.getLogger("diablo.echo")

RATE = 16000
FRAME = 160
FILTER_S = 0.35
# The canceller has to be given a sound before the mic brings its echo: it learns what follows the reference and
# can take out nothing that comes ahead of it. So the reference runs this much ahead of where the echo was
# measured, enough when the measurement found a reflection 14 ms after the first sound (2026-12-22), and the
# filter's length covers the room.
LEAD_S = 0.02
# Pieces of the mic that wait for a reference that is not here yet. The tap hands its sound over in bursts of up
# to 60 ms, so one piece in ten came before it at the desk (2026-12-22).
WAIT = 5
# Seconds of the tap kept, enough for a reply's first block to find its reference.
KEEP_S = 8.0
ECHO_STATE = 24
SAMPLING_RATE = 24
SET_DENOISE = 0
SET_AGC = 2
SET_VAD = 4
SET_DEREVERB = 8
SET_ECHO_SUPPRESS = 20
SET_ECHO_SUPPRESS_ACTIVE = 22
ECHO_SUPPRESS_DB = -45
ECHO_SUPPRESS_ACTIVE_DB = -20
ORIGINS = 50
# Lining the mic up with the tap: how much of both is compared, how far either way of where the
# clocks put it the echo is looked for, how sharp its peak must stand out, how quiet the mic and the
# speakers may be, and how often it is checked again while the ears play. Under -46 dB from the speakers 5 of
# 44 looks at the desk found it seconds off, over it none of 39 did (2026-12-22).
ALIGN_S = 1.5
SEARCH_S = 1.5
ALIGN_SHARP = 20.0
# A chime that rang twice fits the mic in two places as well as each other, seconds apart: 10 of 64 replays moved to the
# wrong one, and at the desk it was 2.5 s off (2026-12-22). So a peak this near to where the clocks or the line up in use
# put it is taken over one elsewhere, unless that one is this much higher, and one elsewhere is believed only once it is found
# again in sound that is all new.
NEAR_S = 0.5
HIGHER = 2.0
BAND = (200.0, 3500.0)
ALIGN_MIN_DB = -65.0
ALIGN_FAR_DB = -46.0
RETRY_S = 0.5
CHECK_S = 6.0
MOVE = 16
# The rear speakers play later than the front, so either may be the one a look finds. An echo found up to this much
# later than the one in use is inside the canceller's filter, and an earlier one is as long as the lead covers it.
LATER_S = 0.03
# A crowded box loses mic samples without an overflow: 95 ms in five minutes at a load of 14 (2026-12-22). The clocks
# are too rough to line up by, but when they move this much the line up is checked at once.
SLIP_S = 0.01
# Somebody seems to talk: is it only the speakers, which the canceller let through? This much of the cleaned mic is held
# against the tap, from this far before to this far after its place. His own voice let through was 0.35 to 0.76 like the tap, 24 of
# 26 times 0.4 or more, and other people talking in the room 0.35 at most (2026-12-23).
OWN_S = 0.3
OWN_SEARCH_S = 0.25
OWN_ALIKE = 0.4
# The raw mic tells whether it is out of step because it lost some sound: in this much of it, or less when the gap is newer than
# that, up to this far off, for a peak this sharp where mic and tap are this much alike, less when the tap was let through.
# After a gap they were 0.40 alike or more, one in five 0.2 to 0.3, and for a person in the room 0.19 at most (2026-12-23).
SLID_S = (0.3, 0.2)
SLID_MOST_S = 0.2
SLID_SHARP = 8.0
SLID_ALIKE = (0.3, 0.2)

_LIB = {}


def library():
    """libspeexdsp, or None when this box has none."""
    if "lib" in _LIB:
        return _LIB["lib"]
    lib = None
    for name in (ctypes.util.find_library("speexdsp"), "libspeexdsp.so.1", "libspeexdsp.so"):
        if not name:
            continue
        try:
            lib = ctypes.CDLL(name)
            break
        except OSError:
            continue
    if lib is not None:
        lib.speex_echo_state_init.restype = ctypes.c_void_p
        lib.speex_echo_state_init.argtypes = [ctypes.c_int, ctypes.c_int]
        lib.speex_echo_state_destroy.argtypes = [ctypes.c_void_p]
        lib.speex_echo_state_reset.argtypes = [ctypes.c_void_p]
        lib.speex_echo_ctl.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        lib.speex_echo_cancellation.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        lib.speex_preprocess_state_init.restype = ctypes.c_void_p
        lib.speex_preprocess_state_init.argtypes = [ctypes.c_int, ctypes.c_int]
        lib.speex_preprocess_state_destroy.argtypes = [ctypes.c_void_p]
        lib.speex_preprocess_ctl.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        lib.speex_preprocess_run.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _LIB["lib"] = lib
    return lib


def available():
    return library() is not None


def _pcm(audio):
    return np.ascontiguousarray(np.clip(audio, -1.0, 1.0) * 32767.0, dtype=np.int16)


class Speex:
    """One echo canceller with its residual echo suppressor, fed in FRAME sized steps."""

    def __init__(self, rate=RATE, frame=FRAME, filter_s=FILTER_S, suppress=True):
        lib = library()
        if lib is None:
            raise OSError("libspeexdsp is not installed")
        self.lib, self.frame = lib, frame
        self.state = lib.speex_echo_state_init(frame, int(filter_s * rate))
        value = ctypes.c_int(rate)
        lib.speex_echo_ctl(self.state, SAMPLING_RATE, ctypes.byref(value))
        self.pre = None
        if suppress:
            self.pre = lib.speex_preprocess_state_init(frame, rate)
            for key, number in ((SET_DENOISE, 0), (SET_AGC, 0), (SET_VAD, 0), (SET_DEREVERB, 0),
                                (SET_ECHO_SUPPRESS, ECHO_SUPPRESS_DB),
                                (SET_ECHO_SUPPRESS_ACTIVE, ECHO_SUPPRESS_ACTIVE_DB)):
                value = ctypes.c_int(number)
                lib.speex_preprocess_ctl(self.pre, key, ctypes.byref(value))
            lib.speex_preprocess_ctl(self.pre, ECHO_STATE, ctypes.c_void_p(self.state))
        self._lock = threading.Lock()

    def process(self, mic, ref):
        """The mic with the reference's echo taken out. Both float, the same length, a whole
        number of frames."""
        mic, ref = _pcm(mic), _pcm(ref)
        out = np.empty_like(mic)
        frame = self.frame
        with self._lock:
            for at in range(0, len(mic) - frame + 1, frame):
                near = mic[at:at + frame]
                far = ref[at:at + frame]
                clean = np.empty(frame, dtype=np.int16)
                self.lib.speex_echo_cancellation(self.state, near.ctypes.data, far.ctypes.data, clean.ctypes.data)
                if self.pre is not None:
                    self.lib.speex_preprocess_run(self.pre, clean.ctypes.data)
                out[at:at + frame] = clean
        return out.astype(np.float32) / 32768.0

    def reset(self):
        """Forgets the learned echo path, after the line up moved."""
        with self._lock:
            if self.state is not None:
                self.lib.speex_echo_state_reset(self.state)

    def close(self):
        with self._lock:
            if self.pre is not None:
                self.lib.speex_preprocess_state_destroy(self.pre)
                self.pre = None
            if self.state is not None:
                self.lib.speex_echo_state_destroy(self.state)
                self.state = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


class Reference:
    """The speaker tap's samples, counted from when the tap opened, and an estimate of the
    monotonic time of sample 0. A block's stamp is when it arrived, so its last sample is taken
    to be at that stamp; the median over the last blocks irons out how late each read was."""

    def __init__(self, keep_s=KEEP_S, rate=RATE):
        self.rate = rate
        self.size = int(keep_s * rate)
        self._lock = threading.Lock()
        self.restart()

    def restart(self):
        with self._lock:
            self.ring = np.zeros(self.size, dtype=np.float32)
            self.count = 0
            self.origins = collections.deque(maxlen=ORIGINS)
            self.epoch = getattr(self, "epoch", 0) + 1

    def feed(self, block, stamp):
        block = np.asarray(block, dtype=np.float32)
        with self._lock:
            n = len(block)
            if n >= self.size:
                block, n = block[-self.size:], self.size
            at = self.count % self.size
            first = min(n, self.size - at)
            self.ring[at:at + first] = block[:first]
            self.ring[:n - first] = block[first:]
            self.count += len(block)
            self.origins.append(stamp - self.count / self.rate)

    def origin(self):
        with self._lock:
            return float(np.median(self.origins)) if self.origins else None

    def take(self, start, n):
        """Samples start..start+n, or None when they are not all in hand."""
        with self._lock:
            if start < 0 or start + n > self.count or start < self.count - self.size:
                return None
            at = start % self.size
            first = min(n, self.size - at)
            return np.concatenate([self.ring[at:at + first], self.ring[:n - first]])


REFERENCE = Reference()


def _near(shift, likely, rate):
    return np.any([np.abs(shift - place) <= NEAR_S * rate for place in likely], axis=0)


def lag(near, far, search, rate=RATE, likely=()):
    """Where near sits in far, by GCC-PHAT over the speech band: the shift s with near[i] lined
    up on far[i + s], and how sharply it stands out. far is near's length plus 2 * search, and likely the shifts it
    should be near to."""
    n = len(far)
    size = 1 << int(np.ceil(np.log2(2 * n)))
    cross = np.fft.rfft(far, size) * np.conj(np.fft.rfft(near, size))
    freqs = np.fft.rfftfreq(size, 1.0 / rate)
    cross = cross / (np.abs(cross) + 1e-12) * ((freqs > BAND[0]) & (freqs < BAND[1]))
    corr = np.fft.irfft(cross, size)[:2 * search + 1]
    best = int(np.argmax(corr))
    spread = float(np.median(np.abs(corr))) + 1e-12
    if likely:
        close = np.where(_near(np.arange(len(corr)), likely, rate), corr, 0.0)
        nearest = int(np.argmax(close))
        if close[nearest] >= max(corr[best] / HIGHER, ALIGN_SHARP * spread):
            best = nearest
    return best, float(corr[best]) / spread


def alike(near, far, rate=RATE):
    """How much of near is far over the speech band, from 0 to 1, for every place near has in the longer far."""
    size = 1 << int(np.ceil(np.log2(len(near) + len(far))))
    freqs = np.fft.rfftfreq(size, 1.0 / rate)
    band = (freqs > BAND[0]) & (freqs < BAND[1])
    near, far = (np.fft.irfft(np.fft.rfft(sound, size) * band, size)[:len(sound)] for sound in (near, far))
    places = len(far) - len(near) + 1
    fits = np.fft.irfft(np.fft.rfft(far, size) * np.conj(np.fft.rfft(near, size)), size)[:places]
    power = np.concatenate([[0.0], np.cumsum(far ** 2)])
    return np.abs(fits) / (np.sqrt(np.maximum(power[len(near):] - power[:places], 0.0) * np.sum(near ** 2)) + 1e-6)


class Echo:
    """Cleans the mic against a Reference. Feed every mic piece in order, active or not, so the
    two streams stay counted; only active pieces are cleaned.

    The two are lined up by measuring, not by the clocks: on the desk box the stamps put the tap
    780 ms off (2026-12-11), which leaves nothing cancelled. While the ears play, a worker
    thread finds the echo of the tap in the mic (GCC-PHAT over ALIGN_S of both, around where the
    stamps say it should be) and the reference is then taken LEAD_S ahead of its echo. Both are
    PipeWire streams on one clock, so the line holds by counting samples; it is checked again
    when a sound starts, when the clocks moved and every CHECK_S of playing. Until the first line
    up, nothing is cleaned and the gate stays shut. A mic overflow or a reopened tap starts over."""

    def __init__(self, reference=None, lead_s=LEAD_S, rate=RATE, canceller=None, worker=True):
        self.reference = REFERENCE if reference is None else reference
        self.mic = Reference(keep_s=KEEP_S, rate=rate)
        self.lead_s = lead_s
        self.rate = rate
        self.canceller = canceller
        self.offset = None
        self.seen = None
        self.epoch = self.reference.epoch
        self.active_s = 0.0
        self.checked_at = None
        self.clocks = None
        self.tried_at = self.again_until = -1e9
        self._held = collections.deque()
        self._playing = self._dropped = False
        self._wake = threading.Event()
        self._busy = False
        self._lining = threading.Lock()
        if worker:
            threading.Thread(target=self._work, name="echo-align", daemon=True).start()

    @property
    def count(self):
        return self.mic.count

    def lost(self):
        """Mic samples went missing: line the streams up again."""
        with self._lining:
            self.offset = self.seen = None
            self.mic.restart()

    def drop(self):
        """Throws the waiting pieces away with the next one that comes, so no thread touches them but the mic's."""
        self._dropped = True

    def feed(self, piece, at, active=True, came=None):
        """Takes a mic piece, at when its last sample was captured, and gives back the pieces that are done, oldest
        first: each piece, whether the speakers were taken out of it, and when it came. A piece whose reference is not
        here yet waits for it, for as long as WAIT more pieces take."""
        if self._dropped:
            self._dropped = False
            self._held.clear()
        first = self.mic.count
        self.mic.feed(piece, at)
        active = active and not len(piece) % FRAME
        if active:
            self._look(len(piece))
        self._playing = active
        self._held.append((first, piece, active, at if came is None else came))
        done = []
        while self._held:
            first, piece, active, came = self._held[0]
            late = active and self.offset is not None and first + self.offset + len(piece) > self.reference.count
            if late and len(self._held) <= WAIT:
                break
            self._held.popleft()
            clean = self._take_out(first, piece) if active else None
            done.append((piece, False, came) if clean is None else (clean, True, came))
        return done

    def _look(self, n):
        """Asks for a line up when one is due."""
        self.active_s += n / self.rate
        if self.epoch != self.reference.epoch:
            self.offset, self.seen, self.epoch = None, None, self.reference.epoch
        if not self._playing:
            self.checked_at = None
        if self.active_s - self.tried_at < RETRY_S or self._busy:
            return
        self.tried_at = self.active_s
        if self._slipped():
            # The first looks still hear mostly what came before the gap.
            self.again_until = self.active_s + ALIGN_S
        checked = self.checked_at
        due = self.offset is None or checked is None or self.active_s - checked >= CHECK_S
        if due or self.active_s <= self.again_until:
            self._wake.set()

    def _slipped(self):
        """Whether the two streams' clocks moved apart since the last time, as when mic samples went missing."""
        now, then = self._clocks(), self.clocks
        if now is None or (then is not None and abs(now - then) <= SLIP_S):
            return False
        self.clocks = now
        return then is not None

    def _clocks(self):
        """How far the mic's count is from the tap's by their stamps, in seconds."""
        mic, ref = self.mic.origin(), self.reference.origin()
        return None if mic is None or ref is None else mic - ref

    def own(self, heard):
        """Whether heard, the last of the cleaned mic, is mostly the speakers: the canceller lets them through when the mic
        has just lost some sound, or while it learns a room. Lines the two up again at once when they are out of step."""
        used, heard = self.offset, heard[-int(OWN_S * self.rate):]
        if used is None or not len(heard):
            return False
        far, _ = self._around(used, len(heard), int(OWN_SEARCH_S * self.rate))
        if far is None:
            return False
        through = float(np.max(alike(heard, far, self.rate))) >= OWN_ALIKE
        slid = any(self._slid(used, int(span_s * self.rate), SLID_ALIKE[through]) for span_s in SLID_S)
        return slid or through

    def _around(self, used, span, search):
        """The tap from search before to search after where the last span samples of the mic have their place, and where those
        end: a little before the newest when the tap is not that far yet. The tap is None while the speakers are too quiet."""
        place = used - int(round(self.lead_s * self.rate)) - search
        end = min(self.mic.count, self.reference.count - place - 2 * search)
        far = self.reference.take(end - span + place, span + 2 * search)
        return (None if far is None or _db(far) < ALIGN_FAR_DB else far), end

    def _slid(self, used, span, least):
        rate, search, epoch = self.rate, int(SLID_MOST_S * self.rate), self.mic.epoch
        far, end = self._around(used, span, search)
        near = None if far is None else self.mic.take(end - span, span)
        if near is None or _db(near) < ALIGN_MIN_DB:
            return False
        shift, sharp = lag(near, far, search, rate)
        offset, give = used + shift - search, int(0.002 * rate)
        if sharp < SLID_SHARP or np.max(alike(near, far, rate)[max(0, shift - give):shift + give + 1]) < least:
            return False
        with self._lining:
            if self.offset != used or self.mic.epoch != epoch or self._covers(offset):
                return False
            self.offset, self.seen = offset, None
        log.info("the mic lost %.0f ms, lined up again", (offset - used) * 1000 / rate)
        return True

    def _take_out(self, first, piece):
        """piece, the mic from sample first, with the speakers taken out, or None when it could not be cleaned."""
        offset = self.offset
        if offset is None:
            return None
        ref = self.reference.take(first + offset, len(piece))
        canceller = self._canceller() if ref is not None else None
        return None if canceller is None else canceller.process(piece, ref)

    def _canceller(self):
        if self.canceller is None:
            try:
                self.canceller = Speex(rate=self.rate)
            except OSError as error:
                log.warning("no echo canceller, the ears stay shut while they talk: %s", error)
                self.canceller = False
        return self.canceller or None

    def _work(self):
        while True:
            self._wake.wait()
            self._wake.clear()
            self._busy = True
            try:
                self.align()
            except Exception:
                log.exception("lining the mic up with the speakers failed")
            finally:
                self._busy = False

    def align(self):
        """Measures where the speakers' sound sits in the mic and lines the two up. True when it
        found it."""
        rate, epoch = self.rate, self.reference.epoch
        span, search = int(ALIGN_S * rate), int(SEARCH_S * rate)
        end = self.mic.count
        near = self.mic.take(end - span, span)
        clocks = self._clocks()
        if near is None or clocks is None:
            return False
        guess, lead = int(round(clocks * rate)), int(round(self.lead_s * rate))
        start = end - span + guess - search
        if start + span + 2 * search > self.reference.count:
            start = self.reference.count - span - 2 * search
        far = self.reference.take(start, span + 2 * search)
        if far is None or _db(far) < ALIGN_FAR_DB or _db(near) < ALIGN_MIN_DB:
            return False
        used = self.offset
        likely = [place + end - span - start for place in ([guess] if used is None else [guess, used - lead])]
        shift, sharp = lag(near, far, search, rate, likely)
        if sharp < ALIGN_SHARP or epoch != self.reference.epoch:
            return False
        offset = start + shift - (end - span) + lead
        # A first line up, or one that moved, must be found twice in a row before it is used, RETRY_S apart so a third
        # of what the second look hears is new, and all of it for one far from where it should be. That takes some looks
        # in a row, which may each find another of the speakers.
        seen, near_by = self.seen, _near(shift, likely, rate)
        if seen is None or end < seen[1] or abs(offset - seen[0]) > (MOVE if near_by else LATER_S * rate):
            seen = offset, end
        self.seen = seen
        moved = not self._covers(offset)
        if moved and end - seen[1] < (1 if near_by else span):
            self.checked_at = None
            return False
        self.checked_at = self.active_s
        if moved:
            log.info("mic lined up with the speakers, %+.0f ms from the clocks (sharpness %.0f)",
                     (offset - lead - guess) * 1000 / rate, sharp)
            if self.offset is not None and self.canceller and abs(offset - self.offset) > SLID_MOST_S * rate:
                self.canceller.reset()
            self.offset = offset
        return True

    def _covers(self, offset):
        """Whether the line up in use takes out an echo that asks for this one."""
        if self.offset is None:
            return False
        return -LATER_S * self.rate <= offset - self.offset <= self.lead_s * self.rate - MOVE


def _db(audio):
    return 10.0 * np.log10(float(np.mean(np.square(audio))) + 1e-12)


def level_db(blocks):
    """The loudest 80 ms in blocks, in dB of full scale."""
    loudest = max((float(np.mean(np.square(b))) for b in blocks if len(b)), default=0.0)
    return 10.0 * np.log10(loudest + 1e-12)

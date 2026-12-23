"""A line with words in another language, said as one voice going on instead of clips glued together.

Cartesia takes one language per request (hub/pronunciation.py), so a reply with a Japanese name
in it used to be cut into runs, each its own request, played end to end. Measured on 2026-12-09
(docs/speech-switch.md): every switch held 140 to 210 ms of silence, the lead and tail each clip
is synthesised with, where one request of the same sentence leaves 0 to 80 ms between words; and
each short English piece was said as a whole utterance, stretched and falling like a sentence end
("The" alone took 355 ms against 160 ms inside the sentence).

`speak` now says the whole line in the reply language in one request, each foreign run written in
Latin letters in its place (`stand_in`, romaji for kana), so the rhythm, the pitch and the pauses
are those of one sentence. The foreign runs are synthesised on their own, trimmed to their sound,
and dropped into the slot their stand-in held, found from the word times, with the cut moved to
the quietest frame near each edge and a short crossfade on both sides. When that cannot be done
(a run with kanji, a stand-in glued to an English word, word times that do not line up) the runs
are synthesised one by one as before, but trimmed at every inner edge and joined with a short gap
and a crossfade.

Foreign clips are kept on disk once trimmed (`Clips`), keyed by text, language and voice, so a
word said before is not asked for again.
"""

import array
import base64
import hashlib
import json
import logging
import math
import os
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import romaji

log = logging.getLogger("diablo.tts")

RATE = 24000
FLOOR_DB = -45.0
FRAME_S = 0.005
KEEP_S = 0.015
GAP_S = 0.02
FADE_S = 0.008
REACH_S = 0.06
LEAN_S = 0.02
BLEND_S = 0.03
DIP_DB = 12.0
CACHE_CHARS = 40
CACHE_BYTES = 32 * 1024 * 1024
CACHE_FORMAT = 1

_LATIN = re.compile(r"[^\W\d_]")


class Refused(Exception):
    """The voice will not say this language."""


def cartesia_events(lines):
    """PCM and word timestamps out of Cartesia's /tts/sse stream: (pcm bytes, [(word, start,
    end)]). Raises ValueError on an error event or a stream that never said it was done."""
    pcm, words, done = bytearray(), [], False
    for line in lines:
        if not line or not line.startswith("data:"):
            continue
        event = json.loads(line[5:])
        kind = event.get("type")
        if kind == "chunk" and event.get("data"):
            pcm += base64.b64decode(event["data"])
        elif kind == "timestamps":
            stamps = event.get("word_timestamps") or {}
            words += list(zip(stamps.get("words") or [], stamps.get("start") or [], stamps.get("end") or []))
        elif kind == "done":
            done = True
        elif kind == "error":
            raise ValueError(str(event.get("error") or event.get("title") or "speech failed"))
    if not done or not pcm:
        raise ValueError("the speech stream ended early")
    return bytes(pcm), [(str(w), float(a), float(b)) for w, a, b in words]


def cartesia_sounds(lines):
    """The sound of the same stream, piece by piece as it comes, for a line that needs no joining."""
    done = False
    for line in lines:
        if not line or not line.startswith("data:"):
            continue
        event = json.loads(line[5:])
        kind = event.get("type")
        if kind == "chunk" and event.get("data"):
            yield base64.b64decode(event["data"])
        elif kind == "done":
            done = True
        elif kind == "error":
            raise ValueError(str(event.get("error") or event.get("title") or "speech failed"))
    if not done:
        raise ValueError("the speech stream ended early")


def _samples(pcm):
    out = array.array("h")
    out.frombytes(bytes(pcm[:len(pcm) - len(pcm) % 2]))
    if sys.byteorder == "big":
        out.byteswap()
    return out


def _bytes(samples):
    if sys.byteorder == "big":
        samples = array.array("h", samples)
        samples.byteswap()
    return samples.tobytes()


def _levels(samples, rate):
    """Mean square of every FRAME_S frame, and the frame length in samples."""
    size = max(1, int(rate * FRAME_S))
    levels = []
    for at in range(0, len(samples), size):
        frame = samples[at:at + size]
        levels.append(math.sumprod(frame, frame) / len(frame))
    return levels, size


def _floor():
    return (32768 * 10 ** (FLOOR_DB / 20)) ** 2


def edges(pcm, rate=RATE):
    """(lead, tail) seconds of silence at each end of the clip, below FLOOR_DB."""
    levels, size = _levels(_samples(pcm), rate)
    loud = [i for i, level in enumerate(levels) if level > _floor()]
    total = len(pcm) // 2 / rate
    if not loud:
        return total, 0.0
    return loud[0] * size / rate, max(0.0, total - (loud[-1] + 1) * size / rate)


def trimmed(pcm, rate=RATE, head=True, tail=True):
    """(pcm, seconds cut from the head): the clip with its silent ends cut to KEEP_S. A clip with
    no sound above the floor is left as it is."""
    samples = _samples(pcm)
    levels, size = _levels(samples, rate)
    loud = [i for i, level in enumerate(levels) if level > _floor()]
    if not loud:
        return bytes(pcm[:len(samples) * 2]), 0.0
    keep = int(KEEP_S * rate)
    start = max(0, loud[0] * size - keep) if head else 0
    end = min(len(samples), (loud[-1] + 1) * size + keep) if tail else len(samples)
    return _bytes(samples[start:end]), start / rate


def joined(parts, rate=RATE, gap=0.0, fades=None):
    """(pcm, start of each part in seconds): the parts end to end, each seam crossfaded over
    FADE_S (or fades[i] for the seam before part i + 1), with `gap` seconds of silence between
    them when given."""
    out = array.array("h")
    starts = []
    silence = int(gap * rate)
    for index, part in enumerate(parts):
        samples = _samples(part)
        fade = max(1, int((fades[index - 1] if fades and index else FADE_S) * rate))
        if index and silence:
            n = min(fade, len(out))
            for i in range(n):
                out[len(out) - n + i] = round(out[len(out) - n + i] * (n - i) / (n + 1))
            out.extend(array.array("h", bytes(2 * silence)))
            samples = array.array("h", samples)
            for i in range(min(fade, len(samples))):
                samples[i] = round(samples[i] * (i + 1) / (fade + 1))
        n = min(fade, len(out), len(samples)) if index and not silence else 0
        start = len(out) - n
        for i in range(n):
            weight = (i + 1) / (n + 1)
            mixed = round(out[start + i] * (1 - weight) + samples[i] * weight)
            out[start + i] = max(-32768, min(32767, mixed))
        out.extend(samples[n:])
        starts.append(start / rate)
    return _bytes(out), starts


def stand_in(run):
    """The run in Latin letters for the reply language to say in its place, or None. Kana goes to
    romaji; a listed word in Latin script is itself."""
    spelled = romaji.from_kana(run)
    if spelled is None or not _LATIN.search(spelled) or not all(c.isascii() or c.isalpha() for c in spelled):
        return None
    return spelled


def _glued(text):
    """Whether text, the part of a neighbour that shares a word with a stand-in, holds a letter or
    digit: a comma, a quote or a bracket can go with the stand-in; the s of "sakura's" cannot."""
    return any(c.isalnum() for c in text)


def plan(runs, base):
    """(transcript, slots) for saying the runs as one request in the base language, every foreign
    run written by its stand-in; a slot is (first token, end token, run index) of
    transcript.split(). None when a foreign run has no stand-in or shares a word with letters of a
    neighbour, since cutting that word out would take part of the English with it."""
    text, spans = "", []
    for index, (code, run) in enumerate(runs):
        if code == base:
            text += run
            continue
        word = stand_in(run.strip())
        if word is None:
            return None
        lead = run[:len(run) - len(run.lstrip())]
        tail = run[len(run.rstrip()):]
        before = text.split()[-1] if text and not text[-1].isspace() and not lead else ""
        after = runs[index + 1][1] if index + 1 < len(runs) and not tail else ""
        after = after.split()[0] if after[:1] and not after[:1].isspace() else ""
        if _glued(before) or _glued(after):
            return None
        start = len(text + lead)
        text += lead + word + tail
        spans.append((start, start + len(word), index))
    words = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
    slots = []
    for start, end, index in spans:
        covered = [i for i, (a, b) in enumerate(words) if a < end and b > start]
        slots.append((covered[0], covered[-1] + 1, index))
    return text, slots


def _letters(word):
    return "".join(c for c in str(word).casefold() if c.isalnum())


def lined_up(tokens, words, slots):
    """The word times match the transcript: as many, and the stand-ins' own words spelled alike."""
    if not words or len(words) != len(tokens):
        return False
    return all(_letters(words[i][0]) == _letters(tokens[i]) for first, end, _ in slots for i in range(first, end))


def spliced(base, words, slots, rate=RATE):
    """(pcm, words): the base clip with each slot's words replaced by its clip. slots are
    (first token, end token, clip pcm, label tokens). A cut sits in the pause before or after the
    stand-in when there is one within REACH_S of its word time; where the words run together it
    sits LEAN_S inside the stand-in, so the English words on either side stay whole, and the seam
    is crossfaded over BLEND_S."""
    samples = _samples(base)
    levels, size = _levels(samples, rate)
    total = len(samples) / rate
    dip = 10 ** (DIP_DB / 10)

    def frame(t):
        return min(len(levels) - 1, max(0, int(t * rate) // size))

    def quiet(lo, hi):
        lo_i, hi_i = frame(lo), frame(hi)
        if hi_i < lo_i:
            return None
        best = min(range(lo_i, hi_i + 1), key=lambda i: (levels[i], abs(i - (lo_i + hi_i) / 2)))
        around = max(levels[frame(lo - REACH_S):frame(hi + REACH_S) + 1])
        if levels[best] <= _floor() or levels[best] * dip <= around:
            return min(len(samples), best * size + size // 2)
        return None

    def cut(gap, lo, hi, fallback):
        """The pause between the two words' times first, then the wider window, then fallback."""
        found = quiet(max(lo, gap[0] - FRAME_S), min(hi, gap[1] + FRAME_S))
        if found is None:
            found = quiet(lo, hi)
        if found is not None:
            return found, FADE_S
        return min(len(samples), max(0, int(fallback * rate))), BLEND_S

    def middle(i):
        return (words[i][1] + words[i][2]) / 2

    parts, kinds, fades, at, taken = [], [], [], 0, 0
    for first, end, clip, label in slots:
        start, stop = words[first][1], words[end - 1][2]
        own = (start + stop) / 2
        before = words[first - 1][2] if first else 0.0
        after = words[end][1] if end < len(words) else total
        left, left_fade = cut((min(before, start), start), max(middle(first - 1) if first else 0.0, start - REACH_S),
                              min(own, start + REACH_S), min(own, start + LEAN_S))
        right, right_fade = cut((stop, max(after, stop)), max(own, stop - REACH_S),
                                min(middle(end) if end < len(words) else total, stop + REACH_S), max(own, stop - LEAN_S))
        left = max(left, at)
        if right <= left:
            return None
        parts += [_bytes(samples[at:left]), clip]
        kinds += [("base", at, taken, first), ("clip", label)]
        fades += [left_fade, right_fade]
        at, taken = right, end
    parts.append(_bytes(samples[at:]))
    kinds.append(("base", at, taken, len(words)))
    pcm, starts = joined(parts, rate, fades=fades)
    out_words = []
    for kind, part, begin in zip(kinds, parts, starts):
        if kind[0] == "base":
            shift = begin - kind[1] / rate
            out_words += [(w, a + shift, b + shift) for w, a, b in words[kind[2]:kind[3]]]
        else:
            length = len(part) / 2 / rate
            weights = [max(1, len(token)) for token in kind[1]]
            spent = 0
            for token, weight in zip(kind[1], weights):
                a = begin + length * spent / sum(weights)
                spent += weight
                out_words.append((token, a, begin + length * spent / sum(weights)))
    return pcm, out_words


class Clips:
    """Trimmed foreign clips on disk, oldest used dropped first once past `cap` bytes. A broken
    or unwritable cache only costs a request."""

    def __init__(self, root=None, cap=CACHE_BYTES):
        if root is None:
            base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
            root = Path(base) / "diablo" / "speech-clips"
        self.root = Path(root)
        self.cap = cap
        self._lock = threading.Lock()

    @staticmethod
    def key(transcript, language, voice):
        parts = {"format": CACHE_FORMAT, "floor": FLOOR_DB, "keep": KEEP_S, "transcript": transcript,
                 "language": language, "voice": voice}
        return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def get(self, key):
        path = self.root / f"{key}.pcm"
        try:
            pcm = path.read_bytes()
            words = [tuple(w) for w in json.loads((self.root / f"{key}.json").read_text(encoding="utf-8"))]
            os.utime(path)
        except (OSError, ValueError, TypeError):
            return None
        return pcm, words

    def put(self, key, pcm, words):
        with self._lock:
            try:
                self.root.mkdir(parents=True, exist_ok=True)
                for suffix, data in ((".json", json.dumps(words, ensure_ascii=False).encode()), (".pcm", pcm)):
                    temp = self.root / f".{key}{suffix}.tmp"
                    temp.write_bytes(data)
                    os.replace(temp, self.root / f"{key}{suffix}")
                self._prune()
            except OSError as error:
                log.warning("speech clip not cached: %s", error)

    def _prune(self):
        files = []
        for path in self.root.glob("*.pcm"):
            try:
                stat = path.stat()
            except OSError:
                continue
            files.append((stat.st_mtime, stat.st_size, path))
        used = sum(size for _, size, _ in files)
        if used <= self.cap:
            return
        for _, size, path in sorted(files):
            path.unlink(missing_ok=True)
            path.with_suffix(".json").unlink(missing_ok=True)
            used -= size
            if used <= self.cap * 0.8:
                break


_clips = {}


def clips():
    """The cache for this process, None when DIABLO_SPEECH_CACHE is off; a path there moves it."""
    where = os.environ.get("DIABLO_SPEECH_CACHE", "")
    if where.lower() in ("off", "0", "no", "false"):
        return None
    if where not in _clips:
        _clips[where] = Clips(Path(where).expanduser() if where else None)
    return _clips[where]


def speak(runs, base, fetch, voice=None, cache=None):
    """(pcm, words) of the runs said as one line. runs are [(language, text)] as
    pronunciation.spoken gives them, spaces kept; fetch(transcript, language) gives (pcm, words)
    at RATE and raises Refused when the voice will not take that language. voice is anything that
    names the voice and its settings, for the cache key."""
    runs = [(code, run) for code, run in runs if run.strip()]
    if not runs:
        raise ValueError("nothing to say")
    if len(runs) == 1:
        code, run = runs[0]
        try:
            return fetch(run.strip(), code)
        except Refused:
            if code == base:
                raise
            log.warning("the voice refused %s, said in %s", code, base)
            return fetch(run.strip(), base)

    def clip(index):
        code, run = runs[index]
        transcript = run.strip()
        key = Clips.key(transcript, code, voice) if cache is not None and len(transcript) <= CACHE_CHARS else None
        if key is not None:
            found = cache.get(key)
            if found is not None:
                log.info("speech clip from the cache: %s %r", code, transcript)
                return found
        try:
            pcm, words = fetch(transcript, code)
        except Refused:
            log.warning("the voice refused %s for %r", code, transcript)
            return None
        except Exception as error:
            if getattr(error, "credits", False):
                raise
            log.exception("the %s clip for %r failed, saying it in %s", code, transcript, base)
            return None
        pcm, cut = trimmed(pcm)
        words = [(w, max(0.0, a - cut), max(0.0, b - cut)) for w, a, b in words]
        if key is not None:
            cache.put(key, pcm, words)
        return pcm, words

    planned = plan(runs, base)
    foreign = [i for i, (code, _) in enumerate(runs) if code != base]

    def own(index):
        return fetch(runs[index][1].strip(), base)

    with ThreadPoolExecutor(max_workers=min(len(runs), 4)) as pool:
        ahead = {i: pool.submit(clip, i) for i in foreign}
        whole = pool.submit(fetch, planned[0].strip(), base) if planned else None
        rest = {} if planned else {i: pool.submit(own, i) for i in range(len(runs)) if i not in ahead}
        made = {i: future.result() for i, future in ahead.items()}
        said = whole.result() if whole else None
        rest = {i: future.result() for i, future in rest.items()}
    if said is not None:
        transcript, slots = planned
        tokens = transcript.split()
        pcm, words = said
        if not lined_up(tokens, words, slots):
            log.info("%d word times for %d tokens, joining the runs instead", len(words), len(tokens))
        else:
            fills = [(first, end, made[index][0], tokens[first:end]) for first, end, index in slots if made[index]]
            out = spliced(pcm, words, fills) if fills else (pcm, words)
            if out is not None:
                return out
            log.info("the cuts around the foreign words crossed, joining the runs instead")
    missing = [i for i in range(len(runs)) if i not in rest and made.get(i) is None]
    if missing:
        with ThreadPoolExecutor(max_workers=min(len(missing), 3)) as pool:
            rest.update(zip(missing, pool.map(own, missing)))
    pieces = [made[i] if made.get(i) is not None else rest[i] for i in range(len(runs))]
    parts, shifts = [], []
    for index, (pcm, words) in enumerate(pieces):
        cut_pcm, cut = trimmed(pcm, head=index > 0, tail=index < len(pieces) - 1)
        parts.append(cut_pcm)
        shifts.append((words, cut))
    pcm, starts = joined(parts, gap=GAP_S)
    out_words = []
    for (words, cut), begin in zip(shifts, starts):
        out_words += [(w, a - cut + begin, b - cut + begin) for w, a, b in words]
    return pcm, out_words

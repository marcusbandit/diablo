"""How the owner says "stop" and "no", so that one of them alone is told from somebody else's.

A word alone is over in a third of a second, and a voiceprint of so little says more about the word than about who said
it. So the word is taken out of it: what the short words of strangers have in common is subtracted, and what is left is
held against the owner's print, by both voice models (voice.py). Once he has said the word FEWEST times it is held
against those as well, for TAKEN of the score (docs/ears.md, Talking over him). The bars are set
so that strangers get over them no more often than over the one bar on the plain voiceprint there was before.

Only the voiceprint of a word is kept, 704 numbers with when it came, never the sound, and only on this box. The takes come
from two places: the recordings the ears keep anyway, when one opens with the word alone before a pause and the talk after
it is surely the owner's, and a short step the owner starts under Your voice (teach.py). forget() drops them all, and
nothing said before that moment is learned again.

strangers.npz holds two means and no print of anybody: words is the mean print of the "no" and "stop" of the people in
Speech Commands (Google, CC BY 4.0), voices that of the readers of LibriSpeech (CC BY 4.0), of both models end to end.
"""

import collections
import contextlib
import functools
import logging
import os
import re
import threading
import time
import wave
import zipfile
from pathlib import Path

import numpy as np

from . import voice, words
from .talkover import FRAME, OTHER, SPEECH_PROB, SURE, VOICE_S, pieces, wanted, whose

log = logging.getLogger("diablo.talkover")

WORDS = ("stop", "no", "nej")
FEWEST = 3
MOST = 20
BAR = 0.225
TAUGHT_BAR = {"stop": 0.195}
TAKEN = 0.4
SIZES = 512, 192
SAME = 0.95
TAKE_S = (0.13, 0.8)
AFTER_S = 1.0
HEARD_S = 6.0
WRITTEN_S = 10.0
STRANGERS = Path(__file__).with_name("strangers.npz")
OPENS = re.compile(rf"\W*({'|'.join(WORDS)})\b", re.I)
_lock = threading.RLock()
_on = {"settings": None, "caught": False}


def path():
    return voice.FOLDER / "words.npz"


def word_of(text):
    """The word of WORDS that is all there is in the text, said once or again and again, or None."""
    said = set(words.plain(text))
    return next(iter(said)) if len(said) == 1 and said <= set(WORDS) else None


def _unit(vectors):
    """The part of each model at unit length by itself."""
    parts = np.split(vectors, np.cumsum(SIZES)[:-1], axis=-1)
    return np.concatenate([part / (np.linalg.norm(part, axis=-1, keepdims=True) + 1e-9) for part in parts], axis=-1)


def print_of(clip):
    """The voiceprint of a word, of both models end to end, or None when it is too short."""
    found = [voice.embed(clip, name) for name in voice.MODELS]
    return None if any(each is None for each in found) else np.concatenate(found)


@functools.cache
def _strangers():
    with np.load(STRANGERS) as held:
        return held["words"].astype(np.float32), held["voices"].astype(np.float32)


class Kept:
    """The takes on file: word, when and print of each, the moment of the last forget, and up to when the recordings
    of each kind have been gone through. OSError when the file is there and the disk does not give it."""

    def __init__(self, afresh=False):
        self.word, self.at, self.prints = [], [], np.zeros((0, sum(SIZES)), dtype=np.float32)
        self.since, self.upto = 0.0, {"turns": 0.0, "dictations": 0.0}
        if afresh:
            self.clear()
            return
        try:
            with np.load(path()) as held:
                self.word, self.at, self.prints = held["word"].tolist(), held["at"].tolist(), held["prints"].astype(np.float32)
                self.since = float(held["since"])
                self.upto = {kind: float(held[kind]) for kind in self.upto}
        except FileNotFoundError:
            pass
        except (EOFError, ValueError, KeyError, zipfile.BadZipFile) as error:
            log.warning("how he says stop and no could not be read, so it starts over from here: %s", error)
            self.clear()
            with contextlib.suppress(OSError):
                self.save()

    def clear(self):
        """Nothing said until now is learned again."""
        self.word, self.at, self.prints, self.since = [], [], np.zeros((0, sum(SIZES)), dtype=np.float32), time.time()
        self.upto = dict.fromkeys(self.upto, self.since)

    def save(self):
        voice.FOLDER.mkdir(parents=True, exist_ok=True)
        fresh = path().with_suffix(".new.npz")
        with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
            np.savez(out, word=np.array(self.word, dtype="U8"), at=np.array(self.at, dtype=np.float64), prints=self.prints.astype(np.float16),
                     since=self.since, **self.upto)
        os.replace(fresh, path())
        _print.cache_clear()

    def of(self, word):
        return self.prints[[n for n, each in enumerate(self.word) if each == word]]

    def add(self, word, found, at):
        """Takes one more print of the word, unless it came before the last forget or is one there already. The newest MOST stay."""
        if at <= self.since or (len(self.word) and float((self.of(word) @ found).max(initial=-1.0)) > SAME * len(SIZES)):
            return False
        self.word, self.at, self.prints = [*self.word, word], [*self.at, at], np.concatenate([self.prints, found[None].astype(np.float32)])
        mine = sorted((n for n, each in enumerate(self.word) if each == word), key=lambda n: self.at[n])
        stay = [n for n in range(len(self.word)) if n not in mine[:-MOST]]
        self.word, self.at, self.prints = [self.word[n] for n in stay], [self.at[n] for n in stay], self.prints[stay]
        return True


def add(word, prints, at):
    """Takes the prints of the word said at that moment. How many were new."""
    with _lock:
        kept = Kept()
        new = sum(kept.add(word, found, at + n / 1000) for n, found in enumerate(prints))
        if new:
            kept.save()
    return new


def forget():
    """Drops every take, and nothing said until now is learned again."""
    with _lock:
        Kept(afresh=True).save()


def summary():
    """What he has learned, for the page, or None when it cannot be read just now."""
    try:
        with _lock:
            kept = Kept()
    except OSError as error:
        log.warning("how he says stop and no could not be read: %s", error)
        return None
    return {"fewest": FEWEST, "words": {word: kept.word.count(word) for word in WORDS}}


def _his(word=None):
    """What a word of his is held against, with his takes of it, or for None without any, as when they cannot be read."""
    with _lock:
        try:
            return _print(word)
        except OSError as error:
            log.warning("a word is judged without how he says it: %s", error)
            return _print(None)


@functools.cache
def _print(word):
    return against(np.concatenate([voice.his(name) for name in voice.MODELS]), Kept().of(word) if word else (), word)


def against(mine, found=(), word=None):
    """What the print of a word is held against: the owner's own print, and with FEWEST takes of that word or more their
    mean for TAKEN of it, all of them without what strangers have in common, so long that 1.0 is just over the bar."""
    said, voices = _strangers()
    his, bar = _unit(mine - voices), BAR
    if len(found) >= FEWEST:
        his, bar = (1 - TAKEN) * his + TAKEN * _unit(_unit(found).mean(axis=0) - said), TAUGHT_BAR.get(word, BAR)
    return (his / (bar * len(SIZES))).astype(np.float32)


def is_his(found, his):
    return score(found, his) >= 1.0


def score(found, his):
    return float(_unit(found - _strangers()[0]) @ his)


def known(text, clip):
    """Whether the word in clip, one like "stop" alone, sounds as the owner says it, or None when it cannot be told."""
    found = print_of(clip) if voice.ready() else None
    return None if found is None else is_his(found, _his(word_of(text)))


def speech_of(audio, vad):
    """The audio in chunks, each with whether it is speech, as the watch on a reply sees it."""
    vad.reset()
    chunks = [audio[n:n + FRAME] for n in range(0, len(audio) - FRAME + 1, FRAME)]
    return [(chunk, vad.prob(chunk) >= SPEECH_PROB) for chunk in chunks]


def opening(audio, vad):
    """The first word of a recording as (its speech, the speech after it), when it stands alone before a pause, else None."""
    heard = pieces(speech_of(np.asarray(audio, dtype=np.float32), vad))
    while heard and heard[0].spoken_s < TAKE_S[0]:
        heard = heard[1:]
    if not heard or heard[0].begin == 0 or heard[0].spoken_s > TAKE_S[1] or (len(heard) > 1 and not heard[1].paused):
        return None
    after = heard[1:] if sum(piece.spoken_s for piece in heard[1:]) >= AFTER_S else []
    return heard[0].voiced, np.concatenate([piece.voiced for piece in after]) if after else None


def his_opening(audio, vad, mine):
    """The print of that first word when it is surely the owner's: by the talk after it, or by itself when there is none."""
    found = opening(audio, vad)
    if found is None:
        return None
    said, after = found
    word = print_of(said)
    if word is None or whose(float(mine @ word[:SIZES[0]]), 0.0) == OTHER:
        return None
    sure = word[:SIZES[0]] if after is None else voice.embed(after[:int(VOICE_S * voice.RATE)])
    return word if sure is not None and float(mine @ sure) >= SURE else None


def own_vad():
    from ...config import load_config
    from ...vad import SileroVAD

    return SileroVAD(load_config()["silero_path"])


def said_again(audio, vad):
    """Every sound of a recording of one word said again and again: its print, or None where it is no word or not the
    owner's, and its seconds. Each has to sound like the owner by itself, told without any take, and so do most of them,
    FEWEST at least. Otherwise somebody else is speaking and none of them count."""
    own, found, words_heard = _his(), [], 0
    for piece in pieces(speech_of(np.asarray(audio, dtype=np.float32), vad)):
        word = print_of(piece.voiced) if TAKE_S[0] <= piece.spoken_s <= TAKE_S[1] else None
        words_heard += word is not None
        found.append((word if word is not None and is_his(word, own) else None, piece.spoken_s))
    sure = sum(word is not None for word, _ in found)
    return found if sure >= FEWEST and 2 * sure > words_heard else [(None, seconds) for _, seconds in found]


def learn(audio, text, at, vad=None):
    """Takes the word a recording opens with, when it stands alone and is his. Whether there was one."""
    opens = OPENS.match(str(text or ""))
    if opens is None or not voice.ready():
        return False
    found = his_opening(audio[:int(HEARD_S * voice.RATE)], vad or own_vad(), voice.his())
    return found is not None and add(opens[1].lower(), [found], at) > 0


def ready():
    return voice.ready()


def follow(settings):
    """From here on every recording is learned from as it is kept, those since the last time first, as long as settings()
    have talking over him without his name on."""
    from ... import recordings

    _on.update(settings=settings, caught=False)
    if heard not in recordings.TOLD:
        recordings.TOLD.append(heard)
    if following():
        catch_up_soon()


def leave():
    from ... import recordings

    _on["settings"] = None
    if heard in recordings.TOLD:
        recordings.TOLD.remove(heard)


def following():
    if _on["settings"] is not None and wanted(_on["settings"]()):
        return True
    _on["caught"] = False
    return False


def heard(audio, text):
    """One more recording was kept: learned from beside everything else, when it opens with one of the words. The first one
    after talking over him was turned on brings those before it along, and the first after it was turned off lets the voice
    models go."""
    if not following():
        voice.rest()
        return None
    if _on["caught"] and OPENS.match(str(text or "")) is None:
        return None
    at = _began(time.time(), len(audio) / voice.RATE)

    def run():
        try:
            if not _on["caught"]:
                catch_up_soon()
            elif learn(audio, text, at):
                log.info("one more take of how he says it, %s", summary()["words"])
        except Exception:
            log.exception("nothing learned from what he just said")

    thread = threading.Thread(target=run, name="talk-over-take", daemon=True)
    thread.start()
    return thread


def _began(kept, seconds):
    """When a line was begun at the latest: it is kept once it is written down, which hardly ever takes WRITTEN_S."""
    return kept - seconds - WRITTEN_S


def _turns(since):
    from ... import recordings, wake

    for row in recordings.listed(recordings.KEEP):
        at = _began(float(row.get("at") or 0), float(row.get("seconds") or 0))
        if at > since:
            yield at, row.get("text"), lambda row=row: wake.read_wav(recordings.DIR / f"{row['id']}.wav")


def _dictations(since):
    from ... import dictation, wake
    from ...denoise import clean

    for name, entry in sorted(dictation.load_index()["clips"].items()):
        at = dictation.began(Path(name)) or 0.0
        if at > since and dictation.usable(entry) and not dictation.held(name):
            yield at, entry.get("text"), lambda name=name: clean(wake.read_wav(dictation.CLIPS / name)[:int(HEARD_S * voice.RATE)])


def catch_up(go_on=lambda: True):
    """Goes through the recordings kept since the last time, the newest first, until there are MOST takes of a word or
    go_on() says no. How many came out of them."""
    if not voice.ready():
        return 0
    new, vad = collections.Counter(), None
    for kind, rows in (("turns", _turns), ("dictations", _dictations)):
        with _lock:
            upto = Kept().upto[kind]
        last = upto
        for at, text, read in sorted(rows(upto), key=lambda row: row[0], reverse=True):
            if not go_on():
                return new.total()
            last, opens = max(last, at), OPENS.match(str(text or ""))
            if opens is None or new[opens[1].lower()] >= MOST:
                continue
            vad = vad or own_vad()
            try:
                new[opens[1].lower()] += learn(read(), text, at, vad)
            except (OSError, ValueError, EOFError, wave.Error) as error:
                log.info("a recording could not be read for how he says it: %s", error)
        if last > upto:
            with _lock:
                kept = Kept()
                kept.upto[kind] = max(last, kept.upto[kind])
                kept.save()
    return new.total()


def catch_up_soon():
    _on["caught"] = True
    try:
        new = catch_up(following)
        if not following():
            voice.rest()
        if new:
            log.info("%d takes of how he says it, %s", new, summary()["words"])
    except Exception:
        log.exception("nothing learned from what he said before")

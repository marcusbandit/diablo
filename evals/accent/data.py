"""The recordings the check is trained and scored on: fetched to the cache, never kept in this repo."""

import csv
import functools
import os
import re
import subprocess
import tarfile
import unicodedata
import urllib.request
import zlib
from pathlib import Path

import numpy as np

from accent import accents, align, judge, sounds, track
from hub.parts.practice import pitch

CACHE = Path(os.environ.get("DIABLO_ACCENT_EVAL", Path.home() / ".cache/diablo/accent-eval"))
MODELS = Path(os.environ.get("DIABLO_ACCENT_MODELS", Path.home() / ".local/share/diablo-accent/models"))
WORDS = "https://github.com/tofugu/japanese-vocabulary-pronunciation-audio"
WORDS_AT = "9725e0e7d628ab616e8b14e126d3daa33eba8d36"
FLEURS = "https://huggingface.co/datasets/google/fleurs/resolve/main/data/ja_jp"
FOLDS = 5
LOW_VOICE = 165.0
FITS = 0.3


def fetch():
    CACHE.mkdir(parents=True, exist_ok=True)
    if not (CACHE / "words").exists():
        subprocess.run(["git", "clone", "-q", WORDS, CACHE / "words"], check=True)
        subprocess.run(["git", "-C", CACHE / "words", "checkout", "-q", WORDS_AT], check=True)
    for part in ("train", "dev", "test"):
        _get(f"{FLEURS}/{part}.tsv", CACHE / "fleurs" / f"{part}.tsv")
        _unpack(f"{FLEURS}/audio/{part}.tar.gz", CACHE / "fleurs", part)


def _get(url, to):
    if not to.exists():
        to.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(url, f"{to}.part")
        os.replace(f"{to}.part", to)


def _unpack(url, into, name):
    if not (into / name).exists():
        packed = into / f"{name}.tar.gz"
        _get(url, packed)
        with tarfile.open(packed) as file:
            file.extractall(into, filter="data")
        packed.unlink()


@functools.cache
def ears():
    return (align.Aligner(MODELS / "phonemes.onnx", align.tokens(MODELS / "phonemes.txt")), track.Tracker())


def load(path):
    import soundfile
    from scipy.signal import resample_poly

    audio, rate = soundfile.read(path, dtype="float32")
    audio = audio.mean(1) if audio.ndim > 1 else audio
    return audio if rate == align.RATE else resample_poly(audio, align.RATE, rate).astype(np.float32)


def held_out(word):
    """Whether a word is of the fifth that training never sees."""
    return zlib.crc32(word.encode()) % FOLDS == 0


def flat(accent, count):
    """An accent as it can be heard: a fall after the last mora is no fall until something follows."""
    return accent if accent < count else 0


def read(audio, contour, **more):
    """What the analyser measures in a recording, or None when it cannot be laid along the line."""
    aligner, tracker = ears()
    heard = aligner.hear(audio)
    try:
        said, score = aligner.align(heard, [mora for phrase in contour for mora, _ in phrase["moras"]])
    except sounds.Unknown:
        return None
    if said is None:
        return None
    found = tracker.track(audio)
    if not np.isfinite(found.height).any():
        return None
    return {"contour": contour, "said": said, "misfit": aligner.free(heard)[1] - score, "track": found, "high": judge.heights(said, found), **more}


def one_phrase(morae, accent):
    return [{"moras": [list(pair) for pair in zip(morae, pitch.levels(len(morae), accent))], "drop": accent == len(morae)}]


def words():
    """(path, word, morae, its accents) of every recorded word the Kanjium list has."""
    listed = {}
    for row in (MODELS / "accents.txt").read_text().splitlines():
        word, kana, found = row.split("\t")
        listed.setdefault((word, accents.hiragana(kana or word)), set()).update(int(one) for one in re.findall(r"\d+", found))
    out = []
    for path in sorted((CACHE / "words/lib/ogg").glob("*.ogg")):
        name = re.match(r"(.+)【(.+)】$", unicodedata.normalize("NFC", path.stem))
        if name:
            kana = accents.hiragana(name[2])
            morae = pitch.morae(kana)
            found = listed.get((name[1], kana))
            if found and len(morae) > 1:
                out.append((str(path), name[1], morae, sorted(found)))
    return out


def sentences(part):
    """(path, text, contour) of the sentences of a part of FLEURS whose words Open JTalk knows."""
    import pyopenjtalk

    out = []
    with open(CACHE / "fleurs" / f"{part}.tsv", encoding="utf-8") as file:
        for row in csv.reader(file, delimiter="\t", quoting=csv.QUOTE_NONE):
            text = row[2].replace(" ", "")
            nodes, known = pyopenjtalk.run_frontend_detailed(text)
            if any(word["is_unknown"] and not word["is_ignored"] for word in known):
                continue
            contour = pitch.contour(nodes, "".join("".join(pitch.morae(node["pron"])) for node in nodes))
            if contour and sum(len(phrase["moras"]) for phrase in contour) <= 45:
                out.append((str(CACHE / "fleurs" / part / row[1]), text, contour))
    return out

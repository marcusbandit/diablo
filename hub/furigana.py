"""Readings for the kanji in a reply, for the furigana the app and the desktop draw above them.

Marcus asked on 2026-12-11 for furigana everywhere Japanese is shown: he reads kana, not yet kanji.
The hub reads each text with Sudachi (sudachipy and its core dictionary), takes every word that has
a kanji in it and lines its reading up with the word, so the kana that are already written (the
okurigana of 食べ, the お of お疲れ様) get no reading of their own. A text gets a list of
[base, reading] pairs in the order the bases occur: base is a run of kanji, or the whole word when
the reading cannot be lined up, and reading is hiragana. A text without kanji gets [].

Clients ask with POST /v1/furigana and walk the pairs along the text as they draw it (docs/api.md,
"Furigana"). Without sudachipy the hub answers ok false and no readings, and the clients draw the
plain text.

READINGS overrides the dictionary for words whose everyday reading is not the one Sudachi picks,
such as 明日, which a beginner hears as あした.
"""

import logging
import re
import threading
from functools import lru_cache

logger = logging.getLogger("diablo.hub.furigana")

MAX_TEXTS = 40
MAX_CHARS = 8000
KANJI = "㐀-䶿一-鿿豈-﫿々"
_HAS_KANJI = re.compile(f"[{KANJI}]")
_PARTS = re.compile(f"[{KANJI}]+|[^{KANJI}]+")
_RUN = re.compile(f"[{KANJI}]+")

READINGS = {
    "明日": "あした",
    "今日": "きょう",
    "昨日": "きのう",
    "一人": "ひとり",
    "二人": "ふたり",
    "大人": "おとな",
}

_lock = threading.Lock()
_reader = None
_missing = False


def _tokenizer():
    global _reader, _missing
    if _reader is None and not _missing:
        try:
            from sudachipy import Dictionary, SplitMode
            _reader = (Dictionary(dict="core").tokenizer(), SplitMode.C)
        except Exception as error:
            _missing = True
            logger.warning("no furigana, sudachipy cannot load: %s", str(error)[:200])
    return _reader


def available():
    with _lock:
        return _tokenizer() is not None


def has_kanji(text):
    return bool(_HAS_KANJI.search(str(text or "")))


def hiragana(text):
    return "".join(chr(ord(char) - 0x60) if "ァ" <= char <= "ヶ" else char for char in str(text or ""))


def align(surface, reading):
    """[base, reading] pairs for one word: each kanji run of the surface with its part of the reading,
    lined up on the kana the word already shows, or the whole word when they do not line up."""
    reading = hiragana(reading)
    if not has_kanji(surface) or not reading or has_kanji(reading) or reading == hiragana(surface):
        return []
    parts = _PARTS.findall(surface)
    pattern = "".join("(.+?)" if _RUN.fullmatch(part) else re.escape(hiragana(part)) for part in parts)
    match = re.fullmatch(pattern, reading)
    if match is None:
        return [[surface, reading]]
    groups = iter(match.groups())
    return [[part, next(groups)] for part in parts if _RUN.fullmatch(part)]


def _words(text):
    with _lock:
        reader = _tokenizer()
        if reader is None:
            return []
        tokenizer, mode = reader
        return [(m.surface(), m.reading_form()) for m in tokenizer.tokenize(text, mode)]


@lru_cache(maxsize=512)
def lemmas(text):
    """The words of a line as ((as written, in dictionary form), ...), so かわいくない holds かわいい."""
    with _lock:
        reader = _tokenizer()
        if reader is None:
            return ()
        tokenizer, mode = reader
        return tuple((m.surface(), m.dictionary_form()) for m in tokenizer.tokenize(text, mode))


@lru_cache(maxsize=512)
def particles(text):
    """The particles of a Japanese line as they are written, () without a reader."""
    with _lock:
        reader = _tokenizer()
        if reader is None:
            return ()
        tokenizer, mode = reader
        return tuple(m.surface() for m in tokenizer.tokenize(text, mode) if m.part_of_speech()[0] == "助詞")


@lru_cache(maxsize=512)
def _readings(text):
    pairs = []
    for surface, reading in _words(text):
        if has_kanji(surface):
            pairs.extend(align(surface, READINGS.get(surface) or reading))
    return tuple(tuple(pair) for pair in pairs)


def readings(text):
    """The [base, reading] pairs for the kanji in text, in order; [] without kanji or a reader."""
    text = str(text or "")[:MAX_CHARS]
    if not has_kanji(text):
        return []
    try:
        return [list(pair) for pair in _readings(text)]
    except Exception:
        logger.exception("could not read %r", text[:80])
        return []


def in_kana(text):
    """The text with every word that has a kanji written in hiragana, or as it is without a reader."""
    text = str(text or "")[:MAX_CHARS]
    if not has_kanji(text):
        return text
    try:
        words = _words(text)
    except Exception:
        logger.exception("could not read %r", text[:80])
        return text
    if not words:
        return text
    return "".join(hiragana(READINGS.get(surface) or reading) if has_kanji(surface) else surface
                   for surface, reading in words)

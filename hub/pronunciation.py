"""Words and phrases the voice says in another language, the pronunciation lexicon.

The owner asked on 2026-11-28 that listed words go to the TTS in their own language, so a Danish
place name is said with Danish sounds inside an English reply. The lexicon is a box value, never
a repo value: ~/.config/diablo/pronunciation.toml on the hub, one table per language code with a
`words` list (hub/pronunciation.example.toml). It is read again whenever the file changes, so an
edit needs no restart; a missing or broken file changes nothing.

Cartesia takes one language per request and no tag inside the transcript, so a reply is cut into
runs by language here; hub/speechjoin.py says them as one line (docs/speech-switch.md). Fish reads
mixed languages in one request and gets the reply whole from `whole`.

`spoken` is what the voice is sent: the exclamation marks calmed and the readings from hub/saying.py swapped in,
romaji in an English reply turned into kana (hub/romaji.py), and every stretch of Japanese script
in a ja run of its own.
Cartesia reads katakana inside an English request as noise, so there a reading only works in its own
language. Fish reads it in place, and listed words of any language ride in the one request.
"""

import logging
import os
import re
import threading
import tomllib
from pathlib import Path

from . import cues, lang, romaji, saying
from .lang import ja

log = logging.getLogger("diablo.pronunciation")

PATH = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "diablo" / "pronunciation.toml"

_LETTER = re.compile(r"[^\W_]")
_KANA = ja.CHARS
_DIGITS = "0-9\uff10-\uff19"
_JAPANESE = re.compile(f"[{_DIGITS}]*[{_KANA}](?:[\\s\u3000-\u303f\u30fb\uff01-\uff1f{_DIGITS}]*[{_KANA}])*"
                       f"[\u3001-\u303f\uff01\uff1f]*")
_HAN_SCRIPTS = ("ja", "zh", "ko")
_lock = threading.Lock()
_cache = {"key": None, "words": {}, "pattern": None}


def _spaced(phrase):
    return " ".join(str(phrase).split())


def _norm(phrase):
    return _spaced(phrase).casefold()


def parse(data):
    """({folded phrase: language}, [phrases as listed]) from the parsed toml, the first language
    listing a phrase keeping it."""
    words = {}
    for language, entry in (data or {}).items():
        code = str(language).strip()
        if not code:
            continue
        listed = entry.get("words") if isinstance(entry, dict) else entry
        if isinstance(listed, str):
            listed = [listed]
        if not isinstance(listed, list):
            continue
        for phrase in listed:
            key = _norm(phrase) if isinstance(phrase, str) else ""
            if key and key not in words:
                words[key] = (code, _spaced(phrase))
    return {key: code for key, (code, spelled) in words.items()}, [spelled for code, spelled in words.values()]


def compile_words(phrases):
    if not phrases:
        return None
    alternatives = []
    for phrase in sorted(phrases, key=len, reverse=True):
        alternatives.append(r"\s+".join(re.escape(part) for part in phrase.split(" ")))
    return re.compile(r"(?<![^\W_])(" + "|".join(alternatives) + r")(?![^\W_])", re.IGNORECASE)


def _load(path):
    try:
        stat = path.stat()
    except OSError:
        return {}, None
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    with _lock:
        if _cache["key"] == key:
            return _cache["words"], _cache["pattern"]
        try:
            words, phrases = parse(tomllib.loads(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
            log.warning("pronunciation lexicon %s not read: %s", path, error)
            words, phrases = {}, []
        pattern = compile_words(phrases)
        _cache.update(key=key, words=words, pattern=pattern)
        log.info("pronunciation lexicon loaded: %d entries in %s", len(words),
                 ", ".join(sorted(set(words.values()))) or "no languages")
        return words, pattern


def segments(text, language="en", path=None):
    """The text as [(language, run)] in order, listed phrases in their own language and the rest in
    `language`. Runs with no letters or digits ride on a neighbour, so no request is only a comma."""
    text = "" if text is None else str(text)
    words, pattern = _load(Path(path) if path else PATH)
    if pattern is None or not text:
        return [(language, text)]
    parts = []
    at = 0
    for match in pattern.finditer(text):
        if match.start() > at:
            parts.append([language, text[at:match.start()]])
        parts.append([words.get(_norm(match.group(1)), language), match.group(1)])
        at = match.end()
    if at < len(text):
        parts.append([language, text[at:]])
    return _merged(parts, text, language)


def _merged(parts, text, language):
    runs = []
    for part in parts:
        if runs and (runs[-1][0] == part[0] or not _LETTER.search(part[1])):
            runs[-1][1] += part[1]
        elif runs and not _LETTER.search(runs[-1][1]):
            part[1] = runs.pop()[1] + part[1]
            runs.append(part)
        else:
            runs.append(part)
    return [(code, run) for code, run in runs] or [(language, text)]


def _script_language(code):
    return str(code).split("-")[0].lower() in _HAN_SCRIPTS


def spoken(text, language="en", path=None):
    """[(language, transcript)] as the voice gets them: `segments` with the readings swapped in and
    each stretch of Japanese script in a ja run, so "on yamabox" goes out as English "on" and
    Japanese "ヤマボックス"."""
    text = saying.calm(text)
    parts = []
    romaji_spoken = lang.is_active(ja.PROFILE.code)
    for code, run in segments(text, language, path):
        said = saying.for_speech(run)
        if romaji_spoken and code == language and str(code).lower().startswith("en"):
            said = romaji.for_speech(said)
        if _script_language(code):
            parts.append([code, said])
            continue
        at = 0
        for match in _JAPANESE.finditer(said):
            if match.start() > at:
                parts.append([code, said[at:match.start()]])
            parts.append(["ja", match.group(0)])
            at = match.end()
        if at < len(said):
            parts.append([code, said[at:]])
    return _merged(parts, text, language)


def whole(text, language="en", path=None):
    """The reply as one transcript for a voice that reads mixed languages in one request (Fish
    S3 Pro): `spoken` joined back together, so readings and kana for known romaji stay in place
    and nothing is cut into runs."""
    said = "".join(run for _, run in spoken(text, language, path)).strip()
    said = said or saying.for_speech("" if text is None else str(text)).strip()
    if not said:
        raise ValueError("nothing to say")
    return said


def acted(text, language="en", persona=None, path=None):
    """`whole` for a reply with expression cues (hub/cues.py): the words between the cues get their
    readings and kana as ever, and each cue stays in its place."""
    if not isinstance(text, cues.Line) or not cues.has(text.expressive):
        return whole(text, language, path)
    if not str(text).strip():
        raise ValueError("nothing to say")
    return cues.between(saying.calm(cues.voiced(text, persona)), lambda words: whole(words, language, path)).strip()

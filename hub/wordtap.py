"""The words of Japanese text the owner can tap, and the card one word opens: its reading, meaning and pitch accent.

The owner asked on 2026-12-15 to tap a Japanese word anywhere the app shows one and see the word, how it is read, its
pitch accent and, hidden until he wants it, what it means. The app cuts every text it shows with
POST /v1/japanese/words, which is only Sudachi (furigana.words()) and so stays cheap, and asks
POST /v1/japanese/word for the one word he taps (docs/api.md, "Japanese words").

A meaning is only ever looked up, never made: his own words first, then the words of the practice lines that ship
with the hub, by the word as written and then by its dictionary form. A pitch accent comes from hub/parts/practice/pitch.py, kept
from before or worked out once in a short process of its own, and a word Open JTalk does not know has none. Nothing
here writes to the database or counts as a try at a word. The pitch cache is the one thing a lookup may keep. The card says
how the word stands in his practice (practice()), and POST /v1/coach/words/add puts a word that is not there into it.
"""

import logging

from . import coach, furigana, green, duty
from .parts.practice import pitch
from .parts.practice import store
from .lang import ja

logger = logging.getLogger("diablo.hub.wordtap")

LONGEST = 40


def units(text):
    """Where each character of text starts as JavaScript counts it, in UTF-16 code units, and last where it ends."""
    out, at = [], 0
    for char in text:
        out.append(at)
        at += 2 if ord(char) > 0xFFFF else 1
    out.append(at)
    return out


def words(text):
    """The words of a text as furigana.words() cuts them, with at and end in UTF-16 code units."""
    text = str(text or "")[:furigana.MAX_CHARS]
    found = furigana.words(text)
    if not found:
        return []
    place = units(text)
    return [dict(word, at=place[word["at"]], end=place[word["end"]]) for word in found]


def _plain(meaning):
    """A meaning without the senses it repeats: weather, weather, the sky is weather, the sky."""
    return ", ".join(dict.fromkeys(part.strip() for part in str(meaning or "").split(",") if part.strip()))


def meaning(surface, lemma=""):
    """What a word means as his words or the shipped practice words have it, by the word as written and then by its
    dictionary form, or None."""
    rows = [*store.japanese_words(ja.PROFILE.code), *coach.BANK_WORDS]
    for written in dict.fromkeys(filter(None, (surface, lemma))):
        for row in rows:
            if row["word"] == written and _plain(row.get("meaning")):
                return _plain(row["meaning"])
    return None


def contour(surface, reading):
    """The pitch accent of a word read as reading, from what is kept, else worked out once now. None when Open JTalk
    does not know it, when it fails, and on a standby, which only reads what it has."""
    if not surface or not reading:
        return None
    found = pitch.of(surface, reading)
    if found is not None or duty.is_standby():
        return found
    try:
        pitch.work([[surface, reading]])
    except Exception as error:
        logger.warning("no pitch accent for %s: %s", surface, str(error)[:200])
        return None
    return pitch.of(surface, reading)


def practice(surface, lemma=""):
    """{colour, days, need} of a word in his list, by the word as written and then by its dictionary form: one he has met,
    or a new one a practice line brings in. None when it is not in his list or the list cannot be read."""
    try:
        rows, need = coach.words(settled=False), green.days_needed()
        for written in dict.fromkeys(filter(None, (surface, lemma))):
            row = next((row for row in rows if row["word"] == written), None)
            if row:
                return {"colour": row["colour"], "days": row["days"], "need": need}
        for written in dict.fromkeys(filter(None, (surface, lemma))):
            if any(written == word["word"] for item in coach.bank() for word in item["words"]):
                return {"colour": green.NEW, "days": 0, "need": need}
    except Exception as error:
        logger.warning("no practice colour for a word: %s", type(error).__name__)
    return None


def card(surface, reading="", lemma=""):
    """{surface, reading, lemma, meaning, pitch, practice} of a word he tapped, each part cut to LONGEST characters."""
    surface, lemma = (str(value or "").strip()[:LONGEST] for value in (surface, lemma))
    reading = furigana.hiragana(str(reading or "").strip()[:LONGEST])
    return {"surface": surface, "reading": reading, "lemma": lemma, "meaning": meaning(surface, lemma),
            "pitch": contour(surface, reading), "practice": practice(surface, lemma)}

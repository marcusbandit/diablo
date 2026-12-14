"""How a mouth says Japanese: one mouth per mora, led by its vowel (docs/presence.md, "Japanese").

English is read sound by sound. Japanese is timed in morae, the beats of か, きゃ, ん, っ and the second
half of a long vowel, and the lips show little more than the vowel of each. So a line is read into its
pronunciation in kana (`read`), split into morae (`morae`) and looked up in the tables below. A
consonant gets a mouth of its own only where the lips make it: closed for ま ば ぱ, small and round into
わ and ふ. The first mouth of a mora and the rules for ん and っ follow Miyazaki and Nakashima's table of
mouth shapes for Japanese (IEEJ Transactions C 129(12), 2009).

The drawings are Marcus's, so the vowels use the nearest of the eight he made. う and お share the small
round one until he draws a bigger round mouth for お.
"""

import logging
import re
import threading
import time
from collections import namedtuple

log = logging.getLogger("diablo.morae")

VOWELS = {"a": "open", "i": "ee", "u": "oo", "e": "mid", "o": "oo"}
CLOSED = "rest"
ROUND = "oo"
NARROW = "h"
LIPS = {"m": CLOSED, "b": CLOSED, "p": CLOSED, "v": CLOSED, "w": ROUND, "f": ROUND}

SHORTEST = 0.08
SHORTEST_LIPS = 0.05
BEAT = 0.15

_ROWS = {
    "": "アイウエオ", "k": "カキクケコ", "g": "ガギグゲゴ", "s": "サ.スセソ", "z": "ザ.ズゼゾ", "t": "タ..テト",
    "d": "ダ..デド", "n": "ナニヌネノ", "h": "ハヒ.ヘホ", "b": "バビブベボ", "p": "パピプペポ", "m": "マミムメモ",
    "r": "ラリルレロ", "y": "ヤ.ユ.ヨ", "w": "ワヰ.ヱ.",
}
KANA = {kana: (row, vowel) for row, line in _ROWS.items() for vowel, kana in zip("aiueo", line) if kana != "."}
KANA.update({"シ": ("sh", "i"), "ジ": ("j", "i"), "ヂ": ("j", "i"), "チ": ("ch", "i"), "ツ": ("ts", "u"),
             "ヅ": ("z", "u"), "フ": ("f", "u"), "ヲ": ("", "o"), "ヴ": ("v", "u"), "ヮ": ("w", "a"),
             "ヵ": ("k", "a"), "ヶ": ("k", "e")})
_SMALL = {"ァ": "a", "ィ": "i", "ゥ": "u", "ェ": "e", "ォ": "o", "ャ": "a", "ュ": "u", "ョ": "o", "ヮ": "a"}
_GLIDES = frozenset("ャュョ")
_SOFT = frozenset("kgnhbpmrtdvf")
NASAL, STOP, LONG, PAUSE = "N", "Q", "-", "|"
_SPECIAL = {"ン": NASAL, "ッ": STOP, "ー": LONG, "〜": LONG, "～": LONG}

_VOICELESS = frozenset({"k", "s", "sh", "t", "ch", "ts", "h"})
_VOICELESS_NEXT = _VOICELESS | {"f", "p", STOP}

_VOWEL_PHONES = {"a": "ä", "i": "i", "u": "ɯᵝ", "e": "e̞", "o": "o̞"}
_LONG_PHONES = {"a": "ää", "i": "iː", "u": "ɯᵝɯᵝ", "e": "e̞e̞", "o": "o̞o̞"}
_PHONES = {"k": "k", "g": "ɡ", "s": "s", "sh": "ɕ", "z": "z", "j": "dʑ", "t": "t", "ch": "tɕ", "ts": "ts", "d": "d",
           "n": "n", "h": "h", "f": "ɸ", "b": "b", "p": "p", "v": "b", "m": "m", "r": "ɽ", "y": "j", "w": "w"}
_SOFT_PHONES = {"k": "kʲ", "g": "ɡʲ", "n": "nʲ", "h": "ç", "b": "bʲ", "p": "pʲ", "m": "mʲ", "v": "bʲ"}

_SCRIPT = "ぁ-ゖゝゞァ-ヿㇰ-ㇿ㐀-䶿一-鿿ｦ-ﾟ々"
_DIGITS = "0-9０-９"
_JAPANESE = re.compile(f"[{_SCRIPT}]")
_MARKS = ".,:%\uff0e\uff0c\uff1a\uff05"
_RUNS = re.compile(f"(?:(?<![A-Za-z{_DIGITS}{_MARKS}])[{_DIGITS}][{_DIGITS}{_MARKS}]*(?=[{_SCRIPT}]))?"
                   f"[{_SCRIPT}][^A-Za-z]*")
_NUMBER = re.compile(f"[^A-Za-z]*[{_DIGITS}][^A-Za-z]*")
_HIRAGANA = re.compile("[\u3041-\u3096]+")
_DRAWN = re.compile("([エケセテネヘメレゲゼデベペェ])イ(?![イー])")

Mora = namedtuple("Mora", "consonant vowel soft", defaults=(False,))
Sound = namedtuple("Sound", "phone shape lips long", defaults=(False, False))
_lock = threading.Lock()
_reader = []
_retry = [0.0]
RETRY = 300


def japanese(text):
    return bool(_JAPANESE.search(str(text or "")))


def number(word):
    """Whether the word is a number with no letters of its own, which a Japanese line says in Japanese."""
    return bool(_NUMBER.fullmatch(word))


def runs(word):
    """The word as [(is Japanese, part)], so 「T3の」 and "食べますmeans" are each read by their own rules."""
    out, at = [], 0
    for match in _RUNS.finditer(word):
        if match.start() > at:
            out.append((False, word[at:match.start()]))
        out.append((True, match.group(0)))
        at = match.end()
    if at < len(word):
        out.append((False, word[at:]))
    return out


def _load():
    """OpenJTalk's reader, or None. Without the package that is for good; a dictionary that could not be
    fetched is tried again after RETRY seconds."""
    if not _reader and time.monotonic() >= _retry[0]:
        try:
            import pyopenjtalk

            pyopenjtalk.run_frontend("あ")
            _reader.append(pyopenjtalk)
        except ImportError:
            log.warning("pyopenjtalk is missing: the mouth reads only kana")
            _reader.append(None)
        except Exception as error:
            log.warning("no Japanese reader for the mouth yet, only kana is read: %s", type(error).__name__)
            _retry[0] = time.monotonic() + RETRY
    return _reader[0] if _reader else None


def warm():
    with _lock:
        _load()


def read(text):
    """The text as it is said, in katakana: kanji read out, the particle は as ワ, long vowels as ー.
    Without the reader only the kana that are written count."""
    with _lock:
        reader = _load()
        words = reader.run_frontend(text) if reader else [{"string": text, "pron": text, "pos": "記号"}]
    return _katakana("".join(map(_said, words)))


def _said(word):
    """One word of OpenJTalk's as it is said. A word it knows only in hiragana keeps its えい, which is a
    long え as in せんせい, where the two of 食べて and いる stay apart. 日本 alone is にほん in everyday
    speech and ニッポン to OpenJTalk."""
    if word["pos"] == "記号":
        return word["string"]
    said = word["pron"].replace("’", "")
    if word["string"].startswith("日本"):
        return said.replace("ニッポン", "ニホン")
    return _DRAWN.sub(r"\1ー", said) if _HIRAGANA.fullmatch(word["string"]) else said


def _katakana(text):
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def morae(kana):
    """Katakana as its morae: きゃ is one, and so are ん, っ and ー. Punctuation is one PAUSE."""
    out = []
    for char in kana:
        if char in _SMALL and out and out[-1].vowel in VOWELS:
            last = out.pop()
            consonant = "w" if last.consonant == "" and last.vowel == "u" or char == "ヮ" else last.consonant
            out.append(Mora(consonant, _SMALL[char], last.soft or char in _GLIDES and consonant in _SOFT))
        elif char in _SMALL:
            out.append(Mora("y" if char in _GLIDES else "", _SMALL[char]))
        elif char in _SPECIAL:
            if _SPECIAL[char] != LONG or out and out[-1].vowel != PAUSE:
                out.append(Mora("", _SPECIAL[char]))
        elif char in KANA:
            out.append(Mora(*KANA[char]))
        elif not char.isspace() and not char.isalnum() and out and out[-1].vowel != PAUSE:
            out.append(Mora("", PAUSE))
    return out


def silent(beats):
    """Which morae lose their vowel: い and う between two voiceless sounds, as in した, and the す that ends
    です and ます. Never two in a row."""
    out = []
    for i, mora in enumerate(beats):
        after = beats[i + 1] if i + 1 < len(beats) else Mora("", PAUSE)
        between = (after.consonant or after.vowel) in _VOICELESS_NEXT
        final = mora.consonant == "s" and mora.vowel == "u" and after.vowel == PAUSE and i > 0
        out.append(mora.vowel in ("i", "u") and mora.consonant in _VOICELESS and (between or final)
                   and not (out and out[-1]))
    return out


def _phone(mora):
    return _SOFT_PHONES.get(mora.consonant) if mora.soft and mora.consonant in _SOFT_PHONES else _PHONES.get(mora.consonant)


def _nasal(after):
    if LIPS.get(after.consonant) == CLOSED:
        return "m"
    if after.consonant in ("k", "g"):
        return "ŋ"
    return "n" if after.consonant and after.consonant not in ("y", "w", "h", "s", "sh", "f") else "ɴ"


def sounds(kana):
    """The sounds to find in the clip for a line in katakana, each with the mouth that shows from it on.
    `lips` marks one the lips make themselves, `long` a vowel that rings for a second beat. A silent vowel
    keeps the mouth before it. ん and っ close the lips when a lip sound follows, keep い and う as they are
    and nearly close the others."""
    beats, out = morae(kana), []
    quiet = silent(beats)
    shown = vowel = ""
    for i, mora in enumerate(beats):
        after = beats[i + 1] if i + 1 < len(beats) else Mora("", PAUSE)
        if mora.vowel == PAUSE:
            shown = vowel = ""
        elif mora.vowel in (NASAL, STOP):
            closes = LIPS.get(after.consonant) == CLOSED
            if closes:
                shown = CLOSED
            elif vowel not in ("i", "u"):
                shown = NARROW
            phone = _nasal(after) if mora.vowel == NASAL else _phone(after)
            if phone:
                out.append(Sound(phone, shown, closes))
        elif mora.vowel != LONG:
            lips = LIPS.get(mora.consonant)
            if not quiet[i]:
                shown, vowel = VOWELS[mora.vowel], mora.vowel
            shown = shown or NARROW
            if mora.consonant:
                out.append(Sound(_phone(mora), lips or shown, bool(lips)))
            if not quiet[i]:
                rings = after.vowel == LONG
                out.append(Sound((_LONG_PHONES if rings else _VOWEL_PHONES)[vowel], shown, False, rings))
    return out


def paced(timed, until=None):
    """The mouths to show for [(at, shape, lips, long), ...], as [(at, shape), ...] with one entry for
    every sound, since mouth.closed reads a pause from the time between them. `until` is where the next
    word starts. A mouth gone in under SHORTEST is left out and the one before it holds; when the next one
    is as short, that one shows for both. One the lips make always shows, for SHORTEST_LIPS at least, and
    so does what it opens to."""
    spans = []
    for i, (at, shape, lips, long) in enumerate(timed):
        after = timed[i + 1][0] if i + 1 < len(timed) else until
        times = [at, at + BEAT] if long and (after is None or at + BEAT < after) else [at]
        if spans and spans[-1][1] == shape:
            spans[-1][0].extend(times)
            spans[-1][2] = spans[-1][2] or lips
        else:
            spans.append([times, shape, lips])
    out, spare = [], None
    for i, (times, shape, lips) in enumerate(spans):
        after = spans[i + 1][0] if i + 1 < len(spans) else None
        if out and out[-1][2]:
            times = [max(at, out[-1][0][0] + SHORTEST_LIPS) for at in times]
        if out and out[-1][1] == shape:
            out[-1][0].extend(times)
            out[-1][2] = lips
            spare = None
            continue
        end = after[0] if after else until
        least = SHORTEST_LIPS if out and out[-1][2] else SHORTEST
        if not lips and end is not None and end - times[0] < least:
            if spare is not None and end - spare >= least:
                out[-1][0] = [at for at in out[-1][0] if at < spare]
                times = [spare, *times]
            elif out:
                spare = times[0] if spare is None else spare
                out[-1][0].extend(times)
                continue
            elif after:
                after.insert(0, times[0])
                continue
        spare = None
        out.append([times, shape, lips])
    return [(at, shape) for times, shape, _ in out for at in times]

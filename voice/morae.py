"""How a mouth says Japanese: one mouth per mora, led by its vowel (docs/presence.md, "Japanese").

English is read sound by sound. Japanese is timed in morae, the beats of か, きゃ, ん, っ and the second
half of a long vowel. So a line is read into its pronunciation in kana (`read`), split into morae (`morae`)
and looked up in the tables below (`sounds`), then given times that leave every mouth up long enough to be
seen (`paced`). The vowel leads. The lips close for ま ば ぱ and round into わ and ふ, the jaw comes up for
a consonant the tongue makes at the teeth, for ん and for っ, and between two vowels the mouth passes
through one in between. The first mouth of a mora and the rules for ん and っ follow Miyazaki and
Nakashima's table of mouth shapes for Japanese (IEEJ Transactions C 129(12), 2009).

The drawings are Marcus's, so the vowels use the nearest of the eight he made. う and お share the small
round one until he draws a bigger round mouth for お.
"""

import difflib
import itertools
import logging
import math
import re
import threading
import time
from collections import namedtuple

from hub import furigana

log = logging.getLogger("diablo.morae")

VOWELS = {"a": "open", "i": "ee", "u": "oo", "e": "mid", "o": "oo"}
CLOSED = "rest"
ROUND = "oo"
NARROW = "h"
LIPS = {"m": CLOSED, "b": CLOSED, "p": CLOSED, "v": CLOSED, "w": ROUND, "f": ROUND}

TONGUE = "l"
SOFT = frozenset("kghy")
GLIDE, SOFT_STOP, TEETH, VOWEL, HELD, LIP = 0, 1, 2, 3.5, 4, 5
_MOUTHS = frozenset(VOWELS.values())

SHORTEST = 0.05
EARLY = 0.04
LATE = 0.05
STILL = 0.22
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
Sound = namedtuple("Sound", "phone shape weight long mora", defaults=(3.5, False, 0))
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
    furigana.phrases("あ")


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
    return [mora for mora, _ in _begun(kana)]


def _begun(kana):
    """The morae of katakana, each with the place of its first letter."""
    out, at = [], []
    for i, char in enumerate(kana):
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
        at += [i] * (len(out) - len(at))
    return list(zip(out, at))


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
    """The sounds to find in the clip for a line in katakana, each with the mouth that shows from it on and how
    much it matters that it is seen. `long` is a vowel that rings for a second beat, `mora` which of morae(kana)
    it belongs to. A silent vowel gets no mouth, its consonant does."""
    beats, out = morae(kana), []
    quiet = silent(beats)
    for i, mora in enumerate(beats):
        after = beats[i + 1] if i + 1 < len(beats) else Mora("", PAUSE)
        if mora.vowel in (NASAL, STOP):
            closes = LIPS.get(after.consonant) == CLOSED
            phone = _nasal(after) if mora.vowel == NASAL else _phone(after)
            if phone:
                out.append(Sound(phone, CLOSED if closes else NARROW, LIP if closes else HELD, False, i))
        elif mora.vowel not in (PAUSE, LONG):
            if mora.consonant in LIPS:
                out.append(Sound(_phone(mora), LIPS[mora.consonant], LIP, False, i))
            elif mora.consonant in SOFT:
                out.append(Sound(_phone(mora), "", SOFT_STOP, False, i))
            elif mora.consonant:
                flap = mora.consonant == "r" and VOWELS[mora.vowel] in ("open", "mid")
                out.append(Sound(_phone(mora), TONGUE if flap else NARROW, TEETH, False, i))
            if not quiet[i]:
                rings = after.vowel == LONG
                out.append(Sound((_LONG_PHONES if rings else _VOWEL_PHONES)[mora.vowel], VOWELS[mora.vowel], VOWEL, rings, i))
    return out


def between(a, b):
    """The mouth on the way from one vowel to the next, also when they are the same one, or "" when there is
    none to pass through."""
    if a == b:
        return "mid" if a == "open" else NARROW if a in _MOUTHS else ""
    if a not in _MOUTHS or b not in _MOUTHS:
        return ""
    return "mid" if "open" in (a, b) and "mid" not in (a, b) else NARROW if "open" not in (a, b) else ""


def _spans(timed):
    """The mouths of a stretch with the in-between ones filled in, [[start, shape, weight], ...], each shape
    once. A consonant weighs more where the mouth would stand still without it: between two of the same vowel."""
    out = []

    def near(i, step):
        i += step
        while 0 <= i < len(timed) and abs(timed[i][0] - timed[i - step][0]) <= STILL:
            if timed[i][2] in (VOWEL, LIP, HELD):
                return timed[i][1]
            i += step
        return ""

    for i, (at, shape, weight, _) in enumerate(timed):
        before, after = near(i, -1), near(i, 1)
        if weight == SOFT_STOP:
            shape = between(before, after)
            weight += before == after
        elif weight == TEETH:
            weight += before == after
        elif weight == VOWEL and i and timed[i - 1][2] == VOWEL and before != shape:
            passing = between(before, shape)
            if passing:
                out.append([at - SHORTEST / 2, passing, GLIDE])
        if shape:
            out.append([at, shape, weight])
    return _joined(out)


def _joined(spans):
    out = []
    for at, shape, weight in spans:
        if out and out[-1][1] == shape:
            out[-1][2] = max(out[-1][2], weight)
        else:
            out.append([at, shape, weight])
    return out


def _fitted(spans, until):
    """When each mouth shows, so that each is up for SHORTEST: the starts of the spans moved by no more than
    EARLY and LATE. Where they do not fit, the index of the one to leave out."""
    last = len(spans) - 1
    early, at = [], -math.inf
    for i, (start, _, _) in enumerate(spans):
        at = max(start - EARLY if i else start, at + SHORTEST)
        early.append(at)
        if at > start + LATE or i == last and until is not None and i and at + SHORTEST > until:
            first = next(j for j in range(i, -1, -1) if j == 0 or early[j] == spans[j][0] - EARLY)
            lengths = [b[0] - a[0] for a, b in itertools.pairwise(spans)] + [(until or math.inf) - start]
            return None, min(range(first, i + 1), key=lambda j: (spans[j][2], lengths[j]))
    times, latest = [0.0] * len(spans), math.inf if until is None else until
    for i in range(last, -1, -1):
        latest = times[i] = max(early[i], min(spans[i][0] + LATE, latest - SHORTEST))
    at = -math.inf
    for i, (start, _, _) in enumerate(spans):
        at = times[i] = min(times[i], max(start, at + SHORTEST))
    return times, None


def paced(timed, until=None):
    """[(start, shape)] for the sounds of one stretch of Japanese, [(start, shape, weight, long), ...]: one for
    every sound and every mouth, since mouth.closed reads a pause from the time between them. `until` is where
    the next word starts. Every mouth shows for SHORTEST. To make room the ones around it start a little early
    or late, which nobody hears, and only where that is not enough the one that matters least is left out."""
    spans = _spans(timed)
    while True:
        times, spare = _fitted(spans, until)
        if times is not None:
            break
        if len(spans) == 1:
            times = [spans[0][0]]
            break
        if spare == 0:
            spans[1][0] = spans[0][0]
        spans = _joined(spans[:spare] + spans[spare + 1:])
    heard = [at for at, *_ in timed]
    for at, _, _, long in timed:
        after = next((t for t in heard if t > at), until)
        if long and (after is None or at + BEAT < after):
            heard.append(at + BEAT)
    out = dict(zip(times, (shape for _, shape, _ in spans)))
    for at in heard:
        out.setdefault(at, next((s for t, (_, s, _) in zip(reversed(times), reversed(spans)) if t <= at), spans[0][1] if spans else CLOSED))
    return sorted(out.items())


def cut(text):
    """The words a line is marked by while it is said, [(as written, which of text.split() it is in)]. Japanese
    has no spaces, so there it is cut by the reader (hub/furigana.py); every other word is one."""
    return [(written, index) for index, token in enumerate(text.split()) for written, _ in _pieces(token)]


def _pieces(token):
    """One word of text.split() as [(as written, its reading for each of runs(token) it is in)]."""
    if not japanese(token):
        return [(token, [])]
    out, opening = [], ""
    for run, (is_japanese, part) in enumerate(runs(token)):
        if not is_japanese and not any(c.isalnum() for c in part):
            opening = part
            continue
        found = furigana.phrases(part) if is_japanese else [(part, "")]
        if opening:
            found[0], opening = (opening + found[0][0], found[0][1]), ""
        if out and is_japanese and furigana.leans(part):
            written, reading = found.pop(0)
            out[-1] = (out[-1][0] + written, out[-1][1] + [(run, reading)])
        out += [(written, [(run, reading)]) for written, reading in found]
    return out


def whose(token, run, kana):
    """For every mora of `kana`, what the voice says for one of the runs of a word, which piece of that word it
    is in. Two readers rarely spell a line alike, は and ワ or a number, so their letters are lined up."""
    pieces = _pieces(token)
    mine = [(i, _katakana(reading)) for i, (_, readings) in enumerate(pieces) for at, reading in readings if at == run]
    if not mine:
        return [0] * len(morae(kana))
    owner = [i for i, reading in mine for _ in reading]
    letters = [mine[0][0]] * len(kana)
    read = "".join(reading for _, reading in mine)
    for _, a, b, c, d in difflib.SequenceMatcher(a=read, b=kana, autojunk=False).get_opcodes():
        for k in range(c, d):
            at = a + (k - c) * (b - a) // (d - c)
            letters[k] = owner[min(at, len(owner) - 1)]
    return [letters[at] for _, at in _begun(kana)]


def piece(token, run):
    """Which piece of a word one of its runs opens in."""
    return next((i for i, (_, readings) in enumerate(_pieces(token)) if any(at == run for at, _ in readings)), 0)


def by_token(text, starts):
    """Where each word of text.split() starts, from where each of cut(text) does."""
    out = [None] * len(text.split())
    for (_, token), start in zip(cut(text), starts):
        if out[token] is None:
            out[token] = start
    return out

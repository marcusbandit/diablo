"""Japanese written in Latin letters, found in a reply and turned into kana for the voice.

The owner asked on 2026-12-08 that the voice tell romaji from English by itself: "sugoi desu ne"
goes to the TTS as すごい です ね in Japanese, while English words and English-made names stay
English. A word is romaji when it parses as strict Hepburn syllables (`to_kana`) and is not an
English word (romaji_english.txt, the English words that happen to parse, built by
scripts/build-romaji-english.py) or a name, which a capital inside a sentence marks. English words that also parse, such as "made" or "Kobe", turn
Japanese only inside a phrase that is mostly Japanese ("Kobe ni ikimasu").

Overrides are box values in ~/.config/diablo/local.env: DIABLO_SAY_ENGLISH lists words that always
stay English, DIABLO_SAY_JAPANESE words that are always romaji, both split by commas. A word with
a fixed reading belongs in DIABLO_SAY_AS (hub/saying.py), which runs first.
"""

import re
from functools import lru_cache
from pathlib import Path

from . import localenv

ENGLISH_PATH = Path(__file__).resolve().parent / "romaji_english.txt"

_ROWS = {
    "": "あいうえお", "k": "かきくけこ", "g": "がぎぐげご", "s": "さ.すせそ", "z": "ざ.ずぜぞ",
    "t": "た..てと", "d": "だ..でど", "n": "なにぬねの", "h": "はひ.へほ", "b": "ばびぶべぼ",
    "p": "ぱぴぷぺぽ", "m": "まみむめも", "r": "らりるれろ", "y": "や.ゆ.よ", "w": "わ...を",
}
_SMALL = {"a": "ゃ", "u": "ゅ", "o": "ょ", "e": "ぇ"}
_YOON = {"ky": "き", "gy": "ぎ", "ny": "に", "hy": "ひ", "by": "び", "py": "ぴ", "my": "み", "ry": "り",
         "sh": "し", "j": "じ", "ch": "ち"}


def _syllables():
    table = {}
    for consonant, row in _ROWS.items():
        for vowel, kana in zip("aiueo", row):
            if kana != ".":
                table[consonant + vowel] = kana
    table.update({"shi": "し", "ji": "じ", "chi": "ち", "tsu": "つ", "fu": "ふ",
                  "fa": "ふぁ", "fi": "ふぃ", "fe": "ふぇ", "fo": "ふぉ"})
    for start, kana in _YOON.items():
        for vowel in "auo":
            table[start + vowel] = kana + _SMALL[vowel]
    for start in ("sh", "j", "ch"):
        table[start + "e"] = _YOON[start] + _SMALL["e"]
    return table


SYLLABLES = _syllables()
_LONGEST = max(map(len, SYLLABLES))
_MACRONS = str.maketrans({"ā": "aa", "ī": "ii", "ū": "uu", "ē": "ee", "ō": "ou", "â": "aa", "î": "ii",
                          "û": "uu", "ê": "ee", "ô": "ou"})

PARTICLES = frozenset("""wa ga no wo o ni de to mo ka yo ne na he e ya kara made yori demo dake desu da
deshita desho deshou masu mashita masen janai ja sa zo ze kun chan san sama sensei senpai dono""".split())
ALWAYS_ENGLISH = frozenset({"diablo", "milim", "raphael"})

_KANA = "\u3040-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uff66-\uff9f\u3005"
_SCRIPT = re.compile(f"[{_KANA}]+")
WORD = re.compile(f"[A-Za-zāīūēōâîûêôĀĪŪĒŌÂÎÛÊÔ]+|[{_KANA}]+")
_JOIN = re.compile(r"[ \t]+|[ \t]*-[ \t]*")


def to_kana(word):
    """Hiragana for a word that is all Hepburn syllables, else None."""
    text = str(word).lower().translate(_MACRONS)
    if not text or not text.isascii() or not text.isalpha():
        return None
    out, at = [], 0
    while at < len(text):
        for size in range(min(_LONGEST, len(text) - at), 0, -1):
            kana = SYLLABLES.get(text[at:at + size])
            if kana:
                out.append(kana)
                at += size
                break
        else:
            char, after = text[at], text[at + 1:at + 2]
            if char == "n" and after not in tuple("aiueoy"):
                out.append("ん")
            elif char == "m" and after and after in "bpm":
                out.append("ん")
            elif char not in "aiueon" and (after == char or (char == "t" and after == "c")):
                out.append("っ")
            else:
                return None
            at += 1
    return "".join(out)


@lru_cache(maxsize=1)
def english():
    try:
        return frozenset(line.strip() for line in ENGLISH_PATH.read_text(encoding="utf-8").splitlines()
                         if line.strip() and not line.startswith("#"))
    except OSError:
        return frozenset()


@lru_cache(maxsize=8)
def _listed(raw):
    return frozenset(part.strip().lower() for part in str(raw or "").split(",") if part.strip())


def _kind(word, opens):
    """'K' Japanese script, 'J' romaji, 'P' a particle or copula, 'E' an English word that also
    parses, None not romaji. A capital inside a sentence marks a name (Wanda, Tessa), which stays
    English and is never pulled into a Japanese phrase."""
    if not word[:1].isascii() and _SCRIPT.match(word):
        return "K"
    lower = word.lower()
    if lower in _listed(localenv.get("DIABLO_SAY_JAPANESE")):
        return "J"
    if lower in ALWAYS_ENGLISH or lower in _listed(localenv.get("DIABLO_SAY_ENGLISH")):
        return None
    if len(word) > 1 and word.isupper():
        return None
    if to_kana(word) is None:
        return None
    if lower in PARTICLES:
        return "P" if lower in english() else "J"
    if lower in english():
        return "E"
    if not opens and word[:1].isupper():
        return None
    return "J"


def _chains(text):
    """Runs of romaji-shaped words joined by spaces or hyphens, each as ([(match, kind)], English
    right before it, English right after it)."""
    tokens = []
    for match in WORD.finditer(text):
        before = text[:match.start()].rstrip(" \t\"'“‘(*")
        tokens.append((match, _kind(match.group(0), not before or before[-1] in ".!?:;\n")))
    chain, head = [], False
    for index, (match, kind) in enumerate(tokens):
        joined = index > 0 and _JOIN.fullmatch(text[tokens[index - 1][0].end():match.start()])
        if chain and (kind is None or not joined):
            yield chain, head, bool(kind is None and joined)
            chain = []
        if kind is not None:
            if not chain:
                head = bool(joined and tokens[index - 1][1] is None)
            chain.append((match, kind))
    if chain:
        yield chain, head, False


def _japanese_spans(chain, head, tail):
    kinds = [kind for _, kind in chain]
    if "J" not in kinds and "K" not in kinds:
        return []
    if 2 * sum(kind != "E" for kind in kinds) > len(kinds):
        spans = [(0, len(chain))]
    else:
        spans, start = [], None
        for index, kind in enumerate(kinds + ["E"]):
            if kind != "E" and start is None:
                start = index
            elif kind == "E" and start is not None:
                if "J" in kinds[start:index] or "K" in kinds[start:index]:
                    spans.append((start, index))
                start = None
    trimmed = []
    for start, end in spans:
        while head and start == 0 and start < end and chain[start][0].group(0).lower() in english():
            start += 1
        while tail and end == len(chain) and end > start and chain[end - 1][0].group(0).lower() in english():
            end -= 1
        if end - start == 1 and len(chain[start][0].group(0)) <= 2 and chain[start][1] != "K":
            continue
        if any(kind in "JK" for _, kind in chain[start:end]):
            trimmed.append((start, end))
    return trimmed


def for_speech(text):
    """The text with every romaji word or phrase in hiragana; English is left as written. Without
    the English word list nothing is changed, so a broken install never speaks English as kana."""
    if not text or not english():
        return text
    text = str(text)
    swaps = []
    for chain, head, tail in _chains(text):
        for start, end in _japanese_spans(chain, head, tail):
            for match, kind in chain[start:end]:
                if kind != "K":
                    swaps.append((match.start(), match.end(), to_kana(match.group(0))))
    for start, end, kana in reversed(swaps):
        text = text[:start] + kana + text[end:]
    return text

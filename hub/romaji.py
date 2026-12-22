"""Japanese written in Latin letters, found in a reply and turned into kana for the voice.

The owner asked on 2026-12-08 that the voice tell romaji from English by itself: "sugoi desu ne"
goes to the TTS as すごい です ね in Japanese, while English words and English-made names stay
English. A word is romaji when it parses as strict Hepburn syllables (`to_kana`), is not an
English word (romaji_english.txt, the English words that happen to parse), is not a name (a
capital inside a sentence, or a capitalised word in romaji_names.txt) and is a Japanese word: its
kana, or the dictionary form a conjugation comes from, is in romaji_japanese.txt (common JMdict
words). Parsing as romaji is not enough: on 2026-12-11 "monorepo" came out as ものれぽ. A word
that only looks Japanese stays English. The English lists are built by
scripts/build-romaji-english.py, the Japanese one by scripts/build-romaji-japanese.py. Any other
word turns Japanese only as the noun of a Japanese phrase, followed by a particle and then
Japanese ("Kobe ni ikimasu", "Tanaka-san desu"); "Go to Kobe" stays English. An English-looking
particle at the end of a phrase stays English when English follows.

Overrides are box values in ~/.config/diablo/local.env: DIABLO_SAY_ENGLISH lists words that always
stay English, DIABLO_SAY_JAPANESE words that are always romaji, both split by commas. A word with
a fixed reading belongs in DIABLO_SAY_AS (hub/saying.py), which runs first.
"""

import re
from functools import lru_cache
from pathlib import Path

from . import localenv
from .kana import CHARS

ENGLISH_PATH = Path(__file__).resolve().parent / "romaji_english.txt"
NAMES_PATH = Path(__file__).resolve().parent / "romaji_names.txt"
JAPANESE_PATH = Path(__file__).resolve().parent / "romaji_japanese.txt"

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
HONORIFICS = frozenset("san chan sama dono kun sensei senpai".split())
SAID_ALONE = frozenset({
    "はい", "いいえ", "うん", "ありがとう", "どうも", "おはよう", "こんにちわ", "こんにちは", "こんばんわ",
    "こんばんは", "おやすみ", "さようなら", "またね", "じゃあね", "すごい", "だいじょうぶ", "いいね", "よし",
    "もちろん", "すぐに", "りょうかい", "おつかれ", "おつかれさま", "がんばって", "がんばる", "ちょっと", "まって",
    "わかった", "わかりました", "ごめん", "ごめんなさい", "すみません", "おねがい", "おねがいします", "かわいい",
    "たのしい", "おいしい", "ただいま", "おかえり", "いただきます", "ごちそうさま", "はじめまして", "げんき",
    "なるほど", "ほんと", "ほんとう", "やった", "いくぞ", "よろしく", "かしこまりました", "そうですね",
})

_KANA = CHARS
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


_ROMAJI = {}
for _spelled, _kana in sorted(SYLLABLES.items(), key=lambda item: (len(item[0]), item[0]), reverse=True):
    _ROMAJI[_kana] = _spelled
_ROMAJI.update({"ぢ": "ji", "づ": "zu", "を": "o", "ゔ": "vu"})
_LONGEST_KANA = max(map(len, _ROMAJI))
_PUNCT = str.maketrans({"。": ".", "、": ",", "！": "!", "？": "?", "　": " ", "・": " ", "「": '"',
                        "」": '"', "『": '"', "』": '"', "（": "(", "）": ")", "：": ":", "；": ";", "〜": "-",
                        "～": "-", **{chr(0xFF10 + d): str(d) for d in range(10)}})


def _hiragana(text):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def from_kana(text):
    """The text with its kana in Hepburn letters, everything else kept, or None when it holds a
    character that has no Latin spelling here (kanji, a kana pair the table lacks)."""
    text = _hiragana(str(text).translate(_PUNCT))
    out, at, double = [], 0, False
    while at < len(text):
        char = text[at]
        if char == "っ":
            double, at = True, at + 1
            continue
        if char == "ー":
            vowel = next((c for c in reversed("".join(out)) if c in "aiueo"), "")
            out.append(vowel)
            at += 1
            continue
        if char == "ん":
            out.append("n")
            at += 1
            continue
        for size in range(min(_LONGEST_KANA, len(text) - at), 0, -1):
            spelled = _ROMAJI.get(text[at:at + size])
            if spelled:
                out.append(("t" if spelled.startswith("ch") else spelled[0]) * double + spelled)
                at += size
                break
        else:
            if _SCRIPT.match(char):
                return None
            out.append(char)
            at += 1
        double = False
    return "".join(out)


def _words(path):
    try:
        return frozenset(line.strip() for line in path.read_text(encoding="utf-8").splitlines()
                         if line.strip() and not line.startswith("#"))
    except OSError:
        return frozenset()


@lru_cache(maxsize=1)
def english():
    return _words(ENGLISH_PATH)


@lru_cache(maxsize=1)
def names():
    return _words(NAMES_PATH)


@lru_cache(maxsize=1)
def japanese():
    """{folded kana reading: inflection classes} of the common Japanese words."""
    found = {}
    try:
        lines = JAPANESE_PATH.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        reading, _, kinds = line.partition(" ")
        found.setdefault(short_vowels(reading), set()).update(filter(None, kinds.split(",")))
    return found


_O_ROW = set("おこごそぞとどのほぼぽもよろをょ")
_U_ROW = set("うくぐすずつづぬふぶぷむゆるゅ")


def short_vowels(kana):
    """The kana with long vowels cut short, so arigato finds ありがとう and Tokyo とうきょう."""
    out = []
    for char in kana:
        last = out[-1] if out else ""
        if char == "う" and (last in _O_ROW or last in _U_ROW) or char == "お" and last in _O_ROW:
            continue
        out.append(char)
    return "".join(out)


_GODAN = {"く": "かきけこ", "ぐ": "がぎげご", "す": "さしせそ", "つ": "たちてと", "ぬ": "なにねの",
          "ぶ": "ばびべぼ", "む": "まみめも", "る": "らりれろ", "う": "わいえお"}
_TE = {"く": "い", "ぐ": "い", "す": "し", "つ": "っ", "る": "っ", "う": "っ", "ぬ": "ん", "ぶ": "ん", "む": "ん"}
_POLITE = ("ます", "ました", "ません", "ませんでした", "ましょう", "たい")
_HONORIFIC = ("さん", "ちゃん", "くん", "さま", "せんぱい", "せんせい", "どの")


def _rules():
    """(ending of a conjugated form, ending of the form it comes from, classes that form may have,
    the class the conjugated form itself has, so it can be taken back further: 1 ichidan, 5 godan,
    i adjective, te and ta the te and ta forms)."""
    five = {"5", "5ks", "5aru"}
    rules = []
    for ending, kind in (("ない", "i"), ("なかった", "ta"), ("た", "ta"), ("て", "te"), ("れば", None),
                         ("よう", None), ("ろ", None), ("られる", "1"), ("させる", "1"), ("ず", None)):
        rules.append((ending, "る", {"1"}, kind))
    for ending in _POLITE:
        rules.append((ending, "る", {"1"}, "i" if ending == "たい" else None))
    for base, (a, i, e, o) in _GODAN.items():
        rules += [(a + "ない", base, five, "i"), (a + "なかった", base, five, "ta"), (e + "る", base, five, "1"),
                  (e + "ば", base, five, None), (o + "う", base, five, None), (a + "れる", base, five, "1"),
                  (a + "せる", base, five, "1"), (a + "ず", base, five, None), (e, base, five, None)]
        for ending in _POLITE:
            rules.append((i + ending, base, five, "i" if ending == "たい" else None))
        voiced = base in "ぐぬぶむ"
        rules += [(_TE[base] + ("で" if voiced else "て"), base, {"5", "5aru"}, "te"),
                  (_TE[base] + ("だ" if voiced else "た"), base, {"5", "5aru"}, "ta")]
    rules += [("って", "く", {"5ks"}, "te"), ("った", "く", {"5ks"}, "ta"), ("うて", "う", {"5us"}, "te"),
              ("うた", "う", {"5us"}, "ta")]
    for ending in _POLITE:
        rules.append(("い" + ending, "る", {"5aru"}, "i" if ending == "たい" else None))
    rules.append(("い", "る", {"5aru"}, None))
    for ending, kind in (("しない", "i"), ("した", "ta"), ("して", "te"), ("すれば", None), ("しよう", None),
                         ("される", "1"), ("させる", "1"), ("したい", "i"), ("せず", None)):
        rules.append((ending, "する", {"S"}, kind))
    for ending in _POLITE[:5]:
        rules.append(("し" + ending, "する", {"S"}, None))
    for ending, kind in (("こない", "i"), ("きた", "ta"), ("きて", "te"), ("くれば", None), ("こよう", None),
                         ("こられる", "1"), ("きます", None), ("きました", None), ("きません", None),
                         ("きたい", "i")):
        rules.append((ending, "くる", {"k"}, kind))
    for ending, kind in (("かった", "ta"), ("くて", "te"), ("く", None), ("ければ", None), ("くない", "i"),
                         ("そう", None), ("さ", None)):
        rules.append((ending, "い", {"i"}, kind))
    for te in ("て", "で"):
        rules += [(te + "いる", te, {"te"}, "1"), (te + "る", te, {"te"}, "1"), (te + "おく", te, {"te"}, "5"),
                  (te + "しまう", te, {"te"}, "5")]
    rules += [("ちゃう", "て", {"te"}, "5"), ("じゃう", "で", {"te"}, "5"), ("たら", "た", {"ta"}, None),
              ("だら", "だ", {"ta"}, None), ("たり", "た", {"ta"}, None), ("だり", "だ", {"ta"}, None)]
    rules += [(short_vowels(ending), base, kinds, own) for ending, base, kinds, own in rules if short_vowels(ending) != ending]
    return sorted(set((e, b, frozenset(k), o) for e, b, k, o in rules), key=lambda rule: len(rule[0]), reverse=True)


_RULES = _rules()


def _known(kana, kinds=None):
    words = japanese()
    found = words.get(short_vowels(kana))
    if found is not None and (kinds is None or found & kinds):
        return True
    return bool(kinds and "S" in kinds and kana.endswith("する") and "s" in words.get(short_vowels(kana[:-2]), ()))


def _conjugated(kana):
    seen, todo = set(), [(kana, None, 0)]
    while todo:
        form, kind, depth = todo.pop()
        for ending, base, kinds, own in _RULES:
            if not form.endswith(ending) or len(form) == len(ending) and base not in ("する", "くる"):
                continue
            if kind is not None and own != kind:
                continue
            stem = form[:len(form) - len(ending)] + base
            if _known(stem, kinds):
                return True
            for next_kind in kinds:
                if depth < 4 and (stem, next_kind) not in seen:
                    seen.add((stem, next_kind))
                    todo.append((stem, next_kind, depth + 1))
    return False


def is_japanese(word):
    """True when the romaji word is a common Japanese word, as written, conjugated, or with an
    honorific joined on (oniichan)."""
    kana = to_kana(word)
    if not kana:
        return False
    if _known(kana) or _conjugated(kana):
        return True
    for honorific in _HONORIFIC:
        stem = kana[:-len(honorific)]
        if kana.endswith(honorific) and len(stem) > 1 and (_known(stem) or _conjugated(stem)):
            return True
    return False


@lru_cache(maxsize=8)
def _listed(raw):
    return frozenset(part.strip().lower() for part in str(raw or "").split(",") if part.strip())


def _kind(word, opens):
    """'K' Japanese script, 'J' romaji, 'P' a particle that is also an English word, 'E' an
    English word or name that also parses, None not romaji. A capital inside a sentence marks a
    name (Wanda, San Jose), which stays English and is never pulled into a Japanese phrase."""
    if not word[:1].isascii() and _SCRIPT.match(word):
        return "K"
    if to_kana(word) is None:
        return None
    lower = word.lower()
    if lower in _listed(localenv.get("DIABLO_SAY_JAPANESE")):
        return "J"
    if lower in _listed(localenv.get("DIABLO_SAY_ENGLISH")):
        return None
    if len(word) > 1 and word.isupper():
        return None
    if word[:1].isupper():
        if not opens or lower in HONORIFICS:
            return None
        if lower in names():
            return "E"
    if lower in PARTICLES:
        return "P" if lower in english() else "J"
    if lower in english() or not is_japanese(lower):
        return "E"
    return "J"


def _chains(text):
    """Runs of romaji-shaped words joined by spaces or hyphens, each as ([(match, kind)], whether an
    English word follows right after)."""
    tokens = []
    for match in WORD.finditer(text):
        before = text[:match.start()].rstrip(" \t\"'“‘(*")
        tokens.append((match, _kind(match.group(0), not before or before[-1] in ".!?:;\n")))
    chain = []
    for index, (match, kind) in enumerate(tokens):
        joined = index > 0 and _JOIN.fullmatch(text[tokens[index - 1][0].end():match.start()])
        if chain and (kind is None or not joined):
            yield chain, bool(kind is None and joined)
            chain = []
        if kind is not None:
            chain.append((match, kind))
    if chain:
        yield chain, False


def _leads_into_japanese(chain, index):
    """An English-looking word followed by particles and then Japanese, like Kobe in "Kobe ni
    ikimasu", is the noun of a Japanese phrase."""
    after = index + 1
    if after >= len(chain) or chain[after][0].group(0).lower() not in PARTICLES:
        return False
    while after < len(chain):
        match, kind = chain[after]
        if kind in ("J", "K"):
            return True
        if match.group(0).lower() not in PARTICLES:
            return False
        after += 1
    return False


def _japanese_spans(chain, tail):
    said = []
    for index, (match, kind) in enumerate(chain):
        if kind == "E":
            said.append(_leads_into_japanese(chain, index))
        elif kind == "P":
            said.append(bool(said) and said[-1])
        else:
            said.append(True)
    spans, start = [], None
    for index, japanese in enumerate(said + [False]):
        if japanese and start is None:
            start = index
        elif not japanese and start is not None:
            end = index
            english_next = end < len(chain) or tail
            while english_next and end > start and chain[end - 1][1] == "P":
                end -= 1
            lone_short = end - start == 1 and len(chain[start][0].group(0)) <= 2 and chain[start][1] != "K"
            if not lone_short and any(kind in "JK" for _, kind in chain[start:end]):
                spans.append((start, end))
            start = None
    return spans


def for_speech(text):
    """The text with every romaji word or phrase in hiragana; English is left as written. Without
    the word lists nothing is changed, so a broken install never speaks English as kana."""
    if not text or not english() or not japanese():
        return text
    text = str(text)
    swaps = []
    for chain, tail in _chains(text):
        for start, end in _japanese_spans(chain, tail):
            for match, kind in chain[start:end]:
                kana = to_kana(match.group(0)) if kind != "K" else None
                if kana:
                    swaps.append((match.start(), match.end(), kana))
    for start, end, kana in reversed(swaps):
        text = text[:start] + kana + text[end:]
    return text

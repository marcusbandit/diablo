"""Readings for the kanji in a reply, for the furigana the app and the desktop draw above them.

The owner asked on 2026-12-11 for furigana everywhere Japanese is shown: he reads kana, not yet kanji.
The hub reads each text with Sudachi (sudachipy and its core dictionary), takes every word that has
a kanji in it and lines its reading up with the word, so the kana that are already written (the
okurigana of 食べ, the お of お疲れ様) get no reading of their own. A text gets a list of
[base, reading] pairs in the order the bases occur: base is a run of kanji, or the whole word when
the reading cannot be lined up, and reading is hiragana. A text without kanji gets [].

Clients ask with POST /v1/furigana and walk the pairs along the text as they draw it (docs/api.md,
"Furigana"). Without sudachipy the hub answers ok false and no readings, and the clients draw the
plain text.

words() cuts a text into the words the owner can tap for a card of one word
(hub/parts/practice/wordtap.py): a verb with its endings is one word, a particle or a mark one of its own.

READINGS overrides the dictionary for words whose everyday reading is not the one Sudachi picks,
such as 明日, which a beginner hears as あした.
"""

import logging
import re
import threading
from functools import lru_cache

from .kana import CHARS

logger = logging.getLogger("diablo.hub.furigana")

MAX_TEXTS = 40
MAX_CHARS = 8000
KANJI = "㐀-䶿一-鿿豈-﫿々"
_HAS_KANJI = re.compile(f"[{KANJI}]")
_PARTS = re.compile(f"[{KANJI}]+|[^{KANJI}]+")
_RUN = re.compile(f"[{KANJI}]+")
_CLOCK = re.compile(r"\d[:：.．/]$")
_JAPANESE = re.compile(f"[{CHARS}]")
_BENDS = ("動詞", "形容詞", "形状詞", "助動詞")
_ENDINGS = ("て", "で", "ちゃ", "じゃ", "ば")

READINGS = {
    "明日": "あした",
    "今日": "きょう",
    "昨日": "きのう",
    "一人": "ひとり",
    "二人": "ふたり",
    "大人": "おとな",
    "私": "わたし",
    "何時": "なんじ",
}
_NANI = ("が", "を", "も", "か", "に")
_HUNGRY = ("腹", "お腹", "おなか")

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


def _said(found):
    """How each morpheme of a line is read, where what stands beside it decides: 何 is なに before が, を, も, か and に, and a
    stomach that 空く is すく, never あく."""
    out = []
    for at, morpheme in enumerate(found):
        surface, reading = morpheme.surface(), morpheme.reading_form()
        after = found[at + 1].surface() if at + 1 < len(found) else ""
        if surface == "何" and after in _NANI:
            reading = "ナニ"
        elif surface.startswith("空") and reading.startswith("ア") and any(one.surface() in _HUNGRY for one in found[max(0, at - 3):at]):
            reading = "ス" + reading[1:]
        out.append(reading)
    return out


def _words(text):
    with _lock:
        reader = _tokenizer()
        if reader is None:
            return []
        tokenizer, mode = reader
        found = list(tokenizer.tokenize(text, mode))
        return list(zip([m.surface() for m in found], _said(found)))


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


def _leans(before, morpheme):
    """Whether a word is said as the end of the one before it: particles, endings, counters, the いる of ている,
    the する of 勉強する and every closing mark."""
    if before is None:
        return False
    kind, was = morpheme.part_of_speech(), before.part_of_speech()
    if kind[0] in ("補助記号", "記号"):
        return kind[1] != "括弧開"
    if kind[0] in ("助詞", "助動詞", "接尾辞") or kind[1] == "助動詞語幹" or was[0] == "接頭辞" or was[1] == "括弧開":
        return True
    if was[1] == "数詞":
        return kind[0] == "名詞"
    lemma = morpheme.normalized_form()
    return (lemma == "居る" and before.surface() in ("て", "で")
            or lemma == "無い" and kind[1] == "非自立可能" and was[0] in ("動詞", "形容詞", "助動詞")
            or lemma == "為る" and was[2] == "サ変可能")


@lru_cache(maxsize=512)
def _phrases(text):
    with _lock:
        tokenizer, mode = _tokenizer()
        found = list(tokenizer.tokenize(text, mode))
    out, before = [], None
    for morpheme in found:
        surface = morpheme.surface()
        if not surface:
            continue
        reading = surface if morpheme.part_of_speech()[0] == "補助記号" else morpheme.reading_form()
        if out and (_leans(before, morpheme) or surface[0].isdigit() and _CLOCK.search(out[-1][0])):
            out[-1] = (out[-1][0] + surface, out[-1][1] + reading)
        else:
            out.append((surface, reading))
        before = morpheme
    return tuple(out)


def phrases(text):
    """Japanese without spaces as the words it is said in, [(as written, reading in katakana)], each with the
    particles and endings that lean on it: 朝、 窓を 開けると、. The written ones joined are the text. Without a
    reader it is cut after its punctuation only, and the readings are the text itself."""
    text = str(text or "")
    if available():
        try:
            return list(_phrases(text))
        except Exception:
            logger.exception("could not cut a line into words")
    return [(part, part) for part in re.findall(r"[^、。！？]+[、。！？」』）]*|[、。！？」』）]+", text)]


def leans(text):
    """Whether a Japanese text opens with a word that belongs to what stands before it, as the の of 「T3の」."""
    if not available():
        return False
    with _lock:
        tokenizer, mode = _tokenizer()
        first = next(iter(tokenizer.tokenize(str(text or ""), mode)), None)
    return first is not None and first.part_of_speech()[0] in ("助詞", "助動詞", "接尾辞", "補助記号") and first.part_of_speech()[1] != "括弧開"


def _joins(word, before, morpheme):
    """Whether a morpheme is part of the word before it: what follows a prefix, a suffix such as 様, さん or 達,
    a counter after digits, the endings that conjugate a verb or adjective with the いる of ている, and the する
    of 勉強する. Particles never are, but for the て and で of 食べて."""
    kind = morpheme.part_of_speech()
    if word is None or word["kind"] != "word" or kind[0] in ("補助記号", "記号", "空白"):
        return False
    was = before.part_of_speech()
    if was[0] == "接頭辞":
        return kind[0] != "助詞"
    if kind[0] == "接尾辞":
        return True
    if was[1] == "数詞":
        return kind[0] == "名詞" and (kind[1] == "数詞" or kind[2] == "助数詞可能")
    if word["bends"]:
        return (kind[0] == "助動詞" or kind[1] == "助動詞語幹"
                or kind[1] == "接続助詞" and morpheme.surface() in _ENDINGS
                or kind[:2] == ("動詞", "非自立可能") and before.surface() in ("て", "で")
                or kind[:2] == ("形容詞", "非自立可能") and morpheme.normalized_form() == "無い")
    return was[2] == "サ変可能" and morpheme.normalized_form() == "為る"


def _lemma(morpheme):
    return morpheme.surface() if morpheme.is_oov() else morpheme.dictionary_form()


@lru_cache(maxsize=512)
def _cut(text):
    with _lock:
        tokenizer, mode = _tokenizer()
        found = list(tokenizer.tokenize(text, mode))
    said = {morpheme.begin(): reading for morpheme, reading in zip(found, _said(found))}
    out, word, before = [], None, None
    for morpheme in found:
        surface, kind = morpheme.surface(), morpheme.part_of_speech()
        if not surface:
            continue
        if kind[0] == "空白":
            word, before = None, morpheme
            continue
        if _joins(word, before, morpheme):
            word["parts"].append(morpheme)
            if word["stem"] is None:
                word["stem"] = morpheme
                word["bends"] = kind[0] in _BENDS
            elif morpheme.normalized_form() == "為る" and not word["bends"]:
                word["bends"] = word["does"] = True
        else:
            word = {"parts": [morpheme], "does": False,
                    "kind": "particle" if kind[0] == "助詞" else "mark" if kind[0] in ("補助記号", "記号") else "word"}
            word["stem"] = None if kind[0] == "接頭辞" else morpheme
            word["bends"] = kind[0] in _BENDS
            out.append(word)
        before = morpheme
    return tuple(_entry(word, said) for word in out)


def _entry(word, said):
    parts = word["parts"]
    surface = "".join(part.surface() for part in parts)
    if word["kind"] == "mark":
        return parts[0].begin(), parts[-1].end(), surface, surface, "", "mark"
    stem = word["stem"]
    if stem is not None and word["bends"]:
        lead = "".join(part.surface() for part in parts[:parts.index(stem)])
        lemma = lead + _lemma(stem) + ("する" if word["does"] else "")
    else:
        lemma = "".join(map(_lemma, parts))
    reading = READINGS.get(surface) or hiragana("".join(said[part.begin()] for part in parts))
    return parts[0].begin(), parts[-1].end(), surface, lemma, reading, word["kind"]


@lru_cache(maxsize=512)
def _is_thing(surface):
    """Whether a word is a noun or pronoun that names something, and no moment as 昨日 or まだ is."""
    with _lock:
        tokenizer, mode = _tokenizer()
        found = [morpheme.part_of_speech() for morpheme in tokenizer.tokenize(surface, mode)]
    return bool(found) and all(kind[0] in ("名詞", "代名詞", "接頭辞", "接尾辞") and kind[2] != "副詞可能" for kind in found)


def _needed(found):
    """The words of _cut() with はいりません or はいりますか after a noun as は and いりません or いりますか: it is what he does not
    need or is asked about, and only a bath is entered with no particle."""
    out = []
    for place, entry in enumerate(found):
        at, end, surface, lemma, _, kind = entry
        before = out[-1] if out else None
        if (kind == "word" and lemma == "はいる" and (surface.startswith("はいりません") or surface == "はいります" and [one[2] for one in found[place + 1:place + 2]] == ["か"]) and before and before[5] == "word" and before[1] == at
                and not before[2].endswith("風呂") and _is_thing(before[2])):
            out.append((at, at + 1, "は", "は", "は", "particle"))
            out.extend((at + 1 + start, at + 1 + stop, *rest) for start, stop, *rest in _cut(surface[1:]))
        else:
            out.append(entry)
    return out


def words(text):
    """The words of a Japanese text left to right, each {at, end, surface, lemma, reading, kind}, at and end in
    characters. A verb or adjective comes with the endings that conjugate it, a noun with its suffix, digits with
    their counter. kind is word, particle or mark; a mark has no reading. Stretches with no Japanese in them and
    spaces get no entry, and a text without a reader gets []."""
    text = str(text or "")[:MAX_CHARS]
    if not _JAPANESE.search(text) or not available():
        return []
    try:
        found = _needed(_cut(text))
    except Exception:
        logger.exception("could not cut %r into words", text[:80])
        return []
    return [{"at": at, "end": end, "surface": surface, "lemma": lemma, "reading": reading, "kind": kind}
            for at, end, surface, lemma, reading, kind in found if kind == "mark" or _JAPANESE.search(surface)]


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

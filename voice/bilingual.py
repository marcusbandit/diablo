"""Writes down a clip that holds English, Japanese or both, each in its own script.

Whisper is told one language for a whole decode. Told English, it writes clear Japanese in kana and
kanji, but Japanese with a foreign accent, or a few Japanese words inside an English sentence, comes
back as romaji, as English that sounds like it, or not at all. Turning that romaji into kana would
keep the mishearing, so the sound itself is heard again as Japanese.

The first pass is the English one, and an English line ends there at no extra cost. A line that
looks doubtful (`doubtful`) is cut at its pauses, the doubtful pieces are asked for their language,
and the Japanese pieces, or the Japanese words found inside an English piece, are decoded as Japanese
and put back in their place. Everything heard as English keeps its English words.

A decoder gives three things about one clip: `words(language, start, end)` is a Pass over a stretch
of it, in seconds, `pieces()` the (start, end) of the stretches between pauses, and
`language(start, end)` how likely a stretch is English and Japanese.

names are words that look Japanese and are not: the boxes, the personas and the words local.env
lists for the voice. The English pass writes them in many ways, so anything close to one is a name.
"""

import difflib
import re
from dataclasses import dataclass, field

from hub import furigana, japanese, romaji

LOW_LOGPROB = -0.55
LOST_WORD_S = 2.5
ENGLISH_SURE = 0.5
JAPANESE_SHARE = 0.3
JAPANESE_LIKELY = 0.25
JAPANESE_LEAST = 0.15
JAPANESE_ALONE = 0.5
WORD_SURE = 0.7
TOPIC_SURE = 0.9
GUESSED = 0.5
BRIDGE = 2
JOIN_S = 0.8
PAD_S = 0.12
MIN_S = 0.25
SHORTEST_S = 0.6
WORST_LOGPROB = -1.25
CHARS_PER_S = 14.0
SOUNDS_LIKE = 0.5
SHAPED_LETTERS = 4
NAME_LIKE = 0.66
NEARBY = 6
FEW_WORDS = 8

SCRIPT = re.compile("[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ々]")
NATIVE = re.compile("[\u3040-\u309f\u3400-\u4dbf\u4e00-\u9fff]")
INVENTED = re.compile("ご視聴|ご清聴|チャンネル登録|次の動画|字幕|お会いしましょう")
ABOUT = re.compile(r"\b(?:means?|meant|meaning|say|said|saying|word|translate|translation|japanese|kanji)\b", re.IGNORECASE)
LEADING = frozenset("wa ga wo".split())
ENDINGS = frozenset("ka ne yo na no wa ga o de desu des mas ni to mo".split())
ALONE = frozenset(romaji.short_vowels(word) for word in japanese.SAID_ALONE)
ENGLISH_TOO = frozenset("to no o de na a".split())
CLIPPED = re.compile(r"(?:mas|des|sh?ta)[ae]?$")
_SPACED = re.compile(r"[^\w]+")
_LETTERS = re.compile(r"[^\w'぀-ヿ一-鿿]+")


@dataclass
class Word:
    text: str
    start: float
    end: float
    sure: float = 1.0

    @property
    def bare(self):
        return _LETTERS.sub("", self.text)

    @property
    def middle(self):
        return (self.start + self.end) / 2


@dataclass
class Pass:
    text: str = ""
    words: list = field(default_factory=list)
    logprob: float = 0.0


@dataclass
class Piece:
    start: float
    end: float
    english: float
    japanese: float

    @property
    def share(self):
        total = self.english + self.japanese
        return self.japanese / total if total > 0 else 0.0


def is_name(word, names):
    """Whether a word is one of the names, or close enough to be one misheard."""
    lower = word.strip("'").lower()
    return lower in names or len(lower) > 4 and any(
        len(name) > 4 and difflib.SequenceMatcher(None, lower, name, autojunk=False).ratio() >= NAME_LIKE
        for name in names)


def is_japanese(word, names=frozenset()):
    """Whether a word of the English pass is Japanese: its script, or romaji that is a Japanese word
    and neither an English word nor a name."""
    bare = word.strip("'")
    if SCRIPT.search(bare):
        return True
    lower = bare.lower()
    if not bare or lower in romaji.names() or (len(bare) > 1 and bare.isupper()):
        return False
    if lower in romaji.english() or is_name(lower, names):
        return False
    return lower in romaji.PARTICLES or romaji.is_japanese(lower)


def shaped(word, names=frozenset()):
    """Whether a word that is no Japanese word, and no English word or name, is still built like one:
    Japanese syllables, with the last one clipped or smeared the way an English pass writes masu,
    desu and deshita."""
    lower = word.strip("'").lower()
    if len(lower) < SHAPED_LETTERS or word.isupper() or not lower.isascii() \
            or lower in romaji.names() or lower in romaji.english() or is_name(lower, names):
        return False
    if romaji.to_kana(lower):
        return True
    return bool(CLIPPED.search(lower) and (romaji.to_kana(lower + "u") or romaji.to_kana(lower[:-1] + "u")))


def doubtful(first, names=frozenset()):
    """Whether the English pass may have Japanese behind it: a Japanese word in it or one built like
    it, a short line it was not sure of, or a word stretched over seconds of speech it left out."""
    return (first.logprob < LOW_LOGPROB and len(first.words) <= FEW_WORDS
            or any(_suspect(word, names) for word in first.words))


def _foreign(word, names):
    return is_japanese(word.bare, names) or shaped(word.bare, names)


def _suspect(word, names):
    return _foreign(word, names) or word.end - word.start > LOST_WORD_S


def spans(words, names=frozenset(), loose=False):
    """(first, last, known) positions of the Japanese stretches inside an English piece. Words the pass
    was unsure of and the particles around a phrase join the Japanese beside them. One Japanese word
    alone inside English counts only when it is an everyday word of his, when the words around it talk
    about what a word means, or, when loose, always. known is False when nothing in the stretch is a
    Japanese word and it is only built like one; one such word alone never counts."""
    marks = [_foreign(word, names) for word in words]
    found = []
    for at, mark in enumerate(marks):
        if not mark:
            continue
        between = words[found[-1][1] + 1:at] if found else []
        if found and len(between) <= BRIDGE and all(_joins(word, names) for word in between):
            found[-1][1] = at
        else:
            found.append([at, at])
    kept = []
    for at, (first, last) in enumerate(found):
        floor = max(kept[-1][1] + 1 if kept else 0, first - BRIDGE)
        ceiling = found[at + 1][0] if at + 1 < len(found) else len(words)
        while first > floor and (_unsure(words[first - 1], names, GUESSED) or words[first - 1].bare.lower() in LEADING
                                 or words[first].bare.lower() in LEADING and words[first - 1].sure < TOPIC_SURE
                                 and not is_name(words[first - 1].bare, names)):
            first -= 1
        while last + 1 < ceiling and _joins(words[last + 1], names):
            last += 1
        inside = [word.bare for word in words[first:last + 1] if _foreign(word, names)]
        known = [word for word in inside if is_japanese(word, names)]
        if all(word.lower() in romaji.PARTICLES for word in inside) \
                or any(is_name("".join(word.bare for word in words[start:last + 1]), names)
                       for start in (max(0, first - 1), first)):
            continue
        if len(set(map(str.lower, inside))) == 1 and not SCRIPT.search(inside[0]):
            near = " ".join(word.bare for word in words[max(0, first - NEARBY):last + 1 + NEARBY])
            everyday = romaji.short_vowels(romaji.to_kana(inside[0]) or "") in ALONE
            if not known or not (everyday or loose or ABOUT.search(near)):
                continue
        kept.append((first, last, bool(known)))
    return kept


def _joins(word, names):
    """Whether a word beside a Japanese one may belong to it: a particle, one the pass was unsure of,
    or one that is spelled like Japanese too. to, no and the other particles that are English words
    count only when they were not heard clearly."""
    lower = word.bare.lower()
    if lower in ENDINGS and lower not in ENGLISH_TOO:
        return True
    return _unsure(word, names) or word.sure < TOPIC_SURE and romaji.to_kana(word.bare) is not None


def _unsure(word, names, below=WORD_SURE):
    return word.sure < below and bool(word.bare) and not is_name(word.bare, names)


def sounds_like(japanese_text, latin):
    """How alike a Japanese text and the letters of the English pass sound, 0 to 1. 1 when the kanji
    cannot be read here, so a box without a reader trusts the sound it heard."""
    kana = furigana.hiragana(furigana.in_kana(japanese_text))
    read = romaji.from_kana(re.sub(r"[^\u3040-\u30ff]", "", kana)) if not furigana.has_kanji(kana) else None
    letters = re.sub("[^a-z]", "", latin.lower())
    if not read or not letters:
        return 1.0
    plain = [text.translate(str.maketrans("lvcz", "rbks")) for text in (re.sub("[^a-z]", "", read), letters)]
    return difflib.SequenceMatcher(None, *plain, autojunk=False).ratio()


def believable(heard, seconds):
    """Whether a Japanese decode is what was said: Japanese script, not one of the lines Whisper
    makes up over noise, and not more than anyone says in that time."""
    text = heard.text.strip()
    return bool(SCRIPT.search(text)) and not INVENTED.search(text) and heard.logprob > WORST_LOGPROB \
        and len(text) <= 4 + CHARS_PER_S * seconds


def spelled_out(text):
    """Whether a Japanese decode is mostly katakana, the way it writes down the sound of English."""
    kana = SCRIPT.findall(text)
    return len(kana) > 2 and 3 * len(NATIVE.findall(text)) < len(kana)


def _said(words):
    return "".join(word.text for word in words).strip()


def _japanese(decoder, start, end):
    if end - start < SHORTEST_S:
        spare = (SHORTEST_S - (end - start)) / 2
        start, end = start - spare, end + spare
    start = max(0.0, start - PAD_S)
    heard = decoder.words("ja", start, end + PAD_S)
    latin = _SPACED.sub(" ", heard.text).split()
    if latin and not SCRIPT.search(heard.text) and all(is_japanese(word) for word in latin):
        heard = Pass(" ".join(romaji.to_kana(word) for word in latin), heard.words, heard.logprob)
    return heard.text.strip() if believable(heard, end - start) else ""


def _inside(decoder, words, names, loose):
    """An English piece with the Japanese words inside it heard again as Japanese. A stretch the
    English pass already wrote in Japanese stays as it is, and one whose words it knew keeps them, in
    kana, when the Japanese decode only spelled out the sound in katakana."""
    parts, at, changed = [], 0, False
    for first, last, known in spans(words, names, loose):
        latin = [word.bare for word in words[first:last + 1] if word.bare and not SCRIPT.search(word.bare)]
        if not latin:
            continue
        heard = _japanese(decoder, words[first].start, words[last].end)
        if known and NATIVE.search(heard) is None:
            kana = [romaji.to_kana(word) for word in latin]
            if all(kana) and all(is_japanese(word, names) for word in latin):
                heard = " ".join(kana)
        if not heard or not known and (not NATIVE.search(heard)
                                       or sounds_like(heard, "".join(latin)) < SOUNDS_LIKE):
            continue
        parts += [_said(words[at:first]), heard]
        at, changed = last + 1, True
    return " ".join(filter(None, parts + [_said(words[at:])])), changed


def _mixed(words, names):
    """Whether the English pass heard both languages in a piece: English words it was sure of beside
    Japanese ones, one when it wrote the Japanese in script itself and else two, and no word
    stretched over speech it left out."""
    sure = [word for word in words if len(word.bare) > 1 and word.sure >= WORD_SURE and not _foreign(word, names)]
    enough = 1 if any(SCRIPT.search(word.bare) for word in words) else 2
    return len(sure) >= enough and any(_foreign(word, names) for word in words) \
        and not any(word.end - word.start > LOST_WORD_S for word in words)


def _tag(piece, words, names, expected):
    """en, ja, or "" for a piece too unclear to tell, which goes with a Japanese neighbour. Japanese has
    to be likely in itself, not only likelier than English: English with an accent is often taken for
    a third language. A piece the English pass heard nothing in has to be likelier still."""
    if piece.english >= ENGLISH_SURE or _mixed(words, names):
        return "en"
    if not words:
        return "ja" if piece.japanese >= JAPANESE_ALONE else "en"
    if expected or any(is_japanese(word.bare, names) for word in words):
        return "ja"
    return "ja" if piece.japanese >= JAPANESE_LEAST and piece.share >= JAPANESE_SHARE else ""


def _settle(pieces, tags):
    """The unclear pieces take the Japanese of a piece right beside them, else they are English."""
    out = list(tags)
    for at, tag in enumerate(tags):
        if tag:
            continue
        beside = [other for other in (at - 1, at + 1) if 0 <= other < len(pieces) and tags[other] == "ja"
                  and max(pieces[at].start, pieces[other].start) - min(pieces[at].end, pieces[other].end) < JOIN_S]
        out[at] = "ja" if beside else "en"
    return out


def _joined(words):
    """The words with the rest of a hyphenated one put back on it."""
    out = []
    for word in words:
        if out and word.text.startswith("-"):
            last = out[-1]
            out[-1] = Word(last.text + word.text, last.start, word.end, min(last.sure, word.sure))
        else:
            out.append(word)
    return out


def _pieces(decoder, words, names, expected):
    """(pieces, the words under each). Only a piece with something doubtful in it, or with no words at
    all, is asked for its language; the rest is English."""
    stretches = [(start, end) for start, end in decoder.pieces() if end - start >= MIN_S]
    under = [[] for _ in stretches]
    for word in words if stretches else ():
        near = min(range(len(stretches)), key=lambda i: max(stretches[i][0] - word.middle,
                                                            word.middle - stretches[i][1], 0.0))
        under[near].append(word)
    few, pieces = len(words) <= FEW_WORDS, []
    for (start, end), inside in zip(stretches, under):
        ask = expected or few or not inside or any(_suspect(word, names) for word in inside)
        pieces.append(Piece(start, end, *(decoder.language(start, end) if ask else (1.0, 0.0))))
    return pieces, under


def transcribe(decoder, expected=False, names=frozenset()):
    """(text, how) for the clip. how is "en" when the English pass stands and "mixed" when some of it
    was heard again as Japanese. expected says a Japanese answer was asked for, so a piece that is not
    clearly English is heard as Japanese; it never says which words are expected."""
    first = decoder.words("en")
    first.words = _joined(first.words)
    if not expected and not doubtful(first, names):
        return first.text.strip(), "en"
    pieces, under = _pieces(decoder, first.words, names, expected)
    if not pieces:
        return first.text.strip(), "en"
    tags = _settle(pieces, [_tag(piece, words, names, expected) for piece, words in zip(pieces, under)])
    loose = expected or "ja" in tags and len(first.words) <= FEW_WORDS
    runs = []
    for piece, words, tag in zip(pieces, under, tags):
        if runs and runs[-1][0] == tag and piece.start - runs[-1][2] < JOIN_S:
            runs[-1][2] = piece.end
            runs[-1][3] += words
            runs[-1][4] = max(runs[-1][4], piece.japanese)
        else:
            runs.append([tag, piece.start, piece.end, list(words), piece.japanese])
    parts, changed = [], False
    for tag, start, end, words, sure in runs:
        if tag == "ja":
            heard = _japanese(decoder, start, end)
            if heard and (expected or sure >= JAPANESE_LIKELY or not spelled_out(heard)):
                parts.append(heard)
                changed = True
                continue
        text, some = _inside(decoder, words, names, loose)
        parts.append(text)
        changed = changed or some
    if not changed:
        return first.text.strip(), "en"
    return " ".join(filter(None, parts)), "mixed"

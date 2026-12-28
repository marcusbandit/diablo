"""What a line of his practice was understood as, held to what speech to text wrote down.

The tutor (hub/parts/practice/tutor.py) says what he most likely said, and he sees it under his own words. It is there to
repair a small sound the microphone got wrong, おまい for うまい or a last い that was cut off, and for nothing else (#1136).
So it is not left to the prompt: faithful() lines the two up mora by mora, by their reading, and gives back the transcript
when more than that has changed. A word left out, put in, moved or swapped is more, and so is a repair of his Japanese:
another particle, another ending of the same word, or another word than a real one he said. missing() names the parts of
the transcript the other leaves out, so the coach can ask for them again instead of answering the rest.
"""

import difflib
import re
import unicodedata

from . import answers, furigana, romaji

LOST = 4
PER_REPAIR = 5
TRIED_AGAIN = 0.75

_PART = re.compile(f"{answers.SCRIPT.pattern}+|[^\\W_]+(?:['’][^\\W_]+)*")
_MORA = re.compile("[ぁ-ゔ][ぁぃぅぇぉゃゅょゎ]?|ー")
_SAID_AS = {"は": "わ", "へ": "え", "を": "お"}
_SPELLED = str.maketrans("ゐゑをぢづ", "いえおじず")
_LONG = {"a": "あ", "i": "い", "u": "う", "e": "えい", "o": "おう"}
_POINTING = re.compile("[こそあど](?:れ|こ|の|ちら|んな|う)|だれ|なに|なん|いつ")
_CUT_OFF = ("い", "う", "ー", "ん", "っ")
_NEAR_VOWELS = {frozenset(pair) for pair in ("ou", "ie", "ao", "ae")}
_KINDS = ("kg", "szc", "tdcs", "hbpf", "mnb", "rdn", "wbu", "yj")


def _reading(word):
    if word["kind"] == "particle":
        return _SAID_AS.get(word["surface"], word["reading"])
    reading = furigana.hiragana(word["reading"] or word["surface"]).replace("わたくし", "わたし")
    return re.sub("^(こんにち|こんばん)は", r"\1わ", reading)


def _units(line, others=()):
    """The line as [{sound, word, at, end, last}] in order: one for each mora of its Japanese and one for each word in
    another script. A word in Latin letters that spells Japanese counts as Japanese, unless it stands in others too."""
    line, out = unicodedata.normalize("NFKC", str(line or "")), []
    for part in _PART.finditer(line):
        text = part.group()
        if answers.SCRIPT.search(text):
            found = furigana.words(text) or [{"at": 0, "end": len(text), "surface": text, "lemma": text, "reading": text, "kind": "word"}]
        else:
            kana = None if text.lower() in others else romaji.to_kana(text.lower())
            if not kana:
                out.append({"sound": text.lower().replace("’", "'"), "word": None, "at": part.start(), "end": part.end(), "last": True})
                continue
            found = [{"at": 0, "end": len(text), "surface": kana, "lemma": kana, "reading": kana, "kind": "word"}]
            if text.lower() in ("wa", "e", "o", "wo", "ga", "ni", "de", "to", "mo", "no"):
                found[0]["kind"] = "particle"
        spoken = [word for word in found if word["kind"] != "mark"]
        for word in spoken:
            morae = _MORA.findall(_reading(word).translate(_SPELLED))
            for at, mora in enumerate(morae):
                out.append({"sound": mora, "word": word, "at": part.start() + word["at"], "end": part.start() + word["end"],
                            "last": word is spoken[-1] and at == len(morae) - 1})
    return out, line


def _latin(line):
    return {word.lower() for word in _PART.findall(unicodedata.normalize("NFKC", str(line or ""))) if not answers.SCRIPT.search(word)}


def _letters(mora):
    """(consonant, vowel) of a mora: (k, a), ("", o), (sh, u)."""
    found = re.fullmatch("([^aiueo]*)([aiueo]?)", romaji.from_kana(mora) or "")
    return found.groups() if found else (mora, "")


def _alike(one, other):
    """Whether two morae are a slip of the microphone apart: the same vowel after a consonant of the same kind, or the same
    consonant with a vowel close by."""
    (begins, vowel), (starts, sound) = _letters(one), _letters(other)
    if not vowel or not sound:
        return False
    if vowel == sound:
        return bool(begins and starts) and any(begins[0] in kind and starts[0] in kind for kind in _KINDS)
    return begins[:1] == starts[:1] and frozenset((vowel, sound)) in _NEAR_VOWELS


def _only_length(units, at):
    """Whether a mora only makes the one before it longer, or the next one harder."""
    sound = units[at]["sound"]
    before = units[at - 1] if at else None
    return sound in ("ー", "っ") or bool(before and before["word"]) and sound in _LONG.get(_letters(before["sound"])[1], "")


def _steps(said, meant):
    """The two lines of units laid beside each other as [(place in said, place in meant)], None where one has nothing."""
    one, other = [unit["sound"] for unit in said], [unit["sound"] for unit in meant]
    cost = [[0.0] * (len(other) + 1) for _ in range(len(one) + 1)]
    for at in range(len(one) + 1):
        for to in range(len(other) + 1):
            if at and to:
                swap = 0.0 if one[at - 1] == other[to - 1] else 1.0 if said[at - 1]["word"] and meant[to - 1]["word"] and _alike(one[at - 1], other[to - 1]) else 2.5
                cost[at][to] = min(cost[at - 1][to - 1] + swap, cost[at - 1][to] + 1.2, cost[at][to - 1] + 1.2)
            elif at or to:
                cost[at][to] = 1.2 * (at + to)
    out, at, to = [], len(one), len(other)
    while at or to:
        if at and to:
            swap = 0.0 if one[at - 1] == other[to - 1] else 1.0 if said[at - 1]["word"] and meant[to - 1]["word"] and _alike(one[at - 1], other[to - 1]) else 2.5
            if abs(cost[at][to] - cost[at - 1][to - 1] - swap) < 1e-6:
                at, to = at - 1, to - 1
                out.append((at, to))
                continue
        if at and abs(cost[at][to] - cost[at - 1][to] - 1.2) < 1e-6:
            at -= 1
            out.append((at, None))
        else:
            to -= 1
            out.append((None, to))
    return out[::-1]


def _repairs(said, meant, known):
    """Whether the line meant is the one that was said but for small sounds the microphone got wrong."""
    swaps = 0
    for at, to in _steps(said, meant):
        one, other = said[at] if at is not None else None, meant[to] if to is not None else None
        if one and other and one["sound"] == other["sound"]:
            continue
        if one is None:
            before = next((unit for unit in reversed(said) if unit["word"] is not None and unit["at"] <= other["at"]), None) if not to else None
            beside = _beside(said, meant, to) or before
            if other["word"] is None or beside is None:
                return False
            if other["last"] and beside["last"] and other["sound"] in _CUT_OFF and other["word"]["kind"] != "particle":
                if _known(beside["word"], known):
                    return False
                continue
            if not _only_length(meant, to) or _real(beside["word"], other["word"], known):
                return False
            continue
        if other is None:
            if one["word"] is None or one["word"]["kind"] == "particle" or not _only_length(said, at) or one["word"]["surface"] in known:
                return False
            continue
        if one["word"] is None or other["word"] is None or not _alike(one["sound"], other["sound"]):
            return False
        if "particle" in (one["word"]["kind"], other["word"]["kind"]) or _real(one["word"], other["word"], known):
            return False
        swaps += 1
    return swaps <= max(1, len(said) // PER_REPAIR)


def _beside(said, meant, to):
    """The unit of what was said that stands where the one before this place of the other line does."""
    for at, other in _steps(said, meant):
        if other == to - 1 and at is not None:
            return said[at]
    return None


def _real(one, other, known):
    """Whether the word he said is one of its own, so writing the other in its place would put his Japanese right: another
    form of the same word, or a word he knows."""
    if one["lemma"] == other["lemma"]:
        return one["surface"] != other["surface"]
    return _known(one, known)


def _known(word, known):
    forms = {furigana.hiragana(word["reading"]), furigana.hiragana(word["surface"])}
    return bool(forms & known) or any(map(_POINTING.fullmatch, forms))


def faithful(meant, transcript, known=(), readings=()):
    """What his line is shown and kept as: meant when it only repairs small sounds of the transcript, else the transcript.
    known are the words he may well have said, in kana. A word or two written down as English may be a Japanese word, when it
    sounds like it or another of the readings wrote that word."""
    meant, transcript = " ".join(str(meant or "").split()), " ".join(str(transcript or "").split())
    if not meant or not transcript:
        return transcript
    said, _ = _units(transcript, _latin(meant))
    other, _ = _units(meant, _latin(transcript))
    if [unit["sound"] for unit in said] == [unit["sound"] for unit in other]:
        return meant
    if not answers.SCRIPT.search(transcript) and all(unit["word"] for unit in other) and answers.SCRIPT.search(meant):
        close = difflib.SequenceMatcher(None, answers.sound(transcript), answers.sound(meant), autojunk=False).ratio()
        agreed = any(answers.SCRIPT.search(one) and faithful(meant, one, known) == meant for one in readings)
        short = len(_PART.findall(transcript)) <= 2 and len(other) <= LOST
        if short and all(unit["word"] is None for unit in said) or short and agreed:
            return meant if agreed or close >= answers.CLOSE_SOUND else transcript
    return meant if _repairs(said, other, frozenset(map(furigana.hiragana, known))) else transcript


def missing(meant, transcript):
    """The stretches of Japanese in the transcript that the other line leaves out, as they were written, LOST morae or
    longer. One that sounds like something it does hold is only another try at it, and another form of a word it holds is
    not left out. With nothing in common the whole line was heard as something else, and there is no part to name."""
    said, line = _units(transcript, _latin(meant))
    other, _ = _units(meant, _latin(transcript))
    if not other:
        return []
    kept = set()
    for block in difflib.SequenceMatcher(None, [unit["sound"] for unit in said], [unit["sound"] for unit in other], autojunk=False).get_matching_blocks():
        if block.size > 1 or block.size == 1 and 1 in (len(said), len(other)):
            kept.update(range(block.a, block.a + block.size))
    if not kept:
        return []
    forms = {unit["word"]["lemma"] for unit in other if unit["word"]}
    out, run = [], []
    for at, unit in enumerate([*said, None]):
        if unit is not None and unit["word"] is not None and at not in kept and unit["word"]["lemma"] not in forms and answers.SCRIPT.search(line[unit["at"]:unit["end"]]):
            run.append(unit)
            continue
        if len(run) >= LOST:
            text = line[run[0]["at"]:run[-1]["end"]].strip(" 、。,.!?")
            if not _tried_again(text, meant):
                out.append(text)
        run = []
    return out


def _tried_again(text, meant):
    """Whether a stretch is one more go at what the other line holds: it sounds like a piece of it, or every piece of it
    is that line once more."""
    whole = answers.sound(meant)
    if answers.likeness(answers.sound(text), whole) >= TRIED_AGAIN:
        return True
    return all(difflib.SequenceMatcher(None, answers.sound(one), whole, autojunk=False).ratio() >= TRIED_AGAIN for one in _PART.findall(text))


def written(parts, transcript):
    """The parts that stand in the transcript as they are given and do not make up all of it, LOST morae or longer."""
    line, whole = _bare(transcript), len(_units(transcript)[0])
    found = [part for part in dict.fromkeys(str(one).strip(" 、。,.!?") for one in parts) if _bare(part) and _bare(part) in line and answers.SCRIPT.search(part)]
    sizes = [len(_units(part)[0]) for part in found]
    return [part for part, size in zip(found, sizes) if size >= LOST] if sum(sizes) + 1 < whole else []


def _bare(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", str(text or ""))).lower()

"""Which answers fit a question, which words may be asked for at all, and what a right answer may get.

The owner asked on 2026-12-28, after the coach had told him again that it wanted the other of two words for tasty: any
word that answers the question as asked is right, and he never hears which one was meant. None of that is left to the
wording of a prompt. What is particular to a language is in its profile (hub/lang/profile.py).

- asked_for() says whether a word may be the target of a question, and asks() the same of a practice line. A word with
  another asked in its place never is, in either direction, and neither is a small word or an ending by itself: sentence()
  finds the line it is asked in.
- others() are the words that answer an open question besides its own: those the profile names for the English the question
  asks for, and any word he knows that means just what this one means.
- agreed() is what may be said to a right answer. The sentence that says another word was wanted, or asks for the word
  again, goes, and so does one that brings up the word he did not choose.
- true_examples() takes an example out of a hint when it does not hold the thing it is to show.
"""

import re
from functools import lru_cache

from ... import answers, furigana, romaji
from . import language as languages

_WANTED = re.compile(
    r"\b(?:the|a) (?:word|one|answer|phrase) (?:that )?i(?:'m|'d| am| was| had)? (?:ask|want|mean|meant|need|after|look|hop|had|have|in mind)\w*|"
    r"\bi(?: was|'m| am)? (?:asked for|asking for|looking for|after|hoping for)\b|\bthis time i(?:'d)? (?:want|need|like)\b|"
    r"\bafter me\b|\b(?:say|try) it with me\b|\brepeat\b|\b(?:say|try|give)\b[^.?!]*\b(?:again|once more|one more time)\b|\b(?:once more|one more time)\b|"
    r"\b(?:another|different|other) word\b|\bnot quite\b|\bnot the (?:word|one)\b|\bshould (?:be|have been)\b", re.I)
_APART = re.compile(r"\b(?:casual\w*|polite\w*|formal\w*|informal\w*|gentl\w*|soft\w*|rough\w*|hearty|other|another|safer?) (?:\w+ )?(?:word|one|way)\b", re.I)
_BUT = re.compile(r"\s*[,;]?\s*\b(?:but|however|though|although)\b\s*,?\s*", re.I)
_CLIPPED = re.compile(r"\b(?:last|final|missing|needs?|dropp?\w*|lost|swallowed|cut|short|ending)\b", re.I)
_SHOWS = re.compile(r"\b(?:as|like|hear\w*|find|found|see|seen|use[ds]?|get|appears?|comes?|ends?)(?: it| that)? in\b|\bfor example\b|\bsuch as\b|"
                    r"\bthe same (?:\w+ )?(?:one|sound|word|ending|bit|piece|tag)\b", re.I)
_SENTENCE = re.compile(r".+?(?:[.?。？]+(?=\s|$)|$)")


@lru_cache(maxsize=4096)
def _read(code, word):
    return (languages.lang.get(code).read(word) if word else None) or word


def _kana(word):
    return _read(languages.active().code, str(word or ""))


def _instead():
    return {_kana(never): asked for never, asked in languages.active().asked_instead}


def asked_for(word):
    """Whether a word may be the target of a question at all."""
    return _kana(word) not in _instead()


def alone(word):
    """Whether a word can be the whole of an answer."""
    return word not in languages.active().leaning


def asks(item):
    """Whether a practice line may be asked: no word in it is one that is never asked for, and it is more than a small word."""
    names = [item["line"], *(word["word"] for word in item.get("words") or ())]
    return alone(item["line"]) and all(map(asked_for, names)) and not any(never in item["line"] for never, _ in languages.active().asked_instead)


def sound_item(item):
    """Whether a question kept from before may still be asked."""
    return asks(item) and (not item.get("target") or asked_for(item["target"]) and (alone(item["target"]) or item["line"] != item["target"]))


def holds(line, word):
    """Whether a line has a word in it, a word of one kana as a word of its own."""
    return word in line if len(word) > 1 else any(one["surface"] == word for one in languages.active().tokenize(line))


def spoken_in(text, word):
    """Whether his line has a small word in it. A line in Latin letters counts when all of it spells Japanese."""
    spelled = re.findall(r"[a-z]+", str(text or "").lower())
    if spelled and not answers.SCRIPT.search(text):
        kana = [romaji.to_kana(one) for one in spelled]
        return all(kana) and (word in kana or len(word) > 1 and word in "".join(kana))
    written = "".join(answers.SCRIPT.findall(str(text or "")))
    return holds(written, word) or len(word) > 1 and word in furigana.hiragana(furigana.in_kana(written))


def sentence(card, bank, aid=None, skip=()):
    """The practice line a small word or an ending is asked in, for that word alone, or None when there is none."""
    word = {"word": card["word"], "reading": card.get("reading") or card["word"], "meaning": card.get("meaning") or ""}
    found = [item for item in bank if item["line"] != card["word"] and holds(item["line"], card["word"])]
    found = [item for item in found if item["line"] not in skip] or found
    if found:
        return dict(min(found, key=lambda item: item["level"]), words=[word], whole=True)
    reading = languages.active().read(aid["sentence"]) if aid and aid["sentence"] != card["word"] and holds(aid["sentence"], card["word"]) else None
    return {"line": aid["sentence"], "reading": reading, "meaning": aid["meaning"], "level": 1, "accept": [aid["meaning"]], "words": [word], "whole": True} if reading else None


def names_unasked(text):
    """Whether a text brings up a word that is never asked for."""
    return any(never in text for never, _ in languages.active().asked_instead)


def sets_apart(question, item):
    """Whether a question for a word that has another beside it says which of the two is meant."""
    paired = {asked for _, asked in languages.active().asked_instead}
    return item.get("target") in paired and bool(_APART.search(question))


def _said_in(sense, question):
    return bool(sense) and f" {sense} " in f" {answers.plain(question, fold=False)} "


def _senses(meaning):
    return [answers.plain(part, fold=False) for part in re.split(r"[,;/](?![^(]*\))", str(meaning or "")) if "(" not in part and part.strip()]


def _means(meaning):
    """The first sense of a meaning, for comparing two words. What stands in brackets sets a word apart, so then there is none,
    but for how polite it is."""
    found = _senses(re.sub(r"\s*\((?:very )?(?:casual|polite|formal|informal)\)", "", str(meaning or "")).split(",")[0])
    return found[0] if found else ""


def others(item, question, known=()):
    """[(word, reading)] of the words that answer this question as well as its own. known are the words there are."""
    if item["kind"] not in answers.SPEAKING or item["kind"] == answers.REPLY or not item.get("target"):
        return []
    profile, target = languages.active(), item["target"]
    out = {}
    for never, asked in profile.asked_instead:
        for mine, other in ((never, asked), (asked, never)):
            if _kana(target) == _kana(mine):
                out[other if item["line"] == target else item["line"].replace(target, other)] = None
    if item["kind"] == answers.SAY and item["line"] == target and alone(target):
        meant = _means(next((word["meaning"] for word in item.get("words") or () if word["word"] == target), "") or item["meaning"])
        for senses, words in profile.one_for_another:
            if target in words and (meant in senses or any(_said_in(sense, question) for sense in senses)):
                out.update(dict.fromkeys(words))
        for word in known:
            if meant and _means(word["meaning"]) == meant:
                out[word["word"]] = None
    out.pop(target, None)
    return [(word, _kana(word)) for word in out]


def is_said(readings, words):
    """Whether one of the readings has one of the words in it, given as (word, reading)."""
    accepted = [one for word in words for one in word if one]
    for text in readings:
        parts = [text, *answers.SCRIPT_RUN.findall(str(text or ""))]
        if any(answers.said_right(part, accepted) == answers.RIGHT for part in parts) or any(answers.holds_word(text, *word) for word in words):
            return True
    return False


def _names(text, words):
    kana = furigana.hiragana(furigana.in_kana(text))
    return any(word and (word in text or len(reading) > 1 and furigana.hiragana(reading) in kana) for word, reading in words)


def agreed(say, unsaid=(), clipped=(), own=False):
    """What is left of a reply to a right answer once nothing in it takes the answer back, or "". unsaid are the (word, reading)
    he did not choose, clipped the words whose last sound the transcript lost. own says the answer was more than the bare
    word, so there is more to talk about: there a "but" is only taken out, since what follows may be worth hearing."""
    kept = []
    for part in (found.strip() for found in _SENTENCE.findall(str(say or ""))):
        if not part or _names(part, unsaid) or clipped and _CLIPPED.search(part):
            continue
        if _WANTED.search(part):
            break
        pieces = [piece.strip(" ,;") for piece in _BUT.split(part)]
        if len(pieces) > 1:
            if not own:
                continue
            pieces = [piece if piece[-1] in ".?。？" else f"{piece}." for piece in pieces if piece]
            part = " ".join(piece[:1].upper() + piece[1:] for piece in pieces)
        if any(re.search(re.escape(word[:-1]) + rf"(?!{answers.SCRIPT.pattern})", part) for word in clipped):
            continue
        kept.append(part)
    return " ".join(kept)


def true_examples(say, shown, sounds=""):
    """(the reply without the examples that lack what they are to show, whether one went). shown says whether a text holds the
    word asked for. An example of the Japanese named before it in the sentence shows that instead, and one of how the word
    begins has to begin so: sounds is its first kana."""
    parts = [part.strip() for part in _SENTENCE.findall(str(say or "")) if part.strip()]
    kept = []
    for part in parts:
        cue = _SHOWS.search(part)
        if cue and answers.SCRIPT.search(part[cue.start():]):
            before, example = part[:cue.start()], part[cue.start():]
            runs = [furigana.hiragana(furigana.in_kana(one)) for one in answers.SCRIPT_RUN.findall(example)]
            begins = sounds and re.search(r"\b(?:sounds?|begins?|starts?|first)\b", part, re.I) and any(one.startswith(furigana.hiragana(sounds)) for one in runs)
            if not (shown(example) or begins or any(one in example for one in answers.SCRIPT_RUN.findall(before))):
                continue
        kept.append(part)
    return " ".join(kept), len(kept) < len(parts)

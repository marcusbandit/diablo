"""What a screen needs to draw a Japanese text of practice: its furigana, and the colour of every word in it.

The owner asked on 2026-12-31 that each word wears how well he knows it inside questions, feedback and examples, kanji
and furigana alike. The hub says which stretch has which colour, so every screen draws the same. A word he was never
asked is new, a particle or a mark has no colour, and the word of the open question has none wherever the name of
its colour would answer it (practice.shown_colour()).
"""

import re

from ... import furigana
from . import coach, green, practice_aids, wordtap

LONG = 4
_KANA = re.compile("[ぁ-ゖァ-ヺー]+")
_ENDING = re.compile("(?:です|でした|だ|だった|でしょう)$")
_GLUE = ("です", "だ")


def colours():
    """{word: its colour} of every word he has met."""
    return {row["word"]: row["colour"] for row in coach.words(settled=False)}


def _readings():
    """{reading: the one word read so}, of his words and those the practice lines bring in, for a word written in kana."""
    out = {}
    for word in (*coach.BANK_WORDS, *coach.words(settled=False)):
        out.setdefault(furigana.hiragana(word["reading"] or word["word"]), set()).add(word["word"])
    return {reading: next(iter(words)) for reading, words in out.items() if len(words) == 1}


class Palette:
    """The colours of his words as they stand now, for every text of one look. hide is the word whose colour may not show."""

    def __init__(self, hide=""):
        self.known, self.read, self.hide = colours(), _readings(), hide
        self.names = set(self.known) | {word["word"] for item in coach.bank() for word in item["words"]} | set(practice_aids.AIDS)
        self.phrases = sorted((name for name in self.names if len(name) > 2), key=len, reverse=True)

    def _home(self, cut):
        """The word of his list a cut is, else its dictionary form."""
        bare = _ENDING.sub("", cut["surface"])
        for written in (cut["surface"], cut["lemma"], bare, bare[1:] if bare[:1] in ("お", "ご") else bare):
            if written in self.names:
                return written
        if _KANA.fullmatch(cut["surface"]):
            for said in (cut["surface"], cut["lemma"], bare):
                if furigana.hiragana(said) in self.read:
                    return self.read[furigana.hiragana(said)]
        return cut["lemma"]

    def _set(self, text, cuts):
        """The set phrases of his list in a text, [(at, end, phrase)]: a long one wherever it stands, a short one only where a word
        begins, each with the ending it runs into."""
        begins, out = {cut["at"] for cut in cuts}, []
        sizes = {cut["at"]: cut["end"] - cut["at"] for cut in cuts}
        for name in self.phrases:
            at = text.find(name)
            while at >= 0:
                end = next((cut["end"] for cut in cuts if cut["at"] < at + len(name) <= cut["end"]), at + len(name))
                fits = len(name) >= LONG or at in begins and len(name) > sizes[at]
                if fits and not any(at < other and one < end for one, other, _ in out):
                    out.append((at, end, name))
                at = text.find(name, at + 1)
        return out

    def found(self, text):
        """The words of a text as [(at, end, word of his list or dictionary form)], a set phrase as one, in characters."""
        cuts = furigana.words(text)
        out = self._set(text, cuts)
        taken = list(out)
        for cut in cuts:
            if cut["kind"] == "word" and cut["lemma"] not in _GLUE and not any(cut["at"] < end and at < cut["end"] for at, end, _ in taken):
                out.append((cut["at"], cut["end"], self._home(cut)))
        return sorted(out)

    def paint(self, text, reading=""):
        """{ruby: [[base, reading]], marks: [[at, end, colour]]} of a text, at and end in UTF-16 code units, or None for
        one with no Japanese in it. reading is how the whole of it is read, when that is known."""
        text = str(text or "")[:furigana.MAX_CHARS]
        found = self.found(text)
        if not found:
            return None
        place = wordtap.units(text)
        ruby = furigana.align(text, reading) if reading else []
        whole = [[text, furigana.hiragana(reading)]]
        return {"ruby": furigana.readings(text) if not ruby or ruby == whole and len(found) > 1 else ruby,
                "marks": [[place[at], place[end], self.known.get(word, green.NEW)] for at, end, word in found if word != self.hide]}


def holds(text, word, reading=""):
    """Whether a text has a word in it, conjugated or in kana too, so that showing it would show the word."""
    if not word:
        return False
    said = {furigana.hiragana(one) for one in (word, reading) if one}
    return word in text or any(cut["lemma"] == word or furigana.hiragana(cut["surface"]) in said or furigana.hiragana(cut["lemma"]) in said
                               for cut in furigana.words(text) if cut["kind"] == "word")

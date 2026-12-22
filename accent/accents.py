"""Which accents count as right for a line, from two dictionaries beside the one the contour comes from.

The contour on his screen is Open JTalk's (hub/parts/practice/pitch.py). Many words have two accents in use, and now and then that
dictionary has an old one. UniDic (BSD) and the Kanjium list (CC BY-SA 4.0), put together from printed accent
dictionaries, say which others there are. accepted() gives the accents that are right for every phrase, or None for a
phrase whose own accent no dictionary backs: that one is never called wrong.

Neither dictionary is in this repo: deploy/accent-install.sh fetches them to the box that runs the service."""

import functools
import re

KANA = re.compile("[ァ-ヶ]")
SPOKEN = re.compile("[ぁ-ゖー]")
STAYS = ("が", "を", "は", "も", "に", "へ", "で", "と", "の", "から", "まで", "か", "ね", "よ")
FALLS = ("です", "でした", "でしょう", "だ", "だった")
POLITE = {"ません": 2, "ましょう": 2, "まし": 1, "ます": 1}
SMALL = "ゃゅょぁぃぅぇぉゎ"
HEADS = ("名詞", "代名詞", "形状詞", "副詞", "感動詞", "連体詞", "接続詞", "動詞", "形容詞")
BENDS = ("動詞", "形容詞")


def hiragana(text):
    return KANA.sub(lambda one: chr(ord(one.group()) - 0x60), text or "")


def count(kana):
    return sum(char not in SMALL for char in hiragana(kana))


class Accents:
    def __init__(self, listed=None):
        import fugashi

        self.tagger = fugashi.Tagger()
        self.listed = listed
        self.find = functools.lru_cache(512)(self._find)

    def _find(self, word, reading):
        """The accents the Kanjium list gives a word with this reading."""
        if not self.listed:
            return ()
        with open(self.listed, encoding="utf-8") as file:
            for line in file:
                if line.startswith(f"{word}\t"):
                    _, kana, accents = line.rstrip("\n").split("\t")
                    if hiragana(kana or word) == reading:
                        return tuple(int(one) for one in re.findall(r"\d+", accents))
        return ()

    def words(self, line):
        """[(surface, reading, kind, whether it is in its dictionary form, its accents)] of a line, without its punctuation."""
        out = []
        for one in self.tagger(line):
            of = one.feature
            reading = hiragana(of.kana or one.surface)
            if not SPOKEN.search(reading):
                continue
            held = tuple(int(part) for part in str(of.aType or "").split(",") if part.strip().isdigit())
            plain = of.pos1 not in BENDS or one.surface == of.orthBase
            out.append((one.surface, reading, of.pos1, plain, tuple(dict.fromkeys(held + self.find(one.surface, reading)))))
        return out

    def accepted(self, line, contour, accent_of):
        """[[accent, ...] or None for each phrase of the contour]."""
        words = self.words(line)
        whole = [accent_of(phrase) for phrase in contour]
        sizes = [len(phrase["moras"]) for phrase in contour]
        if sum(count(reading) for _, reading, *_ in words) != sum(sizes):
            alone = self.find(line, hiragana("".join(mora for phrase in contour for mora, _ in phrase["moras"])))
            return [sorted({whole[0], *alone}) if len(contour) == 1 and whole[0] in alone else None for _ in contour]
        out, left = [], list(words)
        for accent, size in zip(whole, sizes):
            mine, room = [], size
            while left and room > 0:
                mine.append(left.pop(0))
                room -= count(mine[-1][1])
            out.append(None if room else self._phrase(mine, accent, size))
            if room:
                out += [None] * (len(contour) - len(out))
                break
        return out

    def _phrase(self, words, accent, size):
        polite = next((at for at, one in enumerate(words) if at and "".join(part[0] for part in words[at:]).startswith(tuple(POLITE)) and words[at - 1][2] in BENDS), 0)
        if polite:
            end = "".join(one[0] for one in words[polite:])
            stem = sum(count(one[1]) for one in words[:polite])
            rest = next(more for start, more in POLITE.items() if end.startswith(start))
            return [accent] if accent == stem + rest else None
        head, known, tail = self._head(words)
        if not known:
            return None
        out = {self._with(one, count(head), tail) for one in known}
        return sorted(out) if None not in out and self._same(accent, out, size) else None

    def _head(self, words):
        """(reading, accents, what follows) of the longest word the phrase opens with that a dictionary has."""
        for until in range(len(words), 0, -1):
            mine, rest = words[:until], words[until:]
            reading = "".join(one[1] for one in mine)
            known = self.find("".join(one[0] for one in mine), reading)
            if until == 1 and mine[0][2] in HEADS and mine[0][3]:
                known = mine[0][4]
            if known and not any(one[2] in HEADS for one in rest):
                return reading, known, "".join(one[0] for one in rest)
        return "", (), ""

    @staticmethod
    def _same(accent, known, size):
        return any(one == accent or {one, accent} <= {0, size} for one in known)

    @staticmethod
    def _with(accent, long, tail):
        """The accent of a word with what follows it: one that falls keeps its place, and after a flat word です
        brings a fall of its own. A fall on the last mora goes before の in most words, 男の, and stays in some, so
        there it is not known."""
        if accent == long and tail.startswith("の"):
            return None
        if accent or not tail:
            return accent
        if tail.startswith(FALLS[:3]):
            return long + 1 if not tail.startswith("でしょう") else None
        if tail.startswith(FALLS[3:]):
            return 0 if tail == "だ" else None
        return 0 if tail in STAYS else None

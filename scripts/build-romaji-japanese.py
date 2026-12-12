#!/usr/bin/env python3
"""Writes hub/romaji_japanese.txt: the hiragana readings of the common JMdict words, each with the
inflection classes hub/romaji.py needs to find a conjugated form (wakaranai, tabemashita) under its
dictionary form. A romaji word is said in Japanese only when it is one of these words.

    gh release download -R scriptin/jmdict-simplified -p 'jmdict-eng-common-*.json.zip'
    unzip jmdict-eng-common-*.json.zip
    scripts/build-romaji-japanese.py jmdict-eng-common-*.json

Katakana readings are kept, so Japanese-made words (konbini, terebi, geemu) are found; English
loanwords spelled as in English (tomato, piano, demo) are caught earlier by romaji_english.txt.
EXTRA holds the Japanese that JMdict lacks and English replies carry
(onii, Diablo's kufufu).
"""

import json
import re
import sys
from pathlib import Path

CLASSES = {"v1": "1", "v1-s": "1", "v5k-s": "5ks", "v5aru": "5aru", "v5r-i": "5", "v5u-s": "5us",
           "v5uru": "5", "vk": "k", "vs": "s", "vs-i": "S", "vs-s": "S", "vs-c": "S", "adj-i": "i",
           "adj-ix": "i"}
EXTRA = set("おにい おねえ おにいちゃん おねえちゃん いくぞ ごめんなさい つんでれ ふふ ふふふ くふふ".split())
_KANA = re.compile("[\u3041-\u3096\u30a1-\u30f6\u30fc]+")
_VOWEL = {**{c: "あ" for c in "あかがさざただなはばぱまやゃらわぁ"}, **{c: "い" for c in "いきぎしじちぢにひびぴみりぃ"},
          **{c: "う" for c in "うくぐすずつづぬふぶぷむゆゅるぅ"}, **{c: "え" for c in "えけげせぜてでねへべぺめれぇ"},
          **{c: "お" for c in "おこごそぞとどのほぼぽもよょろをぉ"}}


def hiragana(text):
    """The reading in hiragana with ー written as the vowel it lengthens (ゲーム, げえむ), the way
    romaji spells it."""
    out = []
    for char in text:
        char = chr(ord(char) - 0x60) if "\u30a1" <= char <= "\u30f6" else char
        if char == "ー":
            char = _VOWEL.get(out[-1] if out else "", "")
        out.append(char)
    return "".join(out)


def classes(pos):
    found = set()
    for tag in pos:
        if tag in CLASSES:
            found.add(CLASSES[tag])
        elif re.fullmatch(r"v5[kgsntbmru]", tag):
            found.add("5")
    return found


def main(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    readings = {}
    for word in data["words"]:
        for kana in word["kana"]:
            if not _KANA.fullmatch(kana["text"]):
                continue
            text = hiragana(kana["text"])
            pos = [tag for sense in word["sense"] for tag in sense["partOfSpeech"]
                   if "*" in sense["appliesToKana"] or kana["text"] in sense["appliesToKana"]]
            readings.setdefault(text, set()).update(classes(pos))
            if text.endswith("は"):
                readings.setdefault(text[:-1] + "わ", set())
    for text in EXTRA:
        readings.setdefault(text, set())
    out = Path(__file__).resolve().parent.parent / "hub" / "romaji_japanese.txt"
    lines = [f"{text} {','.join(sorted(kinds))}".rstrip() for text, kinds in sorted(readings.items())]
    out.write_text(f"# Common words from JMdict {data.get('dictDate', '')}, EDRDG, CC BY-SA 4.0 "
                   "(https://www.edrdg.org/edrdg/licence.html); scripts/build-romaji-japanese.py\n"
                   + "\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(lines)} readings in {out.name}")


if __name__ == "__main__":
    main(sys.argv[1])

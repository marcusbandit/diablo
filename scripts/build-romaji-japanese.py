#!/usr/bin/env python3
"""Writes hub/romaji_japanese.txt: the hiragana readings of the common JMdict words, each with the
inflection classes hub/romaji.py needs to find a conjugated form (wakaranai, tabemashita) under its
dictionary form. A romaji word is said in Japanese only when it is one of these words.

    gh release download -R scriptin/jmdict-simplified -p 'jmdict-eng-common-*.json.zip'
    unzip jmdict-eng-common-*.json.zip
    scripts/build-romaji-japanese.py jmdict-eng-common-*.json

Readings in katakana are left out: those are loanwords (トマト, ピアノ, デモ), and English text
spells them as English words. EXTRA holds the Japanese that JMdict lacks and English replies carry
(onii, Diablo's kufufu).
"""

import json
import re
import sys
from pathlib import Path

CLASSES = {"v1": "1", "v1-s": "1", "v5k-s": "5ks", "v5aru": "5aru", "v5r-i": "5", "v5u-s": "5", "vk": "k",
           "vs": "s", "vs-i": "S", "vs-s": "S", "adj-i": "i", "adj-ix": "i"}
EXTRA = set("おにい おねえ いくぞ ふふ ふふふ くふふ".split())
_HIRAGANA = re.compile("[ぁ-ゖー]+")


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
        pos = [tag for sense in word["sense"] for tag in sense["partOfSpeech"]]
        for kana in word["kana"]:
            text = kana["text"]
            if not _HIRAGANA.fullmatch(text):
                continue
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

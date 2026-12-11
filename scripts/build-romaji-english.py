#!/usr/bin/env python3
"""Writes hub/romaji_english.txt and hub/romaji_names.txt: the English words and the names that
also parse as romaji, so hub/romaji.py leaves them English.

    curl -sSfLO https://raw.githubusercontent.com/first20hours/google-10000-english/master/20k.txt
    curl -sSfLO https://raw.githubusercontent.com/dwyl/english-words/master/words_alpha.txt
    curl -sSfL -o first-names.txt https://raw.githubusercontent.com/dominictarr/random-name/master/first-names.txt
    curl -sSfL -o last-names.txt https://raw.githubusercontent.com/dominictarr/random-name/master/names.txt
    scripts/build-romaji-english.py 20k.txt words_alpha.txt first-names.txt last-names.txt

A word counts as English when it is in the 20k list, the dictionary, or EXTRA, the slang, loans
and tech words they miss. Japanese words that
English text carries (arigato, sugoi, doko) are left out of both lists.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import romaji

JAPANESE = set("""arigato arigatou sayonara sayounara konnichiwa konbanwa ohayo ohayou oyasumi sugoi
kawaii baka nani desu domo doumo gomen gomenasai itadakimasu kanpai onegai sumimasen hai iie
daijoubu daijobu yamete senpai kun chan san sama dono nee onii onee kami neko inu baka yokatta
ganbatte ganbare mochiron naruhodo honto hontou sou souka maji yatta ikuzo doko naze kore koko soko
asoko dore nani mata suki kudasai gozaimasu genki oishii""".split())

EXTRA = set("""outta doin gotcha hiya betcha homie wannabe noone ketamine chemo makin runnin hangin
watchin seein keepin shakin happenin jumpin nooo noooo hahaha emoji ikea ramen soju papi poo pepe
areyou foryou doyou anime emoji karaoke kimono tsunami repo deno tokio pinia hono kimi sudo eon bonobo
pinene matcha gyoza udon soba edamame mochi onigiri futon yuzu katsu dashi shiitake bento kaizen
netto""".split())


def words(path, column=0):
    for line in Path(path).read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split()
        if parts:
            yield parts[column].strip().lower()


def write(name, kept, what):
    out = Path(__file__).resolve().parent.parent / "hub" / name
    out.write_text(f"# {what} that also parse as romaji; scripts/build-romaji-english.py\n"
                   + "\n".join(sorted(kept)) + "\n", encoding="utf-8")
    print(f"{len(kept)} words in {out.name}")


def romaji_shaped(found):
    return {w for w in found if w.isalpha() and w.isascii() and w not in JAPANESE and romaji.to_kana(w)}


def main(common, dictionary, first, last):
    english = romaji_shaped(set(words(common)) | set(words(dictionary)) | EXTRA)
    write("romaji_english.txt", english, "English words")
    write("romaji_names.txt", romaji_shaped(set(words(first)) | set(words(last))) - english, "Names")


if __name__ == "__main__":
    main(*sys.argv[1:5])

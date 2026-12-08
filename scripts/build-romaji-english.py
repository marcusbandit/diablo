#!/usr/bin/env python3
"""Writes hub/romaji_english.txt: the English words that also parse as romaji, so hub/romaji.py
leaves them English.

    curl -sSfLO https://raw.githubusercontent.com/first20hours/google-10000-english/master/20k.txt
    curl -sSfLO https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/en/en_50k.txt
    curl -sSfLO https://raw.githubusercontent.com/dwyl/english-words/master/words_alpha.txt
    scripts/build-romaji-english.py 20k.txt en_50k.txt words_alpha.txt

A word counts as English when it is in the 20k list, or in the 50k subtitle list and the
dictionary both, or in EXTRA, the slang, loans and tech words the two miss. Japanese words
that English subtitles carry (arigato, sugoi) are left out.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import romaji

JAPANESE = set("""arigato arigatou sayonara sayounara konnichiwa konbanwa ohayo ohayou oyasumi sugoi
kawaii baka nani desu domo doumo gomen gomenasai itadakimasu kanpai onegai sumimasen hai iie
daijoubu daijobu yamete senpai kun chan san sama dono nee onii onee kami neko inu baka yokatta
ganbatte ganbare mochiron naruhodo honto hontou sou souka maji yatta ikuzo""".split())

EXTRA = set("""outta doin gotcha hiya betcha homie wannabe noone ketamine chemo makin runnin hangin
watchin seein keepin shakin happenin jumpin nooo noooo hahaha emoji ikea ramen soju papi poo pepe
areyou foryou doyou anime emoji karaoke kimono tsunami repo deno tokio pinia hono kimi sudo eon bonobo
pinene""".split())


def words(path, column=0):
    for line in Path(path).read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split()
        if parts:
            yield parts[column].strip().lower()


def main(common, subtitles, dictionary):
    known = set(words(dictionary))
    english = set(words(common)) | (set(words(subtitles)) & known) | EXTRA
    kept = sorted(w for w in english if w.isalpha() and w.isascii() and w not in JAPANESE
                  and romaji.to_kana(w) is not None)
    out = Path(__file__).resolve().parent.parent / "hub" / "romaji_english.txt"
    out.write_text("# English words that also parse as romaji; scripts/build-romaji-english.py\n"
                   + "\n".join(kept) + "\n", encoding="utf-8")
    print(f"{len(kept)} words in {out.name}")


if __name__ == "__main__":
    main(*sys.argv[1:4])

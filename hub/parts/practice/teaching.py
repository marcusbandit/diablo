"""What a word is taught with: a short example sentence and something to remember it by.

The owner asked on 2026-12-13 that practice teach and not only grade. So a word he misses gets both, right after
its meaning, and a sentence whenever he asks for one. Both are ready before they are needed, so he never waits
for a model: those of the everyday words ship with the hub (hub/parts/practice/practice_aids.py), Opus writes those of any
other word in the background (fill()), and until it has, a sentence is put together here. A sentence always
holds the word as it is written, so he hears it in use.
"""

import asyncio
import json
import re

from ... import answers
from . import coach, practice_aids, practice_scenes
from . import store

ASK = 12
SENTENCE_CHARS = 24
MEANING_WORDS = 12
TIP_WORDS = 22
JAPANESE = re.compile("[぀-ヿ㐀-䶿一-鿿々、]+")
WRITER = (
    "You write what a beginner in Japanese hears right after he missed a word: a sentence with it and one thing to remember it by. "
    "It is only heard, never read, so keep it short. You get a JSON list of words and reply with a JSON list and nothing else, one entry for "
    "each: {\"word\": as given, \"sentence\": a natural Japanese sentence that holds the word exactly as given, not conjugated, at most 16 "
    "characters, with only very common words besides it and no full stop, \"translation\": the whole sentence in English, at most 8 words, "
    "\"tip\": one English sentence of at most 16 words that always starts with the word itself in Japanese, and gives a hook for the ear: an "
    "English word its reading sounds like, tied to the meaning in a small picture, or else the spoken parts it is made of and what they mean}.\n"
    "Example: {\"word\": \"ふくろ\", \"sentence\": \"ふくろをください\", \"translation\": \"please give me a bag\", \"tip\": \"ふくろ sounds like full crow, "
    "so picture a crow stuffing snacks into a bag.\"}\n"
    "Another tip: \"歯医者 is ha, tooth, and isha, doctor.\"\n"
    "The tip holds no Japanese but the word itself, and nothing about how it is written: no kanji, radicals or strokes. What it "
    "says about the word is true. Plain, calm words. No exclamation marks, no dashes, no quotes, no brackets."
)
WRITTEN = re.compile(r"\b(?:kanji|radicals?|characters?|strokes?|written)\b", re.I)
_asked = set()


def of(word):
    """{sentence, meaning, tip} of a word, or None while there is none."""
    return practice_aids.AIDS.get(word) or store.coach_aids().get(word)


def sentences(word, meaning="", line="", without=""):
    """[(sentence, its English)] with the word in it, the best first, and never empty. line is the practice
    line he has just heard, and without a word none of them may hold, since it is asked next."""
    aid = of(word)
    found = [(aid["sentence"], aid["meaning"])] if aid else []
    found += [(item["line"], item["meaning"]) for item in coach.bank()
              if word in item["line"] and item["line"] not in (word, line) and any(part["word"] == word for part in item["words"])]
    found = [one for one in dict.fromkeys(found) if not without or without in word or without not in one[0]]
    return found or [(f"先生は{word}と言いました", f"the teacher said {meaning}")]


def scene(item):
    """The little scene an item is asked in, or "" while there is none written for it: one where he needs the word,
    or one where he hears it."""
    found = practice_scenes.SCENES.get(item["line"]) or {}
    return found.get({answers.SAY: "say", answers.MEAN: "mean"}.get(item["kind"]), "")


def missing(words):
    """The words among these that have neither, and that Opus has not answered about since the hub started."""
    written = store.coach_aids()
    return [word for word in dict.fromkeys(words) if word not in practice_aids.AIDS and word not in written and word not in _asked]


def _plain(text):
    text = re.sub("\\s*[" + chr(8212) + chr(8211) + "]\\s*", ", ", str(text or ""))
    return " ".join(re.sub(r"[*_#`|\"!！]+", "", text).split())


def written(raw, words):
    """The usable aids in what Opus wrote, {word: aid}."""
    try:
        rows = json.loads(raw[raw.index("["):raw.rindex("]") + 1])
    except (ValueError, TypeError):
        return {}
    out = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        word, sentence, meaning, tip = (_plain(row.get(key)).rstrip("" if key == "tip" else "。.") for key in ("word", "sentence", "translation", "tip"))
        good = (word in words and word in sentence and sentence != word and len(sentence) <= SENTENCE_CHARS and JAPANESE.fullmatch(sentence)
                and 0 < len(meaning.split()) <= MEANING_WORDS and word in tip and len(tip.split()) <= TIP_WORDS
                and not JAPANESE.search(tip.replace(word, "")) and not WRITTEN.search(tip))
        if good:
            out[word] = {"sentence": sentence, "meaning": meaning, "tip": tip if tip.endswith(".") else f"{tip}."}
    return out


async def fill(ask, held, first, now):
    """Has Opus write aids for words that have none: those of first, then every word he has met, then the
    words of the lines it wrote. Returns how many came."""
    def wanted():
        met = [(word, card["reading"], card["meaning"]) for side in held.values() for word, card in side.items()]
        bank = [(word["word"], word["reading"], word["meaning"]) for item in coach.bank() for word in item["words"]]
        known = {word: (reading, meaning) for word, reading, meaning in reversed(met + bank)}
        return [(word, *known[word]) for word in missing([word for word in first if word in known] + [word for word, *_ in met + bank])][:ASK]

    rows = await asyncio.to_thread(wanted)
    if not rows:
        return 0
    _asked.update(word for word, *_ in rows)
    try:
        raw = await asyncio.wait_for(ask(json.dumps([{"word": word, "reading": reading, "meaning": meaning} for word, reading, meaning in rows], ensure_ascii=False)), 90)
    except Exception:
        _asked.difference_update(word for word, *_ in rows)
        raise
    aids = written(raw, {word for word, *_ in rows})
    await asyncio.to_thread(store.coach_aids_add, aids, now)
    return len(aids)

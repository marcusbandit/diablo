"""What a word is taught with: a short example sentence and something to remember it by.

The owner asked on 2026-12-13 that practice teach and not only grade. So a word he misses gets both, right after
its meaning, and a sentence whenever he asks for one. Both are ready before they are needed, so he never waits
for a model: those of the everyday words ship with the hub (hub/parts/practice/practice_aids.py), Opus writes those of any
other word in the background (fill()), and until it has, a sentence is put together here. A sentence always
holds the word as it is written, so he hears it in use.

A word's card and the screens of practice show more than one sentence (examples()), and only sentences that were
checked: those of the everyday words ship with the hub (hub/parts/practice/practice_examples.py), and for any other word
Opus writes MORE_ASK, the furigana of each must be what it says it reads as, and a second reader that did not write them
lets each one through or not (fill_examples()).
"""

import asyncio
import json
import re

from ... import answers, furigana
from . import coach, practice_aids, practice_examples, practice_scenes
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
MORE_ASK = 5
EXAMPLES_KEPT = 4
MORE_WRITER = (
    "You write example sentences for the word cards of a beginner in Japanese. You get a JSON list of words with their reading and meaning and reply with a JSON list and nothing "
    "else, four entries for each word: {\"word\": as given, \"sentence\": a natural Japanese sentence that a native would really say, true to the meaning given, that holds "
    "the word exactly as given, not conjugated, at most 18 characters, with only very common words besides it, no question mark and no full stop, \"reading\": the whole sentence in "
    "hiragana with katakana words as they are, \"translation\": the whole sentence in English, at most 9 words, no full stop}. The four of a word differ in situation and in "
    "grammar: a question, a negative, a past or a request where it fits. No names of people or places, no digits, no Latin letters, no dashes."
)
CHECKER = (
    "You are a strict native Japanese proofreader. You get a JSON list of example sentences for a beginner's word cards, each {\"id\", \"word\", \"word_meaning\", \"sentence\", "
    "\"reading\", \"translation\"}, written by somebody else. An entry is good only when all of this holds: the sentence is grammatical and something a native would say, the word is used "
    "in the meaning given, the reading is right for every kanji in it, and the translation says what the sentence says. When you doubt any of it, it is not good. "
    "Reply with a JSON list of the ids of the good ones and nothing else, [] when there are none."
)
_asked = set()
_asked_more = set()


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
    return found or [plain_sentence(word, meaning)]


def plain_sentence(word, meaning):
    """A sentence any word fits in."""
    return f"先生は{word}と言いました", f"the teacher said {meaning}"


def _shipped(word):
    aid = practice_aids.AIDS.get(word)
    if not aid:
        return []
    first = {"sentence": aid["sentence"], "reading": furigana.in_kana(aid["sentence"]), "meaning": aid["meaning"]}
    return [first, *practice_examples.EXAMPLES.get(word, ())]


def examples(word):
    """The checked sentences of a word, [{sentence, reading, meaning}], the shipped ones first, or []."""
    return _shipped(word) or store.coach_examples(coach.language()).get(word, [])[:EXAMPLES_KEPT]


def is_example(sentence):
    """Whether a sentence is one of those he may be shown."""
    return sentence in _SENTENCES or any(sentence == one["sentence"] for rows in store.coach_examples(coach.language()).values() for one in rows)


_SENTENCES = {row[1] for row in (*practice_aids.ROWS, *practice_examples.ROWS)}


def checked(raw, words):
    """The sentences in what Opus wrote that hold what can be checked here, [{word, sentence, reading, meaning}]: each has its word
    in it, is short and plain, and is read by the furigana he will see just as it says itself. words is {word: meaning}."""
    try:
        rows = json.loads(raw[raw.index("["):raw.rindex("]") + 1])
    except (ValueError, TypeError):
        return []
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        word, sentence, reading, meaning = (_plain(row.get(key)).rstrip("。.") for key in ("word", "sentence", "reading", "translation"))
        if (word in words and word in sentence and sentence != word and len(sentence) <= SENTENCE_CHARS and JAPANESE.fullmatch(sentence)
                and 0 < len(meaning.split()) <= MEANING_WORDS and not JAPANESE.search(meaning)
                and furigana.hiragana(furigana.in_kana(sentence)) == furigana.hiragana(reading) and not any(one["sentence"] == sentence for one in out)):
            out.append({"word": word, "sentence": sentence, "reading": furigana.hiragana(reading), "meaning": meaning})
    return out


def let_through(raw, rows):
    """The sentences the second reader found good."""
    try:
        good = json.loads(raw[raw.index("["):raw.rindex("]") + 1])
    except (ValueError, TypeError):
        return []
    good = {one for one in good if isinstance(one, int) and not isinstance(one, bool)} if isinstance(good, list) else set()
    return [row for at, row in enumerate(rows) if at in good]


async def fill_examples(ask, check, held, first, now):
    """Has sentences written and checked for words that have none: those of first, then every word he has met. Returns how many
    passed. A word is asked for once in the life of the hub, so one that never passes is no lasting cost."""
    def wanted():
        have = store.coach_examples(coach.language())
        met = {word: card for side in held.values() for word, card in side.items()}
        names = [word for word in dict.fromkeys([*first, *met]) if word in met and word not in practice_aids.AIDS and word not in have and word not in _asked_more]
        return [{"word": word, "reading": met[word]["reading"], "meaning": met[word]["meaning"]} for word in names[:MORE_ASK]]

    words = await asyncio.to_thread(wanted) if furigana.available() else []
    if not words:
        return 0
    _asked_more.update(row["word"] for row in words)
    try:
        raw = await asyncio.wait_for(ask(json.dumps(words, ensure_ascii=False)), 120)
        meanings = {row["word"]: row["meaning"] for row in words}
        rows = await asyncio.to_thread(checked, raw, meanings)
        if not rows:
            return 0
        judged = await asyncio.wait_for(check(json.dumps([{"id": at, "word": row["word"], "word_meaning": meanings[row["word"]], "sentence": row["sentence"],
                                                           "reading": row["reading"], "translation": row["meaning"]} for at, row in enumerate(rows)], ensure_ascii=False)), 120)
    except Exception:
        _asked_more.difference_update(row["word"] for row in words)
        raise
    good = let_through(judged, rows)
    await asyncio.to_thread(store.coach_examples_add, good, now, coach.language())
    return len(good)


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

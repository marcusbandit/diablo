"""What a word he has never met is taught with, right after his first guess at it.

The owner asked on 2026-12-31 that a new word be taught and not only asked: how it is read, what it means, where the
voice falls and the word in a sentence read aloud. The words are ready before he answers (practice._plan()), so
their audio is too. Right or wrong, the lesson comes once a session, and the word stands in his list by his guess alone.
"""

from ... import furigana
from . import accent_lesson, aloud, green, paint, pitch, teaching
from . import practice_lines as lines


def first(item):
    """Whether the open question is the first meeting with its word."""
    return item.get("before") == green.NEW and bool(item.get("target")) and not item.get("tone") and not item.get("void")


def word_of(item):
    """The word a question is about, {word, reading, meaning}, the line itself when it is about no other."""
    found = next((word for word in item.get("words") or () if word["word"] == item["target"]), None)
    return found or {"word": item["line"], "reading": item["reading"], "meaning": item["meaning"]}


def melody(word, phrases, rng):
    """Where the voice goes in a word, in words, or "" when that is not known for sure or there is nothing to hear."""
    contour = pitch.of(word["word"], word["reading"] or word["word"]) or []
    if len(contour) != 1 or len(contour[0]["moras"]) < 2:
        return ""
    count, accent = len(contour[0]["moras"]), accent_lesson.accent_of(contour[0])
    kind = "flat" if not accent else "first" if accent == 1 else "last" if accent == count else "middle"
    return lines.vary(lines.MELODY[kind], phrases, rng, line=word["word"], mora=contour[0]["moras"][accent - 1][0])


def hides(sentence, asked):
    """Whether a sentence stays away from the questions that are open or come next, so that nothing in it answers one."""
    return not any(paint.holds(sentence, one.get("target") or one["line"], word_of(one)["reading"]) for one in asked if one)


def made(item, phrases, asked, rng):
    """The lesson about the word of a question: {intro, melody, tip, example, sentence}, in words to say."""
    word = word_of(item)
    found = teaching.sentences(word["word"], word["meaning"], item["line"])
    sentence, translation = next((one for one in found if hides(one[0], asked)), None) or teaching.plain_sentence(word["word"], word["meaning"])
    aid = teaching.of(word["word"])
    meaning = word["meaning"].split(",")[0].split("(")[0].strip()
    return {"intro": lines.vary(lines.NEW_WORD, phrases, rng, line=word["word"], meaning=meaning), "melody": melody(word, phrases, rng),
            "tip": aid["tip"] if aid else "", "sentence": sentence, "example": lines.vary(lines.EXAMPLE, phrases, rng, sentence=sentence, translation=translation)}


def examples(word, asked=(), palette=None):
    """The checked sentences of a word for a screen, [{sentence, reading, meaning, paint, audio, slow}], without those that would
    answer a question in asked."""
    found = [one for one in teaching.examples(word) if hides(one["sentence"], asked)]
    palette = palette or (paint.Palette() if found else None)
    return [dict(one, paint=palette.paint(one["sentence"], one["reading"]), audio=aloud.link(one["sentence"]), slow=aloud.link(one["sentence"], True))
            for one in found]


def said(lesson, right):
    """What is said of a lesson: the meaning only when his answer did not have it told, and what to remember it by only when he did
    not know it."""
    return [part for part in (lesson["intro"] if right else "", lesson["melody"], "" if right else lesson["tip"], lesson["example"]) if part]


def slowly(sentence):
    """A sentence with a rest after every word he can tell apart, for a voice that has one speed."""
    parts = [surface.strip("、。") for surface, _ in furigana.phrases(sentence)]
    return "、".join(part for part in parts if part)

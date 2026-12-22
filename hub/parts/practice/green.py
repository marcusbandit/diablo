"""What colour each Japanese word of the owner's is, and which spellings are one word.

The owner asked on 2026-12-12 that Diablo and Milim only slip a Japanese word into ordinary talk once it
is green: confirmed, over and over again, that he has learned it. The colour comes from his tries
(japanese_tries) and from nothing else, never from a level or from time passing:

  new      he has never been asked it
  red      he missed it the last time, or has only just met it
  yellow   right the last time and more than once since he last missed it, still to be repeated
  green    right the last time, and on japanese.green_days separate days since he last missed it

A day runs from four in the morning to four in the morning, so one late evening is one day. A spoken miss from before
there were cards does not count, since the ears wrote his Japanese down as English; counted() leaves
those out, and the card's own count of misses says how many there are. Saying a word after the voice is no
proof that he knows it, right or wrong, so such a try (how ECHO) is kept and moves no colour. Neither does a
right guess at a word he first said he did not know (how GUESS), nor a right answer to one whose answer he
was told moments before (how TOLD by ear, TOLD_SAY when he says it himself).

A word he used rightly in a line of his own (how USED) is stronger proof than the word by itself, so it counts as
two right tries. Green still takes its separate days.

A word he has met in kana and in kanji is one word: two spellings with one reading and a shared
meaning, unless they are written with different kanji, which are then different words (home()). It
keeps the spelling of the practice lines, else the one with the most kanji.
"""

import re
import time

from ... import furigana, settings

NEW, RED, YELLOW, GREEN = "new", "red", "yellow", "green"
COLOURS = (GREEN, YELLOW, RED, NEW)
ECHO, GUESS = "echo", "guess"
TOLD, TOLD_SAY = "told", "told say"
USED = "used"
WEIGHT = {USED: 2}
UNPROVEN = (ECHO, GUESS, TOLD, TOLD_SAY)
DAYS = 3
DAY_STARTS_S = 4 * 3600
_KANJI = re.compile(f"[{furigana.KANJI}]")
_SMALL = frozenset("a an the it is it's i i'm im you to of me my be that this very said also one in on at for and or not something someone somebody thing".split())


def days_needed(get=settings.get):
    """How many separate days a word must be right on to be green, never fewer than two."""
    try:
        return max(2, int(float(get("japanese.green_days") or DAYS)))
    except (TypeError, ValueError, OverflowError):
        return DAYS


def day(at):
    return time.strftime("%Y-%m-%d", time.localtime(at - DAY_STARTS_S))


def counted(tries, said_wrong):
    """The tries that count, oldest first: without the spoken misses from before there were cards, which
    are the oldest of them, as many as the word's card for saying it does not know of."""
    skip = sum(one["how"] in ("said", ECHO) and not one["right"] for one in tries) - int(said_wrong or 0)
    out = []
    for one in tries:
        if one["how"] == "said" and not one["right"] and skip > 0:
            skip -= 1
            continue
        out.append(one)
    return out


def standing(tries, need=DAYS):
    """(colour, separate days right since the last miss) from the counted tries of a word he has met."""
    run = []
    for one in tries:
        if one["how"] in UNPROVEN:
            continue
        run = run + [day(one["at"])] * WEIGHT.get(one["how"], 1) if one["right"] else []
    days = len(set(run))
    if days >= need:
        return GREEN, days
    return (YELLOW if len(run) > 1 else RED), days


def _kanji(word):
    return set(_KANJI.findall(word))


def reading_of(word, reading=""):
    """The word in hiragana, or "" when its kanji cannot be read."""
    if not _kanji(word):
        return furigana.hiragana(word)
    reading = furigana.hiragana(str(reading or "").strip())
    if not re.fullmatch("[぀-ゟー]+", reading):
        reading = furigana.hiragana(furigana.in_kana(word))
    return "" if _kanji(reading) else reading


def _meant(text):
    return set(re.findall(r"[a-z']+", str(text or "").lower()))


def same(one, other):
    """Whether two {word, reading, meaning} are one word in two spellings. A word with no meaning kept is
    no one's twin here; home() decides that."""
    if one["word"] == other["word"]:
        return True
    if not _alike(one, other) or reading_of(one["word"], one["reading"]) != reading_of(other["word"], other["reading"]):
        return False
    meant, others = _meant(one["meaning"]), _meant(other["meaning"])
    return bool(meant and others and (meant <= others or others <= meant or (meant - _SMALL) & (others - _SMALL)))


def _alike(one, other):
    mine, theirs = _kanji(one["word"]), _kanji(other["word"])
    return mine <= theirs or theirs <= mine


def by_reading(known):
    """{reading: [word]} of {word, reading, meaning, bank}, each in the order given."""
    out = {}
    for one in known:
        out.setdefault(reading_of(one["word"], one["reading"]) or one["word"], []).append(one)
    return out


def home(one, readings):
    """The spelling a word is kept under: that of the first practice word it matches, else the one with
    the most kanji, else the first met. A word with no meaning kept matches only when there is one word
    with its reading. readings is by_reading() of the words there are."""
    near = [other for other in readings.get(reading_of(one["word"], one["reading"]) or one["word"], []) if _alike(one, other)]
    alike = [other for other in near if same(one, other)]
    if not _meant(one["meaning"]) and len({other["word"] for other in near} - {one["word"]}) == 1:
        alike = near
    if not alike:
        return one["word"]
    return min(alike, key=lambda other: (not other.get("bank"), -len(_kanji(other["word"]))))["word"]


def homes(rows, bank):
    """{spelling: the spelling it is kept under} for every row that moves."""
    readings = by_reading([*bank, *rows])
    out = {row["word"]: home(row, readings) for row in rows}
    for word in out:
        seen = {word}
        while out.get(out[word], out[word]) != out[word] and out[word] not in seen:
            seen.add(out[word])
            out[word] = out[out[word]]
    return {word: kept for word, kept in out.items() if word != kept}

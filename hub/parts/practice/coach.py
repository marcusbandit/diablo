"""The word cards behind Japanese practice, and what they let Diablo and Milim say outside it.

The owner asked on 2026-12-11 for a coach that trains his ear more than his reading, and on 2026-12-12 for
flashcards behind it in place of the levels, kept entirely in the background. Every word has two
cards, one for hearing it and one for saying it, since knowing a word when it is said and finding it
yourself are two skills. How well he has a word is its colour, new, red, yellow or green, and that
comes from his tries alone (hub/parts/practice/green.py).

The schedule is a Leitner box: a card he gets right moves up a box and comes back after DAYS[box - 1]
days, a card he misses drops to box 0 and comes back after MISSED_S, the next day or so; a right answer
before a card is due leaves it where it is. Practice (hub/parts/practice/practice.py) works on WORKING new or red words at
a time (working()), reviews the other words that are due in between, and brings new words in as fast as pace()
allows for how he is doing. How long and how hard a line may be follows from his green words (reach()). Every
try is a row in japanese_tries, every card a row in japanese_cards and every word's reading and
meaning a row in japanese_words. settle() makes one word, with all its tries, of a word met in kana
and in kanji, and once per database plays every try again, so that words practised before there were
cards get theirs and answers on one day climb one box. What was there before is written to a file
beside the database first.

Green words are the only Japanese Diablo and Milim may use outside practice: green_words() gives them to the
[japanese] note and the intro line (hub/parts/practice/japanese.py), and a green word he misses leaves them until
it is green again. The japanese_level tool sets how much Japanese an ordinary reply carries, never
which words.

While the setting japanese.coach is on, a turn the main brain takes carries the [japanese coach]
note: practice runs beside it, and which words are due and new.
"""

import json
import logging
import os
import re
import threading
import time

from ... import db, furigana, owner, romaji, settings
from . import language as languages
from . import japanese
from . import asking, daily, green, practice_words
from . import store

logger = logging.getLogger("diablo.hub.coach")

DAYS = (1, 2, 4, 8, 16, 32, 64)
MISSED_S = 20 * 3600
HEARD, SAID = "heard", "said"
SAID_BOX = 3
SETTLED = "japanese.settled"
DUE_SHOWN = 5
NEW_SHOWN = 4
MARKS_MAX = 12
WORDS_TOLD = 60
RECENT = 20
REACH = (8, 25, 50)
MANY_LEARNING = 15
WORKING = 5
GLUE = re.compile("です|[はがをにのともかでね。、？！]")
_ON = ("on", "1", "true", "yes")
_lock = threading.RLock()

# Session types: the coach picks one when a session starts.
LEARNING = "learning"  # new words plus review (like now)
SPEAKING = "speaking"  # almost no new words, questions from known words asked English to Japanese
SESSION_TYPES = (LEARNING, SPEAKING)
SPEAKING_MIN = 8  # at least this many yellow/green words to run a speaking session
SPEAKING_ODDS_BASE = 0.15  # base chance of a speaking session
SPEAKING_ODDS_MAX = 0.5  # max chance once he has many solid words
SPEAKING_RAMP = 30  # how many solid words until max odds
SPEAKING_GAP = 2  # wait this many learning sessions before another speaking session
RECENT_SESSIONS = 10  # how many past sessions to check for recent mix


def coaching(get=settings.get):
    return str(get("japanese.coach") or "off").strip().lower() in _ON


def schedule(box, right, now):
    """(box, due) after a try: up a box and its days when right, back to box 0 when missed."""
    if not right:
        return 0, now + MISSED_S
    box = min(max(0, int(box or 0)) + 1, len(DAYS))
    return box, now + DAYS[box - 1] * 86400


def moved(box, due, how, right, now):
    """(box, due) of a card after a try. A right answer before it is due leaves it. A right guess at a word
    he said he did not know, or a right answer moments after he was told it, keeps the box and brings the word
    back the next day or so. A word used rightly in a line of his own goes up two boxes."""
    if how in (green.GUESS, green.TOLD, green.TOLD_SAY) and right:
        return box, min(due, now + MISSED_S) if due > now else now + MISSED_S
    if right and due > now:
        return box, due
    return schedule(min(box + 1, len(DAYS) - 1) if right and how == green.USED else box, right, now)


def truthy(value):
    return value is True or str(value).strip().lower() in ("true", "1", "yes")


def _side(how):
    """Which of a word's two cards a try goes to."""
    return SAID if how in (SAID, green.ECHO, green.TOLD_SAY, green.USED) else HEARD


def from_tries(word, tries, said_wrong=0):
    """The cards a word has earned, by playing its tries again. said_wrong is how many spoken misses its
    card for saying it knows of; the ones before those do not count (hub/parts/practice/green.py)."""
    cards = {}
    for one in green.counted(tries, said_wrong):
        how, right = _side(one["how"]), bool(one["right"])
        card = cards.setdefault(how, {"word": word["word"], "how": how, "box": 0, "due": 0.0, "right_count": 0,
                                      "wrong_count": 0, "last_right": None, "last_wrong": None})
        card["box"], card["due"] = moved(card["box"], card["due"], one["how"], right, one["at"])
        side = "right" if right else "wrong"
        card[f"{side}_count"] += 1
        card[f"last_{side}"] = one["at"]
    if not cards:
        fresh = {"box": 0, "due": word["due"], "right_count": 0, "wrong_count": 0, "last_right": None, "last_wrong": None}
        cards[HEARD] = {"word": word["word"], "how": HEARD, **(fresh if tries else {key: word[key] for key in fresh})}
    return list(cards.values())


def _bank_words():
    """The words of the practice lines that ship with the hub, as hub/parts/practice/green.py compares them."""
    found = {}
    for item in practice_words.BANK:
        for word in item["words"]:
            found.setdefault(word["word"], dict(word, bank=True))
        if len(item["words"]) == 1 and item["words"][0]["word"] == item["line"]:
            found[item["line"]]["meaning"] = ", ".join([item["meaning"], *item["accept"]])
    return list(found.values())


BANK_WORDS = _bank_words()
_settled = {"at": None}
_lines = {"at": None, "items": []}


def _keep(rows):
    """Writes the words, tries and cards as they are to a file beside the database."""
    path = os.path.join(os.path.dirname(db.path()) or ".", f"japanese-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**9:09d}.json")
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        json.dump(rows, file, ensure_ascii=False)
        file.flush()
        os.fsync(file.fileno())
    return path


def _merged(group, kept):
    """The row of a word from all its spellings. group is oldest first."""
    own = [row for row in group if row["word"] == kept] + list(group)
    shipped = [word for word in BANK_WORDS if word["word"] == kept]
    first = {key: next((row[key] for row in own if row[key]), "") for key in ("reading", "meaning")}
    out = dict(own[0], word=kept, **first)
    if shipped and own[0]["word"] != kept:
        out["reading"] = shipped[0]["reading"]
    for key in ("right_count", "wrong_count"):
        out[key] = sum(row[key] for row in group)
    for key in ("last_right", "last_wrong"):
        out[key] = max((row[key] for row in group if row[key]), default=None)
    out["added"], out["due"] = min(row["added"] for row in group), min(row["due"] for row in group)
    return out


def language():
    """The code of the language practised now (hub/lang): every word, try and card is kept under it."""
    return languages.active().code


def settle():
    """Makes one word of a word's spellings, and the first time on a database gives every word its cards.
    Looks only when a word has come in since it last did. Returns {spelling: the spelling it went to}.
    Only the language practised now is rewritten."""
    with _lock:
        code = language()
        first = not db.get_setting(SETTLED)
        at = store.japanese_mark(code)
        if not first and _settled["at"] == at:
            return {}
        rows = store.japanese_history(code)
        moved = green.homes(rows["words"], BANK_WORDS)
        if not first and not moved:
            _settled["at"] = at
            return {}
        if rows["words"]:
            logger.info("the Japanese words as they were are in %s", _keep(rows))
        tries, said_wrong, held = {}, {}, {}
        for one in rows["tries"]:
            tries.setdefault(one["word"], []).append(one)
        for card in rows["cards"]:
            held.setdefault(card["word"], []).append(card)
            if card["how"] == SAID:
                said_wrong[card["word"]] = card["wrong_count"]
        groups = {}
        for row in rows["words"]:
            groups.setdefault(moved.get(row["word"], row["word"]), []).append(row)
        words, cards = [], []
        for kept, group in groups.items():
            row = _merged(group, kept)
            words.append(row)
            names = [one["word"] for one in group]
            mine = sorted((one for name in names for one in tries.get(name, [])), key=lambda one: (one["at"], one["id"]))
            old = [card for name in names for card in held.get(name, [])]
            if not first and not any(name in moved for name in names):
                cards += old
            elif mine or not old:
                cards += from_tries(row, mine, sum(said_wrong.get(name, 0) for name in names))
            else:
                cards += {card["how"]: dict(card, word=kept) for card in old}.values()
        store.japanese_settle(words, cards, moved, SETTLED, "1", code)
        return moved


def cards(get=settings.get):
    """{how: {word: card}}, lowest box and longest due first. A card carries its word's colour."""
    settle()
    colours = {row["word"]: row["colour"] for row in words(get)}
    out = {HEARD: {}, SAID: {}}
    for card in store.japanese_cards(language()):
        out.setdefault(card["how"], {})[card["word"]] = dict(card, colour=colours.get(card["word"], green.RED))
    return out


def words(get=settings.get, settled=True):
    """Every word he has been asked, oldest first: {word, reading, meaning, colour, days, right, missed,
    last}. days is on how many separate days he has been right since he last missed it. Words he only
    said after the voice, or only guessed, count as asked, not as right. settled False reads the words as they are
    kept, for a lookup that may write nothing."""
    if settled:
        settle()
    rows = store.japanese_history(language())
    tries, said_wrong = {}, {}
    for one in rows["tries"]:
        tries.setdefault(one["word"], []).append(one)
    for card in rows["cards"]:
        if card["how"] == SAID:
            said_wrong[card["word"]] = card["wrong_count"]
    need, out = green.days_needed(get), []
    for row in rows["words"]:
        mine = green.counted(tries.get(row["word"], []), said_wrong.get(row["word"], 0))
        colour, days = green.standing(mine, need)
        last = mine[-1]["at"] if mine else None
        mine = [one for one in mine if one["how"] not in green.UNPROVEN]
        out.append({"word": row["word"], "reading": row["reading"], "meaning": row["meaning"], "colour": colour, "days": days,
                    "right": sum(bool(one["right"]) for one in mine), "missed": sum(not one["right"] for one in mine),
                    "last": last})
    return out


def colour_of(word, held=None):
    """The colour of a word as it stands now."""
    held = held or cards()
    card = held[HEARD].get(word) or held[SAID].get(word)
    return card["colour"] if card else green.NEW


def add_word(word, reading="", meaning="", now=None):
    """Puts a word he met outside practice into it as a new word, a line of the bank of its own (#825), and answers its
    colour. A word he has met already, or one a line already brings in, stays as it is. A reading left out is read from the
    word by the language's profile. ValueError when it is not written in the language practised now, has no meaning, or its
    reading is not one (kanji or Latin letters where Japanese wants kana)."""
    profile = languages.active()
    word, reading, meaning = (str(value or "").strip() for value in (word, reading, meaning))
    if not word or len(word) > 24 or not profile.written(word) or not meaning:
        raise ValueError("a word in the language practised now, with its meaning")
    held = cards()
    colour = colour_of(word, held)
    if colour != green.NEW or any(word == one["word"] for item in bank() for one in item["words"]):
        return colour
    reading = profile.read(reading or word)
    if not reading:
        raise ValueError("a reading in the language's own letters")
    accept = [part.strip() for part in re.split(r"[,;/]|\bor\b", re.sub(r"\([^)]*\)", "", meaning)) if part.strip()] or [meaning]
    store.coach_bank_add([{"line": word, "reading": reading, "meaning": accept[0], "level": 0, "accept": accept[:20],
                        "words": [{"word": word, "reading": reading, "meaning": meaning}]}], time.time() if now is None else now)
    return green.NEW


def spelling(word, reading="", meaning=""):
    """The spelling a word is kept under."""
    rows = store.japanese_words(language())
    if any(row["word"] == word for row in (*rows, *BANK_WORDS)):
        return word
    return green.home({"word": word, "reading": reading, "meaning": meaning}, green.by_reading([*BANK_WORDS, *rows]))


def mark(word, right, reading="", meaning="", how=HEARD, now=None):
    """Records one try at a word. how is HEARD, SAID, green.ECHO, said after the voice, which moves the
    card for saying it, green.GUESS, a right guess after he said he did not know it, or green.TOLD and
    green.TOLD_SAY, right moments after he was told, or green.USED, used in a line of his own. The unproven ones
    (green.UNPROVEN) do not move the word's colour."""
    now = time.time() if now is None else now
    right = truthy(right)
    word = str(word or "").strip()
    if not word:
        raise ValueError("word is empty")
    reading, meaning = str(reading or "").strip(), str(meaning or "").strip()
    how = how if how in (HEARD, SAID, green.USED, *green.UNPROVEN) else HEARD
    side = _side(how)
    settle()
    code = language()
    with _lock:
        kept = spelling(word, reading, meaning)
        if kept != word:
            reading, meaning = "", ""
            if kept not in {row["word"] for row in store.japanese_words(code)}:
                reading, meaning = next((one["reading"], one["meaning"].split(", ")[0]) for one in BANK_WORDS if one["word"] == kept)
        current = store.japanese_card(kept, side, code)
        box, due = moved(current["box"] if current else 0, current["due"] if current else 0.0, how, right, now)
        return store.japanese_try(kept, reading, meaning, right, how, side, box, due, now, code)


def void(tries=(), word="", now=None):
    """Takes the tries of a question that made no sense out of everything that counts: the colour, the counts and when the word
    comes back are as if it had not been asked. The tries stay in the table, marked void. tries are their ids; with none, it is
    the last miss, of word when one is named. Answers the words it was about, [{word, colour, voided}]."""
    now = time.time() if now is None else now
    settle()
    code = language()
    with _lock:
        rows = store.japanese_history(code)
        word = spelling(str(word).strip()) if str(word or "").strip() else ""
        mine = [one for one in rows["tries"] if not word or one["word"] == word]
        wanted = {int(one) for one in tries}
        chosen = [one for one in mine if one["id"] in wanted] if wanted else [one for one in mine if not one["right"]][-1:]
        if not chosen:
            return []
        gone, names = {one["id"] for one in chosen}, list(dict.fromkeys(one["word"] for one in chosen))
        shipped = {part["word"] for item in bank() for part in item["words"]}
        words_, cards_, unmet = [], [], []
        for name in names:
            row = next(row for row in rows["words"] if row["word"] == name)
            left = [one for one in rows["tries"] if one["word"] == name and one["id"] not in gone]
            lost = [one for one in chosen if one["word"] == name]
            held = {card["how"]: card for card in rows["cards"] if card["word"] == name}
            if not left and name in shipped:
                unmet.append(name)
                continue
            for key, right in (("right", True), ("wrong", False)):
                row[f"{key}_count"] = max(0, row[f"{key}_count"] - sum(bool(one["right"]) == right for one in lost))
                row[f"last_{key}"] = max((one["at"] for one in left if bool(one["right"]) == right), default=None)
            words_.append(row)
            missed = held[SAID]["wrong_count"] - sum(_side(one["how"]) == SAID and not one["right"] for one in lost) if SAID in held else 0
            again = {card["how"]: card for card in from_tries(dict(row, due=now, box=0), left, max(0, missed))}
            touched = {_side(one["how"]) for one in lost}
            cards_ += [card for how, card in held.items() if how not in touched]
            cards_ += [card for how, card in again.items() if how in touched or not left and how not in held]
        store.japanese_voided(sorted(gone), "", words_, cards_, unmet, now, code)
        colours = {row["word"]: row["colour"] for row in words()}
        return [{"word": name, "colour": colours.get(name, green.NEW), "voided": sorted(one["id"] for one in chosen if one["word"] == name)} for name in names]


def due_cards(now, how=HEARD, held=None):
    return [card for card in (held or cards())[how].values() if card["due"] <= now and asking.asked_for(card["word"])]


def reach(held=None):
    """How hard a practice line may be, 0 to 3, from how many of his words are green."""
    learned = len(_green(held or cards()))
    return sum(learned >= need for need in REACH)


def fits(item, held, most):
    """Whether a practice line is within his reach: a single word up to one step ahead, a longer line
    when no more than one of its words is new to him."""
    if len(item["words"]) == 1:
        return item["level"] <= most + 1
    strange = [word for word in item["words"] if word["word"] not in held[HEARD]]
    return item["level"] <= most + 2 and len(strange) <= 1


def bank():
    """The practice lines: those that ship with the hub, and those Opus wrote, whose words are spelled as the hub keeps them."""
    code = language()
    at = store.japanese_mark(code)
    with _lock:
        if _lines["at"] != at:
            written, known = store.coach_bank(), [*BANK_WORDS, *store.japanese_words(code)]
            names, readings = {word["word"] for word in known}, green.by_reading(known)
            for item in written:
                item["words"] = [word if word["word"] in names else dict(word, word=green.home(word, readings)) for word in item["words"]]
            _lines.update(at=at, items=[item for item in written if asking.asks(item)])
        return list(practice_words.BANK) + _lines["items"]


def new_items(held=None, limit=NEW_SHOWN, skip=()):
    """The next practice lines that bring in a word he has not met, easiest first."""
    held = held or cards()
    most = reach(held)
    fresh = [item for item in bank() if item["line"] not in skip and fits(item, held, most)
             and any(word["word"] not in held[HEARD] for word in item["words"])]
    return sorted(fresh, key=lambda item: item["level"])[:limit]


def new_target(item, held):
    """The word a practice line brings in."""
    return next(word["word"] for word in item["words"] if word["word"] not in held[HEARD])


def working(held, pool=(), done=(), now=0.0, size=WORKING):
    """The few words that are not yellow or green he works on at a time: those of pool that still are not
    and are not done for this session, then red ones that are due, the last asked first, then red ones that are
    not due yet and new ones, the new ones first while he has few red."""
    reds = {}
    for side in held.values():
        for word, card in side.items():
            if card["colour"] == green.RED:
                due, last = reds.get(word, (False, 0.0))
                reds[word] = (due or card["due"] <= now, max(last, card["last_right"] or 0.0, card["last_wrong"] or 0.0))
    order = sorted(reds, key=lambda word: (not reds[word][0], -reds[word][1]))
    fresh = [new_target(item, held) for item in new_items(held, limit=size * 3)]
    met = {word for side in held.values() for word in side}
    pool = [word for word in pool if asking.asked_for(word)]
    reds = {word: one for word, one in reds.items() if asking.asked_for(word)}
    order = [word for word in order if word in reds]
    fresh = [*(word for word in pool if word not in met), *fresh]
    order = [*(word for word in pool if word in reds), *(word for word in order if reds[word][0]),
             *(fresh if len(reds) < MANY_LEARNING else []), *order, *fresh]
    return [word for word in dict.fromkeys(order) if word not in done][:size]


def pace(held=None):
    """How many lines go by for each new word: more when he is missing a lot or has many words still
    on the way, fewer when it goes well."""
    tries = store.japanese_recent(RECENT, language())
    right = sum(one["right"] and one["how"] not in (green.GUESS, green.TOLD, green.TOLD_SAY) for one in tries) / len(tries) if tries else 1.0
    gap = 2 if right >= 0.8 else 3 if right >= 0.6 else 5
    learning = sum(card["colour"] != green.GREEN for card in (held or cards())[HEARD].values())
    return gap * 2 if learning >= MANY_LEARNING else gap


def _green(held):
    return list(dict.fromkeys(word for side in held.values() for word, card in side.items() if card["colour"] == green.GREEN))


def _solid(held):
    """Words solid enough to speak from: yellow or green."""
    return list(dict.fromkeys(word for side in held.values() for word, card in side.items()
                              if card["colour"] in (green.GREEN, green.YELLOW)))


def session_type(held=None, recent=None, rng=None, now=None):
    """The session type to start: LEARNING or SPEAKING. Decides from how many words are solid enough to say,
    how many said cards are due, and the recent mix of sessions.

    Early on (few solid words) it mostly chooses learning with a short speaking session now and then.
    As his known list grows, speaking sessions become more likely. After a speaking session, wait at
    least SPEAKING_GAP learning sessions before another. A speaking session needs at least SPEAKING_MIN
    eligible words to fill it without repeating heavily."""
    import random
    rng = rng or random
    now = time.time() if now is None else now
    held = held or cards()

    solid = _solid(held)
    if len(solid) < SPEAKING_MIN:
        return LEARNING

    # Count recent sessions of each type
    recent = recent if recent is not None else store.coach_sessions(RECENT_SESSIONS)
    types = [row["state"].get("session_type", LEARNING) for row in recent if row.get("ended")]

    # Wait at least SPEAKING_GAP learning sessions after a speaking session
    # (but allow speaking if there have been no sessions yet)
    if types:
        since_speaking = next((i for i, t in enumerate(types) if t == SPEAKING), len(types))
        if since_speaking < SPEAKING_GAP:
            return LEARNING

    # How many said cards are due? More due = more reason for a speaking session
    said_due = len(due_cards(now, SAID, held))

    # Odds ramp up as he learns more words
    solid_count = len(solid)
    ramp = min(1.0, solid_count / SPEAKING_RAMP)
    odds = SPEAKING_ODDS_BASE + (SPEAKING_ODDS_MAX - SPEAKING_ODDS_BASE) * ramp

    # Boost odds when many said cards are due
    if said_due >= 5:
        odds = min(SPEAKING_ODDS_MAX + 0.1, odds + 0.1)

    return SPEAKING if rng.random() < odds else LEARNING


def green_words(get=settings.get):
    """The only Japanese allowed outside practice, as {word, reading, meaning}: his green words, and the practice
    phrases made of nothing but green words and the particles between them."""
    mine = [{key: row[key] for key in ("word", "reading", "meaning")} for row in words(get) if row["colour"] == green.GREEN]
    have = {row["word"] for row in mine}
    for item in practice_words.BANK:
        names = [word["word"] for word in item["words"]]
        if item["line"] in have or len(names) < 2 and names == [item["line"]] or not have.issuperset(names):
            continue
        rest = item["line"]
        for name in sorted(names, key=len, reverse=True):
            rest = rest.replace(name, "", 1)
        if not GLUE.sub("", rest):
            mine.append({"word": item["line"], "reading": item["reading"], "meaning": item["meaning"]})
    return mine


def colour_list(get=settings.get):
    """Every word by colour for a screen, {colour: [word]}, the practice words he has not met under new.
    ruby holds the [kanji, reading] pairs of the word, so a screen puts nothing over its kana."""
    found = words(get)
    out = {colour: [] for colour in green.COLOURS}
    for row in sorted(found, key=lambda row: -(row["last"] or 0)):
        out[row["colour"]].append({**row, "ruby": furigana.align(row["word"], green.reading_of(row["word"], row["reading"]))})
    met = {row["word"] for row in found}
    for item in bank():
        for word in item["words"]:
            if word["word"] not in met:
                met.add(word["word"])
                out[green.NEW].append({**{key: word[key] for key in ("word", "reading", "meaning")}, "colour": green.NEW,
                                       "ruby": furigana.align(word["word"], green.reading_of(word["word"], word["reading"])),
                                       "days": 0, "right": 0, "missed": 0, "last": None})
    return out


def tell_words(asked="", colour="", get=settings.get):
    """Which words have a colour, or what colour a word is, in words."""
    listed = colour_list(get)
    need = green.days_needed(get)
    asked = str(asked or "").strip()
    if asked:
        kept, plain = spelling(asked), _plain(asked)
        found = [row for rows in listed.values() for row in rows
                 if row["word"] in (asked, kept) or green.reading_of(row["word"], row["reading"]) == furigana.hiragana(asked)]
        found = found or [row for rows in listed.values() for row in rows if plain and plain in _names(row)]
        if not found and japanese.has_japanese(asked):
            return f"{asked} is new: he has never been asked it."
        if not found:
            return f"No word of his is called {asked}. Ask with the Japanese word; one he has never been asked is new."
        return "; ".join(f"{_named(row)} is {row['colour']}" + (
            f": right on {row['days']} of the {need} separate days it takes, right {row['right']}, missed {row['missed']}"
            if row["colour"] != green.NEW else ": he has never been asked it") for row in found[:5]) + "."
    wanted = [colour] if colour in green.COLOURS else [one for one in green.COLOURS if one != green.NEW]
    parts = [f"{one} ({len(listed[one])}): " + (", ".join(_named(row) for row in listed[one][:WORDS_TOLD]) or "none") for one in wanted]
    return (". ".join(parts) + f". Green is right on {need} separate days since the last miss, yellow is right more than "
            "once and still to be repeated, red is missed or only just met, new is never asked.")


def _plain(text):
    """Romaji or English as it is compared: no case, punctuation, article or "to", and long vowels short."""
    text = re.sub(r"[^a-z ]", "", str(text or "").lower().replace("-", " ")).strip()
    text = re.sub(r"^(to|the|a|an) ", "", text).replace(" ", "")
    return text.replace("ou", "o").replace("oo", "o").replace("uu", "u")


def _names(row):
    """What a word may be asked for by: its reading in romaji, and each of its meanings."""
    meanings = [row["meaning"]] + [word["meaning"] for word in BANK_WORDS if word["word"] == row["word"]]
    parts = [part for meaning in meanings for part in re.split(r"[,;/()]", meaning)]
    return {_plain(part) for part in (romaji.from_kana(green.reading_of(row["word"], row["reading"])) or "", *parts)} - {""}


def _named(row):
    about = ", ".join(part for part in (row["reading"] if row["reading"] != row["word"] else "", row["meaning"]) if part)
    return f"{row['word']} ({about})" if about else row["word"]


def _when(at, now):
    days = int(max(0.0, now - at) // 86400)
    return "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"


def describe_word(row, now):
    about = ", ".join(part for part in (row.get("reading"), row.get("meaning")) if part)
    last = []
    if row.get("last_wrong") and (not row.get("last_right") or row["last_wrong"] >= row["last_right"]):
        last.append(f"missed {_when(row['last_wrong'], now)}")
    elif row.get("last_right"):
        last.append(f"right {_when(row['last_right'], now)}")
    last.append(f"right {row.get('right_count', 0)}, missed {row.get('wrong_count', 0)}")
    return f"{row['word']} ({about}; {'; '.join(last)})" if about else f"{row['word']} ({'; '.join(last)})"


def words_note(now, held=None):
    """The due and new words, in words."""
    held = held or cards()
    heard, said = due_cards(now, HEARD, held)[:DUE_SHOWN], due_cards(now, SAID, held)[:DUE_SHOWN]
    parts = []
    if heard:
        parts.append("Due again by ear: " + "; ".join(describe_word(row, now) for row in heard) + ".")
    if said:
        parts.append("Due again to say: " + "; ".join(describe_word(row, now) for row in said) + ".")
    if not parts:
        parts.append("No word is due again.")
    fresh = new_items(held)
    if fresh:
        parts.append("New next: " + ", ".join(f"{item['line']} ({item['meaning']})" for item in fresh) + ".")
    return " ".join(parts)


def note(text, get=settings.get, put=settings.set_setting, now=None):
    """The [japanese coach] note for a turn the main brain takes while practice is on, or ""."""
    if not coaching(get):
        return ""
    now = time.time() if now is None else now
    _, used = japanese.track(text, get, put, now)
    parts = ["[japanese coach on: practice runs by itself beside this chat and asks its next question after your "
             "reply, so answer only what he asks here, in English, and ask no practice question yourself. He guesses each of "
             "these words before he is told it, so never give the meaning of one unless he asks for that word.", words_note(now)]
    if used:
        parts.append("He used some Japanese himself (" + ", ".join(used[:4]) + ").")
    return " ".join(parts) + "]"


def counts(now, held=None):
    held = held or cards()
    colours = {word: card["colour"] for side in held.values() for word, card in side.items()}
    return {
        "words": len(colours),
        "due": len(due_cards(now, HEARD, held)) + len(due_cards(now, SAID, held)),
        **{colour: sum(one == colour for one in colours.values()) for colour in (green.GREEN, green.YELLOW, green.RED)},
        "said": sum(card["box"] >= SAID_BOX for card in held[SAID].values()),
    }


def status(get=settings.get, now=None):
    now = time.time() if now is None else now
    held = cards()
    count = counts(now, held)
    return (f"coach mode {'on' if coaching(get) else 'off'}, {count['words']} words practised: {count['green']} green, "
            f"{count['yellow']} yellow, {count['red']} red; {count['said']} he can say himself, {count['due']} due again. " + words_note(now, held)
            + " " + daily.told(now))


def tool(arguments, get=settings.get, put=settings.set_setting, now=None):
    """japanese_coach: turns practice on or off, reports it, tells the colour of his words, or records how he
    did on some."""
    arguments = arguments or {}
    action = str(arguments.get("action") or "status").strip().lower()
    if action in ("on", "off"):
        put("japanese.coach", action)
        if action == "on":
            return ("Practice is on. It runs by itself and asks its first question right after your reply, so reply with "
                    "nothing but a word or two, such as \"Let's begin.\", and ask nothing.")
        return "Practice is off and sums itself up in the chat; the words stay for next time."
    if action == "mark":
        marks = arguments.get("marks")
        if not isinstance(marks, list) or not marks:
            return "marks must list the words, each {word, right}"
        if len(marks) > MARKS_MAX:
            return f"at most {MARKS_MAX} words at a time"
        if any(not isinstance(item, dict) or not str(item.get("word") or "").strip() for item in marks):
            return "each mark needs a word; nothing was recorded"
        done = []
        for item in marks:
            row = mark(item.get("word"), item.get("right"), item.get("reading"), item.get("meaning"),
                       item.get("how") or HEARD, now)
            days = round(max(0.0, row["due"] - (time.time() if now is None else now)) / 86400)
            done.append(f"{row['word']} right, back in {days} day{'' if days == 1 else 's'}"
                        if truthy(item.get("right")) else f"{row['word']} missed, back tomorrow")
        return "; ".join(done)
    if action == "void":
        done = void(word=arguments.get("word") or "", now=now)
        return "; ".join(f"{one['word']} no longer carries {len(one['voided'])} answer{'' if len(one['voided']) == 1 else 's'} and is {one['colour']}"
                         for one in done) or "there is no such answer to take back"
    if action == "words":
        return tell_words(arguments.get("word"), str(arguments.get("colour") or "").strip().lower(), get)
    if action == "status":
        return status(get, now)
    return "action is on, off, status, words, mark or void"


TOOLS = owner.fill_all([
    {
        "name": "japanese_coach",
        "description": "Coach mode, {owner}'s spoken Japanese practice, which runs by itself beside the chat. action on or off when he says coach mode on or off; after on, reply with a word or two and no question: practice asks by itself. words tells which of his words are green (learned), yellow (nearly), red (missed or just met) or new, all or one colour, or with word the colour of that one, in Japanese, romaji or English. status says if it is on, words per colour, which are due and if he practised today. mark records words checked outside practice: right true when he understood one (how heard) or said it right (how said), false when he missed it, with its reading in hiragana and its English meaning. void takes back the last miss, or word's, if its question made no sense.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["on", "off", "status", "words", "mark", "void"]},
                "colour": {"type": "string", "enum": ["green", "yellow", "red", "new"]},
                "word": {"type": "string"},
                "marks": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "word": {"type": "string", "description": "the word as written, in kana or kanji"},
                            "reading": {"type": "string"},
                            "meaning": {"type": "string"},
                            "right": {"type": "boolean"},
                            "how": {"type": "string", "enum": ["heard", "said"]},
                        },
                        "required": ["word", "right"],
                    },
                },
            },
            "required": ["action"],
        },
    },
])

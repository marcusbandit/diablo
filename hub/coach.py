"""The word cards behind Japanese practice, and what they let Diablo and Milim say outside it.

The owner asked on 2026-12-11 for a coach that trains his ear more than his reading, and on 2026-12-12 for
flashcards behind it in place of the levels, kept entirely in the background. Every word has two
cards, one for hearing it and one for saying it, since knowing a word when it is said and finding it
yourself are two skills. A card is new until its first try, learning after it, and learned once it
has been right LEARNED times in a row on later and later days.

The schedule is a Leitner box: a card he gets right moves up a box and comes back after DAYS[box - 1]
days, a card he misses drops to box 0 and comes back after MISSED_S, the next day or so; a right answer
before a card is due leaves it where it is. Practice
(hub/practice.py) asks the due cards first and then new words, as fast as pace() allows for how he is
doing. How long and how hard a line may be follows from the words he has learned (reach()). Every
try is a row in japanese_tries, every card a row in japanese_cards and every word's reading and
meaning a row in japanese_words. Words practised before there were cards get theirs from their tries
(upgrade()); a spoken miss from then does not count, since the ears wrote his Japanese down as English.

Learned words, and those of a level he has completed, are his: known() gives them to the [japanese]
note of an ordinary turn (hub/japanese.py), and a word he misses later leaves them until he has it
again. The japanese_level tool still sets how much Japanese an ordinary reply carries.

While the setting japanese.coach is on, a turn the main brain takes carries the [japanese coach]
note: practice runs beside it, and which words are due and new.
"""

import time

from . import db, japanese, practice_words, settings

DAYS = (1, 2, 4, 8, 16, 32, 64)
MISSED_S = 20 * 3600
HEARD, SAID = "heard", "said"
NEW, LEARNING, LEARNED_STATE = "new", "learning", "learned"
LEARNED = 3
DUE_SHOWN = 5
NEW_SHOWN = 4
MARKS_MAX = 12
RECENT = 20
REACH = (8, 25, 50)
MANY_LEARNING = 15
_ON = ("on", "1", "true", "yes")


def coaching(get=settings.get):
    return str(get("japanese.coach") or "off").strip().lower() in _ON


def schedule(box, right, now):
    """(box, due) after a try: up a box and its days when right, back to box 0 when missed."""
    if not right:
        return 0, now + MISSED_S
    box = min(max(0, int(box or 0)) + 1, len(DAYS))
    return box, now + DAYS[box - 1] * 86400


def truthy(value):
    return value is True or str(value).strip().lower() in ("true", "1", "yes")


def state_of(card):
    if not card:
        return NEW
    return LEARNED_STATE if card["box"] >= LEARNED else LEARNING


def from_tries(word, tries):
    """The cards a word earned before there were cards, by playing its tries again."""
    cards = {}
    for one in tries:
        how = one["how"] if one["how"] in (HEARD, SAID) else HEARD
        right = bool(one["right"])
        if how == SAID and not right:
            continue
        card = cards.setdefault(how, {"word": word["word"], "how": how, "box": 0, "due": word["due"], "right_count": 0,
                                      "wrong_count": 0, "last_right": None, "last_wrong": None})
        card["box"], card["due"] = schedule(card["box"], right, one["at"])
        side = "right" if right else "wrong"
        card[f"{side}_count"] += 1
        card[f"last_{side}"] = one["at"]
    if not cards:
        fresh = {"box": 0, "due": word["due"], "right_count": 0, "wrong_count": 0, "last_right": None, "last_wrong": None}
        cards[HEARD] = {"word": word["word"], "how": HEARD, **(fresh if tries else {key: word[key] for key in fresh})}
    return list(cards.values())


def upgrade():
    """Gives every word practised before there were cards its cards. Returns how many words."""
    old = db.japanese_uncarded()
    if old:
        db.japanese_put_cards([card for word, tries in old for card in from_tries(word, tries)])
    return len(old)


def cards():
    """{how: {word: card}}, lowest box and longest due first."""
    upgrade()
    out = {HEARD: {}, SAID: {}}
    for card in db.japanese_cards():
        out.setdefault(card["how"], {})[card["word"]] = card
    return out


def mark(word, right, reading="", meaning="", how=HEARD, now=None):
    now = time.time() if now is None else now
    right = truthy(right)
    word = str(word or "").strip()
    if not word:
        raise ValueError("word is empty")
    how = how if how in (HEARD, SAID) else HEARD
    current = cards()[how].get(word)
    if right and current and current["due"] > now:
        box, due = current["box"], current["due"]
    else:
        box, due = schedule(current["box"] if current else 0, right, now)
    return db.japanese_try(word, str(reading or "").strip(), str(meaning or "").strip(), right, how, box, due, now)


def due_cards(now, how=HEARD, held=None):
    return [card for card in (held or cards())[how].values() if card["due"] <= now]


def reach(held=None):
    """How hard a practice line may be, 0 to 3, from how many words he has learned by ear."""
    learned = sum(state_of(card) == LEARNED_STATE for card in (held or cards())[HEARD].values())
    return sum(learned >= need for need in REACH)


def fits(item, held, most):
    """Whether a practice line is within his reach: a single word up to one step ahead, a longer line
    when no more than one of its words is new to him."""
    if len(item["words"]) == 1:
        return item["level"] <= most + 1
    strange = [word for word in item["words"] if word["word"] not in held[HEARD]]
    return item["level"] <= most + 2 and len(strange) <= 1


def bank():
    return list(practice_words.BANK) + db.coach_bank()


def new_items(held=None, limit=NEW_SHOWN, skip=()):
    """The next practice lines that bring in a word he has not met, easiest first."""
    held = held or cards()
    most = reach(held)
    fresh = [item for item in bank() if item["line"] not in skip and fits(item, held, most)
             and any(word["word"] not in held[HEARD] for word in item["words"])]
    return sorted(fresh, key=lambda item: item["level"])[:limit]


def pace(held=None):
    """How many lines go by for each new word: more when he is missing a lot or has many words still
    on the way, fewer when it goes well."""
    tries = db.japanese_recent(RECENT)
    right = sum(one["right"] for one in tries) / len(tries) if tries else 1.0
    gap = 2 if right >= 0.8 else 3 if right >= 0.6 else 5
    learning = sum(state_of(card) == LEARNING for card in (held or cards())[HEARD].values())
    return gap * 2 if learning >= MANY_LEARNING else gap


def missed(held=None):
    """Words he has missed by ear and not learned again since."""
    return {word for word, card in (held or cards())[HEARD].items()
            if card["wrong_count"] and state_of(card) != LEARNED_STATE}


def known(get=settings.get, now=None):
    """The words and set phrases he has completed, for ordinary conversation: learned cards, the words
    of the levels below his own, and the practice phrases all of whose words are among them. A word
    missed since is out until it is learned again."""
    held = cards()
    out = missed(held)
    mine = [word for word, card in held[HEARD].items() if state_of(card) == LEARNED_STATE]
    level = japanese.level(get, now)
    mine += [word for words in japanese.LEVEL_WORDS[:level] for word in words]
    mine = [word for word in dict.fromkeys(mine) if word not in out]
    have = set(mine)
    phrases = [item["line"] for item in practice_words.BANK if len(item["words"]) > 1
               and all(word["word"] in have for word in item["words"])]
    return mine + [line for line in phrases if line not in have]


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
             "reply, so answer only what he asks here, in English, and ask no practice question yourself.", words_note(now)]
    if used:
        parts.append("He used some Japanese himself (" + ", ".join(used[:4]) + ").")
    return " ".join(parts) + "]"


def counts(now, held=None):
    held = held or cards()
    heard = held[HEARD].values()
    return {
        "words": len({word for side in held.values() for word in side}),
        "due": len(due_cards(now, HEARD, held)) + len(due_cards(now, SAID, held)),
        "learning": sum(state_of(card) == LEARNING for card in heard),
        "learned": sum(state_of(card) == LEARNED_STATE for card in heard),
        "said": sum(state_of(card) == LEARNED_STATE for card in held[SAID].values()),
    }


def status(get=settings.get, now=None):
    now = time.time() if now is None else now
    held = cards()
    count = counts(now, held)
    return (f"coach mode {'on' if coaching(get) else 'off'}, {count['words']} words practised, {count['learned']} learned "
            f"by ear, {count['said']} learned to say, {count['due']} due again. " + words_note(now, held))


def tool(arguments, get=settings.get, put=settings.set_setting, now=None):
    """japanese_coach: turns practice on or off, reports it, or records how he did on words."""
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
    if action == "status":
        return status(get, now)
    return "action is on, off, status or mark"

"""Coach mode: short listening practice in Japanese at Marcus's level, with missed words coming back.

Marcus asked on 2026-12-11 for a coach that trains his ear more than his reading. While the setting
japanese.coach is on, every turn of his carries a [japanese coach] note in place of the chance
[japanese] note (hub/japanese.py): his level, what a practice line may hold at that level, and the
words due again. The charter tells Diablo and Milim what to do with it: say a short line of simple
Japanese, ask him what it meant, check his English, correct his own Japanese gently, and record
each word with the japanese_coach tool.

Every word has a row in japanese_words with how often and when he last got it right and wrong, and
every try a row in japanese_tries. The schedule is a Leitner box: a word he gets right moves up a
box and comes back after DAYS[box - 1] days, a word he misses drops to box 0 and comes back after
MISSED_S, the next day or so. Due words are offered lowest box first.

He turns it on and off by voice (the japanese_coach tool) or with the switch in the app, which writes
the setting through the settings API.
"""

import time

from . import db, japanese, settings

DAYS = (1, 2, 4, 8, 16, 32, 64)
MISSED_S = 20 * 3600
DUE_SHOWN = 5
MARKS_MAX = 12
_ON = ("on", "1", "true", "yes")

PRACTICE = (
    "one word at a time, the easiest first: say the word alone, then ask what it means.",
    "one word or a tiny set phrase, such as すぐに行きます or ありがとう.",
    "a short phrase of two or three words, such as いい天気ですね.",
    "one short, simple sentence in polite form, such as 今日は寒いですね.",
    "two short, simple sentences about something real, his day, the room or what he is doing.",
    "a few short sentences of simple Japanese, as a tiny conversation.",
)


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


def mark(word, right, reading="", meaning="", how="heard", now=None):
    now = time.time() if now is None else now
    right = truthy(right)
    word = str(word or "").strip()
    if not word:
        raise ValueError("word is empty")
    current = db.japanese_word(word)
    box, due = schedule(current["box"] if current else 0, right, now)
    how = how if how in ("heard", "said") else "heard"
    return db.japanese_try(word, str(reading or "").strip(), str(meaning or "").strip(), right, how, box, due, now)


def _when(at, now):
    days = int(max(0.0, now - at) // 86400)
    return "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"


def describe_word(row, now):
    known = ", ".join(part for part in (row.get("reading"), row.get("meaning")) if part)
    last = []
    if row.get("last_wrong") and (not row.get("last_right") or row["last_wrong"] >= row["last_right"]):
        last.append(f"missed {_when(row['last_wrong'], now)}")
    elif row.get("last_right"):
        last.append(f"right {_when(row['last_right'], now)}")
    last.append(f"right {row.get('right_count', 0)}, missed {row.get('wrong_count', 0)}")
    return f"{row['word']} ({known}; {'; '.join(last)})" if known else f"{row['word']} ({'; '.join(last)})"


def note(text, get=settings.get, put=settings.set_setting, now=None, due=None):
    """The [japanese coach] note for a turn of his while coach mode is on, or "" while it is off."""
    if not coaching(get):
        return ""
    now = time.time() if now is None else now
    current, used = japanese.track(text, get, put, now)
    level = int(current)
    rows = db.japanese_due(now, DUE_SHOWN) if due is None else due
    parts = [f"[japanese coach on, level {level} of {japanese.MAX}. A practice line holds {PRACTICE[level]}"]
    if rows:
        parts.append("Due again, work one of these in before new words: "
                     + "; ".join(describe_word(row, now) for row in rows) + ".")
    else:
        parts.append("No word is due again, so bring in one new word at his level.")
    if used:
        parts.append("He used some Japanese himself (" + ", ".join(used[:4]) + "): check it, and correct it gently if it was off.")
    return " ".join(parts) + "]"


def status(get=settings.get, now=None):
    now = time.time() if now is None else now
    counts = db.japanese_counts(now)
    level = japanese.level(get, now)
    line = (f"coach mode {'on' if coaching(get) else 'off'}, Japanese level {level} of {japanese.MAX}, "
            f"{counts['words']} words practised, {counts['due']} due again")
    due = db.japanese_due(now, DUE_SHOWN)
    if due:
        line += ": " + "; ".join(describe_word(row, now) for row in due)
    return line


def tool(arguments, get=settings.get, put=settings.set_setting, now=None):
    """japanese_coach: turns coach mode on or off, reports it, or records how he did on words."""
    arguments = arguments or {}
    action = str(arguments.get("action") or "status").strip().lower()
    if action in ("on", "off"):
        put("japanese.coach", action)
        if action == "on":
            return status(get, now) + ". Start the first practice line in this reply."
        return status(get, now) + ". Practice is over; the words stay for next time."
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
                       item.get("how") or "heard", now)
            days = round(max(0.0, row["due"] - (time.time() if now is None else now)) / 86400)
            done.append(f"{row['word']} right, back in {days} day{'' if days == 1 else 's'}"
                        if truthy(item.get("right")) else f"{row['word']} missed, back tomorrow")
        return "; ".join(done)
    if action == "status":
        return status(get, now)
    return "action is on, off, status or mark"

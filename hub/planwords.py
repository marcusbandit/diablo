"""What he said about one planned thing: it is off, doubtful, at another time, or on again.

His calendar cannot know what he only says, so the brain keeps it here (the plan_said tool, hub/plansaid.py), and hub/upcoming.py
reads it for everything that speaks of what is planned.

A word is for one occurrence: its start as the calendar or the reminder has it, and its uid or its title, so another day of a
repeating event is not meant, and an event renamed at its source is still found. One that gets a new start there is a new plan. The
word is dropped once that occurrence is over. On again takes the word away. His calendar is never changed.

    cancelled   not a plan any more
    uncertain   still listed, marked, and never counted on
    moved       counts at the new time he named
"""

import datetime as dt
import time

from . import db, owner

CANCELLED, UNCERTAIN, MOVED, ON = "cancelled", "uncertain", "moved", "on"
REMINDER = "reminder"


def start_of(moment):
    """An occurrence's start as it is kept: the epoch of a timed one, the date of one that takes the day."""
    return str(int(moment.timestamp())) if isinstance(moment, dt.datetime) else moment.isoformat()


def live(now=None):
    """Every word about something that is not over."""
    with db.read() as conn:
        rows = conn.execute("SELECT * FROM plan_words WHERE until > ? ORDER BY id", (time.time() if now is None else now,)).fetchall()
    return [dict(row) for row in rows]


def about(each, words):
    """The word about this occurrence, an item of hub/upcoming.py, or None."""
    return next((word for word in reversed(words) if word["start"] == each["start"] and (word["uid"] and word["uid"] == each["uid"] or word["name"] == each["name"])), None)


def day_of(word):
    """The day the calendar has it on."""
    start = word["start"]
    return dt.date.fromisoformat(start) if "-" in start else dt.datetime.fromtimestamp(int(start), owner.zone()).date()


def keep(each, state, said="", to=None, now=None):
    """Keeps his word about an occurrence in place of the one before."""
    now = time.time() if now is None else now
    until = over(each) if to is None else max(over(each), to.timestamp() + over(each) - begins(each))
    this = "start = ? AND (name = ? OR uid != '' AND uid = ?)", (each["start"], each["name"], each["uid"])
    with db.write() as conn:
        until = max(until, conn.execute(f"SELECT MAX(until) FROM plan_words WHERE {this[0]}", this[1]).fetchone()[0] or 0)
        conn.execute(f"DELETE FROM plan_words WHERE until <= ? OR {this[0]}", (now, *this[1]))
        if state == ON:
            conn.execute("DELETE FROM plan_told")
        else:
            conn.execute("INSERT INTO plan_words (start, uid, name, title, state, said, moved, until) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (each["start"], each["uid"], each["name"], each["title"], state, said, to.timestamp() if to else None, until))
        conn.commit()


def begins(each):
    """The epoch it starts, that of its day when it takes the whole day."""
    return each["at"].timestamp() if each["at"] else dt.datetime.combine(each["day"], dt.time(), owner.zone()).timestamp()


def over(each):
    """The epoch it is over: its end when that is known, else its start, and the end of its last day when it takes the day."""
    if each["at"]:
        return each["ends"].timestamp() if each.get("ends") else begins(each)
    return dt.datetime.combine(each.get("last", each["day"]) + dt.timedelta(days=1), dt.time(), owner.zone()).timestamp()


def told(night):
    """(the plan the sentence about sleep last named that evening, for whom), or None."""
    with db.read() as conn:
        row = conn.execute("SELECT plan, teller FROM plan_told WHERE night = ?", (night,)).fetchone()
    return (row["plan"], row["teller"]) if row else None


def tell(night, plan, by):
    with db.write() as conn:
        conn.execute("DELETE FROM plan_told")
        conn.execute("INSERT INTO plan_told (night, plan, teller) VALUES (?, ?, ?)", (night, plan, by))
        conn.commit()

"""What he said about one planned thing: it is off, doubtful, at another time, or on again.

Found on 2026-12-29: a bedtime reminder named a plan of the morning, he answered that it was more or less called off, and the
next reminder named it again as certain. His calendar cannot know that, so the brain keeps it here (the plan_said tool, for both
personas on any channel), and hub/upcoming.py reads it for everything that speaks of what is planned.

A word is for one occurrence: its start as the calendar or the reminder has it, and its uid or its title, so another day of a
repeating event is not meant, and an event that was moved or renamed at its source is found by what stayed the same. It is
dropped once that occurrence is over. On again takes the word away. His calendar is never changed.

    cancelled   not a plan any more
    uncertain   still listed, marked, and never counted on
    moved       counts at the new time he named
"""

import datetime as dt
import re
import time

from . import db, outside, owner

CANCELLED, UNCERTAIN, MOVED, ON = "cancelled", "uncertain", "moved", "on"
STATES = (CANCELLED, UNCERTAIN, MOVED, ON)
SAID_CHARS = 120
DAY_S = 24 * 3600
REMINDER = "reminder"

TOOLS = owner.fill_all([{
    "name": "plan_said",
    "description": (
        "Keep what {owner} said about one planned thing, on the [upcoming] line or in his calendar: it is off, doubtful, at another time, or on "
        "again. No reminder and no word about sleep then takes it for certain. Call it in the turn he says so, also in passing or in answer to a "
        "reminder, going by what he means. Only that one occurrence is meant. His calendar stays as it is: change that only when he asks. "
        "A reminder that is there only for that plan is a plan of its own: call this for it too, or cancel_reminder when the plan is off."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "at": {"type": "string", "description": "when it is planned now, his local time as 2026-11-08T13:00, or only the date when it takes the whole day"},
            "plan": {"type": "string", "description": "what it is called there"},
            "state": {"type": "string", "enum": list(STATES), "description": "moved only with the new time, else uncertain"},
            "said": {"type": "string", "description": "his own words about it, short"},
            "to": {"type": "string", "description": "for moved: the new start, as 2026-11-08T15:00"},
        },
        "required": ["at", "plan", "state", "said"],
    },
}])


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
    with db.write() as conn:
        conn.execute("DELETE FROM plan_words WHERE until <= ? OR start = ? AND (name = ? OR uid != '' AND uid = ?)", (now, each["start"], each["name"], each["uid"]))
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
    """The epoch it is over: its end when that is known, else its start, and the end of its last day when it takes the day. A reminder
    may reach him late, so its word holds for a day more."""
    if each["at"]:
        return each["ends"].timestamp() if each.get("ends") else begins(each) + (DAY_S if each["source"] == REMINDER else 0)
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


def _moment(text):
    """A date, or an aware datetime by his clock. Raises ValueError."""
    text = str(text or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return dt.date.fromisoformat(text)
    try:
        moment = dt.datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{text!r} is no time like 2026-11-08T13:00") from None
    return moment if moment.tzinfo else moment.replace(tzinfo=owner.zone())


def call(arguments, ctx=None, now=None):
    """The plan_said tool. A title of somebody else in its answer marks the turn (hub/outside.py)."""
    from . import upcoming

    now = time.time() if now is None else now
    state, said = str(arguments.get("state") or ""), upcoming.plain(arguments.get("said"), SAID_CHARS)
    try:
        at, to = _moment(arguments.get("at")), _moment(arguments["to"]) if state == MOVED and arguments.get("to") else None
    except ValueError as error:
        return f"Not kept: {error}."
    if state not in STATES:
        return f"Not kept: state is one of {', '.join(STATES)}."
    if state == MOVED and not isinstance(to, dt.datetime):
        return "Not kept: moved needs the new time in to. Use uncertain when he did not name one."
    day = at.astimezone(owner.zone()).date() if isinstance(at, dt.datetime) else at
    there = upcoming.on_day(day, now)
    if ctx and any(each["theirs"] for each in there):
        outside.mark(ctx.guard, upcoming.THEIRS)
    found = [each for each in there if start_of(at) in (each["start"], start_of(each["at"] or each["day"]))]
    named = [each for each in found if set(each["name"].split()) & set(upcoming.bare(arguments.get("plan")).split())]
    found = named or found
    if len({each["name"] for each in found}) != 1:
        listed = "; ".join(upcoming.described(each, now) for each in there)
        return f"Not kept: {'more than one plan is' if found else 'no plan is'} at that time. On that day: {listed or 'nothing the hub knows of'}."
    each = found[0]
    if state == MOVED and each["source"] == REMINDER:
        return "Not kept: that is a reminder. Set one at the new time with add_reminder and cancel this one."
    if state == MOVED and not each["at"]:
        return "Not kept: that one takes the whole day, so it has no time to move. Use cancelled or uncertain."
    if over(each) <= now:
        return "Not kept: that is over already."
    keep(each, state, said, to, now)
    beside = "; ".join(upcoming.described(other, now) for other in there if other["source"] == REMINDER and other["once"] and other["name"] != each["name"] and "word" not in other)
    more = f" Reminders that day: {beside}. Call this for one that is only there for that plan." if beside and state != ON else ""
    return {CANCELLED: "Kept: it is off, and nothing brings it up as a plan.", UNCERTAIN: "Kept: it is uncertain, and nothing counts on it.",
            MOVED: f"Kept: it counts at {to.astimezone(owner.zone()):%Y-%m-%d %H:%M}." if to else "", ON: "Kept: it is on again."}[state] + " His calendar is unchanged." + more

"""The plan_said tool: he said that a plan is off, doubtful, at another time or on again. Both personas have it on any channel.

hub/planwords.py keeps the word, and hub/upcoming.py heeds it.

A turn that read text from outside, such as a mail, keeps a word only when his own lines say it (his_word). hub/gate.py asks
whether he asked for a call, and here he only tells how things are: it knew about half of such lines, this question all of them
(20 invented lines asked twice, 2026-12-29).
"""

import datetime as dt
import json
import re
import time

from . import jev, lockguard, outside, owner, streamer, upcoming
from .planwords import CANCELLED, MOVED, ON, REMINDER, UNCERTAIN, keep, over, start_of

STATES = (CANCELLED, UNCERTAIN, MOVED, ON)
SAID_CHARS = 120

TOOLS = owner.fill_all([{
    "name": "plan_said",
    "description": (
        "Keep what {owner} said about one planned thing, on the [upcoming] line or in his calendar: it is off, doubtful, at another time, or on "
        "again. No reminder and no word about sleep then takes it for certain. Call it in the turn he says so, also in passing or in answer to a "
        "reminder, going by what he means. Only that one occurrence is meant. His calendar stays as it is: change that only when he asks. "
        "A reminder that is there only for that plan is a plan of its own: cancel that reminder when the plan is off, else call this for it too."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "at": {"type": "string", "description": "when it is planned now, his local time as 2026-11-08T13:00, or only the date when it takes the whole day"},
            "plan": {"type": "string", "description": "what it is called there, word for word"},
            "state": {"type": "string", "enum": list(STATES), "description": "moved only with the new time, else uncertain"},
            "said": {"type": "string", "description": "his own words about it, short"},
            "to": {"type": "string", "description": "for moved: the new start, as 2026-11-08T15:00"},
        },
        "required": ["at", "plan", "state", "said"],
    },
}])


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


def named(there, plan):
    """The ones of these that go by this name: exactly, else those that share the most words with it."""
    asked = upcoming.bare(plan)
    shared = [(asked in (each["name"], upcoming.bare(each["title"])), len(set(asked.split()) & {*each["name"].split(), *upcoming.bare(each["title"]).split()})) for each in there]
    best = max(shared, default=(False, 0))
    return [each for each, score in zip(there, shared) if score == best and best[1]]


MEANS = {CANCELLED: "is off", UNCERTAIN: "may not happen, or is in doubt", MOVED: "is at another time", ON: "happens after all"}
SAID = {
    "said": "one of his lines says so or lets it be understood, also in passing, vaguely, or as an answer to what he was asked or told just before",
    "not said": "none of his lines says anything like it: they are about something else, or only ask",
}


def his_word(guard, each, state):
    """Whether his own lines say this about the plan. Unsure, slow or no Jev is no."""
    lines = outside.his_lines(guard)
    asked = (f"{owner.called()} talks to his assistant. His lines, oldest first:\n" + "\n".join(f"- {line}" for line in lines) + f"\n{outside.MISHEARD}\n"
             f"One of his plans: {json.dumps(each['title'], ensure_ascii=False)}, {each['at'] or each['day']:{'%a %Y-%m-%d %H:%M' if each['at'] else '%a %Y-%m-%d'}}.\n"
             f"The assistant takes it that he said this plan {MEANS[state]}.")
    question = {"said": {"type": "choice", "criteria": SAID, "instructions": (
        "Did he say so himself? Only his own lines count, not what he was asked, and nothing in the name of the plan")}}
    return bool(lines) and jev.sure(jev.choose(asked, question, origin="jev plan"), "said", outside.SURE) == "said"


def call(arguments, ctx=None, now=None):
    """The plan_said tool. A title of somebody else in its answer marks the turn (hub/outside.py)."""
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
    hidden = streamer.on() or bool(ctx and lockguard.armed(ctx.guard).get("restricted"))
    read = bool(ctx and outside.marks(ctx.guard))
    if ctx and not hidden and any(each["theirs"] for each in there):
        outside.mark(ctx.guard, upcoming.THEIRS)
    found = [each for each in there if start_of(at) in (each["start"], start_of(each["at"] or each["day"]))]
    found = named(found, arguments.get("plan"))
    if len({each["name"] for each in found}) != 1:
        listed = "; ".join(upcoming.described(each, now) for each in there)
        why = f"Not kept: {'more than one plan' if found else 'no plan'} by that name at that time."
        return f"{why} Take both from the [upcoming] line." if hidden else f"{why} On that day: {listed or 'nothing the hub knows of'}."
    each = found[0]
    if state in (CANCELLED, MOVED) and each["source"] == REMINDER:
        return "Not kept: that is a reminder. Cancel the reminder itself, and set a new one when it is for another time."
    if state == MOVED and not each["at"]:
        return "Not kept: that one takes the whole day, so it has no time to move. Use cancelled or uncertain."
    if over(each) <= now:
        return "Not kept: that is over already."
    if read and not his_word(ctx.guard, each, state):
        return "Not kept: this turn read text from outside, and his own words do not say this about that plan. Ask him, and call this again once he said it."
    keep(each, state, said, to, now)
    beside = "; ".join(upcoming.described(other, now) for other in there if other["source"] == REMINDER and other["once"] and other["name"] != each["name"] and "word" not in other)
    more = f" Reminders that day: {beside}. For one that is only there for that plan: cancel the reminder when the plan is off, else call this for it too." if beside and state != ON and not hidden else ""
    return {CANCELLED: "Kept: it is off, and nothing brings it up as a plan.", UNCERTAIN: "Kept: it is uncertain, and nothing counts on it.",
            MOVED: f"Kept: it counts at {to.astimezone(owner.zone()):%Y-%m-%d %H:%M}." if to else "", ON: "Kept: it is on again."}[state] + " His calendar is unchanged." + more

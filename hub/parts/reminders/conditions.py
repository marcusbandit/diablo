"""What has to hold before a due reminder may reach him: he is awake, he is home, he has not done it, it is not too late.

The reminder service keeps these with every reminder and judges the clock at every try (reminders/diablo_reminders/conditions.py).
The hub gets them with the reminder, keeps them in its ledger entry and looks again before each time it says, shows or pings
it (duereminders.py). Each has one place that knows the answer:

    awake   hub/gatekeeper.py, which keeps back what comes while he sleeps. Off means it may wake him
    home    hub/athome.py. This one is for what he said himself. Where any reminder can be done is place.py's to say
    late    the minutes he gave it, else the reminder's own words and its day (moments.py)
    done    the parts, which keep his creatine and the like (the "already done" hook), and else what he said himself:
            Jev reads the talk since shortly before it came due, once for each new line of his. Only a plain yes counts, and no
            answer means it is not done

A reminder whose purpose is known (purposed) is judged against the whole day first (judging.py). For one that repeats Jev then reads
only what he said after it came: a thing meant to be done twice is not done because he did it once.
"""

import datetime as dt
import logging

from ... import jev, origin as origins, owner, parts
from . import moments

logger = logging.getLogger(__name__)

ZONE = owner.zone()
AUTO, NEVER = "auto", "never"
DONE_WHY = "he has done it already"
SURE = 0.9
BACK_S = 6 * 3600
SPACED_S = 3600
LINES_MOST = 30
LINE_CHARS = 300
CACHE_MOST = 100
_read = {}


def defaults(text):
    return {"awake": not moments.wakes(text), "home": False, "done": True, "late": AUTO}


def of(found):
    """The conditions of a ledger entry. One from before there were any has those a new one would get."""
    return {**defaults(found.get("text")), "home": bool(found.get("home_only")), **(found.get("conditions") or {})}


def wakes_him(conditions):
    return (conditions or {}).get("awake") is False


def over(text, due, now, late=AUTO):
    """Whether a reminder's words are over."""
    if late == NEVER:
        return False
    if late != AUTO:
        return now >= float(due) + int(late) * 60
    return moments.over(text, due, now, ZONE)


def day_counts(found):
    """Whether one that repeats ends with its day, as long as he set no limit of its own."""
    return of(found)["late"] == AUTO


def done_already(found, now):
    """Why it need not be said any more because he has done it, or "". Asks Jev, so never on the loop. One whose purpose is known may be a
    second round, so a part counts only what he did from SPACED_S before it came due."""
    conditions = of(found)
    if not conditions["done"] or wakes_him(conditions):
        return ""
    text = str(found.get("text") or "").strip()
    since = float(found.get("due") or found.get("at") or now) - SPACED_S if found.get("purposed") else None
    said = "" if found.get("judged") else parts.ask("already done", text, now, since)
    if said:
        return str(said)
    return DONE_WHY if text and he_said_so(found, text, now) else ""


def he_said_so(found, text, now):
    from ... import db

    since = float(found.get("due") or found.get("at") or now) - BACK_S
    if found.get("purposed") and found.get("repeats"):
        since = float(found.get("at") or now)
    lines = [m for m in db.messages_since(since) if origins.is_turn(m) and float(m.get("ts") or 0) <= now]
    his = [m["id"] for m in lines if m.get("role") == "user"]
    if not his:
        return False
    key = str(found.get("client_id") or text)
    kept = _read.get(key)
    if kept is not None and kept[0] == his[-1]:
        return kept[1]
    done = jev.sure(jev.choose(talk(lines[-LINES_MOST:], text, now), QUESTION, origin="jev reminder"), "done", SURE) == "done"
    if len(_read) >= CACHE_MOST:
        _read.clear()
    _read[key] = (his[-1], done)
    if done:
        logger.info("a reminder is not needed any more: he said he did it")
    return done


QUESTION = {"done": {
    "type": "choice",
    "instructions": "By what he said himself in this talk, has he already done what the reminder asks of him, this time round?",
    "criteria": {
        "done": "he plainly said that he did it, finished it or took care of it",
        "not_done": "he did not say so: he only spoke of it, asked for the reminder, plans it, is about to do it, or did something like it",
        "unclear": "it cannot be told",
    },
}}


def talk(lines, text, now):
    def clock(at):
        return dt.datetime.fromtimestamp(float(at), ZONE).strftime("%H:%M")

    told = "\n".join(f"{clock(m['ts'])} {'He' if m['role'] == 'user' else 'Assistant'}: {' '.join(str(m.get('text') or '').split())[:LINE_CHARS]}"
                     for m in lines)
    return f"It is {clock(now)}. The talk:\n{told}\n\nThe reminder that is due: {text}"

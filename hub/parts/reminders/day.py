"""His day as the reminders are judged by it (planner.py): what was logged, what is planned, his bedtime, where he is and
what was said.

A day runs from 04:00 to 04:00 by his own clock, whatever clock the hub's box keeps. Every part adds what it logged through
the "day records" hook. marks() is the part of it that may change the time of a reminder, and changed() tells whether anything
in it has since a judgement. Time going by is no change: a plan that is over and a reminder that came due drop out without a
word.
"""

import datetime as dt
import logging

from ... import athome, clock, gatekeeper, origin as origins, owner, parts, planwords, upcoming
from . import ledger

logger = logging.getLogger(__name__)

ZONE = owner.zone()
DAY_S = 24 * 3600
MORNING_S = 8 * 3600
TALK_S = 6 * 3600
TALK_MOST = 30
LINE_CHARS = 300
_where = {"state": athome.UNKNOWN}


def day_of(at):
    """The day a moment counts for by his clock, as a date."""
    return (dt.datetime.fromtimestamp(float(at), ZONE) - dt.timedelta(hours=clock.DAY_ROLL_H)).date()


def start_of(date):
    """When that day begins, as epoch seconds."""
    return dt.datetime.combine(date, dt.time(clock.DAY_ROLL_H), ZONE).timestamp()


def on_its_day(text, at):
    """The epoch of a clock time like 01:00 on the day a moment belongs to, a night counting to the day before it."""
    hour, minute = (int(each) for each in text.split(":"))
    day = day_of(at) + dt.timedelta(days=1 if hour < clock.DAY_ROLL_H else 0)
    return dt.datetime.combine(day, dt.time(hour, minute), ZONE).timestamp()


def bed_at(text, now):
    """When he goes to bed today by a clock time. One in the morning is the end of the day, never its start."""
    at = on_its_day(text, now)
    return at + DAY_S if at < start_of(day_of(now)) + MORNING_S else at


def last_minute(at):
    """The last minute of the day a moment belongs to."""
    return start_of(day_of(at) + dt.timedelta(days=1)) - 60


def clock_text(at):
    return dt.datetime.fromtimestamp(float(at), ZONE).strftime("%H:%M")


def look(rows, now, ask_phone=False):
    """What is known at this moment. rows are the reminders of the store. ask_phone waits up to athome.WAIT_S for where he is."""
    start = start_of(day_of(now))
    lines = talk(now)
    before = max((int((row.get("purpose") or {}).get("apart_min") or 0) for row in rows), default=0) * 60
    logged = records(min(start, now - before), now)
    return {"now": now, "start": start, "records": [each for each in logged if each["at"] >= start], "lately": logged, "calendar": calendar(start, now), "words": words(now), "bed": bedtime(rows, now),
            "asleep": gatekeeper.asleep(now), "where": where(ask_phone, now), "talk": lines,
            "line": max((m["id"] for m in lines if m["role"] == "user"), default=0), "rows": rows}


def records(start, now):
    """What was logged since then, oldest first, his answers to reminders among it."""
    out = []
    for hook in parts.hooks("day records"):
        try:
            out += hook(start, now)
        except Exception:
            logger.exception("a part could not say what it logged today")
    out += [{"at": float(found["answered_at"]), "what": f"ticked off the reminder \"{found.get('text')}\""} for found in ledger.load()["entries"].values()
            if found.get("answer") == "done" and start <= float(found.get("answered_at") or 0) <= now]
    return sorted(out, key=lambda each: each["at"])


def calendar(start, now):
    """What his calendars hold for the rest of his day: what he is in the middle of, what is to come, and what takes the whole day.
    Nothing he called off, and what he doubts is marked."""
    found, unread = upcoming.gather(now, rows=[])
    today = day_of(now)
    out = [{"at": each["at"].timestamp() if each["at"] else None, "end": each["ends"].timestamp() if each.get("ends") else None, "what": each["title"] + (", not certain" if upcoming.state_of(each) == planwords.UNCERTAIN else "")}
           for each in found if upcoming.state_of(each) != planwords.CANCELLED and (each["at"] or each["day"] <= today <= each.get("last", each["day"]))]
    out = [each for each in out if not each["at"] or each["at"] < start + DAY_S and (each["end"] or each["at"]) >= now]
    return sorted(out, key=lambda each: each["at"] or 0)


def words(now):
    """What he said himself about plans that are still to come: {what, until} of each."""
    return [{"what": f"{word['title']} ({planned(word)}): {word['state']}" + (f", now at {day_and_time(word['moved'])}" if word["moved"] else "")
             + (f". He said \"{word['said']}\"" if word["said"] else ""), "until": word["until"]} for word in planwords.live(now)]


def planned(word):
    """When the calendar has what he spoke of."""
    return word["start"] if "-" in word["start"] else day_and_time(word["start"])


def day_and_time(at):
    return dt.datetime.fromtimestamp(float(at), ZONE).strftime("%a %Y-%m-%d %H:%M")


def bedtime(rows, now):
    """Lights out today, by his reminders at their own times, else by the setting. None on a hub that knows neither."""
    phone = parts.other("phone", "bedtime")
    if phone is None:
        return None
    found = phone.lights_out_from(rows)
    text = found.strftime("%H:%M") if found else phone.config()["lights_out"]
    try:
        return bed_at(text, now)
    except ValueError:
        return None


def where(ask_phone, now):
    """Home, away or unknown. Without asking his phone a moment that cannot tell keeps what was known last."""
    try:
        state = athome.look()["state"] if ask_phone else athome.phone_says(now=now)["state"]
        if state == athome.UNKNOWN and any(there(now) for there in parts.hooks("at desk")):
            state = athome.HOME
    except Exception:
        logger.exception("could not tell where he is")
        state = athome.UNKNOWN
    if state != athome.UNKNOWN:
        _where["state"] = state
    return _where["state"]


def talk(now):
    """The newest lines between him and the hub."""
    from ... import db

    return [m for m in db.messages_since(now - TALK_S) if origins.is_turn(m) and float(m.get("ts") or 0) <= now][-TALK_MOST:]


def said(lines):
    return "\n".join(f"{clock_text(m['ts'])} {'He' if m['role'] == 'user' else 'Assistant'}: {' '.join(str(m.get('text') or '').split())[:LINE_CHARS]}"
                     for m in lines)


def marks(found):
    """What a judgement rests on, to hold a later look against. ahead has the moment each thing is over with."""
    start, ahead = found["start"], {f"plan {each['what']} {each['at'] or ''} {each['end'] or ''}": each["end"] or each["at"] or 0 for each in found["calendar"]}
    ahead.update({f"word {each['what']}": each["until"] for each in found["words"]})
    for row in found["rows"]:
        if row.get("next_due") and start <= row["next_due"] < start + DAY_S:
            ahead[f"reminder {row['id']} {row.get('anchor_local')} {row.get('repeats')} {row.get('text')} {(row.get('purpose') or {}).get('why', '')}"] = row["next_due"]
    return {"facts": [f"{int(each['at']) // 60} {each['what']}" for each in found["records"]] + [f"bed {found['bed']}", f"he is {found['where']}"],
            "ahead": ahead}


def changed(before, after, now):
    """Whether a judgement made on the marks before may come out another way on those after."""
    if before is None or sorted(before["facts"]) != sorted(after["facts"]):
        return True
    gone = [key for key, at in before["ahead"].items() if key not in after["ahead"] and at > now]
    return bool(gone or set(after["ahead"]) - set(before["ahead"]))

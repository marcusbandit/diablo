"""Why a reminder exists, beside its text and its time, so it can be judged when the day slips.

    why         the goal, in his own terms
    relates     what it hangs on: other reminders, what he logs, his plans
    timing      what makes a time good or bad for it
    room_min    how many minutes it may move from its own time, either way. 0 means the minute itself matters
    not_before  a clock time it may never come before, on its own day. A night counts with the day before it, up to 04:00
    not_after   the same for the latest
    apart_of, apart_min   it may never come sooner than that many minutes after the last logged thing named so
    by          "asked" while only what came with it is known, "read" once the hub has worked out the rest

The hub judges the reason (hub/parts/reminders/replan.py). room_min, not_before, not_after and apart are limits no judgement
may break. One without a purpose, or with only half of one, comes at its time.
"""

import json
import re

ASKED, READ = "asked", "read"
WORDS = ("why", "relates", "timing")
WORDS_MOST = 400
ROOM_MOST = 14 * 24 * 60
APART_MOST = 7 * 24 * 60
_CLOCK = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def clean(value):
    """The purpose as it is stored. Raises ValueError."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise ValueError("the purpose is no JSON") from None
    if not isinstance(value, dict):
        raise ValueError("the purpose must be a JSON object")
    out = {name: " ".join(str(value.get(name) or "").split())[:WORDS_MOST] for name in WORDS}
    out["room_min"] = _minutes(value.get("room_min"), "room_min", ROOM_MOST)
    for name in ("not_before", "not_after"):
        out[name] = _clock(value.get(name), name)
    of, least = " ".join(str(value.get("apart_of") or "").split())[:60], _minutes(value.get("apart_min"), "apart_min", APART_MOST)
    out["apart_of"], out["apart_min"] = (of, least) if of and least else ("", 0)
    out["by"] = READ if value.get("by") == READ else ASKED
    return out


def _minutes(value, name, most):
    if value in (None, ""):
        return 0
    if isinstance(value, bool) or not str(value).isdigit() or int(value) > most:
        raise ValueError(f"{name} must be 0 to {most} minutes")
    return int(value)


def _clock(value, name):
    text = str(value or "").strip()
    if not text:
        return ""
    found = _CLOCK.match(text)
    if not found:
        raise ValueError(f"{name} must be a clock time like 21:00")
    return f"{int(found[1]):02d}:{found[2]}"


def read(row):
    """The purpose of a stored row, {} for none."""
    return _json(row.get("purpose"))


def plan(row):
    """Where the occurrence at hand was moved, {} when it comes at its own time: slot is that own time, at the new one, both
    epochs, why the reason, moves how often it moved."""
    return _json(row.get("plan"))


def _json(text):
    try:
        found = json.loads(text or "{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def dump(found):
    return json.dumps(found, ensure_ascii=False, sort_keys=True) if found else ""


def in_words(found):
    """The purpose for him to read, one line for each thing known."""
    room, lines = found.get("room_min") or 0, []
    for name, title in (("why", "Why"), ("relates", "Goes with"), ("timing", "Timing")):
        if found.get(name):
            lines.append(f"{title}: {found[name]}")
    if found.get("by") == READ:
        lines.append(f"May move: {span(room)} either way" if room else "May move: never, the minute matters")
    lines += [f"{title}: {found[name]}" for name, title in (("not_before", "Never before"), ("not_after", "Never after")) if found.get(name)]
    if found.get("apart_min"):
        lines.append(f"Never sooner than {span(found['apart_min'])} after the last {found['apart_of']}")
    return "\n".join(lines) or "Nothing is known yet about why it is there."


def span(minutes):
    hours, rest = divmod(int(minutes), 60)
    return " ".join(part for part in (f"{hours} h" if hours else "", f"{rest} min" if rest or not hours else "") if part)

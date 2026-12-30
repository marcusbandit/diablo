"""What has to hold before a reminder may reach him. Every reminder has these, a task or message of his has none and runs on time.

    awake   he is up. Off for a wake-up, which is there to get him out of bed.
    home    he is home. Only for one he asked to get there. Turned off by him it leaves anywhere, so the place in its purpose
            (purpose.py) holds it no more either.
    done    it goes unsaid once he has done what it asks.
    late    how long its words hold: auto, a number of minutes after it came due, or never too late.

The scheduler knows the clock, so it judges late at every try. The rest only the hub can tell, which gets them with the
reminder and looks before each time it says, shows or pings it (hub/parts/reminders/conditions.py).

late auto drops a reminder whose own words are over (moments.py) and one that repeats when its day is past. A single
chore that names no time waits until he has seen it.
"""

import json

from . import moments

AUTO, NEVER = "auto", "never"
LATE_MOST_MIN = 7 * 24 * 60
SWITCHES = ("awake", "home", "done")
DAY_OVER = "its day was over"
MOMENT_OVER = "its moment had passed"
TOO_LATE = "it was too late for it"


def defaults(text, kind="remind", home_only=False):
    if kind != "remind":
        return {}
    return {"awake": not moments.wakes(text), "home": bool(home_only), "done": True, "late": AUTO}


def clean_late(value):
    """auto, never or whole minutes. Raises ValueError."""
    word = str(value).strip().lower()
    if word in (AUTO, NEVER):
        return word
    if not word.isdigit() or not 1 <= int(word) <= LATE_MOST_MIN:
        raise ValueError(f"late must be auto, never or 1 to {LATE_MOST_MIN} minutes")
    return int(word)


def changed(conditions, changes):
    """The conditions with some of them set anew. Raises ValueError."""
    out = dict(conditions)
    for name, value in changes.items():
        if name == "late":
            out["late"] = clean_late(value)
        elif name in SWITCHES:
            out[name] = bool(value)
            if name == "home":
                out.pop("anywhere", None)
                out.update({} if value else {"anywhere": True})
        else:
            raise ValueError(f"there is no condition {name}")
    return out


def reworded(conditions, old, new):
    """The same conditions for new words. Whether it is a wake-up follows the words until he set it himself."""
    if conditions and conditions.get("awake") == defaults(old)["awake"]:
        return dict(conditions, awake=defaults(new)["awake"])
    return conditions


def read(row):
    """The conditions of a stored row, with home as it stands now."""
    try:
        found = json.loads(row.get("conditions") or "{}")
    except ValueError:
        found = {}
    if (row.get("kind") or "remind") != "remind":
        return {}
    home = bool(row.get("home_only"))
    return {**defaults(row["text"], "remind", home), **(found if isinstance(found, dict) else {}), "home": home}


def dump(conditions):
    return json.dumps(conditions, sort_keys=True)


def too_late(conditions, text, due, now, zone, repeats=False, slot=None):
    """Why a reminder may not go out any more by the clock, or "". slot is the time it had before it was moved, whose day it keeps."""
    late = conditions.get("late", AUTO)
    if late == NEVER:
        return ""
    if late != AUTO:
        return TOO_LATE if now >= due + int(late) * 60 else ""
    if moments.over(text, due, now, zone):
        return MOMENT_OVER
    return DAY_OVER if repeats and moments.day_over(slot or due, now, zone) else ""

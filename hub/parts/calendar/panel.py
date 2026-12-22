"""The next of his calendars as a tile in the Today row, and what is coming behind it."""

import datetime as dt

from ... import owner, upcoming
from .words import PANEL, SPAN

ID = "calendars"
TITLE = PANEL["title"]
TOOLS = ()
CACHES = ()
DAYS, ROWS = 7, 12


def when(entry, today):
    """The day and the time of an entry, as one looks for it."""
    began = dt.date.fromisoformat(entry["day"])
    day = max(began, today)
    word = {0: PANEL["today"], 1: PANEL["tomorrow"]}.get((day - today).days, f"{day:%A}")
    if entry.get("at") and began < today:
        return word, SPAN.format(first="00:00", last=entry["end"]) if entry.get("until") == today.isoformat() and entry.get("end") else PANEL["day"]
    if entry.get("at") and entry.get("until", "") > (began + dt.timedelta(days=1)).isoformat():
        return word, entry["at"]
    return word, SPAN.format(first=entry["at"], last=entry["end"]) if entry.get("at") and entry.get("end") else entry.get("at") or PANEL["day"]


def coming():
    now = dt.datetime.now(owner.zone())
    found = upcoming.dated(now.date(), now.date() + dt.timedelta(days=DAYS - 1))
    return now.date(), [entry for entry in found if not entry.get("at") or entry["day"] > now.date().isoformat() or (entry.get("end") or entry["at"]) > f"{now:%H:%M}" or (entry.get("until") or "") > now.date().isoformat()]


def panel(section):
    today, found = coming()
    return [{"kind": "list", "title": TITLE, "icon": "calendar", "items": [
        {"title": entry["title"], "detail": " ".join(each for each in (when(entry, today)[0], entry.get("source") or "") if each), "trailing": when(entry, today)[1]} for entry in found[:ROWS]]}] if found else []


def summary():
    """The next thing with a time today or tomorrow."""
    today, found = coming()
    entry = next((entry for entry in found if entry.get("at") and 0 <= (dt.date.fromisoformat(entry["day"]) - today).days < 2), None)
    if entry is None:
        return None
    return {"label": entry["title"] if entry["day"] == today.isoformat() else f"{PANEL['tomorrow']}: {entry['title']}", "value": entry["at"], "icon": "calendar"}

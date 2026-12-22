"""Outlook, work and school calendars at Microsoft, over Graph, signed in with an app that belongs to him."""

import datetime as dt

from . import signing
from .shape import event, person

API = "https://graph.microsoft.com/v1.0"
ANSWERS = {"accepted": "yes", "organizer": "yes", "declined": "no", "tentativelyAccepted": "maybe"}
HEADERS = {"Prefer": 'outlook.timezone="UTC", IdType="ImmutableId"'}
FIELDS = "id,iCalUId,subject,bodyPreview,location,start,end,isAllDay,isCancelled,attendees,organizer,isOrganizer,responseStatus,seriesMasterId,showAs,webLink,onlineMeeting"
PAGES = 100
PREVIEW_CHARS, MORE = 255, "... (the rest is only in Outlook)"


def ask(account, method, path, more=None, **given):
    return signing.ask(account, method, path if path.startswith("https://") else f"{API}/{path}", headers={**HEADERS, **(more or {})}, **given)


def every(account, path, **params):
    found, given = [], {"params": params}
    for _ in range(PAGES):
        page = ask(account, "GET", path, **given)
        found += signing.every(page, "value")
        if not page.get("@odata.nextLink"):
            return found, True
        path, given = str(page["@odata.nextLink"]), {}
    return found, False


def calendars(account):
    return [{"remote": each["id"], "name": each.get("name") or "Calendar", "color": each.get("hexColor"), "main": bool(each.get("isDefaultCalendar")), "writes": bool(each.get("canEdit"))}
            for each in every(account, "me/calendars", **{"$top": 100})[0] if each.get("id")]


def who(account):
    """His address there."""
    found = ask(account, "GET", "me", params={"$select": "mail,userPrincipalName"})
    return found.get("mail") or found.get("userPrincipalName") or ""


def events(account, calendar, first, last):
    low, high = (f"{day.isoformat()}T00:00:00Z" for day in (first - dt.timedelta(days=1), last + dt.timedelta(days=2)))
    found, whole = every(account, f"me/calendars/{signing.quoted(calendar['remote'])}/calendarView", startDateTime=low, endDateTime=high, **{"$top": 500, "$select": FIELDS})
    return signing.rows(found, lambda raw: shaped(raw, account["mine"]), whole)


def when(held, whole):
    """A moment, or a day for what takes whole days."""
    text = str((held or {}).get("dateTime") or "")[:19]
    if not text:
        return None
    found = dt.datetime.fromisoformat(text)
    return found.date() if whole else found.replace(tzinfo=dt.timezone.utc)


def moment(text):
    """A moment as Graph writes one by itself, or nothing."""
    try:
        return dt.datetime.fromisoformat(f"{str(text)[:19]}+00:00") if text else None
    except ValueError:
        return None


def _preview(text):
    """The first of a note, which is all Graph gives with a list, marked when there is more of it."""
    text = str(text or "")
    return text if len(text) < PREVIEW_CHARS else f"{text}{MORE}"


def _who(raw, answer=""):
    held = (raw or {}).get("emailAddress") or {}
    return person(held.get("name"), held.get("address"), answer)


def shaped(raw, mine=()):
    """One event of Graph's as the hub has it, None for one that was called off."""
    whole = bool(raw.get("isAllDay"))
    start, end = when(raw.get("start"), whole), when(raw.get("end"), whole)
    if raw.get("isCancelled") or start is None or end is None or not raw.get("id"):
        return None
    his = raw.get("isOrganizer") is not False
    mine = {each.lower() for each in mine}
    people = [_who(each, ANSWERS.get((each.get("status") or {}).get("response"), "")) for each in raw.get("attendees") or [] if isinstance(each, dict) and each.get("type") != "resource"]
    return event(
        key=raw["id"], uid=raw.get("iCalUId") or "", title=raw.get("subject"), start=start, end=end, place=(raw.get("location") or {}).get("displayName"), note=_preview(raw.get("bodyPreview")),
        people=[dict(each, me=each["mail"].lower() in mine) for each in people], host=_who(raw.get("organizer")) if raw.get("organizer") else None, his=his, series=raw.get("seriesMasterId") or "",
        answer=ANSWERS.get((raw.get("responseStatus") or {}).get("response"), "open"),
        free=raw.get("showAs") in ("free", "workingElsewhere"), maybe=raw.get("showAs") == "tentative", link=raw.get("webLink") or "", ref=raw["id"], online=(raw.get("onlineMeeting") or {}).get("joinUrl") or "")

"""Google Calendar over its own API, signed in with an app that belongs to him."""

import datetime as dt
import html
import re

from ... import owner
from . import signing
from .shape import event, person

API = "https://www.googleapis.com/calendar/v3"
ANSWERS = {"accepted": "yes", "declined": "no", "tentative": "maybe"}
BUSY = {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"}
TAGS = re.compile(r"<(?:br|/p|/div|/li)[^>]*>", re.I), re.compile(r"<[^>]+>")
PAGES = 40


def why(status, said):
    """What a refusal of Google's means, when its status alone does not say."""
    error = said.get("error") if isinstance(said.get("error"), dict) else {}
    reasons = {each.get("reason") for each in error.get("errors") or [] if isinstance(each, dict)} | {each.get("reason") for each in error.get("details") or [] if isinstance(each, dict)}
    if reasons & {"accessNotConfigured", "SERVICE_DISABLED"}:
        return "api_off"
    return "busy" if status == 403 and reasons & BUSY else ""


def ask(account, method, path, **given):
    return signing.ask(account, method, f"{API}/{path}", why=why, **given)


def every(account, path, **params):
    found = []
    for _ in range(PAGES):
        page = ask(account, "GET", path, params=params)
        found += signing.every(page, "items")
        if not page.get("nextPageToken"):
            return found, True
        params["pageToken"] = page["nextPageToken"]
    return found, False


def calendars(account):
    return [{"remote": each["id"], "name": each.get("summaryOverride") or each.get("summary") or each["id"], "color": each.get("backgroundColor"), "main": bool(each.get("primary")),
             "writes": each.get("accessRole") in ("owner", "writer"), "shown": bool(each.get("primary") or each.get("selected")) and not each.get("hidden")}
            for each in every(account, "users/me/calendarList", maxResults=250)[0] if each.get("id") and not each.get("deleted")]


def who(account):
    """His address there: what his first calendar is called."""
    return next((each["remote"] for each in calendars(account) if each["main"]), "")


def events(account, calendar, first, last):
    zone = owner.zone()
    low, high = (dt.datetime.combine(day, dt.time(), zone).isoformat() for day in (first, last + dt.timedelta(days=1)))
    found, whole = every(account, f"calendars/{signing.quoted(calendar['remote'])}/events", singleEvents="true", timeMin=low, timeMax=high, maxResults=2500)
    return signing.rows(found, shaped, whole)


def when(held):
    """A moment, or a day for what takes whole days."""
    if held.get("date"):
        return dt.date.fromisoformat(held["date"])
    return dt.datetime.fromisoformat(held["dateTime"]) if held.get("dateTime") else None


def shaped(raw):
    """One event of Google's as the hub has it, None for what is no event of his day."""
    if raw.get("status") == "cancelled" or raw.get("eventType") == "workingLocation":
        return None
    start, end = when(raw.get("start") or {}), when(raw.get("end") or {})
    if start is None or end is None or not raw.get("id"):
        return None
    host, maker = raw.get("organizer") or {}, raw.get("creator") or {}
    return event(
        key=raw["id"], uid=raw.get("iCalUID") or "", title=raw.get("summary"), start=start, end=end, place=raw.get("location"), note=plain(raw.get("description")),
        people=[dict(person(each.get("displayName"), each.get("email"), ANSWERS.get(each.get("responseStatus"), "")), me=bool(each.get("self")))
                for each in raw.get("attendees") or [] if isinstance(each, dict) and not each.get("resource")],
        host=person(host.get("displayName"), host.get("email")) if host else None, his=not host or bool(host.get("self")), series=raw.get("recurringEventId") or "",
        maybe=raw.get("status") == "tentative", free=raw.get("transparency") == "transparent", link=raw.get("htmlLink") or "", ref=raw["id"],
        maker=person(maker.get("displayName"), maker.get("email")) if maker else None, online=way_in(raw))


def way_in(raw):
    """The link of its video call, Google's own or that of an add-on such as Zoom."""
    ways = (raw.get("conferenceData") or {}).get("entryPoints") or []
    return raw.get("hangoutLink") or next((each.get("uri") for each in ways if isinstance(each, dict) and each.get("entryPointType") == "video"), "") or ""


def plain(text):
    text = str(text or "")
    if "<" not in text:
        return text
    lines, tags = TAGS
    return html.unescape(tags.sub("", lines.sub("\n", text)))

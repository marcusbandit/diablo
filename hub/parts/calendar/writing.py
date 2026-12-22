"""Making, moving and calling off what is in his calendars, at the service it lives at.

Each kind of account answers the same four: make, change, drop and answer. An event is read again right before it is
touched (fresh, and series for every one of a repeat), so a copy a few minutes old never decides whether somebody gets a mail
or what is overwritten. What is written then counts only for the event as it was read there.
"""

import datetime as dt
import uuid
from urllib.parse import urljoin

from ..connections.wire import Problem
from . import google, ics, icswrite, net, outlook, secret, signing, windowszones
from .rules import pattern_of, rule_of

UTC = dt.timezone.utc
YEARS_ASKED, SPAN_DAYS = 5, 1000


def _text(found):
    return found if isinstance(found, str) else ""


def sure(ask, *given, **more):
    """One write. When no answer came, or one that cannot be read, nobody knows whether it was carried out, which is another thing than that it was not."""
    try:
        return ask(*given, **more)
    except Problem as problem:
        raise Problem("unsure" if problem.code in ("slow", "away", "strange", "large") else problem.code) from None


def every(found):
    """The rows of a list that has to be whole, since he is told who hears of it."""
    rows, whole = found
    if not whole:
        raise Problem("large")
    return rows


def guests(events):
    """Everybody in any of these, each once."""
    known = {}
    for event in events:
        for each in event["people"] if event else ():
            known.setdefault(each["mail"].lower() or each["name"], each)
    return list(known.values())


def told(listed, spans):
    """What a card about all of a repeat needs, from each of its events, the one they all come from first: what it is called,
    who is in it, and the times to come that are not where the repeat has them."""
    listed, now = [each for each in listed if each], dt.datetime.now(UTC)
    return {"title": listed[0]["title"], **{name: next((each[name] for each in listed if each[name]), "") for name in ("place", "note")}, "people": guests(listed), "there": guests(listed[:1]),
            "apart": [(start, end) for slot, start, end in spans if isinstance(start, dt.datetime) and slot not in (None, start) and end > now]}


class Google:
    ANSWERS = {"yes": "accepted", "no": "declined", "maybe": "tentative"}

    def at(self, calendar, key=""):
        return f"calendars/{signing.quoted(calendar['remote'])}/events" + (f"/{signing.quoted(key)}" if key else "")

    def raw(self, account, calendar, key):
        return google.ask(account, "GET", self.at(calendar, key))

    def fresh(self, account, calendar, event):
        raw = self.raw(account, calendar, event["ref"])
        found = google.shaped(raw)
        return found and {**found, "raw": raw, "slot": google.when(raw.get("originalStartTime") or raw["start"])}

    def series(self, account, calendar, event):
        raw = self.raw(account, calendar, event["series"])
        times = every(google.every(account, f"{self.at(calendar, event['series'])}/instances", maxResults=2500))
        zone = ics.known_zone(raw["start"].get("timeZone") or calendar.get("zone") or "")
        spans = [(google.when(each.get("originalStartTime") or {}), google.when(each["start"]), google.when(each["end"])) for each in times if google.shaped(each)]
        return {"raw": raw, "start": google.when(raw["start"]), "end": google.when(raw["end"]), "zone": zone, **told([google.shaped(each) for each in (raw, *times)], spans)}

    def match(self, raw):
        return {"If-Match": _text(raw.get("etag")) or "*"}

    def body(self, what, people=None):
        out = {}
        for name, field in (("title", "summary"), ("place", "location"), ("note", "description")):
            if name in what:
                out[field] = what[name]
        if "start" in what:
            for name in ("start", "end"):
                at = what[name]
                out[name] = {"dateTime": at.isoformat(), "timeZone": at.tzinfo.key, "date": None} if isinstance(at, dt.datetime) else {"date": at.isoformat(), "dateTime": None, "timeZone": None}
        if what.get("people"):
            out["attendees"] = [*(people or []), *({"email": each} for each in what["people"])]
        return out

    def make(self, account, calendar, what):
        body = self.body(what)
        for name in ("start", "end"):
            body[name] = {field: value for field, value in body[name].items() if value}
        rule = rule_of(what)
        sure(google.ask, account, "POST", self.at(calendar), params={"sendUpdates": "all" if what.get("people") else "none"}, json={**body, **({"recurrence": [f"RRULE:{rule}"]} if rule else {})})

    def change(self, account, calendar, event, what, whole=None, tell=False):
        raw = (whole or event)["raw"]
        if whole and "by" in what:
            begun = whole["start"].astimezone(whole["zone"])
            what = {**what, "start": begun + what["by"], "end": begun + what["by"] + what["length"]}
        sure(google.ask, account, "PATCH", self.at(calendar, raw["id"]), params={"sendUpdates": "all" if tell else "none"}, headers=self.match(raw), json=self.body(what, raw.get("attendees")))

    def drop(self, account, calendar, event, whole=None, tell=False):
        raw = (whole or event)["raw"]
        sure(google.ask, account, "DELETE", self.at(calendar, raw["id"]), params={"sendUpdates": "all" if tell else "none"}, headers=self.match(raw))

    def answer(self, account, calendar, event, answer, whole=None):
        raw = (whole or event)["raw"]
        sure(google.ask, account, "PATCH", self.at(calendar, raw["id"]), params={"sendUpdates": "all"}, headers=self.match(raw), json={
            "attendees": [{**each, "responseStatus": self.ANSWERS[answer]} if each.get("self") else each for each in raw.get("attendees") or []]})


class Outlook:
    """Graph takes If-Match where an event is written itself. Answering is an order, which takes none. Deleting an event he
    called tells everybody in it."""

    ANSWERS = {"yes": "accept", "no": "decline", "maybe": "tentativelyAccept"}

    def at(self, key):
        return f"me/events/{signing.quoted(key)}"

    def raw(self, account, key):
        return outlook.ask(account, "GET", self.at(key))

    def fresh(self, account, calendar, event):
        raw = self.raw(account, event["ref"])
        found = outlook.shaped(raw, account["mine"])
        return found and {**found, "raw": raw, "slot": self.slot(raw) or outlook.when(raw["start"], bool(raw.get("isAllDay"))), "online": bool(raw.get("isOnlineMeeting"))}

    def slot(self, raw):
        """When the repeat has this one, moved or not."""
        at = outlook.moment(raw.get("originalStart"))
        return at.date() if at and raw.get("isAllDay") else at

    def zone(self, raw):
        """The zone a repeat is kept in, or None when Graph names two or one that is not known."""
        named = {raw.get("originalStartTimeZone"), (((raw.get("recurrence") or {}).get("range") or {}).get("recurrenceTimeZone"))} - {None, ""}
        zones = {windowszones.zone(name) for name in named}
        return zones.pop() if len(zones) == 1 else None

    def series(self, account, calendar, event):
        raw = self.raw(account, event["series"])
        day, last, times = max(outlook.when(raw["start"], True), dt.date.today() - dt.timedelta(days=365)), dt.date.today() + dt.timedelta(days=YEARS_ASKED * 366), []
        while day <= last:
            low, high = (f"{each.isoformat()}T00:00:00Z" for each in (day, min(day + dt.timedelta(days=SPAN_DAYS), last + dt.timedelta(days=1))))
            times += every(outlook.every(account, f"{self.at(event['series'])}/instances", startDateTime=low, endDateTime=high, **{"$top": 500, "$select": f"{outlook.FIELDS},originalStart"}))
            day += dt.timedelta(days=SPAN_DAYS)
        whole = bool(raw.get("isAllDay"))
        spans = [(self.slot(each), outlook.when(each["start"], whole), outlook.when(each["end"], whole)) for each in times]
        return {"raw": raw, "start": outlook.when(raw["start"], whole), "end": outlook.when(raw["end"], whole), "zone": self.zone(raw), **told([outlook.shaped(each, account["mine"]) for each in (raw, *times)], spans)}

    def match(self, raw):
        tag = _text(raw.get("@odata.etag"))
        return {"If-Match": tag} if tag else {}

    def body(self, what, people=None):
        out = {}
        if "title" in what:
            out["subject"] = what["title"]
        if "place" in what:
            out["location"] = {"displayName": what["place"]}
        if "note" in what:
            out["body"] = {"contentType": "text", "content": what["note"]}
        if "start" in what:
            whole = not isinstance(what["start"], dt.datetime)
            out["isAllDay"] = whole
            for name in ("start", "end"):
                at = what[name]
                out[name] = {"dateTime": f"{at.isoformat()}T00:00:00" if whole else f"{at.replace(tzinfo=None):%Y-%m-%dT%H:%M:%S}", "timeZone": what.get("named") or (what["zone"] if whole else at.tzinfo.key)}
        if what.get("people"):
            out["attendees"] = [*(people or []), *({"emailAddress": {"address": each}, "type": "required"} for each in what["people"])]
        return out

    def make(self, account, calendar, what):
        pattern = pattern_of(what)
        sure(outlook.ask, account, "POST", f"me/calendars/{signing.quoted(calendar['remote'])}/events", json={**self.body(what), **({"recurrence": pattern} if pattern else {})})

    def change(self, account, calendar, event, what, whole=None, tell=False):
        raw = (whole or event)["raw"]
        if whole and "by" in what:
            begun = whole["start"].astimezone(whole["zone"])
            what = {**what, "start": begun + what["by"], "end": begun + what["by"] + what["length"], "named": raw["originalStartTimeZone"]}
        sure(outlook.ask, account, "PATCH", self.at(raw["id"]), more=self.match(raw), json=self.body(what, raw.get("attendees")))

    def drop(self, account, calendar, event, whole=None, tell=False):
        raw = (whole or event)["raw"]
        sure(outlook.ask, account, "DELETE", self.at(raw["id"]), more=self.match(raw))

    def answer(self, account, calendar, event, answer, whole=None):
        sure(outlook.ask, account, "POST", f"{self.at((whole or event)['raw']['id'])}/{self.ANSWERS[answer]}", json={"sendResponse": True})


class Caldav:
    """An event is a file here. What is written comes from the text that was judged, and only while it is still that."""

    def ask(self, account, method, address, **given):
        return net.call(method, address, home=account["address"], auth=(account["user"], secret.of(account)), **given)

    def host(self, account):
        return next(iter(account["mine"]), account["user"])

    def file(self, account, event):
        _, headers, body = self.ask(account, "GET", event["ref"])
        return headers.get("etag") or "", body.decode("utf-8", "replace")

    def fresh(self, account, calendar, event):
        day, last = (dt.date.fromisoformat(event[name]) for name in ("day", "last"))
        tag, text = self.file(account, event)
        found = ics.expand(ics.parse(text), day - dt.timedelta(days=400), last + dt.timedelta(days=400), account["mine"])[0]
        one = next((each for each in found if each["key"] == event["key"]), None)
        return one and {**one, "ref": event["ref"], "tag": tag, "file": text, "slot": ics.unstamp(self.stamp(one)) if one["series"] else None}

    def series(self, account, calendar, event):
        whole = icswrite.whole(event["file"])
        return whole and {**whole, **told([{**each, "people": [{**person, "me": person["mail"].lower() in {own.lower() for own in account["mine"]}} for person in each["people"]]} for each in whole["listed"]], whole["spans"])}

    def put(self, account, address, text, **headers):
        sure(self.ask, account, "PUT", address, content=text.encode(), headers={"Content-Type": "text/calendar; charset=utf-8", **headers})

    def make(self, account, calendar, what):
        uid = str(uuid.uuid4())
        self.put(account, urljoin(calendar["remote"], f"{uid}.ics"), icswrite.make(what, uid, self.host(account), dt.datetime.now(UTC)), **{"If-None-Match": "*"})

    def match(self, account, event):
        """What makes a write count only for the file that was judged. A server without a firm tag is asked once more what it has."""
        if event["tag"] and not event["tag"].startswith("W/"):
            return {"If-Match": event["tag"]}
        if self.file(account, event)[1] != event["file"]:
            raise Problem("changed")
        return {}

    def again(self, account, event, text):
        if text is None:
            raise Problem("gone")
        self.put(account, event["ref"], text, **self.match(account, event))

    def stamp(self, event):
        return event["key"].rpartition("/")[2] if event["series"] else ""

    def change(self, account, calendar, event, what, whole=None, tell=False):
        if event["series"] and not whole and "start" not in what:
            what = {**what, **times(event)}
        self.again(account, event, icswrite.changed(event["file"], self.stamp(event), what, self.host(account), dt.datetime.now(UTC), every=bool(whole)))

    def drop(self, account, calendar, event, whole=None, tell=False):
        if event["series"] and not whole:
            self.again(account, event, icswrite.without(event["file"], self.stamp(event), dt.datetime.now(UTC)))
        else:
            sure(self.ask, account, "DELETE", event["ref"], headers=self.match(account, event))

    def answer(self, account, calendar, event, answer, whole=None):
        self.again(account, event, icswrite.answered(event["file"], account["mine"], answer, "" if whole else self.stamp(event), times(event)))


def times(event):
    """The start and end of an event as they are: moments, or days with the end not in it."""
    if event["start"] is None:
        return {"start": dt.date.fromisoformat(event["day"]), "end": dt.date.fromisoformat(event["last"]) + dt.timedelta(days=1)}
    return {name: dt.datetime.fromtimestamp(event[name], UTC) for name in ("start", "end")}


WRITERS = {"google": Google(), "outlook": Outlook(), "caldav": Caldav()}

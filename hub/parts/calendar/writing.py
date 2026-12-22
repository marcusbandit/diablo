"""Making, moving and calling off what is in his calendars, at the service it lives at.

Each kind of account answers the same four: make, change, drop and answer. An event is read again right before it is
touched (fresh), so a copy a few minutes old never decides whether somebody gets a mail or what is overwritten.
"""

import datetime as dt
import uuid
from urllib.parse import urljoin

from ..connections.wire import Problem
from . import google, ics, icswrite, net, outlook, secret, signing
from .rules import pattern_of, rule_of

UTC = dt.timezone.utc


def _text(found):
    return found if isinstance(found, str) else ""


class Google:
    ANSWERS = {"yes": "accepted", "no": "declined", "maybe": "tentative"}

    def at(self, calendar, key=""):
        return f"calendars/{signing.quoted(calendar['remote'])}/events" + (f"/{signing.quoted(key)}" if key else "")

    def raw(self, account, calendar, key):
        return google.ask(account, "GET", self.at(calendar, key))

    def fresh(self, account, calendar, event):
        return google.shaped(self.raw(account, calendar, event["ref"]))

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
        google.ask(account, "POST", self.at(calendar), params={"sendUpdates": "all" if what.get("people") else "none"}, json={**body, **({"recurrence": [f"RRULE:{rule}"]} if rule else {})})

    def change(self, account, calendar, event, what, every=False):
        key = event["series"] if every else event["ref"]
        raw = self.raw(account, calendar, key)
        if every and "by" in what:
            begun = google.when(raw["start"])
            begun = begun.astimezone(ics.zone_of((raw["start"].get("timeZone") or ""), {})) if isinstance(begun, dt.datetime) else begun
            what = {**what, "start": begun + what["by"], "end": begun + what["by"] + what["length"]}
        google.ask(account, "PATCH", self.at(calendar, key), params={"sendUpdates": "all" if event["others"] or what.get("people") else "none"},
                   headers={"If-Match": _text(raw.get("etag")) or "*"}, json=self.body(what, raw.get("attendees")))

    def drop(self, account, calendar, event, every=False):
        google.ask(account, "DELETE", self.at(calendar, event["series"] if every else event["ref"]), params={"sendUpdates": "all" if event["others"] else "none"})

    def answer(self, account, calendar, event, answer, every=False):
        key = event["series"] if every else event["ref"]
        people = self.raw(account, calendar, key).get("attendees") or []
        google.ask(account, "PATCH", self.at(calendar, key), params={"sendUpdates": "all"}, json={
            "attendees": [{**each, "responseStatus": self.ANSWERS[answer]} if each.get("self") else each for each in people]})


class Outlook:
    ANSWERS = {"yes": "accept", "no": "decline", "maybe": "tentativelyAccept"}

    def at(self, key):
        return f"me/events/{signing.quoted(key)}"

    def raw(self, account, key):
        return outlook.ask(account, "GET", self.at(key))

    def fresh(self, account, calendar, event):
        return outlook.shaped(self.raw(account, event["ref"]), account["mine"])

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
                out[name] = {"dateTime": f"{at.isoformat()}T00:00:00" if whole else f"{at.replace(tzinfo=None):%Y-%m-%dT%H:%M:%S}", "timeZone": what["zone"] if whole else at.tzinfo.key}
        if what.get("people"):
            out["attendees"] = [*(people or []), *({"emailAddress": {"address": each}, "type": "required"} for each in what["people"])]
        return out

    def make(self, account, calendar, what):
        pattern = pattern_of(what)
        outlook.ask(account, "POST", f"me/calendars/{signing.quoted(calendar['remote'])}/events", json={**self.body(what), **({"recurrence": pattern} if pattern else {})})

    def change(self, account, calendar, event, what, every=False):
        key = event["series"] if every else event["ref"]
        raw = self.raw(account, key)
        if every and "by" in what:
            begun = outlook.when(raw["start"], False).astimezone(ics.zone_of(raw.get("originalStartTimeZone") or "", {}))
            what = {**what, "start": begun + what["by"], "end": begun + what["by"] + what["length"]}
        outlook.ask(account, "PATCH", self.at(key), json=self.body(what, raw.get("attendees")))

    def drop(self, account, calendar, event, every=False):
        key = self.at(event["series"] if every else event["ref"])
        if event["others"]:
            outlook.ask(account, "POST", f"{key}/cancel", json={})
        else:
            outlook.ask(account, "DELETE", key)

    def answer(self, account, calendar, event, answer, every=False):
        outlook.ask(account, "POST", f"{self.at(event['series'] if every else event['ref'])}/{self.ANSWERS[answer]}", json={"sendResponse": True})


class Caldav:
    def ask(self, account, method, address, **given):
        return net.call(method, address, home=account["address"], auth=(account["user"], secret.of(account)), **given)

    def host(self, account):
        return next(iter(account["mine"]), account["user"])

    def file(self, account, event):
        _, headers, body = self.ask(account, "GET", event["ref"])
        return headers.get("etag") or "", body.decode("utf-8", "replace")

    def fresh(self, account, calendar, event):
        day, last = (dt.date.fromisoformat(event[name]) for name in ("day", "last"))
        found = ics.expand(ics.parse(self.file(account, event)[1]), day - dt.timedelta(days=400), last + dt.timedelta(days=400), account["mine"])[0]
        return next((dict(each, ref=event["ref"]) for each in found if each["key"] == event["key"]), None)

    def put(self, account, address, text, **headers):
        self.ask(account, "PUT", address, content=text.encode(), headers={"Content-Type": "text/calendar; charset=utf-8", **headers})

    def make(self, account, calendar, what):
        uid = str(uuid.uuid4())
        self.put(account, urljoin(calendar["remote"], f"{uid}.ics"), icswrite.make(what, uid, self.host(account), dt.datetime.now(UTC)), **{"If-None-Match": "*"})

    def again(self, account, event, change):
        """Writes the file of an event back changed, unless it changed there meanwhile."""
        etag, text = self.file(account, event)
        text = change(text)
        if text is None:
            raise Problem("gone")
        self.put(account, event["ref"], text, **({"If-Match": etag} if etag and not etag.startswith("W/") else {}))

    def stamp(self, event):
        return event["key"].rpartition("/")[2] if event["series"] else ""

    def change(self, account, calendar, event, what, every=False):
        if event["series"] and not every and "start" not in what:
            what = {**what, **times(event)}
        self.again(account, event, lambda text: icswrite.changed(text, self.stamp(event), what, self.host(account), dt.datetime.now(UTC), every=every))

    def drop(self, account, calendar, event, every=False):
        if event["series"] and not every:
            self.again(account, event, lambda text: icswrite.without(text, self.stamp(event), dt.datetime.now(UTC)))
        else:
            self.ask(account, "DELETE", event["ref"])

    def answer(self, account, calendar, event, answer, every=False):
        self.again(account, event, lambda text: icswrite.answered(text, account["mine"], answer))


def times(event):
    """The start and end of an event as they are: moments, or days with the end not in it."""
    if event["start"] is None:
        return {"start": dt.date.fromisoformat(event["day"]), "end": dt.date.fromisoformat(event["last"]) + dt.timedelta(days=1)}
    return {name: dt.datetime.fromtimestamp(event[name], UTC) for name in ("start", "end")}


WRITERS = {"google": Google(), "outlook": Outlook(), "caldav": Caldav()}

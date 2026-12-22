"""Google Calendar and Microsoft Graph, as far as the hub needs them: who signs in, the calendars, the events."""

import base64
import datetime as dt
import hashlib
import json
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

GOOGLE_CLIENT, GOOGLE_SECRET = "1234-abcdef.apps.googleusercontent.com", "GOCSPX-made-up-secret-01"
OUTLOOK_CLIENT = "11111111-2222-3333-4444-555555555555"


class Service:
    """`given` holds the forms its token address got, `back` the tokens handed back, which ends every
    token of his with this app, as at Google."""

    door, client, client_secret = "", "", ""

    def __init__(self, mail):
        self.mail, self.codes, self.live, self.given, self.back, self.asked = mail, {}, set(), [], [], []
        self.number, self.renews, self.lasts, self.status, self.grants = 0, True, 3600, None, set()
        self.calendars, self.events, self.page, self.wrote = [], {}, 2, []
        self.repeats, self.silent = {}, False

    def agrees(self, url, answer="yes"):
        """He signs in on the page: where the service sends him then."""
        asked = {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}
        assert url.startswith(f"{self.door}?") and asked["client_id"] == self.client and asked["code_challenge_method"] == "S256" and "resource" not in asked, url
        if answer != "yes":
            return f"{asked['redirect_uri']}?error=access_denied&state={asked['state']}"
        self.number += 1
        self.codes[f"code-{self.number}"] = asked
        return f"{asked['redirect_uri']}?code=code-{self.number}&state={asked['state']}{self.also()}"

    def also(self):
        return ""

    def tokens(self, form):
        self.given.append(form)
        if form["client_id"] != self.client or form.get("client_secret", "") != self.client_secret or "resource" in form:
            return httpx.Response(401, json={"error": "invalid_client"})
        if form["grant_type"] == "authorization_code":
            asked = self.codes.pop(form["code"], None)
            challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            good = asked and asked["code_challenge"] == challenge and asked["redirect_uri"] == form["redirect_uri"]
        else:
            good = self.renews and form["refresh_token"] in self.grants
        if not good:
            return httpx.Response(400, json={"error": "invalid_grant"})
        self.number += 1
        self.live = {f"access-token-number-{self.number}"}
        found = {"access_token": f"access-token-number-{self.number}", "token_type": "Bearer", "expires_in": self.lasts}
        return httpx.Response(200, json={**found, **self.renewed(form)})

    def renewed(self, form):
        self.grants.discard(form.get("refresh_token"))
        self.grants.add(f"refresh-token-number-{self.number}")
        return {"refresh_token": f"refresh-token-number-{self.number}"}

    def held(self, key):
        """(the calendar, the event) an id stands for. `repeats` holds what the events of a repeat come from."""
        if key in self.repeats:
            return None, self.repeats[key]
        return next(((name, each) for name, events in self.events.items() for each in events if each["id"] == key), (None, None))

    def __call__(self, request):
        form = {name: values[0] for name, values in parse_qs(request.content.decode()).items()}
        path = request.url.path
        if path.endswith("/token"):
            return self.tokens(form)
        if path.endswith("/revoke"):
            self.back.append(form["token"])
            self.live.clear()
            self.grants.clear()
            return httpx.Response(200)
        self.asked.append(request)
        if self.status:
            return self.status
        if self.silent and request.method != "GET":
            self.silent = False
            self.answered(request)
            raise httpx.ReadTimeout("no answer came")
        if request.headers.get("authorization", "").removeprefix("Bearer ") not in self.live:
            return httpx.Response(401, json={"error": {"code": 401}})
        return self.answered(request)

    def answered(self, request):
        return self.answer(request, [unquote(each) for each in request.url.raw_path.decode().partition("?")[0].split("/")[1:]], dict(request.url.params))


class Google(Service):
    door, client, client_secret = "https://accounts.google.com/o/oauth2/v2/auth", GOOGLE_CLIENT, GOOGLE_SECRET

    def also(self):
        return "&iss=https://accounts.google.com&scope=calendar"

    def renewed(self, form):
        return super().renewed(form) if form["grant_type"] == "authorization_code" else {}

    def answer(self, request, path, asked):
        if path[2:] == ["users", "me", "calendarList"]:
            return httpx.Response(200, json={"kind": "calendar#calendarList", "items": self.calendars})
        if path[2] == "calendars" and path[4:] == ["events"] and path[3] in self.events and request.method == "GET":
            assert asked["singleEvents"] == "true" and "T00:00:00" in asked["timeMin"]
            at = int(asked.get("pageToken") or 0)
            held = self.events[path[3]]
            return httpx.Response(200, json={"kind": "calendar#events", "items": held[at:at + self.page], **({"nextPageToken": str(at + self.page)} if at + self.page < len(held) else {})})
        if path[2] == "calendars" and path[4:5] == ["events"] and path[3] in self.events:
            return self.writes(request, path[3], path[5] if len(path) > 5 else "", asked)
        return httpx.Response(404, json={"error": {"code": 404}})

    def writes(self, request, calendar, key, asked):
        if request.url.path.endswith("/instances"):
            return httpx.Response(200, json={"items": [each for each in self.events[calendar] if each.get("recurringEventId") == key]})
        event = self.repeats.get(key) or next((each for each in self.events[calendar] if each["id"] == key), None)
        if key and event is None:
            return httpx.Response(404, json={"error": {"code": 404}})
        if request.method == "GET":
            return httpx.Response(200, json=event)
        body = json.loads(request.content) if request.content else None
        self.wrote.append((request.method, key, asked["sendUpdates"], body))
        if request.headers.get("if-match") not in (None, "*", (event or {}).get("etag")):
            return httpx.Response(412, json={"error": {"code": 412}})
        if request.method == "DELETE":
            self.repeats.pop(key, None)
            self.events[calendar][:] = [each for each in self.events[calendar] if key not in (each["id"], each.get("recurringEventId"))]
            return httpx.Response(204)
        if request.method == "POST":
            event = {"id": f"new-{len(self.wrote)}", "status": "confirmed", "organizer": {"email": self.mail, "self": True}}
            self.events[calendar].append(event)
        for name, value in body.items():
            event[name] = {**(event.get(name) or {}), **value} if isinstance(value, dict) else value
        return httpx.Response(200, json=event)


class Graph(Service):
    door, client = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize", OUTLOOK_CLIENT

    def answer(self, request, path, asked):
        assert request.headers["prefer"].startswith('outlook.timezone="UTC"')
        if path == ["v1.0", "me"]:
            return httpx.Response(200, json={"mail": None, "userPrincipalName": self.mail})
        if path == ["v1.0", "me", "calendars"]:
            return httpx.Response(200, json={"value": self.calendars})
        if path[:3] == ["v1.0", "me", "calendars"] and path[4:] == ["calendarView"] and path[3] in self.events:
            assert asked["startDateTime"].endswith("Z")
            at = int(asked.get("$skip") or 0)
            held = self.events[path[3]]
            more = str(request.url.copy_merge_params({"$skip": str(at + self.page)}))
            return httpx.Response(200, json={"value": held[at:at + self.page], **({"@odata.nextLink": more} if at + self.page < len(held) else {})})
        if path[:3] == ["v1.0", "me", "calendars"] and path[4:] == ["events"] or path[:3] == ["v1.0", "me", "events"]:
            return self.writes(request, path, asked)
        return httpx.Response(404, json={"error": {"code": "ErrorItemNotFound"}})

    def writes(self, request, path, asked):
        body = json.loads(request.content) if request.content else None
        if path[2] == "calendars":
            self.wrote.append(("POST", "", body))
            self.events[path[3]].append({"id": f"new-{len(self.wrote)}", "isOrganizer": True, "attendees": [], **body})
            return httpx.Response(201, json=self.events[path[3]][-1])
        calendar, event = self.held(path[3])
        if event is None:
            return httpx.Response(404, json={"error": {"code": "ErrorItemNotFound"}})
        if path[4:] == ["instances"]:
            first, last = (dt.date.fromisoformat(asked[name][:10]) for name in ("startDateTime", "endDateTime"))
            assert first < last and (last - first).days <= 1825 and "originalStart" in asked["$select"]
            return httpx.Response(200, json={"value": [each for events in self.events.values() for each in events if each.get("seriesMasterId") == path[3]]})
        if request.method == "GET":
            return httpx.Response(200, json=event)
        self.wrote.append((request.method, "/".join(path[3:]), body))
        if request.headers.get("if-match") not in (None, event.get("@odata.etag")):
            return httpx.Response(412, json={"error": {"code": "ErrorIrresolvableConflict"}})
        if path[3] in self.repeats:
            return httpx.Response(200, json=event)
        if request.method == "DELETE" or path[4:] == ["cancel"]:
            self.events[calendar].remove(event)
            return httpx.Response(202)
        if path[4:]:
            event["responseStatus"] = {"response": {"accept": "accepted", "decline": "declined", "tentativelyAccept": "tentativelyAccepted"}[path[4]]}
            return httpx.Response(202)
        event.update(body)
        return httpx.Response(200, json=event)

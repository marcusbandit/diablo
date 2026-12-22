"""Google Calendar and Microsoft Graph, as far as the hub needs them: who signs in, the calendars, the events."""

import base64
import hashlib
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
        self.calendars, self.events, self.page = [], {}, 2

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
        if request.headers.get("authorization", "").removeprefix("Bearer ") not in self.live:
            return httpx.Response(401, json={"error": {"code": 401}})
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
        if path[2] == "calendars" and path[4:] == ["events"] and path[3] in self.events:
            assert asked["singleEvents"] == "true" and "T00:00:00" in asked["timeMin"]
            at = int(asked.get("pageToken") or 0)
            held = self.events[path[3]]
            return httpx.Response(200, json={"kind": "calendar#events", "items": held[at:at + self.page], **({"nextPageToken": str(at + self.page)} if at + self.page < len(held) else {})})
        return httpx.Response(404, json={"error": {"code": 404}})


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
        return httpx.Response(404, json={"error": {"code": "ErrorItemNotFound"}})

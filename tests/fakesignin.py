"""A service that signs its users in with OAuth: an MCP server and, at an address of its own, who signs in for it."""

import base64
import hashlib
import json
from urllib.parse import parse_qs, urlsplit

import httpx

from tests.fakemcp import Server

HOME = "https://notes.example.com"
DOOR = "https://login.example.org"


class Service:
    """`given` holds the forms its token address got, `back` the tokens handed back. Every token works until it is ended."""

    def __init__(self, tools=None, home=HOME, door=DOOR):
        self.home, self.door = home, door
        self.notes = Server(tools)
        self.about = {"resource": f"{self.home}/mcp", "authorization_servers": [self.door], "scopes_supported": ["notes.read", "notes.write"]}
        self.meta = {"issuer": self.door, "authorization_endpoint": f"{self.door}/authorize", "token_endpoint": f"{self.door}/token", "registration_endpoint": f"{self.door}/register",
                     "revocation_endpoint": f"{self.door}/revoke", "code_challenge_methods_supported": ["S256"], "authorization_response_iss_parameter_supported": True}
        self.app, self.codes, self.live, self.seen = {}, {}, set(), []
        self.given, self.back = [], []
        self.lasts, self.renews, self.number = 3600, True, 0
        self.fails = {}

    def agrees(self, url, answer="yes"):
        """He signs in on the page: where the service sends him then."""
        asked = {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}
        assert url.startswith(f"{self.door}/authorize?") and asked["client_id"] == "app-1" and asked["code_challenge_method"] == "S256"
        assert asked["redirect_uri"] in self.app["redirect_uris"] and asked["resource"] == self.about["resource"]
        if answer != "yes":
            return f"{asked['redirect_uri']}?error=access_denied&state={asked['state']}&iss={self.door}"
        self.number += 1
        self.codes[f"code-{self.number}"] = asked
        return f"{asked['redirect_uri']}?code=code-{self.number}&state={asked['state']}&iss={self.door}"

    def tokens(self, form):
        self.given.append(form)
        if form["grant_type"] == "authorization_code":
            asked = self.codes.pop(form["code"], None)
            challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            good = asked and asked["code_challenge"] == challenge and asked["redirect_uri"] == form["redirect_uri"]
        else:
            good = self.renews and form["refresh_token"] == f"refresh-token-number-{self.number}"
            self.number += 1
        if not good:
            return httpx.Response(400, json={"error": "invalid_grant"})
        self.live = {f"access-token-number-{self.number}"}
        return httpx.Response(200, json={"access_token": f"access-token-number-{self.number}", "token_type": "Bearer", "expires_in": self.lasts, "refresh_token": f"refresh-token-number-{self.number}"})

    def __call__(self, request):
        self.seen.append(request)
        where = f"{request.url.scheme}://{request.url.host}{request.url.path}"
        if where in self.fails:
            return self.fails[where]
        if where == f"{self.home}/mcp":
            if request.headers.get("authorization", "").removeprefix("Bearer ") not in self.live:
                return httpx.Response(401, headers={"WWW-Authenticate": f'Bearer resource_metadata="{self.home}/.well-known/oauth-protected-resource/mcp"'})
            return self.notes(request)
        if where == f"{self.home}/.well-known/oauth-protected-resource/mcp":
            return httpx.Response(200, json=self.about)
        if where == f"{self.door}/.well-known/oauth-authorization-server":
            return httpx.Response(200, json=self.meta)
        if where == f"{self.door}/register":
            self.app = json.loads(request.content)
            return httpx.Response(201, json={**self.app, "client_id": "app-1"})
        form = {name: values[0] for name, values in parse_qs(request.content.decode()).items()}
        if where == f"{self.door}/token":
            return self.tokens(form)
        if where == f"{self.door}/revoke":
            self.back.append(form["token"])
            return httpx.Response(200)
        return httpx.Response(404)

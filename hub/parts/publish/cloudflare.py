"""Cloudflare as a host: every page is a Worker of its own that has one file and no code (static assets).

So each has an origin of its own, <name>.<his subdomain>.workers.dev, and nothing runs there that could be asked for
anything. The token needs one permission, Workers Scripts: Edit. The calls are those of
developers.cloudflare.com/workers/static-assets/direct-upload and /api/resources/workers, read on 2026-12-22.
"""

import base64
import hashlib
import json
import re
from urllib.parse import quote

import httpx

from .hosts import Place, Problem, Unsure

API = "https://api.cloudflare.com/client/v4"
RIGHTS = quote(json.dumps([{"key": "workers_scripts", "type": "edit"}], separators=(",", ":")))
ACCOUNT = re.compile(r"[0-9a-f]{32}")
HOME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
GONE = 10007
WAIT_S = 45


def client():
    """Every call goes out through this one, so a test can answer in Cloudflare's place. A redirect is never followed: the token would go along."""
    return httpx.Client(timeout=httpx.Timeout(WAIT_S, connect=10), follow_redirects=False)


def _errors(found):
    listed = found.get("errors") if isinstance(found, dict) else None
    return [each for each in listed if isinstance(each, dict)] if isinstance(listed, list) else []


def _call(http, method, path, token, **more):
    """The result of one call. Raises Problem when it was refused or never left, Unsure when nobody can tell."""
    try:
        answer = http.request(method, f"{API}{path}", headers={"Authorization": f"Bearer {token}"}, **more)
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise Problem("away") from None
    except httpx.HTTPError as error:
        raise Unsure(type(error).__name__) from None
    try:
        found = answer.json()
    except ValueError:
        found = {}
    if answer.status_code in (200, 201, 202) and isinstance(found, dict) and found.get("success"):
        return found.get("result")
    errors = _errors(found)
    detail = " ".join(str(errors[0].get("message") or "").split())[:160] if errors else f"error {answer.status_code}"
    if any(each.get("code") == GONE for each in errors) or answer.status_code == 404:
        raise Problem("gone", detail)
    if answer.status_code in (400, 401, 403):
        raise Problem("rights" if answer.status_code == 403 else "token" if answer.status_code == 401 else "refused", detail)
    if 400 <= answer.status_code < 500:
        raise Problem("refused", detail)
    raise Unsure(detail)


class Cloudflare:
    id = "cloudflare"
    name = "Cloudflare"
    token_page = f"https://dash.cloudflare.com/?to=/:account/api-tokens&permissionGroupKeys={RIGHTS}&name=Diablo%20pages"

    def connect(self, token):
        """Whose token it is. Lists the Workers once, which tells whether it holds the right permission at all."""
        with client() as http:
            try:
                accounts = _call(http, "GET", "/accounts?per_page=5", token)
                ids = [str(each.get("id") or "") for each in accounts if isinstance(each, dict)] if isinstance(accounts, list) else []
                ids = [each for each in ids if ACCOUNT.fullmatch(each)]
                if len(ids) != 1:
                    raise Problem("accounts" if ids else "rights")
                _call(http, "GET", f"/accounts/{ids[0]}/workers/scripts", token)
                try:
                    found = _call(http, "GET", f"/accounts/{ids[0]}/workers/subdomain", token)
                except Problem as problem:
                    raise Problem("no_home") if problem.code in ("gone", "refused") else problem from None
            except Problem as problem:
                # A token that is no token at all is a 400 here.
                raise Problem("token") if problem.code in ("refused", "gone") else problem from None
            except Unsure:
                raise Problem("away") from None
        home = str((found or {}).get("subdomain") or "") if isinstance(found, dict) else ""
        if not HOME.fullmatch(home):
            raise Problem("no_home")
        return Place(account=ids[0], home=home)

    def address(self, place, name):
        return f"https://{name}.{place.home}.workers.dev/"

    def put(self, place, token, name, page, headers, new):
        if not NAME.fullmatch(name):
            raise Problem("refused", "the name")
        script = f"/accounts/{place.account}/workers/scripts/{name}"
        mark = hashlib.sha256(page).hexdigest()[:32]
        rules = "/*\n" + "".join(f"  {key}: {value}\n" for key, value in headers.items())
        with client() as http:
            try:
                session = _call(http, "POST", f"{script}/assets-upload-session", token, json={"manifest": {"/index.html": {"hash": mark, "size": len(page)}}})
                done = str(session["jwt"])
                if session.get("buckets"):
                    sent = _call(http, "POST", f"/accounts/{place.account}/workers/assets/upload?base64=true", done,
                                 files={mark: (mark, base64.b64encode(page), "text/html; charset=utf-8")})
                    done = str(sent["jwt"])
            except (Unsure, KeyError, TypeError, AttributeError):
                # Nothing is online before the next call.
                raise Problem("away") from None
            meta = {"assets": {"jwt": done, "config": {"html_handling": "auto-trailing-slash", "not_found_handling": "none", "_headers": rules}}}
            _call(http, "PUT", script, token, files={"metadata": (None, json.dumps(meta), "application/json")})
            try:
                # Old versions have addresses of their own, and those stay off.
                _call(http, "POST", f"{script}/subdomain", token, json={"enabled": True, "previews_enabled": False})
            except (Problem, Unsure) as error:
                if not new:
                    raise Unsure(str(error)) from None
                try:
                    self._delete(http, script, token)
                except Problem:
                    raise Unsure(str(error)) from None
                raise Problem("refused", getattr(error, "detail", "") or str(error)) from None

    def _delete(self, http, script, token):
        try:
            _call(http, "DELETE", f"{script}?force=true", token)
        except Problem as problem:
            if problem.code != "gone":
                raise
        except Unsure as unsure:
            raise Problem("still_online", str(unsure)) from None

    def remove(self, place, token, name):
        with client() as http:
            self._delete(http, f"/accounts/{place.account}/workers/scripts/{name}", token)

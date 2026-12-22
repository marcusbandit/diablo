"""Signing in at a server that takes OAuth: authorization code with PKCE, and an app that registers itself.

The server names who signs him in, so every address it names is checked before the hub goes there. The page he signs
in on is opened by him. A sign in that is under way lives in memory for ten minutes and ends once. Tokens go to the
keyring, are renewed before they run out, and are handed back to the service when the connection goes.
"""

import base64
import hashlib
import logging
import re
import secrets
import threading
import time
from urllib.parse import parse_qs, quote, urlencode, urlsplit, urlunsplit

import httpx

from ... import webline
from . import addresses, keyring
from .wire import Deadline, Problem, read
from .words import SIGN_IN

logger = logging.getLogger(__name__)

OAUTH = "oauth"
BODY_BYTES = 256 * 1024
OPEN_S = 600
OPEN_MOST = 20
SOON_S = 5
EARLY_S = 10 * 60
PART = 0.6
REST_S = 60
LONGEST_S = 10 * 365 * 86400
SHORTEST = 16
LOOPBACK = "http://127.0.0.1:8755"
LANDING = "/v1/connections/signed-in"
_lock = threading.Lock()
_open = {}
_renewing = {}
_rest = {}


def fetch(method, url, server, deadline, transport=None, **given):
    """(status, headers, the JSON object or {}) of one request to an address the server named."""
    home = addresses.at_home(server, deadline)
    url = addresses.named_by(url, home, deadline)
    left = deadline.left()
    try:
        with webline.within(deadline, public=not home), \
                httpx.Client(follow_redirects=False, trust_env=False, transport=transport or webline.Transport()) as client:
            with client.stream(method, url, headers={"Accept": "application/json", "Accept-Encoding": "identity"}, timeout=httpx.Timeout(left, connect=min(left, 6)), **given) as reply:
                body = b""
                if reply.headers.get("content-encoding", "identity").strip().lower() != "identity":
                    raise Problem("strange")
                for chunk in reply.iter_raw():
                    body += chunk
                    if len(body) > BODY_BYTES:
                        raise Problem("large")
                    deadline.left()
    except httpx.TimeoutException:
        raise Problem("slow") from None
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        raise Problem("away") from None
    try:
        found = read(body)
    except ValueError:
        found = {}
    return reply.status_code, reply.headers, found if isinstance(found, dict) else {}


def _first(urls, server, deadline, transport):
    """The first of these that answers with a JSON object."""
    for url in urls:
        status, _, found = fetch("GET", url, server, deadline, transport)
        if status == 200 and found:
            return found
        if status >= 500:
            raise Problem("away")
    return {}


def _challenge(address, deadline, transport):
    """What the server says about signing in when it is asked without a key."""
    _, headers, _ = fetch("POST", address, address, deadline, transport, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    said = headers.get("www-authenticate", "")
    return {name: value for name, value in re.findall(r'(resource_metadata|scope)="([^"]{1,2000})"', said)}


def _text(found, name):
    value = found.get(name)
    return value if isinstance(value, str) else ""


def _words(value):
    return [each for each in value if isinstance(each, str)] if isinstance(value, list) else []


def discover(address, deadline, transport=None):
    """Who signs him in for a server, and where. All of it is at one place, or a server could have him sign in at an honest
    service and take the code itself. Raises Problem when it has no sign in that works here."""
    parts = urlsplit(address)
    root, path = addresses.origin(address), parts.path.rstrip("/")
    said = _challenge(address, deadline, transport)
    named = [said["resource_metadata"]] if addresses.origin(said.get("resource_metadata", "")) == root else []
    about = _first([*named, *dict.fromkeys(f"{root}/.well-known/oauth-protected-resource{each}" for each in (path, ""))], address, deadline, transport)
    resource = _text(about, "resource") or address
    if about and (addresses.origin(resource) != root or not f"{path}/".startswith(f"{urlsplit(resource).path.rstrip('/')}/")):
        raise Problem("strange")
    issuer = next(iter(_words(about.get("authorization_servers"))), root)
    found = urlsplit(issuer)
    base, under = f"{found.scheme}://{found.netloc}", found.path.rstrip("/")
    meta = _first(dict.fromkeys((f"{base}/.well-known/oauth-authorization-server{under}", f"{base}/.well-known/openid-configuration{under}",
                                 f"{base}{under}/.well-known/openid-configuration")), address, deadline, transport)
    if not meta or "S256" not in _words(meta.get("code_challenge_methods_supported")):
        raise Problem("no_sign_in")
    if _text(meta, "issuer").rstrip("/") != issuer.rstrip("/"):
        raise Problem("strange")
    home = addresses.at_home(address, deadline)
    where = {name: addresses.named_by(_text(meta, name), home, deadline) for name in ("authorization_endpoint", "token_endpoint")}
    for name in ("registration_endpoint", "revocation_endpoint"):
        where[name] = addresses.named_by(_text(meta, name), home, deadline) if _text(meta, name) else ""
    if any(each and addresses.origin(each) != addresses.origin(base) for each in where.values()):
        raise Problem("no_sign_in")
    return {**where, "issuer": meta["issuer"], "resource": resource, "scope": said.get("scope") or " ".join(_words(about.get("scopes_supported"))),
            "names_issuer": meta.get("authorization_response_iss_parameter_supported") is True,
            "methods": _words(meta.get("token_endpoint_auth_methods_supported"))}


def _fit(secret):
    """Whether a key a service made up, if there is one, can be told from plain words. The hub refuses to send on what holds one."""
    return not secret or (len(secret) >= SHORTEST and secret.isascii() and secret.isprintable() and "://" not in secret)


def register(address, found, back, deadline, transport=None):
    """Makes the hub an app of that service. The id it goes by, and its secret when it was given one."""
    if not found["registration_endpoint"]:
        raise Problem("no_register")
    how = next((each for each in ("none", "client_secret_post", "client_secret_basic") if each in found["methods"]), "none" if not found["methods"] else "")
    if not how:
        raise Problem("no_sign_in")
    status, _, made = fetch("POST", found["registration_endpoint"], address, deadline, transport, json={
        "client_name": SIGN_IN["app"], "redirect_uris": [back], "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
        "token_endpoint_auth_method": how, **({"scope": found["scope"]} if found["scope"] else {})})
    if status not in (200, 201) or not _text(made, "client_id"):
        raise Problem("no_register")
    if not _fit(_text(made, "client_secret")):
        raise Problem("strange")
    return {"client": made["client_id"], "client_secret": _text(made, "client_secret"), "how": _text(made, "token_endpoint_auth_method") or how}


def back_to(page, host, landing=LANDING):
    """(where the service sends him after, whether he has to bring that address himself). The hub's page can only be
    named when he has it open over https or on this very box; else he ends on an address nobody answers, and pastes it."""
    found = urlsplit(str(page or ""))
    if found.netloc == host and (found.scheme == "https" or (found.scheme == "http" and found.hostname in ("127.0.0.1", "localhost", "::1"))):
        return f"{found.scheme}://{found.netloc}{landing}", False
    return f"{LOOPBACK}{landing}", True


def begin(draft, page, host, transport=None, seconds=20):
    """Starts a sign in for a connection that is not kept before it is done. The page he is to open."""
    deadline = Deadline(seconds)
    try:
        found = discover(draft["address"], deadline, transport)
    except ValueError:
        raise Problem("strange") from None
    back, paste = back_to(page, host)
    app = register(draft["address"], found, back, deadline, transport)
    return opened(draft, {**found, **app}, back, paste)


def opened(draft, about, back, paste, landing=LANDING, also=None):
    """The page of a sign in where the hub is an app already, which `about` describes. `landing` is the path of the hub that may end it, `also`
    what this service wants asked besides."""
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    with _lock:
        for old in [each for each, held in _open.items() if held["until"] < time.monotonic()]:
            del _open[old]
        while len(_open) >= OPEN_MOST:
            del _open[next(iter(_open))]
        _open[state] = {"draft": draft, "about": about, "back": back, "landing": landing, "verifier": verifier, "until": time.monotonic() + OPEN_S}
    page_there = urlsplit(about["authorization_endpoint"])
    asked = {"response_type": "code", "client_id": about["client"], "redirect_uri": back, "state": state, **({"resource": about["resource"]} if about["resource"] else {}),
             "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode(), "code_challenge_method": "S256",
             **({"scope": about["scope"]} if about["scope"] else {}), **(also or {})}
    query = "&".join(each for each in (page_there.query, urlencode(asked)) if each)
    return {"url": urlunsplit(page_there._replace(query=query)), "at": page_there.hostname, "paste": paste}


def pasted(text, landing=LANDING):
    """What the address he ended on says."""
    found = urlsplit(str(text or "").strip())
    if found.path != landing:
        raise Problem("paste")
    return {name: values[0] for name, values in parse_qs(found.query).items()}


def finish(said, transport=None, seconds=20, landing=LANDING):
    """(the connection as it was asked for, its tokens, what is known about them), out of what the service sent him back with."""
    with _lock:
        state = str(said.get("state") or "")
        held = _open.pop(state) if _open.get(state, {}).get("landing") == landing else None
    if held is None or held["until"] < time.monotonic():
        raise Problem("late")
    about = held["about"]
    if about["issuer"] and said.get("iss") != about["issuer"] and (said.get("iss") or about["names_issuer"]):
        raise Problem("strange")
    if said.get("error") or not said.get("code"):
        raise Problem("said_no")
    tokens, times = _tokens(held["draft"]["address"], about, {"grant_type": "authorization_code", "code": said["code"], "redirect_uri": held["back"],
                                                             "code_verifier": held["verifier"]}, about["client_secret"], Deadline(seconds), transport)
    known = {name: about[name] for name in ("issuer", "resource", "scope", "token_endpoint", "revocation_endpoint", "client", "how")}
    return held["draft"], {**tokens, "client_secret": about["client_secret"]}, {**known, **times, "back": held["back"], "grant": secrets.token_hex(8)}


def _signed(about, client_secret):
    """How the hub says which app it is: (form fields, how httpx signs it)."""
    if about["how"] == "client_secret_basic" and client_secret:
        return {}, {"auth": (quote(about["client"], safe=""), quote(client_secret, safe=""))}
    return {"client_id": about["client"], **({"client_secret": client_secret} if client_secret else {})}, {}


def _tokens(address, about, form, client_secret, deadline, transport):
    fields, signed = _signed(about, client_secret)
    status, _, found = fetch("POST", about["token_endpoint"], address, deadline, transport, data={**form, **fields, **({"resource": about["resource"]} if about["resource"] else {})}, **signed)
    if status in (400, 401) and _text(found, "error") in ("invalid_grant", "invalid_client", "unauthorized_client", "interaction_required", "consent_required"):
        raise Problem("signed_out")
    access = _text(found, "access_token")
    if status >= 500 or status == 429:
        raise Problem("away")
    if status != 200 or not access or not _fit(access) or not _fit(_text(found, "refresh_token")) or (_text(found, "token_type") or "bearer").lower() != "bearer":
        raise Problem("strange")
    lasts = found.get("expires_in")
    lasts = float(min(lasts, LONGEST_S)) if isinstance(lasts, (int, float)) and not isinstance(lasts, bool) and lasts > 0 else None
    return {"access": access, "refresh": _text(found, "refresh_token")}, {"lasts": lasts, "ends": time.time() + lasts if lasts else None}


def _held(connection, refused, ahead):
    """(the tokens, what is known about them, whether the token still works, whether it may stay as it is). Raises Problem."""
    held, about = keyring.both(connection["id"], connection["address"])
    if not isinstance(held, dict) or about.get("out"):
        raise Problem("signed_out")
    left = about["ends"] - time.time() if about.get("ends") else float("inf")
    good = held["access"] != refused and left > 0
    return held, about, good, good and left > (min(EARLY_S, (about.get("lasts") or EARLY_S * 5) / 5) if ahead else SOON_S)


def turn_of(connection_id):
    """The lock whoever renews or replaces the tokens of a connection holds."""
    with _lock:
        return _renewing.setdefault(connection_id, threading.Lock())


def access(connection, deadline, transport=None, refused="", ahead=False):
    """The token to use now. It is renewed when it ends or the server refused it, and with ahead a while before that.
    A renewal never takes all the time of a call, and one that works is used when it cannot be renewed. After one that failed
    no call waits for another for a minute. Raises Problem."""
    held, about, good, stays = _held(connection, refused, ahead)
    if stays:
        return held["access"]
    if not ahead and _rest.get(about.get("grant"), 0) > time.monotonic():
        if good:
            return held["access"]
        raise Problem("no_renew")
    part = deadline if ahead else Deadline(deadline.left() * PART)
    turn = turn_of(connection["id"])
    if not turn.acquire(timeout=part.left()):
        if good:
            return held["access"]
        raise Problem("no_renew")
    try:
        held, about, good, stays = _held(connection, refused, ahead)
        if stays or (good and not held.get("refresh")):
            return held["access"]
        return _renewed(connection, held, about, part, transport)
    except Problem as problem:
        if problem.code == "signed_out" and not about.get("out"):
            raise Problem("signed_out" if keyring.note(connection["id"], about.get("grant"), out=True) else "off") from None
        if problem.code in ("signed_out", "off"):
            raise
        _rest[about.get("grant")] = time.monotonic() + REST_S
        if good:
            return held["access"]
        raise Problem("no_renew") from None
    finally:
        turn.release()


def _renewed(connection, held, about, deadline, transport):
    if not held.get("refresh"):
        raise Problem("signed_out")
    address = connection["address"]
    tokens, times = _tokens(address, about, {"grant_type": "refresh_token", "refresh_token": held["refresh"]}, held.get("client_secret", ""), deadline, transport)
    tokens = {**held, **tokens, "refresh": tokens["refresh"] or held["refresh"], "before": held["access"]}
    if not keyring.note(connection["id"], about.get("grant"), tokens, **times):
        threading.Thread(target=give_back, args=(address, tokens, about, transport), daemon=True).start()
        raise Problem("off")
    _rest.pop(about.get("grant"), None)
    return tokens["access"]


def give_back(address, held, about, transport=None, seconds=10):
    """Tells the service to end these tokens. A service that does not answer keeps nobody waiting."""
    if not isinstance(held, dict) or not about.get("revocation_endpoint"):
        return
    fields, signed = _signed(about, held.get("client_secret", ""))
    deadline = Deadline(seconds)
    for kind in ("refresh", "access"):
        if held.get(kind):
            try:
                fetch("POST", about["revocation_endpoint"], address, deadline, transport, data={"token": held[kind], "token_type_hint": f"{kind}_token", **fields}, **signed)
            except Problem as problem:
                logger.info("a token could not be given back: %s", problem.code)
                return


def let_go(connection, transport=None):
    """Drops the key of a connection. Tokens are given back in the background."""
    held, about = keyring.both(connection["id"], connection["address"])
    keyring.drop(connection["id"])
    if isinstance(held, dict) and about.get("revocation_endpoint"):
        threading.Thread(target=give_back, args=(connection["address"], held, about, transport), daemon=True).start()

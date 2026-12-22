"""Signing in at Google and at Microsoft, with an app that belongs to him, and calling them with what that gave.

Neither lets an app register itself, so he makes one there once and brings what it goes by. The rest is the sign in of his
connections (hub/parts/connections/signin.py): PKCE, tokens in the keyring, renewed before they end. An app in
Google's "Personal mode" only lets in the account that made it and needs no check by Google, and its sign in does not end after a week as that of
an app in testing does. Microsoft gets a public app without a secret, since those run out.
"""

import re
from dataclasses import dataclass, field
from urllib.parse import quote, urlencode

from ..connections import keyring, signin
from ..connections.wire import Deadline, Problem
from . import net, secret, store
from .ics import Room

LANDING = "/v1/calendars/signed-in"
GOOGLE, OUTLOOK = "google", "outlook"
CALL_S = 25


@dataclass(frozen=True)
class Door:
    """Where he signs in for one kind of account. address is what its tokens are kept for, client the shape of an app's id."""

    address: str
    authorize: str
    token: str
    client: re.Pattern
    scope: str
    revoke: str = ""
    issuer: str = ""
    has_secret: bool = False
    asks: dict = field(default_factory=dict)


MICROSOFT = "https://login.microsoftonline.com/common/oauth2/v2.0"
DOORS = {
    GOOGLE: Door(address="https://www.googleapis.com/calendar/v3", authorize="https://accounts.google.com/o/oauth2/v2/auth", token="https://oauth2.googleapis.com/token",
                 revoke="https://oauth2.googleapis.com/revoke", issuer="https://accounts.google.com", client=re.compile(r"^[A-Za-z0-9._-]{8,200}\.apps\.googleusercontent\.com$"), has_secret=True,
                 scope="https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.calendarlist.readonly", asks={"access_type": "offline", "prompt": "consent"}),
    OUTLOOK: Door(address="https://graph.microsoft.com/v1.0", authorize=f"{MICROSOFT}/authorize", token=f"{MICROSOFT}/token",
                  client=re.compile(r"^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$"), scope="offline_access User.Read Calendars.ReadWrite", asks={"prompt": "select_account"}),
}


def quoted(text):
    return quote(str(text), safe="")


def link(account):
    """An account as the sign in of his connections knows it."""
    return {"id": secret.named(account["id"]), "address": account["address"]}


def way(kind, page, host):
    """(where he ends after signing in, whether he has to bring that address himself). Microsoft takes no 127.0.0.1."""
    back, paste = signin.back_to(page, host, LANDING)
    return (back.replace("//127.0.0.1", "//localhost", 1) if kind == OUTLOOK else back), paste


def app(kind, account_id=""):
    """(the app he made before, its secret, where it sends him), of this account or else of another of its kind that several may share."""
    accounts = [each for each in store.accounts() if each["kind"] == kind and (each["id"] == account_id if account_id else kind == OUTLOOK)]
    for account in accounts:
        held, about = keyring.both(secret.named(account["id"]), account["address"])
        if about.get("client"):
            return about["client"], held.get("client_secret") or "", about.get("back") or ""
    return "", "", ""


def console(kind, paste):
    """The page where he makes his app."""
    if kind == GOOGLE:
        return "https://console.cloud.google.com/auth/overview/personal?" + urlencode({"apis": "ws,wsmcp,tasksmcp", "clientType": "desktop" if paste else "web", "isAgent": "true"})
    return "https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/CreateApplicationBlade/quickStartType~/null/isMSAApp~/false"


def doors(page, host):
    """What the walk through a sign in needs to know, for each kind."""
    out = {}
    for kind in DOORS:
        back, paste = way(kind, page, host)
        out[kind] = {"open": console(kind, paste), "back": back, "paste": paste, "known": bool(app(kind)[0])}
    return out


def begin(kind, page, host, client="", client_secret="", account_id=""):
    """The page he is to open. Without an app the one he made before is used. Nothing is kept before he is back."""
    door = DOORS[kind]
    back, paste = way(kind, page, host)
    client, client_secret = client.strip(), client_secret.strip()
    if not client:
        client, client_secret, known = app(kind, account_id)
        if known and known != back:
            back, paste = known, known.startswith("http://")
    if not door.client.match(client):
        raise Problem(f"client_{kind}")
    if door.has_secret and not (16 <= len(client_secret) <= 200 and client_secret.isascii() and client_secret.isprintable() and " " not in client_secret):
        raise Problem("client_secret")
    about = {"issuer": door.issuer, "names_issuer": False, "resource": "", "scope": door.scope, "authorization_endpoint": door.authorize, "token_endpoint": door.token,
             "revocation_endpoint": door.revoke, "client": client, "client_secret": client_secret if door.has_secret else "", "how": "client_secret_post" if door.has_secret else "none"}
    return signin.opened({"kind": kind, "account": account_id, "address": door.address}, about, back, paste, landing=LANDING, also=door.asks)


def finish(said):
    """(what was asked for, the tokens, what is known about them)."""
    try:
        draft, tokens, about = signin.finish(said, net.transport, landing=LANDING)
    except Problem as problem:
        raise Problem("client" if problem.code == "signed_out" else problem.code) from None
    if not tokens["refresh"]:
        raise Problem("strange")
    return draft, tokens, about


def give_back(kind, tokens, about):
    signin.give_back(DOORS[kind].address, tokens, about, net.transport)


def take(account, tokens, about):
    """Puts new tokens in the place of an account's old ones. One renewal at a time: one under way would hand the old ones back, and
    at Google that ends the new ones too."""
    with signin.turn_of(secret.named(account["id"])):
        secret.put(account, tokens, about)


def shares(kind, client, mail):
    """Whether an account that is kept may stand on the same grant as a sign in with this app, which ends for both when its tokens are
    handed back. An address that is not known may be anybody's."""
    return any(each["kind"] == kind and (not mail or each["user"].lower() == mail.lower()) and keyring.about(secret.named(each["id"]), each["address"]).get("client") == client
               for each in store.accounts())


def every(found, name):
    """The rows of one page. A page without them is no answer, not an empty calendar."""
    if not isinstance(found.get(name), list):
        raise Problem("strange")
    return [each for each in found[name] if isinstance(each, dict)]


def let_go(account):
    signin.let_go(link(account), net.transport)


def keep(account):
    """Renews the tokens of an account before they end. Raises Problem."""
    signin.access(link(account), Deadline(CALL_S), net.transport, ahead=True)


def told(account):
    """Notes that he is told this sign in is over. Whether it is, and he was not told before. A token refused once is not the end of it."""
    about = keyring.about(secret.named(account["id"]), account["address"])
    return bool(about.get("out")) and not about.get("told") and keyring.note(secret.named(account["id"]), about.get("grant"), told=True)


def rows(found, shaped, whole):
    """(the events of a service as the hub has them, whether all of them are there). One that cannot be read takes no other with it."""
    out, room = [], Room()
    for raw in found:
        try:
            event = shaped(raw)
        except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
            whole = False
            continue
        if event is None:
            continue
        if not room.fits(event):
            return out, False
        out.append(event)
    return out, whole


def ask(account, method, address, *, why=None, headers=None, **given):
    """The JSON object of one call. A token the service refuses is renewed once. Raises Problem."""
    token = account.get("token") or signin.access(link(account), Deadline(CALL_S), net.transport)
    for again in (True, False):
        try:
            body = net.call(method, address, home=account["address"], why=why, headers={**(headers or {}), "Authorization": f"Bearer {token}", "Accept": "application/json"}, **given)[2]
            break
        except Problem as problem:
            if problem.code != "key":
                raise
            if not again or account.get("token"):
                raise Problem("signed_out") from None
            token = signin.access(link(account), Deadline(CALL_S), net.transport, refused=token)
    found = net.said(body)
    if not found and (body or method == "GET"):
        raise Problem("strange")
    return found

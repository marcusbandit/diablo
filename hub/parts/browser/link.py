"""The hub's side of the browser: where it runs, and one request to it at a time (box/service.py answers)."""

import hashlib

import httpx

from ... import fleet, settings
from ..connections import keyring
from .words import said

KEYS = "browser"
HEADER, VAULT = "X-Browser-Key", "X-Browser-Vault"
SHUT = ("/health", "/done", "/logins", "/forget", "/close", "/stop")
CONNECT_S, ANSWER_S = 6, 75
UNSURE = ("crashed", "slow", "stopped")


class Problem(Exception):
    """Why the browser did not do it, by the names of words.py."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code, self.detail, self.done = code, detail, 0

    def __str__(self):
        return said(self.code, box(), self.detail)


def box():
    """The machine it runs on, by its name in DIABLO_FLEET: the one he picked, else the standby hub's. Empty for the hub's own."""
    return str(settings.get("browser.box") or "").strip() or fleet.by_role("standby")


def here(name):
    return not name or name.lower() in {each.lower() for each in fleet.LOCAL}


def address():
    return str(settings.get("browser.address") or "").strip().rstrip("/")


def paired():
    """Whether it was set up. The key counts only for the address it came with."""
    return bool(address() and keyring.get(KEYS, address()))


def vault_key(key):
    """The key to what he saved, for the machine whose browser has this `key`. It is kept here and nowhere else. The browser's own key stands
    in the same folder as what he saved, so the two belong together whatever the machine is called and wherever it is. Raises Problem."""
    name = f"browser vault {hashlib.sha256(key.encode()).hexdigest()[:16]}"
    try:
        return keyring.made(name, name)
    except (OSError, ValueError):
        raise Problem("keys") from None


def ready():
    return paired() and settings.is_on(settings.get("browser.use"))


def listed(name):
    """A setting that names sites, as hosts: example.com, shop.example.org."""
    words = str(settings.get(name) or "").replace(",", " ").split()
    return [host for each in words if (host := each.lower().partition("://")[2 if "://" in each else 0].partition("/")[0].removeprefix("www.").strip("."))]


def sites():
    return {"only": listed("browser.only"), "never": listed("browser.never")}


def minutes():
    try:
        return max(float(settings.get("browser.minutes") or 10), 1)
    except (TypeError, ValueError):
        return 10


def ask(path, body=None, wait=ANSWER_S, transport=None, at=None, header=HEADER):
    """One answer of the browser: what it says, or a picture as bytes. `at` is the address and the key of one that is not in use yet, or of the service
    beside it that sits in meetings, which has a `header` of its own. Those of the browser that are not SHUT also carry the key to what he saved, which
    every page is searched for. Raises Problem."""
    where = address()
    where, key = at or (where, keyring.get(KEYS, where) if where else "")
    if not key:
        raise Problem("off")
    headers = {header: key, **({} if path in SHUT or header != HEADER else {VAULT: vault_key(key)})}
    try:
        with httpx.Client(timeout=httpx.Timeout(wait, connect=CONNECT_S), transport=transport, trust_env=False) as client:
            answer = client.get(f"{where}{path}", headers=headers) if body is None else client.post(f"{where}{path}", headers=headers, json=body)
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise Problem("box_away") from None
    except httpx.TimeoutException:
        raise Problem("slow") from None
    except httpx.HTTPError:
        raise Problem("stopped") from None
    if answer.headers.get("content-type", "").startswith("image/"):
        return answer.content
    try:
        found = answer.json()
    except ValueError:
        found = None
    if not isinstance(found, dict):
        raise Problem("stopped")
    if answer.status_code != 200:
        raise Problem(str(found.get("problem") or "stopped"), str(found.get("detail") or ""))
    return found

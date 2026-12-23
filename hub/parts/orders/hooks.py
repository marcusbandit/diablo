"""Web addresses of the hub that a program can call, so an order starts on it (the trigger web.hook). An address holds a
random secret, and that is all it takes to call it. With a signature key a call also has to be signed, and one that is not
starts nothing. What a call says is data.

The secret and the signature key stand with the keys of his connections, in a file no setting, backup or standby has; the
table keeps only a print of the secret, to find the address by. A signature covers the body and nothing else, so a signed
body that came before starts the order as one nobody vouches for, at whichever address with that key it comes in."""

import hashlib
import hmac
import json
import secrets
import time
from collections import deque
from urllib.parse import parse_qsl

from ... import components, db, devices, happened, parts
from ..reminders import schedules
from ..reminders.schedules import Problem
from . import finding, store, taking
from .words import HOOK

KIND = "web.hook"
PATH = "/h/"
NAME_CHARS = 40
MOST = 30
KEY_CHARS = (8, 200)
BODY_BYTES = 64 * 1024
MINUTE_S, A_MINUTE = 60, 30
STRANGERS = 20
READS_AT_ONCE, READS_IN_ALL = 30, 90
AGAIN_S = 10
CALLS_KEPT = 50
CALLS_SHOWN = 10
TAKEN, UNUSED, UNSIGNED, BUSY, LARGE, AGAIN = "taken", "unused", "signature", "busy", "large", "again"
GONE, FAILED = "gone", "failed"
PLACE = "order-hook"
SIGNATURES = ("x-hub-signature-256", "x-gitea-signature", "x-forgejo-signature", "x-grafana-alerting-signature", "x-signature-256", "x-signature")
NUMBERS = ("x-github-delivery", "x-gitea-delivery", "x-forgejo-delivery", "webhook-id", "idempotency-key", "x-request-id")
_called = {}


def print_of(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def keyring():
    found = parts.other("connections", "keyring")
    if found is None:
        raise Problem(409, "this hub keeps no keys")
    return found


def kept(number):
    """The secret and the signature key of an address, {} when it is gone."""
    return keyring().get(f"{PLACE}-{number}", PLACE) or {}


def keep(number, **keys):
    keyring().put(f"{PLACE}-{number}", PLACE, {**kept(number), **keys})


def every():
    with db.read() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM order_hooks ORDER BY name COLLATE NOCASE")]


def the(number):
    found = next((hook for hook in every() if hook["id"] == number), None)
    if found is None:
        raise Problem(404, "no such address")
    return found


def of(secret):
    """The address a call came in at, or None."""
    with db.read() as conn:
        row = conn.execute("SELECT * FROM order_hooks WHERE mark = ?", (print_of(secret),)).fetchone()
    return dict(row) if row else None


def known(wanted, before=None):
    """Raises Problem for an order that waits on an address there is not."""
    names = {hook["name"].casefold(): hook["name"] for hook in every()}
    missing = [each.strip() for each in str(wanted or "").split(",") if each.strip() and each.strip().casefold() not in names]
    if missing and wanted != before:
        raise Problem(400, f"there is no web address called {missing[0]}; he makes them on the Schedules page. There is: {', '.join(names.values()) or 'none yet'}")


def vouched(names):
    """Whether each of these addresses, by commas, only takes calls that are signed."""
    keys = {hook["name"].casefold(): kept(hook["id"]).get("key") for hook in every()}
    return all(keys.get(each.strip().casefold()) for each in str(names or "").split(",") if each.strip())


def base():
    return devices.https_url() or devices.public_url()


def public(hook):
    with db.read() as conn:
        calls = [dict(row) for row in conn.execute("SELECT at, state, title FROM order_calls WHERE hook = ? ORDER BY id DESC LIMIT ?", (hook["id"], CALLS_SHOWN))]
    return {"id": hook["id"], "name": hook["name"], "created": hook["created"], "signed": bool(kept(hook["id"]).get("key")),
            "calls": [{**call, "why": HOOK["why"].get(call["state"], "")} for call in calls]}


def listing():
    return {"hooks": [public(hook) for hook in every()], "writable": components.main_hub()}


def create(name):
    here()
    name = " ".join(schedules._plain(str(name or "")).replace(",", " ").replace("@", " ").split())
    if not name or len(name) > NAME_CHARS:
        raise Problem(400, f"a name has 1 to {NAME_CHARS} characters")
    had = every()
    if any(hook["name"].casefold() == name.casefold() for hook in had):
        raise Problem(409, "there is an address with that name")
    if len(had) >= MOST:
        raise Problem(409, f"there are {MOST} addresses already")
    keyring()
    secret = secrets.token_urlsafe(32)
    with db.write() as conn:
        number = conn.execute("INSERT INTO order_hooks (name, mark, created) VALUES (?, ?, ?)", (name, print_of(secret), time.time())).lastrowid
    keep(number, secret=secret, key="")
    schedules.changed()
    return public(the(number))


def address(number):
    """The whole address, for him to copy."""
    the(number)
    secret = kept(number).get("secret")
    if not secret:
        raise Problem(409, "its secret is not on this hub; make a new address")
    return f"{base()}{PATH}{secret}"


def sign(number, key):
    """Takes the key its calls are signed with, or "" to take any call."""
    here()
    hook, key = the(number), str(key or "").strip()
    if key and not KEY_CHARS[0] <= len(key) <= KEY_CHARS[1]:
        raise Problem(400, f"a signature key has {KEY_CHARS[0]} to {KEY_CHARS[1]} characters")
    keep(number, key=key)
    schedules.changed()
    return public(hook)


def delete(number):
    here()
    hook = the(number)
    with db.write() as conn:
        conn.execute("DELETE FROM order_calls WHERE hook = ?", (number,))
        conn.execute("DELETE FROM order_hooks WHERE id = ?", (number,))
    keyring().drop(f"{PLACE}-{number}")
    schedules.changed()
    return {"id": hook["id"], "name": hook["name"]}


def here():
    if not components.main_hub():
        raise Problem(503, "the main hub is away")


def room(who, most, now=None):
    """Whether one more call from here fits in this minute."""
    now = time.monotonic() if now is None else now
    if full(who, most, now):
        return False
    _called.setdefault(who, deque(maxlen=most)).append(now)
    return True


def full(who, most, now=None):
    """Whether as many calls as fit in this minute came from here."""
    now = time.monotonic() if now is None else now
    for other in [other for other, times in _called.items() if not times or now - times[-1] > MINUTE_S]:
        del _called[other]
    times = _called.get(who, ())
    return len(times) == most and now - times[0] < MINUTE_S


def print_signed(key, raw):
    """What stays known of a signed body. A random value of the keyring is in it, so a backup gives nobody a way to try keys."""
    place = f"{PLACE}-prints"
    grain = (keyring().get(place, PLACE) or {}).get("grain")
    if not grain:
        grain = secrets.token_urlsafe(32)
        keyring().put(place, PLACE, {"grain": grain})
    return hmac.new(grain.encode(), f"{key} {hashlib.sha256(raw).hexdigest()}".encode(), hashlib.sha256).hexdigest()


def signed(key, raw, headers):
    """Whether a call is signed with his key: an HMAC-SHA256 of the body, as GitHub, Gitea and Grafana send it. None when the
    address asks for no signature."""
    if not key:
        return None
    wanted = hmac.new(str(key).encode(), raw, hashlib.sha256).hexdigest()
    given = next((headers[name] for name in SIGNATURES if headers.get(name)), "")
    return hmac.compare_digest(given.strip().removeprefix("sha256=").lower().encode(), wanted.encode())


def note(hook, state, title="", mark=""):
    """Puts a call in the list of recent ones. Those turned away again and again stand there once a minute."""
    now = time.time()
    with db.write() as conn:
        if state in (UNSIGNED, BUSY, LARGE) and conn.execute(
                "SELECT 1 FROM order_calls WHERE hook = ? AND state = ? AND at > ?", (hook["id"], state, now - MINUTE_S)).fetchone():
            return
        conn.execute("INSERT INTO order_calls (hook, at, state, title, mark) VALUES (?, ?, ?, ?, ?)", (hook["id"], now, state, title, mark))
        conn.execute("DELETE FROM order_calls WHERE hook = ? AND id NOT IN (SELECT id FROM order_calls WHERE hook = ? ORDER BY id DESC LIMIT ?)", (hook["id"], hook["id"], CALLS_KEPT))
    schedules.changed()


def came_before(hook, mark, number):
    """Whether this very call came already: one with the same number, or the same body a moment ago, as a sender does that
    heard no answer."""
    since = 0 if number else time.time() - AGAIN_S
    with db.read() as conn:
        return conn.execute("SELECT 1 FROM order_calls WHERE hook = ? AND mark = ? AND state IN (?, ?) AND at >= ?", (hook["id"], mark, TAKEN, UNUSED, since)).fetchone() is not None


def said(raw, kind=""):
    """What a body holds: an object, a list, or its text."""
    words = raw.decode("utf-8", "replace").strip()
    if "form-urlencoded" in kind:
        return dict(parse_qsl(words)) or words
    try:
        return json.loads(words)
    except (ValueError, RecursionError):
        return words


def event_of(hook, held, proven, key):
    title = happened.plain(finding.title(held if isinstance(held, (dict, str)) else ""))
    text = finding.text(held) if isinstance(held, (dict, str)) else json.dumps(held, ensure_ascii=False)
    return happened.Event(KIND, key=f"{hook['id']}:{key}", title=f"{hook['name']}: {title}" if title else hook["name"], text=text,
                          fields={"hook": hook["name"]}, proven=proven, at=time.time(), once=True)


def waits(hook):
    """Whether an order starts on this address."""
    return any(taking.meets(hook["name"], order["filters"]["hook"], True) if order["filters"].get("hook") else True for order in store.waiting_on(KIND))


async def take(hook, raw, headers):
    """One call, once its body is in. What became of it. At an address that asks for a signature only a good one counts towards
    its pace, and a signed body that came before has a pace of its own."""
    keys = kept(hook["id"])
    if not keys.get("secret"):
        return GONE
    good = signed(keys.get("key"), raw, headers)
    if good is False:
        note(hook, UNSIGNED)
        return UNSIGNED
    number = next((headers[name] for name in NUMBERS if headers.get(name)), "")
    mark = hashlib.sha256((number.encode() + b"\n" if number else b"") + (raw if good or not number else b"")).hexdigest()
    if came_before(hook, mark, number):
        return AGAIN
    body = print_signed(keys["key"], raw) if good else ""
    first = bool(good) and store.see(store.SIGNED, body)
    if not room(f"again {hook['id']}" if good and not first else hook["id"], A_MINUTE):
        if first:
            store.forget(store.SIGNED, body)
        note(hook, BUSY)
        return BUSY
    key = mark if number else body if first else secrets.token_hex(8)
    try:
        event = event_of(hook, said(raw, headers.get("content-type") or ""), first, key)
    except RecursionError:
        event = event_of(hook, raw.decode("utf-8", "replace"), first, key)
    state = TAKEN if waits(hook) else UNUSED
    if not await happened.tell(event):
        if first:
            store.forget(store.SIGNED, body)
        return FAILED
    note(hook, state, event.title, mark)
    return state


async def test(number):
    """A call of his own to it, signed when it has to be, with a line that says it is a test."""
    here()
    hook = the(number)
    raw = json.dumps({"title": HOOK["test"], "sent": int(time.time())}).encode()
    key = kept(number).get("key")
    headers = {"content-type": "application/json", "x-request-id": secrets.token_hex(12)}
    if key:
        headers["x-signature-256"] = hmac.new(str(key).encode(), raw, hashlib.sha256).hexdigest()
    return await take(hook, raw, headers)

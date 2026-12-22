"""Putting an artifact online, changing it there and taking it down.

plan() says exactly what would go out: the file, its address and what was found in it. The card, the page of the web app
and the run all start from it, and its mark names all of it. A yes is for one mark.
"""

import hashlib
import json
import re
import threading
import time
import unicodedata

from ... import components, duty, events, settings
from ..artifacts import artifacts
from ..connections import keyring
from . import known, pages, scan, store
from .hosts import Place, Problem, Unsure

KEYS = "publish"
SLUG_CHARS = 40
_lock = threading.RLock()


def changed():
    events.publish({"kind": "publish"})


def _where(host_id, account):
    return f"{host_id}:{account}"


def connected():
    """(the host, his place there, the token). Raises Problem when none is connected."""
    host = known.of(str(settings.get("publish.host") or ""))
    place = Place(account=str(settings.get("publish.account") or ""), home=str(settings.get("publish.home") or ""))
    token = keyring.get(KEYS, _where(host.id, place.account))
    if not (place.account and place.home and token):
        raise Problem("off")
    return host, place, token


def ready():
    try:
        return bool(connected())
    except Problem:
        return False


def _here():
    if duty.is_standby():
        raise Problem("standby")


def connect(host_id, token):
    """Keeps a token once the host says it can do this and whose it is."""
    _here()
    host = known.of(host_id)
    token = "".join(str(token or "").split())
    if not re.fullmatch(r"[\x21-\x7e]{16,400}", token):
        raise Problem("token")
    place = host.connect(token)
    with _lock:
        keyring.put(KEYS, _where(host.id, place.account), token)
        for name, value in (("host", host.id), ("account", place.account), ("home", place.home)):
            settings.set_setting(f"publish.{name}", value)
    components.forget()
    events.publish({"kind": "sections"})
    changed()


def disconnect(leave=False):
    """Forgets the token. Pages that are online stay there, so he has to say that he means it."""
    with _lock:
        if store.pages() and not leave:
            raise Problem("leave")
        keyring.drop(KEYS)
        for name in ("host", "account", "home"):
            settings.set_setting(f"publish.{name}", "")
    components.forget()
    events.publish({"kind": "sections"})
    changed()


def named(artifact, title):
    """The first part of its address: words of the title, and a tail that nobody can guess from them."""
    text = title.lower().translate(str.maketrans({"æ": "ae", "ø": "oe", "å": "aa", "ß": "ss"}))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", text)[:SLUG_CHARS].strip("-") or "page"
    return f"{slug}-{hashlib.sha256(f'publish:{artifact}'.encode()).hexdigest()[:10]}"


def _artifact(artifact, version=None):
    try:
        return artifacts.get(artifact, version)
    except artifacts.ArtifactProblem as problem:
        raise Problem("no_artifact") from problem


def _same(row, host, place):
    if (row["host"], row["account"]) != (host.id, place.account):
        raise Problem("moved")


def plan(artifact, version=None):
    """What would go online. Raises Problem when it may not."""
    _here()
    host, place, _ = connected()
    found = _artifact(artifact, version)
    if found["deleted"]:
        raise Problem("deleted")
    if found["kind"] not in pages.KINDS:
        raise Problem("kind")
    row = store.page(found["id"])
    if row:
        _same(row, host, place)
    page = pages.shown(found["kind"], found["title"], found["content"])
    if not page:
        raise Problem("chart")
    words = pages.words(page)
    stopped = scan.stops(page, words)
    if stopped:
        raise Problem(stopped)
    whole = pages.whole(found["kind"], found["title"], page)
    personal, read = scan.personal(page, words)
    name = row["name"] if row else named(found["id"], found["title"])
    heads = pages.headers(found["kind"])
    mark = hashlib.sha256(json.dumps([host.id, place.account, name, found["id"], found["shown"], whole, heads, row["version"] if row else 0], sort_keys=True).encode()).hexdigest()
    return {"artifact": found["id"], "title": found["title"], "kind": found["kind"], "version": found["shown"], "online": row["version"] if row else 0,
            "host": host.name, "name": name, "address": host.address(place, name), "personal": personal, "read": read,
            "missing": scan.missing(found["kind"], page), "links": scan.links(page) if found["kind"] in ("html", "markdown") else [], "words": words, "page": page, "whole": whole, "headers": heads, "mark": mark}


def put(artifact, version=None, mark=None):
    """Puts it online as plan() says, and returns its row. With a mark, only what he saw under that mark goes out. Raises
    Problem when nothing changed, Unsure when nobody knows."""
    plan(artifact, version)  # reading a page through takes a while, and taking another one down does not wait for it
    with _lock:
        wanted = plan(artifact, version)
        if mark is not None and mark != wanted["mark"]:
            raise Problem("changed")
        host, place, token = connected()
        before, now = store.page(wanted["artifact"]), time.time()
        row = {"artifact": wanted["artifact"], "host": host.id, "account": place.account, "name": wanted["name"], "address": wanted["address"], "state": store.UNSURE,
               "version": wanted["version"], "first": before["first"] if before else now, "changed": now}
        # Written before the call, so a restart in the middle leaves it on the list, where he can take it down.
        store.keep(row)
        try:
            host.put(place, token, wanted["name"], wanted["whole"].encode(), wanted["headers"], new=before is None)
        except Problem:
            if before:
                store.keep(before)
            else:
                store.drop(wanted["artifact"])
            raise
        except Exception as error:
            changed()
            raise error if isinstance(error, Unsure) else Unsure(type(error).__name__) from error
        store.keep(row | {"state": store.ONLINE})
    changed()
    return store.page(wanted["artifact"])


def down(artifact):
    """Takes it down and returns the row it had. Raises Unsure when nobody knows, and then it stays on the list."""
    _here()
    with _lock:
        row = store.page(str(artifact or ""))
        if row is None:
            raise Problem("not_online")
        host, place, token = connected()
        _same(row, host, place)
        try:
            host.remove(place, token, row["name"])
        except Problem:
            raise
        except Exception as error:
            store.keep(row | {"state": store.UNSURE, "changed": time.time()})
            changed()
            raise error if isinstance(error, Unsure) else Unsure(type(error).__name__) from error
        store.drop(row["artifact"])
    changed()
    return row


def listing():
    """Everything that is or may be online, with what it is called here."""
    out = []
    for row in store.pages():
        try:
            found = artifacts.get(row["artifact"])
        except artifacts.ArtifactProblem:
            found = {"title": row["name"], "kind": "", "version": row["version"], "deleted": True}
        out.append({"artifact": row["artifact"], "title": found["title"], "kind": found["kind"], "version": row["version"], "newest": found["version"], "deleted": bool(found["deleted"]),
                    "address": row["address"], "state": row["state"], "first": row["first"], "changed": row["changed"]})
    return out


def host_name():
    try:
        return known.of(str(settings.get("publish.host") or "")).name
    except Problem:
        return next(iter(known.every().values())).name

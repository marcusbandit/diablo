"""A watch asks to pair and the owner approves it with one tap.

The watch has no token and no keyboard. It calls POST /v1/pair/ask and shows a four digit match
number; the hub puts a question to the owner in the apps naming the watch and that number. His tap runs
decide() through hub/deliver.py: a yes mints an ordinary pairing code and keeps its link with the
request, which the watch reads with GET /v1/pair/ask/{id} and redeems with POST /v1/pair.

Requests live in memory only, keyed by the sha256 of their secret id, which is also what the question's
action names, so neither the database nor a question block holds the secret. A restart loses them.
"""

import hashlib
import secrets
import threading
import time

from . import devices, questions

WAITING_MAX = 3
PER_HOUR = 10
HOUR_S = 3600
NAME_CHARS = 60
HEADER = "Pair a watch"
YES = "Yes, pair the watch"
NO = "No, don't pair the watch"
KIND = "pair_ask"
DECISIONS = ["pair", "deny"]

_lock = threading.Lock()
_requests = {}
_asked = []


class Busy(Exception):
    """Too many requests: the line to send back with the 429."""


def _hash(value):
    return hashlib.sha256(str(value or "").encode()).hexdigest()


def clean_name(name):
    return " ".join(str(name or "").split())[:NAME_CHARS] or "watch"


def conv(key):
    return f"pair-ask-{key[:12]}"


def question_text(name, match):
    return f"Pair the {name} showing {match}?"


def _prune(now):
    _asked[:] = [t for t in _asked if t > now - HOUR_S]
    for key in [k for k, r in _requests.items() if now - r["expires_at"] > HOUR_S]:
        del _requests[key]


def _waiting(request, now):
    return request["state"] == "waiting" and now < request["expires_at"]


def ask(name="", now=None):
    """A new request and the question that asks the owner. Returns (request for the watch, question).
    Raises Busy past WAITING_MAX waiting at once or PER_HOUR in the last hour."""
    now = time.time() if now is None else now
    name = clean_name(name)
    with _lock:
        _prune(now)
        if sum(1 for r in _requests.values() if _waiting(r, now)) >= WAITING_MAX:
            raise Busy("three watches are already waiting to pair; answer those first")
        if len(_asked) >= PER_HOUR:
            raise Busy("too many pairing requests this hour; try again later")
        secret = secrets.token_urlsafe(24)
        key = _hash(secret)
        request = {"key": key, "name": name, "match": f"{secrets.randbelow(10000):04d}", "created": now,
                   "expires_at": now + devices.CODE_TTL_S, "state": "waiting", "minted": None, "question": None}
        _requests[key] = request
        _asked.append(now)
    try:
        asked = questions.ask(conv(key), {
            "header": HEADER, "question": question_text(name, request["match"]),
            "options": [{"label": YES}, {"label": NO}], "recommended": 1, "allow_text": False,
        }, now=now, ttl_s=devices.CODE_TTL_S, action={"kind": KIND, "ask": key, "decisions": list(DECISIONS)})
    except Exception:
        with _lock:
            _requests.pop(key, None)
        raise
    with _lock:
        request["question"] = asked["id"]
    return {"id": secret, "match": request["match"], "expires_at": request["expires_at"], "ttl": devices.CODE_TTL_S}, asked


def decide(key, decision, now=None):
    """The owner's tap on the question: pair or deny. The line to show him. Raises LookupError with that
    line when the request is gone or ran out."""
    now = time.time() if now is None else now
    with _lock:
        request = _requests.get(str(key or ""))
        if request is None:
            raise LookupError("That request was lost when the hub restarted. Retry on the watch.")
        if request["state"] != "waiting":
            raise LookupError("That request was already answered.")
        if now >= request["expires_at"]:
            request["state"] = "expired"
            raise LookupError("That request timed out. Retry on the watch.")
        if decision != "pair":
            request["state"] = "denied"
            return "Left the watch unpaired."
        request["state"] = "minting"
    try:
        minted = devices.mint(his=not questions.by_machine.get())
    except Exception:
        with _lock:
            request["state"] = "waiting"
        raise
    with _lock:
        request["minted"] = minted
        request["state"] = "approved"
    return "Paired. The watch is connecting."


def status(secret, now=None):
    """What the watch sees: {"state"}, plus "link" while an approved code is still good."""
    now = time.time() if now is None else now
    with _lock:
        request = _requests.get(_hash(secret)) if secret else None
        if request is None:
            return {"state": "unknown"}
        state, minted = request["state"], request["minted"]
        if state == "minting":
            state = "waiting"
        if state == "waiting" and now >= request["expires_at"]:
            request["state"] = state = "expired"
    if state != "approved":
        return {"state": state}
    if minted is None:
        return {"state": "waiting"}
    code = devices.status(minted["code"])
    if code["state"] == "expired":
        return {"state": "expired"}
    if code["state"] == "waiting":
        return {"state": "approved", "link": minted["link"]}
    return {"state": "approved"}


def reset():
    with _lock:
        _requests.clear()
        _asked.clear()

"""What is kept on the browser's box under a key that is not on it. The hub sends the key along with a request, and it counts for that request alone.

A sealed file names the key it was made with by a sum, so that a key that is not the one can be told from a file that is damaged.
"""

import base64
import contextlib
import contextvars
import hashlib
import json
import os
import re

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_with = contextvars.ContextVar("the key of this request", default=())


class NoKey(Exception):
    """There is no key, or it is not the one the file was made with."""


class Damaged(Exception):
    """It is the right key, and the file is not what was written."""


@contextlib.contextmanager
def opened(key):
    """The hub's key, for as long as this lasts. A task started meanwhile that goes on longer is left without it."""
    held = [bytes.fromhex(key)] if re.fullmatch(r"[0-9a-f]{64}", key or "") else []
    before = _with.set(held)
    try:
        yield
    finally:
        held.clear()
        _with.reset(before)


def key():
    held = _with.get()
    if not held:
        raise NoKey
    return held[0]


def sum_of(secret):
    return hashlib.sha256(b"diablo-browser-vault" + secret).hexdigest()[:16]


def is_sealed(found):
    return isinstance(found, dict) and "sealed" in found


def seal(value):
    """A value as it may stand on the disk. Raises NoKey."""
    secret, nonce = key(), os.urandom(12)
    name = sum_of(secret)
    return {"sealed": base64.b64encode(nonce + AESGCM(secret).encrypt(nonce, json.dumps(value).encode(), name.encode())).decode(), "key": name}


def unseal(found):
    """The value in what `seal` made. Raises NoKey or Damaged."""
    secret = key()
    name = sum_of(secret)
    if found.get("key") != name:
        raise NoKey
    try:
        held = base64.b64decode(found["sealed"], validate=True)
        return json.loads(AESGCM(secret).decrypt(held[:12], held[12:], name.encode()))
    except (InvalidTag, ValueError, TypeError):
        raise Damaged from None

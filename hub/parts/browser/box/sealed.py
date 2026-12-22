"""What is kept on the browser's box under a key that is not on it. The hub sends the key along with a request, and it counts for that request alone.

A sealed file is a list: that it is one, a sum of the key it was made with, so that a key that is not the one can be told from a file that is
damaged, and the rest. A list, because the version before this took any object for a plain file: it refuses a list, lets no page through and
does not write over it.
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

MARK = "sealed-1"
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
    return isinstance(found, list) and len(found) == 3 and found[0] == MARK


def seal(value):
    """A value as it may stand on the disk. Raises NoKey."""
    secret, nonce = key(), os.urandom(12)
    name = sum_of(secret)
    return [MARK, name, base64.b64encode(nonce + AESGCM(secret).encrypt(nonce, json.dumps(value).encode(), name.encode())).decode()]


def unseal(found):
    """The value in what `seal` made. Raises NoKey or Damaged."""
    secret = key()
    name = sum_of(secret)
    if found[1] != name:
        raise NoKey
    try:
        held = base64.b64decode(found[2], validate=True)
        return json.loads(AESGCM(secret).decrypt(held[:12], held[12:], name.encode()))
    except (InvalidTag, ValueError, TypeError):
        raise Damaged from None

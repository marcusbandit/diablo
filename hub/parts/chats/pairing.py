"""The code that says which account in a chat app is his. The app he is signed in to shows it, he sends it to the bot, and the
account it came from is his from then on. It is good for ten minutes and one use, and a few wrong ones end it."""

import re
import secrets
import threading
import time
from dataclasses import dataclass

LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CHARS = 8
GOOD_S = 600
TRIES = 5
_lock = threading.Lock()
_codes = {}


@dataclass
class Code:
    code: str
    until: float
    tries: int = TRIES


def mint(app, now=None):
    now = time.time() if now is None else now
    with _lock:
        _codes[app] = Code("".join(secrets.choice(LETTERS) for _ in range(CHARS)), now + GOOD_S)
        return _codes[app]


def until(app, now=None):
    """When the code of the app ends, or 0 while there is none."""
    with _lock:
        held = _codes.get(app)
    return held.until if held and held.until > (time.time() if now is None else now) else 0


def waits(app):
    return until(app) > 0


def drop(app):
    with _lock:
        _codes.pop(app, None)


def claim(app, text, now=None):
    """Whether this line is the code of the app. It is used up then. A line that is no code at all costs no try."""
    now = time.time() if now is None else now
    said = re.sub(r"[\s-]", "", str(text or "")).upper()
    if len(said) != CHARS or not said.isascii() or not said.isalnum():
        return False
    with _lock:
        held = _codes.get(app)
        if held is None:
            return False
        if now > held.until:
            del _codes[app]
            return False
        if secrets.compare_digest(said, held.code):
            del _codes[app]
            return True
        held.tries -= 1
        if held.tries <= 0:
            del _codes[app]
        return False

"""Words speech to text gets wrong, and what they should be.

hearing.words holds one rule per line, the way the gvoice vocabulary writes them:
`Right = wrong, other wrong`. Every wrong form is replaced by the right one wherever it stands as
whole words, in any case; a rule written in lower case keeps the capital of a sentence it opens.
A rule may be a phrase, so a name is fixed only where the words around it say who is meant:
`call Alex = call Alec`. The hub fixes every transcript it makes and the desk's spoken turns as
they arrive. The phone reads the same rules from GET /v1/hearing, biases its own recognizer
towards the right forms and fixes what it heard the same way.

The same lines can stand in ~/.config/diablo/hearing.txt on the hub's box
(hub/hearing.example.txt), for the places and names of the people who live there, which never go
in the repo. It is read again each time. A line there or in the setting may also be a name alone:
nothing is replaced, and Whisper is still told it may hear it.
"""

import logging
import os
import re
from pathlib import Path

from . import settings

log = logging.getLogger("diablo.hearing")

PATH = Path(os.environ.get("DIABLO_HEARING")
            or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "diablo" / "hearing.txt")
PROMPT_LEAD = "Names that may come up:"
PROMPT_CHARS = 600
ECHO_WORDS = 4


def _lines(raw):
    return [line.strip() for line in (raw or "").splitlines() if line.strip() and not line.strip().startswith("#")]


def parse(raw):
    rules = []
    for line in _lines(raw):
        if "=" not in line:
            continue
        right, _, wrongs = line.partition("=")
        right = right.strip()
        wrong = [w.strip() for w in wrongs.split(",") if w.strip() and w.strip().lower() != right.lower()]
        if right and wrong:
            rules.append({"right": right, "wrong": wrong})
    return rules


def _listed():
    try:
        return PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError) as error:
        log.warning("%s not read: %s", PATH, error)
        return ""


def _sources():
    return [settings.get("hearing.words"), _listed()]


def rules():
    return [rule for raw in _sources() for rule in parse(raw)]


def _names(raws):
    found = (line.partition("=")[0].strip() for raw in raws for line in _lines(raw))
    return list(dict.fromkeys(term for term in found if term))


def terms():
    """Every right form and every name listed alone, once each."""
    return _names(_sources())


def prompt():
    """What Whisper is told it may hear, or "": the names in the file alone. The setting holds phrases
    such as `merge it`, which Whisper could write over a noise as if he had said them. Kept short,
    since a backend refuses or cuts a long one, and without addresses, which Whisper copies into a
    quiet stretch."""
    chosen = []
    for term in _names([_listed()]):
        if "@" in term:
            continue
        if len(f"{PROMPT_LEAD} {', '.join([*chosen, term])}.") > PROMPT_CHARS:
            break
        chosen.append(term)
    return f"{PROMPT_LEAD} {', '.join(chosen)}." if chosen else ""


def echoes(text, told):
    """Whether a reading is only the prompt read back."""
    said, held = (re.findall(r"\w+", one.lower()) for one in (text, told))
    return len(said) >= ECHO_WORDS and any(held[at:at + len(said)] == said for at in range(len(held) - len(said) + 1))


def _cased(found, right):
    """The right form, opening with a capital where the heard words did and the rule is all lower case."""
    first = right.split()[0]
    if found[:1].isupper() and first.islower():
        return right[:1].upper() + right[1:]
    return right


def _swap(match, right):
    """The right form for one heard match, or the match itself where the right form already stands there,
    so a transcript fixed once is never fixed twice."""
    if match.string[match.start():match.start() + len(right)].lower() == right.lower():
        return match.group(0)
    return _cased(match.group(0), right)


def fix(text, table=None):
    if not text:
        return text
    for rule in rules() if table is None else table:
        for wrong in sorted(rule["wrong"], key=len, reverse=True):
            pattern = r"(?<!\w)" + r"\s+".join(re.escape(part) for part in wrong.split()) + r"(?!\w)"
            text = re.sub(pattern, lambda match, right=rule["right"]: _swap(match, right), text, flags=re.IGNORECASE)
    return text

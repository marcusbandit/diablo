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
in the repo. It is read again each time. A line there or in the setting may also be a name alone,
which replaces nothing. Whisper is told the file's names that open with a capital, and ElevenLabs
gets the names of both.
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
PROMPT_CHARS = 400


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
    """What Whisper is told it may hear, or "": the file's names that open with a capital. A phrase
    such as `merge it`, in the file or the setting, could be written over a noise as if he had said
    it, and an address is copied into a quiet stretch, so neither goes. Kept short: Whisper drops
    the start of a long prompt, and names with letters outside English take more of it."""
    names = [term for term in _names([_listed()]) if term[0].isupper() and "@" not in term]
    chosen = []
    for term in names:
        if len(f"{PROMPT_LEAD} {', '.join([*chosen, term])}.") > PROMPT_CHARS:
            log.warning("the Whisper prompt is full, %d names left out of it", len(names) - len(chosen))
            break
        chosen.append(term)
    return f"{PROMPT_LEAD} {', '.join(chosen)}." if chosen else ""


def echoes(text, told):
    """Whether a reading holds nothing the prompt does not, so it may be the prompt read back over
    a noise."""
    said, held = (set(re.findall(r"\w+", one.lower())) for one in (text, told))
    return bool(said) and said <= held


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

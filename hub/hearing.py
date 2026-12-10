"""Words speech to text gets wrong, and what they should be.

hearing.words holds one rule per line, the way the gvoice vocabulary writes them:
`Right = wrong, other wrong`. Every wrong form is replaced by the right one wherever it stands as
whole words, in any case; a rule written in lower case keeps the capital of a sentence it opens.
A rule may be a phrase, so a name is fixed only where the words around it say who is meant:
`call Alex = call Alec`. The hub fixes every transcript it makes and the desk's spoken turns as
they arrive. The phone reads the same rules from GET /v1/hearing, biases its own recognizer
towards the right forms and fixes what it heard the same way.
"""

import re

from . import settings


def parse(raw):
    rules = []
    for line in (raw or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        right, _, wrongs = line.partition("=")
        right = right.strip()
        wrong = [w.strip() for w in wrongs.split(",") if w.strip() and w.strip().lower() != right.lower()]
        if right and wrong:
            rules.append({"right": right, "wrong": wrong})
    return rules


def rules():
    return parse(settings.get("hearing.words"))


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

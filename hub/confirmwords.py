"""The words he says aloud to send a practice answer are never part of the answer.

Hands free, he says "confirming" at the end of a line because the phone is in his pocket. Every client strips it before
sending (app/src/confirm.ts holds the same list), and the hub strips it again here, so a client that does not still never
judges or stores it. Only a closing confirmation is taken off, and the rest stays exactly as he said it, mistakes included.
A word that is an answer in a quiz on its own (to confirm, to send, done, yes) is never taken off.
"""

import re

STRONG = "confirming|that's my answer|that is my answer"
WEAK = "confirm|confirmed|i confirm|submit|submit it|send|send it|final answer|done"
SOLO = "i confirm|submit it|send it|final answer"
LOOSE = "yes|yeah|yep|ok|okay"
SEP = r"[\s,.;:!?-]"
STOP = r"[,.;:!?]"

BARE = re.compile(rf"^{SEP}*(?:(?:{LOOSE}){SEP}+)?(?:{STRONG}|{SOLO}|(?:{LOOSE}){SEP}+(?:{WEAK})){SEP}*$", re.I)
STRONG_TAIL = re.compile(rf"^(.*\S){SEP}+(?:(?:{LOOSE}){SEP}+)?(?:{STRONG}){SEP}*$", re.I)
WEAK_TAIL = re.compile(rf"^(.*\S{STOP})\s*(?:(?:{LOOSE}){SEP}+)?(?:{WEAK}){SEP}*$", re.I)
LOOSE_TAIL = re.compile(rf"^(.*[.!?])\s*(?:{LOOSE}){SEP}*$", re.I)


def confirmed(text):
    """(words, said): his line with the closing confirmation taken off, and whether one was there. A line that is
    only a confirmation has no words left."""
    words = str(text or "").strip()
    if BARE.match(words):
        return "", True
    said = False
    for _ in range(3):
        cut = STRONG_TAIL.match(words) or WEAK_TAIL.match(words) or LOOSE_TAIL.match(words)
        if not cut:
            break
        words = cut.group(1).strip()
        said = True
    return (re.sub(r"[\s,;:-]+$", "", words) if said else words), said


def strip(text):
    """His line without a closing confirmation, or the line as it came when nothing but a confirmation was said."""
    words, said = confirmed(text)
    return words if said and words else str(text or "")

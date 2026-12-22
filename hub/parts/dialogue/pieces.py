"""Cuts an answer into what can be said at once while the rest is still being written, and takes out what is an act and no words: [hang up], [no notes], [wait] and [press 1]."""

import re

ACT = re.compile(r"\[\s*(hang up|no notes|wait|press ([0-9*#]{1,24}))\s*\]", re.I)
OPEN = re.compile(r"\[[^\]]*$")
SHORT = {"kl", "nr", "ca", "dr", "hr", "fr", "st", "mr", "mrs", "ms", "tlf", "f.eks", "bl.a", "evt", "inkl", "ekskl", "dvs", "osv", "maks", "min", "no", "vs", "e.g", "i.e"}
CLAUSE_CHARS = 10


def ends(text, at, last):
    """Whether the sentence ends with the sign at this place. `last` says that nothing more comes."""
    after = text[at + 1:]
    if not after:
        return last
    if not after[0].isspace() and after[0] not in "\"')”":
        return False
    if text[at] != ".":
        return True
    word = re.search(r"([\w.]+)$", text[:at])
    follows = after.lstrip()
    if word and (word[1].lower() in SHORT or word[1].isdigit() and (not follows or follows[0].islower() or follows[0].isdigit())):
        return last and not follows
    return bool(follows) or last


class Pieces:
    """feed() gives what is ready now, end() the rest: ("say", words) and ("do", "hang up"), ("do", "no notes") or ("do", "press 1"). The first one may be a clause, so
    that the voice starts sooner; `whole(clause)` says when one had better wait for its whole sentence."""

    def __init__(self, whole=lambda clause: False):
        self.held, self.begun, self.whole = "", False, whole

    def feed(self, text):
        self.held += text
        return self.cut(False)

    def end(self):
        return self.cut(True)

    def cut(self, last):
        out = []
        while True:
            act = ACT.search(self.held)
            open_at = OPEN.search(self.held)
            reach = act.start() if act else open_at.start() if open_at and not last else len(self.held)
            words = self.held[:reach]
            at = next((each.start() for each in re.finditer(r"[.!?…]", words) if ends(words, each.start(), last or bool(act))), None)
            if at is None and not self.begun and not act:
                at = next((each.start() for each in re.finditer(r"[,;:]\s", words) if each.start() >= CLAUSE_CHARS and not self.whole(words[:each.start()])), None)
            if at is not None:
                self.say(words[:at + 1], out)
                self.held = self.held[at + 1:]
                continue
            if act:
                self.say(words, out)
                out.append(("do", f"press {act[2]}" if act[2] else act[1].lower()))
                self.held = self.held[act.end():]
                continue
            if last:
                self.say(OPEN.sub("", self.held), out)
                self.held = ""
            return out

    def say(self, words, out):
        words = re.sub(r"[*_`#]+", "", " ".join(words.split())).strip()
        if re.search(r"\w", words):
            self.begun = True
            out.append(("say", words))

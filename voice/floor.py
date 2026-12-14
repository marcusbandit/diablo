"""The one conversation floor at the desk: which of Diablo and Milim may speak, and when.

Each of them has their own burst of answers (voice/burst.py). The floor says whose turn it is:

- Whoever he spoke to last has it. While that one still works on an answer, a finished answer of the other
  waits, but only until HOLD_S after his line. Seven in ten answers have begun by then (a week of his desk turns:
  half by 9.5 s, 70% by 20 s, 80% by 26 s), so waiting longer would mostly hold a finished answer back for slow work.
- Between two voices there is a pause of HANDOVER_S, about the gap people leave when they take turns.
- An answer to an order he gave before he turned to the other one is late: it says what it is about first, and
  is short. One he cut off by calling the other one goes on later, from the clause he was stopped in, within
  RESUME_S; after that it stays in the chat only. A clause shorter than CLAUSE_WORDS, such as the "One," of an
  option, belongs to what follows it. A question he was stopped in is asked again whole, since an answer to half
  of one may be an answer to something else.
"""

import re
import time

from hub import personas

HOLD_S = 20.0
HANDOVER_S = 1.2
RESUME_S = 180.0
LATE_CHARS = 240
TOPIC_WORDS = (2, 7)
TOPIC_CHARS = 60

LEADS = {
    personas.DIABLO: {"late_topic": "On your earlier request: {topic}.", "late": "On your earlier request, sir.",
                      "resume_topic": "To continue, sir: {topic}.", "resume": "Continuing where we left off."},
    personas.MILIM: {"late_topic": "Back to what you asked: {topic}.", "late": "Back to what you asked me earlier.",
                     "resume_topic": "Picking right back up: {topic}.", "resume": "Picking right back up where we stopped."},
}

CLAUSE_WORDS = 3
CLAUSE_END = re.compile(r"[,;:.!?、。！？][\"')\]”’]*$")


def wait_s(cfg):
    try:
        return min(max(float(cfg.get("ears.floor_wait_s") or HOLD_S), 0.0), 120.0)
    except (TypeError, ValueError, AttributeError):
        return HOLD_S


class Floor:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.hold_s = HOLD_S
        self.handover_s = HANDOVER_S
        self.who = None
        self.at = float("-inf")
        self.line = None
        self.speaking = None
        self.voice = None
        self.ended = float("-inf")

    def turn(self, tl):
        """A turn of his starts: this is his newest line, whatever comes of it."""
        self.line = tl

    def called(self, who, tl=None):
        """He said a line to who."""
        self.who, self.at = who, self.clock()
        if tl is not None:
            self.line = tl

    def newest(self, tl):
        return self.line is None or self.line is tl

    def moved(self, tl, who):
        """The hub gave his line to the other one."""
        if self.line is tl and self.who is not None:
            self.who = who

    def begin(self, who):
        self.speaking = who

    def over(self, who, spoke=True):
        self.speaking = None
        if spoke:
            self.voice, self.ended = who, self.clock()

    def free(self, who):
        """Whether who may start now: at once after their own voice, after a pause behind the other one's."""
        return self.voice in (None, who) or self.clock() - self.ended >= self.handover_s

    def held(self):
        """Whether the wait for the one he spoke to last still holds the other one back."""
        return self.clock() - self.at < self.hold_s

    def late(self, who, started):
        """Whether an order to who, given at started, is older than his last line to the other one."""
        return self.who not in (None, who) and self.at > started


def topic(title):
    """A thread's title as the subject of a lead line, or "" when it says too little or too much."""
    words = re.sub(r"[\s.!?…:;,]+$", "", " ".join(str(title or "").split()))
    low, high = TOPIC_WORDS
    if not low <= len(words.split()) <= high or len(words) > TOPIC_CHARS or re.search(r"[.!?:]\s", words):
        return ""
    return words


def lead(who, kind, about=""):
    """The line said ahead of a "late" answer, or of the rest of one to "resume"."""
    lines = LEADS.get(who) or LEADS[personas.DIABLO]
    return lines[f"{kind}_topic"].format(topic=about) if about else lines[kind]


def is_question(line):
    return str(line or "").rstrip("\"')]\u201d\u2019\u300d\u300f").endswith(("?", "\uff1f"))


def _keys(text):
    return [(re.sub(r"[^\w]", "", word.lower()), word) for word in str(text or "").split()]


def rest_of(lines, heard):
    """The lines he has not heard, from what was handed to the voice and what he heard of it. A line he was
    stopped inside goes on from the start of that clause, so no clause he heard whole comes twice, and a
    question begins again."""
    left = [key for line in heard for key, _ in _keys(line) if key]
    out = []
    for line in lines:
        words = _keys(line)
        keys = [key for key, _ in words if key]
        if not left:
            if keys:
                out.append(line)
            continue
        if keys == left[:len(keys)]:
            left = left[len(keys):]
            continue
        if keys[:len(left)] != left:
            out.append(line)
            continue
        if is_question(line):
            left = []
            out.append(line)
            continue
        at, count = 0, len(left)
        while count:
            count -= bool(words[at][0])
            at += 1
        left = []
        while at and not (at >= CLAUSE_WORDS and CLAUSE_END.search(words[at - 1][1])):
            at -= 1
        if sum(1 for key, _ in words[at:] if key) > 2:
            out.append(line if at == 0 else " ".join(word for _, word in words[at:]))
    return out

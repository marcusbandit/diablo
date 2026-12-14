"""Japanese practice at the desk: quick turns with no name, no chime and no thinking sound.

The hub runs the practice (hub/practice.py) and hands over one question at a time with the answers it
takes and the words that follow a right one. Once a reply of the hub carries a question (keep()), the
ears' main loop calls run(): it says the question, listens, and sends his answer, until he stops, says a
name over it, or goes quiet.

What makes it quick: the audio for a right answer and the next question is made while he still thinks,
and a clear answer ends his turn after a third of a second of quiet, judged by the same matcher the hub
uses (hub/answers.py). What gives him time: after a repeat of the line the mic stays open for ECHO_S of
quiet, so the meaning can follow in the same go, and an answer the matcher cannot settle waits for a
longer quiet. Every line of his goes to the hub, which always has something to say to it; only a window
without words is told as silence. When the hub has to think about a line, a filler is said after FILL_S. An answer that starts before the question has ended is not lost either:
the ears pass on what the mic held, with their own voice taken out (Tail).
"""

import logging
import threading
import time

import numpy as np

from hub import answers

from . import endturn

log = logging.getLogger("diablo.ears.practice")

SETTLED = (answers.RIGHT, answers.GIVE_UP, answers.REPEAT, answers.STOP, answers.HINT, answers.SENTENCE)
LISTEN_S = 12.0
CLOSE_S = 0.9
UNSURE_S = 1.5
TRAILING_S = 2.6
ECHO_S = 3.0
THINKING_S = 9.0
FILL_S = 0.8
TALK_MAX_S = 40
EARLY_TALK_S = 30.0
REFUSED_MAX = 3
KIND = "coach"
CUT = "cut"


class Waiting:
    """The practice question a hub reply brought, until the ears get to it, and the one that is open."""

    SETTLE_S = 60.0

    def __init__(self):
        self.lock = threading.Lock()
        self.found = None
        self.item = None
        self.running = False
        self.kept_at = 0.0

    def keep(self, found):
        """Takes the practice part of a hub reply. False when it has none."""
        if not isinstance(found, dict) or not ("coach" in found or found.get("backend") == KIND):
            return False
        with self.lock:
            self.item = found.get("coach")
            self.found = {"item": found.get("coach"), "say": [part for part in found.get("say_parts") or [] if part],
                          "was": found.get("was"), "later": bool(found.get("later"))}
            self.kept_at = time.monotonic()
        return True

    def put_back(self, item):
        """Asks the question again later, when something else is said first."""
        with self.lock:
            if self.found is None and item.get("question"):
                self.found = {"item": item, "say": [item["question"]], "was": None, "later": False}
                self.kept_at = time.monotonic()

    def hold(self, found):
        """Keeps what was taken, word for word, for after the answer of the other one that goes first."""
        with self.lock:
            if self.found is None:
                self.found, self.kept_at = found, time.monotonic()

    def later(self):
        return bool(self.found and self.found["later"])

    def after_him(self):
        """Whether the reply this question came with asked him something itself, so his answer to that comes
        first. Says so once."""
        with self.lock:
            later = self.later()
            if later:
                self.found["later"] = False
            return later

    def on(self):
        """Whether practice goes on: its question is being asked, or waits for the replies before it."""
        return self.item is not None and (self.running or self.found is not None)

    def drop(self):
        """He sent the assistant away. True when there was a practice to end."""
        with self.lock:
            had, self.found, self.item = self.item is not None, None, None
            return had

    def waiting(self, busy=False):
        """Whether a question waits to be asked. busy says a reply of the main conversation is still on its
        way: that is said first, unless it takes longer than SETTLE_S."""
        return self.found is not None and not (busy and time.monotonic() - self.kept_at < self.SETTLE_S)

    def take(self):
        with self.lock:
            found, self.found = self.found, None
            return found

    def open_id(self):
        return str((self.item or {}).get("id") or "")


WAITING = Waiting()
keep, waiting, open_id = WAITING.keep, WAITING.waiting, WAITING.open_id


def speaking(item):
    """Whether the question asks for Japanese, so what is heard is written as Japanese."""
    return (item or {}).get("kind") in answers.SPEAKING


def verdict(item, text):
    return answers.judge(text, item)[0]


def settled(item, text):
    """The verdict when his words so far already answer the question, else None."""
    found = verdict(item, text) if str(text or "").strip() else None
    if _may_guess(item, found, text):
        return None
    return found if found in SETTLED and not answers.aside(found, text, item) else None


def _may_guess(item, found, text):
    """Whether he only said he does not know a word he was asked about, and did not ask to be told it. A
    guess may follow, so his turn waits as long as after a near answer."""
    return bool(found == answers.GIVE_UP and (item or {}).get("if_known") and not answers.tells(text))


def ends(item, quiet, text):
    """Whether the quiet after these words ends his turn: at once after a clear answer, later when he
    only said the line to himself, last when he only hums, and in between for anything else."""
    if text is None:
        return quiet >= TRAILING_S
    found = verdict(item, text) if text.strip() else answers.HUM
    if _may_guess(item, found, text):
        return quiet >= CLOSE_S
    if found in SETTLED and not answers.aside(found, text, item):
        return True
    if found == answers.HUM:
        return quiet >= THINKING_S
    if found == answers.ECHO:
        return quiet >= ECHO_S
    if found == answers.CLOSE and not answers.aside(found, text, item):
        return quiet >= CLOSE_S
    return quiet >= (TRAILING_S if endturn.trails_off(text) else UNSURE_S)


class Tail:
    """The last of what the mic held while the ears spoke, for an answer that starts before the question
    is over. keep() takes the blocks of a reply said to its end; lead() gives the audio to put in front of
    the next listen and the stamp it reaches: everything after the ears fell silent, and before that only
    an unbroken run of talk loud enough to be him over what the echo canceller left of the ears' voice."""

    ROOM_S = 0.12
    FRESH_S = 2.0
    GAP_BLOCKS = 2
    RUN_MAX = 30

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.blocks = []
        self.ended = 0.0

    def keep(self, blocks, ended):
        self.blocks, self.ended = list(blocks), ended

    def drop(self):
        self.blocks = []

    def lead(self, floor, level):
        """(audio or None, stamp it reaches or None, whether he is already talking). level(blocks) is
        their loudness in dB."""
        blocks, self.blocks = self.blocks, []
        if not blocks or self.clock() - self.ended > self.FRESH_S:
            return None, None, False
        after = [(stamp, block) for stamp, block, _ in blocks if stamp > self.ended + self.ROOM_S]
        before = [entry for entry in blocks if entry[0] <= self.ended + self.ROOM_S]
        run, quiet = [], 0
        for stamp, block, cleaned in reversed(before[-self.RUN_MAX:]):
            if not cleaned:
                break
            loud = level([block]) >= floor
            quiet = 0 if loud else quiet + 1
            if quiet > self.GAP_BLOCKS:
                break
            run.append((stamp, block, loud))
        while run and not run[-1][2]:
            run.pop()
        taken = [(stamp, block) for stamp, block, _ in reversed(run)] + after
        if not taken:
            return None, None, False
        return np.concatenate([block for _, block in taken]), taken[-1][0], len(run) >= 2


def run(desk):
    """Practice from the question that waits until it ends. True when his name cut it off, so a turn of
    its own follows, else False. desk is the ears' side: may, say, prepare, listen, send, silence, other. An
    answer of the one he is not practising with waits until a question is answered, and goes before the next."""
    WAITING.running = True
    refused, asked = 0, False
    try:
        while True:
            found = WAITING.take()
            if found is None:
                return False
            item = found["item"]
            if asked and desk.other(item):
                WAITING.hold(found)
                return False
            asked = True
            if item:
                desk.prepare(item)
            desk.show(item if item and item.get("status") == "asking" else None, found["was"])
            if not desk.may():
                return False
            if found["say"] and desk.say(found["say"], item):
                if item and item.get("status") == "asking":
                    WAITING.put_back(item)
                return True
            if not item or item.get("status") != "asking":
                return False
            while True:
                if not desk.may():
                    return False
                heard = desk.listen(item)
                if heard.why == "other":
                    WAITING.put_back(item)
                    return False
                if heard.why == "off":
                    return False
                if heard.why == "not him" and refused < REFUSED_MAX:
                    refused += 1
                    continue
                break
            refused = 0
            if heard.why or not heard.text.strip():
                desk.silence(item, spoke=heard.why in ("", "failed"))
            else:
                sent = desk.send(item, heard)
                if sent == CUT:
                    return True
                if not sent or WAITING.later():
                    return False
    finally:
        WAITING.running = False
        if not WAITING.waiting():
            desk.show(None, None)


class Answer:
    """What a listen gave: his words, or why there are none ("silence", "not him", "failed", "other" when
    an answer of the main conversation is ready to be said)."""

    def __init__(self, text="", why="", tl=None, readings=()):
        self.text, self.why, self.tl, self.readings = text, why, tl, readings

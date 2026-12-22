"""The chat turns running now, with the words of each typed reply as he writes them.

server.chat_turn opens one here for every turn. Its `turn` events carry the turn's own id, his line's
client id and `n`, the number of the change, so a client can tell two turns in one section apart and
see that it missed one. GET /v1/turns gives the whole state to a client that just connected.

The words go out as `turn_text` events, only to event streams that ask for them (`?text=1`) and only
for typed turns: a spoken turn has no Writer, so nothing here is on its way to the voice. They are a
preview. The stored message replaces them.
"""

import asyncio
import re
import time
import uuid

from . import claudeauth, cues, events, replycheck, streamer

FLUSH_S = 0.12
MAX_AGE_S = 30 * 60
STEPS_KEPT = 200
NOTES_KEPT = 20

# An expression cue still being written, or just written: whether it is one shows with the next word.
OPEN_CUE = re.compile(r"[ \t]*[\[<][^\]>\n]{0,40}[\]>]?\s*\Z")
LOGIN_ERRORS = ("failed to authenticate", "oauth token expired", "oauth token has expired", "invalid bearer token")

running: dict = {}
# Called with nothing when a turn is over (hub/lineup.py).
ended: list = []


def units(text):
    """The length of text as JavaScript counts it, which is how the offsets are read."""
    return len(text) + sum(ord(char) > 0xFFFF for char in text)


def shown(raw, whole=False):
    """What of the words written so far can be on a screen: no cues, no dashes, no login error of the CLI."""
    if claudeauth.CLI_LOGIN_ERROR.match(raw):
        return ""
    if not whole and any(error.startswith(raw.lstrip().lower()) for error in LOGIN_ERRORS):
        return ""
    return replycheck.undash(str(cues.read(raw if whole else OPEN_CUE.sub("", raw))), True)


class Writer:
    """The words of one typed reply as they come: brains hands it every piece, and tells it when what
    was written so far was only said on the way to more work."""

    def __init__(self, live):
        self.live = live
        self.raw = ""
        self.timer = None

    def add(self, piece):
        self.raw += piece
        if self.timer is None:
            self.timer = asyncio.get_running_loop().call_later(FLUSH_S, self.flush)

    def block(self):
        """Another block of the same message begins."""
        if self.raw.strip() and not self.raw.endswith("\n\n"):
            self.raw = self.raw.rstrip("\n") + "\n\n"

    def aside(self):
        """What he wrote was said before a step, or before he read one more line: it stands beside the steps."""
        self.cancel()
        said = shown(self.raw, whole=True).strip()
        self.raw = ""
        if said or self.live.text:
            self.live.note(said)

    def flush(self):
        self.cancel()
        if self.live.over or streamer.on():
            return
        self.live.write(shown(self.raw))

    def cancel(self):
        if self.timer is not None:
            self.timer.cancel()
            self.timer = None

    def left(self):
        """The words of a reply that was cut off."""
        return cues.read(replycheck.undash(self.raw, True)).strip() if shown(self.raw, whole=True).strip() else cues.Line("")


class Live:
    def __init__(self, section, source, client_id=None, message=None, persona=None):
        self.id = uuid.uuid4().hex[:12]
        self.where = {"kind": "turn", "section": section, "source": source, "turn": self.id}
        if client_id is not None:
            self.where["client_id"] = str(client_id)
        if persona is not None:
            self.where["persona"] = persona
        self.message = message
        self.since = time.time()
        self.state = "thinking"
        self.steps = []
        self.notes = []
        self.text = ""
        self.n = 0
        self.over = False
        self.writer = None if source == "voice" else Writer(self)
        running[self.id] = self
        self._tell(state="thinking")

    def _tell(self, **what):
        self.n += 1
        events.publish(dict(self.where, n=self.n, **what))

    def _words(self, **what):
        self.n += 1
        events.publish_text({"kind": "turn_text", "section": self.where["section"], "turn": self.id, "n": self.n, **what})

    def step(self, label):
        self.state = "doing"
        tool = events.plain_step(label)
        self.steps = (self.steps + [{"step": label, "tool": tool}])[-STEPS_KEPT:]
        self._tell(state="doing", step=label, tool=tool)

    def write(self, text):
        """The reply reads text now. Only what changed goes out: from `at` on, it is `add`."""
        if text == self.text:
            return
        same = len(self.text) if text.startswith(self.text) else \
            next((i for i, (a, b) in enumerate(zip(self.text, text)) if a != b), min(len(self.text), len(text)))
        self.text = text
        self._words(at=units(text[:same]), add=text[same:])

    def note(self, said):
        self.text = ""
        if said:
            self.notes = (self.notes + [{"after": len(self.steps), "text": said}])[-NOTES_KEPT:]
        self._words(at=0, add="", **({"note": said, "after": len(self.steps)} if said and not streamer.on() else {}))

    def end(self, state, **what):
        """The turn is over: `done` or `failed`. Only the first call counts."""
        if self.over:
            return
        self.over = True
        if self.writer is not None:
            self.writer.cancel()
        running.pop(self.id, None)
        self._tell(state=state, **what)
        for look in ended:
            look()

    def view(self):
        hidden = streamer.on()
        return {**{key: value for key, value in self.where.items() if key != "kind"}, "message": self.message,
                "since": self.since, "state": self.state, "n": self.n, "steps": list(self.steps),
                "notes": [] if hidden else list(self.notes), "text": "" if hidden else self.text}


def snapshot():
    now = time.time()
    for key in [key for key, live in running.items() if now - live.since >= MAX_AGE_S]:
        running.pop(key, None)
    return {"turns": [live.view() for live in sorted(running.values(), key=lambda live: live.since)], "now": now}

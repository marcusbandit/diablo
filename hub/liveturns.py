"""The chat turns running now, with the words of each typed reply as he writes them.

server.chat_turn opens one here for every turn. Its `turn` events carry the turn's own id, his line's
client id and `n`, the number of the change, so a client can tell two turns in one section apart and
see that it missed one. GET /v1/turns gives the whole state to a client that just connected.

The words go out as `turn_text` events, only to event streams that ask for them (`?text=1`) and only
for typed turns: a spoken turn has no Writer, so nothing here is on its way to the voice. They are a
preview. The stored message replaces them.
"""

import asyncio
import contextvars
import functools
import re
import time
import uuid

from . import claudeauth, cues, events, replycheck, streamer

FLUSH_S = 0.12
# Flushing takes at most this share of the loop, and past LONG characters a line is settled without its paragraph.
FLUSH_SHARE = 0.05
LONG = 3000
MAX_AGE_S = 30 * 60
STEPS_KEPT = 200
NOTES_KEPT = 20

# An expression cue still being written, or just written: whether it is one shows with the next word.
OPEN_CUE = re.compile(r"[ \t]*[\[<][^\]>\n]{0,40}[\]>]?\s*\Z")
LOGIN_ERRORS = ("failed to authenticate", "oauth token expired", "oauth token has expired", "invalid bearer token")

running: dict = {}
# Called with nothing when a turn is over (hub/lineup.py).
ended: list = []
opened: contextvars.ContextVar = contextvars.ContextVar("opened", default=None)


def closing(run):
    """For the function that opens a turn: however it leaves, no turn it opened stays running."""
    @functools.wraps(run)
    async def closed(*args, **kwargs):
        mine = []
        token = opened.set(mine)
        try:
            return await run(*args, **kwargs)
        finally:
            opened.reset(token)
            for live in mine:
                live.end("failed")
    return closed


def units(text):
    """The length of text as JavaScript counts it, which is how the offsets are read."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def alike(one, other):
    """How many characters two texts begin with alike."""
    low, high = 0, min(len(one), len(other))
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if one[low:middle] == other[low:middle] else (low, middle - 1)
    return low


def shown(raw, whole=False):
    """What of the words written so far can be on a screen: no cues, no dashes, no login error of the CLI."""
    if claudeauth.CLI_LOGIN_ERROR.match(raw):
        return ""
    if not whole and any(error.startswith(raw[:80].lstrip().lower()) for error in LOGIN_ERRORS):
        return ""
    return clean(raw, whole)


def clean(raw, whole=False):
    return replycheck.undash(str(cues.read(raw if whole else OPEN_CUE.sub("", raw))), True)


class Writer:
    """The words of one typed reply as they come: brains hands it every piece, and tells it when what
    was written so far was only said on the way to more work."""

    def __init__(self, live):
        self.live = live
        self.raw = ""
        # The words up to raw[at] are settled: no later one changes how they are shown.
        self.at = 0
        self.settled = ""
        self.timer = None
        self.wait = FLUSH_S
        self.early = False
        self.stood = None

    def add(self, piece):
        self.more()
        self.raw += piece
        if self.timer is None:
            self.timer = asyncio.get_running_loop().call_later(self.wait, self.flush)

    def words(self, whole=False):
        """What can be on a screen now. Only the paragraph being written is read again, so a long reply
        costs no more than a short one."""
        cut = self.raw.rfind("\n\n", self.at) + 2
        if cut < 2 and len(self.raw) - self.at > LONG:
            cut = self.raw.rfind("\n", self.at) + 1
        piece = self.raw[self.at:cut]
        if piece.strip() and piece.count("```") % 2 == piece.count("~~~") % 2 == 0 and (self.at or not claudeauth.CLI_LOGIN_ERROR.match(piece)):
            self.settled += clean(piece, whole=True)
            self.at = cut
        rest = self.raw[self.at:]
        return self.settled + (clean if self.at else shown)(rest, whole)

    def answered(self):
        """What was written is an answer, unless one that covers his next line too comes after it."""
        self.early = True

    def more(self):
        if self.early:
            self.early = False
            self.aside()
            self.stood = self.live.notes[-1] if self.live.notes else None

    def stands(self):
        """No later answer came, so the early one is the reply and no note."""
        self.early = False
        if self.stood is not None:
            self.live.notes = [note for note in self.live.notes if note is not self.stood]
            self.stood = None

    def block(self):
        """Another block of the same message begins."""
        self.more()
        if self.raw.strip() and not self.raw.endswith("\n\n"):
            self.raw = self.raw.rstrip("\n") + "\n\n"

    def aside(self):
        """What he wrote was said before a step, or before he read one more line: it stands beside the steps."""
        self.more()
        self.cancel()
        said = self.words(whole=True).strip()
        self.raw, self.at, self.settled = "", 0, ""
        if said or self.live.text:
            self.live.note(said)

    def flush(self):
        self.cancel()
        if self.live.over or streamer.on():
            return
        began = time.perf_counter()
        self.live.write(self.words())
        self.wait = max(FLUSH_S, (time.perf_counter() - began) / FLUSH_SHARE)

    def cancel(self):
        if self.timer is not None:
            self.timer.cancel()
            self.timer = None

    def left(self):
        """The words of a reply that was cut off."""
        return cues.read(replycheck.undash(self.raw, True)).strip() if shown(self.raw, whole=True).strip() else cues.Line("")


class Live:
    """quiet: a line added to another reply (hub/lineup.py, join) is no turn of its own until show().
    line: the followup.Line of a typed turn, which is how such a line finds it."""

    def __init__(self, section, source, client_id=None, message=None, persona=None, quiet=False, line=None):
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
        self.line = line
        self.quiet = True
        if opened.get() is not None:
            opened.get().append(self)
        if not quiet:
            self.show()

    def show(self):
        if self.quiet and not self.over:
            self.quiet = False
            running[self.id] = self
            self._tell(state="thinking")

    def _tell(self, **what):
        self.n += 1
        events.publish(dict(self.where, n=self.n, **what))

    def _words(self, **what):
        self.n += 1
        events.publish_text({"kind": "turn_text", "section": self.where["section"], "turn": self.id, "n": self.n, **what})

    def step(self, label):
        self.show()
        self.state = "doing"
        tool = events.plain_step(label)
        self.steps = (self.steps + [{"step": label, "tool": tool}])[-STEPS_KEPT:]
        self._tell(state="doing", step=label, tool=tool)

    def write(self, text):
        """The reply reads text now. Only what changed goes out: from `at` on, it is `add`."""
        self.show()
        if text == self.text:
            return
        same = alike(self.text, text)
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
        if self.line is not None:
            self.line.stored(what.get("id"))
        running.pop(self.id, None)
        if not self.quiet:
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

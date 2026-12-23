"""Sentences out of text as it streams, so each one can be spoken the moment it ends.

A sentence ends at . ! or ? followed by a space, or near LIMIT characters for a run-on, at a
comma or a space but never inside a word, a link or a Markdown picture. A list item is said without its bullet or
number, as a sentence of its own, with a full stop when it has no stop of its own. Code fences,
table rows and headings are for reading, not for the ear: their text never comes out.
"""

import re

from . import cues

LIMIT = 220
CLOSED = r"(?:</(?:" + "|".join(cue.tag for cue in cues.CATALOGUE if cue.kind == cues.SCOPED) + r")>)*"
END = re.compile(r"[.!?]+[\"')\]”’]*" + CLOSED + r"(?=\s)", re.I)
CUE_CHARS = 30
OPENING = re.compile(r"\[[^\]\n]{0,%d}|</?[a-z]{0,10}" % CUE_CHARS, re.I)
ABBREVIATIONS = {"e.g", "i.e", "etc", "vs", "mr", "mrs", "ms", "dr", "st", "approx", "cf"}
FENCES = ("```", "~~~")
LIST = re.compile(r"(?:[-*+•]|\d{1,3}[.)])\s")
LIST_START = re.compile(r"(?:[-*+•]|\d{1,3}[.)]?)")
HEADING = re.compile(r"#{1,6}\s")
HEADING_START = re.compile(r"#{1,6}")
BREAKS = (", ", "; ", ": ")
STOPS = ".!?…:;,"
CLOSERS = "\"')]”’"
PICTURE = re.compile(r"!\[[^\]\n]*\]\((?:[^()\n]|\([^()\n]*\))*\)")
PICTURE_OPEN = re.compile(r"!\[[^\]\n]{0,300}(?:\](?:\([^\n]{0,1000})?)?")
LINK = re.compile(r"(?:[a-z][a-z0-9+.-]*://|www\.)", re.I)


def _kind(line, ended):
    """What a line is from its start, behind any cues it opens with: prose, item (a list item), fence,
    skip (a table row or a heading), or None while too little of it has arrived to tell."""
    head = line.lstrip()
    if not head:
        return "blank" if ended else None
    head = head[cues.lead(head):]
    if not head:
        return "prose" if ended else None
    if not ended and OPENING.fullmatch(head):
        return None
    if head.startswith(FENCES):
        return "fence"
    if LIST.match(head):
        return "item"
    if head.startswith("|") or HEADING.match(head):
        return "skip"
    if not ended and (any(f.startswith(head) for f in FENCES) or LIST_START.fullmatch(head)
                      or HEADING_START.fullmatch(head)):
        return None
    return "prose"


def _unbullet(line):
    head = line.lstrip()
    at = cues.lead(head)
    return head[:at] + head[at + LIST.match(head[at:]).end():]


def _speakable(text):
    text = " ".join(text.split())
    return text if re.search(r"\w", text) else ""


class Splitter:
    """Feed it text as it streams; it hands back each sentence once it has ended."""

    def __init__(self, limit=LIMIT):
        self.limit = limit
        self._reset()

    def _reset(self):
        self.line = ""
        self.kind = None
        self.fenced = False
        self.prose = ""

    def _classify(self, head, ended):
        if not self.fenced:
            return _kind(head, ended)
        stripped = head.lstrip()
        if stripped.startswith(FENCES):
            return "fence"
        if not ended and len(stripped) < 3 and any(f.startswith(stripped) for f in FENCES):
            return None
        return "skip"

    def feed(self, text):
        out = []
        self.line += text
        while self.line:
            if self.kind is None:
                cut = self.line.find("\n")
                kind = self._classify(self.line[:cut] if cut >= 0 else self.line, cut >= 0)
                if kind is None:
                    break
                self.kind = kind
                if kind != "prose":
                    out += self._flush_prose()
                if kind == "item":
                    self.line = _unbullet(self.line)
            cut = self.line.find("\n")
            if self.kind in ("prose", "item"):
                if cut < 0:
                    self.prose, self.line = self.prose + self.line, ""
                    out += self._sentences()
                    break
                self.prose += self.line[:cut] + " "
                out += self._sentences()
                if self.kind == "item":
                    out += self._flush_prose(closed=True)
            elif cut < 0:
                break
            elif self.kind == "fence":
                self.fenced = not self.fenced
            self.line = self.line[cut + 1:]
            self.kind = None
        return out

    def rest(self):
        """What has come of the sentence after the last one handed back."""
        return self.prose + (self.line if self.kind in ("prose", "item") or self.kind is None and not self.fenced else "")

    def flush(self):
        """Everything still held, as the last sentence; then a fresh start for the next block."""
        kind = self.kind or (None if self.fenced or not self.line.strip() else _kind(self.line, True))
        if kind == "item" and self.kind is None:
            self.line = _unbullet(self.line)
        if kind in ("prose", "item"):
            self.prose += self.line
        out = self._flush_prose(closed=kind == "item")
        self._reset()
        return out

    def _flush_prose(self, closed=False):
        out = self._sentences()
        rest = _speakable(self.prose)
        self.prose = ""
        if rest and closed and re.sub(CLOSED + r"\Z", "", rest).rstrip(CLOSERS)[-1:] not in STOPS:
            rest += "."
        return out + ([rest] if rest else [])

    def _picture(self, at):
        """The Markdown picture a cut at `at` would fall inside, as (start, end), end None while it is still coming."""
        start = self.prose.rfind("![", 0, at)
        if start < 0:
            return None
        whole = PICTURE.match(self.prose, start)
        if whole:
            return (start, whole.end()) if whole.end() > at else None
        return (start, None) if PICTURE_OPEN.fullmatch(self.prose, start) else None

    def _boundary(self):
        for found in END.finditer(self.prose):
            if self._picture(found.end()):
                continue
            before = self.prose[:found.start()]
            word = re.split(r"[\s(\[\]>]", before)[-1].lower() if before else ""
            if word in ABBREVIATIONS or before.count("`") % 2:
                continue
            return found.end()
        return None

    def _runon(self):
        end = self._runon_end()
        picture = self._picture(end) if end else None
        if picture:
            return picture[0] or picture[1]
        opened = self.prose.rfind("[", 0, end or 0)
        if opened > 0 and end - opened <= CUE_CHARS and "]" not in self.prose[opened:end]:
            return opened
        return end

    def _runon_end(self):
        window = self.prose[:self.limit]
        best = max(window.rfind(mark) for mark in BREAKS)
        if best >= self.limit // 2:
            return best + 1
        space = window.rfind(" ")
        straddling = self.prose[space + 1:].split(None, 1)[0] if self.prose[space + 1:].strip() else ""
        if LINK.match(straddling):
            return None
        if space > 0:
            return space
        later = re.search(r"\s", self.prose[self.limit:])
        return self.limit + later.start() if later else None

    def _sentences(self):
        out = []
        while True:
            end = self._boundary()
            if len(self.prose) >= self.limit and (end is None or end > self.limit):
                end = self._runon() or end
            if end is None:
                return out
            piece, self.prose = self.prose[:end], self.prose[end:].lstrip()
            piece = _speakable(piece)
            if piece:
                out.append(piece)


ANSWER_SENTENCES, ANSWER_CHARS = 2, 200


def plainly_answer(done, rest=""):
    """Whether a message still being written is the answer and not words on the way to a tool call. Those are one or two
    short sentences: of 486 messages with words in a week of spoken turns 44 went on to a call, none of them past a second
    sentence or 150 characters (2026-12-23). So it is the answer once a third sentence begins, or past ANSWER_CHARS."""
    return len(done) >= ANSWER_SENTENCES and bool(_speakable(rest)) or sum(map(len, done)) >= ANSWER_CHARS


def split(text):
    """The spoken sentences of a whole text, the same ones a stream of it would give. A reply with its
    expression cues (cues.Line) is split as it was written, and each sentence keeps its own."""
    splitter = Splitter()
    lines = splitter.feed(cues.expressive(text)) + splitter.flush()
    if not isinstance(text, cues.Line):
        return lines
    reader = cues.Reader()
    return [line for line in map(reader.line, lines) if line]


def key(sentence):
    return " ".join(re.sub(r"[^\w\s]", " ", str(sentence or "").lower()).split())


def unsaid(text, said):
    """The sentences of text not among those already said, joined for speaking. A sentence counts
    as said only when a said line is the same sentence, by key, never when it is part of one."""
    gone = {key(line) for line in said or []}
    return cues.join(line for line in split(text) if key(line) and key(line) not in gone)

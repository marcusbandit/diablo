"""What they say, written down while they say it. One kind of ears so far:

    Whisper    a clip of what they said since the last stop, read by the backends of hub/stt.py: the Whisper of his own box first, which
               costs nothing, then the ones behind it. It is read at every short pause, so the words are there before it is sure that
               they are done, and every so often while they go on, for whoever follows the talk.

A reading is of all they said in this go so far, so a later one takes the place of an earlier one.
"""

import asyncio
import logging
import re

from ... import stt
from .line import RATE, WIDTH, seconds
from .quiet import wav

log = logging.getLogger("diablo.dialogue")

LEAD_S = 0.3
LONGEST_S = 28
SHORTEST_S = 0.25
CALLER = "dialogue"
MADE_UP = re.compile(r"^\W*(tak fordi (du|i) (så|lyttede|har set) med|undertekster(ne)? (er )?(af|lavet af)\b.*|danske tekster af\b.*|teksting av\b.*|thanks? (you )?for watching|"
                     r"subtitles by\b.*|you|\.+)\W*$", re.I)


class Deaf(Exception):
    """No speech to text answers, so there is no talking to anybody."""


class Ears:
    """Takes their sound and reads it. `clip` is what they said in this go, `text` its newest reading, and `length` how much sound it was so far. `go` counts
    the goes, so a reading that comes back too late is known for one."""

    def __init__(self, language="", read=None):
        self.language = language
        self.read = read or self.reading
        self.clip = bytearray()
        self.lead = bytearray()
        self.done, self.text = "", ""
        self.failed = self.read_away = self.go = 0
        self.heard_s = 0.0

    @property
    def length(self):
        return self.read_away + len(self.clip)

    def warm(self):
        """Has the Whisper of his own box load its model, which takes some seconds, before the line is open."""
        stt.warm()

    def reading(self, pcm):
        """One reading of a clip, on a thread. Raises Deaf."""
        try:
            text, _, _ = stt.transcribe_from(wav(pcm), "line.wav", caller=CALLER, language=self.language)
        except stt.TranscriptionError as error:
            raise Deaf(str(error)) from None
        return "" if MADE_UP.match(text) else text

    async def hear(self, pcm):
        return await asyncio.to_thread(self.read, pcm)

    def feed(self, pcm, talking):
        """Their next piece of sound. The bit before they were heard goes along, since a word begins softly."""
        if talking or self.clip:
            if not self.clip:
                self.clip += self.lead
                self.lead.clear()
            self.clip += pcm
        else:
            self.lead += pcm
            over = len(self.lead) - int(LEAD_S * RATE) * WIDTH
            if over > 0:
                del self.lead[:over]

    async def look(self):
        """All they said in this go, as it reads now. Raises Deaf when it could not be read three times in a row."""
        pcm, go = bytes(self.clip), self.go
        if seconds(pcm) < SHORTEST_S:
            return self.whole(self.text)
        try:
            text = await self.hear(pcm)
            self.failed = 0
        except Deaf:
            self.failed += 1
            log.warning("their words could not be read (%d)", self.failed)
            if self.failed >= 3:
                raise
            return self.whole(self.text)
        self.heard_s += seconds(pcm)
        if go != self.go:
            return ""
        self.text = " ".join(text.split())
        if seconds(pcm) > LONGEST_S:
            self.done, self.text = self.whole(self.text), ""
            del self.clip[:len(pcm)]
            self.read_away += len(pcm)
        return self.whole(self.text)

    def whole(self, text):
        return f"{self.done} {text}".strip()

    def part(self, at):
        """Takes out what came before this point: the words read of it, and the sound that is still to be read. The rest begins a new go."""
        at = max(at - self.read_away, 0)
        at -= at % WIDTH
        done, first, rest = self.done, bytes(self.clip[:at]), bytes(self.clip[at:])
        self.over()
        self.clip += rest
        return done, first

    def over(self):
        """They are done: the next sound begins a new go."""
        self.clip.clear()
        self.done = self.text = ""
        self.read_away = 0
        self.go += 1


def ready():
    """Whether anything reads what they say."""
    return bool(stt.configured(caller=CALLER))

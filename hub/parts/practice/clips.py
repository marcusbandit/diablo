"""What practice does with a recording of his voice, and with the words of a reply on their way to a voice."""

from ... import answers, livewords, parts
from . import practice


class Clip:
    """The practice question a recording answers."""

    def __init__(self, item):
        self.item = item

    def asks(self, readings):
        """What speech to text listens for (hub/stt.py). readings fills with every way it was heard."""
        return {"readings": readings, "enough": lambda text: bool(answers.settled(text, self.item)), **practice.asks_for(self.item)}

    def answer(self, text, readings):
        """Whether the words settle the question, and how much quiet ends his turn after them. The tutor starts on a line that needs it."""
        practice.soon(self.item, text, readings)
        return {"settled": answers.settled(text, self.item) or "", "quiet_ms": round(answers.quiet_s(text, self.item) * 1000)}


def expected(named, early):
    item = practice.heard_for(named, strict=early)
    return Clip(item) if item else None


def heard(text, readings, wav):
    practice.remember(text, readings)
    accent = parts.other("accent", "accent")
    if accent and practice.listening():
        accent.clip(text, wav)


def unheard(entry):
    return entry["section"] == livewords.PRACTICE and practice.overheard(entry["text"], entry["id"])

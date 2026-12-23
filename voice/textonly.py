"""Text only at the desk (the hub's setting ears.speak at 0): his answers are shown and never made into sound.

The reply goes up as an ordinary card, line by line while the hub writes it, and the chimes, the cards and the
window after a question stay as they are. Nothing is fetched from a voice. The ears still listen for a name
while the lines come, so Page takes the voice's place in speak_until_named (voice/ears.py).

What he asks to hear is said all the same: a read aloud, "read it all", the tour, a practice session, the
training of his voice and clips handed to the ears.

"Text only" turns it on and "speak again" off, for good, like the switch in the settings.
"""

import re

KEY = "ears.speak"
READ_CHARS_S = 20.0
READ_MOST_S = 12.0

_LEAD = r"^\W*(?:(?:diablo|milim)\W+)?(?:(?:please|can\s+you|could\s+you|would\s+you)\W+)?"
_TAIL = r"(?:\W+(?:please|for\s+me|now|from\s+now\s+on))*\W*$"
_ANSWERS = r"(?:your\s+)?(?:answers|replies)"
OFF = re.compile(
    _LEAD + r"(?:(?:(?:switch|change|go)\s+to\s+|go\s+|use\s+)?(?:text\s+only|only\s+text|just\s+text)(?:\s+mode)?"
    r"|(?:turn\s+on|enable)\s+text\s+only(?:\s+mode)?"
    rf"|(?:only|just)\s+show\s+(?:me\s+)?{_ANSWERS}"
    rf"|(?:don'?t|do\s+not|stop)\s+(?:say(?:ing)?|speak(?:ing)?|read(?:ing)?)\s+{_ANSWERS}(?:\s+(?:aloud|out\s+loud))?)" + _TAIL,
    re.I,
)
ON = re.compile(
    _LEAD + r"(?:(?:start\s+)?(?:speak|speaking)(?:\s+to\s+me)?\s+again"
    r"|(?:turn\s+off|disable|stop|leave|exit)\s+text\s+only(?:\s+mode)?"
    rf"|(?:start\s+)?(?:say|saying|speak|speaking)\s+{_ANSWERS}\s+(?:again|aloud|out\s+loud)(?:\s+again)?)" + _TAIL,
    re.I,
)


def speaks(cfg):
    """Whether his answers are said aloud on this desk."""
    kept = cfg.get(KEY, "1") if hasattr(cfg, "get") else "1"
    return str(kept).strip().lower() not in ("0", "false", "off", "no")


def intent(text):
    """"off" for a line that asks for text only, "on" for one that wants his voice back, else None."""
    text = str(text or "")
    return "off" if OFF.match(text) else "on" if ON.match(text) else None


def read_s(text):
    """How much longer the ears stay open after a question he has to read first."""
    return min(len(str(text or "")) / READ_CHARS_S, READ_MOST_S)


class Page:
    """Takes the lines of a reply the way the voice does, and makes no sound."""

    line = ""

    def __init__(self):
        self.lines, self.sent, self.missed = [], [], []

    def say_stream(self, parts, cfg, interruptible=False, on_heard=None, on_done=None, cancel=None, on_ready=None):
        shown = False
        for _ in parts:
            if cancel is not None and cancel.is_set():
                break
            if not shown:
                shown = True
                if on_ready is not None:
                    on_ready()
                if on_heard is not None:
                    on_heard()
        if shown and on_done is not None:
            on_done()
        return ("shown" if shown else "unspoken", 0.0, 0.0)

    def hush(self):
        pass

    def go_on(self):
        pass

    def cut_clips(self):
        pass

    def stop_now(self):
        pass

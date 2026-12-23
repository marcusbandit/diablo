"""A line to somebody else: their sound comes in and Diablo's goes out, as it happens. A phone call is one
(hub/parts/calls) and a seat in a meeting is one (hub/parts/meetings). The conversation on it (talk.py) knows only this.

Sound is 16 bit mono, little endian, at RATE both ways. All of it is called on the hub's own loop, and nothing here blocks.
"""

RATE = 8000
WIDTH = 2
FRAME_S = 0.02
FRAME = int(RATE * FRAME_S) * WIDTH
SILENCE = bytes(FRAME)


def seconds(pcm):
    return len(pcm) / (RATE * WIDTH)


class Line:
    """What a kind of line has to do. `ended` says why it is over, one of ENDS, and is empty while it is open."""

    ENDS = ("he", "they", "limit", "lost", "alone")

    def __init__(self):
        self.ended = ""

    async def heard(self):
        """Their sound in pieces of about FRAME_S, silence too, until the line is over. A piece that was lost comes as silence, so
        time goes on by the sound alone."""
        raise NotImplementedError
        yield b""

    def play(self, pcm):
        """Puts sound behind what still waits to be played, and returns at once. The line sends it on in real time."""
        raise NotImplementedError

    def left(self):
        """How many seconds of play() they have not heard yet."""
        raise NotImplementedError

    def hush(self):
        """Forgets what they have not heard yet, since somebody began to speak. How many seconds that was."""
        raise NotImplementedError

    def speaker(self):
        """Who speaks right now, by the name the line shows, or nothing when it cannot tell."""
        return ""

    def just_told(self):
        """Whether everybody on it was told lately that notes are taken, so a refusal now is an answer to that."""
        return False

    async def press(self, keys):
        """Presses keys of a phone, 0 to 9, * and #. False on a line that has none."""
        return False

    async def write(self, text):
        """Writes a line where everybody on it reads it, such as the chat of a meeting. False on a line that has none."""
        return False

    async def gone(self):
        """Waits, not for long, until nothing of it is left, so the next one can begin. What they still write until then counts."""

    async def hang_up(self, why="he"):
        """Ends it for good, also when it is ending already. It never raises."""
        raise NotImplementedError

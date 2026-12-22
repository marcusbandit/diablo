"""Two sides of a line for the tests of hub/parts/dialogue, on a clock that jumps, so a call of minutes takes no time. A word is sound
that carries itself: it is loud, and which word it is can be read back from the loudness, so what one side heard of the other is known for sure.

    Clock       an event loop whose time runs only while everybody waits
    sound/words turn words to sound and back
    FakeLine    somebody on the other end, who says what the script tells and hears what is played
    FakeEars, FakeMind, FakeVoice    reading, thinking and speaking, each with its own slowness
"""

import array
import asyncio
import selectors

from hub.parts.dialogue.ears import Deaf, Ears
from hub.parts.dialogue.line import FRAME, FRAME_S, SILENCE, Line, seconds
from hub.parts.dialogue.mind import Lost
from hub.parts.dialogue.voice import Mute, Voice

WORD_FRAMES = 15
BASE = 3000
known = []


class Jumping(selectors.DefaultSelector):
    def __init__(self):
        super().__init__()
        self.now = 0.0
        self.working = 0

    def select(self, timeout=None):
        if self.working:
            return super().select(timeout if timeout is None else min(timeout, 0.001))
        if timeout:
            self.now += timeout
        return super().select(0 if timeout is not None else 1)


class Clock(asyncio.SelectorEventLoop):
    def __init__(self):
        self.jumping = Jumping()
        super().__init__(self.jumping)

    def time(self):
        return self.jumping.now

    def run_in_executor(self, *work):
        """Time stands still while a thread works."""
        self.jumping.working += 1
        done = super().run_in_executor(*work)
        done.add_done_callback(self.rested)
        return done

    def rested(self, _):
        self.jumping.working -= 1


def run(work):
    loop = Clock()
    try:
        return loop.run_until_complete(asyncio.wait_for(work, 3600))
    finally:
        loop.close()


def frame(word):
    if word not in known:
        known.append(word)
    level = BASE + known.index(word) * 8
    return array.array("h", [level, -level] * (FRAME // 4)).tobytes()


def sound(text):
    return b"".join(frame(word) * (WORD_FRAMES - 1) + frame("") for word in text.split())


def words(pcm):
    """What a piece of sound says. A word counts once half of it is there."""
    found, last, count = [], None, 0
    for at in range(0, len(pcm) - FRAME + 1, FRAME):
        level = array.array("h", pcm[at:at + 2])[0]
        word = known[(level - BASE) // 8] if level >= BASE else ""
        last, count = (last, count + 1) if word == last else (word, 1)
        if word and count == WORD_FRAMES // 2:
            found.append(word)
    return " ".join(found)


class FakeLine(Line):
    """`script` is a coroutine function that gets this line: it says, waits and listens like a person."""

    def __init__(self, script, keys=True):
        super().__init__()
        self.script, self.keys = script, keys
        self.mouth, self.waiting = bytearray(), bytearray()
        self.ear = bytearray()
        self.silent_since = 0.0
        self.pressed, self.written = [], []
        self.name = ""
        self.sounds = []

    async def heard(self):
        loop = asyncio.get_running_loop()
        person = asyncio.create_task(self.script(self))
        due = loop.time()
        try:
            while not self.ended:
                due += FRAME_S
                await asyncio.sleep(max(due - loop.time(), 0))
                if person.done() and person.exception():
                    raise person.exception()
                piece = bytes(self.waiting[:FRAME])
                del self.waiting[:FRAME]
                if piece:
                    if self.silent_since is not None:
                        self.sounds.append(loop.time())
                    self.silent_since = None
                elif self.silent_since is None:
                    self.silent_since = loop.time()
                self.ear += piece
                mine = bytes(self.mouth[:FRAME])
                del self.mouth[:FRAME]
                yield mine or SILENCE
        finally:
            person.cancel()

    def play(self, pcm):
        self.waiting += pcm

    def left(self):
        return seconds(self.waiting)

    def hush(self):
        left = self.left()
        self.waiting.clear()
        return left

    def speaker(self):
        return self.name

    async def press(self, keys):
        self.pressed.append(keys)
        return self.keys

    async def write(self, text):
        self.written.append(text)
        return True

    async def hang_up(self, why="he"):
        self.ended = self.ended or why

    def hears(self):
        return words(self.ear)

    async def say(self, text):
        """Says it, and is done when the last word is out."""
        self.mouth += sound(text)
        while self.mouth:
            await asyncio.sleep(FRAME_S)

    async def until(self, text, most=60):
        """Waits until he said this and is silent."""
        for _ in range(int(most / FRAME_S)):
            if text in self.hears() and self.silent_since is not None:
                return
            await asyncio.sleep(FRAME_S)
        raise AssertionError(f"never heard {text!r}, only {self.hears()!r}")

    async def answered(self, most=30):
        """Waits for his next words, and gives how long that took and what they were."""
        loop = asyncio.get_running_loop()
        began, before, count = loop.time(), len(self.ear), len(self.sounds)
        while len(self.sounds) == count or self.silent_since is None or loop.time() - self.silent_since < 0.7:
            assert loop.time() - began < most, f"no answer, heard {self.hears()!r}"
            await asyncio.sleep(FRAME_S)
        return self.sounds[count] - began, words(self.ear[before:])


class FakeEars(Ears):
    def __init__(self, slow=0.15, deaf=False):
        super().__init__("da")
        self.slow, self.deaf, self.readings = slow, deaf, 0

    def warm(self):
        return

    async def hear(self, pcm):
        self.readings += 1
        await asyncio.sleep(self.slow)
        if self.deaf:
            raise Deaf("no ears")
        return words(pcm)


class FakeMind:
    """`answers` is a function of what he is told, giving the whole answer. It comes word by word, one answer at a time as with the real ones. `lost` turns
    fail before their first word, and `breaks_after` is after how many words the first answer breaks off."""

    def __init__(self, answers, first=0.6, each=0.03, breaks_after=0):
        self.answers, self.first, self.each, self.breaks_after = answers, first, each, breaks_after
        self.asked, self.lost = [], 0
        self.turn = asyncio.Lock()

    async def open(self):
        return

    async def answer(self, said):
        self.asked.append(said)
        async with self.turn:
            await asyncio.sleep(self.first)
            if self.lost:
                self.lost -= 1
                raise Lost("gone")
            for at, word in enumerate(self.answers(said).split(" ")):
                if self.breaks_after and at == self.breaks_after:
                    self.breaks_after = 0
                    raise Lost("gone in the middle")
                yield word + " "
                await asyncio.sleep(self.each)

    async def close(self):
        return


class FakeVoice(Voice):
    def __init__(self, slow=0.25, mute=False):
        super().__init__("da")
        self.slow, self.mute = slow, mute

    def utter(self):
        return FakeUtterance(self)


class FakeUtterance:
    def __init__(self, voice):
        self.voice, self.queue = voice, asyncio.Queue()

    async def say(self, text):
        self.queue.put_nowait(text)

    async def end(self):
        self.queue.put_nowait(None)

    async def cut(self):
        self.queue.put_nowait(None)

    async def sound(self):
        while (text := await self.queue.get()) is not None:
            await asyncio.sleep(self.voice.slow)
            if self.voice.mute:
                raise Mute("no voice")
            yield sound(text)

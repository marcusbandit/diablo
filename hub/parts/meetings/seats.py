"""The hub's side of a seat in a meeting: join() takes one and gives the line once he is let in, and the line carries the sound both ways and the
chat (what the service says to it stands at the top of box/service.py). When the connection breaks it is taken up again, as the seat waits 20 seconds."""

import asyncio
import contextlib
import json
import logging
import time

from ... import components, settings
from ..browser import link as browser
from ..browser.link import Problem
from ..connections import keyring
from ..dialogue.line import RATE, WIDTH, Line, seconds

log = logging.getLogger("diablo.meetings")

KEYS, HEADER = "meetings", "X-Meeting-Key"
JOIN_S, OPEN_S, BACK_S, AGAIN_S, GONE_S = 20, 5, 15, 1, 25
ALONE_S, EARLY_S = 90, 900
NOTICE_S, ANSWER_S = 60, 180
SPOKE_S = 4
PIECES = 1500
FINAL = {"refused": "they", "sign_in": "they", "captcha": "they", "removed": "they", "ended": "they", "crashed": "lost"}


def address():
    return str(settings.get("meetings.address") or "").strip().rstrip("/")


def box():
    return str(settings.get("meetings.box") or "").strip()


def key():
    where = address()
    return keyring.get(KEYS, where) if where else ""


def ready():
    return components.wanted(components.BY_ID["meetings"]) and bool(key()) and settings.is_on(settings.get("meetings.use"))


def ask(path, body=None, wait=JOIN_S, at=None):
    """One answer of the service. Raises Problem."""
    return browser.ask(path, body, wait=wait, at=at or (address(), key()), header=HEADER)


async def join(link, name, notice, on_state=None):
    """Takes a seat and gives its line once somebody let him in, which can take half an hour. Raises Problem when nobody did."""
    asking = asyncio.create_task(asyncio.to_thread(ask, "/join", {"link": link, "name": name, "say": notice}))
    try:
        found = await asyncio.shield(asking)
    except asyncio.CancelledError:
        with contextlib.suppress(Problem):
            await asking
            await let_go()
        raise
    line = SeatLine(found["seat"], notice, on_state)
    try:
        await line.arrive()
    except BaseException:
        await line.hang_up()
        raise
    return line


async def let_go():
    """Ends a meeting that a hub before this one left open."""
    try:
        await asyncio.to_thread(ask, "/stop", {})
    except Problem as problem:
        log.info("a meeting from before is not known to be over: %s", problem.code)


class SeatLine(Line):
    """A seat in a meeting. `on_chat` hears who wrote what, `on_unwritten` what the chat did not take, and `names` holds everybody who was there."""

    def __init__(self, seat, notice="", on_state=None, clock=time.monotonic):
        super().__init__()
        self.seat, self.notice, self.on_state, self.clock = seat, notice, on_state, clock
        self.on_chat = self.on_unwritten = None
        self.waiting, self.unwritten, self.read = [], [], 0
        self.counted = self.newcomers = False
        self.state, self.why = "opening", ""
        self.names, self.told_at = [], 0.0
        self.now, self.spoke, self.spoke_at = "", "", 0.0
        self.empty_since = None
        self.until = 0.0
        self.pieces, self.out = asyncio.Queue(), asyncio.Queue()
        self.inside, self.over = asyncio.Event(), asyncio.Event()
        self.work = asyncio.create_task(self.keep())

    async def arrive(self):
        """Waits until he is in. Raises Problem when it came to an end before that."""
        waits = [asyncio.ensure_future(each.wait()) for each in (self.inside, self.over)]
        try:
            await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for each in waits:
                each.cancel()
        if not self.inside.is_set():
            raise Problem(self.why if self.why in ("nobody", "elsewhere") else "early" if self.state == "ended" else self.state if self.state in FINAL else "crashed")

    async def keep(self):
        """Holds the connection, and takes it up again when it breaks."""
        from websockets.asyncio.client import connect
        from websockets.exceptions import WebSocketException

        where = f"ws{address().removeprefix('http')}/line?seat={self.seat}"
        lost = None
        try:
            while not self.over.is_set():
                try:
                    async with connect(where, additional_headers={HEADER: key()}, open_timeout=OPEN_S, max_size=1 << 20, proxy=None) as socket:
                        lost = None
                        await self.carry(socket)
                except (WebSocketException, OSError, asyncio.TimeoutError) as error:
                    log.info("the line to the meeting broke: %s", type(error).__name__)
                lost = self.clock() if lost is None else lost
                if self.clock() - lost > BACK_S:
                    return
                if not self.over.is_set():
                    await asyncio.sleep(AGAIN_S)
        finally:
            if self.state not in FINAL:
                self.state = "crashed"
            self.end(FINAL[self.state])

    async def carry(self, socket):
        saying = asyncio.create_task(self.say(socket))
        try:
            async for got in socket:
                if isinstance(got, bytes):
                    if self.pieces.qsize() < PIECES and not self.ended:
                        self.pieces.put_nowait(got)
                    self.look()
                    continue
                with contextlib.suppress(ValueError, AttributeError, TypeError):
                    self.take(json.loads(got))
        finally:
            self.now = ""
            saying.cancel()
            await asyncio.gather(saying, return_exceptions=True)

    async def say(self, socket):
        while True:
            what = await self.out.get()
            await socket.send(what if isinstance(what, bytes) else json.dumps(what, ensure_ascii=False))

    def take(self, told):
        kind = told.get("kind")
        if kind == "state":
            self.turn(str(told.get("state") or ""), str(told.get("why") or ""))
        elif kind == "people":
            self.people([str(each) for each in told.get("names") or []])
        elif kind == "speaker":
            self.now = str(told.get("who") or "")
            if self.now:
                self.spoke, self.spoke_at = self.now, self.clock()
        elif kind == "chat" and told.get("text"):
            number = int(told.get("n") or self.read + 1)
            if number > self.read:
                self.read = number
                self.waiting.append((str(told.get("who") or ""), str(told["text"])))
                self.chat()
        elif kind == "unwritten" and told.get("text"):
            self.told_at = self.clock()
            self.unwritten.append(str(told["text"]))
            self.chat()
        elif kind == "left":
            self.until = max(self.until, self.clock() + float(told.get("ms") or 0) / 1000)

    def turn(self, state, why):
        self.state, self.why = state, why
        if self.on_state:
            self.on_state(state)
        if state in ("in", "alone") and not self.inside.is_set():
            self.told_at = self.clock()
            self.inside.set()
        self.empty_since = (self.clock() if self.empty_since is None else self.empty_since) if state == "alone" else None
        if state in FINAL:
            self.end(FINAL[state])

    def look(self):
        """Tells the ones who came later what the first ones were told, since most chats only show what is written from then on. Leaves when everybody else is
        gone, or when nobody ever came."""
        if self.newcomers and self.inside.is_set() and not self.ended and self.clock() - self.told_at > NOTICE_S:
            self.newcomers, self.told_at = False, self.clock()
            self.out.put_nowait({"kind": "chat", "text": self.notice})
        if self.empty_since is not None and self.clock() - self.empty_since > (ALONE_S if self.names else EARLY_S):
            self.empty_since = None
            asyncio.ensure_future(self.hang_up("alone"))

    def people(self, names):
        new = [each for each in names if each not in self.names]
        self.names += new
        self.newcomers = self.newcomers or bool(new and self.counted and self.notice)
        self.counted = True
        self.look()

    def just_told(self):
        return self.inside.is_set() and self.clock() - self.told_at < ANSWER_S

    def chat(self):
        """Hands on what was written, also what came before anybody listened."""
        while self.on_chat and self.waiting:
            self.on_chat(*self.waiting.pop(0))
        while self.on_unwritten and self.unwritten:
            self.on_unwritten(self.unwritten.pop(0))

    def end(self, why):
        self.ended = self.ended or why
        self.over.set()
        self.pieces.put_nowait(None)

    async def heard(self):
        self.chat()
        while (piece := await self.pieces.get()) is not None and not self.ended:
            yield piece

    def play(self, pcm):
        self.until = max(self.until, self.clock()) + seconds(pcm)
        for at in range(0, len(pcm), RATE * WIDTH):
            self.out.put_nowait(pcm[at:at + RATE * WIDTH])

    def left(self):
        return max(self.until - self.clock(), 0.0)

    def hush(self):
        left, self.until = self.left(), self.clock()
        kept = []
        while not self.out.empty():
            what = self.out.get_nowait()
            kept += [] if isinstance(what, bytes) else [what]
        for each in (*kept, {"kind": "hush"}):
            self.out.put_nowait(each)
        return left

    def speaker(self):
        """Who speaks, or who did just now, since what was said is read a moment later."""
        return self.now or (self.spoke if self.clock() - self.spoke_at < SPOKE_S else "")

    async def write(self, text):
        self.out.put_nowait({"kind": "chat", "text": text})
        return True

    async def hang_up(self, why="he"):
        """Has the seat leave by the button, and lets go of it once it is gone."""
        self.ended = self.ended or why
        self.pieces.put_nowait(None)
        self.out.put_nowait({"kind": "leave"})
        await self.gone()

    async def gone(self):
        """Waits until the seat is free, and frees one whose line broke."""
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(asyncio.shield(self.over.wait()), GONE_S)
        self.work.cancel()
        await asyncio.gather(self.work, return_exceptions=True)
        if self.state not in FINAL or self.state == "crashed":
            await let_go()

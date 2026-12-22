"""diablo-meeting: his seat in an online meeting, for his hub alone.

systemd holds the port (8764) and starts this on the first request (diablo-meeting.socket). It ends by itself when no meeting is on and
nothing was asked for IDLE_S. Every request carries the key from the setup in the header X-Meeting-Key; without it the answer is 403
{"problem": "key"}. No link, name, chat or sound is logged or kept.

Requests, JSON in and out. A refusal is 409 {"problem": code}.

    GET  /health   {"version", "program", "seat", "state"}: seat and state are empty when no meeting is on
    POST /start    starts the browser and closes it again, which shows that it runs here; then answers as /health does
    POST /join     {"link", "name", "say"} -> {"seat", "room"} at once. `name` is what the others see, `say` a line for the chat once he is in, or
                   empty. `room` is meet, zoom or teams. Problems: link (no service takes it), name (empty), busy (one meeting at a time)
    POST /stop     leaves the meeting that is on and answers {"stopped": true} once the browser is gone

The line is a web socket, /line?seat=<seat>, with the same header. A wrong key or seat closes it before it opens. One line at a time: a
newer one takes the place of the older, which closes with 4000. It opens with the state and, once he was in, the people, who speaks and the chat so far.
After a final state it closes with 1000, and a line that comes only then still hears that state. Without a line for 20 s, also right after
/join, the seat leaves the meeting.

Binary messages are sound, both ways: 8000 Hz, 16 bit, mono, little endian.

    from here     320 bytes, 20 ms, without a stop from the moment he is in, silence too. His own voice is never in it
    to here       any even number of bytes, as fast as the hub likes, 3 minutes ahead at most. It is played in real time. Dropped while he is not in

Text messages are JSON, by their `kind`.

    from here     {"kind": "state", "state", "why"}
                      opening     on the way in
                      waiting     in the waiting room, up to 30 minutes
                      in          in the meeting
                      alone       still in it, and nobody else is. `in` again when somebody comes. The hub decides when to leave
                      refused     final. Not let in. why: "" they said no, nobody (none answered), elsewhere (the page led away from its service)
                      sign_in     final. It takes an account
                      captcha     final. It wants to see a person
                      removed     final. They removed him
                      ended       final. why: "" the meeting is over, he (asked to leave), line (the hub was gone)
                      crashed     final. why: stopped, slow, away, astray (once in, the page showed nothing he knows), no_start, no_program, no_sandbox
                  {"kind": "people", "names": [...]}      the others, whenever that changed. It is read every 15 s or so
                  {"kind": "speaker", "who": name}        who speaks as far as the page shows it, empty when nobody does
                  {"kind": "chat", "n", "who", "text"}    a line somebody else wrote. `n` counts up, so a hub that comes back knows which it had
                  {"kind": "unwritten", "text"}           what the hub wanted in the chat and the page takes none of, after 20 s
                  {"kind": "left", "ms": n}               how much of what the hub sent is not played yet, every 100 ms while there is some, and 0 at its end
    to here       {"kind": "chat", "text"}                writes in the chat
                  {"kind": "hush"}                        drops what is not played yet
                  {"kind": "leave"}                       leaves the meeting
"""

import asyncio
import contextlib
import hmac
import json
import logging
import os
import socket
import sys
import time
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocketDisconnect

from .parcel import version
from .rooms import room_for, words
from .seat import FINAL, Chrome, Seat, Trouble, program, sweep

log = logging.getLogger("diablo.meeting")

IDLE_S = float(os.environ.get("DIABLO_MEETING_IDLE_S") or 60)
HOME = Path(os.environ.get("DIABLO_MEETING_HOME") or Path.home() / ".local/state/diablo-meeting")
KEY = "x-meeting-key"
BODY_BYTES = 64 * 1024
NAME_CHARS = 60
WAITING = 250
REPLACED, UNKNOWN = 4000, 4004


class Desk:
    """The routes, the one seat, and when something was last asked. `chrome` makes the browser of a seat."""

    def __init__(self, key, home=HOME, chrome=Chrome, clock=time.monotonic):
        self.key, self.home, self.chrome, self.clock = key, home, chrome, clock
        self.used, self.inside = clock(), 0
        self.seat, self.line = None, None
        self.version = version()
        self.app = Starlette(routes=[
            Route("/health", self.answered(self.health)),
            Route("/start", self.answered(self.start), methods=["POST"]),
            Route("/join", self.answered(self.join), methods=["POST"]),
            Route("/stop", self.answered(self.stop), methods=["POST"]),
            WebSocketRoute("/line", self.listen),
        ])

    @property
    def busy(self):
        return self.seat is not None and not self.seat.over

    def knows(self, request):
        return bool(self.key) and hmac.compare_digest(request.headers.get(KEY, "").encode(), self.key.encode())

    def answered(self, work):
        async def route(request):
            if not self.knows(request):
                return JSONResponse({"problem": "key"}, status_code=403)
            self.inside += 1
            try:
                asked = {}
                if request.method == "POST":
                    if int(request.headers.get("content-length") or 0) > BODY_BYTES:
                        return JSONResponse({"problem": "link"}, status_code=413)
                    asked = await request.json()
                return JSONResponse(await work(asked if isinstance(asked, dict) else {}))
            except Trouble as trouble:
                return JSONResponse({"problem": trouble.code}, status_code=409)
            except ValueError:
                return JSONResponse({"problem": "link"}, status_code=400)
            finally:
                self.inside -= 1
                self.used = self.clock()

        return route

    async def health(self, asked):
        return {"version": self.version, "program": bool(program()), "seat": self.seat.id if self.busy else "", "state": self.seat.state if self.busy else ""}

    async def start(self, asked):
        if not self.busy:
            chrome = self.chrome(self.home)
            try:
                await chrome.start()
            finally:
                await chrome.end()
        return await self.health(asked)

    async def join(self, asked):
        found = room_for(asked.get("link"))
        if found is None:
            raise Trouble("link")
        name = words(asked.get("name"))[:NAME_CHARS]
        if not name:
            raise Trouble("name")
        if self.busy:
            raise Trouble("busy")
        self.seat = Seat(*found, name, words(asked.get("say")), self.chrome(self.home), self.clock)
        self.seat.begin()
        return {"seat": self.seat.id, "room": found[0].id}

    async def stop(self, asked=None):
        if self.busy:
            await self.seat.leave()
        return {"stopped": True}

    async def listen(self, line):
        seat = self.seat
        if not self.knows(line) or seat is None or line.query_params.get("seat") != seat.id:
            return await line.close(UNKNOWN)
        await line.accept()
        if self.line:
            self.line.put_nowait(REPLACED)
        out = self.line = asyncio.Queue()

        def tell(what):
            if isinstance(what, dict) or out.qsize() < WAITING:
                out.put_nowait(what)

        seat.attach(tell)
        hearing, saying = asyncio.create_task(self.hear(line, seat)), asyncio.create_task(self.say(line, out))
        try:
            await asyncio.wait((hearing, saying), return_when=asyncio.FIRST_COMPLETED)
        finally:
            for work in (hearing, saying):
                work.cancel()
            await asyncio.gather(hearing, saying, return_exceptions=True)
            seat.detach(tell)
            if self.line is out:
                self.line = None
            self.used = self.clock()

    @staticmethod
    async def say(line, out):
        """Everything for the hub, in its order, until the seat is over or another line took its place."""
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            while True:
                what = await out.get()
                if what == REPLACED:
                    return await line.close(REPLACED)
                await (line.send_bytes(what) if isinstance(what, bytes) else line.send_text(json.dumps(what, ensure_ascii=False)))
                if isinstance(what, dict) and what.get("state") in FINAL:
                    return await line.close(1000)

    @staticmethod
    async def hear(line, seat):
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            while (got := await line.receive())["type"] == "websocket.receive":
                if got.get("bytes"):
                    seat.play(got["bytes"])
                    continue
                try:
                    asked = json.loads(got.get("text") or "")
                    kind = asked.get("kind")
                except (ValueError, AttributeError):
                    continue
                if kind == "chat":
                    seat.write(asked.get("text"))
                elif kind == "hush":
                    seat.hush()
                elif kind == "leave":
                    seat.leaving.set()

    def idle(self):
        return not self.inside and not self.busy and self.line is None and self.clock() - self.used > IDLE_S


async def run(desk, listening):
    server = uvicorn.Server(uvicorn.Config(desk.app, log_level="warning", access_log=False, lifespan="off", timeout_graceful_shutdown=5, ws_ping_interval=5, ws_ping_timeout=10,
                                           ws_max_size=4 * 1024 * 1024))

    async def leave():
        while not desk.idle():
            await asyncio.sleep(min(5, max(IDLE_S / 4, 0.2)))
        server.should_exit = True

    leaving = asyncio.create_task(leave())
    try:
        await server.serve(sockets=[listening])
    finally:
        leaving.cancel()
        await desk.stop()


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    logging.getLogger("diablo.browser").setLevel(logging.INFO)
    key = (HOME / "key").read_text().strip()
    if int(os.environ.get("LISTEN_FDS") or 0) < 1:
        sys.exit("diablo-meeting is started by diablo-meeting.socket")
    sweep(HOME)
    asyncio.run(run(Desk(key), socket.socket(fileno=3)))


if __name__ == "__main__":
    main()

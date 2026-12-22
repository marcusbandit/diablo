"""diablo-browser: the browser of Diablo's own, for his hub alone (docs/browser.md).

systemd holds the port and starts this on the first request (diablo-browser.socket). After IDLE_S without one it
closes the browser and ends, so an unused browser takes no memory. Every request carries the key the hub got when it was
set up, and one that may need what he saved also the key to that, which is never written down here. Nothing of a page is logged.
"""

import asyncio
import contextlib
import hashlib
import hmac
import logging
import os
import socket
import sys
import time
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from . import sealed
from .live import MEDIA
from .vault import Refused
from .window import Trouble, Window, program

log = logging.getLogger("diablo.browser")

IDLE_S = float(os.environ.get("DIABLO_BROWSER_IDLE_S") or 600)
HOME = Path(os.environ.get("DIABLO_BROWSER_HOME") or Path.home() / ".local/state/diablo-browser")
KEY, VAULT = "x-browser-key", "x-browser-vault"
BODY_BYTES = 2 * 1024 * 1024
WHO_CHARS = 120


def version(folder=None):
    """What these files are, so the hub sees when it has newer ones."""
    folder = Path(folder or Path(__file__).resolve().parent)
    found = hashlib.sha256()
    for path in sorted(each for each in folder.iterdir() if each.is_file() and each.suffix in (".py", ".sh", ".txt", ".socket", ".service")):
        found.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return found.hexdigest()[:16]


class Desk:
    """The routes, and when one was last used."""

    def __init__(self, window, key, clock=time.monotonic):
        self.window, self.key, self.clock = window, key, clock
        self.used, self.inside = clock(), 0
        self.version = version()
        self.app = Starlette(routes=[
            Route("/health", self.answered(self.health, page=False)),
            Route("/start", self.answered(self.start, page=False), methods=["POST"]),
            Route("/open", self.answered(self.open), methods=["POST"]),
            Route("/read", self.answered(self.read), methods=["POST"]),
            Route("/act", self.answered(self.act), methods=["POST"]),
            Route("/look", self.answered(self.look), methods=["POST"]),
            Route("/hold", self.answered(self.hold), methods=["POST"]),
            Route("/take", self.answered(self.take), methods=["POST"]),
            Route("/frames", self.answered(self.frames, page=False), methods=["POST"]),
            Route("/touch", self.answered(self.touch), methods=["POST"]),
            Route("/done", self.answered(self.done, page=False), methods=["POST"]),
            Route("/sign-in", self.answered(self.sign_in), methods=["POST"]),
            Route("/buy", self.answered(self.buy), methods=["POST"]),
            Route("/vault", self.answered(self.vault, page=False)),
            Route("/vault/keep", self.answered(self.keep, page=False), methods=["POST"]),
            Route("/vault/drop", self.answered(self.drop, page=False), methods=["POST"]),
            Route("/logins", self.answered(self.logins, page=False)),
            Route("/forget", self.answered(self.forget, page=False), methods=["POST"]),
            Route("/close", self.answered(self.close, page=False), methods=["POST"]),
            Route("/stop", self.answered(self.stop, page=False), methods=["POST"]),
        ])

    def answered(self, work, page=True):
        """A route. What it answers of a `page` passes the vault first, which lets nothing through while it cannot be read. So then nothing
        is done on a page either. The live pictures are for him and pass as they are."""
        async def route(request):
            if not self.key or not hmac.compare_digest(request.headers.get(KEY, "").encode(), self.key.encode()):
                return JSONResponse({"problem": "key"}, status_code=403)
            self.inside += 1
            refused = False
            try:
                said = {}
                if request.method == "POST":
                    if int(request.headers.get("content-length") or 0) > BODY_BYTES:
                        return JSONResponse({"problem": "address"}, status_code=413)
                    said = await request.json()
                with sealed.opened(request.headers.get(VAULT, "")):
                    if page:
                        self.window.vault.held()
                    found = await work(said if isinstance(said, dict) else {})
                    return found if isinstance(found, Response) else JSONResponse(self.window.vault.veil(found) if page else found)
            except Trouble as trouble:
                refused = trouble.code in ("not_his", "nothing_open")
                return JSONResponse({"problem": trouble.code, "detail": trouble.detail}, status_code=409)
            except Refused as why:
                return JSONResponse({"problem": str(why)}, status_code=409)
            except ValueError:
                return JSONResponse({"problem": "address"}, status_code=400)
            finally:
                self.inside -= 1
                self.used = self.used if refused else self.clock()

        return route

    @staticmethod
    def who(said):
        return str(said.get("who") or "main")[:WHO_CHARS]

    async def health(self, said):
        return {"version": self.version, "program": bool(program()), "running": self.window.running, "pages": len(self.window.tabs)}

    async def start(self, said):
        """Starts the browser, which shows that it runs here. The hub does so after it put these files here, so what an older version left
        unsealed is sealed now."""
        with contextlib.suppress(sealed.NoKey, OSError):
            self.window.vault.seal_all()
        await self.window.start()
        return await self.health(said)

    async def open(self, said):
        return await self.window.open(self.who(said), said.get("address"), said.get("sites"), str(said.get("yes") or ""), his=said.get("his") is True)

    async def read(self, said):
        tab = await self.window.tab(self.who(said))
        async with tab.lock:
            self.window.free(tab)
            await self.window.stay(tab, said.get("sites"))
            return await self.window.read(tab, int(said.get("part") or 1), str(said.get("find") or "")[:200])

    async def act(self, said):
        steps = said.get("steps")
        return await self.window.act(self.who(said), steps if isinstance(steps, list) else [], said.get("sites"), str(said.get("yes") or ""))

    async def look(self, said):
        tab = await self.window.tab(self.who(said))
        async with tab.lock:
            self.window.free(tab)
            await self.window.stay(tab, said.get("sites"))
            return Response(await self.window.look(tab, bool(said.get("whole"))), media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    async def sign_in(self, said):
        return await self.window.sign_in(self.who(said), said.get("site"), said.get("sites"))

    async def buy(self, said):
        return await self.window.buy(self.who(said), str(said.get("how") or "read"), str(said.get("digest") or ""))

    async def vault(self, said):
        return self.window.vault.told()

    async def keep(self, said):
        """Takes in a login, a card or a file of logins. The answer names none of the values."""
        vault, out = self.window.vault, {}
        if isinstance(said.get("login"), dict):
            login = said["login"]
            vault.keep_login(login.get("site"), login.get("name"), str(login.get("password") or ""), login.get("seed"))
        if isinstance(said.get("card"), dict):
            card = said["card"]
            vault.keep_card(card.get("number"), card.get("month"), card.get("year"), card.get("holder"))
        if said.get("csv"):
            out["kept"], out["found"] = await asyncio.to_thread(vault.take_csv, str(said["csv"]))
        return {**vault.told(), **out}

    async def drop(self, said):
        if said.get("id") == "unread":
            self.window.vault.start_over()
        else:
            self.window.vault.drop(str(said.get("id") or ""))
        return self.window.vault.told()

    async def hold(self, said):
        return await self.window.hold(self.who(said))

    async def take(self, said):
        return await self.window.take(self.who(said), said.get("width"), said.get("height"))

    async def frames(self, said):
        wheel = await self.window.wheel(self.who(said), said.get("hold"))
        return StreamingResponse(wheel.frames(), media_type=MEDIA, headers={"Cache-Control": "no-store"})

    async def touch(self, said):
        return await self.window.touch(self.who(said), said)

    async def done(self, said):
        return await self.window.done(self.who(said), said.get("hold"))

    async def logins(self, said):
        return {"logins": await self.window.logins()}

    async def forget(self, said):
        await self.window.forget(str(said.get("site") or ""))
        return {"logins": await self.window.logins()}

    async def close(self, said):
        await self.window.close(self.who(said))
        return {"closed": True}

    async def stop(self, said):
        await self.window.stop()
        return {"stopped": True}

    def idle(self, after=None):
        return not self.inside and not self.window.waiting() and self.clock() - self.used > (IDLE_S if after is None else after)


async def run(desk, listening):
    server = uvicorn.Server(uvicorn.Config(desk.app, log_level="warning", access_log=False, lifespan="off", timeout_graceful_shutdown=5))

    async def leave():
        kept = desk.used
        while not desk.idle():
            await asyncio.sleep(min(15, max(IDLE_S / 4, 0.2)))
            if kept != desk.used:
                kept = desk.used
                await desk.window.keep()
        server.should_exit = True

    leaving = asyncio.create_task(leave())
    try:
        await server.serve(sockets=[listening])
    finally:
        leaving.cancel()
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(desk.window.stop(), 15)


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    logging.getLogger("diablo.browser").setLevel(logging.INFO)
    key = (HOME / "key").read_text().strip()
    if int(os.environ.get("LISTEN_FDS") or 0) < 1:
        sys.exit("diablo-browser is started by diablo-browser.socket")
    asyncio.run(run(Desk(Window(HOME), key), socket.socket(fileno=3)))


if __name__ == "__main__":
    main()

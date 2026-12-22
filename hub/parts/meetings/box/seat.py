"""One seat in one online meeting: a Chrome of its own with an empty profile, in the sandbox of the browser, that joins as a guest.

The sandbox has no network but its own loopback, and WebRTC looks for no way out at all until it may start from there (FLAGS). Its way is
still only TCP through the proxy. It is never the browser he is signed in with. The profile is made for this meeting and deleted after it.
The page may only stay with the service of the link and only reach its hosts (reach.py), and what waits for a person, such as a waiting room, a sign-in or a captcha, is told
and never got around.
"""

import asyncio
import base64
import binascii
import contextlib
import json
import logging
import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import Error, TimeoutError as Slow, async_playwright

from .parcel import HERE, shared
from .reach import Door
from .rooms import fresh, words
from .sound import Ears, Mouth

log = logging.getLogger("diablo.meeting")

PROGRAMS = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
PORT = 3128
SIZE = {"width": 960, "height": 540}
FLAGS = ["--disable-quic", "--disable-dev-shm-usage", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--allow-loopback-in-peer-connection", "--autoplay-policy=no-user-gesture-required",
         "--renderer-process-limit=3", "--disable-background-networking", "--disable-component-update", "--disable-sync", "--no-first-run",
         "--disable-features=Translate,OptimizationHints,MediaRouter,AutofillServerCommunication"]
FINAL = ("refused", "sign_in", "captcha", "ended", "removed", "crashed")
OPEN_S, WAITING_S, LINE_S = 90, 1800, 20
START_S, LOOK_S, PRESS_S, LAST_S, END_S = 30, 10, 4, 6, 5
SOON_S, TICK_S, AGAIN_S, PEOPLE_S = 0.25, 1, 8, 15
LEFT_S = 0.1
UNWRITTEN_S, GONE_S = 20, 60
LIGHT = 8
"""A look at the page is followed by a rest of so many times its length, SOON_S to TICK_S long: often enough to know who speaks, and light on a heavy page."""
TRIES = 3
CHAT_CHARS, KEPT = 2000, 500


class Trouble(Exception):
    """Why it did not start, by a name the hub has words for."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Over(Exception):
    """The seat is over. `state` is one of FINAL."""

    def __init__(self, state, why=""):
        super().__init__(state)
        self.state, self.why = state, why


def program():
    return next((found for name in PROGRAMS if (found := shutil.which(name))), "")


def sweep(home):
    """Deletes what a service that was killed left of its meetings."""
    for left in Path(home).glob("guest-*"):
        shutil.rmtree(left, ignore_errors=True)


class Chrome:
    """The browser of one meeting, from its empty profile to the last file of it."""

    def __init__(self, home, way_out=None, trust_any=False):
        self.home, self.way_out, self.trust_any = Path(home), way_out or Door(), trust_any
        self.driver = self.context = self.folder = None

    async def start(self, service=""):
        """Opens it for one service, or for none to see that it runs."""
        self.way_out.service = service
        found = program()
        if not found:
            raise Trouble("no_program")
        if not shutil.which("bwrap"):
            raise Trouble("no_sandbox")
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.folder = Path(tempfile.mkdtemp(prefix="guest-", dir=self.home))
        profile, run = self.folder / "profile", self.folder / "run"
        profile.mkdir(mode=0o700)
        run.mkdir(mode=0o700)
        await self.way_out.start(str(run / "proxy.sock"))
        self.driver = async_playwright()
        try:
            playwright = await self.driver.__aenter__()
            self.context = await playwright.chromium.launch_persistent_context(
                str(profile), executable_path=str(shared("outfit.sh")), headless=True, chromium_sandbox=True, viewport=SIZE, args=FLAGS, service_workers="block", locale="en-US",
                permissions=["microphone"], proxy={"server": f"http://127.0.0.1:{PORT}", "bypass": "<-loopback>"}, accept_downloads=False, ignore_https_errors=self.trust_any,
                env={**os.environ, "DIABLO_BROWSER_PROFILE": str(profile), "DIABLO_BROWSER_RUN": str(run), "DIABLO_BROWSER_PORT": str(PORT), "DIABLO_BROWSER_PROGRAM": found},
                timeout=START_S * 1000)
        except Error as error:
            log.error("the browser did not start: %s", str(error)[-1500:])
            raise Trouble("no_start") from None
        return self.context

    async def end(self):
        for work in (self.context and self.context.close, self.driver and self.driver.__aexit__):
            if work:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(work(), END_S)
        await self.way_out.stop()
        if self.folder:
            await asyncio.to_thread(shutil.rmtree, self.folder, True)
        self.driver = self.context = self.folder = None


class Seat:
    """`tell` gets everything the hub is told: a dict for a message, bytes for a piece of sound. It is replaced when a line comes or goes."""

    def __init__(self, room, address, name, say, chrome, clock=time.monotonic):
        self.id = uuid.uuid4().hex[:12]
        self.room, self.address, self.name, self.chrome, self.clock = room, address, name, chrome, clock
        self.state, self.why = "opening", ""
        self.names, self.who = None, ""
        self.page, self.main = None, ""
        self.mouth, self.ears = Mouth(), None
        self.outbox, self.lines, self.wrote, self.count = [say] if say else [], [], [], 0
        self.since = self.astray = None
        self.tell, self.lost = None, clock()
        self.leaving, self.blocked, self.broken = asyncio.Event(), "", False
        self.been, self.pressed, self.tries, self.people_at = 0.0, {}, {}, float("-inf")
        self.said_left = 0
        self.work = None

    @property
    def over(self):
        return self.state in FINAL

    def begin(self):
        self.work = asyncio.create_task(self.run())

    def attach(self, tell):
        """A line of the hub takes over: it hears at once how things stand."""
        self.tell = tell
        for each in self.now():
            tell(each)

    def detach(self, tell):
        if self.tell == tell:
            self.tell, self.lost = None, self.clock()

    def now(self):
        found = [{"kind": "state", "state": self.state, "why": self.why}]
        if self.names is not None:
            found.append({"kind": "people", "names": self.names})
        if self.been:
            found.append(self.speaks())
        return [*found, *self.lines]

    def speaks(self):
        return {"kind": "speaker", "who": "" if self.himself(self.who) else self.who}

    def told(self, what):
        if self.tell:
            self.tell(what)

    def turn(self, state, why=""):
        if (state, why) != (self.state, self.why):
            self.state, self.why = state, why
            log.info("the seat is %s %s", state, why)
            self.told({"kind": "state", "state": state, "why": why})

    async def leave(self):
        """Leaves the meeting and waits until the browser is gone."""
        self.leaving.set()
        if self.work:
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(asyncio.shield(self.work), END_S * 4)

    def play(self, pcm):
        if self.state in ("in", "alone"):
            self.mouth.play(pcm[:len(pcm) // 2 * 2])

    def hush(self):
        self.mouth.hush()

    def write(self, text):
        text = words(text)[:CHAT_CHARS]
        if text and len(self.outbox) < 20:
            self.outbox.append(text)

    async def run(self):
        keeping = asyncio.create_task(self.keep())
        end = ("crashed", "stopped")
        try:
            await self.come()
            await self.sit()
        except Over as over:
            end = over.state, over.why
        except Trouble as trouble:
            end = "crashed", trouble.code
        except Error as error:
            log.info("the page failed: %s", str(error).splitlines()[0][:200])
        except Exception:
            log.exception("the seat failed")
        finally:
            keeping.cancel()
            await self.chrome.end()
            self.turn(*end)

    async def keep(self):
        """The even stream of what is heard, and how much of what he says still waits."""
        after = 0.0
        while True:
            if self.ears:
                self.ears.fill()
            now = self.clock()
            if now >= after:
                after = now + LEFT_S
                left = self.mouth.left()
                if left or self.said_left:
                    self.told({"kind": "left", "ms": left})
                self.said_left = left
            await asyncio.sleep(0.02)

    async def called(self, source, kind, data):
        """What sound.js in one of the frames has to say."""
        if kind == "more":
            return await self.mouth.more()
        if kind == "heard" and self.ears and isinstance(data, str):
            with contextlib.suppress(binascii.Error, ValueError):
                self.ears.put(source["frame"], base64.b64decode(data))
        if kind == "left" and isinstance(data, (int, float)):
            self.mouth.page = max(0, min(int(data), 600000))
        return None

    async def come(self):
        """Opens the page, unless he is told to leave before it is there."""
        works = [asyncio.ensure_future(each) for each in (self.open(), self.leaving.wait())]
        try:
            await asyncio.wait(works, return_when=asyncio.FIRST_COMPLETED)
            if not works[0].done():
                raise Over("ended", "he")
            works[0].result()
        finally:
            for each in works:
                each.cancel()
            await asyncio.gather(*works, return_exceptions=True)

    async def open(self):
        context = await self.chrome.start(self.room.id)
        context.on("close", lambda *_: self.breaks())
        door, helper = f"door{uuid.uuid4().hex}", f"/{uuid.uuid4().hex}.js" if self.room.withholds else ""
        await context.expose_binding(door, self.called)
        script = (HERE / "sound.js").read_text().strip()
        await context.add_init_script(f"{script}({json.dumps(door)}, {json.dumps(helper)}); globalThis.open = () => null;")
        self.page = context.pages[0] if context.pages else await context.new_page()
        self.page.set_default_timeout(PRESS_S * 1000)
        self.page.on("crash", lambda *_: self.breaks())
        self.page.on("dialog", self.asked)
        context.on("page", self.stray)
        await self.fence(context, helper)
        with contextlib.suppress(Slow):
            try:
                await self.page.goto(self.address, wait_until="commit", timeout=START_S * 1000)
            except Error as error:
                if not self.blocked and not isinstance(error, Slow):
                    log.info("the page did not open: %s", str(error).splitlines()[0][:200].replace(self.address, "the link"))
                    raise Over("crashed", "away") from None

    def breaks(self):
        self.broken = True

    @staticmethod
    async def asked(dialog):
        with contextlib.suppress(Error):
            await (dialog.accept() if dialog.type == "beforeunload" else dialog.dismiss())

    async def stray(self, page):
        if page is not self.page:
            with contextlib.suppress(Error):
                await page.close()

    async def fence(self, context, helper):
        """Keeps the page with its own service. Every address it wants to go to is looked at first, each step of a redirect too. The page
        gets the one script that keeps pictures from being decoded (pictures.js) from here, under an address of its own site, so that
        a strict policy of the site lets it in."""
        tool = await context.new_cdp_session(self.page)
        main = (await tool.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]

        async def look(asked):
            if helper and urlsplit(asked["request"]["url"]).path == helper:
                with contextlib.suppress(Error):
                    await tool.send("Fetch.fulfillRequest", {"requestId": asked["requestId"], "responseCode": 200, "responseHeaders": [{"name": "Content-Type", "value": "text/javascript"}],
                                                             "body": base64.b64encode((HERE / "pictures.js").read_bytes()).decode()})
                return
            goes = self.room.goes(asked["request"]["url"]) if asked["frameId"] == main else ""
            self.blocked = goes or self.blocked
            with contextlib.suppress(Error):
                if goes:
                    log.info("the page wanted to leave its service (%s)", goes)
                    await tool.send("Fetch.failRequest", {"requestId": asked["requestId"], "errorReason": "BlockedByClient"})
                else:
                    await tool.send("Fetch.continueRequest", {"requestId": asked["requestId"]})

        tool.on("Fetch.requestPaused", lambda asked: asyncio.ensure_future(look(asked)))
        await tool.send("Fetch.enable", {"patterns": [{"urlPattern": "*", "resourceType": "Document"}, *([{"urlPattern": f"*{helper}"}] if helper else [])]})

    async def look(self):
        """The page as it is now."""
        for last in (False, True):
            try:
                return await self.page.aria_snapshot_json(mode="ai", timeout=LOOK_S * 1000)
            except Slow:
                if last:
                    raise Over("crashed", "slow") from None
            except Error:
                if last or self.broken or self.page.is_closed():
                    raise
                await asyncio.sleep(SOON_S)

    async def press(self, key, ref, text=None):
        """Presses a thing, or writes in it. Whether that worked."""
        self.pressed[key] = self.clock()
        try:
            thing = self.page.locator(f"aria-ref={ref}")
            await (thing.click() if text is None else thing.fill(text))
            return True
        except Error as error:
            log.info("%s could not be used: %s", key, str(error).splitlines()[0][:120])
            return False

    def lately(self, *keys, within=AGAIN_S):
        now = self.clock()
        return [key for key in keys or self.pressed if now - self.pressed.get(key, float("-inf")) < within]

    def check(self, since):
        """Whether there is a reason to stop that does not stand on the page. Raises Over."""
        now = self.clock()
        if self.broken:
            raise Over("crashed", "stopped")
        if self.blocked:
            raise Over("ended", "") if self.been else Over("sign_in", "") if self.blocked == "sign_in" else Over("refused", "elsewhere")
        if self.tell is None and now - self.lost > LINE_S:
            raise Over("ended", "line")
        if not self.been and self.state == "opening" and now - since > OPEN_S:
            raise Over("crashed", "slow")
        if self.state == "waiting" and now - since > WAITING_S:
            raise Over("refused", "nobody")
        if self.astray is not None and now - self.astray > GONE_S:
            raise Over("crashed", "astray")

    async def sit(self):
        since, tree = self.clock(), []
        while True:
            if self.leaving.is_set():
                await self.last_lines()
                await self.go(tree)
            try:
                self.check(since)
            except Over as over:
                if over.why == "line":
                    await self.go(tree, "line")
                raise
            asked = self.clock()
            tree = await self.look()
            tick = min(TICK_S, max(SOON_S, LIGHT * (self.clock() - asked)))
            state = self.room.state(tree, bool(self.been))
            if state in FINAL:
                raise Over(state)
            self.astray = None if state or not self.been else self.clock() if self.astray is None else self.astray
            if state == "waiting" and self.state != "waiting":
                since = self.clock()
                self.turn("waiting")
            elif state == "in" and self.state not in ("in", "alone"):
                self.been = self.been or self.clock()
                self.ears = self.ears or Ears(self.told, self.clock)
                self.turn("in")
            wait = tick
            if state == "in":
                wait = SOON_S if await self.stay(tree) else tick
            elif not self.been:
                step = self.room.step(tree, self.name, self.lately())
                if step and step[0] in self.lately():
                    step = None
                if step:
                    await self.press(*step)
                wait = SOON_S
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.leaving.wait(), wait)

    async def stay(self, tree):
        """One round in the meeting. Whether there is more to do at once."""
        now, find = self.clock(), self.room.find
        for key in ("audio", "microphone_on"):
            node = find(tree, key)
            if node and now - self.been < OPEN_S and self.tries.get(key, 0) < TRIES and key not in self.lately(within=PRESS_S):
                self.tries[key] = self.tries.get(key, 0) + 1
                if await self.press(key, node["ref"]):
                    self.tries[key] = TRIES
                return True
        node = find(tree, "dismiss")
        if node and "dismiss" not in self.lately():
            await self.press("dismiss", node["ref"])
        who = self.room.speaker(tree)
        if who != self.who:
            self.who = who
            self.told(self.speaks())
        people, chat = self.room.people(tree), self.room.chat(tree)
        if people is not None:
            self.met(people)
        if chat is not None:
            self.read(chat)
        field, stuck = find(tree, "chat_field"), self.unwritten()
        if self.outbox and field and await self.send(field):
            return True
        want = "people_open" if people is None and now - self.people_at > PEOPLE_S and (stuck or not self.outbox) else "chat_open" if chat is None else ""
        return bool(want) and await self.unfold(tree, want)

    def unwritten(self):
        """Whether the chat takes nothing. What waited UNWRITTEN_S for it goes back to the hub, which has it said out loud."""
        now = self.clock()
        self.since = None if not self.outbox else now if self.since is None else self.since
        if self.since is None or now - self.since < UNWRITTEN_S:
            return False
        if self.tell is None:
            return True
        for text in self.outbox:
            self.told({"kind": "unwritten", "text": text})
        self.outbox, self.since = [], None
        return True

    async def unfold(self, tree, key):
        """Opens the list of people or the chat. One that does not come after a few tries is left alone."""
        node = self.room.find(tree, key)
        if key == "people_open":
            self.people_at = self.clock() if node is None or self.tries.get(key, 0) >= TRIES else self.people_at
        if node is None or self.tries.get(key, 0) >= TRIES or key in self.lately(within=SOON_S * 4):
            return False
        self.tries[key] = self.tries.get(key, 0) + 1
        return await self.press(key, node["ref"])

    def himself(self, name):
        plain = name.lower()
        return self.name.lower() in plain or plain in ("you", "dig", "du") or plain.endswith(("(you)", "(dig)", "(me)", "(mig)"))

    def met(self, people):
        self.people_at, self.tries["people_open"] = self.clock(), 0
        others = [each for each in people if not self.himself(each)]
        if others != self.names:
            self.names = others
            self.told({"kind": "people", "names": others})
        self.turn("in" if others else "alone")

    def read(self, chat):
        self.tries["chat_open"] = 0
        new = fresh(self.wrote, chat)
        self.wrote = chat if new or len(chat) >= len(self.wrote) else self.wrote
        for who, text in new:
            if not self.himself(who):
                self.count += 1
                line = {"kind": "chat", "n": self.count, "who": who, "text": text}
                self.lines = [*self.lines, line][-KEPT:]
                self.told(line)

    async def send(self, field):
        """Writes the next line in the chat. False when the field takes none."""
        if not await self.press("chat_field", field["ref"], self.outbox[0]):
            return False
        self.outbox.pop(0)
        self.since = None
        with contextlib.suppress(Error):
            node = self.room.find(await self.look(), "chat_send")
            if not (node and await self.press("chat_send", node["ref"])):
                await self.page.keyboard.press("Enter")
        return True

    async def last_lines(self):
        """Writes what still waits for the chat before he goes, such as why he does."""
        until = self.clock() + LAST_S
        while self.outbox and self.been and self.clock() < until:
            tree = await self.look()
            field = self.room.find(tree, "chat_field")
            if field:
                await self.send(field)
            else:
                await self.unfold(tree, "chat_open")
                await asyncio.sleep(SOON_S)

    async def go(self, tree, why="he"):
        """Leaves by the button, so that the others see him go, and ends the seat."""
        with contextlib.suppress(Error, Over):
            for key in ("leave", "leave_sure"):
                node = self.room.find(await self.look(), key)
                if node:
                    await self.press(key, node["ref"])
                    await asyncio.sleep(SOON_S)
        raise Over("ended", why)

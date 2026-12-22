"""The owner at the wheel: the page as a stream of pictures, and his taps and typing on it.

He takes over a page to sign in or to show a site that he is a person. While he has it Diablo neither reads nor touches it.
What he types goes straight to the page and is not kept, logged or answered.
"""

import asyncio
import contextlib
import json
import re
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import Error
from publicsuffixlist import PublicSuffixList

from . import acts
from .kept import write

LEAST, MOST = {"width": 320, "height": 400}, {"width": 1600, "height": 1200}
QUALITY = 65
AGAIN_S = 4
LEFT_S, STILL_S = 90, 600
LOOKS_S = 0.7
TEXT_CHARS = 2000
KEYS = {"Enter", "Escape", "Tab", "Backspace", "Delete", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"}
BOUNDARY = b"frame"
MEDIA = "multipart/x-mixed-replace; boundary=frame"
SUFFIXES = PublicSuffixList()
WALLS = re.compile(r"(google\.com|recaptcha\.net)/recaptcha/(api2|enterprise)/(anchor|bframe)|hcaptcha\.com/|challenges\.cloudflare\.com/|captcha-delivery\.com/|arkoselabs\.com/|funcaptcha\.com/", re.I)
WALL_TITLES = re.compile(r"^(just a moment|attention required|access denied|are you (a )?human|er du et menneske|vent venligst|pardon our interruption|robot check|security check)", re.I)
WRITES = """() => {
  const mark = root => { for (const each of root.querySelectorAll('*')) { if (each.type === 'password' && each.tagName === 'INPUT') each.setAttribute('data-was-secret', ''); if (each.shadowRoot) mark(each.shadowRoot); } };
  mark(document);
  let at = document.activeElement;
  while (at && at.shadowRoot && at.shadowRoot.activeElement) at = at.shadowRoot.activeElement;
  const none = {writes: '', field: '', inside: Boolean(at) && at.tagName === 'IFRAME'};
  if (!at || !(at.isContentEditable || at.tagName === 'TEXTAREA' || at.tagName === 'INPUT' && !['button', 'submit', 'checkbox', 'radio', 'image', 'reset', 'file', 'range', 'color'].includes(at.type))) return none;
  const kept = window.__fieldNames = window.__fieldNames || new WeakMap();
  if (!kept.has(at)) kept.set(at, Math.random().toString(36).slice(2, 10));
  return {writes: at.type === 'password' ? 'secret' : 'text', field: kept.get(at), inside: false};
}"""


def site_of(host):
    """The site a host belongs to: example.com for login.example.com, example.co.uk for www.example.co.uk. Where
    everybody can have a page under one name, as at github.io, each of those is a site of its own."""
    host = str(host or "").lower().strip(".")
    return host if host.replace(".", "").isdigit() else SUFFIXES.privatesuffix(host) or host


async def wall(page):
    """What stands in the way on a page: "captcha" when it wants a person, "login" when it has a field for a password."""
    try:
        if WALL_TITLES.search((await page.title()).strip()):
            return "captcha"
        for frame in page.frames:
            if WALLS.search(frame.url) and frame is not page.main_frame:
                element = await frame.frame_element()
                box = await element.bounding_box()
                if box and box["width"] * box["height"] > 4000 and await element.is_visible() and not await passed(frame):
                    return "captcha"
        for frame in page.frames[:8]:
            if await frame.locator("input[type=password]:visible").count():
                return "login"
    except Error:
        pass
    return ""


async def passed(frame):
    """Whether a box to tick is ticked already."""
    with contextlib.suppress(Error):
        return bool(await frame.locator("[aria-checked=true]").count())
    return False


class Signed:
    """The sites he signed in to, by when he did and when they were last used. Never a name or a password."""

    def __init__(self, home, name="signed"):
        self.path = Path(home) / f"{name}.json"

    def every(self):
        try:
            found = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def write(self, held):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        write(self.path, held)

    def add(self, site):
        now = time.time()
        self.write({**self.every(), site: {"since": now, "used": now}})

    def used(self, address):
        site, held = site_of(urlsplit(address).hostname), self.every()
        if site in held and time.time() - held[site]["used"] > 60:
            held[site]["used"] = time.time()
            self.write(held)

    def drop(self, site):
        held = self.every()
        if held.pop(site, None) is not None:
            self.write(held)


class Wheel:
    """One page in his hands. `size` is the page's, so a phone gets it as a phone would. `hold` names this taking over: a screen that lost
    the page to another one still has the old name, and nothing it does counts. `entered` hears of a site he signed in to."""

    def __init__(self, tab, entered=lambda site: None, clock=time.monotonic):
        self.tab, self.entered, self.clock = tab, entered, clock
        self.hold = secrets.token_hex(8)
        self.seen = self.touched = clock()
        self.frame = None
        self.count = self.told = 0
        self.fresh = asyncio.Condition()
        self.shown = None
        self.dialog = None
        self.writes, self.size, self.usual = "", dict(MOST), dict(MOST)
        self.typed, self.sent, self.inside = set(), set(), 0

    @property
    def left(self):
        """Whether he went away without saying so, or left the page open and did nothing on it for long."""
        now = self.clock()
        return now - self.seen > LEFT_S or now - self.touched > STILL_S

    async def start(self, width, height, usual):
        self.usual = usual
        self.size = {"width": min(max(int(width or usual["width"]), LEAST["width"]), MOST["width"]), "height": min(max(int(height or usual["height"]), LEAST["height"]), MOST["height"])}
        self.tab.answer = self.asked
        await self.follow()

    async def follow(self):
        """Shows the page that is on top now, which is another one after a window opened or closed."""
        page = self.tab.page
        if page is self.shown or page.is_closed():
            return
        await self.unfollow()
        self.shown = page
        page.on("request", self.saw)
        await page.set_viewport_size(self.size)
        await page.screencast.start(on_frame=self.drawn, quality=QUALITY, size=self.size)

    async def unfollow(self):
        page, self.shown = self.shown, None
        if page is not None:
            page.remove_listener("request", self.saw)
        if page is not None and not page.is_closed():
            with contextlib.suppress(Error):
                await page.screencast.stop()

    def saw(self, request):
        """A password that was typed and then sent somewhere may have let him in."""
        if self.typed and request.method not in acts.READS and not acts.noise(request):
            self.sent |= self.typed
            self.typed.clear()

    async def drawn(self, frame):
        async with self.fresh:
            self.frame = frame["data"]
            self.count += 1
            self.fresh.notify_all()

    async def asked(self, dialog):
        """The site's own question waits for his answer."""
        if dialog.type == "beforeunload":
            return await dialog.accept()
        self.dialog = dialog

    async def frames(self):
        """The pictures as they come, the last one again when nothing moved, so the way there stays open. Between them what the page is like
        when that changed, since a site asks or moves on when it wants to. Ends when the page is gone or no longer his."""
        last, before, looked, drew = -1, None, 0.0, 0.0
        while self.tab.wheel is self and not self.tab.page.is_closed() and not self.left:
            self.seen = self.clock()
            with contextlib.suppress(Error):
                await self.follow()
            async with self.fresh:
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self.fresh.wait_for(lambda: self.count != last), LOOKS_S)
                fresh, last, frame = self.count != last, self.count, self.frame
            if frame and (fresh or self.clock() - drew > AGAIN_S):
                drew = self.clock()
                yield part("image/jpeg", frame)
            if self.clock() - looked > LOOKS_S and self.tab.wheel is self:
                found = await self.state()
                looked = self.clock()
                if {**found, "n": 0} != before:
                    before = {**found, "n": 0}
                    yield part("application/json", json.dumps(found).encode())

    async def touch(self, said):
        """One thing he did. `x` and `y` are parts of the width and the height. What the site did not answer is seen on the page."""
        self.seen = self.touched = self.clock()
        page, do, text = self.tab.page, str(said.get("do") or ""), str(said.get("text") or "")
        x, y = (min(max(float(said.get(each) or 0), 0), 1) * self.size[side] for each, side in (("x", "width"), ("y", "height")))
        if self.dialog is not None:
            if do == "answer":
                dialog, self.dialog = self.dialog, None
                await self.unless_asked(dialog.accept(text) if said.get("yes") else dialog.dismiss())
            return await self.state()
        if do == "type" and self.writes == "secret":
            self.typed.add(site_of(urlsplit(page.url).hostname))
        try:
            if do == "tap":
                await self.unless_asked(page.mouse.click(x, y))
            elif do == "scroll":
                await self.unless_asked(page.mouse.move(x, y))
                await self.unless_asked(page.mouse.wheel(float(said.get("dx") or 0), float(said.get("dy") or 0)))
            elif do == "type":
                await self.unless_asked(page.keyboard.insert_text(text[:TEXT_CHARS]))
            elif do == "key" and text in KEYS:
                await self.unless_asked(page.keyboard.press(text))
            elif do == "back":
                self.typed.clear()
                self.sent.clear()
                await self.unless_asked(page.go_back(wait_until="commit", timeout=10000))
            elif do == "reload":
                await self.unless_asked(page.reload(wait_until="commit", timeout=20000))
        except Error:
            if self.tab.page.is_closed():
                raise
        await asyncio.sleep(0.05)
        await self.follow()
        return await self.state()

    async def unless_asked(self, work):
        """A press whose page asks something ends only once that is answered, so nobody waits for it."""
        task = asyncio.ensure_future(work)
        try:
            while not task.done() and self.dialog is None:
                await asyncio.wait({task}, timeout=0.05)
        except asyncio.CancelledError:
            task.cancel()
            raise
        if task.done():
            task.result()
        else:
            task.add_done_callback(lambda done: done.cancelled() or done.exception())

    async def state(self):
        """What the page is like now. `n` tells the newer of two, and `field` names the one his typing lands in."""
        page = self.tab.page
        self.told += 1
        out = {"address": page.url, "title": "", "writes": "", "field": "", "dialog": None, "hold": self.hold, "n": self.told, **self.size}
        with contextlib.suppress(Error, asyncio.TimeoutError):
            looks = True
            for frame in page.frames[:12]:
                if self.dialog is not None:
                    break
                found = await self.unless_shown(frame.evaluate(WRITES))
                if found and looks:
                    looks = found.pop("inside") if frame is page.main_frame else not found.pop("inside") and not found["writes"]
                    out.update(found)
            if self.dialog is None:
                out["title"] = str(await self.unless_shown(page.title()) or "")[:200]
        if self.dialog is not None:
            return {**out, "writes": "", "field": "", "dialog": {"text": self.dialog.message[:500], "kind": self.dialog.type}}
        self.writes = out["writes"]
        await self.notice()
        return out

    async def unless_shown(self, work):
        """What a page answers, or nothing when it asks him something first or takes too long."""
        task = asyncio.ensure_future(work)
        until = self.clock() + 2
        while not task.done() and self.dialog is None and self.clock() < until:
            await asyncio.wait({task}, timeout=0.05)
        if task.done():
            return task.result()
        task.cancel()
        task.add_done_callback(lambda done: done.cancelled() or done.exception())
        return None

    async def notice(self, last=False):
        """Sees that he got in: a password he typed was sent, and twice in a row the page that is there has no field for one."""
        if not self.sent or self.dialog is not None:
            return
        with contextlib.suppress(Error):
            page, host = self.tab.page, urlsplit(self.tab.page.url).hostname
            ready = host and await self.unless_shown(page.evaluate("document.readyState === 'complete'"))
            self.inside = self.inside + 1 if ready and not await wall(page) else 0
            if self.inside > 1 or last and self.inside:
                for site in self.sent | {site_of(host)}:
                    self.entered(site)
                self.sent.clear()
                self.inside = 0

    async def end(self):
        """He is done: the page is Diablo's again, at its usual size."""
        self.tab.answer = None
        if self.dialog is not None:
            dialog, self.dialog = self.dialog, None
            with contextlib.suppress(Error):
                await dialog.dismiss()
        await self.state()
        await self.notice(last=True)
        await self.unfollow()
        for page in self.tab.pages:
            with contextlib.suppress(Error):
                await page.set_viewport_size(self.usual)
        async with self.fresh:
            self.fresh.notify_all()


def part(kind, body):
    return b"--" + BOUNDARY + b"\r\nContent-Type: " + kind.encode() + b"\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body + b"\r\n"

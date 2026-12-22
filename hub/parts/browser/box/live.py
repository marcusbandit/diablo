"""The owner at the wheel: the page as a stream of pictures, and his taps and typing on it.

He takes over a page to sign in or to show a site that he is a person. While he has it Diablo neither reads nor touches it.
What he types goes straight to the page and is not kept, logged or answered.
"""

import asyncio
import contextlib
import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import Error

from .kept import write

LEAST, MOST = {"width": 320, "height": 400}, {"width": 1600, "height": 1200}
QUALITY = 65
AGAIN_S = 4
LEFT_S = 90
TEXT_CHARS = 2000
KEYS = {"Enter", "Escape", "Tab", "Backspace", "Delete", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"}
BOUNDARY = b"frame"
MEDIA = "multipart/x-mixed-replace; boundary=frame"
SECOND_LEVEL = {"co", "com", "net", "org", "gov", "ac", "edu", "or", "ne", "gob", "gouv"}
WALLS = re.compile(r"(google\.com|recaptcha\.net)/recaptcha/(api2|enterprise)/(anchor|bframe)|hcaptcha\.com/|challenges\.cloudflare\.com/|captcha-delivery\.com/|arkoselabs\.com/|funcaptcha\.com/", re.I)
WALL_TITLES = re.compile(r"^(just a moment|attention required|access denied|are you (a )?human|er du et menneske|vent venligst|pardon our interruption|robot check|security check)", re.I)
WRITES = """() => { const at = document.activeElement; if (!at) return '';
  if (at.isContentEditable || at.tagName === 'TEXTAREA') return 'text';
  if (at.tagName !== 'INPUT' || ['button', 'submit', 'checkbox', 'radio', 'image', 'reset', 'file', 'range', 'color'].includes(at.type)) return '';
  return at.type === 'password' ? 'secret' : 'text'; }"""


def site_of(host):
    """The site a host belongs to: example.com for login.example.com, example.co.uk for www.example.co.uk."""
    parts = str(host or "").lower().strip(".").split(".")
    if len(parts) <= 2 or parts[-1].isdigit():
        return ".".join(parts)
    return ".".join(parts[-3:] if parts[-2] in SECOND_LEVEL and len(parts[-1]) == 2 else parts[-2:])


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

    def __init__(self, home):
        self.path = Path(home) / "signed.json"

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
    """One page in his hands. `size` is the page's, so a phone gets it as a phone would."""

    def __init__(self, tab, clock=time.monotonic):
        self.tab, self.clock = tab, clock
        self.seen = clock()
        self.frame = None
        self.count = 0
        self.fresh = asyncio.Condition()
        self.shown = None
        self.dialog = None
        self.wall = ""

    @property
    def left(self):
        """Whether he went away without saying so."""
        return self.clock() - self.seen > LEFT_S

    async def start(self, width, height, usual):
        self.usual = usual
        self.size = {"width": min(max(int(width or usual["width"]), LEAST["width"]), MOST["width"]), "height": min(max(int(height or usual["height"]), LEAST["height"]), MOST["height"])}
        self.wall = await wall(self.tab.page)
        self.tab.answer = self.asked
        await self.follow()

    async def follow(self):
        """Shows the page that is on top now, which is another one after a window opened or closed."""
        page = self.tab.page
        if page is self.shown or page.is_closed():
            return
        await self.unfollow()
        self.shown = page
        await page.set_viewport_size(self.size)
        await page.screencast.start(on_frame=self.drawn, quality=QUALITY, size=self.size)

    async def unfollow(self):
        page, self.shown = self.shown, None
        if page is not None and not page.is_closed():
            with contextlib.suppress(Error):
                await page.screencast.stop()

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
        """The pictures as they come, the last one again when nothing moved, so the way there stays open."""
        last = -1
        while self.tab.wheel is self:
            self.seen = self.clock()
            with contextlib.suppress(Error):
                await self.follow()
            async with self.fresh:
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self.fresh.wait_for(lambda: self.count != last), AGAIN_S)
                last, frame = self.count, self.frame
            if frame:
                yield b"--" + BOUNDARY + b"\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n"

    async def touch(self, said):
        """One thing he did. `x` and `y` are parts of the width and the height."""
        self.seen = self.clock()
        page, do = self.tab.page, str(said.get("do") or "")
        x, y = (min(max(float(said.get(each) or 0), 0), 1) * self.size[side] for each, side in (("x", "width"), ("y", "height")))
        if self.dialog is not None:
            if do == "answer":
                dialog, self.dialog = self.dialog, None
                await (dialog.accept(str(said.get("text") or "")) if said.get("yes") else dialog.dismiss())
            return await self.state()
        if do == "tap":
            await self.unless_asked(page.mouse.click(x, y))
        elif do == "scroll":
            await page.mouse.move(x, y)
            await page.mouse.wheel(float(said.get("dx") or 0), float(said.get("dy") or 0))
        elif do == "type":
            await page.keyboard.insert_text(str(said.get("text") or "")[:TEXT_CHARS])
        elif do == "key" and said.get("text") in KEYS:
            await self.unless_asked(page.keyboard.press(said["text"]))
        elif do == "back":
            await page.go_back(wait_until="commit", timeout=10000)
        elif do == "reload":
            await page.reload(wait_until="commit", timeout=20000)
        await asyncio.sleep(0.05)
        await self.follow()
        return await self.state()

    async def unless_asked(self, work):
        """A press whose page asks something ends only once that is answered, so nobody waits for it."""
        task = asyncio.ensure_future(work)
        while not task.done() and self.dialog is None:
            await asyncio.wait({task}, timeout=0.05)
        if task.done():
            task.result()
        else:
            task.add_done_callback(lambda done: done.cancelled() or done.exception())

    async def state(self):
        page = self.tab.page
        out = {"address": page.url, "title": "", "writes": "", "dialog": None, **self.size}
        if self.dialog is not None:
            return {**out, "dialog": {"text": self.dialog.message[:500], "kind": self.dialog.type}}
        with contextlib.suppress(Error, asyncio.TimeoutError):
            out["title"] = (await asyncio.wait_for(page.title(), 2))[:200]
            for frame in page.frames[:12]:
                out["writes"] = out["writes"] or await asyncio.wait_for(frame.evaluate(WRITES), 2)
        return out

    async def end(self):
        """He is done: the page is Diablo's again, at its usual size."""
        self.tab.answer = None
        if self.dialog is not None:
            with contextlib.suppress(Error):
                await self.dialog.dismiss()
        await self.unfollow()
        with contextlib.suppress(Error):
            await self.tab.page.set_viewport_size(self.usual)
        async with self.fresh:
            self.fresh.notify_all()

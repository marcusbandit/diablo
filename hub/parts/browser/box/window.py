"""The browser itself: an ordinary Chrome in its sandbox, driven by Playwright, with one profile of its own.

Every conversation has a page of its own in it, and the oldest one closes when there are more than PAGES. Cookies
that a site only gives until the browser closes are kept beside the profile, since this browser closes whenever nobody uses
it and he would be signed out each time.
"""

import asyncio
import contextlib
import json
import logging
import os
import shutil
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import Error, TimeoutError as Slow, async_playwright

from . import page as reading
from .outside import Refused, WayOut

log = logging.getLogger("diablo.browser")

HERE = Path(__file__).resolve().parent
PROGRAMS = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
PORT = 3128
PAGES = 3
SIZE = {"width": 1280, "height": 900}
OPEN_S, SETTLE_S, QUIET_S = 25, 5, 1.5
SNAPSHOT_S = 12
PICTURE_QUALITY = 70
WHOLE_PIXELS = 6000
ADDRESS_CHARS = 2000
FLAGS = ["--disable-quic", "--disable-dev-shm-usage", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--renderer-process-limit=3",
         "--disable-background-networking", "--disable-component-update", "--disable-sync", "--no-first-run", "--disable-features=Translate,OptimizationHints,MediaRouter,AutofillServerCommunication"]
PREFERENCES = {"https_only_mode_enabled": False, "https_first_balanced_mode_enabled": False, "credentials_enable_service": False, "credentials_enable_autosignin": False,
               "profile": {"password_manager_enabled": False}, "autofill": {"profile_enabled": False, "credit_card_enabled": False}}
SECRET = """field => {
  const about = (field.getAttribute('autocomplete') || '').toLowerCase();
  return field.type === 'password' || /(^|\\s)(cc-|one-time-code|current-password|new-password)/.test(about + ' ');
}"""
SECRETS = "input[type=password], input[autocomplete*='cc-'], input[autocomplete*='one-time-code'], input[autocomplete*='password']"


class Trouble(Exception):
    """Something he can be told. `code` names it (hub/parts/browser/words.py)."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code, self.detail = code, detail


def program():
    return next((found for name in PROGRAMS if (found := shutil.which(name))), "")


def prefer(profile):
    """Sets what the browser must keep to, before it starts: an old site without https opens after https was tried, and
    Chrome itself keeps and fills no password, name or card."""
    path = profile / "Default" / "Preferences"
    try:
        held = json.loads(path.read_text())
    except (OSError, ValueError):
        held = {}
    for key, value in PREFERENCES.items():
        held[key] = {**(held.get(key) or {}), **value} if isinstance(value, dict) else value
    path.parent.mkdir(exist_ok=True, mode=0o700)
    path.write_text(json.dumps(held))


class Tab:
    def __init__(self, page):
        self.page = page
        self.used = time.monotonic()
        self.lock = asyncio.Lock()
        self.status = 0


class Window:
    def __init__(self, home, way_out=None, trust_any=False):
        self.home = Path(home)
        self.way_out = way_out or WayOut()
        self.trust_any = trust_any
        self.playwright = self.context = None
        self.tabs = {}
        self.turn = asyncio.Lock()

    @property
    def running(self):
        return self.context is not None

    async def start(self):
        async with self.turn:
            if self.context is not None:
                return
            await self._end()
            found = program()
            if not found:
                raise Trouble("no_program")
            if not shutil.which("bwrap"):
                raise Trouble("no_sandbox")
            profile, run = self.home / "profile", self.home / "run"
            for each in (self.home, profile, run):
                each.mkdir(parents=True, exist_ok=True, mode=0o700)
            for left in profile.glob("Singleton*"):
                left.unlink(missing_ok=True)
            await asyncio.to_thread(prefer, profile)
            await self.way_out.start(str(run / "proxy.sock"))
            self.playwright = await async_playwright().start()
            try:
                context = await self.playwright.chromium.launch_persistent_context(
                    str(profile), executable_path=str(HERE / "outfit.sh"), headless=True, chromium_sandbox=True, viewport=SIZE, args=FLAGS,
                    proxy={"server": f"http://127.0.0.1:{PORT}", "bypass": "<-loopback>"}, accept_downloads=False, ignore_https_errors=self.trust_any,
                    env={**os.environ, "DIABLO_BROWSER_PROFILE": str(profile), "DIABLO_BROWSER_RUN": str(run), "DIABLO_BROWSER_PORT": str(PORT),
                         "DIABLO_BROWSER_PROGRAM": found}, timeout=30000)
            except Error as error:
                log.error("the browser did not start: %s", str(error)[-1500:])
                await self._end()
                raise Trouble("no_start") from None
            context.on("close", lambda *_: self._gone())
            with contextlib.suppress(OSError, ValueError, Error):
                await context.add_cookies(json.loads((self.home / "cookies.json").read_text()))
            self.context = context

    def _gone(self):
        self.context = None
        self.tabs = {}

    async def _end(self):
        playwright, self.playwright = self.playwright, None
        if playwright:
            await playwright.stop()
        await self.way_out.stop()

    async def keep(self):
        """Writes down the cookies that would end with the browser."""
        if self.context is None:
            return
        with contextlib.suppress(Error):
            kept = [each for each in await self.context.cookies() if each.get("expires", -1) == -1]
            target = self.home / "cookies.json"
            temp = target.with_suffix(".tmp")
            temp.unlink(missing_ok=True)
            with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
                json.dump(kept, handle)
            temp.replace(target)

    async def stop(self):
        async with self.turn:
            context = self.context
            if context is not None:
                await self.keep()
                with contextlib.suppress(Error):
                    await context.close()
            self._gone()
            await self._end()

    async def tab(self, who, new=False):
        """The page of a conversation. Raises Trouble when it has none and none is to be made."""
        held = self.tabs.get(who)
        if held is not None and held.page.is_closed():
            self.tabs.pop(who, None)
            held = None
        if held is None:
            if not new:
                raise Trouble("nothing_open")
            await self.start()
            idle = sorted((each for each in self.tabs.items() if not each[1].lock.locked()), key=lambda each: each[1].used)
            for name, each in idle[:max(0, len(self.tabs) - PAGES + 1)]:
                self.tabs.pop(name, None)
                with contextlib.suppress(Error):
                    await each.page.close()
            try:
                held = self.tabs[who] = Tab(await self.context.new_page())
            except (Error, AttributeError):
                raise Trouble("stopped") from None
            held.page.set_default_timeout(OPEN_S * 1000)
        held.used = time.monotonic()
        return held

    async def allowed(self, address):
        """An address he may open, whole. Raises Trouble."""
        address = str(address or "").strip()
        if address and "://" not in address:
            address = f"https://{address}"
        try:
            found = urlsplit(address)
            port = found.port or (443 if found.scheme == "https" else 80)
        except ValueError:
            raise Trouble("address") from None
        if found.scheme not in ("http", "https") or not found.hostname or found.username or found.password or len(address) > ADDRESS_CHARS or not address.isprintable():
            raise Trouble("address")
        try:
            known = await self.way_out.address(found.hostname, port)
        except Refused:
            raise Trouble("private") from None
        if known is None:
            raise Trouble("nowhere", found.hostname)
        return address

    async def open(self, who, address):
        address = await self.allowed(address)
        tab = await self.tab(who, new=True)
        async with tab.lock:
            await self.go(tab, address)
            await self.settle(tab)
            return await self.read(tab)

    async def go(self, tab, address):
        """Takes a page to an address. From an error page Chrome starts the way there a second time, when https did not answer,
        and Playwright gives up on the first: then the second is waited for."""
        page = tab.page
        try:
            answer = await page.goto(address, wait_until="commit", timeout=OPEN_S * 1000)
            tab.status = answer.status if answer else 0
        except Slow:
            raise Trouble("slow") from None
        except Error as error:
            if "interrupted by another navigation" not in str(error):
                raise Trouble(*why(error)) from None
            try:
                await page.wait_for_url(lambda url: url.startswith(("http://", "https://")), wait_until="domcontentloaded", timeout=OPEN_S * 1000)
                tab.status = int(await page.evaluate("(performance.getEntriesByType('navigation')[0] || {}).responseStatus || 0"))
            except Slow:
                raise Trouble("away") from None
            except Error as again:
                raise Trouble(*why(again)) from None

    async def settle(self, tab):
        """Waits until the page has its content, and no longer than a moment for the rest."""
        for state, seconds in (("domcontentloaded", OPEN_S), ("load", SETTLE_S), ("networkidle", QUIET_S)):
            with contextlib.suppress(Error):
                await tab.page.wait_for_load_state(state, timeout=seconds * 1000)

    async def read(self, tab, part=1, find=""):
        page = tab.page
        try:
            tree = await page.aria_snapshot_json(mode="ai", timeout=SNAPSHOT_S * 1000)
            secret = [ref for ref in reading.fields(tree) if await self.secret(page, ref)]
            title, address = await page.title(), page.url
        except Slow:
            raise Trouble("slow") from None
        except Error:
            raise Trouble("stopped" if page.is_closed() else "crashed") from None
        found = reading.lines(tree, address, secret)
        about = {"address": address, "title": reading.words(title)[:200], "status": tab.status}
        if find:
            text, hits = reading.finds(found, find)
            return {**about, "text": text, "hits": hits}
        pieces = reading.parts(found)
        part = min(max(int(part), 1), len(pieces))
        return {**about, "text": pieces[part - 1], "part": part, "parts": len(pieces)}

    async def secret(self, page, ref):
        """Whether a field holds something he never gets to read. One that cannot be asked counts as one."""
        try:
            return await page.locator(f"aria-ref={ref}").evaluate(SECRET, timeout=2000)
        except Error:
            return True

    async def look(self, tab, whole=False):
        """The page as a picture, with a box over every field that holds a secret."""
        page = tab.page
        try:
            masks = [frame.locator(SECRETS) for frame in page.frames]
            clip = {}
            if whole:
                height = min(await page.evaluate("document.documentElement.scrollHeight"), WHOLE_PIXELS)
                clip = {"full_page": True, "clip": {"x": 0, "y": 0, "width": SIZE["width"], "height": max(height, 1)}}
            return await page.screenshot(type="jpeg", quality=PICTURE_QUALITY, mask=masks, animations="disabled", timeout=SNAPSHOT_S * 1000, **clip)
        except Slow:
            raise Trouble("slow") from None
        except Error:
            raise Trouble("stopped" if page.is_closed() else "crashed") from None

    async def close(self, who):
        held = self.tabs.pop(who, None)
        if held:
            with contextlib.suppress(Error):
                await held.page.close()
            await self.keep()


def why(error):
    text = str(error)
    if "ERR_TUNNEL_CONNECTION_FAILED" in text or "ERR_HTTP_RESPONSE_CODE_FAILURE" in text or "ERR_EMPTY_RESPONSE" in text or "ERR_CONNECTION" in text:
        return "away", ""
    if "ERR_CERT" in text or "ERR_SSL" in text:
        return "unsafe", ""
    if "ERR_ABORTED" in text or "Download is starting" in text:
        return "file", ""
    if "Target page, context or browser has been closed" in text or "crashed" in text.lower():
        return "stopped", ""
    log.info("a page did not open: %s", text.splitlines()[0][:200])
    return "away", ""

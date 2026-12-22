"""The browser itself: an ordinary Chrome in its sandbox, driven by Playwright, with one profile of its own.

Every conversation has a page of its own in it, and the oldest one closes when there are more than PAGES. Cookies
that a site only gives until the browser closes are kept beside the profile, since this browser closes whenever nobody uses
it and he would be signed out each time.
"""

import asyncio
import contextlib
import contextvars
import json
import logging
import os
import shutil
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import Error, TimeoutError as Slow, async_playwright

from . import acts, live, page as reading, shop, till, vault
from .kept import write
from .outside import Refused, WayOut

log = logging.getLogger("diablo.browser")

HERE = Path(__file__).resolve().parent
PROGRAMS = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
PORT = 3128
PAGES, POPUPS = 3, 2
SIZE = {"width": 1280, "height": 900}
OPEN_S, SETTLE_S, QUIET_S = 25, 5, 1.5
SNAPSHOT_S, READ_S = 12, 25
ACT_S, BUY_S = 60, 110
TOUCH_S = 30
SITES, HOSTS = 400, 60
WAIT_S = 3600
PICTURE_QUALITY = 70
WHOLE_PIXELS = 6000
ADDRESS_CHARS = 2000
FLAGS = ["--disable-quic", "--disable-dev-shm-usage", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--renderer-process-limit=3",
         "--disable-background-networking", "--disable-component-update", "--disable-sync", "--no-first-run", "--disk-cache-size=48000000", "--disable-features=Translate,OptimizationHints,MediaRouter,AutofillServerCommunication"]
IN_MEMORY = ("Sessions", "Sessions_Encrypted", "Cache")
PREFERENCES = {"https_only_mode_enabled": False, "https_first_balanced_mode_enabled": False, "credentials_enable_service": False, "credentials_enable_autosignin": False,
               "profile": {"password_manager_enabled": False}, "autofill": {"profile_enabled": False, "credit_card_enabled": False}}
SECRETS = "input[type=password], [data-was-secret], input:is([name*=passw i], [id*=passw i], [name*=passcode i], [id*=passcode i], [name*=adgangskode i], [id*=adgangskode i], [name*=kodeord i], [id*=kodeord i], [name*=pwd i], [id*=pwd i], [name*=cvc i], [id*=cvc i], [name*=cvv i], [id*=cvv i]):not([type=checkbox], [type=submit], [type=button], [type=hidden]), [autocomplete*='cc-' i], [autocomplete*='one-time-code' i], [autocomplete*='current-password' i], [autocomplete*='new-password' i]"


class Trouble(Exception):
    """Something he can be told. `code` names it (hub/parts/browser/words.py)."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code, self.detail = code, detail


def program():
    return next((found for name in PROGRAMS if (found := shutil.which(name))), "")


def forget_typed(profile):
    """Takes away what Chrome wrote down of the pages it had open and where it was, with all that was typed into them. outfit.sh keeps the new
    of it in memory, on top of these folders."""
    for name in ("History", "History-journal", "Favicons", "Favicons-journal", *IN_MEMORY):
        path = profile / "Default" / name
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
        if name in IN_MEMORY:
            path.mkdir(mode=0o700)
        if name == "Favicons":
            path.symlink_to("/tmp/Favicons")


def prefer(profile):
    """Sets what the browser must keep to, before it starts: an old site without https opens after https was tried, and
    Chrome itself keeps and fills no password, name or card."""
    path = profile / "Default" / "Preferences"
    for each in (path.parent, path):
        if each.is_symlink():
            each.unlink()
    try:
        held = json.loads(path.read_text())
    except (OSError, ValueError):
        held = {}
    for key, value in PREFERENCES.items():
        held[key] = {**(held.get(key) or {}), **value} if isinstance(value, dict) else value
    path.parent.mkdir(exist_ok=True, mode=0o700)
    write(path, held)


class Tab:
    """The page of one conversation. A page that opens another hands its place to it until that one closes. `opening` until it was opened
    once, so that no other conversation takes its place before."""

    def __init__(self, page, context):
        self.page = page
        self.guard, self.acted, self.listening = acts.Guard(self, context), False, set()
        self.opening = True
        self.under = []
        self.used = time.monotonic()
        self.waits = 0.0
        self.lock = asyncio.Lock()
        self.status = 0
        self.answer = None
        self.wheel = None
        self.shop, self.before, self.links, self.pressed, self.due = "", set(), set(), False, None
        self.watch(page)

    def watch(self, page):
        page.set_default_timeout(OPEN_S * 1000)
        page.on("popup", self.opened)
        page.on("dialog", self.asked)
        page.on("close", self.closed)

    def opened(self, page):
        """Takes a page this one opened in its place. One too many is left to the window, which closes it."""
        if len(self.under) >= POPUPS:
            return
        self.under.append(self.page)
        self.page, self.status = page, 0
        self.watch(page)
        work = asyncio.ensure_future(self.guard.listen(page))
        self.listening.add(work)
        work.add_done_callback(self.listening.discard)

    def closed(self, page):
        self.under = [each for each in self.under if each is not page]
        if page is self.page and self.under:
            self.page = self.under.pop()

    async def asked(self, dialog):
        """A question of the site itself. Nobody saw it unless a step says so (acts.py), so the answer is no."""
        with contextlib.suppress(Error):
            if self.answer:
                await self.answer(dialog)
            elif dialog.type == "beforeunload":
                await dialog.accept()
            else:
                await dialog.dismiss()

    @contextlib.contextmanager
    def answering(self, answer):
        """The browser tells of a question from outside of the request that waits for it, which has the key to what he saved (sealed.py)."""
        here = contextvars.copy_context()
        self.answer = lambda dialog: asyncio.create_task(answer(dialog), context=here)
        try:
            yield
        finally:
            self.answer = None

    @property
    def pages(self):
        return [self.page, *self.under]

    async def end(self):
        pages, self.under, self.wheel = self.pages, [], None
        await self.guard.off()
        for page in pages:
            with contextlib.suppress(Error, TimeoutError):
                await asyncio.wait_for(page.close(), SETTLE_S)


class Window:
    def __init__(self, home, way_out=None, trust_any=False, plain=False):
        self.home = Path(home)
        self.way_out = way_out or WayOut()
        self.trust_any = trust_any
        self.signed, self.been = live.Signed(self.home), live.Signed(self.home, "hosts")
        self.hosts = self.been.every()
        self.vault = vault.Vault(self.home)
        self.plain = plain
        self.playwright = self.context = None
        self.tabs = {}
        self.turn, self.making = asyncio.Lock(), asyncio.Lock()
        self.strays = set()
        self.own = None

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
            await asyncio.to_thread(forget_typed, profile)
            await self.way_out.start(str(run / "proxy.sock"))
            self.playwright = await async_playwright().start()
            try:
                context = await self.playwright.chromium.launch_persistent_context(
                    str(profile), executable_path=str(HERE / "outfit.sh"), headless=True, chromium_sandbox=True, viewport=SIZE, args=FLAGS, service_workers="block",
                    proxy={"server": f"http://127.0.0.1:{PORT}", "bypass": "<-loopback>"}, accept_downloads=False, ignore_https_errors=self.trust_any,
                    env={**os.environ, "DIABLO_BROWSER_PROFILE": str(profile), "DIABLO_BROWSER_RUN": str(run), "DIABLO_BROWSER_PORT": str(PORT),
                         "DIABLO_BROWSER_PROGRAM": found}, timeout=30000)
            except Error as error:
                log.error("the browser did not start: %s", str(error)[-1500:])
                await self._end()
                raise Trouble("no_start") from None
            context.on("close", lambda *_: self._gone())
            context.on("page", self.came)
            await context.add_init_script("delete globalThis.SharedWorker")
            with contextlib.suppress(OSError, ValueError, Error):
                await context.add_cookies(json.loads((self.home / "cookies.json").read_text()))
            self.context = context

    def _gone(self):
        self.context = None
        self.tabs = {}

    async def _end(self):
        playwright, self.playwright = self.playwright, None
        if playwright:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(playwright.stop(), SETTLE_S)
        await self.way_out.stop()

    async def keep(self):
        """Writes down the cookies that would end with the browser."""
        if self.context is None:
            return
        with contextlib.suppress(Error):
            write(self.home / "cookies.json", [each for each in await self.context.cookies() if each.get("expires", -1) == -1])
            self.been.write(dict(list(self.hosts.items())[-SITES:]))

    def visited(self, frame):
        """Remembers every host of a site, since what a page stored under one of them must go too when he forgets the site."""
        found = urlsplit(frame.url)
        if found.scheme in ("http", "https") and found.hostname:
            site = live.site_of(found.hostname)
            hosts = self.hosts.pop(site, [])
            self.hosts[site] = [*[each for each in hosts if each != found.hostname], found.hostname][-HOSTS:]

    async def stop(self):
        async with self.turn:
            context = self.context
            if context is not None:
                for tab in list(self.tabs.values()):
                    with contextlib.suppress(Error, Trouble):
                        await self.give_back(tab)
                await self.keep()
                with contextlib.suppress(Error):
                    await context.close()
            self._gone()
            await self._end()

    def came(self, page):
        """Closes a page no conversation has, such as the windows an advertisement opens."""
        page.on("framenavigated", self.visited)

        async def close():
            async with self.making:
                ours = page is self.own or any(page in tab.pages for tab in self.tabs.values())
            if not ours:
                with contextlib.suppress(Error):
                    await page.close()

        work = asyncio.create_task(close())
        self.strays.add(work)
        work.add_done_callback(self.strays.discard)

    async def tab(self, who, new=False, his=False):
        """The page of a conversation. Raises Trouble when it has none and none is to be made, and when the owner has it in his
        hands and it is not him who asks (`his`)."""
        async with self.making:
            held = self.tabs.get(who)
            if held is not None and held.page.is_closed():
                self.tabs.pop(who, None)
                held = None
            if held is None:
                if not new:
                    raise Trouble("nothing_open")
                held = await self.made(who)
            held.used = time.monotonic()
        if held.wheel is not None and not his:
            self.free(held)
            await self.give_back(held)
        return held

    def free(self, tab):
        """Raises Trouble when the owner took the page while something else waited for it."""
        if tab.wheel is not None and not tab.wheel.left:
            raise Trouble("his_turn")

    async def made(self, who):
        """A page for a conversation, in the place of the one that was used the longest ago. A browser that died without a word is started again."""
        for last in (False, True):
            await self.start()
            now = time.monotonic()
            idle = sorted((each for each in self.tabs.items() if not each[1].lock.locked() and not each[1].opening and not each[1].wheel), key=lambda each: (each[1].waits > now, each[1].used))
            over = len(self.tabs) - PAGES + 1
            if over > len(idle):
                raise Trouble("full")
            for name, each in idle[:max(0, over)]:
                self.tabs.pop(name, None)
                await each.end()
            try:
                page = await self.context.new_page()
                held = self.tabs[who] = Tab(page, self.context)
                await held.guard.listen(page)
                return held
            except (Error, AttributeError):
                self._gone()
                if last:
                    raise Trouble("stopped") from None

    @contextlib.asynccontextmanager
    async def within(self, tab, seconds):
        """Work on a page that may not take longer. One that hangs is closed, since nothing on it would answer again."""
        try:
            async with asyncio.timeout(seconds):
                yield
        except TimeoutError:
            self.tabs = {who: each for who, each in self.tabs.items() if each is not tab}
            await tab.end()
            raise Trouble("crashed") from None

    def waiting(self):
        """Whether a page is kept open for a yes that may still come."""
        now = time.monotonic()
        return any(tab.waits > now or tab.wheel and not tab.wheel.left for tab in self.tabs.values())

    async def allowed(self, address, sites=None):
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
        if not may_visit(found.hostname, sites):
            raise Trouble("site", found.hostname)
        try:
            known = await self.way_out.address(found.hostname, port)
        except Refused:
            raise Trouble("private") from None
        if known is None:
            raise Trouble("nowhere", found.hostname)
        return address

    async def open(self, who, address, sites=None, yes="", his=False):
        """Opens an address and reads it. One that would do something by being opened alone waits for his yes, unless he opens it himself."""
        address = await self.allowed(address, sites)
        if not his and acts.commits(address) and yes != acts.sum_of(address):
            return {"asks": {"digest": acts.sum_of(address), "card": acts.opens(address)}, "done": 0}
        tab = await self.tab(who, new=True)
        async with tab.lock:
            try:
                self.free(tab)
                tab.waits, tab.shop = 0.0, ""
                await self.go(tab, address)
                await self.settle(tab)
                await self.stay(tab, sites)
                return await self.read(tab)
            finally:
                tab.opening = False

    async def stay(self, tab, sites):
        """Leaves a site he may not be on, wherever the way there came from."""
        host = urlsplit(tab.page.url).hostname
        if host and not may_visit(host, sites):
            with contextlib.suppress(Error):
                await tab.page.goto("about:blank")
            raise Trouble("site", host)
        if host and not vault.is_till(host):
            tab.shop = host.removeprefix("www.")

    async def act(self, who, steps, sites=None, yes=""):
        """Takes steps on the page that is open, and stops at the first that waits for a yes or does not work. `yes` counts
        for the first of them. What came of it, and the page as it is then."""
        tab = await self.tab(who)
        async with tab.lock:
            self.free(tab)
            tab.waits, tab.acted, done, out = 0.0, False, 0, {}

            async def follow(tab, address):
                await self.go(tab, await self.allowed(address, sites))

            hands = acts.Hands(tab, follow, self.settle, self.vault.clean)
            try:
                async with asyncio.timeout(ACT_S):
                    for at, step in enumerate(steps[:acts.STEPS]):
                        await hands.take(step if isinstance(step, dict) else {}, yes if at == 0 else "")
                        done += 1
                        await self.stay(tab, sites)
            except acts.Asks as asks:
                tab.waits = time.monotonic() + WAIT_S
                out = {"asks": {"digest": asks.digest, "card": asks.card}}
            except acts.Stuck as stuck:
                out = {"stuck": str(stuck)}
            except Trouble as trouble:
                out = {"stuck": trouble.code, "detail": trouble.detail}
            except TimeoutError:
                out = {"stuck": "slow"}
            except Error:
                out = {"stuck": "crashed" if tab.page.is_closed() else "covered"}
            return await self.after(tab, "stuck", done=done, pressed=tab.acted, **out)

    async def after(self, tab, said, **out):
        """What came of something, and the page as it is then. One that cannot be read does not hide what was done: why stands under `said`."""
        try:
            return {**await self.read(tab), **out}
        except Trouble as trouble:
            return {"address": tab.page.url, "title": "", "text": "", "part": 1, "parts": 1, said: trouble.code, "detail": trouble.detail, **out}

    async def go(self, tab, address):
        """Takes a page to an address. From an error page Chrome starts the way there a second time, when https did not answer,
        and Playwright gives up on the first: then the second is waited for."""
        page = tab.page
        await tab.guard.off()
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
                async with self.within(tab, SNAPSHOT_S):
                    tab.status = int(await page.evaluate("(performance.getEntriesByType('navigation')[0] || {}).responseStatus || 0"))
            except Slow:
                raise Trouble("away") from None
            except Error as again:
                raise Trouble(*why(again)) from None
        self.signed.used(page.url)

    async def settle(self, tab):
        """Waits until the page has its content, and no longer than a moment for the rest."""
        for state, seconds in (("domcontentloaded", OPEN_S), ("load", SETTLE_S), ("networkidle", QUIET_S)):
            with contextlib.suppress(Error):
                await tab.page.wait_for_load_state(state, timeout=seconds * 1000)

    async def read(self, tab, part=1, find=""):
        page = tab.page
        try:
            async with self.within(tab, READ_S):
                tree = await page.aria_snapshot_json(mode="ai", timeout=SNAPSHOT_S * 1000)
                secret = [ref for ref in reading.fields(tree) if await self.secret(page, ref)]
                title, address = await page.title(), page.url
        except Slow:
            raise Trouble("slow") from None
        except Error:
            raise Trouble("stopped" if page.is_closed() else "crashed") from None
        found = reading.lines(tree, address, secret, self.vault.clean)
        about = {"address": address, "title": self.vault.clean([reading.words(title)])[0][:200], "status": tab.status, "wall": await live.wall(page)}
        if find:
            text, hits = reading.finds(found, find)
            return {**about, "text": text, "hits": hits}
        pieces = reading.parts(found)
        part = min(max(int(part), 1), len(pieces))
        return {**about, "text": pieces[part - 1], "part": part, "parts": len(pieces)}

    async def secret(self, page, ref):
        """Whether a field holds something he never gets to read. One that cannot be asked counts as one."""
        try:
            return await page.locator(f"aria-ref={ref}").evaluate(acts.SECRET, timeout=2000)
        except Error:
            return True

    async def look(self, tab, whole=False):
        """The page as a picture, with a box over every field that holds a secret."""
        page = tab.page
        try:
            async with self.within(tab, READ_S):
                masks = [frame.locator(SECRETS) for frame in page.frames]
                clip = {}
                if whole:
                    height = min(await page.evaluate("document.documentElement.scrollHeight"), WHOLE_PIXELS)
                    clip = {"full_page": True, "clip": {"x": 0, "y": 0, "width": SIZE["width"], "height": max(height, 1)}}
                return await self.vault.picture(page, lambda covers, style: page.screenshot(type="jpeg", quality=PICTURE_QUALITY, mask=masks + covers, style=style, animations="disabled", timeout=SNAPSHOT_S * 1000, **clip))
        except Slow:
            raise Trouble("slow") from None
        except vault.Refused as refused:
            raise Trouble(str(refused)) from None
        except Error:
            raise Trouble("stopped" if page.is_closed() else "crashed") from None

    async def sign_in(self, who, site, sites=None):
        """Signs in on the page that is open with what he saved for it. What came of it, and the page as it is then."""
        tab = await self.tab(who)
        async with tab.lock:
            self.free(tab)
            await self.stay(tab, sites)
            await tab.guard.off()
            try:
                async with asyncio.timeout(ACT_S):
                    out = await vault.Typist(self.vault, tab, self.settle, self.plain).sign_in(site)
            except vault.Refused as refused:
                out = {"signed": False, "why": str(refused)}
            except (Slow, TimeoutError):
                out = {"signed": False, "typed": True, "why": "slow"}
            except Error:
                out = {"signed": False, "typed": True, "why": "crashed" if tab.page.is_closed() else "covered"}
            if out["signed"]:
                self.signed.add(live.site_of(urlsplit(tab.page.url).hostname))
            await self.keep()
            try:
                await self.stay(tab, sites)
            except Trouble as trouble:
                out = {**out, "signed": False, "why": trouble.code, "detail": trouble.detail}
            return await self.after(tab, "why", **out)

    async def buy(self, who, how, digest=""):
        """Reads what the page would sell (`how` is "read"), pays for exactly that ("pay"), or looks how it went ("after")."""
        tab = await self.tab(who)
        async with tab.lock:
            self.free(tab)
            tab.waits = time.monotonic() + WAIT_S
            shopper = shop.Shopper(tab, vault.Typist(self.vault, tab, self.settle, self.plain), self.settle)
            try:
                if how == "pay":
                    tab.pressed = False
                    try:
                        async with self.within(tab, BUY_S):
                            return await shopper.pay(digest)
                    except Trouble:
                        if tab.pressed:
                            return shopper.his("stuck")
                        raise
                    finally:
                        await self.keep()
                async with self.within(tab, READ_S):
                    return await (shopper.look_after() if how == "after" else shopper.read())
            except (till.Unclear, vault.Refused) as unclear:
                raise Trouble(str(unclear)) from None
            except Slow:
                raise Trouble("slow") from None
            except Error:
                raise Trouble("stopped" if tab.page.is_closed() else "crashed") from None

    async def hold(self, who):
        """Keeps a page open while the owner is asked to take over. What stands in the way on it."""
        tab = await self.tab(who)
        tab.waits = time.monotonic() + WAIT_S
        async with self.within(tab, READ_S):
            return {"site": urlsplit(tab.page.url).hostname or "", "wall": await live.wall(tab.page)}

    async def take(self, who, width, height):
        """The owner takes the page of a conversation over, on whichever of his screens asks last."""
        tab = await self.tab(who, his=True)
        async with tab.lock:
            if tab.wheel is not None:
                await self.give_back(tab)
            await tab.guard.off()
            tab.wheel = live.Wheel(tab, self.signed.add)
            try:
                async with self.within(tab, READ_S):
                    await tab.wheel.start(width, height, SIZE)
                    return await tab.wheel.state()
            except Error:
                tab.wheel = None
                raise Trouble("crashed") from None

    async def wheel(self, who, hold):
        """The page as this screen holds it. Raises Trouble when it was given back, or taken by another screen."""
        tab = await self.tab(who, his=True)
        if tab.wheel is None or tab.wheel.hold != hold:
            raise Trouble("not_his")
        return tab.wheel

    async def touch(self, who, said):
        wheel = await self.wheel(who, said.get("hold"))
        try:
            async with self.within(wheel.tab, TOUCH_S):
                return await wheel.touch(said)
        except Error:
            raise Trouble("nothing_open" if wheel.tab.page.is_closed() else "crashed") from None

    async def give_back(self, tab):
        """The page is Diablo's again."""
        wheel, tab.wheel = tab.wheel, None
        if wheel is None:
            return
        async with self.within(tab, READ_S):
            await wheel.end()
            tab.waits = time.monotonic() + WAIT_S
            host = urlsplit(tab.page.url).hostname
            if host and not vault.is_till(host):
                tab.shop = host.removeprefix("www.")
        await self.keep()

    async def done(self, who, hold=None):
        """Gives a page back. A screen says which hold it means, and one that lost the page to another ends nothing."""
        tab = await self.tab(who, his=True)
        ends = tab.wheel is not None and hold in (None, tab.wheel.hold)
        if ends:
            await self.give_back(tab)
        return {"done": ends}

    async def logins(self):
        return [{"site": site, **when} for site, when in sorted(self.signed.every().items(), key=lambda each: -each[1]["used"])]

    async def forget(self, site):
        """Signs out of a site for good: its cookies and all it stored go, and its open pages close."""
        site = live.site_of(site)
        await self.start()
        ours = [each["domain"].lstrip(".") for each in await self.context.cookies() if live.site_of(each["domain"].lstrip(".")) == site]
        ours += self.hosts.pop(site, [])
        for who, tab in list(self.tabs.items()):
            if live.site_of(urlsplit(tab.page.url).hostname) == site:
                self.tabs.pop(who, None)
                await tab.end()
        async with self.making:
            page = self.own = await self.context.new_page()
        try:
            tool = await self.context.new_cdp_session(page)
            for host in {site, f"www.{site}", *ours}:
                for scheme in ("https", "http"):
                    await tool.send("Storage.clearDataForOrigin", {"origin": f"{scheme}://{host}", "storageTypes": "all"})
            for domain in {each for host in ours for each in (host, f".{host}")}:
                await self.context.clear_cookies(domain=domain)
        except Error:
            raise Trouble("crashed") from None
        finally:
            with contextlib.suppress(Error):
                await page.close()
            self.own = None
        self.hosts.pop(site, None)
        self.signed.drop(site)
        await self.keep()

    async def close(self, who):
        held = self.tabs.pop(who, None)
        if held:
            await held.end()
            await self.keep()


def may_visit(host, sites):
    """Whether the owner lets the browser on this site: `only` names the few he wants it on, `never` the ones he does not."""
    def among(listed):
        return any(host == each or host.endswith(f".{each}") for each in listed or [])

    sites = sites if isinstance(sites, dict) else {}
    return not among(sites.get("never")) and (not sites.get("only") or among(sites["only"]))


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

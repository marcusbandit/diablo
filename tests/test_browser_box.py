"""Diablo's own browser on its box (hub/parts/browser/box): where it may go, how he reads a page, and the real Chrome in its sandbox."""

import asyncio
import ipaddress
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fakesites
from hub.parts.browser.box import outside, page

try:
    from hub.parts.browser.box import service, window
except ImportError:
    service = window = None
READY = os.environ.get("DIABLO_BROWSER_TESTS") == "must" or bool(window and window.program() and shutil.which("bwrap"))


class WhereItMayGo(unittest.TestCase):
    def test_only_public_addresses_count(self):
        for address in ("127.0.0.1", "172.17.0.9", "10.0.0.4", "169.254.169.254", "100.64.0.1", "192.168.1.1", "0.0.0.0", "224.0.0.1", "::1", "fe80::1",
                        "fd12:3456::1", "::ffff:172.17.0.9", "64:ff9b::c0a8:101", "2002:c0a8:101::1", "::127.0.0.1"):
            self.assertFalse(outside.public(ipaddress.ip_address(address)), address)
        for address in ("93.184.215.14", "2606:2800:21f:cb07:6820:80da:af6b:8b2c"):
            self.assertTrue(outside.public(ipaddress.ip_address(address)), address)

    def test_his_own_network_is_shut_also_where_its_addresses_are_public(self):
        listed = json.dumps([{"addr_info": [{"local": "2a02:db0:12:3401::5", "prefixlen": 64}, {"local": "203.0.113.9", "prefixlen": 24}]}])
        own = outside.own_networks(lambda *a, **k: SimpleNamespace(stdout=listed))
        self.assertFalse(outside.public(ipaddress.ip_address("2a02:db0:12:3455::9"), own))
        self.assertTrue(outside.public(ipaddress.ip_address("2606:2800:21f::1"), own))

    def test_a_name_that_leads_home_or_to_the_mail_port_is_refused(self):
        async def look_up(host, port):
            return {"mixed.example.com": ["93.184.215.14", "172.17.0.9"], "ok.example.com": ["93.184.215.14"]}[host]

        out = outside.WayOut(look_up=look_up, own=list)
        for host, port in (("mixed.example.com", 443), ("localhost", 80), ("hub.example.ts.net", 443), ("printer.local", 80), ("ok.example.com", 25)):
            with self.assertRaises(outside.Refused, msg=host):
                asyncio.run(out.address(host, port))
        self.assertEqual(asyncio.run(out.address("OK.example.com.", 443)), ["93.184.215.14"])


class HowAPageReads(unittest.TestCase):
    def test_words_rows_and_controls(self):
        tree = [{"role": "generic", "ref": "e1", "children": [
            {"role": "heading", "name": "Tea shop", "level": 1, "ref": "e2"},
            {"role": "paragraph", "text": "Open  today", "ref": "e3"},
            {"role": "row", "children": [{"role": "cell", "name": "Green"}, {"role": "cell", "name": "12 kr"}]},
            {"role": "link", "name": "Next", "ref": "e4", "url": "/2"},
            {"role": "textbox", "name": "Password", "ref": "e5", "text": "hunter2"},
            {"role": "generic", "ref": "e6", "cursor": "pointer", "children": ["Open", {"role": "generic", "text": "menu"}]},
            {"role": "combobox", "name": "Size", "ref": "e7", "children": [{"role": "option", "name": "Small"}, {"role": "option", "name": "Large", "selected": True}]}]}]
        self.assertEqual(page.lines(tree, "https://tea.example.com/1", {"e5"}), [
            "# Tea shop", "Open today", "Green | 12 kr", '[e4] link "Next" -> https://tea.example.com/2', f'[e5] textbox "Password" = "{page.HIDDEN}"',
            '[e6] clickable "Open menu"', '[e7] combobox "Size" = "Large"', "    choices: Small, Large"])

    def test_a_long_page_comes_in_parts_and_can_be_searched(self):
        found = [f"line {n} about {'ferns' if n == 50 else 'moss'}" for n in range(100)]
        self.assertEqual("\n".join(page.parts(found, 300)), "\n".join(found))
        self.assertTrue(all(len(each) <= 300 for each in page.parts(found, 300)))
        text, hits = page.finds(found, "Ferns LINE")
        self.assertEqual((hits, text.splitlines()), (1, ["line 49 about moss", "line 50 about ferns", "line 51 about moss"]))


@unittest.skipUnless(READY, "needs Chrome, bwrap and playwright")
class TheRealBrowser(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory(prefix="dbr-"))
        self.sites = self.enterContext(fakesites.served())
        self.window = self.a_window()
        self.addAsyncCleanup(self.ended)

    async def ended(self):
        await self.window.stop()

    def a_window(self):
        return window.Window(self.home, outside.WayOut(look_up=self.sites.look_up, connect=self.sites.connect, own=list))

    async def refused(self, code, work):
        with self.assertRaises(window.Trouble) as caught:
            await work
        self.assertEqual(caught.exception.code, code)

    async def test_he_reads_a_page_and_its_parts(self):
        found = await self.window.open("main", "http://garden.example.com/")
        self.assertEqual((found["title"], found["status"], found["parts"]), ("Garden club", 200, 1))
        self.assertIn("We meet every second Sunday.", found["text"])
        self.assertIn("Fern | 45 kr", found["text"])
        self.assertRegex(found["text"], r'\[e\d+\] link "Meetings" -> http://garden.example.com/meetings\?year=2027')
        self.assertRegex(found["text"], r'\[e\d+\] button "More about ferns"')
        found = await self.window.open("main", "http://garden.example.com/meetings")
        self.assertGreater(found["parts"], 2)
        tab = await self.window.tab("main")
        self.assertIn("Meeting number 899", (await self.window.read(tab, found["parts"]))["text"])
        self.assertEqual((await self.window.read(tab, find="plant 512"))["hits"], 1)
        self.assertEqual((await self.window.look(tab))[:2], b"\xff\xd8")
        self.assertEqual((await self.window.open("main", "http://garden.example.com/nothing"))["status"], 404)

    async def test_what_stands_in_a_secret_field_is_never_read(self):
        found = await self.window.open("main", "http://garden.example.com/form")
        for secret in ("hunter2-secret", "4242424242424242", "998877"):
            self.assertNotIn(secret, json.dumps(found))
        self.assertEqual(found["text"].count(page.HIDDEN), 3)
        self.assertIn('"Name" = "Alex Example"', found["text"])
        self.assertIn('combobox "Size" = "Large"', found["text"])

    async def test_neither_he_nor_a_page_reaches_the_box_or_his_network(self):
        for address in (f"http://127.0.0.1:{self.sites.port}/", "http://localhost/", "http://172.17.0.9/", "http://home.example.net/", "http://100.64.0.1:8755/", "http://hub.example.ts.net/"):
            await self.refused("private", self.window.open("main", address))
        for address in ("file:///etc/passwd", "chrome://settings", "javascript:alert(1)", "http://alex:pw@garden.example.com/", ""):
            await self.refused("address", self.window.open("main", address))
        await self.refused("nowhere", self.window.open("main", "http://nobody.example.com/"))
        await self.refused("away", self.window.open("main", "http://moved.example.com/"))
        before = len(self.sites.asked)
        await self.window.open("main", "http://garden.example.com/spy")
        tab = await self.window.tab("main")
        await tab.page.wait_for_function("document.getElementById('out').textContent != 'waiting'")
        said = await tab.page.inner_text("#out")
        self.assertEqual(said, ", ".join(["blocked"] * 6))
        self.assertEqual([each for each in self.sites.asked[before:] if "favicon" not in each], ["garden.example.com/spy"])
        self.assertEqual(set(self.sites.dialed), {"93.184.215.14"})

    async def test_the_browser_sees_nothing_of_the_disk(self):
        await self.window.open("main", "http://garden.example.com/")
        tab = await self.window.tab("main")
        for path in (ROOT / "AGENTS.md", Path.home(), Path(self.home) / "cookies.json", Path("/etc/passwd")):
            with self.assertRaises(window.Error, msg=str(path)):
                await tab.page.goto(f"file://{path}")

    async def test_a_sign_in_lasts_when_the_browser_closed(self):
        await self.window.open("main", "http://garden.example.com/sign-in")
        await self.window.stop()
        self.assertFalse(self.window.running)
        self.assertEqual((Path(self.home) / "cookies.json").stat().st_mode & 0o777, 0o600)
        self.window = self.a_window()
        await self.window.open("main", "http://garden.example.com/")
        self.assertIn("visit=until-the-browser-closes", self.sites.cookies[-1] + self.sites.cookies[-2])

    async def test_every_conversation_has_its_own_page(self):
        await self.window.open("one", "http://garden.example.com/")
        await self.window.open("two", "http://garden.example.com/form")
        self.assertEqual((await self.window.read(await self.window.tab("one")))["title"], "Garden club")
        await self.window.open("three", "http://garden.example.com/")
        await self.window.open("four", "http://garden.example.com/")
        self.assertEqual(len(self.window.tabs), window.PAGES)
        await self.refused("nothing_open", self.window.tab("two"))


@unittest.skipUnless(READY, "needs Chrome, bwrap and playwright")
class TheService(unittest.IsolatedAsyncioTestCase):
    async def test_only_the_hub_with_its_key_is_answered_and_an_idle_one_ends(self):
        import httpx

        with fakesites.served() as sites, tempfile.TemporaryDirectory(prefix="dbr-") as home:
            now = [0.0]
            held = window.Window(home, outside.WayOut(look_up=sites.look_up, connect=sites.connect, own=list))
            desk = service.Desk(held, "a-key-of-the-tests", clock=lambda: now[0])
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=desk.app), base_url="http://browser.example", timeout=60) as client:
                for headers in ({}, {"X-Browser-Key": "wrong"}):
                    self.assertEqual((await client.get("/health", headers=headers)).status_code, 403)
                client.headers["X-Browser-Key"] = "a-key-of-the-tests"
                self.assertEqual((await client.get("/health")).json(), {"version": service.version(), "program": True, "running": False, "pages": 0})
                self.assertEqual((await client.post("/read", json={"who": "main"})).json()["problem"], "nothing_open")
                found = (await client.post("/open", json={"who": "main", "address": "http://garden.example.com/"})).json()
                self.assertEqual(found["title"], "Garden club")
                self.assertEqual((await client.post("/look", json={"who": "main", "whole": True})).content[:2], b"\xff\xd8")
                now[0] = service.IDLE_S - 1
                self.assertFalse(desk.idle())
                now[0] = service.IDLE_S * 2 + 1
                self.assertTrue(desk.idle())
                self.assertEqual((await client.post("/stop", json={})).json(), {"stopped": True})
                self.assertFalse(held.running)


if __name__ == "__main__":
    unittest.main()

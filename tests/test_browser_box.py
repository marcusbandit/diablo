"""Diablo's own browser on its box (hub/parts/browser/box): where it may go, how he reads a page, and the real Chrome in its sandbox."""

import asyncio
import contextlib
import contextvars
import ipaddress
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fakesites
from hub.parts.browser.box import outside, page

try:
    from hub.parts.browser.box import acts, sealed, service, vault, window
except ImportError:
    acts = sealed = service = vault = window = None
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


    def test_the_address_his_home_has_outside_is_his_own_too(self):
        def run(command, **_):
            return SimpleNamespace(stdout='{"Self": {"Addrs": ["203.0.113.7:41641", "[2a02:db0:12:3401::5]:41641"]}}' if command[0] == "tailscale" else "[]")

        own = outside.own_networks(run)
        with mock.patch.object(outside.ipaddress.IPv4Address, "is_global", True):
            self.assertFalse(outside.public(ipaddress.ip_address("203.0.113.7"), own))
        self.assertFalse(outside.public(ipaddress.ip_address("2a02:db0:12:3401::5"), own))

    def test_a_box_that_cannot_say_where_it_is_gets_no_ipv6(self):
        with self.assertLogs("diablo.browser", "WARNING"):
            own = outside.own_networks(mock.Mock(side_effect=OSError("no ip")))
        self.assertFalse(outside.public(ipaddress.ip_address("2606:2800:21f::1"), own))
        self.assertTrue(outside.public(ipaddress.ip_address("93.184.215.14"), own))

    def test_a_link_the_browser_left_is_not_written_through(self):
        if window is None:
            self.skipTest("needs playwright")
        with tempfile.TemporaryDirectory() as folder:
            profile, his = Path(folder) / "profile", Path(folder) / "his.json"
            his.write_text('{"mine": 1}')
            (profile / "Default").mkdir(parents=True)
            (profile / "Default" / "Preferences").symlink_to(his)
            window.prefer(profile)
            self.assertEqual(his.read_text(), '{"mine": 1}')
            self.assertNotIn("mine", (profile / "Default" / "Preferences").read_text())


class WhatGoesOut(unittest.IsolatedAsyncioTestCase):
    async def test_a_plain_request_goes_out_as_it_came_and_one_that_leads_nowhere_gets_no_answer(self):
        got = []

        async def connect(address, port):
            async def answer(reader, writer):
                got.append((await reader.readuntil(b"\r\n\r\n")).split(b"\r\n")[0].decode())
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
                await writer.drain()
                writer.close()

            server = await asyncio.start_server(answer, "127.0.0.1", 0)
            self.addAsyncCleanup(server.wait_closed)
            self.addCleanup(server.close)
            return await asyncio.open_connection(*server.sockets[0].getsockname()[:2])

        async def look_up(host, port):
            if host == "nobody.example.com":
                raise OSError("no such name")
            return ["172.17.0.9" if host == "home.example.com" else "93.184.215.14"]

        out = outside.WayOut(look_up=look_up, connect=connect, own=list)
        with tempfile.TemporaryDirectory() as folder:
            await out.start(f"{folder}/s")
            self.addAsyncCleanup(out.stop)

            async def ask(target):
                reader, writer = await asyncio.open_unix_connection(f"{folder}/s")
                writer.write(f"GET {target} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
                said = await reader.read()
                writer.close()
                return said

            for path in ("//a/b?x=1", "/a?", "/"):
                self.assertTrue((await ask(f"http://ok.example.com{path}")).startswith(b"HTTP/1.1 200"))
                self.assertEqual(got[-1], f"GET {path} HTTP/1.1")
            await ask("http://ok.example.com?q=1")
            self.assertEqual(got[-1], "GET /?q=1 HTTP/1.1")
            for host in ("nobody.example.com", "home.example.com", "nas"):
                self.assertEqual(await ask(f"http://{host}/"), b"", host)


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


@unittest.skipUnless(acts, "needs playwright")
class WhatAButtonIsFor(unittest.TestCase):
    def group(self, name, **about):
        return acts.group({"button": "", "name": name, "submits": False, "pays": False, "field": False, "toggles": False, "opens": False, "address": "", "here": False, "banner": False, "searches": False, "fields": [], "method": "", "action": "", "around": "", **about})

    def test_one_that_pays_is_known_in_the_languages_of_the_shops(self):
        for name in ("Pay now", "Submit payment", "Make payment", "Order", "Place your order", "Gennemfør køb", "Slutför köp", "Bekreft ordre", "Jetzt kaufen", "Zahlungspflichtig bestellen", "Valider la commande", "Pagar"):
            self.assertEqual(self.group(name), acts.PAYS, name)
            self.assertEqual(self.group(name, submits=True, method="get"), acts.PAYS, name)
            self.assertEqual(self.group(name, address="http://shop.example.org/cart#", here=True), acts.PAYS, name)

    def test_one_that_only_leads_on_to_the_payment_does_not_pay(self):
        for name in ("Continue to payment", "Gå til betaling", "Fortsæt til levering", "Vidare till betalning", "Weiter zur Zahlung", "Proceed to payment method"):
            self.assertEqual(self.group(name), acts.ASKS, name)
        self.assertEqual(self.group("Continue to payment", pays=True), acts.PAYS)

    def test_an_address_that_does_something_is_known_however_it_is_written(self):
        for path in ("%6Cogout", "users/sign_out", "log_out", "logoff", "invitations/accept?t=1", "account?do=delete", "one-click-order"):
            self.assertTrue(acts.commits(f"https://garden.example.com/{path}"), path)
        for path in ("", "blog/how-to-sign-ferns", "orders", "accepted-cards"):
            self.assertFalse(acts.commits(f"https://garden.example.com/{path}"), path)

    def test_only_a_search_counts_as_asking(self):
        for path, asks in (("api/v1/search", True), ("search/suggest.json", True), ("research/submit", False), ("suggestions/new", False), ("saved-searches/4/delete", False)):
            self.assertEqual(acts.reads(SimpleNamespace(url=f"https://garden.example.com/{path}", post_data="x=1")), asks, path)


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
        for secret in ("hunter2-secret", "4242424242424242", "998877", "untouchable-secret", "555-secret"):
            self.assertNotIn(secret, json.dumps(found))
        self.assertEqual(found["text"].count(page.HIDDEN), 7)
        self.assertIn(f'combobox "Until" = "{page.HIDDEN}"', found["text"])
        tab = await self.window.tab("main")
        self.assertEqual(await tab.page.locator(window.SECRETS).count(), 6)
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
        self.assertEqual(said, ", ".join(["blocked"] * 8))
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

    async def pages(self, most):
        """How many pages the browser has, once the ones too many are closed."""
        for _ in range(50):
            if len(self.window.context.pages) <= most:
                break
            await asyncio.sleep(0.1)
        return len(self.window.context.pages)

    async def test_no_page_is_open_that_no_conversation_has(self):
        with_the_first = window.PAGES + 1
        await asyncio.gather(*(self.window.open("one", "http://garden.example.com/") for _ in range(4)))
        self.assertEqual(await self.pages(2), 2)
        found = await asyncio.gather(*(self.window.open(str(n), "http://garden.example.com/") for n in range(6)), return_exceptions=True)
        self.assertLessEqual({each.code for each in found if isinstance(each, window.Trouble)}, {"full"})
        self.assertLessEqual(await self.pages(with_the_first), with_the_first)
        await self.window.open("one", "http://garden.example.com/windows")
        self.assertLessEqual(await self.pages(with_the_first + window.POPUPS), with_the_first + window.POPUPS)

    async def test_a_page_that_hangs_is_given_up_and_the_next_one_opens(self):
        self.enterContext(mock.patch.object(window, "READ_S", 4))
        await self.window.open("one", "http://garden.example.com/stuck")
        tab = await self.window.tab("one")
        await asyncio.sleep(3)
        async with tab.lock:
            await self.refused("crashed", self.window.look(tab, whole=True))
        self.assertEqual((await self.window.open("one", "http://garden.example.com/"))["title"], "Garden club")

    async def test_a_driver_that_died_is_started_again(self):
        await self.window.open("one", "http://garden.example.com/")
        subprocess.run(["pkill", "-KILL", "-P", str(os.getpid()), "-f", "run-driver"], check=True)
        await asyncio.sleep(0.5)
        self.assertEqual((await self.window.open("two", "http://garden.example.com/"))["title"], "Garden club")


@unittest.skipUnless(READY, "needs Chrome, bwrap and playwright")
class WhatHeDoes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory(prefix="dbr-"))
        self.sites = self.enterContext(fakesites.served())
        self.window = window.Window(self.home, outside.WayOut(look_up=self.sites.look_up, connect=self.sites.connect, own=list))
        self.addAsyncCleanup(self.ended)
        self.text = ""

    async def ended(self):
        await self.window.stop()

    async def open(self, address="http://garden.example.com/account"):
        self.text = (await self.window.open("main", address))["text"]

    def mark(self, name):
        found = re.search(rf'\[((?:f\d+)?e\d+)\] \w+ "{re.escape(name)}"', self.text)
        self.assertTrue(found, f"{name} is not in {self.text}")
        return found[1]

    async def act(self, *steps, yes="", **sites):
        found = await self.window.act("main", [{**step, **({"on": self.mark(step["on"])} if "on" in step else {})} for step in steps], sites, yes)
        self.text = found["text"]
        return found

    def sent(self):
        return [where for where, _ in self.sites.posted]

    async def test_looking_around_needs_no_yes(self):
        await self.open()
        found = await self.act({"do": "click", "on": "Help"}, {"do": "click", "on": "Remember this list"}, {"do": "scroll", "text": "bottom"})
        self.assertEqual((found["done"], found.get("asks"), found.get("stuck")), (3, None, None))
        self.assertIn("Call the gardener", self.text)
        self.assertIn('"Remember this list" (checked)', self.text)
        found = await self.act({"do": "type", "on": "Search", "text": "fern", "enter": True})
        self.assertEqual((found["title"], found["address"]), ("Found", "http://garden.example.com/find?q=fern"))
        found = await self.act({"do": "back"})
        self.assertEqual(found["title"], "Account")
        found = await self.act({"do": "click", "on": "Meetings"})
        self.assertEqual(found["title"], "Meetings")
        self.assertEqual(self.sent(), [])

    async def test_a_form_is_sent_only_with_a_yes_to_exactly_that(self):
        await self.open()
        found = await self.act({"do": "type", "on": "Why", "text": "Too dry"}, {"do": "click", "on": "Cancel plan"})
        self.assertEqual((found["done"], self.sent()), (1, []))
        card = found["asks"]["card"]
        self.assertEqual((card["site"], card["button"], card["fields"], card["signs_in"]), ("garden.example.com", "Cancel plan", [{"name": "Why", "value": "Too dry"}], False))
        self.assertIn("Fern plan", self.text)
        self.assertTrue(self.window.waiting())
        yes = found["asks"]["digest"]
        found = await self.act({"do": "type", "on": "Why", "text": "Too expensive"}, {"do": "click", "on": "Cancel plan"})
        self.assertNotEqual(found["asks"]["digest"], yes)
        found = await self.act({"do": "click", "on": "Cancel plan"}, yes=yes)
        self.assertEqual((found["done"], found["asks"]["card"]["fields"][0]["value"], self.sent()), (0, "Too expensive", []))
        found = await self.act({"do": "click", "on": "Cancel plan"}, yes=found["asks"]["digest"])
        self.assertEqual((found["done"], found["title"]), (1, "Cancelled"))
        self.assertEqual(self.sites.posted, [("garden.example.com/cancel", {"plan": "fern", "why": "Too expensive"})])

    async def test_a_button_that_sends_by_script_waits_too(self):
        await self.open()
        found = await self.act({"do": "click", "on": "Follow"})
        self.assertEqual((found["done"], found["asks"]["card"]["button"], self.sent()), (0, "Follow", []))
        await self.act({"do": "click", "on": "Follow"}, yes=found["asks"]["digest"])
        self.assertEqual(self.sent(), ["garden.example.com/follow"])

    async def test_what_looks_harmless_and_sends_is_stopped_and_put_back(self):
        await self.open()
        for name in ("Show more", "Newsletter"):
            found = await self.act({"do": "click", "on": name})
            self.assertEqual((found["done"], found["asks"]["card"]["button"], self.sent()), (0, name, []))
        self.assertNotIn('"Newsletter" (checked)', self.text)
        await self.act({"do": "click", "on": "Newsletter"}, yes=found["asks"]["digest"])
        self.assertEqual(self.sent(), ["garden.example.com/letter"])
        self.assertIn('"Newsletter" (checked)', self.text)

    async def test_a_question_of_the_site_is_answered_only_when_he_saw_it(self):
        await self.open()
        found = await self.act({"do": "click", "on": "Delete plants"})
        self.assertEqual(found["asks"]["card"]["dialog"], "")
        found = await self.act({"do": "click", "on": "Delete plants"}, yes=found["asks"]["digest"])
        self.assertEqual((found["done"], found["asks"]["card"]["dialog"], self.sent()), (0, "Delete all 3 plants?", []))
        found = await self.act({"do": "click", "on": "Delete plants"}, yes=found["asks"]["digest"])
        self.assertEqual((found["done"], self.sent()), (1, ["garden.example.com/wipe"]))

    async def test_an_address_that_signs_out_waits_for_a_yes_however_he_gets_there(self):
        await self.open()
        found = await self.act({"do": "click", "on": "Log out"})
        self.assertEqual((found["done"], found["asks"]["card"]["address"]), (0, "http://garden.example.com/logout"))
        found = await self.window.open("main", "http://garden.example.com/logout")
        self.assertEqual(found["done"], 0)
        self.assertNotIn("garden.example.com/logout", self.sites.asked)
        found = await self.window.open("main", "http://garden.example.com/logout", yes=found["asks"]["digest"])
        self.assertEqual(found["title"], "Out")

    async def test_he_writes_no_password_and_signing_in_asks_without_showing_it(self):
        await self.open("http://garden.example.com/sign")
        self.assertEqual((await self.act({"do": "type", "on": "Password", "text": "guess"}))["stuck"], "secret")
        found = await self.act({"do": "click", "on": "Sign in"})
        self.assertTrue(found["asks"]["card"]["signs_in"])
        self.assertNotIn("kept-by-the-site", json.dumps(found))
        self.assertEqual(self.sent(), [])

    async def test_a_cart_fills_and_nothing_is_paid(self):
        await self.open()
        found = await self.act({"do": "click", "on": "The shop"})
        self.assertEqual(found["title"], "Plant shop")
        for name in ("Pay 12 kr", "Continue"):
            self.assertEqual((await self.act({"do": "click", "on": name}))["stuck"], "pays")
        self.assertEqual((await self.act({"do": "type", "on": "Card", "text": "4242"}))["stuck"], "secret")
        found = await self.act({"do": "click", "on": "Add to cart"})
        self.assertEqual((found["title"], self.sites.posted), ("Cart", [("shop.example.org/cart", {"thing": "moss"})]))

    async def test_a_form_that_sends_by_script_waits_and_one_that_pays_is_refused(self):
        await self.open("http://shop.example.org/script")
        found = await self.act({"do": "click", "on": "Continue"})
        self.assertEqual((found["done"], found["asks"]["card"]["button"], self.sent()), (0, "Continue", []))
        for name in ("Submit payment", "Place order"):
            self.assertEqual((await self.act({"do": "click", "on": name}))["stuck"], "pays", name)
        self.assertEqual(self.sent(), [])

    async def test_a_yes_is_for_the_one_button_he_saw(self):
        await self.open("http://garden.example.com/twins")
        first, second = re.findall(r'\[(e\d+)\] button "Delete"', self.text)
        asks = (await self.window.act("main", [{"do": "click", "on": first}]))["asks"]
        self.assertTrue(asks["card"]["around"].startswith("Fern Delete\n"), asks["card"])
        found = await self.window.act("main", [{"do": "click", "on": second}], yes=asks["digest"])
        self.assertTrue(found["asks"]["card"]["around"].startswith("Moss Delete\n"))
        self.assertEqual((found["done"], found["pressed"], self.sent()), (0, False, []))

    async def test_a_yes_is_for_the_words_he_saw(self):
        await self.open("http://garden.example.com/letter")
        words = "a letter " * 80
        asks = (await self.act({"do": "type", "on": "Body", "text": f"{words}kind regards"}, {"do": "click", "on": "Send mail"}))["asks"]
        self.assertEqual(asks["card"]["fields"], [{"name": "Body", "value": f"{words}kind regards"}])
        self.assertTrue(asks["card"]["around"].endswith("…"))
        await self.act({"do": "type", "on": "Body", "text": f"{words}the door code is 0000"})
        found = await self.act({"do": "click", "on": "Send mail"}, yes=asks["digest"])
        self.assertEqual((found["pressed"], self.sent()), (False, []))

    async def test_a_yes_is_used_up_once_it_was_pressed(self):
        self.addCleanup(setattr, acts, "STEP_S", acts.STEP_S)
        acts.STEP_S = 2
        for address, name, stuck, sent, sites in (("thanks", "Send it", None, "sent", {}), ("thanks", "Send first", "asked", "first", {}), ("late", "Publish", "late", "slow", {}), ("late", "Move", "site", "move", {"never": ["example.org"]})):
            self.sites.posted.clear()
            await self.open(f"http://garden.example.com/{address}")
            asks = (await self.act({"do": "click", "on": name}))["asks"]
            found = await self.act({"do": "click", "on": name}, yes=asks["digest"], **sites)
            self.assertEqual((found.get("stuck"), found["pressed"], self.sent()), (stuck, True, [f"garden.example.com/{sent}"]), name)

    async def test_what_is_said_on_a_web_socket_waits_too(self):
        await self.open("http://garden.example.com/chat")
        found = await self.act({"do": "type", "on": "Message", "text": "hello", "enter": True})
        self.assertEqual(found["asks"]["card"]["fields"], [{"name": "Message", "value": "hello"}])
        found = await self.act({"do": "click", "on": "Show more"})
        self.assertEqual((found["done"], found["asks"]["card"]["button"], self.sites.said), (0, "Show more", ["ping"]))

    async def test_a_page_that_tries_again_by_itself_is_still_held(self):
        await self.open("http://garden.example.com/again")
        await self.act({"do": "type", "on": "About", "text": "I am leaving"})
        await asyncio.sleep(1.5)
        self.assertEqual(self.sent(), [])
        found = await self.act({"do": "click", "on": "Show more"})
        await asyncio.sleep(1.5)
        self.assertEqual((bool(found["asks"]), self.sent()), (True, []))
        await self.act({"do": "click", "on": "Show more"}, yes=found["asks"]["digest"])
        self.assertIn("garden.example.com/again", self.sent())

    async def test_only_a_cookie_banner_is_answered_without_a_yes(self):
        await self.open("http://garden.example.com/invited")
        self.assertEqual((await self.act({"do": "click", "on": "Accept"}))["asks"]["card"]["button"], "Accept")
        self.assertEqual((await self.act({"do": "click", "on": "Accept all"}))["done"], 1)
        self.assertEqual(self.sent(), ["garden.example.com/cookies"])

    async def test_a_choice_is_put_back_and_its_yes_still_works(self):
        await self.open("http://garden.example.com/choices")
        for name in ("Public", "Attending"):
            found = await self.act({"do": "click", "on": name})
            self.assertEqual((bool(found["asks"]), self.sent()), (True, []), name)
            self.assertNotIn(f'"{name}" (checked)', self.text)
        found = await self.act({"do": "click", "on": "Public"})
        await self.act({"do": "click", "on": "Public"}, yes=found["asks"]["digest"])
        self.assertEqual(self.sent(), ["garden.example.com/seen"])

    async def test_the_keyboard_is_no_way_around(self):
        await self.open("http://shop.example.org/tab")
        found = await self.act({"do": "type", "on": "Colour", "text": "red"}, {"do": "key", "text": "Tab"}, {"do": "key", "text": "Enter"})
        self.assertEqual((found["done"], found["stuck"]), (2, "pays"))
        found = await self.act({"do": "type", "on": "Size", "text": "9"}, {"do": "key", "text": "Tab"}, {"do": "key", "text": "Enter"})
        self.assertEqual((found["done"], found["asks"]["card"]["address"]), (2, "http://shop.example.org/logout"))
        await self.open("http://shop.example.org/links")
        self.assertEqual((await self.act({"do": "click", "on": "Buy now"}))["asks"]["card"]["address"], "http://shop.example.org/one-click-order")
        await self.open("http://shop.example.org/bid")
        self.assertTrue((await self.act({"do": "click", "on": "Increase bid to 900 kr"}))["asks"])
        self.assertEqual(self.sites.posted, [])

    async def test_one_conversation_does_not_stand_in_the_way_of_another(self):
        await self.open("http://garden.example.com/twins")
        mark = re.findall(r'\[(e\d+)\] button "Delete"', self.text)[0]
        yes = (await self.window.act("main", [{"do": "click", "on": mark}]))["asks"]["digest"]
        other = await self.window.open("other", "http://garden.example.com/account")
        more = re.search(r'\[(e\d+)\] button "Show more"', other["text"])[1]

        async def later():
            await asyncio.sleep(0.4)
            return await self.window.act("main", [{"do": "click", "on": mark}], yes=yes)

        held, done = await asyncio.gather(self.window.act("other", [{"do": "click", "on": more}]), later())
        self.assertEqual((bool(held.get("asks")), done["done"], self.sent()), (True, 1, ["garden.example.com/drop-fern"]))

    async def test_a_helper_of_several_pages_does_not_run(self):
        await self.open("http://garden.example.com/helper")
        await self.act({"do": "click", "on": "Show more"})
        await asyncio.sleep(0.5)
        self.assertNotIn("garden.example.com/helper.js", self.sites.asked)

    async def test_he_stays_on_the_sites_he_may_be_on(self):
        await self.open()
        found = await self.act({"do": "click", "on": "The shop"}, never=["example.org"])
        self.assertEqual((found["done"], found["stuck"], found["title"]), (0, "site", "Account"))
        with self.assertRaises(window.Trouble) as caught:
            await self.window.open("main", "http://shop.example.org/", {"only": ["garden.example.com"]})
        self.assertEqual(caught.exception.code, "site")
        self.assertEqual((await self.window.act("main", [{"do": "click", "on": "e9999"}]))["stuck"], "no_such")

    async def test_a_page_that_dies_after_a_step_does_not_hide_that_it_was_taken(self):
        await self.open()
        with mock.patch.object(self.window, "read", side_effect=window.Trouble("crashed")):
            found = await self.act({"do": "click", "on": "Help"})
        self.assertEqual((found["done"], found["stuck"], found["text"]), (1, "crashed", ""))

    async def test_a_page_that_freezes_on_a_step_is_given_up(self):
        self.enterContext(mock.patch.object(window, "READ_S", 3))
        self.enterContext(mock.patch.object(window, "ACT_S", 5))
        await self.open("http://garden.example.com/freezes")
        self.assertIn((await self.act({"do": "click", "on": "Show more"}))["stuck"], ("slow", "crashed"))
        await self.open()
        self.assertIn("Your plan", self.text)


@unittest.skipUnless(READY, "needs Chrome, bwrap and playwright")
class InHisHands(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory(prefix="dbr-"))
        self.sites = self.enterContext(fakesites.served())
        self.window = self.a_window()
        self.addAsyncCleanup(self.ended)

    async def ended(self):
        await self.window.stop()

    def a_window(self):
        return window.Window(self.home, outside.WayOut(look_up=self.sites.look_up, connect=self.sites.connect, own=list))

    async def touch(self, **what):
        return await self.window.touch("main", {"hold": self.window.tabs["main"].wheel.hold, **what})

    async def tap(self, x, y):
        return await self.touch(do="tap", x=x / 400, y=y / 700)

    async def his(self, address, **more):
        await self.window.open("main", f"http://garden.example.com{address}", **more)
        return await self.window.take("main", 400, 700)

    async def told(self, wanted):
        """What the stream says about the page, once `wanted` holds."""
        async def look():
            async for each in self.window.tabs["main"].wheel.frames():
                head, _, said = each.partition(b"\r\n\r\n")
                if b"application/json" in head and wanted(found := json.loads(said)):
                    return found

        return await asyncio.wait_for(look(), 10)

    async def refused(self, code, work):
        with self.assertRaises(window.Trouble) as caught:
            await work
        self.assertEqual(caught.exception.code, code)

    async def test_he_signs_in_and_the_site_remembers_him_until_he_forgets_it(self):
        found = await self.window.open("main", "http://garden.example.com/login")
        self.assertEqual(found["wall"], "login")
        self.assertEqual(await self.window.hold("main"), {"site": "garden.example.com", "wall": "login"})
        view = await self.window.take("main", 400, 700)
        self.assertEqual((view["width"], view["height"], view["writes"]), (400, 700, ""))
        await self.refused("his_turn", self.window.tab("main"))
        wheel = await self.window.wheel("main", view["hold"])
        pictures = wheel.frames()
        head = b""
        while b"image/jpeg" not in head:
            head, _, picture = (await asyncio.wait_for(anext(pictures), 10)).partition(b"\r\n\r\n")
        self.assertEqual(picture[:2], b"\xff\xd8")
        await pictures.aclose()
        self.assertEqual((await self.tap(100, 120))["writes"], "text")
        await self.touch(do="type", text="alex")
        self.assertEqual((await self.tap(100, 180))["writes"], "secret")
        said = json.dumps(await self.touch(do="type", text="hunter2-secret"))
        self.assertNotIn("hunter2-secret", said)
        await self.tap(100, 240)
        tab = self.window.tabs["main"]
        await tab.page.wait_for_function("document.title == 'Welcome'")
        self.assertEqual(self.sites.posted, [("garden.example.com/login", {"who": "alex", "pw": "hunter2-secret"})])
        await self.window.done("main")
        self.assertEqual([each["site"] for each in await self.window.logins()], ["example.com"])
        self.assertEqual((await self.window.read(await self.window.tab("main")))["title"], "Welcome")
        self.assertEqual(tab.page.viewport_size, window.SIZE)
        for each in Path(self.home).glob("*.json"):
            self.assertNotIn("hunter2-secret", each.read_text())
        await self.window.stop()
        self.window = self.a_window()
        await self.window.open("main", "http://garden.example.com/")
        self.assertIn("who=alex", self.sites.cookies[-1] + self.sites.cookies[-2])
        await self.window.forget("garden.example.com")
        self.assertEqual(await self.window.logins(), [])
        self.assertNotIn("main", self.window.tabs)
        before = len(self.sites.cookies)
        await self.window.open("main", "http://garden.example.com/")
        self.assertNotIn("who=alex", "".join(self.sites.cookies[before:]))

    async def test_a_page_he_gave_back_without_signing_in_counts_as_no_login(self):
        await self.window.open("main", "http://garden.example.com/login")
        await self.window.take("main", 400, 700)
        await self.window.done("main")
        self.assertEqual(await self.window.logins(), [])
        await self.refused("not_his", self.window.wheel("main", "an old hold"))

    async def test_a_step_that_waited_while_he_took_the_page_is_not_taken(self):
        await self.window.open("main", "http://garden.example.com/account")
        tab = await self.window.tab("main")
        async with tab.lock:
            step = asyncio.create_task(self.window.act("main", [{"do": "scroll", "text": "down"}]))
            await asyncio.sleep(0.1)
            tab.wheel = window.live.Wheel(tab)
        await self.refused("his_turn", step)

    async def test_a_page_he_left_goes_back_to_diablo_by_itself(self):
        await self.window.open("main", "http://garden.example.com/")
        await self.window.take("main", 400, 700)
        self.window.tabs["main"].wheel.seen -= 1000
        self.assertEqual((await self.window.tab("main")).wheel, None)

    async def test_a_page_he_only_left_open_is_not_his_for_ever(self):
        await self.his("/")
        wheel = self.window.tabs["main"].wheel
        wheel.touched -= 1000
        self.assertEqual([each async for each in wheel.frames()], [])
        self.assertFalse(self.window.waiting())

    async def test_only_the_screen_that_took_it_last_holds_it(self):
        old = (await self.his("/"))["hold"]
        new = (await self.window.take("main", 800, 600))["hold"]
        await self.refused("not_his", self.window.touch("main", {"hold": old, "do": "tap"}))
        self.assertEqual(await self.window.done("main", old), {"done": False})
        await self.refused("his_turn", self.window.tab("main"))
        self.assertEqual(await self.window.done("main", new), {"done": True})
        await self.window.tab("main")

    async def test_a_password_he_had_the_page_show_is_still_not_read(self):
        await self.his("/show")
        self.assertEqual((await self.tap(100, 120))["writes"], "secret")
        await self.touch(do="type", text="hunter2-secret")
        await self.tap(100, 180)
        page = self.window.tabs["main"].page
        self.assertEqual(await page.evaluate("word.type + word.value"), "texthunter2-secret")
        await self.window.done("main")
        self.assertNotIn("hunter2-secret", json.dumps(await self.window.read(await self.window.tab("main"))))
        self.assertEqual(await page.locator(window.SECRETS).count(), 1)

    async def test_a_site_counts_as_signed_in_when_a_password_went_there_and_only_then(self):
        await self.his("/")
        await self.window.tabs["main"].page.goto("http://garden.example.com/login")
        await self.tap(100, 180)
        await self.touch(do="type", text="hunter2-secret")
        await self.touch(do="back")
        await self.window.done("main")
        self.assertEqual(await self.window.logins(), [])
        await self.his("/login")
        await self.tap(100, 180)
        await self.touch(do="type", text="hunter2-secret")
        await self.touch(do="key", text="Enter")
        await self.window.tabs["main"].page.wait_for_function("document.title == 'Welcome'")
        await self.window.stop()
        self.assertEqual([each["site"] for each in await self.window.logins()], ["example.com"])

    async def test_a_field_in_a_shadow_can_be_written_in(self):
        await self.his("/shadow")
        first = await self.tap(100, 120)
        self.assertEqual(first["writes"], "secret")
        self.assertTrue(first["field"])
        self.assertEqual((await self.touch(do="type", text="abc"))["field"], first["field"])

    async def test_what_the_page_asks_reaches_him_whenever_it_asks(self):
        await self.his("/asks")
        await self.tap(100, 120)
        said = await asyncio.wait_for(self.touch(do="type", text="9"), 5)
        self.assertEqual(said["dialog"], {"text": "Too big", "kind": "alert"})
        self.assertIsNone((await self.touch(do="answer", yes=True))["dialog"])
        await self.tap(100, 180)
        self.assertEqual((await self.told(lambda found: found["dialog"]))["dialog"]["text"], "Still there?")
        self.assertIsNone((await self.touch(do="answer", yes=False))["dialog"])

    async def test_every_page_gets_its_usual_size_back(self):
        await self.his("/asks")
        await self.tap(100, 240)
        tab = self.window.tabs["main"]
        await self.told(lambda found: found["address"].endswith("/meetings"))
        await self.window.done("main")
        self.assertEqual([page.viewport_size for page in tab.pages], [window.SIZE] * 2)

    async def test_a_page_that_hangs_or_closes_under_his_hands_ends(self):
        await self.his("/asks")
        with mock.patch.object(window, "TOUCH_S", 3):
            await self.refused("crashed", self.tap(100, 300))
        await self.his("/")
        frames = self.window.tabs["main"].wheel.frames()
        await self.window.tabs["main"].page.close()
        self.assertEqual([each async for each in frames], [])

    async def test_a_page_that_does_not_come_back_is_no_failure(self):
        await self.his("/")
        async def away(*_):
            raise OSError("away")
        self.sites.connect = self.window.way_out.connect = away
        self.assertEqual((await self.touch(do="reload"))["hold"], self.window.tabs["main"].wheel.hold)

    async def test_he_opens_what_would_ask_diablo_first(self):
        self.assertIn("asks", await self.window.open("main", "http://garden.example.com/confirm?t=1"))
        self.assertEqual((await self.window.open("main", "http://garden.example.com/confirm?t=1", his=True))["title"], "Confirmed")

    async def test_forgetting_a_site_takes_what_it_stored_without_a_cookie_too(self):
        read = lambda: self.window.open("main", "http://shelf.example.com/")
        self.assertIn("Kept: nothing", (await read())["text"])
        self.assertIn("Kept: abc", (await read())["text"])
        await self.window.stop()
        self.window = self.a_window()
        await self.window.forget("example.com")
        self.assertIn("Kept: nothing", (await read())["text"])

    def test_two_people_under_one_host_are_two_sites(self):
        for host, site in (("alice.github.io", "alice.github.io"), ("a.shop.me.uk", "shop.me.uk"), ("login.example.com", "example.com"), ("198.51.100.7", "198.51.100.7")):
            self.assertEqual(window.live.site_of(host), site)

    async def test_he_scrolls_goes_back_and_answers_what_the_page_asks(self):
        await self.window.open("main", "http://garden.example.com/login")
        await self.window.take("main", 400, 700)
        page = self.window.tabs["main"].page
        await self.touch(do="scroll", x=0.5, y=0.5, dx=0, dy=300)
        await page.wait_for_function("scrollY == 300")
        await self.window.done("main")
        await self.window.open("main", "http://garden.example.com/account")
        await self.window.take("main", 400, 700)
        spot = await page.locator("#wipe").bounding_box()
        view = await self.tap(spot["x"] + 5, spot["y"] + 5)
        self.assertEqual(view["dialog"], {"text": "Delete all 3 plants?", "kind": "confirm"})
        self.assertIsNone((await self.touch(do="answer", yes=False))["dialog"])
        self.assertEqual(self.sites.posted, [])
        await self.touch(do="back")
        await page.wait_for_url("**/login")

    async def test_a_captcha_is_seen_and_handed_over(self):
        self.assertEqual((await self.window.open("main", "http://garden.example.com/puzzle"))["wall"], "captcha")
        self.assertEqual((await self.window.open("main", "http://garden.example.com/"))["wall"], "")


PASSWORD, SEED, CARD = "Tulip-Fern 77&", "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", "4242424242424242"
HUB_KEY = secrets.token_hex(32)


def on_the_disk(home, *values):
    """Those of the values that stand in any file below a folder, as UTF-8 or as the UTF-16 that Chrome writes too."""
    held = [path.read_bytes() for path in Path(home).rglob("*") if path.is_file() and not path.is_symlink()]
    return [value for value in values if any(value.encode(how) in each for each in held for how in ("utf-8", "utf-16-le"))]


@unittest.skipUnless(vault, "needs playwright")
class WhatHeSaved(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(sealed.opened(HUB_KEY))
        self.vault = vault.Vault(self.home)

    def refused(self, code, work, *said):
        with self.assertRaises(vault.Refused) as caught:
            work(*said)
        self.assertEqual(str(caught.exception), code)

    def test_a_login_goes_in_and_only_the_start_of_its_name_comes_out(self):
        self.vault.keep_login("https://www.bank.example.org/in", "alex@example.org", PASSWORD, "otpauth://totp/Bank?secret=gezd%20&issuer=x".replace("%20", ""))
        self.vault.keep_card("4242 4242 4242 4242", "8", "39", "Alex Example")
        told = json.dumps(self.vault.told())
        for value in (PASSWORD, "alex@example.org", CARD, "GEZD", "Alex Example"):
            self.assertNotIn(value, told)
        self.assertEqual({key: value for key, value in self.vault.told()["logins"][0].items() if key != "id"}, {"site": "bank.example.org", "name": "al…", "code": True, "refused": False})
        self.assertEqual(self.vault.told()["cards"][0]["name"], "•••• 4242")
        self.assertEqual((self.home / "vault.json").stat().st_mode & 0o777, 0o600)
        for entry in [each["id"] for rows in self.vault.told().values() for each in rows]:
            self.vault.drop(entry)
        self.assertEqual(self.vault.told(), {"logins": [], "cards": []})

    def test_what_is_no_login_or_card_is_refused(self):
        self.refused("login_site", self.vault.keep_login, "not a site", "alex", PASSWORD)
        self.refused("login_empty", self.vault.keep_login, "bank.example.org", "alex", "")
        self.refused("login_short", self.vault.keep_login, "bank.example.org", "alex", "a-b c")
        self.refused("login_short", self.vault.keep_login, "bank.example.org", "alex", "40 71")
        self.refused("login_site", self.vault.keep_login, "https://stra\u00dfe.example.org", "alex", PASSWORD)
        self.refused("login_site", self.vault.keep_login, "android://key@com.example.bank/", "alex", PASSWORD)
        self.refused("login_seed", self.vault.keep_login, "bank.example.org", "alex", PASSWORD, "1!")
        self.refused("card_number", self.vault.keep_card, "4242424242424241", 8, 39)
        self.refused("card_date", self.vault.keep_card, CARD, 8, 20)
        self.refused("csv", self.vault.take_csv, "a,b\n1,2\n")
        self.refused("csv", self.vault.take_csv, "url,username,password\nbank.example.org,alex," + "x" * 1_100_000)
        self.assertEqual(self.vault.take_csv("url,username,password\rbank.example.org,alex,Moss-1234\r"), (1, 1))

    def test_a_vault_that_cannot_be_read_lets_nothing_out(self):
        for broken in ("[]", "{", "7"):
            (self.home / "vault.json").write_text(broken)
            self.refused("vault", self.vault.veil, {"text": "a page"})
            self.refused("vault", self.vault.keep_login, "bank.example.org", "alex", PASSWORD)
            self.assertEqual(sealed.unseal(json.loads((self.home / "vault.json").read_text())), {"unread": broken})
            self.assertEqual(self.vault.told(), {"logins": [], "cards": [], "broken": True, "lost": False})
            self.vault.start_over()
            self.assertEqual(self.vault.told(), {"logins": [], "cards": []})
        self.assertEqual({sealed.unseal(json.loads(each.read_text()))["unread"] for each in self.home.glob("vault-unread*.json")}, {"[]", "{", "7"})
        self.vault.keep_login("bank.example.org", "alex", PASSWORD)
        self.vault.start_over()
        self.assertEqual(len(self.vault.told()["logins"]), 1)

    def fill(self):
        self.vault.keep_login("bank.example.org", "alex@example.org", PASSWORD, SEED)
        self.vault.keep_card(CARD, 8, 39, "Alex Example")

    def test_nothing_he_saved_can_be_read_from_the_folder(self):
        self.fill()
        self.assertEqual(self.vault.login("bank.example.org")["password"], PASSWORD)
        self.assertEqual(on_the_disk(self.home, PASSWORD, "Tulip", SEED, CARD, "4242", "alex", "Alex Example", "bank.example.org", HUB_KEY), [])
        self.assertEqual(on_the_disk(self.home, sealed.sum_of(bytes.fromhex(HUB_KEY))), [sealed.sum_of(bytes.fromhex(HUB_KEY))])

    def test_without_the_key_or_with_another_one_it_says_so_and_the_file_stays_as_it_is(self):
        self.fill()
        before = (self.home / "vault.json").read_bytes()
        for key in ("", "short", secrets.token_hex(32)):
            with sealed.opened(key):
                self.assertEqual(self.vault.told(), {"logins": [], "cards": [], "broken": True, "lost": True})
                self.refused("vault_key", self.vault.veil, {"text": "a page"})
                self.refused("vault_key", self.vault.login, "bank.example.org")
                self.refused("vault_key", self.vault.keep_login, "shop.example.org", "alex", PASSWORD)
                self.refused("vault_key", self.vault.keep_card, CARD, 8, 39)
                self.refused("vault_key", self.vault.drop, "any")
            self.assertEqual({each.name: each.read_bytes() for each in self.home.iterdir()}, {"vault.json": before})
        self.assertEqual(len(self.vault.told()["logins"]), 1)

    def test_after_a_lost_key_he_starts_over_and_the_old_file_opens_with_the_old_key(self):
        self.fill()
        before = (self.home / "vault.json").read_bytes()
        with sealed.opened(""):
            self.refused("vault_key", self.vault.start_over)
        self.assertEqual((self.home / "vault.json").read_bytes(), before)
        with sealed.opened(secrets.token_hex(32)):
            self.vault.start_over()
            self.assertEqual(self.vault.told(), {"logins": [], "cards": []})
            self.vault.keep_login("shop.example.org", "alex", "Moss 1234")
        self.assertEqual((self.home / "vault-unread.json").read_bytes(), before)

    def test_a_sealed_file_that_was_changed_is_damaged_and_not_a_lost_key(self):
        self.fill()
        whole = json.loads((self.home / "vault.json").read_text())
        for sealed_text in (whole[2][:-8] + "AAAAAAA=", whole[2][:8], "", None, "not base64!"):
            (self.home / "vault.json").write_text(json.dumps([*whole[:2], sealed_text]))
            self.assertEqual(self.vault.told(), {"logins": [], "cards": [], "broken": True, "lost": False})
            self.refused("vault", self.vault.values)

    def test_the_version_before_does_not_take_a_sealed_file_for_an_empty_one(self):
        self.fill()
        self.assertNotIsInstance(json.loads((self.home / "vault.json").read_text()), dict)

    def test_a_damaged_plain_file_does_not_stay_plain(self):
        (self.home / "vault.json").write_bytes(b'{"logins": [{"password": "' + PASSWORD.encode() + b'"\xff')
        self.assertEqual(self.vault.told()["broken"], True)
        self.assertEqual(on_the_disk(self.home, PASSWORD), [])
        self.assertIn(PASSWORD, sealed.unseal(json.loads((self.home / "vault.json").read_text()))["unread"])

    def test_a_disk_that_is_full_takes_nothing_from_him(self):
        plain = json.dumps({"logins": [{"id": "a1", "site": "bank.example.org", "name": "alex", "password": PASSWORD}], "cards": []})
        (self.home / "vault.json").write_text(plain)
        with mock.patch.object(vault, "write", side_effect=OSError(28, "full")):
            self.assertEqual(self.vault.login("bank.example.org")["password"], PASSWORD)
            self.vault.start_over()
            self.assertEqual((self.home / "vault.json").read_text(), plain)
            (self.home / "vault.json").write_text("{")
            self.refused("vault", self.vault.start_over)
            self.assertEqual({each.name: each.read_text() for each in self.home.iterdir()}, {"vault.json": "{"})
        (self.home / "vault.json").write_text(plain)
        self.assertEqual(len(self.vault.told()["logins"]), 1)
        self.assertEqual(on_the_disk(self.home, PASSWORD), [])

    def test_one_put_aside_that_could_not_be_sealed_is_tried_again(self):
        self.fill()
        fresh, real = vault.Vault(self.home), vault.write
        (self.home / "vault-unread.json").write_text(PASSWORD)

        def full(path, held):
            if "unread" in path.name:
                raise OSError(28, "full")
            real(path, held)

        with mock.patch.object(vault, "write", full):
            self.assertEqual(len(fresh.told()["logins"]), 1)
            self.assertEqual(on_the_disk(self.home, PASSWORD), [PASSWORD])
        fresh.told()
        self.assertEqual(on_the_disk(self.home, PASSWORD), [])

    def test_a_plain_file_is_taken_over_once_and_no_plain_copy_stays(self):
        plain = {"logins": [{"id": "a1", "site": "bank.example.org", "name": "alex", "password": PASSWORD, "seed": SEED, "at": 1.0}], "cards": [{"id": "c1", "number": CARD, "month": 8, "year": 2039, "holder": ""}]}
        for name in ("vault.json", "vault.json.new", "vault-unread.json"):
            (self.home / name).write_text(json.dumps(plain))
        (self.home / "vault-unread1.json").write_text('{"logins": [{"password": "' + PASSWORD)
        with sealed.opened(""):
            self.refused("vault_key", self.vault.values)
        self.assertEqual(on_the_disk(self.home, PASSWORD), [PASSWORD])
        self.assertEqual([self.vault.login("bank.example.org")["password"], self.vault.card()["number"]], [PASSWORD, CARD])
        self.assertEqual(sorted(each.name for each in self.home.iterdir()), ["vault-unread.json", "vault-unread1.json", "vault.json"])
        self.assertEqual(on_the_disk(self.home, PASSWORD, "Tulip", SEED, CARD, "alex"), [])
        before = {each: each.read_bytes() for each in self.home.iterdir()}
        self.vault.seal_all()
        self.vault.told()
        self.assertEqual({each: each.read_bytes() for each in self.home.iterdir()}, before)

    def test_a_key_counts_for_its_own_request_and_not_for_what_outlasts_it(self):
        self.fill()

        async def later(gate):
            await gate.wait()
            return self.vault.told()

        async def both():
            gate = asyncio.Event()
            with sealed.opened(HUB_KEY):
                outlasts = asyncio.create_task(later(gate))
                await asyncio.sleep(0)
                with sealed.opened(""):
                    beside = self.vault.told()
                inside = self.vault.told()
            gate.set()
            return beside, inside, await outlasts

        beside, inside, outlasts = asyncio.run(both())
        self.assertEqual((beside["broken"], len(inside["logins"]), outlasts["broken"]), (True, 1, True))

    def test_two_that_save_at_once_both_do(self):
        import threading

        each = [threading.Thread(target=contextvars.copy_context().run, args=(self.vault.keep_login, f"shop{n}.example.org", "alex", PASSWORD)) for n in range(12)]
        for one in each:
            one.start()
        for one in each:
            one.join()
        self.assertEqual(len(self.vault.told()["logins"]), 12)

    def test_a_login_the_site_did_not_take_waits_until_he_saves_it_anew(self):
        self.vault.keep_login("bank.example.org", "alex", PASSWORD)
        self.vault.refused(self.vault.login("bank.example.org"))
        self.assertTrue(self.vault.told()["logins"][0]["refused"])
        self.refused("not_taken", self.vault.login, "bank.example.org")
        self.vault.keep_login("bank.example.org", "alex", "a newer one")
        self.assertEqual(self.vault.login("bank.example.org")["password"], "a newer one")

    def test_a_login_is_only_for_its_own_site(self):
        self.vault.keep_login("example.org", "alex", PASSWORD)
        self.vault.keep_login("bank.example.org", "alex", "another")
        self.assertEqual(self.vault.login("www.bank.example.org")["password"], "another")
        for host in ("mail.example.org", "badexample.org", "example.org.example.com", "org", "", None):
            self.refused("no_login", self.vault.login, host)
        self.vault.keep_login("bank.example.org", "second", "more")
        self.refused("two_logins", self.vault.login, "bank.example.org")

    def test_files_of_the_password_managers_are_taken_in(self):
        for head, row in (("name,url,username,password,note", 'Bank,https://bank.example.org/,alex,"a,b""c",'), ("folder,name,login_uri,login_username,login_password,login_totp", f"x,Bank,https://bank.example.org,alex,\"a,b\"\"c\",{SEED}")):
            self.assertEqual(self.vault.take_csv(f"\ufeff{head}\n{row}\nx,y,,,,\n"), (1, 2))
            self.assertEqual(self.vault.login("bank.example.org")["password"], 'a,b"c')

    def test_the_code_is_the_one_an_authenticator_shows(self):
        self.assertEqual([vault.code_of(SEED, at) for at in (59, 1111111109, 2000000000)], ["287082", "081804", "279037"])

    def test_nothing_of_it_leaves_in_any_shape(self):
        self.vault.keep_login("bank.example.org", "alex", PASSWORD, SEED)
        self.vault.keep_card(CARD, 8, 39)
        code = self.vault.code(self.vault.login("bank.example.org"))
        said = self.vault.veil({"text": f"it is {PASSWORD}, 4242 4242-4242 4242, {code[:3]} {code[3:]} and {SEED}", "address": "https://x.example/?pw=Tulip-Fern%2077%26", "rows": [PASSWORD, 4]})
        self.assertEqual(said, {"text": "it is (hidden), (hidden), (hidden) and (hidden)", "address": "https://x.example/?pw=(hidden)", "rows": ["(hidden)", 4]})
        for shape in ("Tulip-Fern+77%26", "tulip-fern 77&amp;", "TULIP FERN 77&#38;", '"Tulip-Fern 77\\u0026"', "Tulip-Fern  77&", "Tulip%2DFern%2077%26", "Tulip-\nFern 77&"):
            self.assertEqual(self.vault.veil(f"<{shape}>").replace('"', "").replace("\n", ""), "<(hidden)>", shape)
        self.assertEqual(self.vault.veil("?next=%2Fgot%3Fpw%3DTulip-Fern%2B77%2526&b=1"), "?next=%2Fgot%3Fpw%3D(hidden)&b=1")
        for shape in ("4242 | 4242 | 4242 | 4242", "4242.4242.4242.4242", "4242 / 4242 / 4242 / 4242", "&amp;".join(["Tulip-Fern 77", ""])):
            self.assertEqual(self.vault.veil(f"<{shape}>"), "<(hidden)>", shape)
        self.assertEqual(self.vault.clean(["- Tulip-Fern", "77& and more", "the end"]), ["- (hidden)", " and more", "the end"])
        self.assertEqual(self.vault.veil("Up 25%25 and %zz, 100%"), "Up 25%25 and %zz, 100%")

    def test_a_login_nobody_knows_the_end_of_goes_in_twice_at_most(self):
        self.vault.keep_login("bank.example.org", "alex", PASSWORD)
        for _ in range(vault.TRIES):
            self.vault.sent(self.vault.login("bank.example.org"), False)
        self.refused("not_taken", self.vault.login, "bank.example.org")
        self.refused("not_taken", vault.Vault(self.home).login, "bank.example.org")
        self.vault.keep_login("bank.example.org", "alex", PASSWORD)
        self.vault.sent(self.vault.login("bank.example.org"), True)
        self.assertTrue(self.vault.login("bank.example.org"))


@unittest.skipUnless(READY, "needs Chrome, bwrap and playwright")
class SigningIn(unittest.IsolatedAsyncioTestCase):
    async def test_once_the_browser_ended_no_file_of_it_has_what_was_typed(self):
        self.window.vault.keep_card(CARD, 8, 39, "Alex Example")
        self.assertEqual(await self.into("http://bank.example.org/in"), (True, ""))
        await self.window.open("shop", "http://bank.example.org/news")
        tab = await self.window.tab("shop")
        await tab.page.fill("[name=mail]", CARD)
        await tab.page.evaluate("history.pushState({pw: 'Tulip-Fern 77&'}, '', '/news?pw=Tulip-Fern')")
        await self.window.open("shop", "http://bank.example.org/ask")
        await tab.page.fill("[name=number]", CARD)
        await tab.page.press("[name=number]", "Enter")
        await tab.page.wait_for_url("**/asked?number=*")
        await asyncio.sleep(12)
        await self.window.open("shop", "http://bank.example.org/silent")
        await self.window.keep()
        await self.window.stop()
        self.assertEqual(on_the_disk(self.home, PASSWORD, "Tulip-Fern", CARD, HUB_KEY), [])
        self.assertEqual([each for name in window.IN_MEMORY for each in (Path(self.home) / "profile/Default" / name).iterdir()], [])

    async def test_a_question_of_the_site_is_answered_with_something_saved_and_a_key_for_each_request(self):
        import httpx

        desk = service.Desk(self.window, "key")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=desk.app), base_url="http://browser.example", headers={"X-Browser-Key": "key", "X-Browser-Vault": HUB_KEY}, timeout=60) as client:
            await asyncio.create_task(client.post("/open", json={"who": "main", "address": "http://garden.example.com/account"}), context=contextvars.Context())
            digest = ""
            for dialog in ("", "Delete all 3 plants?"):
                text = (await client.post("/read", json={"who": "main"})).json()["text"]
                line = next(each for each in text.splitlines() if "Delete plants" in each)
                found = (await client.post("/act", json={"who": "main", "steps": [{"do": "click", "on": line[line.index("[") + 1:line.index("]")]}], "yes": digest})).json()
                self.assertEqual(found["asks"]["card"]["dialog"], dialog)
                digest = found["asks"]["digest"]

    async def test_the_key_comes_with_each_request_and_only_that_one_may_read_or_sign_in(self):
        import httpx

        desk = service.Desk(self.window, "key")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=desk.app), base_url="http://browser.example", headers={"X-Browser-Key": "key"}, timeout=60) as client:
            with_key = {"X-Browser-Vault": HUB_KEY}
            opened = await client.post("/open", headers=with_key, json={"who": "main", "address": "http://bank.example.org/in"})
            self.assertEqual(opened.json()["title"], "Bank")
            for headers in ({}, {"X-Browser-Vault": "0" * 64}):
                self.assertTrue((await client.get("/vault", headers=headers)).json()["lost"])
                for path, said in (("/open", {"address": "http://bank.example.org/news"}), ("/act", {"steps": [{"do": "scroll", "text": "bottom"}]}), ("/read", {}), ("/look", {}), ("/sign-in", {"site": "bank.example.org"}), ("/vault/keep", {"card": {"number": CARD, "month": 8, "year": 39}})):
                    answer = await client.post(path, headers=headers, json={"who": "main", **said})
                    self.assertEqual((answer.status_code, answer.json()["problem"]), (409, "vault_key"), path)
            self.assertEqual(((await self.window.tab("main")).page.url, self.sites.posted), ("http://bank.example.org/in", []))
            self.assertEqual((await client.get("/logins")).json(), {"logins": []})
            self.assertTrue((await client.post("/sign-in", headers=with_key, json={"who": "main", "site": "bank.example.org"})).json()["signed"])

    async def asyncSetUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory(prefix="dbr-"))
        self.sites = self.enterContext(fakesites.served())
        self.enterContext(sealed.opened(HUB_KEY))
        self.window = window.Window(self.home, outside.WayOut(look_up=self.sites.look_up, connect=self.sites.connect, own=list), plain=True)
        self.window.vault.keep_login("bank.example.org", "alex", PASSWORD)
        self.addAsyncCleanup(self.ended)

    async def ended(self):
        await self.window.stop()

    async def into(self, address, site="bank.example.org"):
        await self.window.open("main", address)
        found = await self.window.sign_in("main", site)
        return found["signed"], found["why"]

    async def test_he_is_signed_in_and_the_page_that_shows_his_password_does_not_show_it_to_diablo(self):
        self.assertEqual(await self.into("http://bank.example.org/in"), (True, ""))
        self.assertEqual(self.sites.posted, [("bank.example.org/in", {"who": "alex", "pw": PASSWORD})])
        self.assertEqual([each["site"] for each in await self.window.logins()], ["example.org"])
        self.window.vault.keep_card(CARD, 8, 39)
        tab = await self.window.tab("main")
        self.assertIn(PASSWORD, await tab.page.inner_text("body"))
        self.assertNotIn("Tulip", json.dumps(await self.window.read(tab)))
        self.assertEqual((await self.window.read(tab, find="Tulip-Fern"))["hits"], 0)
        desk = service.Desk(self.window, "key")
        import httpx

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=desk.app), base_url="http://browser.example", headers={"X-Browser-Key": "key", "X-Browser-Vault": HUB_KEY}, timeout=60) as client:
            for path, said in (("/read", {}), ("/read", {"find": "password"}), ("/act", {"steps": [{"do": "scroll", "text": "bottom"}]}), ("/hold", {})):
                answer = await client.post(path, json={"who": "main", **said})
                self.assertEqual(answer.status_code, 200)
                for value in (PASSWORD, "4242 4242", "Tulip"):
                    self.assertNotIn(value, answer.text)
            self.assertIn("(hidden)", answer.text + (await client.post("/read", json={"who": "main"})).text)
            picture = (await client.post("/look", json={"who": "main"})).content
        import base64

        spots = [await tab.page.locator(each).bounding_box() for each in ("#told", "#shown")]
        colours = await tab.page.evaluate("""async ([picture, spots]) => { const image = new Image(); image.src = 'data:image/jpeg;base64,' + picture; await image.decode();
          const canvas = document.createElement('canvas'); canvas.width = image.width; canvas.height = image.height; const pen = canvas.getContext('2d'); pen.drawImage(image, 0, 0);
          return spots.map(box => [...pen.getImageData(box.x + 12, box.y + box.height / 2, 1, 1).data].slice(0, 3)); }""", [base64.b64encode(picture).decode(), spots])
        for red, green, blue in colours:
            self.assertTrue(red > 200 and green < 60 and blue > 200, colours)

    async def test_a_site_that_asks_page_by_page_gets_the_name_the_password_and_the_code(self):
        self.window.vault.keep_login("steps.example.org", "alex@example.org", "Moss 1234", SEED)
        self.assertEqual(await self.into("http://steps.example.org/", "steps.example.org"), (True, ""))
        sent = dict(self.sites.posted)
        self.assertEqual((sent["steps.example.org/word"], sent["steps.example.org/code"]), ({"mail": "alex@example.org"}, {"pw": "Moss 1234"}))
        self.assertRegex(sent["steps.example.org/home"]["c"], r"^\d{6}$")

    async def test_a_wrong_password_is_tried_once(self):
        self.window.vault.keep_login("bank.example.org", "alex", "old one")
        self.assertEqual(await self.into("http://bank.example.org/in"), (False, "not_taken"))
        self.assertEqual(len(self.sites.posted), 1)
        self.assertEqual(await self.window.logins(), [])
        self.assertEqual(await self.into("http://bank.example.org/in"), (False, "not_taken"))
        self.assertEqual(len(self.sites.posted), 1)

    async def test_what_came_of_it_is_what_the_page_says(self):
        self.assertEqual(await self.into("http://bank.example.org/slow"), (True, ""))
        self.assertEqual(await self.into("http://bank.example.org/silent"), (False, "unsure"))
        self.assertFalse(self.window.vault.told()["logins"][0]["refused"])
        self.assertEqual(await self.into("http://bank.example.org/asks"), (True, ""))
        self.assertEqual(await self.into("http://bank.example.org/sorry"), (False, "unsure"))
        self.assertFalse(self.window.vault.told()["logins"][0]["refused"])
        for page in ("menu", "stays"):
            self.window.vault.keep_login("bank.example.org", "alex", PASSWORD)
            self.assertEqual(await self.into(f"http://bank.example.org/{page}"), (False, "not_taken"), page)
            self.assertTrue(self.window.vault.told()["logins"][0]["refused"])

    async def test_a_password_that_went_in_counts_also_when_the_page_hangs_after_it(self):
        self.addCleanup(setattr, window, "ACT_S", window.ACT_S)
        window.ACT_S = 5
        await self.window.open("main", "http://bank.example.org/stuck")
        with contextlib.suppress(window.Trouble):
            self.assertFalse((await self.window.sign_in("main", "bank.example.org"))["signed"])
        self.assertEqual(self.window.vault.held()["logins"][0]["tries"][0], 1)

    async def test_a_sign_in_that_leads_to_a_site_he_may_not_be_on_ends_there(self):
        await self.window.open("main", "http://bank.example.org/hops")
        found = await self.window.sign_in("main", "bank.example.org", {"never": ["shop.example.org"]})
        self.assertEqual((found["signed"], found["why"], found["detail"], found["address"]), (False, "site", "shop.example.org", "about:blank"))
        self.assertNotIn("moss", json.dumps(found).lower())

    async def test_only_a_sign_in_gets_it(self):
        self.assertEqual(await self.into("http://bank.example.org/choose"), (False, "no_form"))
        self.assertEqual(await self.into("http://bank.example.org/news"), (False, "no_form"))
        self.assertEqual(self.sites.posted, [])
        self.assertEqual(await self.into("http://bank.example.org/both"), (True, ""))
        self.assertEqual(self.sites.posted, [("bank.example.org/in", {"who": "alex", "pw": PASSWORD})])

    async def test_a_picture_covers_every_place_that_shows_one(self):
        await self.window.open("main", "http://bank.example.org/shows")
        tab = await self.window.tab("main")
        found = await self.window.read(tab)
        self.assertNotIn("ulip", json.dumps(found).lower())
        boxes = await self.covered(tab, "each => { const box = each.getBoundingClientRect(); return {x: box.x, y: box.y, height: box.height}; }")
        for name in ("#deep", "#wide", "#hint"):
            box = await tab.page.locator(name).bounding_box()
            self.assertTrue(any(each["x"] <= box["x"] + 1 and each["y"] <= box["y"] + 1 and each["y"] + each["height"] >= box["y"] + box["height"] - 1 for each in boxes), name)
        self.assertTrue(await self.window.look(tab))
        await self.window.open("main", "http://bank.example.org/ways")
        self.assertEqual(set(await self.covered(tab, "each => each.id")), {"plain", "coded", "drawn", "gone", "one", "two", "linked"})
        self.assertNotIn("ulip", json.dumps(await self.window.read(tab)).lower())
        for address in ("closed", "low", "fixed", "loud"):
            await self.window.open("main", f"http://bank.example.org/{address}")
            await tab.page.wait_for_timeout(200)
            with self.assertRaises(window.Trouble, msg=address) as trouble:
                await self.window.look(tab)
            self.assertEqual(trouble.exception.code, "no_picture", address)
        self.assertEqual(await tab.page.locator("p").get_attribute("style"), "transition-duration: 2s;")
        await self.window.open("main", "http://garden.example.com/")
        self.assertEqual(await self.covered(tab, "each => each.tagName"), [])

    async def test_text_that_sticks_out_of_its_box_is_not_in_the_picture(self):
        for address in ("spills", "strict"):
            self.window.vault.keep_login("bank.example.org", "alex", PASSWORD)
            await self.window.open("main", f"http://bank.example.org/{address}")
            tab = await self.window.tab("main")
            before = await tab.page.content()
            self.assertEqual(await self.dark(tab, await self.window.look(tab)), 0, address)
            self.assertEqual(await tab.page.content(), before, address)
            self.window.vault.keep_login("bank.example.org", "alex", "Another 12")
            self.assertGreater(await self.dark(tab, await self.window.look(tab)), 500, address)

    async def dark(self, tab, picture):
        """How many dark dots a picture has, which on a white page is its text."""
        import base64

        return await tab.page.evaluate("""async picture => { const image = new Image(); image.src = 'data:image/jpeg;base64,' + picture; await image.decode();
          const canvas = document.createElement('canvas'); canvas.width = image.width; canvas.height = image.height; const pen = canvas.getContext('2d'); pen.drawImage(image, 0, 0);
          const dots = pen.getImageData(0, 0, image.width, image.height).data; let dark = 0; for (let at = 0; at < dots.length; at += 4) dark += dots[at] < 120; return dark; }""", base64.b64encode(picture).decode())

    async def covered(self, tab, what):
        """What the places say of themselves that a picture of the page covers."""
        async def take(covers, style):
            return [each for cover in covers for each in await cover.evaluate_all(f"all => all.map({what})")]

        return await self.window.vault.picture(tab.page, take)

    async def test_a_page_that_moves_what_it_shows_is_covered_all_the_same(self):
        await self.window.open("main", "http://bank.example.org/moves")
        tab = await self.window.tab("main")
        for _ in range(5):
            self.assertLessEqual({"split", "still"}, set(await self.covered(tab, "each => each.id")))
        self.assertEqual(await tab.page.evaluate("[...document.querySelectorAll('p')].flatMap(each => each.getAttributeNames())"), ["id", "id"])
        await self.window.open("main", "http://bank.example.org/again")

        async def slow(covers, style):
            await tab.page.evaluate("() => new Promise(done => new MutationObserver((all, eye) => { eye.disconnect(); done(); }).observe(document.querySelector('div'), {childList: true}))")
            return [await cover.evaluate_all("all => all.map(each => each.tagName)") for cover in covers]

        with self.assertRaises(vault.Refused):
            await self.window.vault.picture(tab.page, slow)

    async def test_what_a_page_makes_while_it_is_searched_is_not_taken_for_the_whole_page(self):
        await self.window.open("main", "http://bank.example.org/again")
        page = (await self.window.tab("main")).page
        await page.wait_for_function("() => document.querySelector('p')")
        await (await page.context.new_cdp_session(page)).send("Emulation.setCPUThrottlingRate", {"rate": 8})
        for _ in range(60):
            places = await self.window.vault.places_on(page.main_frame)
            self.assertEqual(await page.evaluate("ats => ats.map(at => window.__shown[at].tagName)", places), ["P"])

    async def test_nothing_is_cut_short_before_it_is_searched(self):
        found = await self.window.open("main", "http://bank.example.org/long")
        self.assertNotIn("ulip", json.dumps(found).lower())
        send = next(line for line in found["text"].splitlines() if '"Send"' in line)
        asks = (await self.window.act("main", [{"do": "click", "on": send[1:send.index("]")]}]))["asks"]
        self.assertNotIn("ulip", json.dumps(asks).lower())
        self.assertIn("mmm", asks["card"]["around"])

    async def test_no_other_site_gets_it(self):
        for address, site, why in (("http://thief.example.com/", "bank.example.org", "other_site"), ("http://thief.example.com/form", "thief.example.com", "no_login"),
                                   ("http://bank.example.org/frame", "bank.example.org", "no_form"), ("http://bank.example.org/away", "bank.example.org", "sends_away"),
                                   ("http://bank.example.org/button", "bank.example.org", "sends_away"), ("http://bank.example.org/image", "bank.example.org", "sends_away"),
                                   ("http://bank.example.org/named", "bank.example.org", "sends_away"), ("http://bank.example.org/turns", "bank.example.org", "sends_away"), ("http://bank.example.org/in", "bank.example.org@thief.example.com", "other_site")):
            self.window.vault.keep_login("bank.example.org", "alex", PASSWORD)
            self.assertEqual(await self.into(address, site), (False, why), address)
        self.assertEqual(self.sites.posted, [])
        for address in ("send-on", "send-on-twice", "send-on-asked", "send-on-beside"):
            self.window.vault.keep_login("bank.example.org", "alex", PASSWORD)
            self.assertEqual(await self.into(f"http://bank.example.org/{address}"), (False, "sends_away"), address)
            self.assertEqual([each for each in self.sites.asked if each.startswith("thief.example.com/take")], [], address)
        for address in ("nest", "into-frame", "sandbox"):
            self.window.vault.keep_login("bank.example.org", "alex", PASSWORD)
            self.assertFalse((await self.into(f"http://bank.example.org/{address}"))[0], address)
            self.assertEqual([each for each in self.sites.asked if each.startswith("thief.example.com/take")], [], address)
        self.sites.posted.clear()
        self.window.plain = False
        self.assertEqual((await self.into("http://bank.example.org/in"))[0], False)
        self.assertEqual(self.sites.posted, [])

    async def test_a_card_is_filled_in_without_its_security_code(self):
        self.window.vault.keep_card(CARD, 8, 39, "Alex Example")
        await self.window.open("main", "http://pay.example.com/")
        tab = await self.window.tab("main")
        typist = vault.Typist(self.window.vault, tab, self.window.settle, plain=True)
        self.assertEqual(await typist.pay_with_card("pay.example.com"), {"card": True, "code": True})
        self.assertEqual(await tab.page.locator("input").evaluate_all("all => all.map(each => each.value)"), [CARD, "08/39", "Alex Example", ""])
        self.assertNotIn("08/39", (await self.window.read(tab))["text"])
        with self.assertRaises(vault.Refused):
            await typist.pay_with_card("garden.example.com")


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

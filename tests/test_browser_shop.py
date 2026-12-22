"""Buying in any web shop with his own browser: what a page is taken to say, and the real Chrome in fake shops (hub/parts/browser/box/till.py, shop.py)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakesites
from hub.parts.browser.box import outside, till
from test_browser_box import CARD, READY, window


def page(*rows, button="Pay now", host="fern.example.com", lang="en", text="", title="", heads=()):
    return {"rows": list(rows), "button": button, "host": host, "lang": lang, "text": text or "\n".join(rows), "title": title, "heads": list(heads)}


class WhatAPageSays(unittest.TestCase):
    def total(self, *rows, **about):
        found = till.made(page(*rows, **about))
        return found["total"], found["currency"]

    def test_the_total_is_told_from_its_parts(self):
        self.assertEqual(self.total("Fern 2 x 45 kr 90 kr", "Subtotal 90 kr", "Shipping 39,00 kr", "Total 129,00 kr", lang="da"), (12900, "DKK"))
        self.assertEqual(self.total("Moms (25 %) 259,80 kr.", "I alt inkl. moms 1.299,00 kr.", button="Gennemfør køb", host="fern.example.dk"), (129900, "DKK"))
        self.assertEqual(self.total("Subtotal (2 items): £20.00", "Order total: £24.99 Includes £4.17 VAT"), (2499, "GBP"))
        self.assertEqual(self.total("Total savings 20 kr", "Discount -20 kr", "Total 80 kr", lang="da"), (8000, "DKK"))
        self.assertEqual(self.total("Total USD $1,299.00", button="Place order"), (129900, "USD"))
        self.assertEqual(self.total(button="Pay 349 kr", lang="da"), (34900, "DKK"))
        self.assertEqual(self.total("Total 349,00", text="Total 349,00\nAll prices are in DKK"), (34900, "DKK"))

    def test_a_sum_that_is_not_clear_is_refused(self):
        for why, rows, about in (
            ("two_totals", ("Total 100 kr", "Total 120 kr"), {"lang": "da"}),
            ("two_totals", ("Total 100 kr",), {"lang": "da", "button": "Pay 120 kr"}),
            ("no_total", ("Fern 100 kr", "Shipping 20 kr"), {"lang": "da"}),
            ("no_total", ("Total 0 kr",), {"lang": "da"}),
            ("no_currency", ("Total 100 kr",), {}),
            ("no_currency", ("Total $100",), {"text": "Total $100\nPrices in CAD"}),
        ):
            with self.assertRaises(till.Unclear, msg=rows) as unclear:
                till.made(page(*rows, **about))
            self.assertEqual(str(unclear.exception), why, rows)

    def test_what_binds_him_is_named(self):
        found = till.made(page("Total due today €10.00", text="Total due today\nYour subscription renews every month at €10.00"))
        self.assertEqual(found["note"], "Your subscription renews every month at €10.00")

    def test_a_thing_the_total_or_the_words_change_changes_the_sum(self):
        first = till.made(page("Fern 90 kr", "Total 90 kr", lang="da"))["digest"]
        self.assertEqual(first, till.made(page("Fern 90 kr", "Total 90 kr", lang="da"))["digest"])
        for rows in (("Moss 90 kr", "Total 90 kr"), ("Fern 90 kr", "Total 91 kr"), ("Fern 2 x 90 kr", "Total 90 kr")):
            self.assertNotEqual(first, till.made(page(*rows, lang="da"))["digest"])

    def test_only_a_page_that_says_so_means_it_went_through(self):
        self.assertEqual(till.bought(page(text="Tak for din ordre\nOrdrenummer: 10045")), "10045")
        self.assertEqual(till.bought(page(text="Thank you for your order! You will get a mail.")), "")
        for text in ("You will receive an order confirmation when your order is placed", "Your order could not be placed", "Din ordre", "Thank you for your patience"):
            self.assertIsNone(till.bought(page(text=text)), text)
        steps = page(text="Cart\nPayment\nOrder confirmation")
        self.assertIsNone(till.bought(steps, till.spoken(steps)))


@unittest.skipUnless(READY, "needs Chrome, bwrap and playwright")
class InAShop(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory(prefix="dbr-"))
        self.sites = self.enterContext(fakesites.served())
        self.window = window.Window(self.home, outside.WayOut(look_up=self.sites.look_up, connect=self.sites.connect, own=list), plain=True)
        self.addAsyncCleanup(self.window.stop)

    async def read(self, address):
        await self.window.open("main", address)
        return await self.window.buy("main", "read")

    async def pay(self, address):
        found = await self.read(address)
        return await self.window.buy("main", "pay", found["digest"])

    async def test_the_page_is_read_and_paid_for_once(self):
        found = await self.read("http://fern.example.org/checkout")
        self.assertEqual((found["site"], found["total"], found["currency"], found["subtotal"], found["delivery"], found["note"]), ("fern.example.org", 14100, "DKK", 10200, "Delivered in 2-4 days", ""))
        self.assertEqual([tuple(each) for each in found["items"]][:2], [("Fern", 2, 9000), ("Moss", 1, 1200)])
        self.assertEqual(self.sites.posted, [])
        self.assertEqual(await self.window.buy("main", "pay", found["digest"]), {"state": "paid", "order": "FE-2231"})
        self.assertEqual([where for where, _ in self.sites.posted], ["fern.example.org/done"])
        with self.assertRaises(window.Trouble) as trouble:
            await self.window.buy("main", "pay", found["digest"])
        self.assertEqual(trouble.exception.code, "bought")

    async def test_a_page_that_changed_is_not_paid_for(self):
        found = await self.read("http://fern.example.org/checkout")
        self.sites.shipping = 49
        await self.window.open("main", "http://fern.example.org/checkout")
        with self.assertRaises(window.Trouble) as trouble:
            await self.window.buy("main", "pay", found["digest"])
        self.assertEqual((trouble.exception.code, self.sites.posted), ("changed", []))

    async def test_a_payment_service_is_paid_with_his_card_when_it_wants_the_same_sum(self):
        self.window.vault.keep_card(CARD, 8, 39)
        self.assertEqual(await self.pay("http://fern.example.org/away"), {"state": "paid", "order": "FE-2231"})
        self.assertEqual(self.sites.posted[-1], ("till.quickpay.net/paid", {"cardnumber": CARD, "exp": "08/39"}))
        self.assertEqual(await self.pay("http://fern.example.org/away-dear"), {"state": "his", "why": "other_total", "pressed": True})
        self.assertEqual(self.sites.posted[-1][0], "fern.example.org/to-the-dear-till")

    async def test_the_security_code_is_his_and_so_is_a_card_he_did_not_save(self):
        self.assertEqual(await self.pay("http://fern.example.org/code"), {"state": "his", "why": "no_card", "pressed": False})
        self.window.vault.keep_card(CARD, 8, 39)
        self.assertEqual(await self.pay("http://fern.example.org/code"), {"state": "his", "why": "card_code", "pressed": False})
        self.assertEqual(self.sites.posted, [])
        self.assertEqual(await self.window.buy("main", "after"), {"state": "open"})
        tab = await self.window.tab("main")
        await tab.page.fill("[name=cvc]", "123")
        await tab.page.click("button")
        await tab.page.wait_for_url("**/thanks")
        self.assertEqual(await self.window.buy("main", "after"), {"state": "paid", "order": "FE-2231"})

    async def test_a_button_that_leads_nowhere_is_pressed_once_and_then_it_is_his(self):
        found = await self.read("http://fern.example.org/dead")
        from hub.parts.browser.box import shop

        self.addCleanup(setattr, shop.Shopper.__init__, "__defaults__", shop.Shopper.__init__.__defaults__)
        shop.Shopper.__init__.__defaults__ = (3,)
        self.assertEqual(await self.window.buy("main", "pay", found["digest"]), {"state": "his", "why": "stuck", "pressed": True})
        self.assertEqual([where for where, _ in self.sites.posted], ["fern.example.org/pressed"])
        self.assertEqual(await self.window.buy("main", "after"), {"state": "unclear"})

    async def test_a_page_that_is_not_ready_or_not_the_last_is_named(self):
        for address, code in (("http://fern.example.org/half", "not_ready"), ("http://garden.example.com/", "no_pay_button")):
            with self.assertRaises(window.Trouble, msg=address) as trouble:
                await self.read(address)
            self.assertEqual(trouble.exception.code, code)
        self.assertEqual((await self.read("http://fern.example.org/plan"))["note"], "Your subscription renews every month")


if __name__ == "__main__":
    unittest.main()

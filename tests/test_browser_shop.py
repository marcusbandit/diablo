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
from test_browser_box import CARD, HUB_KEY, READY, sealed, window

try:
    from hub.parts.browser.box import shop
except ImportError:
    shop = None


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

    def test_a_number_that_can_be_read_in_two_ways_is_never_guessed(self):
        for rows, about, total in (
            (("Total CHF 1\u2019299.00",), {"button": "Pay CHF 1\u2019299.00"}, (129900, "CHF")),
            (("Total items: 3", "Amount payable $1,299.00"), {}, (129900, "USD")),
            (("Total eks. mva 1 039,20 kr", "Å betale 1 299,00 kr"), {"lang": "nb"}, (129900, "NOK")),
            (("Total shipping 39 kr", "Total 1.299,00"), {"lang": "da"}, (129900, "DKK")),
            (("Total (2 items) £24.99",), {}, (2499, "GBP")),
            (("Free shipping over 499 kr", "Fern 90 kr", "Total 90 kr"), {"lang": "da"}, (9000, "DKK")),
            (("Fern 1.900 kr", "Discount -1.000 kr", "Total 900 kr"), {"lang": "da"}, (90000, "DKK")),
        ):
            self.assertEqual(self.total(*rows, **about), total, rows)
        for rows, about, why in (
            (("Total 2 € 45.00",), {}, "two_totals"), (("I alt 2 kr 1.299,00",), {"lang": "da"}, "two_totals"), (("Total $1299.5",), {}, "odd_total"),
            (("Total $12\u00a699",), {}, "odd_total"), (("Total 45 kr",), {"lang": "da", "button": "Pay 45.5 kr"}, "odd_total"), (("Fern 1.900 kr", "Total 900 kr"), {"lang": "da"}, "more_than_total"),
            ((*(f"Fern {n}a $1.00" for n in range(31)), "Total $31.00"), {}, "too_many"),
        ):
            with self.assertRaises(till.Unclear, msg=rows) as unclear:
                till.made(page(*rows, **about))
            self.assertEqual(str(unclear.exception), why, rows)

    def test_the_tax_the_shipping_and_a_discount_never_pass_for_the_total(self):
        for rows, lang, total in (
            (("Fern 149,00 kr", "Rabat -20,00 kr", "Total (inkl. 25,80 kr moms) 129,00 kr"), "da", 12900), (("Fern £29.99", "Discount -£5.00", "Total (incl. £4.17 VAT) £24.99"), "en", 2499),
            (("Fern 1 350 kr", "Rabatt -100 kr", "Frakt totalt 49 kr", "Totalsumma 1 299 kr"), "sv", 129900), (("Total inc VAT £24.99",), "en", 2499), (("Order total £24.99 (£4.17 VAT)",), "en", 2499),
            (("I alt 129,00 kr heraf moms 25,80 kr",), "da", 12900), (("Total 129,00 kr", "Heraf moms 25,80 kr."), "da", 12900), (("I alt | 2 | 129,00 kr",), "da", 12900),
            (("Fern 20 kr", "Fri levering over 499 kr", "Sum 20 kr"), "da", 2000), (("Free UK delivery over £50", "Total £20.00"), "en", 2000), (("Kostenloser Versand ab 49,00 €", "Summe 20,00 €"), "de", 2000),
            (("Totalsumma 129 kr",), "sv", 12900), (("Ordretotal 129 kr",), "nb", 12900), (("Fern 90 kr", "Varesum 90 kr", "Fragttotal 39 kr", "Total 129 kr"), "da", 12900),
        ):
            self.assertEqual(self.total(*rows, lang=lang)[0], total, rows)
        self.assertEqual(till.made(page("Total 129,00 kr", "Heraf moms 25,80 kr.", lang="da"))["items"], [])
        with self.assertRaises(till.Unclear) as unclear:
            self.total("Fern 1 350 kr", "Rabatt -100 kr", "Total 49 kr", lang="sv")
        self.assertEqual(str(unclear.exception), "more_than_total")

    def test_the_whole_of_what_is_charged_is_in_the_total(self):
        for lang, rows, total in (
            ("en", ("Fern $80.00", "Cart total $80.00", "Shipping $10.00", "Order total $90.00 or $15.00/mo with Affirm"), 9000), ("da", ("Fern 200 kr", "Kurv i alt 200 kr", "Fragt 49 kr", "I alt 249 kr eller 83 kr/md med ViaBill"), 24900),
            ("da", ("Fern 100 kr", "Total 100 kr", "Fragt 49 kr", "Total 149 kr inkl. moms, leveres om 3 dage"), 14900), ("nb", ("Fern 200 kr", "Rabatt -50 kr", "Sum 150 kr", "Frakt 49 kr", "Ordrebeløp 199 kr"), 19900),
            ("en", ("Subtotal $90.00", "Shipping $10.00", "Sales tax $8.00", "Total $108.00"), 10800), ("de", ("Summe 24,90 €", "Versand 5,00 €", "Gesamtsumme 29,90 €"), 2990), ("en", ("Basket total £50.00", "Delivery £10.00", "Total £60.00"), 6000),
            ("sv", ("Ordersumma 1 299 kr",), 129900), ("de", ("Rechnungsbetrag 54,99 €",), 5499), ("de", ("Zu zahlender Betrag 24,90 €",), 2490), ("da", ("Fern 129,00 kr", "Moms 25,80 kr", "I alt 129,00 kr"), 12900), ("en", ("Fern £24.99", "VAT £4.17", "Total £24.99"), 2499),
            ("da", ("Fern 90 kr", "Fragt 0 kr", "GLS hjem 49 kr", "Total 90 kr"), 9000), ("da", ("Fern 90 kr", "Fragt (fri over 499 kr) 49 kr", "Total 139 kr"), 13900), ("da", ("Fern 90 kr", "Fragt 39 kr", "Betalingsgebyr 5 kr", "Total 134 kr"), 13400),
            ("de", ("Käuferschutz bis 2.500 €", "Farn 24,90 €", "Gesamtsumme 24,90 €"), 2490), ("da", ("Fern Førpris 399 kr Nu 299 kr", "Total 299 kr"), 29900), ("en", ("Fern £129.00", "Orders over £50 ship free", "Total £129.00"), 12900),
            *((lang, ("Fern 129 kr", said, "Total 129 kr"), 12900) for lang, said in (("da", "Køb for 370 kr mere og få fri fragt"), ("da", "Du mangler 370 kr for at få gratis fragt"), ("sv", "Fraktfritt över 499 kr"), ("sv", "Handla för 370 kr till för fri frakt"), ("da", "Kredit op til 10.000 kr"))),
        ):
            self.assertEqual(self.total(*rows, lang=lang)[0], total, rows)
        for lang, rows in (
            ("nb", ("Fern 150 kr", "Sum 150 kr", "Frakt 49 kr")), ("nb", ("Sum 150 kr", "Frakt 49 kr")), ("nb", ("Fern 2 x 75 kr", "Sum 150 kr", "Frakt 49 kr")), ("nb", ("Fern 200 kr", "Rabatt -50 kr", "Sum 150 kr", "Frakt 49 kr", "Slutsaldo 199 kr")),
            ("en", ("Fern £20.00", "Total £20.00 excl. VAT", "VAT £4.00")), ("en", ("Fern £20.00", "Total £20.00", "VAT £4.00")), ("da", ("Fern 100 kr", "I alt 100,00 kr ekskl. moms", "Moms 25,00 kr")),
            ("en", ("Fern $100.00", "Total $100.00", "Sales tax $8.00")), ("en", ("Total $100.00", "Sales tax $8.00")), ("en", ("Fern $90.00", "Shipping $10.00", "Total $100.00", "Tax $8.00")),
            ("da", ("Fern 90 kr", "Fragt (fri over 499 kr) 49 kr", "Total 90 kr")), ("da", ("Fern 90 kr", "Fragt 39 kr", "Betalingsgebyr 5 kr", "Total 129 kr")), ("da", ("Kurv i alt 100 kr", "Rabat -20 kr", "Fragt 39 kr", "At betale 80 kr")),
        ):
            with self.assertRaises(till.Unclear, msg=rows) as unclear:
                self.total(*rows, lang=lang)
            self.assertIn(str(unclear.exception), ("not_all", "no_total"), rows)
        self.assertFalse(till.made(page("Shipping 49 kr", "Total 150 kr", lang="da"))["adds"])

    def test_an_amount_the_total_does_not_explain_is_shown_to_him(self):
        for rows, beyond in (
            (("Fern £20.00", "Basket total £20.00", "Delivery £4.99 (free for members)"), "Delivery £4.99 (free for members)"), (("Fern £20.00", "Total £20.00", "Delivery 4.99"), "Delivery 4.99"),
            (("Fern £20.00", "Total £20.00", "Pickup £0.00", "Home delivery £5.00", "Shipping £0.00"), "Home delivery £5.00"), (("Fern 2 x £10.00 £20.00", "Shipping £5.00", "Total £25.00", "VAT £4.17"), ""),
        ):
            self.assertEqual(till.made(page(*rows))["beyond"], beyond, rows)
        self.assertEqual(till.made(page("Fern 49 kr", "Mos 101 kr", "Fragt 49 kr", "I alt 150 kr", "Fri fragt i pakkeshop", lang="da"))["beyond"], "Fragt 49 kr")
        for said in ("Alle priser er ekskl. moms", "Prices exclude VAT", "Hertil kommer fragt", "Alle priser er ex. moms", "Moms tillægges", "Fragt tillægges", "All prices ex VAT", "All prices exc. VAT", "Tax charged separately", "Shipping calculated at next step", "Alle Preise zzgl. Versandkosten"):
            self.assertEqual(till.made(page("Total 100,00 kr", lang="da", text=f"Total 100,00 kr\n{said}"))["beyond"], said)
        for said in ("All prices include VAT", "Priser er inkl. moms"):
            self.assertEqual(till.made(page("Total 100,00 kr", lang="da", text=f"Total 100,00 kr\n{said}"))["beyond"], "")
        for lang, rows in (("de", ("Gesamt 100,00 €", "zzgl. MwSt. 19,00 €")), ("da", ("Total 100 kr", "Ekskl. moms 25,00 kr"))):
            with self.assertRaises(till.Unclear, msg=rows):
                self.total(*rows, lang=lang)
        many = till.made(page("Total £90.00", *(f"You save on fern number {n} in a very long clay pot with a saucer £{n}.00 back later" for n in range(31, 36)), "Delivery £4.99"))["beyond"]
        self.assertTrue(many.startswith("Delivery £4.99"), many)
        shown = [till.made(page("Fern £20.00", "Total £20.00", *more))["digest"] for more in ((), ("Delivery 4.99",))]
        self.assertNotEqual(*shown)

    def test_paying_again_is_shown_in_any_words_and_before_an_offer_of_credit(self):
        for said in ("Derefter 49 kr. hver måned", "Därefter 49 kr varje månad", "Then 49 kr every 4 weeks", "9,99 € jeden Monat"):
            note = till.made(page("Total 129 kr", lang="da", text=f"Total 129 kr\nAs low as 15 kr/mo with Affirm\n{said}"))["note"]
            self.assertTrue(note.startswith(said), note)
            self.assertIn("Affirm", note)

    def test_the_currency_is_not_taken_from_a_word_and_not_against_the_country(self):
        words = "Total 400 kr\nDet er nok den bedste bregne\nPå lager om 30 sek"
        self.assertEqual(self.total("Total 400 kr", lang="da", host="fern.example.dk", text=words), (40000, "DKK"))
        for about in ({"lang": "da", "text": "Total 400 kr\nPriser i SEK"}, {"lang": "sv", "host": "fern.example.dk"}):
            with self.assertRaises(till.Unclear):
                self.total("Total 400 kr", **about)
        for rows, about in ((("Total $90.00",), {"text": "Total $90.00\nAll prices are in Canadian dollars"}), (("Total $90.00",), {"text": "Total $90.00\nPrices are shown in NZ dollars"}), (("Total $90.00",), {"text": "Total $90.00\nCDN$"}), (("Total 90 kr",), {"lang": "da", "text": "Total 90 kr\nAlle priser er i svenske kroner"})):
            with self.assertRaises(till.Unclear, msg=about):
                self.total(*rows, **about)
        for about in ({"host": "fern.example.ca"}, {"host": "fern.com.au"}, {"lang": "en-NZ"}):
            with self.assertRaises(till.Unclear):
                self.total("Total $100", **about)

    def test_the_things_are_told_from_the_rest_and_a_gap_is_known(self):
        found = till.made(page("Gift card $50.00", "Pot Was $40.00 $30.00", "Dinner service set $90.00", "Moss $15.00 You save $5.00", "Total $185.00"))
        self.assertEqual(found["items"], [("Gift card", 0, 5000), ("Pot", 0, 3000), ("Dinner service set", 0, 9000), ("Moss", 0, 1500)])
        self.assertTrue(found["adds"])
        found = till.made(page("Poster 500 x 700 mm $20.00", "Cola 6 x 330 ml $5.00", "2 x Fern $10.00", "Total $60.00"))
        self.assertEqual([each[:2] for each in found["items"]], [("Poster 500 x 700 mm", 0), ("Cola 6 x 330 ml", 0), ("Fern", 2)])
        self.assertFalse(found["adds"])

    def test_a_number_alone_in_its_cell_is_how_many(self):
        found = till.made(page("Fern | 2 | 90,00 kr", "Shoe | 42 | 1 | 39,00 kr", "Total | 3 | 129,00 kr", lang="da"))
        self.assertEqual((found["items"], found["total"]), ([("Fern", 2, 9000), ("Shoe 42 1", 0, 3900)], 12900))

    def test_what_comes_when_and_where_is_part_of_the_yes(self):
        text = "Total $49.00\nFree returns within 30 days of delivery\nOrder within 2 hours for delivery tomorrow\nDelivery in 2-4 days\nShip to\nAlex Example\nExample Street 12\n1234 Sometown\nChange\nPayment"
        first = till.made(page("Total $49.00", text=text))
        self.assertEqual((first["delivery"], first["to"]), ("Delivery in 2-4 days", "Alex Example, Example Street 12, 1234 Sometown"))
        for change in (("2-4", "40-60"), ("Street 12", "Street 21")):
            self.assertNotEqual(first["digest"], till.made(page("Total $49.00", text=text.replace(*change)))["digest"])
        self.assertEqual(till.made(page("Total $49.00"))["to"], "")

    def test_a_subscription_is_found_behind_a_newsletter_and_in_a_long_line(self):
        long = "By ordering you accept the terms of this shop and all it says about them. " * 4 + "Then $49.00 per month until you cancel."
        self.assertIn("$49.00 per month", till.made(page("Total $1.00", text=f"Total $1.00\nSubscribe to our newsletter\n{long}"))["note"])
        self.assertEqual(till.made(page("Total $1.00", text="Total $1.00\nSubscribe to our newsletter"))["note"], "")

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
        self.assertEqual(till.bought(page(text="Vielen Dank für Ihre Bestellung")), "")
        for text in ("We send the order confirmation to you@example.com", "Payment accepted: Visa, Mastercard", "Ordrebekræftelse", "Order complete", "You will receive an order confirmation when your order is placed", "Your order could not be placed", "Din ordre", "Thank you for your patience"):
            self.assertIsNone(till.bought(page(text=text)), text)
        for text in ("We could not process your payment.","Unfortunately your payment did not go through.","Your bank rejected the payment.","The payment has been cancelled.","Betalingen blev ikke gennemført.","Din betaling gik ikke igennem.","Betaling mangler.","Die Zahlung wurde nicht abgeschlossen.","Payment status: Not paid","Payment required to complete the order.","Approve the payment in your bank app to finish.","Please transfer £24.99 to the account below within 7 days.","Betalingen afventer"):
            self.assertIsNone(till.bought(page(text=f"Thank you for your order\n{text}")), text)
        for text in ("Payment status\nDeclined", "Your transaction was declined.", "Insufficient funds.", "Balance due £24.99", "Betalingsstatus: Ubetalt", "Betalingsstatus\nIkke gennemført", "Payment status\nCancelled", "Payment status:\nNot completed",
                     "Vi kunne ikke trække pengene.", "Godkend i MobilePay.", "Something went wrong. Please try again."):
            self.assertIsNone(till.bought(page(text=f"Thank you for your order\n{text}")), text)
        for text in ("Order number: FE-2231", "Payment method: Visa ending 4242", "Betaling: Kort", "Payment status\nPaid", "If you have not received your order confirmation, check your spam folder.", "You can cancel your order within 14 days.", "We ship within 2 days"):
            self.assertIsNotNone(till.bought(page(text=f"Thank you for your order\n{text}")), text)
        for text in ("Thank you for your order\nYour payment was declined", "Thank you for your order\nPayment pending", "Tak for din ordre\nBetalingen afventer"):
            self.assertIsNone(till.bought(page(text=text)), text)
        steps = page(text="Cart\nPayment\nOrder confirmation")
        self.assertIsNone(till.bought(steps, till.spoken(steps)))


@unittest.skipUnless(READY, "needs Chrome, bwrap and playwright")
class InAShop(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory(prefix="dbr-"))
        self.sites = self.enterContext(fakesites.served())
        self.enterContext(sealed.opened(HUB_KEY))
        self.window = window.Window(self.home, outside.WayOut(look_up=self.sites.look_up, connect=self.sites.connect, own=list), plain=True)
        self.addAsyncCleanup(self.window.stop)

    def short(self, seconds):
        self.addCleanup(setattr, shop.Shopper.__init__, "__defaults__", shop.Shopper.__init__.__defaults__)
        shop.Shopper.__init__.__defaults__ = (seconds,)

    async def read(self, address):
        await self.window.open("main", address)
        return await self.window.buy("main", "read")

    async def pay(self, address):
        found = await self.read(address)
        return await self.window.buy("main", "pay", found["digest"])

    async def test_the_page_is_read_and_paid_for_once(self):
        found = await self.read("http://fern.example.org/checkout")
        self.assertEqual((found["site"], found["total"], found["currency"], found["subtotal"], found["delivery"], found["note"]), ("fern.example.org", 14100, "DKK", 10200, "Delivered in 2-4 days", ""))
        self.assertEqual([tuple(each) for each in found["items"]], [("Fern", 2, 9000), ("Moss", 1, 1200)])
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
        self.assertEqual(await self.pay("http://fern.example.org/away-dear"), {"state": "his", "why": "other_total", "pressed": True, "total": 99900, "currency": "DKK"})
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
        self.short(3)
        self.assertEqual(await self.window.buy("main", "pay", found["digest"]), {"state": "his", "why": "stuck", "pressed": True})
        self.assertEqual([where for where, _ in self.sites.posted], ["fern.example.org/pressed"])
        self.assertEqual(await self.window.buy("main", "after"), {"state": "unclear"})

    async def test_he_pressed_it_himself_so_nobody_says_he_did_not_pay(self):
        self.assertEqual((await self.pay("http://fern.example.org/code"))["why"], "no_card")
        tab = await self.window.tab("main")
        self.assertEqual(await self.window.buy("main", "after"), {"state": "open"})
        await tab.page.evaluate("document.querySelector('form').onsubmit = () => false")
        await tab.page.click("button")
        self.assertEqual(await self.window.buy("main", "after"), {"state": "unclear"})
        self.assertEqual((await self.pay("http://fern.example.org/code"))["why"], "no_card")
        await self.window.open("main", "http://fern.example.org/code")
        self.assertEqual(await self.window.buy("main", "after"), {"state": "unclear"})

    async def test_he_can_pay_in_any_way_and_it_is_not_said_that_he_did_not(self):
        for used in ("document.body.insertAdjacentHTML('beforeend', '<a href=#x id=other>MobilePay</a>'); document.getElementById('other').click()",
                     "document.body.insertAdjacentHTML('beforeend', '<div id=other>MobilePay</div>'); document.getElementById('other').click()",
                     "document.body.insertAdjacentHTML('beforeend', '<label id=other><input type=radio> MobilePay</label>'); document.getElementById('other').click()",
                     "document.body.insertAdjacentHTML('beforeend', '<div id=other></div>'); other.attachShadow({mode: 'closed'}).innerHTML = '<button>Pay</button>'; other.click()",
                     "const code = document.querySelector('[name=cvc]'); code.value = '123'; code.dispatchEvent(new Event('input', {bubbles: true}))",
                     "document.querySelector('[name=cvc]').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true, composed: true}))",
                     "document.querySelector('form').addEventListener('submit', each => each.preventDefault()); document.querySelector('form').requestSubmit()",
                     "document.body.insertAdjacentHTML('beforeend', '<iframe srcdoc=\"<input id=n>\"></iframe>'); const frame = document.querySelector('iframe'); frame.focus()"):
            self.assertEqual((await self.pay("http://fern.example.org/code"))["why"], "no_card")
            tab = await self.window.tab("main")
            await tab.page.evaluate(used)
            self.assertEqual(await self.window.buy("main", "after"), {"state": "unclear"}, used)

    async def test_the_money_of_another_country_is_seen_where_he_chooses_it(self):
        await self.window.open("main", "http://fern.example.org/cart")
        tab = await self.window.tab("main")
        self.assertEqual((await self.window.buy("main", "read"))["currency"], "USD")
        await tab.page.evaluate("document.body.insertAdjacentHTML('beforeend', '<div id=where><select><option>Canada (CAD $)<option selected>United States (USD $)</select></div>')")
        self.assertEqual((await self.window.buy("main", "read"))["currency"], "USD")
        for place in ("<select><option selected>Canada (CAD $)<option>United States (USD $)</select>", "<footer><button>Canada (CAD $)</button></footer>", "<header>AUD $</header>"):
            await tab.page.evaluate("place => { where.innerHTML = place; }", place)
            with self.assertRaises(window.Trouble, msg=place) as trouble:
                await self.window.buy("main", "read")
            self.assertEqual(trouble.exception.code, "no_currency")

    async def test_a_link_about_paying_does_not_hide_the_thanks(self):
        self.assertEqual(await self.pay("http://fern.example.org/helps"), {"state": "paid", "order": "FE-2231"})

    async def test_a_thanks_with_something_left_to_pay_is_not_paid(self):
        self.short(3)
        for address in ("on-hold", "unpaid", "pay-now"):
            self.assertEqual((await self.pay(f"http://fern.example.org/{address}"))["state"], "his", address)

    async def test_an_ordinary_danish_checkout_is_read(self):
        found = await self.read("http://fern.example.org/dansk")
        self.assertEqual((found["total"], found["currency"], found["button"], found["to"]), (12900, "DKK", "Gennemfør køb", "Alex Example, Example Street 12, 1234 Sometown"))
        self.assertEqual([tuple(each) for each in found["items"]], [("Bregne", 2, 9000), ("Mos", 1, 3900)])
        self.assertEqual((await self.window.buy("main", "pay", found["digest"]))["state"], "paid")
        await self.window.open("main", "http://fern.example.org/dansk")
        tab = await self.window.tab("main")
        await tab.page.evaluate("document.body.insertAdjacentHTML('beforeend', '<footer>All prices are in SEK</footer>')")
        with self.assertRaises(window.Trouble) as trouble:
            await self.window.buy("main", "read")
        self.assertEqual(trouble.exception.code, "no_currency")
        with self.assertRaises(window.Trouble) as trouble:
            await self.read("http://fern.example.org/step-only")
        self.assertEqual(trouble.exception.code, "no_pay_button")

    async def test_two_buttons_with_the_same_words_are_one_only_when_they_do_the_same(self):
        for address in ("upsell", "two-doors"):
            with self.assertRaises(window.Trouble) as trouble:
                await self.read(f"http://fern.example.org/{address}")
            self.assertEqual(trouble.exception.code, "two_buttons")
        self.assertEqual((await self.read("http://fern.example.org/twice"))["goes"], "fern.example.org/done")

    async def test_a_card_that_was_declined_is_not_tried_again(self):
        self.window.vault.keep_card(CARD, 8, 39)
        self.short(3)
        self.assertEqual((await self.pay("http://fern.example.org/declines"))["state"], "his")
        self.assertEqual([where for where, _ in self.sites.posted], ["fern.example.org/declined"])

    async def test_a_step_named_like_a_thanks_is_not_paid(self):
        self.short(3)
        self.assertEqual((await self.pay("http://fern.example.org/steps"))["state"], "his")
        self.assertEqual([where for where, _ in self.sites.posted], ["fern.example.org/to-step-two"])

    async def test_a_payment_page_he_was_not_led_to_is_named_by_itself(self):
        await self.window.open("main", "http://garden.example.com/")
        self.assertEqual((await self.read("http://till.quickpay.net/"))["site"], "till.quickpay.net")

    async def test_the_cart_is_read_as_it_is_seen(self):
        found = await self.read("http://fern.example.org/cart")
        self.assertEqual([tuple(each) for each in found["items"]], [("Fern", 3, 1250), ("Pot", 0, 3000)])
        self.assertEqual((found["total"], found["currency"], found["adds"], found["to"]), (6750, "USD", True, "Alex Example, Example Street 12, 1234 Sometown"))
        with self.assertRaises(window.Trouble) as trouble:
            await self.read("http://fern.example.org/split")
        self.assertEqual(trouble.exception.code, "odd_total")

    async def test_a_page_that_is_not_ready_or_not_the_last_is_named(self):
        for address, code in (("http://fern.example.org/half", "not_ready"), ("http://garden.example.com/", "no_pay_button")):
            with self.assertRaises(window.Trouble, msg=address) as trouble:
                await self.read(address)
            self.assertEqual(trouble.exception.code, code)
        self.assertEqual((await self.read("http://fern.example.org/plan"))["note"], "Your subscription renews every month")


if __name__ == "__main__":
    unittest.main()

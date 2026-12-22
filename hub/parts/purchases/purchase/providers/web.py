"""Any shop on the web, through Diablo's own browser (hub/parts/browser).

He fills the cart with the browser's tools and goes on to the last page before paying. From there on it is code: the browser's box
reads the total and the things in the cart off that page, the flow asks him, and the box reads it all again and presses the button
only while the page still says what he said yes to (hub/parts/browser/box/shop.py). His card is on that box alone.
"""

import dataclasses

from ..... import components
from ....browser import handing, link
from ..base import Bought, Cart, HisTurn, Line, Placed, Provider, ProviderError
from ..rates import in_ore

HIS = {
    "card_code": "Enter the card security code and pay",
    "no_card": "Enter a card and pay",
    "bank": "Approve the payment with your bank",
    "captcha": "Pass the captcha and pay",
    "other_total": "Check the new total and pay if it looks right",
}
STUCK = "Check if the payment went through and finish it"
PAY_S = 130


class Web(Provider):
    NAME = "web"
    TITLE = "Web shop"
    WHAT = "anything from any shop on the web, through your own browser"
    OPEN_PAGE = True
    TRACKS = False

    def ready(self):
        return "" if components.on("browser") else "his own browser is not set up. He does that on the Browser page of the web app"

    def search(self, query, constraints):
        raise ProviderError("there is no search over all shops. Find the thing with WebSearch, or open the shop with browser_open and search there. Put it in the cart with "
                            "browser_act, fill in where it goes, and go on to the last page before paying. Then call purchase_quote with provider web")

    def build_cart(self, offer, choices):
        return self._read(str(choices.get("conv") or "main"))

    def refresh(self, cart):
        handing.back(cart.ref["conv"])
        return self._read(cart.ref["conv"])

    def _read(self, conv):
        try:
            found = link.ask("/buy", {"who": conv, "how": "read"})
        except link.Problem as problem:
            raise (Bought if problem.code == "bought" else ProviderError)(str(problem).rstrip(".")) from None
        total, currency = int(found["total"]), str(found["currency"])
        worth = in_ore(total, currency)
        if worth is None:
            raise ProviderError(f"the shop counts in {currency}, and what that is in kroner cannot be looked up now")
        subtotal = int(found["subtotal"])
        merchant = found["site"] if found["at"] == found["site"] else f"{found['site']}, paid at {found['at']}"
        return Cart(merchant=merchant, lines=[Line(name, count, price) for name, count, price in found["items"]], subtotal=subtotal, fees=[["Fees", total - subtotal]] if total > subtotal else [],
                    total=total, currency=currency, eta=found["delivery"], note=self.noted(found["note"], found.get("beyond") or ""), worth=worth, to=found["to"], adds=bool(found["adds"]), ref={"conv": conv, "digest": found["digest"]})

    @staticmethod
    def noted(note, beyond):
        """The line of the card about what comes later, and about what the page names beside the total."""
        beyond = f"Also on the page: {beyond}" if beyond else ""
        return f"{note if len(note) <= 95 else note[:94] + '…'} / {beyond}"[:200] if note and beyond else (note or beyond)[:200]

    def place_order(self, cart):
        try:
            found = link.ask("/buy", {"who": cart.ref["conv"], "how": "pay", "digest": cart.ref["digest"]}, wait=PAY_S)
        except link.Problem as problem:
            if problem.code not in (*link.UNSURE, "bought"):
                raise ProviderError(f"{str(problem).rstrip('.')}. Nothing was paid") from None
            raise
        if found.get("state") == "paid":
            return Placed(order_id=str(found.get("order") or ""), known=bool(found.get("order")))
        raise HisTurn(str(found.get("why") or ""), pressed=bool(found.get("pressed", True)), cart=self.dearer(cart, found))

    @staticmethod
    def dearer(cart, found):
        """The cart at the total the shop asks for now, or None when that is still the one he said yes to."""
        total, currency = int(found.get("total") or 0), str(found.get("currency") or "")
        if not total:
            return None
        return dataclasses.replace(cart, total=total, currency=currency, subtotal=total, fees=[], worth=in_ore(total, currency) or max(cart.worth, total))

    def hand_over(self, cart, turn, why=""):
        return handing.hand_over("other", HIS.get(why, STUCK), turn)

    def finish(self, cart):
        states = handing.states(cart.ref["conv"])
        if "pending" in states:
            raise ProviderError("he has not answered the card for the page yet")
        handing.back(cart.ref["conv"])
        try:
            found = link.ask("/buy", {"who": cart.ref["conv"], "how": "after"})
        except link.Problem as problem:
            if problem.code == "his_turn":
                raise ProviderError("he still has the page in his hands") from None
            raise
        if found.get("state") == "open":
            if states == {"left"}:
                return None
            if states - {"left", "answered"}:
                raise ProviderError("the page is not paid yet, and he can still do that")
        if found.get("state") == "paid":
            return Placed(order_id=str(found.get("order") or ""), known=bool(found.get("order")))
        raise RuntimeError("the page does not say whether it was paid")

    def discard(self, cart):
        return None

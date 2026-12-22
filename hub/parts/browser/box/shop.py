"""Buying on the page that is open, in any web shop: reading the sum by code, and pressing the one button that pays.

The hub shows him what `read` found and asks. `pay` reads it all again and presses only when every part of it is what he said yes to.
Whatever a shop wants after that which only he can give (the security code of a card, a yes in the app of his bank) leaves the page as it
is, for him to take over. Nothing is ever pressed twice.
"""

import asyncio
import contextlib
import re
import time

from playwright.async_api import Error

from . import acts, live, till, vault
from .till import Unclear

PAGES = 3
AFTER_S = 25
EACH_S = 0.6
WALLETS = re.compile(r"\b(apple pay|google pay|g ?pay|paypal|klarna|mobilepay|mobile pay|shop ?pay|amazon pay|viabill|anyday)\b", re.I)
BANK = re.compile(r"3-?d-?s|3dsecure|challenge|/acs\b|acs\.|authenticat|mitid|nemid|securecode|verifiedby", re.I)

PAGE = r"""() => {
  const clean = text => (text || '').replace(/\s+/g, ' ').trim();
  const seen = each => { const box = each.getBoundingClientRect(), style = getComputedStyle(each); return box.width > 1 && box.height > 1 && style.visibility !== 'hidden' && style.display !== 'none' && style.opacity !== '0'; };
  const SUM = /\d/, WORD = /[^\W\d_]{2}/u;
  const rows = [], held = new Set(), walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const words = text => /\p{L}{2}/u.test(text.replace(/\b(kr|dkk|sek|nok|eur|usd|gbp|chf|pln)\b/gi, ''));
  while (rows.length < 400) {
    const node = walker.nextNode();
    if (!node) break;
    let at = node.parentElement;
    if (!SUM.test(node.textContent) || !at || at.closest('script,style,noscript,select,option,button,template,del,s,strike') || !seen(at)) continue;
    if (at.closest('dd') && at.closest('dd').previousElementSibling) { const both = clean(at.closest('dd').previousElementSibling.innerText + ' ' + at.closest('dd').innerText); if (!held.has(both)) { held.add(both); rows.push(both); } continue; }
    for (let up = 0; up < 6 && at.parentElement && at !== document.body && !words(clean(at.innerText)); up++) at = at.parentElement;
    const row = at.closest('tr,li') && clean(at.closest('tr,li').innerText).length <= 300 ? at.closest('tr,li') : at;
    const text = clean(row.innerText);
    if (text && text.length <= 300 && words(text) && !held.has(text)) { held.add(text); rows.push(text); }
  }
  const buttons = [...document.querySelectorAll('button,input[type=submit],input[type=image],[role=button],a[href]')].filter(each => seen(each));
  window.__buttons = buttons;
  return {
    rows, title: document.title, lang: document.documentElement.lang || '', text: (document.body.innerText || '').slice(0, 60000),
    heads: [...document.querySelectorAll('h1,h2,h3,[role=status],[role=alert],[role=heading]')].filter(seen).map(each => clean(each.innerText)).filter(Boolean).slice(0, 40),
    buttons: buttons.map((each, at) => ({at, name: clean(each.getAttribute('aria-label') || each.value || each.innerText || each.title).slice(0, 100), link: each.tagName === 'A' && each.getAttribute('role') !== 'button',
      off: Boolean(each.disabled) || each.getAttribute('aria-disabled') === 'true', submits: each.tagName !== 'A' && Boolean(each.form) })).filter(each => each.name),
  };
}"""


def the_button(buttons):
    """The one button that pays. A shop shows it twice now and then, with the same words; the buttons of wallets do not count."""
    found = [each for each in buttons if acts.PAY.search(each["name"]) and not acts.HARMLESS.search(each["name"]) and not acts.CART.search(each["name"]) and not WALLETS.search(each["name"]) and not each["link"]]
    if not found:
        raise Unclear("no_pay_button")
    ready = [each for each in found if not each["off"]]
    if not ready:
        raise Unclear("not_ready")
    sums = [each for each in ready if any(sign for _, _, sign in till.amounts(each["name"]))]
    ready = sums or ready
    if len({each["name"].lower() for each in ready}) > 1:
        raise Unclear("two_buttons")
    return ready[-1]


class Shopper:
    """Buys on the page of one conversation. `shop` is the site he was on before a payment service took over."""

    def __init__(self, tab, typist, settle, after=AFTER_S):
        self.tab, self.typist, self.settle, self.after = tab, typist, settle, after

    async def page(self):
        found = await self.tab.page.evaluate(PAGE)
        return {**found, "host": till.host(self.tab.page.url)}

    def shop(self, host):
        return self.tab.shop if vault.is_till(host) and self.tab.shop else host

    async def _made(self):
        """What he would buy here now, the button that does it, and the page as it was read."""
        address = self.tab.page.url
        if not vault.secure(address) and not self.typist.plain:
            raise Unclear("not_secure")
        page = await self.page()
        if till.bought(page) is not None and not any(acts.PAY.search(each["name"]) for each in page["buttons"]):
            raise Unclear("bought")
        button = the_button(page["buttons"])
        page["button"] = button["name"]
        found = till.made(page)
        return {**found, "site": self.shop(page["host"]), "at": page["host"]}, button, page

    async def read(self):
        found, _, _ = await self._made()
        return found

    async def press(self, button):
        handle = (await self.tab.page.evaluate_handle("at => window.__buttons[at]", button["at"])).as_element()
        name = await handle.evaluate("each => (each.getAttribute('aria-label') || each.value || each.innerText || each.title || '').replace(/\\s+/g, ' ').trim().slice(0, 100)") if handle else ""
        if name != button["name"]:
            raise Unclear("changed")
        await handle.click(timeout=8000)

    async def pay(self, digest):
        """Pays for exactly what `digest` names. {"state": "paid", "order"} or {"state": "his", "why"}. Raises Unclear or vault.Refused
        only when nothing was pressed."""
        approved, pressed = None, False
        for _ in range(PAGES):
            try:
                found, button, page = await self._made()
                if approved is None:
                    if found["digest"] != digest:
                        raise Unclear("changed")
                    approved = found
                elif (found["total"], found["currency"], found["site"]) != (approved["total"], approved["currency"], approved["site"]):
                    return self.his("other_total")
                self.tab.before = till.spoken(page)
                card = await self.typist.pay_with_card(found["site"])
                if card.get("why") or card["code"]:
                    return self.his(card.get("why") or "card_code", pressed)
                if card["card"]:
                    again, button, page = await self._made()
                    if again["digest"] != found["digest"]:
                        raise Unclear("changed")
                self.tab.before = till.spoken(page)
                self.tab.pressed = True
            except (Unclear, vault.Refused) as unclear:
                if not pressed:
                    self.tab.pressed = False
                    raise
                return self.his(str(unclear))
            except Error:
                if not pressed:
                    self.tab.pressed = False
                    raise
                return self.his("stuck")
            address = self.tab.page.url
            try:
                pressed = True
                await self.press(button)
            except Unclear:
                return self.his("changed")
            except Error:
                return self.his("covered")
            state = await self.outcome(address, page)
            if state.get("state") != "next":
                return state
        return self.his("stuck")

    def his(self, why, pressed=True):
        self.tab.pressed = pressed
        return {"state": "his", "why": why, "pressed": pressed}

    async def outcome(self, address, before):
        """Watches what comes after the button: the shop's thanks, another page of the payment, or something that is his to do."""
        until = time.monotonic() + self.after
        while time.monotonic() < until:
            await asyncio.sleep(EACH_S)
            with contextlib.suppress(Error):
                page = await self.page()
                order = till.bought(page, self.tab.before)
                if order is not None:
                    return {"state": "paid", "order": order}
                if any(BANK.search(frame.url) for frame in self.tab.page.frames[:30]):
                    return self.his("bank")
                if await live.wall(self.tab.page) == "captcha":
                    return self.his("captcha")
                if self.tab.page.url.partition("#")[0] != address.partition("#")[0]:
                    await self.settle(self.tab)
                    with contextlib.suppress(Unclear):
                        the_button((await self.page())["buttons"])
                        if page["host"] != before["host"] and vault.is_till(page["host"]) or await self.typist.sees_card(self.shop(page["host"])):
                            return {"state": "next"}
        return self.his("stuck")

    async def look_after(self):
        """How the page stands after he had it: "paid" with the number of the order, "open" while its pay button is still there, else "unclear"."""
        page = await self.page()
        order = till.bought(page, self.tab.before)
        if order is not None:
            return {"state": "paid", "order": order}
        try:
            the_button(page["buttons"])
        except Unclear as unclear:
            return {"state": "open" if str(unclear) == "not_ready" and not self.tab.pressed else "unclear"}
        return {"state": "unclear" if self.tab.pressed else "open"}

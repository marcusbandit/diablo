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
FEES_S = 1.5
WALLETS = re.compile(r"\b(apple pay|google pay|g ?pay|paypal|klarna|mobilepay|mobile pay|shop ?pay|amazon pay|viabill|anyday)\b", re.I)
BANK = re.compile(r"3-?d-?s|3dsecure|challenge|/acs\b|acs\.|authenticat|mitid|nemid|securecode|verifiedby", re.I)

PAGE = r"""() => {
  const clean = text => (text || '').replace(/\s+/g, ' ').trim();
  const seen = each => { const box = each.getBoundingClientRect(); return box.width > 1 && box.height > 1 && each.checkVisibility({opacityProperty: true, visibilityProperty: true}); };
  const SKIP = 'script,style,noscript,template,select,option,button,del,s,strike';
  const block = each => { while (each !== document.body && /^(inline|contents)/.test(getComputedStyle(each).display)) each = each.parentElement; return each; };
  const struck = each => { for (let up = 0; each && up < 4; up++, each = each.parentElement) if (getComputedStyle(each).textDecorationLine.includes('line-through')) return true; return false; };
  const said = root => {
    let out = '', from = null, within = null;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (node.nodeType === 1) { if (node.tagName === 'BR') out += ' '; continue; }
      const parent = node.parentElement, text = node.textContent.replace(/\s+/g, ' ');
      if (!parent || parent.closest(SKIP) || text.trim() && (!seen(parent) || struck(parent))) continue;
      const here = block(parent);
      if (within && here !== within) out += /\d\s*$/.test(out) && /^\s*\d/.test(text) || /^(TD|TH)$/.test(here.tagName) ? ' | ' : ' ';
      else if (/\d$/.test(out) && /^\d/.test(text) && parent !== from) out += !parent.closest('sup') ? '\u00a6' : /^\d\d$/.test(text.trim()) && !/[.,]\d\d$/.test(out) ? '.' : ' ';
      out += text; from = parent; within = here;
    }
    return clean(out);
  };
  const words = text => /\p{L}{2}/u.test(text.replace(/\b(kr|dkk|sek|nok|eur|usd|gbp|chf|pln)\b/gi, ''));
  const ALSO = /also like|may like|might like|you might|recommend|anbefal|(others|customers) (also )?(bought|viewed)|andre (købte|så)|(often|frequently) bought|ofte købt|related|relatere|måske også|recently viewed|senest set|complete the look|add to your order|auch gefallen|auch gekauft|empfehl|rekommend|köpte också|kjøpte også|vous aimerez/i;
  const heads = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading]')], level = head => Number(head.getAttribute('aria-level') || head.tagName[1]) || 2;
  const apart = heads.map((head, at) => ({head, at, name: clean(head.innerText)})).filter(({name}) => name.length < 80 && ALSO.test(name)).map(({head, at, name}) => {
    let box = head.parentElement;
    while (box !== document.body && !/\d/.test(clean(box.innerText).replace(name, ''))) box = box.parentElement;
    return {head, box, next: /total|i alt|betal|summ/i.test(box.innerText) ? heads.slice(at + 1).find(each => level(each) <= level(head)) : null};
  });
  const later = (one, other) => Boolean(one.compareDocumentPosition(other) & Node.DOCUMENT_POSITION_FOLLOWING);
  const also = node => apart.some(({head, box, next}) => box.contains(node) && later(head, node) && !(next && later(next, node)));
  const named = each => [each.name, each.id, each.className, each.getAttribute('aria-label'), each.labels && each.labels[0] && each.labels[0].innerText].join(' ');
  const count = row => {
    const fields = [...row.querySelectorAll('input,select')].filter(each => each.type !== 'hidden' && (each.type === 'number' || /qty|quantity|antal|menge|anzahl|quantit|cantidad|aantal/i.test(named(each))) && /^\d{1,3}$/.test(each.value));
    return fields.length === 1 ? Number(fields[0].value) : 0;
  };
  const rows = [], held = new Set(), walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const keep = (row, node, text) => {
    const beside = also(node), key = `${beside}${text}`;
    if (!text || text.length > 2000 || !words(text) || held.has(key)) return;
    held.add(key);
    const many = count(row);
    rows.push({text, also: beside, count: many, thing: many > 0 || Boolean(row.closest("[class*='cart-item' i],[class*='cart_item' i],[class*='line-item' i],[class*='line_item' i],[class*='product' i],[data-product-id]"))});
  };
  while (rows.length < 400) {
    const node = walker.nextNode();
    if (!node) break;
    let at = node.parentElement;
    if (!/\d/.test(node.textContent) || !at || at.closest(SKIP) || !seen(at) || struck(at)) continue;
    const told = at.closest('dd'), term = told && told.previousElementSibling;
    if (term) { keep(told, node, clean(`${said(term)} ${said(told)}`)); continue; }
    for (let up = 0; up < 6 && at.parentElement && at !== document.body && !words(clean(at.innerText)); up++) at = at.parentElement;
    const line = at.closest('tr,li'), whole = line && said(line);
    if (whole && whole.length <= 300) keep(line, node, whole);
    else keep(at, node, said(at));
  }
  const codes = [], everything = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = everything.nextNode(); node && codes.length < 50; node = everything.nextNode()) {
    const parent = node.parentElement;
    if (/\b(DKK|SEK|NOK|ISK|EUR|USD|GBP|CHF|PLN|CAD|AUD|NZD|SGD|HKD|MXN|TWD|BRL)\b|\b[A-Z]{1,2} ?\$|\b(dollar|peso|kron|crown)/i.test(node.data) && parent && !parent.closest('script,style,noscript,template,select,option,[role=option]') && seen(parent)) codes.push(node.data.slice(0, 300));
  }
  codes.push(...[...document.querySelectorAll('select')].filter(seen).flatMap(each => [...each.selectedOptions]).concat([...document.querySelectorAll('[role=option][aria-selected=true]')]).map(each => clean(each.textContent).slice(0, 100)));
  const buttons = [...document.querySelectorAll('button,input[type=submit],input[type=image],[role=button],a[href]')].filter(each => seen(each));
  window.__buttons = buttons;
  const leads = each => { if (each.tagName !== 'A' || each.getAttribute('role') === 'button') return false; try { const to = new URL(each.getAttribute('href'), document.baseURI); return /^https?:$/.test(to.protocol) && to.href.split('#')[0] !== location.href.split('#')[0]; } catch { return false; } };
  const goes = each => { if (each.tagName === 'A' || !each.form) return ''; try { const to = new URL(each.getAttribute('formaction') || each.form.getAttribute('action') || '', document.baseURI); return to.host + to.pathname; } catch { return ''; } };
  const CARDS = "input[autocomplete*='cc-' i],input[name*='cardnumber' i],input[name*='card_number' i],iframe[src*='stripe' i],iframe[src*='adyen' i],iframe[src*='quickpay' i],iframe[src*='klarna' i],iframe[src*='paypal' i],iframe[title*='card' i]";
  const places = [...document.querySelectorAll('input')].filter(each => ['text', 'tel', 'search'].includes(each.type) && seen(each) && each.value && /address|adresse|street|gade|postal|postcode|postnr|postnummer|zip|city/i.test(`${each.autocomplete} ${each.name} ${each.id}`) && !/mail|billing|faktura/i.test(`${each.autocomplete} ${each.name} ${each.id}`));
  return {
    rows, codes, many: rows.length >= 400, title: document.title, lang: document.documentElement.lang || '', text: (document.body.innerText || '').slice(0, 60000),
    heads: [...document.querySelectorAll('h1,h2,h3,[role=status],[role=alert],[role=heading]')].filter(seen).map(each => clean(each.innerText)).filter(Boolean).slice(0, 40),
    card: [...document.querySelectorAll(CARDS)].some(seen), places: [...new Set(places.map(each => clean(each.value).slice(0, 80)))].slice(0, 6),
    buttons: buttons.map((each, at) => ({at, name: clean(each.getAttribute('aria-label') || (each.tagName === 'INPUT' ? each.value || each.alt : each.innerText) || each.title).slice(0, 100), link: leads(each), to: goes(each) + (each.name && each.form ? `#${each.name}=${each.value}` : ''),
      form: each.tagName !== 'A' && each.form ? JSON.stringify([goes(each), each.name, each.name ? each.value : '', [...each.form.elements].filter(one => one.type === 'hidden').map(one => [one.name, one.value])]) : '',
      off: Boolean(each.disabled) || each.getAttribute('aria-disabled') === 'true' })).filter(each => each.name),
  };
}"""

HOLD = r"""() => {
  window.__his = true; window.__used = false;
  const used = () => { window.__used = true; };
  document.addEventListener('submit', used, true);
  const writes = each => { const at = each.composedPath()[0]; return at.tagName === 'TEXTAREA' || at.tagName === 'INPUT' && !/^(submit|image|button|radio|checkbox|reset|file)$/.test(at.type); };
  window.addEventListener('click', each => { if (!writes(each)) used(); }, true);
  window.addEventListener('input', used, true);
  window.addEventListener('keydown', each => { if (each.key === 'Enter') used(); }, true);
  window.addEventListener('blur', () => { if (document.activeElement && document.activeElement.tagName === 'IFRAME') used(); });
}"""
STEP = re.compile(r"^(\d+\.? ?)?(betaling|payment|zahlung|bezahlung|betalning|checkout|order|ordre)( (method|methods|details|information|options))?$", re.I)
METHOD = re.compile(r"^(pay|betal\w*|bezahl\w*|mit|med|with|by) (.{0,12} )?(with|by|via|med|mit|per|card|kort|karte)\b", re.I)
STILL = re.compile(r"^(pay|betal|betala|bezahlen|zahlen|payer|pagar)\b|\b(pay (now|again)|betal nu|retry|try again|prøv igen|jetzt (be)?zahlen|complete (your |the )?(payment|order))\b", re.I)


def pays(button):
    """Whether this is a button that pays here. The buttons of wallets do not count, nor do those that lead on to a step before it."""
    name = button["name"]
    return bool(acts.PAY.search(name)) and not button["link"] and not any(words.search(name) for words in (acts.HARMLESS, acts.CART, acts.ONWARD, WALLETS, STEP))


def the_button(buttons):
    """The one button that pays. A shop shows it twice now and then: two are the same when they have the same words and send the same form,
    or stand in no form but name the same sum."""
    found = [each for each in buttons if pays(each)]
    if not found:
        raise Unclear("no_pay_button")
    ready = [each for each in found if not each["off"]]
    if not ready:
        raise Unclear("not_ready")
    summed = {each["at"] for each in ready if any(sign for _, _, sign in till.amounts(each["name"]))}
    ready = [each for each in ready if each["at"] in summed] or [each for each in ready if not METHOD.search(each["name"])] or ready
    if len({(each["name"].lower(), each["form"] or ("" if each["at"] in summed else each["at"])) for each in ready}) > 1:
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
        if self.thanks(page) is not None:
            raise Unclear("bought")
        button = the_button(page["buttons"])
        page["button"], page["goes"] = button["name"], button["to"]
        found = till.made(page)
        return {**found, "site": self.shop(page["host"]), "at": page["host"]}, button, page

    @staticmethod
    def thanks(page, before=(), links=()):
        """The number of an order that went through, empty for one without a number, else None. A page where something can still be paid has not said so."""
        return None if page["card"] or any(pays(each) or STILL.search(each["name"]) and not (each["link"] and each["name"] in links) for each in page["buttons"]) else till.bought(page, before)

    async def read(self):
        found, _, _ = await self._made()
        return found

    def before(self, page):
        """Keeps what the page says and links to before the press, to tell what is new after it."""
        self.tab.before, self.tab.links = till.spoken(page), {each["name"] for each in page["buttons"] if each["link"]}

    async def press(self, button):
        handle = (await self.tab.page.evaluate_handle("at => window.__buttons[at]", button["at"])).as_element()
        name = await handle.evaluate("each => (each.getAttribute('aria-label') || (each.tagName === 'INPUT' ? each.value || each.alt : each.innerText) || each.title || '').replace(/\\s+/g, ' ').trim().slice(0, 100)") if handle else ""
        if name != button["name"]:
            raise Unclear("changed")
        await handle.click(timeout=8000)

    async def pay(self, digest):
        """Pays for exactly what `digest` names. {"state": "paid", "order"} or {"state": "his", "why"}. Raises Unclear or vault.Refused
        only when nothing was pressed. A page is pressed on once, and after his card was typed in nothing is pressed again."""
        approved, pressed, carded, places = None, False, False, set()
        self.tab.due = None
        for _ in range(PAGES):
            try:
                found, button, page = await self._made()
                if approved is None:
                    if found["digest"] != digest:
                        raise Unclear("changed")
                    approved = found
                elif (found["total"], found["currency"], found["site"]) != (approved["total"], approved["currency"], approved["site"]):
                    return {**self.his("other_total"), "total": found["total"], "currency": found["currency"]}
                place = self.tab.page.url.partition("#")[0].partition("?")[0]
                if place in places:
                    return self.his("stuck")
                places.add(place)
                self.before(page)
                card = await self.typist.pay_with_card(found["site"])
                if card.get("why") or card["code"]:
                    if not pressed:
                        await self.leave(digest)
                    return self.his(card.get("why") or "card_code", pressed)
                if card["card"]:
                    carded = True
                    await asyncio.sleep(FEES_S)
                    again, button, page = await self._made()
                    if again["digest"] != found["digest"]:
                        raise Unclear("changed")
                self.before(page)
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
            state = await self.outcome(address, page, carded)
            if state.get("state") != "next":
                return state
        return self.his("stuck")

    async def leave(self, digest):
        """Leaves the page for him with nothing pressed, and marks it, to know later whether it is still that page and whether he pressed."""
        await self.tab.page.evaluate(HOLD)
        self.tab.due = digest

    def his(self, why, pressed=True):
        self.tab.pressed = pressed
        return {"state": "his", "why": why, "pressed": pressed}

    async def outcome(self, address, before, carded):
        """Watches what comes after the button: the shop's thanks, another page of the payment, or something that is his to do."""
        until = time.monotonic() + self.after
        while time.monotonic() < until:
            await asyncio.sleep(EACH_S)
            with contextlib.suppress(Error):
                page = await self.page()
                order = self.thanks(page, self.tab.before, self.tab.links)
                if order is not None:
                    return {"state": "paid", "order": order}
                if any(BANK.search(frame.url) for frame in self.tab.page.frames[:30]):
                    return self.his("bank")
                if await live.wall(self.tab.page) == "captcha":
                    return self.his("captcha")
                if not carded and self.tab.page.url.partition("#")[0] != address.partition("#")[0]:
                    await self.settle(self.tab)
                    with contextlib.suppress(Unclear):
                        page = await self.page()
                        the_button(page["buttons"])
                        if page["host"] != before["host"] and vault.is_till(page["host"]) or await self.typist.sees_card(self.shop(page["host"])):
                            return {"state": "next"}
        return self.his("stuck")

    async def look_after(self):
        """How the page stands after he had it: "paid" with the number of the order, "open" when it is still the very page he said yes to and
        nobody pressed the button on it, else "unclear"."""
        page = await self.page()
        order = self.thanks(page, self.tab.before, self.tab.links)
        if order is not None:
            return {"state": "paid", "order": order}
        if self.tab.pressed or not self.tab.due or not await self.tab.page.evaluate("window.__his === true && window.__used === false && !(document.activeElement && document.activeElement.tagName === 'IFRAME')"):
            return {"state": "unclear"}
        try:
            found, _, _ = await self._made()
        except Unclear:
            return {"state": "unclear"}
        return {"state": "open" if found["digest"] == self.tab.due else "unclear"}

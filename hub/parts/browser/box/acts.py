"""What he does on a page, one step at a time, and which steps wait for the owner's yes.

A link is opened by its address, so it only ever fetches. Opening a menu, ticking a box, typing and the few buttons that are
known to change nothing for him run at once with a guard on: a request that would send something to the site is
stopped, and the step waits for a yes after all. Every other button waits for one from the start. The yes counts
for a sum over all that stands behind the button now, made again right before the click.
"""

import asyncio
import contextlib
import hashlib
import hmac
import json
import re
import secrets
from urllib.parse import urlsplit

from playwright.async_api import Error, TimeoutError as Slow

STEPS = 12
TEXT_CHARS = 5000
STEP_S = 10
AFTER_S = 0.8
KEYS = ("Enter", "Escape", "Tab", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "PageDown", "PageUp", "Home", "End")
FREE, ASKS, PAYS = "free", "asks", "pays"
SALT = secrets.token_bytes(16)

ABOUT = r"""(el, how) => {
  const clean = (text, most = 300) => (text || '').replace(/\s+/g, ' ').trim().slice(0, most);
  const CONTROL = 'a[href],button,input,select,textarea,summary,label,[role=button],[role=link],[role=tab],[role=menuitem],[role=checkbox],[role=switch],[role=radio],[role=option]';
  let at = el.closest(CONTROL) || el;
  if (at.tagName === 'LABEL' && at.control) at = at.control;
  const tag = at.tagName.toLowerCase();
  const kind = (at.getAttribute('type') || (tag === 'button' ? 'submit' : '')).toLowerCase();
  const secret = field => {
    const about = (field.getAttribute('autocomplete') || '').toLowerCase();
    return field.type === 'password' || /(^|\s)(cc-|one-time-code|current-password|new-password)/.test(about);
  };
  const named = field => clean(field.getAttribute('aria-label') || (field.labels && field.labels[0] && field.labels[0].innerText) || field.placeholder || field.name || field.id, 80);
  const own = clean(at.getAttribute('aria-label') || (['submit', 'button', 'reset'].includes(kind) && tag === 'input' ? at.value : '') || at.innerText || at.title || at.getAttribute('alt') || (at.querySelector('img[alt]') || {}).alt || (at.labels ? named(at) : ''));
  const form = at.form || at.closest('form');
  const button = form && [...form.elements].find(each => (each.type === 'submit' || each.type === 'image') && !each.disabled);
  const submits = Boolean(form) && (how === 'enter' ? !['textarea', 'button'].includes(tag) : ['button', 'input'].includes(tag) && ['submit', 'image'].includes(kind));
  const sender = how === 'enter' ? button : at;
  const near = at.closest('dialog,[role=dialog],[role=alertdialog],form,li,tr,article,section,main') || document.body;
  const field = ['input', 'textarea', 'select'].includes(tag) && !['submit', 'button', 'reset', 'image'].includes(kind) || at.isContentEditable;
  const fields = [], hidden = [];
  const filled = submits ? form.elements : tag === 'a' || field ? [] : near.querySelectorAll('input,select,textarea');
  for (const each of filled) {
    const type = (each.type || '').toLowerCase();
    if (each.disabled || ['submit', 'button', 'reset', 'image', 'fieldset', 'output'].includes(type)) continue;
    if (type === 'hidden') { if (each.value.length <= 24 && fields.length + hidden.length < 200) hidden.push([each.name, each.value]); continue; }
    let value = each.value;
    if (type === 'checkbox' || type === 'radio') { if (!each.checked) continue; value = each.value === 'on' ? 'yes' : value; }
    if (each.tagName === 'SELECT') value = [...each.selectedOptions].map(option => clean(option.textContent)).join(', ');
    if (type === 'file') value = [...each.files].map(file => file.name).join(', ');
    if (value) fields.push({name: named(each) || type, value: secret(each) ? '' : value, secret: secret(each), sum: secret(each) ? each.value : ''});
  }
  const CARD = "[autocomplete*='cc-number'],[autocomplete*='cc-csc'],[name*='cardnumber' i],[name*='card_number' i]";
  const FRAME = "iframe[src*='stripe' i],iframe[src*='adyen' i],iframe[src*='quickpay' i],iframe[src*='klarna' i],iframe[src*='paypal' i],iframe[title*='card' i]";
  let address = '';
  if (tag === 'a') { try { address = new URL(at.getAttribute('href'), document.baseURI).href; } catch {} }
  return {
    tag, kind, here: Boolean(address) && address.split('#')[0] === location.href.split('#')[0], role: at.getAttribute('role') || '', name: own || (how === 'enter' && button ? clean(button.innerText || button.value) : ''), address,
    button: submits && sender ? clean(sender.innerText || sender.value) : '',
    download: tag === 'a' && at.hasAttribute('download'), secret: ['input', 'textarea'].includes(tag) && secret(at), file: kind === 'file',
    field, toggles: ['checkbox', 'radio'].includes(kind) || ['checkbox', 'radio', 'switch'].includes(at.getAttribute('role')),
    opens: tag === 'summary' || at.hasAttribute('aria-expanded') || at.hasAttribute('aria-haspopup') || at.getAttribute('role') === 'tab',
    submits, method: submits ? ((sender && sender.getAttribute('formmethod')) || form.getAttribute('method') || 'get').toLowerCase() : '',
    action: submits ? (sender && sender.getAttribute('formaction') ? sender.formAction : new URL(form.getAttribute('action') || '', document.baseURI).href) : '',
    pays: tag !== 'a' && !field && Boolean((submits ? form : near).querySelector(`${CARD},${FRAME}`)) || how === 'enter' && submits && Boolean(form.querySelector(CARD)),
    fields, hidden, around: clean(near.innerText, 500), origin: location.origin,
  };
}"""

PAY = re.compile(r"^order$|\b(pay|pay now|buy|buy now|(place|send) (my |your |the |an )?order|order now|(submit|complete|confirm|finish|make|send|authori[sz]e|process|place) (my |your |the |a )?(order|purchase|payment|checkout|booking)|purchase|donate|"
                 r"betal|betaling|køb|køb nu|bestil|bestil nu|afgiv (din )?(ordre|bestilling)|(gennemfør|bekræft|godkend|afslut|send) (din |dit )?(køb|ordre|bestilling|betaling)|"
                 r"betala|köp|köp nu|beställ|(slutför|bekräfta|genomför|lägg|skicka) (ditt |din )?(köp|order|beställning|betalning)|kjøp|kjøp nå|bestill|(fullfør|bekreft|gjennomfør|send) (ditt |din )?(kjøp|ordre|bestilling|betaling)|"
                 r"kaufen|bestellen|bezahlen|zahlungspflichtig|kostenpflichtig|(bestellung|kauf|zahlung) (abschicken|absenden|aufgeben|abschließen|bestätigen)|betalen|koop nu|"
                 r"payer|acheter|commander|(valider|confirmer|passer) (la |ma |votre )?commande|pagar|comprar|(realizar|confirmar) (el |tu )?pedido|paga|acquista|ordina|zapłać|kup teraz|kupuję|zamawiam|"
                 r"mobilepay|paypal|apple pay|google pay|klarna)\b", re.I)
ONWARD = re.compile(r"^(((continue|go|proceed|next|on|back|return)( on)?:? )(to )|(gå |fortsæt |videre |næste:? |tilbage )(videre )?(til )|(gå |fortsätt |vidare |tillbaka )(vidare )?(till )|(gå |fortsett |videre |tilbake )(videre )?(til )|weiter (zur? |zum ))"
                    r"(the |your |din |dit )?(payment|shipping|delivery|review|summary|betaling|levering|forsendelse|fragt|oversigt|betalning|leverans|frakt|zahlung|versand)( (method|methods|options|details|step|page|info|information))?$", re.I)
CART = re.compile(r"^(add|læg|tilføj|put)\b.{0,24}\b(cart|basket|bag|trolley|kurv|kurven|indkøbskurv|indkøbskurven)$|^(\+|-|−|–)$|^(increase|decrease|øg|forøg|reducer|formindsk)\b.{0,30}$", re.I)
REJECTS = re.compile(r"^(reject|decline|deny|refuse|afvis|nej tak|no,? thanks)\b.{0,30}$|^((accept|allow|use|tillad|accepter|brug)? ?(only|kun) .{0,12}(necessary|essential|nødvendige)|necessary only)\b.{0,20}$", re.I)
CONSENTS = re.compile(r"^(accept|allow|agree|ok|got it|accepter|tillad|godkend)\b.{0,24}$", re.I)
COOKIES = re.compile(r"\bcookies?\b", re.I)
HARMLESS = re.compile(r"^(close|dismiss|luk|not now|ikke nu|skip|spring over|menu|search|søg|find|filters?|filtrer|sort( by)?|sorter|apply filters?|anvend( filtre)?|"
                      r"((show|see|load|view|read|vis|læs|hent|se)\b.{0,30})|(next|previous|næste|forrige)( page| side)?|\d{1,4}|print|zoom (in|out)|(continue|keep|fortsæt)( with| med)?( at)? ?(shopping|handle)|((go|proceed|continue|gå|fortsæt) (to|til) )?(the |your |din )?(checkout|cart|basket|kasse|kassen|kurv|kurven)|til kassen)$", re.I)
SEARCHES = re.compile(r"search|søg|query|find|filter", re.I)
ENDS = re.compile(r"\b(log ?out|sign ?out|log ud|unsubscribe|afmeld|opt ?out|delete|slet|remove|fjern|confirm|bekræft|approve|godkend|vote)\b", re.I)
ENDS_PATH = re.compile(r"(^|[/_.=&?-])(log-?out|sign-?out|log-?ud|unsubscribe|afmeld|opt-?out|delete|remove|slet|confirm|approve|vote|add-?to-?(cart|basket|wishlist))($|[/_.=&?-])", re.I)
READS = {"GET", "HEAD", "OPTIONS"}
NOISE = re.compile(r"analytics|collect|metrics|telemetry|beacon|sentry|doubleclick|googletag|facebook|hotjar|clarity|segment|/rum\b|/track|/log\b|/events?\b|cookie|consent", re.I)
SEARCH_HOSTS = (".algolia.net", ".algolianet.com", ".algolia.io", ".typesense.net")


def commits(address, name=""):
    """Whether merely opening an address could do something: sign out, unsubscribe, confirm."""
    found = urlsplit(address)
    return bool(ENDS_PATH.search(found.path) or ENDS_PATH.search(f"?{found.query}") or ENDS.search(name))


def group(about, how="click"):
    """Whether a step runs at once, waits for a yes, or pays and so is not taken here at all."""
    name = about["button"] or about["name"]
    harmless = CART.search(name) or REJECTS.search(name) or HARMLESS.search(name)
    pays = PAY.search(name) and not ONWARD.search(name)
    leads = about["address"].startswith(("http://", "https://")) and not about["here"]
    if about["submits"] and (about["pays"] and not harmless or pays) or how == "click" and not about["submits"] and not about["field"] and not about["toggles"] and not leads and (
            pays or about["pays"] and not about["address"] and not about["opens"] and not harmless):
        return PAYS
    if about["address"].startswith(("http://", "https://")) and how == "click":
        return ASKS if commits(about["address"], about["name"]) else FREE
    if about["submits"]:
        if any(field["secret"] for field in about["fields"]):
            return ASKS
        if CART.search(name) or about["method"] == "get" and not commits(about["action"], name):
            return FREE
        return FREE if SEARCHES.search(urlsplit(about["action"]).path) and (HARMLESS.search(name) or not name) else ASKS
    if how == "enter" or about["field"] or about["toggles"] or about["opens"]:
        return FREE
    if harmless or CONSENTS.search(name) and COOKIES.search(about["around"]):
        return FREE
    return ASKS


def lets_through(about):
    """Whether what the button sends is what it is for: a thing in the cart, or an answer about cookies."""
    name = about["button"] or about["name"]
    return bool(CART.search(name) or COOKIES.search(about["around"]) and (REJECTS.search(name) or CONSENTS.search(name)))


def reads(request):
    """Whether a request that sends something only asks for something: a search, or a GraphQL query."""
    found = urlsplit(request.url)
    if (found.hostname or "").endswith(SEARCH_HOSTS) or re.search(r"search|suggest|autocomplete|typeahead", found.path, re.I):
        return True
    try:
        sent = json.loads(request.post_data or "null")
    except (Error, ValueError, UnicodeDecodeError):
        return False
    asked = sent if isinstance(sent, list) else [sent]
    return bool(asked) and all(isinstance(each, dict) and isinstance(each.get("query"), str) and re.match(r"\s*(query\b|\{|fragment\b)", each["query"]) and "mutation" not in each["query"] for each in asked)


class Guard:
    """While it is on, nothing is sent to a site but what only asks. `stopped` names what was."""

    def __init__(self, context):
        self.context = context
        self.stopped = []

    async def __aenter__(self):
        await self.context.route("**/*", self.look)
        return self

    async def __aexit__(self, *_):
        with contextlib.suppress(Error):
            await self.context.unroute("**/*", self.look)

    async def look(self, route):
        request = route.request
        with contextlib.suppress(Error):
            if request.method in READS or reads(request):
                return await route.fallback()
            if request.resource_type != "ping" and not NOISE.search(request.url):
                self.stopped.append(urlsplit(request.url).hostname or "")
            await route.abort("blockedbyclient")


def summed(about, site, how, dialog):
    """Names one step with everything he said yes to."""
    held = {key: about[key] for key in ("tag", "kind", "name", "address", "button", "method", "action", "fields", "hidden", "around", "origin")}
    return hmac.new(SALT, json.dumps([held, site, how, dialog], sort_keys=True).encode(), "sha256").hexdigest()


def shown(about, site, how, dialog, pays):
    """What the card says about a step. Of a secret only that it is there."""
    return {
        "site": urlsplit(site).hostname or "", "secure": site.startswith("https://"), "frame": "" if about["origin"] in (origin(site), "null") else urlsplit(about["origin"]).hostname or "",
        "to": "" if not about["action"] or origin(about["action"]) == origin(site) else urlsplit(about["action"]).hostname or "",
        "button": about["button"] or about["name"] or "a button without a name", "address": about["address"], "signs_in": any(field["secret"] for field in about["fields"]),
        "fields": [{"name": field["name"], "value": "(filled in)" if field["secret"] else field["value"]} for field in about["fields"]],
        "around": about["around"], "dialog": dialog, "pays": pays,
    }


def origin(address):
    found = urlsplit(address)
    return f"{found.scheme}://{found.netloc}"


def sum_of(address):
    return hashlib.sha256(address.encode()).hexdigest()


def opens(address):
    """The card about an address that does something by being opened."""
    return {"site": urlsplit(address).hostname or "", "secure": address.startswith("https://"), "frame": "", "to": "", "button": "", "address": address,
            "signs_in": False, "fields": [], "around": "", "dialog": "", "pays": False}


class Asks(Exception):
    """This step waits for his yes."""

    def __init__(self, digest, card):
        super().__init__("asks")
        self.digest, self.card = digest, card


class Stuck(Exception):
    """This step could not be taken, by a name of hub/parts/browser/words.py."""


class Hands:
    """Carries out steps on one page of the browser. `go` opens an address the way the browser window does."""

    def __init__(self, tab, context, go, settle):
        self.tab, self.context, self.go, self.settle = tab, context, go, settle

    def control(self, ref):
        ref = str(ref or "").strip().strip("[]")
        if not re.fullmatch(r"(f\d+)?e\d+", ref):
            raise Stuck("no_such")
        return self.tab.page.locator(f"aria-ref={ref}")

    async def about(self, control, how):
        try:
            return await control.evaluate(ABOUT, how, timeout=3000)
        except Slow:
            raise Stuck("no_such") from None

    async def take(self, step, yes=""):
        """One step. Raises Asks when it needs a yes that `yes` is not, Stuck when it cannot be done."""
        do = str(step.get("do") or "")
        try:
            if do == "click":
                await self.press(self.control(step.get("on")), "click", yes)
            elif do == "type":
                await self.type(self.control(step.get("on")), str(step.get("text") or ""), bool(step.get("enter")), yes)
            elif do == "choose":
                await self.choose(self.control(step.get("on")), str(step.get("text") or ""), yes)
            elif do == "key":
                await self.key(str(step.get("text") or ""), yes)
            elif do == "scroll":
                await self.scroll(str(step.get("text") or "down"))
            elif do == "back":
                await self.tab.page.go_back(wait_until="commit", timeout=STEP_S * 1000)
            else:
                raise Stuck("no_step")
        except Slow:
            raise Stuck("covered") from None
        await self.settle(self.tab)

    async def press(self, control, how, yes):
        about = await self.about(control, how)
        if about["download"] or about["file"]:
            raise Stuck("file")
        site = self.tab.page.url
        found = group(about, how)
        if found == PAYS:
            raise Stuck("pays")
        if yes:
            digest, _, said = yes.partition(":")
            if summed(about, site, how, said) == digest:
                return await self.pressed(control, how, about, site, said)
            found = ASKS
        if found == ASKS:
            raise self.asks(about, site, how, "")
        if about["address"].startswith(("http://", "https://")) and how == "click" and not same_page(about["address"], site):
            return await self.go(self.tab, about["address"])
        await self.guarded(control, how, about, site)

    def asks(self, about, site, how, dialog):
        """Behind the sum stand the words of the site's own question, so the yes to it can be told from a yes without one."""
        return Asks(f"{summed(about, site, how, dialog)}:{dialog}", shown(about, site, how, dialog, False))

    async def do(self, control, how):
        if how == "enter":
            await control.press("Enter", timeout=STEP_S * 1000)
        else:
            await control.click(timeout=STEP_S * 1000)

    async def pressed(self, control, how, about, site, said):
        """The click he said yes to. A question the site asks on it is answered only when he saw that too."""
        asked = []

        async def answer(dialog):
            asked.append(dialog.message[:300])
            await (dialog.accept() if dialog.type == "beforeunload" or dialog.message[:300] == said else dialog.dismiss())

        with self.tab.answering(answer):
            await self.do(control, how)
            await asyncio.sleep(AFTER_S)
        if asked and asked[-1] != said:
            raise self.asks(about, site, how, asked[-1])

    async def guarded(self, control, how, about, site):
        if lets_through(about) and (about["submits"] or not about["field"]):
            await self.do(control, how)
            return await asyncio.sleep(AFTER_S)
        async with Guard(self.context) as guard:
            await self.do(control, how)
            await asyncio.sleep(AFTER_S)
            if guard.stopped and about["toggles"]:
                with contextlib.suppress(Error):
                    await self.do(control, how)
                    await asyncio.sleep(AFTER_S)
        if guard.stopped:
            raise self.asks(await self.about(control, how) if await control.count() else about, site, how, "")

    async def type(self, control, text, enter, yes):
        about = await self.about(control, "type")
        if about["secret"]:
            raise Stuck("secret")
        if not about["field"]:
            raise Stuck("no_field")
        if len(text) > TEXT_CHARS:
            raise Stuck("long")
        async with Guard(self.context):
            if text or not enter:
                await control.fill(text, timeout=STEP_S * 1000)
                await asyncio.sleep(AFTER_S / 2)
        if enter:
            await self.press(control, "enter", yes)

    async def choose(self, control, text, yes):
        about = await self.about(control, "choose")
        if about["tag"] != "select":
            raise Stuck("no_field")
        before = await control.evaluate("each => [...each.selectedOptions].map(option => option.value)")
        async with Guard(self.context) as guard:
            try:
                await control.select_option(label=text, timeout=2000)
            except Slow:
                raise Stuck("no_choice") from None
            await asyncio.sleep(AFTER_S)
            if guard.stopped:
                with contextlib.suppress(Error):
                    await control.select_option(value=before)
        if guard.stopped:
            raise Stuck("saves")

    async def key(self, text, yes):
        if text not in KEYS:
            raise Stuck("no_key")
        if text == "Enter":
            focused = self.tab.page.locator("*:focus").last
            if not await focused.count():
                raise Stuck("no_such")
            return await self.press(focused, "enter", yes)
        async with Guard(self.context):
            await self.tab.page.keyboard.press(text)
            await asyncio.sleep(AFTER_S / 2)

    async def scroll(self, text):
        page = self.tab.page
        if re.fullmatch(r"\[?(f\d+)?e\d+\]?", text):
            return await self.control(text).scroll_into_view_if_needed(timeout=STEP_S * 1000)
        far = {"down": "innerHeight * 0.85", "up": "-innerHeight * 0.85", "bottom": "document.documentElement.scrollHeight", "top": "-document.documentElement.scrollHeight"}.get(text)
        if not far:
            raise Stuck("no_step")
        await page.evaluate(f"scrollBy({{top: {far}, behavior: 'instant'}})")
        await asyncio.sleep(AFTER_S / 2)


def same_page(address, here):
    return address.partition("#")[0] == here.partition("#")[0] and "#" in address

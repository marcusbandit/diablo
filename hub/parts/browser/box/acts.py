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
from urllib.parse import unquote, urlsplit

from playwright.async_api import Error, TimeoutError as Slow

STEPS = 12
TEXT_CHARS = 5000
STEP_S = 10
AFTER_S = 0.8
LINGER_S = 2.5
KEYS = ("Enter", "Escape", "Tab", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "PageDown", "PageUp", "Home", "End")
FREE, ASKS, PAYS = "free", "asks", "pays"
SALT = secrets.token_bytes(16)

SECRET = r"""field => {
  const about = (field.getAttribute('autocomplete') || '').toLowerCase();
  return field.type === 'password' || field.hasAttribute('data-was-secret') || /(^|\s)(cc-|one-time-code|current-password|new-password)/.test(about)
    || ['text', 'tel', 'number'].includes(field.type) && /passw|passcode|adgangskode|kodeord|(^|[^a-z])(pwd|cvc|cvv)/i.test(`${field.name || ''} ${field.id || ''}`);
}"""
ABOUT = r"""(el, how) => {
  const clean = (text, most = 100000) => (text || '').replace(/\s+/g, ' ').trim().slice(0, most);
  const CONTROL = 'a[href],button,input,select,textarea,summary,label,[role=button],[role=link],[role=tab],[role=menuitem],[role=checkbox],[role=switch],[role=radio],[role=option]';
  let at = el.closest(CONTROL) || el;
  if (at.tagName === 'LABEL' && at.control) at = at.control;
  const tag = at.tagName.toLowerCase();
  const kind = (at.getAttribute('type') || (tag === 'button' ? 'submit' : '')).toLowerCase();
  const secret = SECRET;
  const named = field => clean(field.getAttribute('aria-label') || (field.labels && field.labels[0] && field.labels[0].innerText) || field.placeholder || field.name || field.id);
  const own = clean(at.getAttribute('aria-label') || (['submit', 'button', 'reset'].includes(kind) && tag === 'input' ? at.value : '') || at.innerText || at.title || at.getAttribute('alt') || (at.querySelector('img[alt]') || {}).alt || (at.labels ? named(at) : ''));
  const form = at.form || at.closest('form');
  const button = form && [...form.elements].find(each => (each.type === 'submit' || each.type === 'image') && !each.disabled);
  const submits = Boolean(form) && (how === 'enter' ? !['textarea', 'button'].includes(tag) : ['button', 'input'].includes(tag) && ['submit', 'image'].includes(kind));
  const sender = how === 'enter' ? button : at;
  const near = at.closest('dialog,[role=dialog],[role=alertdialog],form,li,tr,article,section,main') || document.body;
  const BANNER = "[id*='cookie' i],[class*='cookie' i],[aria-label*='cookie' i],[id*='consent' i],[class*='consent' i],[id*='onetrust' i],[id*='cybot' i],[id*='didomi' i],[id*='usercentrics' i]";
  const banner = Boolean(at.closest(BANNER)) || Boolean(at.closest('dialog,[role=dialog],[role=alertdialog]')) && /\bcookies?\b/i.test(near.innerText);
  let row = at;
  while (row.parentElement && row !== document.body && clean(row.innerText, 5000).length < own.length + 3) row = row.parentElement;
  const twins = [...at.getRootNode().querySelectorAll(at.tagName)].filter(each => each.innerText === at.innerText && each.value === at.value);
  const field = ['input', 'textarea', 'select'].includes(tag) && !['submit', 'button', 'reset', 'image'].includes(kind) || at.isContentEditable;
  const fields = [], hidden = [], long = [];
  const filled = submits ? form.elements : tag === 'a' || field ? [] : near.querySelectorAll('input,select,textarea');
  for (const each of filled) {
    const type = (each.type || '').toLowerCase();
    if (each.disabled || ['submit', 'button', 'reset', 'image', 'fieldset', 'output'].includes(type)) continue;
    if (type === 'hidden') { (each.value.length <= 24 && fields.length + hidden.length < 200 ? hidden : long).push([each.name, each.value]); continue; }
    let value = each.value;
    if (type === 'checkbox' || type === 'radio') { if (!each.checked) continue; value = each.value === 'on' ? 'yes' : value; }
    if (each.tagName === 'SELECT') value = [...each.selectedOptions].map(option => clean(option.textContent)).join(', ');
    if (type === 'file') value = [...each.files].map(file => file.name).join(', ');
    if (value) fields.push({name: named(each) || type, value: secret(each) ? '' : value, secret: secret(each), sum: secret(each) ? each.value : ''});
  }
  if (field && how === 'enter' && !submits) { const value = clean(at.isContentEditable ? at.innerText : at.value, 100000); if (value) fields.push({name: named(at) || 'Text', value: secret(at) ? '' : value, secret: secret(at), sum: secret(at) ? at.value : ''}); }
  if (tag !== 'a' && !(field && !submits)) {
    for (const each of (submits ? form : near).querySelectorAll("[contenteditable='' i],[contenteditable=true i],[contenteditable=plaintext-only i],iframe")) {
      let from = each;
      if (each.tagName === 'IFRAME') { try { from = each.contentDocument.body; if (!from.isContentEditable && each.contentDocument.designMode !== 'on') continue; } catch { continue; } }
      else if (each.parentElement && each.parentElement.isContentEditable) continue;
      const value = clean(from.innerText, 100000);
      if (value) fields.push({name: named(each) || 'Text', value, secret: false, sum: ''});
    }
  }
  const all = clean(near.innerText, 100000), line = clean(row.innerText, 5000);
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
    fields, hidden, long, all, line, nth: twins.indexOf(at), banner, origin: location.origin,
    searches: at.type === 'search' || ['searchbox', 'combobox'].includes(at.getAttribute('role')) || Boolean(at.closest('[role=search],search')) || /search|søg|sök|suche|find|query|filter/i.test([named(at), at.name, at.id].join(' ')),
  };
}""".replace("SECRET", SECRET)

PICKED = "each => [...document.querySelectorAll('input[type=radio]')].filter(one => one.name === each.name && one.form === each.form).findIndex(one => one.checked)"
PICK = """(each, at) => { const all = [...document.querySelectorAll('input[type=radio]')].filter(one => one.name === each.name && one.form === each.form); each.checked = false; if (all[at]) all[at].checked = true; }"""

PAY = re.compile(r"^order$|\b(pay|pay now|buy|buy now|(place|send) (my |your |the |an )?order|order now|(submit|complete|confirm|finish|make|send|authori[sz]e|process|place) (my |your |the |a )?(order|purchase|payment|checkout|booking)|purchase|donate|"
                 r"betal|betaling|køb|køb nu|bestil|bestil nu|afgiv (din )?(ordre|bestilling)|(gennemfør|bekræft|godkend|afslut|send) (din |dit )?(køb|ordre|bestilling|betaling)|"
                 r"betala|köp|köp nu|beställ|(slutför|bekräfta|genomför|lägg|skicka) (ditt |din )?(köp|order|beställning|betalning)|kjøp|kjøp nå|bestill|(fullfør|bekreft|gjennomfør|send) (ditt |din )?(kjøp|ordre|bestilling|betaling)|"
                 r"kaufen|bestellen|bezahlen|zahlungspflichtig|kostenpflichtig|(bestellung|kauf|zahlung) (abschicken|absenden|aufgeben|abschließen|bestätigen)|betalen|koop nu|"
                 r"payer|acheter|commander|(valider|confirmer|passer) (la |ma |votre )?commande|pagar|comprar|(realizar|confirmar) (el |tu )?pedido|paga|acquista|ordina|zapłać|kup teraz|kupuję|zamawiam|"
                 r"mobilepay|paypal|apple pay|google pay|klarna)\b", re.I)
ONWARD = re.compile(r"^(((continue|go|proceed|next|on|back|return)( on)?:? )(to )|(gå |fortsæt |videre |næste:? |tilbage )(videre )?(til )|(gå |fortsätt |vidare |tillbaka )(vidare )?(till )|(gå |fortsett |videre |tilbake )(videre )?(til )|weiter (zur? |zum ))"
                    r"(the |your |din |dit )?(payment|shipping|delivery|review|summary|betaling|levering|forsendelse|fragt|oversigt|betalning|leverans|frakt|zahlung|versand)( (method|methods|options|details|step|page|info|information))?$", re.I)
CART = re.compile(r"^(add|læg|tilføj|put)\b.{0,24}\b(cart|basket|bag|trolley|kurv|kurven|indkøbskurv|indkøbskurven)$|^(\+|-|\u2212|\u2013)$|"
                  r"^(increase|decrease|øg|forøg|reducer|formindsk)( (the )?(quantity|qty|item|items|number|antal|antallet|mængde|mængden)\b.{0,40})?$", re.I)
REJECTS = re.compile(r"^(reject|decline|deny|refuse|afvis|nej tak|no,? thanks)\b.{0,30}$|^((accept|allow|use|tillad|accepter|brug)? ?(only|kun) .{0,12}(necessary|essential|nødvendige)|necessary only)\b.{0,20}$", re.I)
CONSENTS = re.compile(r"^(i )?(accept|allow|agree|ok|okay|got it|accepter|tillad|godkend)( (all|any|selected|and close|and continue|alle|alt|valgte|og luk|(all |alle )?(the )?cookies))*$", re.I)
HARMLESS = re.compile(r"^(close|dismiss|luk|not now|ikke nu|skip|spring over|menu|search|søg|find|filters?|filtrer|sort( by)?|sorter|apply filters?|anvend( filtre)?|"
                      r"((show|see|load|view|read|vis|læs|hent|se)\b.{0,30})|(next|previous|næste|forrige)( page| side)?|\d{1,4}|print|zoom (in|out)|(continue|keep|fortsæt)( with| med)?( at)? ?(shopping|handle)|((go|proceed|continue|gå|fortsæt) (to|til) )?(the |your |din )?(checkout|cart|basket|kasse|kassen|kurv|kurven)|til kassen)$", re.I)
ENDS = re.compile(r"\b(log ?(out|off)|sign ?(out|off)|log ud|unsubscribe|afmeld|opt ?out|delete|slet|remove|fjern|confirm|bekræft|approve|godkend|vote|accept|accepter|decline|reject|afvis)\b", re.I)
ENDS_PATH = re.compile(r"(^|[/_.=&?-])(log[-_]?(out|off)|sign[-_]?(out|off)|log[-_]?ud|unsubscribe|afmeld|opt[-_]?out|delete|remove|slet|confirm|approve|accept|decline|reject|vote|add[-_]?to[-_]?(cart|basket|wishlist)|"
                       r"(one|1)[-_]?click([-_]?\w+)?|(buy|order)[-_]?now|(place|submit)[-_]?order)($|[/_.=&?-])", re.I)
READS = {"GET", "HEAD", "OPTIONS"}
ASKING = re.compile(r"(^|/)(_?m?search|suggest(ions?)?|autocomplete|typeahead)(/(products?|suggestions?|results?|query))?(\.\w{2,4})?/?$", re.I)
NOISE_HOSTS = re.compile(r"(^|[.-])(analytics|google-analytics|googletagmanager|doubleclick|facebook|hotjar|clarity|segment|sentry|newrelic|nr-data|datadoghq|mixpanel|amplitude|fullstory|cookiebot|onetrust|cookielaw|didomi|usercentrics)([.-]|$)", re.I)
NOISE = re.compile(r"(^|/)(collect|beacon|rum|metrics|telemetry|analytics|csp-report|cookie-?consent|consent-?log)/?$", re.I)
QUIET = re.compile(r"^\W*(\d{1,3}|.{0,20}\b(ping|pong|heartbeat)\b.{0,40})?\W*$", re.I | re.S)
SEARCH_HOSTS = (".algolia.net", ".algolianet.com", ".algolia.io", ".typesense.net")


def commits(address, name=""):
    """Whether merely opening an address could do something: sign out, unsubscribe, confirm."""
    found = urlsplit(address)
    return any(ENDS_PATH.search(unquote(part)) for part in (found.path, f"?{found.query}")) or bool(ENDS.search(name))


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
        return FREE if ASKING.search(urlsplit(about["action"]).path) and (HARMLESS.search(name) or not name) else ASKS
    if how == "enter" and about["field"] and about["fields"] and not about["searches"]:
        return ASKS
    if how == "enter" or about["field"] or about["toggles"] or about["opens"]:
        return FREE
    if harmless or CONSENTS.search(name) and about["banner"]:
        return FREE
    return ASKS


def lets_through(about):
    """Whether what the button sends is what it is for: a thing in the cart, or an answer about cookies."""
    name = about["button"] or about["name"]
    return bool(CART.search(name) or about["banner"] and (REJECTS.search(name) or CONSENTS.search(name)))


def reads(request):
    """Whether a request that sends something only asks for something: a search, or a GraphQL query."""
    found = urlsplit(request.url)
    if (found.hostname or "").endswith(SEARCH_HOSTS) or ASKING.search(found.path):
        return True
    try:
        sent = json.loads(request.post_data or "null")
    except (Error, ValueError, UnicodeDecodeError):
        return False
    asked = sent if isinstance(sent, list) else [sent]
    return bool(asked) and all(isinstance(each, dict) and isinstance(each.get("query"), str) and re.match(r"\s*(query\b|\{|fragment\b)", each["query"]) and "mutation" not in each["query"] for each in asked)


def noise(request):
    """Whether a request only counts visitors, so that stopping it needs no word."""
    found = urlsplit(request.url)
    return request.resource_type == "ping" or bool(NOISE_HOSTS.search(found.hostname or "") or NOISE.search(found.path))


class Guard:
    """While it is on, the pages of one tab send nothing to a site but what only asks. `stopped` names what was held back. It stays on
    while a card waits, since a page tries again by itself."""

    def __init__(self, tab, context):
        self.tab, self.context = tab, context
        self.on, self.stopped, self.ending, self.turn = False, [], None, asyncio.Lock()

    @contextlib.asynccontextmanager
    async def watch(self, linger=0.0):
        await self.up()
        try:
            yield self
        finally:
            if linger:
                self.ending = asyncio.create_task(self.later(linger))
            elif not self.stopped:
                await self.off()

    def stay(self):
        """Lets what was to end it by itself not do so."""
        if self.ending is not None:
            self.ending.cancel()
            self.ending = None

    async def later(self, seconds):
        await asyncio.sleep(seconds)
        self.ending = None
        await self.off()

    async def up(self):
        self.stay()
        async with self.turn:
            self.stopped = []
            if not self.on:
                self.on = True
                await self.context.route("**/*", self.look)

    async def off(self):
        self.stay()
        async with self.turn:
            if self.on:
                self.on = False
                with contextlib.suppress(Error):
                    await self.context.unroute("**/*", self.look)

    def ours(self, request):
        try:
            return request.frame.page in self.tab.pages
        except Error:
            return True

    async def look(self, route):
        request = route.request
        with contextlib.suppress(Error):
            if not self.on or not self.ours(request) or request.method in READS or reads(request):
                return await route.fallback()
            if not noise(request):
                self.stopped.append(urlsplit(request.url).hostname or "")
            await route.abort("blockedbyclient")

    async def listen(self, page):
        """Stands between a page and its web sockets."""
        def opened(socket):
            server = socket.connect_to_server()

            def said(message):
                if self.on and not QUIET.match(message if isinstance(message, str) else message.decode(errors="replace")):
                    self.stopped.append(urlsplit(socket.url).hostname or "")
                else:
                    server.send(message)

            socket.on_message(said)

        with contextlib.suppress(Error):
            await page.route_web_socket(re.compile(""), opened)


def summed(about, site, how, dialog):
    """Names one step with everything he said yes to."""
    held = {key: about[key] for key in ("tag", "kind", "name", "address", "button", "method", "action", "fields", "hidden", "long", "nth", "origin")} | {"around": around(about["all"], about["line"])}
    return hmac.new(SALT, json.dumps([held, site.removesuffix("#"), how, dialog], sort_keys=True).encode(), "sha256").hexdigest()


def around(near, line):
    """The words around a button, with its own line first."""
    line, short = line[:200], near if len(near) <= 500 else f"{near[:500]}…"
    return short if near.startswith(line) else f"{line}\n{short}"


def shown(about, site, how, dialog, clean):
    """What the card says about a step. Of a secret only that it is there. `clean` takes out what may not be read before anything is cut short."""
    (near,), (line,), (button,) = clean([about["all"]]), clean([about["line"]]), clean([about["button"] or about["name"]])
    return {
        "site": urlsplit(site).hostname or "", "secure": site.startswith("https://"), "frame": "" if about["origin"] in (origin(site), "null") else urlsplit(about["origin"]).hostname or "",
        "to": "" if not about["action"] or origin(about["action"]) == origin(site) else urlsplit(about["action"]).hostname or "",
        "button": button[:300] or "a button without a name", "address": about["address"], "signs_in": any(field["secret"] for field in about["fields"]),
        "fields": [{"name": clean([field["name"]])[0][:80], "value": "(filled in)" if field["secret"] else field["value"]} for field in about["fields"]],
        "around": around(near, line), "dialog": dialog, "pays": False,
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

    def __init__(self, tab, go, settle, clean=list):
        self.tab, self.go, self.settle, self.clean = tab, go, settle, clean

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
        return Asks(f"{summed(about, site, how, dialog)}:{dialog}", shown(about, site, how, dialog, self.clean))

    async def do(self, control, how):
        if how == "enter":
            await control.press("Enter", timeout=STEP_S * 1000)
        else:
            await control.click(timeout=STEP_S * 1000)

    async def pressed(self, control, how, about, site, said):
        """The click he said yes to. A question the site asks on it is answered only when he saw that too. From the moment it is pressed the
        yes is used up (`tab.acted`), whatever comes of it."""
        asked, sent = [], []

        async def answer(dialog):
            words = self.clean([" ".join(dialog.message.split())])[0][:300]
            if dialog.type in ("alert", "beforeunload") or words == said:
                return await dialog.accept()
            asked.append(words)
            await dialog.dismiss()

        def saw(request):
            if request.method not in READS and not reads(request) and not noise(request):
                sent.append(request.url)

        await self.tab.guard.off()
        if how != "enter":
            await control.click(trial=True, timeout=STEP_S * 1000)
        self.tab.acted = True
        page, late = self.tab.page, False
        page.on("request", saw)
        try:
            with self.tab.answering(answer):
                try:
                    await self.do(control, how)
                except Slow:
                    late = True
                await asyncio.sleep(AFTER_S)
        finally:
            page.remove_listener("request", saw)
        if asked and not sent:
            raise self.asks(about, site, how, asked[-1])
        if asked or late:
            raise Stuck("asked" if asked else "late")

    async def guarded(self, control, how, about, site):
        guard = self.tab.guard
        if lets_through(about) and (about["submits"] or not about["field"]):
            await guard.off()
            await self.do(control, how)
            return await asyncio.sleep(AFTER_S)
        before = await control.evaluate(PICKED) if about["toggles"] else None
        async with guard.watch():
            await self.do(control, how)
            await asyncio.sleep(AFTER_S)
            if guard.stopped and about["toggles"]:
                with contextlib.suppress(Error):
                    if about["kind"] == "radio":
                        await control.evaluate(PICK, before)
                    else:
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
        async with self.tab.guard.watch(linger=LINGER_S):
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
        async with self.tab.guard.watch(linger=LINGER_S) as guard:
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
            return await self.press(focused, "enter" if (await self.about(focused, "enter"))["field"] else "click", yes)
        async with self.tab.guard.watch(linger=LINGER_S):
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

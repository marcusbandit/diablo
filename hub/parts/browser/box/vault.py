"""His passwords, code seeds and cards, on the browser's box alone, and the hand that types them.

They come in from a device he paired and never go out again: the hub is told the site and the first two characters of the name.
A value is typed only into a field whose own frame, and the page around it, are on the site it was saved for. All that leaves for
the hub passes `veil`, so a page that shows a value back to him does not show it to Diablo.
"""

import asyncio
import base64
import binascii
import contextlib
import csv
import hashlib
import hmac
import io
import json
import re
import secrets
import struct
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

from playwright.async_api import Error

from . import live
from .kept import write

HIDDEN = "(hidden)"
LEAST = 4
SEEN_S = 600
LOGINS, CARDS = 3000, 10
STEPS = 4
AFTER_S = 1.0
TILLS = ("stripe.com", "stripe.network", "adyen.com", "adyenpayments.com", "quickpay.net", "klarna.com", "klarnacdn.net", "braintreegateway.com", "braintree-api.com", "nets.eu", "dibspayment.eu",
         "bambora.com", "worldline-solutions.com", "checkout.com", "shopifycs.com", "shopify.com", "mollie.com", "epay.eu", "epay.dk", "onpay.io", "reepay.com", "frisbii.com", "pensopay.com", "squarecdn.com", "squareup.com",
         "worldpay.com", "cybersource.com", "authorize.net", "payex.com", "swedbankpay.com", "valitor.com", "paypal.com")

FIELDS = r"""() => {
  const seen = field => { const box = field.getBoundingClientRect(), style = getComputedStyle(field); return box.width > 4 && box.height > 4 && style.visibility !== 'hidden' && style.opacity !== '0' && !field.disabled && !field.readOnly; };
  const words = field => [field.name, field.id, field.placeholder, field.getAttribute('aria-label'), field.labels && field.labels[0] && field.labels[0].innerText].join(' ').toLowerCase();
  const told = field => (field.getAttribute('autocomplete') || '').toLowerCase();
  const all = [...document.querySelectorAll('input,select')].filter(field => seen(field) && !['hidden', 'submit', 'button', 'checkbox', 'radio', 'image', 'file'].includes(field.type));
  const kind = field => {
    const auto = told(field), about = words(field);
    if (/cc-number/.test(auto) || /card.?number|kortnummer|cardnumber/.test(about)) return 'number';
    if (/cc-csc/.test(auto) || /\b(cvc|cvv|csc|cid)\b|security code|kontrolcifre|sikkerhedskode/.test(about)) return 'csc';
    if (/cc-exp-month/.test(auto) || /exp\w*.?(month|mm)|udløbsmåned/.test(about)) return 'month';
    if (/cc-exp-year/.test(auto) || /exp\w*.?(year|yy)|udløbsår/.test(about)) return 'year';
    if (/cc-exp/.test(auto) || /expir|exp.?date|udløb|mm ?\/ ?yy|mm ?\/ ?åå/.test(about)) return 'exp';
    if (/cc-name/.test(auto) || /name on card|card.?holder|kortholder|navn på kort/.test(about)) return 'holder';
    if (field.type === 'password') return /new-password/.test(auto) ? '' : 'password';
    if (/one-time-code/.test(auto) || /\b(otp|totp|2fa|mfa)\b|(verification|security|authenticat\w*|one.?time|login).{0,12}code|engangskode|bekræftelseskode/.test(about)) return 'code';
    if (/username|email/.test(auto) || field.type === 'email' || /user|e-?mail|login|brugernavn|account/.test(about) && field.type !== 'search') return 'name';
    return '';
  };
  window.__fields = all;
  const near = all.find(field => field.type === 'password');
  return all.map((field, at) => ({at, kind: kind(field) || (near && field.form && field.form === near.form && ['text', 'tel', ''].includes(field.type) && all.indexOf(near) === at + 1 ? 'name' : ''), filled: Boolean(field.value), tag: field.tagName,
    to: field.form ? new URL(field.form.getAttribute('action') || '', document.baseURI).href : '', options: field.tagName === 'SELECT' ? [...field.options].map(each => [each.value, each.textContent.trim()]) : []}));
}"""
SEND = r"""field => {
  const form = field.form;
  const button = form && [...form.elements].find(each => (each.type === 'submit' || each.type === 'image') && !each.disabled && each.getBoundingClientRect().width > 4);
  return button || field;
}"""


class Refused(Exception):
    """Nothing was typed. The name of why is one of hub/parts/browser/words.py."""


def host_of(address):
    """The host an entry belongs to: example.com for https://www.example.com/login. Empty when there is none."""
    text = str(address or "").strip().lower()
    try:
        host = (urlsplit(text if "://" in text else f"https://{text}").hostname or "").strip(".")
    except ValueError:
        return ""
    return host.removeprefix("www.") if "." in host and re.fullmatch(r"[\w.-]+", host) else ""


def belongs(host, saved):
    """Whether a page of this host may have what was saved for `saved`: that host itself, or one under it."""
    host = str(host or "").lower().strip(".").removeprefix("www.")
    return bool(saved) and (host == saved or host.endswith(f".{saved}"))


def is_till(host):
    """Whether a host is a payment service, which shops send their customers to."""
    return any(belongs(host, till) for till in TILLS)


def code_of(seed, now=None):
    """The six digits an authenticator shows for a seed now (RFC 6238)."""
    counter = int((time.time() if now is None else now) // 30)
    digest = hmac.new(base64.b32decode(seed), struct.pack(">Q", counter), hashlib.sha1).digest()
    at = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[at:at + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


def seed_of(text):
    """A seed as an authenticator takes it, from the letters or the otpauth address of a QR code. Empty when it is none."""
    text = str(text or "").strip()
    if text.lower().startswith("otpauth://"):
        found = re.search(r"[?&]secret=([^&]+)", text, re.I)
        text = found[1] if found else ""
    text = re.sub(r"[\s-]", "", text).upper().rstrip("=")
    text += "=" * (-len(text) % 8)
    try:
        return text if text and base64.b32decode(text) else ""
    except (binascii.Error, ValueError):
        return ""


def right_number(number):
    """Whether a card number adds up (Luhn)."""
    digits = [int(each) for each in number]
    return 12 <= len(digits) <= 19 and sum(sum(divmod(digit * 2, 10)) if at % 2 else digit for at, digit in enumerate(reversed(digits))) % 10 == 0


def from_csv(text):
    """The logins of a password manager's CSV, as (site, name, password, seed)."""
    names = {"site": ("url", "login_uri", "website", "web site", "uri", "urls", "location"), "name": ("username", "login_username", "user", "login", "email"),
             "password": ("password", "login_password"), "seed": ("otpauth", "totp", "login_totp", "otp", "one-time password", "2fa")}
    rows = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    heads = {str(head or "").strip().lower(): head for head in rows.fieldnames or []}
    held = {key: next((heads[each] for each in options if each in heads), None) for key, options in names.items()}
    if not held["site"] or not held["password"]:
        raise Refused("csv")
    out = []
    for row in rows:
        one = {key: str(row.get(head) or "").strip() if head else "" for key, head in held.items()}
        out.append((one["site"].split(",")[0].split("\n")[0], one["name"], str(row.get(held["password"]) or ""), one["seed"]))
    return out


class Vault:
    def __init__(self, home):
        self.path = Path(home) / "vault.json"
        self.shown = {}

    def held(self):
        try:
            found = json.loads(self.path.read_text())
        except FileNotFoundError:
            found = {}
        except (OSError, ValueError):
            raise Refused("vault") from None
        return {"logins": list(found.get("logins") or []), "cards": list(found.get("cards") or [])}

    def write(self, held):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        write(self.path, held)

    def told(self):
        """What may leave the box about them."""
        held = self.held()
        return {
            "logins": [{"id": each["id"], "site": each["site"], "name": hint(each["name"]), "code": bool(each.get("seed"))} for each in sorted(held["logins"], key=lambda each: each["site"])],
            "cards": [{"id": each["id"], "name": f"•••• {each['number'][-4:]}", "until": f"{each['month']:02d}/{each['year'] % 100:02d}"} for each in held["cards"]],
        }

    def keep_login(self, site, name, password, seed=""):
        self._logins([(site, name, password, seed)], strict=True)

    def take_csv(self, text):
        """Takes the logins of a file in. (how many were kept, how many could not be)"""
        found = from_csv(text)
        return self._logins(found), len(found)

    def _logins(self, found, strict=False):
        held, kept = self.held(), 0
        for site, name, password, seed in found:
            host, name, ready = host_of(site), str(name or "").strip(), seed_of(seed)
            if not host or not password or len(password) > 500 or len(name) > 300 or seed and not ready and strict:
                if strict:
                    raise Refused("login_site" if not host else "login_seed" if seed and not ready else "login_empty")
                continue
            held["logins"] = [each for each in held["logins"] if (each["site"], each["name"]) != (host, name)]
            held["logins"].append({"id": secrets.token_hex(6), "site": host, "name": name, "password": password, "seed": ready, "at": time.time()})
            kept += 1
        if len(held["logins"]) > LOGINS:
            raise Refused("vault_full")
        self.write(held)
        return kept

    def keep_card(self, number, month, year, holder=""):
        number = re.sub(r"[\s-]", "", str(number or ""))
        try:
            month, year = int(month), int(year)
        except (TypeError, ValueError):
            raise Refused("card_date") from None
        year += 2000 if year < 100 else 0
        if not number.isdigit() or not right_number(number):
            raise Refused("card_number")
        if not 1 <= month <= 12 or (year, month) < time.localtime()[:2] or year > time.localtime()[0] + 25:
            raise Refused("card_date")
        held = self.held()
        held["cards"] = [each for each in held["cards"] if each["number"] != number][-CARDS + 1:]
        held["cards"].append({"id": secrets.token_hex(6), "number": number, "month": month, "year": year, "holder": str(holder or "").strip()[:100]})
        self.write(held)

    def drop(self, entry):
        held = self.held()
        self.write({key: [each for each in rows if each["id"] != entry] for key, rows in held.items()})

    def login(self, host):
        """The login for a page of this host: the one saved for the closest host. Raises Refused when there is none or more than one."""
        found = [each for each in self.held()["logins"] if belongs(host, each["site"])]
        if not found:
            raise Refused("no_login")
        closest = max(len(each["site"]) for each in found)
        found = [each for each in found if len(each["site"]) == closest]
        if len(found) > 1:
            raise Refused("two_logins")
        return found[0]

    def card(self):
        cards = self.held()["cards"]
        return cards[-1] if cards else None

    def code(self, login):
        code = code_of(login["seed"])
        self.shown[code] = time.monotonic()
        return code

    def values(self):
        """Every value that may not leave: as it is, as it stands in an address and in JSON, the longest first, and a pattern for the
        ones made of digits, which a page likes to space out."""
        now = time.monotonic()
        self.shown = {code: at for code, at in self.shown.items() if now - at < SEEN_S}
        try:
            held = self.held()
        except Refused:
            held = {"logins": [], "cards": []}
        plain = {value for each in held["logins"] for value in (each["password"], each.get("seed", "").rstrip("=")) if len(value) >= LEAST}
        forms = {form for value in plain for form in (value, quote(value, safe=""), json.dumps(value)[1:-1])}
        digits = [each["number"] for each in held["cards"]] + list(self.shown)
        return sorted(forms, key=len, reverse=True), re.compile("|".join(r"[\s-]?".join(each) for each in digits)) if digits else None

    def veil(self, found):
        """An answer for the hub with every value of the vault taken out of it."""
        forms, digits = self.values()

        def one(each):
            if isinstance(each, str):
                for form in forms:
                    if form in each:
                        each = each.replace(form, HIDDEN)
                return digits.sub(HIDDEN, each) if digits else each
            if isinstance(each, dict):
                return {key: one(value) for key, value in each.items()}
            return [one(value) for value in each] if isinstance(each, (list, tuple)) else each

        return one(found) if forms or digits else found

    async def covers(self, page):
        """What of a page a picture may not show: every place that has a value of the vault on it."""
        forms, digits = self.values()
        out = []
        if not forms and digits is None:
            return out
        for frame in page.frames:
            with contextlib.suppress(Error):
                text = await frame.evaluate("() => document.documentElement.innerText || ''")
                fields = frame.locator("input,textarea")
                values = await fields.evaluate_all("fields => fields.map(field => field.value || '')")
                here = [re.escape(form) for form in forms if form in text] + ([digits.pattern] if digits and digits.search(text) else [])
                if here:
                    out.append(frame.get_by_text(re.compile("|".join(here))))
                out += [fields.nth(at) for at, value in enumerate(values) if any(form in value for form in forms) or digits and digits.search(value)]
        return out


def hint(name):
    return f"{name[:2]}…" if name else ""


def secure(address):
    return address.startswith("https://")


class Typist:
    """Types from the vault into a page. `plain` lets sites without https count, for the tests, which have none."""

    def __init__(self, vault, tab, settle, plain=False):
        self.vault, self.tab, self.settle, self.plain = vault, tab, settle, plain

    def on(self, address, saved):
        return (secure(address) or self.plain) and belongs(urlsplit(address).hostname, saved)

    async def fields(self, fits):
        """The fields of every frame that `fits` lets through, as (frame, field)."""
        out = []
        for frame in self.tab.page.frames[:30]:
            if fits(frame.url):
                with contextlib.suppress(Error):
                    out += [(frame, field) for field in await frame.evaluate(FIELDS)]
        return out

    async def put(self, frame, field, value, fits):
        """Types one value. The field is held on to while its frame's address is checked, so a page that moves on in between gets nothing."""
        handle = (await frame.evaluate_handle("at => window.__fields[at]", field["at"])).as_element()
        if handle is None or not fits(await handle.evaluate("field => field.ownerDocument.defaultView.location.href")):
            raise Refused("moved")
        if field["tag"] == "SELECT":
            choice = next((each[0] for each in field["options"] if any(re.sub(r"\D", "", part).lstrip("0") in (str(value), str(value)[-2:]) for part in each if re.search(r"\d", part))), None)
            if choice is None:
                raise Refused("no_choice")
            await handle.select_option(value=choice, timeout=5000)
        else:
            await handle.fill(str(value), timeout=5000)
        return handle

    async def send(self, handle):
        button = (await handle.evaluate_handle(SEND)).as_element()
        if button and await button.evaluate("(button, field) => button !== field", handle):
            await button.click(timeout=8000)
        else:
            await handle.press("Enter", timeout=8000)
        await asyncio.sleep(AFTER_S)
        await self.settle(self.tab)

    async def sign_in(self, site):
        """Signs in on the page that is open, over as many pages as the site makes of it. `site` is what he said yes to. A password
        goes in once only: a site that asks for it again did not take it, and trying more often would lock him out."""
        host = urlsplit(self.tab.page.url).hostname
        if not belongs(host, host_of(site)):
            raise Refused("other_site")
        login = self.vault.login(host)
        done = set()

        def fits(address):
            return self.on(address, login["site"])

        for _ in range(STEPS):
            page = self.tab.page
            if not fits(page.url):
                return self.ended(login, done, "" if "password" in done else "moved")
            if await live.wall(page) == "captcha":
                return self.ended(login, done, "captcha")
            found = await self.fields(fits)
            wanted = {"name": login["name"], "password": login["password"], "code": login.get("seed")}
            here = {kind: next((each for each in found if each[1]["kind"] == kind), None) for kind in wanted}
            if here["password"] and "password" in done:
                return self.ended(login, done, "not_taken")
            if here["code"] and ("code" in done or not login.get("seed")):
                return self.ended(login, done, "not_taken" if "code" in done else "code")
            ready = [kind for kind in ("name", "password", "code") if here[kind] and wanted[kind] and kind not in done]
            if not ready or not (here["password"] or here["code"]) and "password" in done:
                break
            last = None
            for kind in ready:
                frame, field = here[kind]
                if field["to"].startswith("http") and not fits(field["to"]):
                    raise Refused("sends_away")
                last = await self.put(frame, field, self.vault.code(login) if kind == "code" else wanted[kind], fits)
                done.add(kind)
            await self.send(last)
        return self.ended(login, done, "" if "password" in done else "no_form")

    @staticmethod
    def ended(login, done, why):
        return {"signed": bool("password" in done and not why), "typed": bool(done), "why": why, "name": hint(login["name"]), "site": login["site"]}

    def takes_card(self, shop):
        """The pages a card may be typed on for this shop: its own, and those of a payment service."""
        def fits(address):
            host = urlsplit(address).hostname
            return (secure(address) or self.plain) and (belongs(host, shop) or is_till(host))

        return fits

    async def sees_card(self, shop):
        return any(field["kind"] == "number" for _, field in await self.fields(self.takes_card(shop)))

    async def pay_with_card(self, shop):
        """Fills in a card on a page of this shop, or of a payment service in it. Never its security code: he types that.
        Whether there was a place for a card, and whether it wants the code."""
        fits = self.takes_card(shop)
        if not fits(self.tab.page.url):
            raise Refused("moved")
        found = await self.fields(fits)
        here = {}
        for each in found:
            here.setdefault(each[1]["kind"], each)
        if "number" not in here:
            return {"card": False, "code": False}
        card = self.vault.card()
        if card is None:
            return {"card": True, "code": True, "why": "no_card"}
        month, year = f"{card['month']:02d}", str(card["year"])
        for kind, value in (("number", card["number"]), ("exp", f"{month}/{year[-2:]}"), ("month", month), ("year", year if here.get("year") and here["year"][1]["tag"] == "SELECT" else year[-2:]), ("holder", card["holder"])):
            if kind in here and value and not (kind == "exp" and "month" in here):
                frame, field = here[kind]
                await self.put(frame, field, card["month"] if kind == "month" and field["tag"] == "SELECT" else value, fits)
        return {"card": True, "code": "csc" in here}

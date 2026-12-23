"""His passwords, code seeds and cards, on the browser's box alone, and the hand that types them.

The file is sealed with a key the hub keeps (sealed.py), so without a request of the hub nothing here can read it. They come in from a
device he paired and never go out again: the hub is told the site and the first two characters of the name. A value is typed only into a
field whose own frame, and the page around it, are on the very site it was saved for, and whose form goes there too. All that
leaves for the hub passes `veil`, so a page that shows a value back to him does not show it to Diablo.
"""

import asyncio
import base64
import binascii
import contextlib
import contextvars
import csv
import functools
import hashlib
import hmac
import html
import io
import itertools
import json
import re
import secrets
import struct
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.async_api import Error

from . import live, sealed
from .kept import write

HIDDEN = "(hidden)"
LEAST, LEAST_DIGITS = 4, 6
TRIES, TRIED_S = 2, 3600
SEEN_S = 600
LOGINS, CARDS = 3000, 10
STEPS = 4
AFTER_S = 1.0
TAKES_S = 12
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
  const part = field => field.form || field.closest('section,article,main,dialog,[role=dialog]') || document.body;
  const about = field => [part(field).innerText, field.form && field.form.getAttribute('action'), part(field).id, part(field).className].join(' ').slice(0, 3000);
  return all.map((field, at) => ({at, kind: kind(field) || (near && field.form && field.form === near.form && ['text', 'tel', ''].includes(field.type) && all.indexOf(near) === at + 1 ? 'name' : ''), tag: field.tagName,
    form: field.form ? [...document.forms].indexOf(field.form) : -1, twice: all.filter(each => each.type === 'password' && each.form === field.form).length > 1, about: field.type === 'password' || kind(field) !== 'name' ? '' : about(field),
    options: field.tagName === 'SELECT' ? [...field.options].map(each => [each.value, each.textContent.trim()]) : []}));
}"""
BUTTON = r"""
  const form = field.form, attr = (each, name) => Element.prototype.getAttribute.call(each, name);
  const all = form ? [...document.querySelectorAll('button,input')].filter(each => each.form === form && (each.type === 'submit' || each.type === 'image')) : [];
  const button = all.find(each => !each.disabled && each.getBoundingClientRect().width > 4);
"""
SEND = f"field => {{ {BUTTON} return button || field; }}"
GOES = f"""field => {{ {BUTTON}
  const used = button || all.find(each => !each.disabled), own = used && attr(used, 'formaction');
  return form ? new URL(own || attr(form, 'action') || '', document.baseURI).href : ''; }}"""
SIGNS = re.compile(r"\b(log ?in|log ?on|sign ?in|continue|next|log ind|login|fortsæt|næste|logga in|logg inn|anmelden|weiter|einloggen|connexion|username|user name|brugernavn)\b", re.I)
LISTS = re.compile(r"\b(newsletters?|subscribe|nyhedsbrev\w*|tilmeld\w*|sign ?up|register|registrer|create (an )?account|opret|join)\b", re.I)
SECRET_WORDS = r"(passwords?|user ?names?|e-?mail( address)?|credentials|login|log ?in|adgangskode\w*|kodeord\w*|brugernavn\w*|passwort|kennwort|benutzername|passord\w*|lösenord\w*|användarnamn\w*|wachtwoord|mot de passe|code|kode\w*)"
WRONG_WORDS = r"(incorrect|wrong|invalid|not (correct|right|valid|recogni[sz]ed)|(do|does|did)(n['\u2019]?t| not) match|passer ikke|stemmer ikke|stämmer inte|(er|är|var) (forkert\w*|ugyldig\w*|feil|fel\w*)|forkert\w*|ugyldig\w*|feil|fel|felaktig\w*|falsch\w*|ungültig\w*|stimmt nicht|onjuist|incorrecte?|failed|fejlede)"
WRONG = re.compile(rf"\b{WRONG_WORDS}\b(\W+\w+){{0,3}}?\W+{SECRET_WORDS}\b|\b{SECRET_WORDS}\b(\W+\w+){{0,5}}?\W+{WRONG_WORDS}\b|\b(could(n['\u2019]?t| not) (log|sign) you in|couldn['\u2019]?t find your account|too many (failed )?(attempts|tries)|for mange forsøg|account (is |has been )?locked|kontoen er (spærret|låst))\b", re.I)
AGAIN = re.compile(r"\b(try again|prøv igen|prøv på nytt|försök igen|versuchen sie es (erneut|noch einmal)|erneut versuchen|réessayez|(could|can) ?(not|n['\u2019]?t) (log|sign) (you )?in|(kunne|kan) ikke logge|kunde inte logga|konnten sie nicht anmelden|something went wrong|noget gik galt)\b", re.I)
OUT = re.compile(r"\b(log ?out|sign ?out|log ?off|log ud|logga ut|logg ut|abmelden|déconnexion|you are (now )?(signed|logged) in|du er (nu )?logget ind)\b", re.I)
INSIDE = re.compile(r"\b((my|your) (account|profile|orders)|min (konto|profil|side)|mine ordrer)\b|^\s*(welcome|velkommen|hi|hello|hej)\b(?! to\b)", re.I | re.M)
APART = re.compile(r"[\s+|\-]+")
WRITTEN = re.compile(r"(?:%[0-9a-f]{2})+|&(?:#\d{1,7}|#x[0-9a-f]{1,6}|[a-z]{2,8});|\\u[0-9a-f]{4}|\\[\"\\/]|[\s+|\-]+", re.I)
TWICE = re.compile(r"(?:%(?:25)*[0-9a-f]{2})+|&(?:amp;)*(?:#\d{1,7}|#x[0-9a-f]{1,6}|[a-z]{2,8});|\\+u[0-9a-f]{4}|\\+[\"\\/]|[\s+|\-]+", re.I)
SHOWN = r"""() => {
  const all = window.__shown = [];
  const gather = root => { for (const each of root.querySelectorAll('*')) { all.push(each); if (each.shadowRoot) gather(each.shadowRoot); } };
  gather(document);
  const texts = [], mixed = [], extras = [], where = new Map(all.map((each, at) => [each, at]));
  const drawn = (each, part) => { const held = getComputedStyle(each, part).content; if (/^".*"$/s.test(held)) mixed.push([where.get(each) ?? 0, held.slice(1, -1)]); };
  const walk = root => {
    for (const node of root.childNodes) {
      if (node.nodeType === 3 && node.data.trim()) for (const held of [texts, mixed]) held.push([where.get(root instanceof ShadowRoot ? root.host : root) ?? 0, node.data]);
      if (node.nodeType !== 1 || ['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE'].includes(node.tagName)) continue;
      drawn(node, '::before');
      if (node.shadowRoot) walk(node.shadowRoot);
      walk(node);
      drawn(node, '::after');
    }
  };
  walk(document);
  all.forEach((each, at) => {
    if (['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE'].includes(each.tagName)) return;
    const drawn = ['::before', '::after', '::marker'].map(part => getComputedStyle(each, part).content).filter(what => what && !['none', 'normal'].includes(what));
    const said = [each.value, each.placeholder, each.getAttribute('alt'), each.tagName === 'SELECT' ? [...each.selectedOptions].map(one => `${one.label}\n${one.text}`).join(' ') : '', ...drawn, ...(drawn.length ? [...each.attributes].map(one => one.value) : [])].filter(what => typeof what === 'string' && what.trim());
    if (said.length) extras.push([at, said.join('\n')]);
  });
  return {texts: [texts, mixed], extras};
}"""
COVER = """([ats, name]) => {
  const hid = window.__hid ??= new Map();
  const real = (kind, what, each) => Object.getOwnPropertyDescriptor(kind.prototype, what).get.call(each);
  const hide = each => {
    const kind = [HTMLElement, SVGElement, MathMLElement].find(one => each instanceof one);
    if (kind && !hid.has(each)) {
      const style = real(kind, 'style', each);
      const held = {style, styled: each.hasAttribute('style'), whole: style.cssText, old: ['visibility', 'transition'].map(what => [what, style.getPropertyValue(what), style.getPropertyPriority(what)])};
      hid.set(each, held);
      style.setProperty('transition', 'none', 'important');
      style.setProperty('visibility', 'hidden', 'important');
      held.set = style.cssText;
    }
    for (const below of [...(each.shadowRoot?.children ?? []), ...real(Element, 'children', each)]) hide(below);
  };
  for (const at of ats) { window.__shown[at].setAttribute(name, ''); hide(window.__shown[at]); }
}"""
BARE = """([ats, name]) => ats.filter(at => {
  const each = window.__shown[at], seen = part => getComputedStyle(each, part).visibility !== 'hidden';
  return !each.hasAttribute(name) || seen() || ['::before', '::after'].some(part => !['none', 'normal'].includes(getComputedStyle(each, part).content) && seen(part));
}).length"""
UNCOVER = """(all, name) => {
  all.forEach(each => each.removeAttribute(name));
  for (const [each, {style, styled, whole, set, old}] of window.__hid ?? []) {
    if (style.cssText === set) style.cssText = whole;
    else for (const [what, value, weight] of old) value ? style.setProperty(what, value, weight) : style.removeProperty(what);
    if (!styled && !style.length) each.removeAttribute('style');
  }
  delete window.__hid;
}"""
LOOKS = 3
MISSING = object()


class Refused(Exception):
    """It is not done. The name of why is one of hub/parts/browser/words.py."""


def host_of(address):
    """The host an entry belongs to: example.com for https://www.example.com/login. Empty when there is none."""
    text = str(address or "").strip().lower()
    try:
        found = urlsplit(text if "://" in text else f"https://{text}")
        host = (found.hostname or "").strip(".")
        host = "" if re.search("[\u00df\u03c2\u200c\u200d]", host) else host.encode("idna").decode()
    except (ValueError, UnicodeError):
        return ""
    return host.removeprefix("www.") if found.scheme in ("http", "https") and "." in host and re.fullmatch(r"[a-z0-9_.-]+", host) else ""


def belongs(host, saved):
    """Whether a host is this one or stands under it."""
    host = str(host or "").lower().strip(".").removeprefix("www.")
    return bool(saved) and (host == saved or host.endswith(f".{saved}"))


def is_till(host):
    """Whether a host is a payment service, which shops send their customers to."""
    return any(belongs(host, till) for till in TILLS)


def same(host, saved):
    """Whether a page of this host may have what was saved for `saved`: only that very host, with or without its www. Under a
    host may stand the page of a stranger, as at wordpress.com."""
    return bool(saved) and str(host or "").lower().strip(".").removeprefix("www.") == saved


def written(token):
    """What a piece of text stands for that an address, a page or JSON wrote in another way."""
    if token[0] == "%":
        return APART.sub("", unquote(token))
    if token[0] == "&":
        return APART.sub("", html.unescape(token))
    if token[0] == "\\":
        return APART.sub("", chr(int(token[2:], 16)) if token[1] in "uU" else token[1])
    return ""


def twice(token):
    """The same for what was written that way more than once."""
    if token[0] == "\\":
        return written("\\" + (token.lstrip("\\") or "\\"))
    return written(re.sub(r"^&(?:amp;)+(?=.)", "&", re.sub(r"%(?:25)+(?=[0-9a-fA-F]{2})", "%", token)))


WAYS = ((WRITTEN, written), (TWICE, twice))


def bare(text, way=WAYS[0]):
    """A text without what may differ between two ways to write the same value: capitals, spaces, dashes and escapes."""
    how, said = way
    return how.sub(lambda token: said(token[0]), text).lower()


@functools.lru_cache(maxsize=4096)
def loose(needle):
    """A long number, whatever stands between its digits. None for anything else."""
    return re.compile(r"[^\w]{0,5}".join(needle)) if needle.isdecimal() and len(needle) >= 6 else None


def stands(text, needles):
    """Those of the bare values that stand in a text."""
    plain = {bare(text, way) for way in WAYS}
    return [needle for needle in needles if any(needle in each for each in plain) or loose(needle) and loose(needle).search(text)]


def places(text, needles):
    """Where in a text any of these bare values stands, as (start, end)."""
    out = [found.span() for needle in needles if loose(needle) for found in loose(needle).finditer(text)]
    for way in WAYS:
        at, last = [], 0
        for token in way[0].finditer(text):
            at += [(place, place + 1) for place in range(last, token.start()) for _ in text[place].lower()]
            at += [token.span()] * len(way[1](token[0]).lower())
            last = token.end()
        at += [(place, place + 1) for place in range(last, len(text)) for _ in text[place].lower()]
        plain = bare(text, way)
        for needle in needles:
            start = plain.find(needle)
            while start >= 0:
                out.append((at[start][0], at[start + len(needle) - 1][1]))
                start = plain.find(needle, start + len(needle))
    return out


def hide(text, needles):
    """A text without these values."""
    out, last = [], 0
    for start, end in sorted(places(text, needles)):
        if start >= last:
            out += [text[last:start], HIDDEN, "\n" * text[start:end].count("\n")]
        last = max(last, end)
    return "".join(out) + text[last:]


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


def lines_of(rows):
    try:
        yield from rows
    except csv.Error:
        raise Refused("csv") from None


def from_csv(text):
    """The logins of a password manager's CSV, as (site, name, password, seed)."""
    csv.field_size_limit(1_000_000)
    names = {"site": ("url", "login_uri", "website", "web site", "uri", "urls", "location"), "name": ("username", "login_username", "user", "login", "email"),
             "password": ("password", "login_password"), "seed": ("otpauth", "totp", "login_totp", "otp", "one-time password", "2fa")}
    rows = csv.DictReader(io.StringIO(text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")))
    heads = {str(head or "").strip().lower(): head for head in rows.fieldnames or []}
    held = {key: next((heads[each] for each in options if each in heads), None) for key, options in names.items()}
    if not held["site"] or not held["password"]:
        raise Refused("csv")
    out = []
    for row in lines_of(rows):
        one = {key: str(row.get(head) or "").strip() if head else "" for key, head in held.items()}
        out.append((one["site"].split(",")[0].split("\n")[0], one["name"], str(row.get(held["password"]) or ""), one["seed"]))
    return out


def text_of(path):
    return path.read_text(encoding="utf-8", errors="surrogateescape")


def plain(path):
    """What a file holds as it stands, None when that is not JSON, or MISSING."""
    try:
        return json.loads(text_of(path))
    except FileNotFoundError:
        return MISSING
    except ValueError:
        return None


class Vault:
    def __init__(self, home):
        self.path = Path(home) / "vault.json"
        self.shown, self.taken = {}, False
        self.turn = threading.RLock()

    def held(self):
        """What he saved. Raises Refused: vault_key when the key is missing or is another one, vault when the file cannot be read. A plain file is
        sealed on the way. When that fails, on a full disk for one, he still has what is in it, and the next request tries again."""
        with self.turn:
            try:
                found = plain(self.path)
                if sealed.is_sealed(found):
                    found = sealed.unseal(found)
                elif found is not MISSING:
                    sealed.key()
                    self.taken = False
                if not self.taken:
                    with contextlib.suppress(OSError, *([sealed.NoKey] if found is MISSING else [])):
                        self.seal_all()
            except sealed.NoKey:
                raise Refused("vault_key") from None
            except (OSError, sealed.Damaged):
                raise Refused("vault") from None
        if found is MISSING:
            found = {}
        if not isinstance(found, dict) or "unread" in found:
            raise Refused("vault")
        return {"logins": list(found.get("logins") or []), "cards": list(found.get("cards") or [])}

    def write(self, held):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            write(self.path, sealed.seal(held))
        except sealed.NoKey:
            raise Refused("vault_key") from None

    def seal_all(self):
        """Seals what an older version wrote down as it was: the file itself, also when it is damaged, and those put aside. One that fails does not
        keep the others from it, and all are tried again until none is left (`taken`). Raises sealed.NoKey, or the OSError of one that failed."""
        with self.turn:
            sealed.key()
            failed = None
            for path in sorted(self.path.parent.glob("vault*.json"), key=lambda path: path != self.path):
                try:
                    found = plain(path)
                    if not sealed.is_sealed(found):
                        write(path, sealed.seal(found if path == self.path and isinstance(found, dict) else {"unread": text_of(path)}))
                except OSError as error:
                    failed = failed or error
            self.path.with_name(f"{self.path.name}.new").unlink(missing_ok=True)
            if failed:
                raise failed
            self.taken = True

    def told(self):
        """What may leave the box about them."""
        try:
            held = self.held()
        except Refused as why:
            return {"logins": [], "cards": [], "broken": True, "lost": str(why) == "vault_key"}
        return {
            "logins": [{"id": each["id"], "site": each["site"], "name": hint(each["name"]), "code": bool(each.get("seed")), "refused": bool(each.get("refused"))} for each in sorted(held["logins"], key=lambda each: each["site"])],
            "cards": [{"id": each["id"], "name": f"•••• {each['number'][-4:]}", "until": f"{each['month']:02d}/{each['year'] % 100:02d}"} for each in held["cards"]],
        }

    def keep_login(self, site, name, password, seed=""):
        self._logins([(site, name, password, seed)], strict=True)

    def take_csv(self, text):
        """Takes the logins of a file in. (how many were kept, how many could not be)"""
        found = from_csv(text)
        return self._logins(found), len(found)

    @contextlib.contextmanager
    def changing(self):
        """What is held, to be changed. Written when the work on it ends well, and by one at a time."""
        with self.turn:
            held = self.held()
            yield held
            self.write(held)

    def _logins(self, found, strict=False):
        kept = 0
        with self.changing() as held:
            for site, name, password, seed in found:
                host, name, ready = host_of(site), str(name or "").strip(), seed_of(seed)
                short = len(bare(password)) < (LEAST_DIGITS if bare(password).isdecimal() else LEAST)
                if not host or short or len(password) > 500 or len(name) > 300 or seed and not ready and strict:
                    if strict:
                        raise Refused("login_site" if not host else "login_seed" if seed and not ready else "login_short" if password and short else "login_empty")
                    continue
                held["logins"] = [each for each in held["logins"] if (each["site"], each["name"]) != (host, name)]
                held["logins"].append({"id": secrets.token_hex(6), "site": host, "name": name, "password": password, "seed": ready, "at": time.time()})
                kept += 1
            if len(held["logins"]) > LOGINS:
                raise Refused("vault_full")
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
        with self.changing() as held:
            held["cards"] = [each for each in held["cards"] if each["number"] != number][-CARDS + 1:]
            held["cards"].append({"id": secrets.token_hex(6), "number": number, "month": month, "year": year, "holder": str(holder or "").strip()[:100]})

    def start_over(self):
        """Puts a file that cannot be read aside, so that he can save his logins again. Without a key nothing could be saved, so it stays, and so
        does one that could not be sealed."""
        with self.turn:
            try:
                sealed.key()
            except sealed.NoKey:
                raise Refused("vault_key") from None
            try:
                self.held()
            except Refused:
                try:
                    if not sealed.is_sealed(plain(self.path)):
                        raise Refused("vault")
                    beside = (self.path.with_name(f"vault-unread{at or ''}.json") for at in itertools.count())
                    self.path.replace(next(each for each in beside if not each.exists()))
                except OSError:
                    raise Refused("vault") from None

    def drop(self, entry):
        with self.changing() as held:
            for key, rows in held.items():
                held[key] = [each for each in rows if each["id"] != entry]

    def refused(self, login):
        """Remembers that the site did not take a login. It is not used again until he saves it anew."""
        with self.changing() as held:
            for each in held["logins"]:
                if each["id"] == login["id"]:
                    each["refused"] = True

    def login(self, host):
        """The login for a page of this very host. Raises Refused when there is none, more than one, or one the site did not take before."""
        found = [each for each in self.held()["logins"] if same(host, each["site"])]
        if not found:
            raise Refused("no_login")
        if len(found) > 1:
            raise Refused("two_logins")
        times, last = found[0].get("tries") or (0, 0.0)
        if found[0].get("refused") or times >= TRIES and abs(time.time() - last) < TRIED_S:
            raise Refused("not_taken")
        return found[0]

    def sent(self, login, worked):
        """Counts how often a login went in with nobody knowing whether it worked, since a site may lock him out after a few."""
        with self.changing() as held:
            for each in held["logins"]:
                if each["id"] == login["id"]:
                    each["tries"] = [0 if worked else (each.get("tries") or [0])[0] + 1, time.time()]

    def card(self):
        cards = self.held()["cards"]
        return cards[-1] if cards else None

    def code(self, login):
        code = code_of(login["seed"])
        self.shown[code] = time.monotonic()
        return code

    def values(self):
        """Every value that may not leave, bare and as it stands, the longest first. Raises Refused when they cannot be read, since then nobody
        knows what a page may show."""
        now = time.monotonic()
        self.shown = {code: at for code, at in self.shown.items() if now - at < SEEN_S}
        held = self.held()
        plain = {value for each in held["logins"] for value in (each["password"], each.get("seed", "").rstrip("="))} | {each["number"] for each in held["cards"]} | set(self.shown)
        return sorted({form for value in plain for form in (bare(value), APART.sub("", value).lower()) if len(form) >= LEAST}, key=len, reverse=True)

    def on_it(self, text):
        """The values that stand in a text."""
        return stands(text, self.values())

    def clean(self, lines):
        """Lines of a page without any value of the vault, also one that runs over more than one line. There are as many lines as before."""
        text = "\n".join(each.replace("\n", " ") for each in lines)
        here = self.on_it(text)
        return hide(text, here).split("\n") if here else list(lines)

    def veil(self, found):
        """An answer for the hub with every value of the vault taken out of it."""
        forms = self.values()

        def one(each):
            if isinstance(each, str):
                here = stands(each, forms)
                return hide(each, here) if here else each
            if isinstance(each, dict):
                return {key: one(value) for key, value in each.items()}
            return [one(value) for value in each] if isinstance(each, (list, tuple)) else each

        return one(found) if forms else found

    async def places_on(self, frame):
        """The elements of a frame that show a value, by their place in what the page was asked last. The text is searched both without what the
        style draws before and after an element and with it. The elements are listed in the same run that searches them, since one the page makes
        in between would have no place."""
        found = await frame.evaluate(SHOWN)
        covered = {at for at, said in found["extras"] if self.on_it(said)}
        for texts in found["texts"]:
            text, spans = "", []
            for at, said in texts:
                spans.append((len(text), len(text) + len(said), at))
                text += f"{said}\n"
            for start, end in places(text, self.on_it(text)):
                covered |= {at for begin, stop, at in spans if begin < end and stop > start}
        return sorted(covered)

    async def picture(self, page, take):
        """A picture with every place covered that shows a value. `take` makes it, given what to cover and the style that hides the same places.
        They are hidden because text may stick out of the box of its element, and on the elements themselves too, since a site may forbid
        styles from elsewhere. The elements are marked, so that they stay covered when the page moves them, and are looked for again
        afterwards. Raises Refused for a page that keeps making new ones or has one where no script can look, and Error for a frame that
        cannot be asked, since then there is no picture."""
        if not self.values():
            return await take([], "")
        name = f"data-{secrets.token_hex(8)}"
        hidden = ", ".join(f"[{name}]{below}{part}" for below in ("", " *") for part in ("", "::before", "::after", "::marker")) + " { visibility: hidden !important; transition: none !important }"
        for _ in range(LOOKS):
            if await self.behind(page):
                break
            frames = [frame for frame in page.frames if not frame.is_detached()]
            try:
                for frame in frames:
                    await frame.evaluate(COVER, [await self.places_on(frame), name])
                taken = await take([frame.locator(f"[{name}]") for frame in frames], hidden)
                now = [frame for frame in page.frames if not frame.is_detached()]
                if set(now) <= set(frames) and not any([await frame.evaluate(BARE, [await self.places_on(frame), name]) for frame in now]) and not await self.behind(page):
                    return taken
            finally:
                for frame in frames:
                    with contextlib.suppress(Error):
                        await frame.locator(f"[{name}]").evaluate_all(UNCOVER, name)
        raise Refused("no_picture")

    async def behind(self, page):
        """Whether a part of the page that no script can look into, a closed shadow root, shows a value."""
        for frame in page.frames:
            try:
                tool = await page.context.new_cdp_session(page if frame is page.main_frame else frame)
            except Error:
                continue
            try:
                found = await tool.send("DOMSnapshot.captureSnapshot", {"computedStyles": []})
            finally:
                with contextlib.suppress(Error):
                    await tool.detach()
            names = found["strings"]
            for held in found["documents"]:
                nodes, closed = held["nodes"], set()
                roots = {at for at, kind in zip(nodes["shadowRootType"]["index"], nodes["shadowRootType"]["value"]) if names[kind] == "closed"}
                for at, above in enumerate(nodes["parentIndex"]):
                    if at in roots or above in closed:
                        closed.add(at)
                said = [names[value] for at, value in zip(held["layout"]["nodeIndex"], held["layout"]["text"]) if at in closed and value >= 0]
                said += [names[value] for at, value in zip(nodes["inputValue"]["index"], nodes["inputValue"]["value"]) if at in closed and value >= 0]
                if said and self.on_it("\n".join(said)):
                    return True
        return False


def hint(name):
    return f"{name[:2]}…" if name else ""


def secure(address):
    return address.startswith("https://")


class Typist:
    """Types from the vault into a page. `plain` lets sites without https count, for the tests, which have none."""

    def __init__(self, vault, tab, settle, plain=False):
        self.vault, self.tab, self.settle, self.plain, self.watch_frames = vault, tab, settle, plain, None

    def on(self, address, saved):
        return address.startswith(("https://", "http://") if self.plain else "https://") and same(urlsplit(address).hostname, saved)

    async def fields(self, fits):
        """The fields of every frame that `fits` lets through, as (frame, field)."""
        out = []
        for frame in self.tab.page.frames[:30]:
            if fits(frame.url):
                with contextlib.suppress(Error):
                    out += [(frame, field) for field in await frame.evaluate(FIELDS)]
        return out

    async def put(self, frame, field, value, fits):
        """Types one value. The field is held on to first, and dies when its page moves on. Then the driver, not the page, says where the
        frame and the page around it are."""
        handle = (await frame.evaluate_handle("at => window.__fields[at]", field["at"])).as_element()
        if handle is None or await handle.owner_frame() is not frame or not fits(frame.url) or not fits(self.tab.page.url):
            raise Refused("moved")
        await self.goes(handle, fits)
        if field["tag"] == "SELECT":
            choice = next((each[0] for each in field["options"] if any(re.sub(r"\D", "", part).lstrip("0") in (str(value), str(value)[-2:]) for part in each if re.search(r"\d", part))), None)
            if choice is None:
                raise Refused("no_choice")
            await handle.select_option(value=choice, timeout=5000)
        else:
            await handle.fill(str(value), timeout=5000)
        return handle

    async def goes(self, handle, fits):
        """Refuses a form that would be sent somewhere else."""
        where = await handle.evaluate(GOES)
        if where and not fits(where):
            raise Refused("sends_away")

    @contextlib.asynccontextmanager
    async def only(self, fits):
        """While it is on, no page is opened with a saved value on its way there but one that `fits` lets through, whatever the form or its
        button say and wherever the site sends it on. The driver shows only the first address of a request, so a page is also watched by
        the browser's own means, which name every address after a redirect. Raises Refused at the end when one was stopped."""
        context, stopped, watched, before = self.tab.page.context, [], {}, []
        here = contextvars.copy_context()

        def on_it(text):
            """The browser calls from outside of this request, which has the key."""
            return here.copy().run(self.vault.on_it, text)

        def takes_it(address, headers, body):
            return not fits(address) and on_it("\n".join((address, *headers.values(), body)))

        async def watch(page):
            if page in watched:
                return
            tool = await context.new_cdp_session(page)
            watched[page] = tool
            busy = set()

            async def passes(paused):
                request = paused["request"]
                unread = request.get("hasPostData") and not request.get("postData") and not fits(request["url"])
                carries = unread or takes_it(request["url"], request["headers"], request.get("postData") or "")
                if carries:
                    stopped.append(request["url"])
                with contextlib.suppress(Error):
                    await tool.send(*(("Fetch.failRequest", {"requestId": paused["requestId"], "errorReason": "BlockedByClient"}) if carries else ("Fetch.continueRequest", {"requestId": paused["requestId"]})))

            def came(paused):
                task = asyncio.ensure_future(passes(paused))
                busy.add(task)
                task.add_done_callback(busy.discard)

            tool.on("Fetch.requestPaused", came)
            await tool.send("Fetch.enable", {"patterns": [{"urlPattern": "*", "resourceType": "Document", "requestStage": "Request"}]})

        async def frames():
            """Watches the frames that run in a process of their own, which the watch on the page does not see. Anew each time, since a frame may
            have moved to another process, and the old watch stays on until the end, so that there is no moment without one."""
            for frame in self.tab.page.frames[1:]:
                if frame in watched:
                    before.append(watched.pop(frame))
                with contextlib.suppress(Error):
                    await watch(frame)

        async def look(route):
            request = route.request
            if request.is_navigation_request():
                carries = on_it(f"{request.url}\n{(request.post_data_buffer or b'').decode(errors='replace')}")
                try:
                    await watch(request.frame.page)
                    away = takes_it(request.url, request.headers, (request.post_data_buffer or b"").decode(errors="replace"))
                except Error:
                    away = bool(carries)
                if away:
                    stopped.append(request.url)
                    return await route.abort("blockedbyclient")
            await route.fallback()

        await context.route("**/*", look)
        try:
            await watch(self.tab.page)
            await frames()
            self.watch_frames = frames
            yield
        finally:
            self.watch_frames = None
            for tool in [*before, *watched.values()]:
                with contextlib.suppress(Error):
                    await tool.detach()
            with contextlib.suppress(Error):
                await context.unroute("**/*", look)
        if stopped:
            raise Refused("sends_away")

    async def send(self, handle, fits):
        await self.goes(handle, fits)
        if self.watch_frames:
            await self.watch_frames()
        button = (await handle.evaluate_handle(SEND)).as_element()
        if button and await button.evaluate("(button, field) => button !== field", handle):
            await button.click(timeout=8000)
        else:
            await handle.press("Enter", timeout=8000)
        await asyncio.sleep(AFTER_S)
        await self.settle(self.tab)

    async def sign_in(self, site):
        """Signs in on the page that is open, over as many pages as the site makes of it. `site` is what he said yes to, so it is the very host
        of the page. A password goes in once only: a site that asks for it again did not take it, and trying more often would lock him out."""
        host = urlsplit(self.tab.page.url).hostname
        if not same(host, str(site or "").strip().lower().removeprefix("www.")):
            raise Refused("other_site")
        login, done = self.vault.login(host), set()
        why = "unsure"
        try:
            async with self.only(lambda address: self.on(address, login["site"])):
                why = await self.signing(login, done)
        except Refused as refused:
            why = str(refused)
        finally:
            if "password" in done:
                self.vault.sent(login, not why)
        if why == "not_taken" and "code" not in done:
            self.vault.refused(login)
        return {"signed": not why, "typed": bool(done), "why": why, "name": hint(login["name"]), "site": login["site"]}

    async def signing(self, login, done):
        """Types what the pages ask for, and keeps in `done` what went in. Why he is not signed in, or nothing when he is."""
        def fits(address):
            return self.on(address, login["site"])

        for _ in range(STEPS):
            page = self.tab.page
            if not fits(page.url):
                return await self.outcome() if "password" in done else "moved"
            if await live.wall(page) == "captcha":
                return "captcha"
            here = self.asked(await self.fields(fits))
            if here["password"] and "password" in done:
                return "not_taken" if await self.again(here["password"][0]) else await self.outcome(asked=True)
            if here["code"] and ("code" in done or not login.get("seed")):
                return "not_taken" if "code" in done else "code"
            wanted = {"name": login["name"], "password": login["password"], "code": login.get("seed")}
            ready = [kind for kind in ("name", "password", "code") if here[kind] and wanted[kind] and kind not in done]
            if not ready or not (here["password"] or here["code"]) and "password" in done:
                break
            last = None
            for kind in ready:
                last = await self.put(*here[kind], self.vault.code(login) if kind == "code" else wanted[kind], fits)
                done.add(kind)
            for frame in {here[kind][0] for kind in ready}:
                with contextlib.suppress(Error):
                    await frame.evaluate("window.__sent = true")
            await self.send(last, fits)
            await self.taken(ready, fits)
        return await self.outcome() if "password" in done else "no_form"

    @staticmethod
    def asked(found):
        """The fields a sign in wants filled: the one password of a form with the name beside it, or a name alone on a form that is there
        to sign in. A form with two passwords is there to choose one."""
        password = next((each for each in found if each[1]["kind"] == "password" and not each[1]["twice"]), None)
        names = [each for each in found if each[1]["kind"] == "name"]
        if password:
            name = next((each for each in names if each[0] is password[0] and each[1]["form"] == password[1]["form"]), None)
        else:
            name = next((each for each in names if SIGNS.search(each[1]["about"]) and not LISTS.search(each[1]["about"])), None)
        return {"name": name, "password": password, "code": next((each for each in found if each[1]["kind"] == "code"), None)}

    async def taken(self, sent, fits):
        """Waits while the page still asks for what was just sent, since some take their time."""
        until = time.monotonic() + TAKES_S
        while time.monotonic() < until:
            here = self.asked(await self.fields(fits))
            if not any(here[kind] for kind in sent if kind != "name" or len(sent) == 1):
                return
            with contextlib.suppress(Error):
                if WRONG.search((await self.tab.page.inner_text("body", timeout=2000))[:5000]):
                    return
            await asyncio.sleep(0.5)

    async def again(self, frame):
        """Whether a frame that asks for the password is a new page, so the site answered with the same question."""
        with contextlib.suppress(Error):
            return not await frame.evaluate("window.__sent === true")
        return False

    async def outcome(self, asked=False):
        """What the page after the last one says: nothing when it is clear that he is in, else why it is not. A page that still
        `asked` for the password did not take it, whatever its menu says, and one that says both that he is in and that something was wrong
        is not clear."""
        if asked:
            return "not_taken"
        with contextlib.suppress(Error):
            text = (await self.tab.page.inner_text("body", timeout=3000))[:20000]
            if WRONG.search(text):
                return "unsure" if OUT.search(text) else "not_taken"
            if AGAIN.search(text) and not OUT.search(text):
                return "unsure"
            if OUT.search(text) or INSIDE.search(text):
                return ""
        return "unsure"

    def takes_card(self, shop):
        """The pages a card may be typed on for this shop: its own, and those of a payment service."""
        def fits(address):
            host = urlsplit(address).hostname
            return address.startswith(("https://", "http://") if self.plain else "https://") and (same(host, shop) or is_till(host))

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

"""What the last page before paying says, made into numbers: the total, its currency, the things in the cart and what else he has to know.

Nothing here guesses. A page with two totals, a total in a currency that cannot be told or a pay button with another amount is refused,
and he buys there himself.
"""

import hashlib
import json
import re
from urllib.parse import urlsplit

ITEMS = 30
CUT = 120
SIGNS = {"kr": "", "kr.": "", ",-": "", "dkk": "DKK", "sek": "SEK", "nok": "NOK", "eur": "EUR", "€": "EUR", "usd": "USD", "us$": "USD", "$": "$", "gbp": "GBP", "£": "GBP", "chf": "CHF", "pln": "PLN", "zł": "PLN"}
BEFORE = r"dkk|sek|nok|eur|usd|gbp|chf|pln|us\$|kr\.?|€|\$|£"
AFTER = r"dkk|sek|nok|eur|usd|gbp|chf|pln|kr\b\.?|€|\$|£|zł|,-"
NUMBER = r"\d{1,3}(?:[.,' \u00a0\u202f]\d{3})+(?:[.,]\d{2})?(?!\d)|\d+(?:[.,]\d{2})?(?!\d)"
MONEY = re.compile(rf"(?P<less>[-−–]\s?)?(?:(?<![a-z])(?P<before>{BEFORE})\s?)?(?P<less2>[-−–]\s?)?(?<![\d.,])(?P<number>{NUMBER})(?:\s?(?P<after>{AFTER}))?", re.I)
WITH_TAX = re.compile(r"\(?\b(incl|inkl|including|includes|inclusive|inklusive)\b\.?( of)?\s*(\d+\s?%\s*)?(all |dansk )?(vat|moms|tax(es)?|gst)\b\)?", re.I)
TOTAL = re.compile(r"\b(grand|order|cart)?[ -]?total(en|t|beløb|pris)?\b|\bi alt\b|\b(til|at) betal(e|ing)\b|\b(amount|total) (due|to pay)\b|\bto pay\b|\bsamlet( pris| beløb| total)?\b|\bdue (today|now)\b", re.I)
PART = re.compile(r"\bsub[ -]?total|\bdelsum\b|\b(items?|varer|products?|merchandise|goods) (i alt|total)|\btotal (for|of) (items|products|varer)|\b(before|excl|ekskl|excluding|without|uden|før)\b", re.I)
TAX = re.compile(r"\b(vat|moms|tax(es)?|gst)\b", re.I)
LESS = re.compile(r"\b(discount|savings?|saved?|you save|rabat|spar(er|et)?|besparelse|coupon|voucher|gift ?card|gavekort|kupon|points?|bonus)\b", re.I)
SENDS = re.compile(r"\b(shipping|delivery|postage|freight|handling|fragt|levering|forsendelse|porto|ekspedition|gebyr|fee|service)\b", re.I)
LATER = re.compile(r"\b(per|pr\.?|a|each|every|om) (month|year|week|måned|md|år|uge)\b|/ ?(mo|month|md|måned|year|yr|år|week|uge)\b|\b(monthly|yearly|annually|weekly|månedlig\w*|årlig\w*)\b", re.I)
BINDS = re.compile(r"\b(subscri\w+|abonnement\w*|abonnér|auto-?renew\w*|renews?|fornyes|recurring|free trial|gratis prøve\w*|binding\w*)\b", re.I)
OTHER = re.compile(r"\b(also like|recommend\w*|anbefal\w*|others bought|andre købte|free (shipping|delivery) (over|from)|fri fragt (over|ved|fra)|spend|before|før|was|normalpris|vejl)\b", re.I)
COMES = re.compile(r"\b(arriv\w+|deliver(y|ed|s)?|get it|ships?|levering|leveres|afsendes|sendes|forventet)\b", re.I)
WHEN = re.compile(r"\b(\d{1,2}\.? ?(-|to|til) ?\d{1,2}\.?|\d+|today|tomorrow|i dag|i morgen|mon|tue|wed|thu|fri|sat|sun|man|tir|ons|tor|fre|lør|søn)\w*\b", re.I)
MANY = re.compile(r"(?<![\w.,])(\d{1,3}) ?(?:x|×|stk\b\.?|pcs\b)(?!\w)|(?<!\w)(?:x|×) ?(\d{1,3})(?![\w.,])|\b(?:qty|quantity|antal)\b\W{0,3}(\d{1,3})\b", re.I)
THANKS = re.compile(r"\bthank(s| you)( very much| so much)?,?( \w+,?)? for (your|the|placing (your|an)) (order|purchase|payment)\b|\btak for (din|dit|jeres) (ordre|køb|bestilling|handel|betaling)|\b(your )?order (has been|is|was)? ?(confirmed|placed|received|complete)\b|"
                    r"\b(din|vi har modtaget din) (ordre|bestilling)( er)? (bekræftet|modtaget|gennemført|afgivet)\b|\bordrebekræftelse\b|\border confirmation\b|\bpayment (successful|received|complete|accepted)\b|\bbetaling(en)?( er)? (gennemført|modtaget|godkendt)\b|"
                    r"\b(købet er gennemført|purchase complete)\b", re.I)
PROMISE = re.compile(r"\b(will|when|once|after|if|når|vil|efter|hvis|modtager du|får du|not|ikke|could|kunne|before|failed|fejl\w*|cancel\w*|annuller\w*)\b", re.I)
NAMED = re.compile(r"\b(?:order|ordre|bestilling|booking|reference)s?[- ]?(?:number|no\.?|nr\.?|nummer|id|ref)?\s*(?:is|er)?\s*[:#]?\s*#?([A-Z]{0,6}-?\d[A-Z0-9-]{2,24})\b", re.I)


class Unclear(Exception):
    """The page cannot be bought from by code. The name of why is one of hub/parts/browser/words.py."""


def tidy(text, limit=300):
    return " ".join(str(text or "").split())[:limit]


def minor(number):
    """An amount as whole hundredths: 1.299,00 and 1,299.00 and 1299 are all 129900."""
    number = re.sub(r"[' \u00a0\u202f]", "", number)
    whole, part = (number[:-3], number[-2:]) if re.search(r"[.,]\d{2}$", number) else (number, "00")
    return int(re.sub(r"[.,]", "", whole)) * 100 + int(part)


def amounts(text):
    """Every amount of money in a line, as (words before it, hundredths, sign of the currency or None for a bare number)."""
    out, last = [], 0
    for found in MONEY.finditer(text):
        sign = (found["before"] or found["after"] or "").lower()
        if re.match(r"\s?%", text[found.end():]):
            continue
        value = minor(found["number"])
        out.append((text[last:found.start()].strip(" :|·-–"), -value if found["less"] or found["less2"] else value, sign or None))
        if sign:
            last = found.end()
    return out


def kind(label):
    """What a line of a sum is about: total, part, tax, less or sends. Empty for a line about a thing."""
    label = WITH_TAX.sub(" ", label)
    for name, words in (("part", PART), ("less", LESS), ("tax", TAX), ("total", TOTAL), ("sends", SENDS)):
        if words.search(label):
            return name
    return ""


def currency(signs, page):
    """The one currency of the page. Raises Unclear when it has none that can be told, or more than one."""
    found = {SIGNS[sign] for sign in signs if sign}
    place, lang, text = page["host"], page["lang"].lower(), page["text"]
    if "" in found:
        found.discard("")
        named = {each.upper() for each in re.findall(r"\b(dkk|sek|nok)\b", text, re.I)}
        by_place = {"da": "DKK", "sv": "SEK", "nb": "NOK", "nn": "NOK", "no": "NOK"}.get(lang[:2]) or {".dk": "DKK", ".se": "SEK", ".no": "NOK"}.get(place[-3:])
        found |= named or {by_place}
    if "$" in found:
        found.discard("$")
        found.add(None if re.search(r"\b(CAD|AUD|NZD|SGD|HKD|MXN)\b|\b(CA|AU?|NZ|C|S|HK|MX) ?\$", text) else "USD")
    if not found:
        found = {each.upper() for each in re.findall(r"\b(dkk|sek|nok|eur|usd|gbp|chf|pln)\b", text, re.I)}
    if len(found) != 1 or None in found:
        raise Unclear("no_currency")
    return found.pop()


def the_total(rows, button):
    """The hundredths he pays, and the signs that say in which currency."""
    totals = []
    for row in rows:
        carried = ""
        for label, value, sign in amounts(row):
            here = label if re.search(r"[^\W\d_]{2}", label) else carried
            carried = here
            if kind(here) == "total" and not LATER.search(row):
                totals.append((value, sign))
    signed = [each for each in totals if each[1]] or [each for each in totals if each[0]]
    pressed = [(value, sign) for _, value, sign in amounts(button) if sign]
    found = {value for value, _ in signed}
    if len(pressed) == 1 and (not found or pressed[0][0] in found):
        found = {pressed[0][0]}
    elif pressed:
        raise Unclear("two_totals")
    if not found:
        raise Unclear("no_total")
    if len(found) > 1:
        raise Unclear("two_totals")
    total = found.pop()
    if total <= 0:
        raise Unclear("no_total")
    return total, [sign for value, sign in signed + pressed if value == total]


def things(rows):
    """The things in the cart, as (name, how many, hundredths)."""
    out = []
    for row in rows:
        found = [each for each in amounts(row) if each[2]]
        if not found or kind(row) or OTHER.search(row) or LATER.search(row) and not found[0][0]:
            continue
        name = next((label for label, _, _ in found if re.search(r"[^\W\d_]{2}", label)), "")
        many = MANY.search(row)
        name = tidy(re.sub(r"\b(remove|fjern|edit|rediger|qty|quantity|antal|update|opdater)\b", " ", MANY.sub(" ", name), flags=re.I), CUT).strip(" ,:;|·-–")
        if re.search(r"[^\W\d_]{2}", name):
            each = (name, int(next(filter(None, many.groups()))) if many else 1, found[-1][1])
            if each not in out:
                out.append(each)
    return out[:ITEMS]


def first(lines, *words):
    return next((tidy(line, CUT) for line in lines if len(line) <= 200 and all(each.search(line) for each in words)), "")


def made(page):
    """All of what the page says about the purchase. `page` is what the reader in shop.py found. Raises Unclear."""
    button = tidy(page["button"], 100)
    rows = [tidy(row) for row in page["rows"]]
    total, signs = the_total(rows, button)
    if not any(signs):
        signs = [sign for row in rows for _, _, sign in amounts(row)]
    lines = [tidy(line) for line in page["text"].splitlines() if line.strip()]
    parts = [value for row in rows if kind(row) == "part" for _, value, sign in amounts(row)[-1:]]
    out = {
        "total": total, "currency": currency(signs, page), "items": things(rows), "subtotal": parts[0] if len(set(parts)) == 1 and 0 < parts[0] <= total else total,
        "delivery": first(lines, COMES, WHEN), "note": first(lines, BINDS) or first(lines, LATER, MONEY), "button": button,
    }
    return {**out, "digest": digest(page["host"], out)}


def digest(host, found):
    held = [host, *(found[key] for key in ("total", "currency", "items", "note", "button"))]
    return hashlib.sha256(json.dumps(held).encode()).hexdigest()


def spoken(page):
    """The lines of a page, to know later which of them are new."""
    return {tidy(each) for line in [page["title"], *page["heads"], *page["text"].splitlines()] for each in [line, *re.split(r"(?<=[.!?])\s+", str(line))]}


def bought(page, before=()):
    """The number an order got when the page says it went through, empty when it names none, and None when it does not say so. What
    stood there `before` the button was pressed, such as the name of the last step, does not count."""
    heads = [tidy(each) for each in [page["title"], *page["heads"]]]
    lines = [tidy(each) for line in page["text"].splitlines() for each in re.split(r"(?<=[.!?])\s+", line)]
    if not any(THANKS.search(line) and not PROMISE.search(line) for line in heads + lines if len(line) <= 160 and line not in before):
        return None
    for line in heads + lines:
        found = NAMED.search(line)
        if found:
            return found[1]
    return ""


def host(address):
    return (urlsplit(address).hostname or "").removeprefix("www.")

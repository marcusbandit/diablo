"""What the last page before paying says, made into numbers: the total, its currency, the things in the cart and what else he has to know.

Nothing here guesses. A page with two totals, a total in a currency that cannot be told, a number that can be read in two ways or a pay
button with another amount is refused, and he buys there himself.
"""

import hashlib
import json
import re
from urllib.parse import urlsplit

ITEMS = 30
CUT = 120
NAME = 80
NOTE = 200
SIGNS = {"kr": "", "kr.": "", ",-": "", "dkk": "DKK", "sek": "SEK", "nok": "NOK", "eur": "EUR", "€": "EUR", "usd": "USD", "us$": "USD", "$": "$", "gbp": "GBP", "£": "GBP", "chf": "CHF", "pln": "PLN", "zł": "PLN"}
CODES = r"(?-i:DKK|SEK|NOK|EUR|USD|GBP|CHF|PLN)"
BEFORE = rf"{CODES}|us\$|kr\.?|€|\$|£"
AFTER = rf"{CODES}|kr\b\.?|€|\$|£|zł|,-"
BETWEEN = r".,'\u2019 \u00a0\u202f"
NUMBER = rf"\d{{1,3}}(?:[{BETWEEN}]\d{{3}})+(?:[.,]\d{{2}})?(?!\d)|\d+(?:[.,]\d{{2}})?(?!\d)"
LESS_SIGN = r"[-\u2212\u2013]\s?"
MONEY = re.compile(rf"(?P<less>{LESS_SIGN})?(?:(?<![a-z])(?P<before>{BEFORE})\s?)?(?P<less2>{LESS_SIGN})?(?<![\d.,'\u2019\u00a6])(?P<number>{NUMBER})(?(before)|(?:\s?(?P<after>{AFTER}))?)", re.I)
RUNS_ON = re.compile(r"[.,'\u2019]?\d|\u00a6")
PERCENT = re.compile(r"(?:[.,]\d+)?\s?%")
LETTERS = re.compile(r"[^\W\d_]{2}")
COUNTED = re.compile(r"\s?\)|\s?[^\W\d_]{2}")
VAT = r"(vat|moms|mva|mwst|must|ust|btw|tva|iva|tax(es)?|gst|sales tax)"
WITH = r"(incl|inkl|inc|including|includes|inclusive|inklusive|inclusief|inkludert|inklusiv|enthält|incluido|y compris)"
OF_IT = r"(heraf|herav|hvoraf|hvorav|varav|of which|thereof|davon|darin|dont|waarvan)"
SUM = rf"(?:(?:{BEFORE})\s?)?(?:{NUMBER})(?:\s?(?:{AFTER}))?"
WITH_TAX = re.compile(rf"\(?\b{WITH}\b\.?( of)?\s*(\d+(?:[.,]\d+)?\s?%\s*)?(all |dansk |norsk |svensk |gesetzl\w*\.? )?{VAT}\b\)?|\bttc\b", re.I)
TAX_NOTE = re.compile(rf"\(\s*(?:({WITH}|{OF_IT})\b\.?\s*)?({SUM}\s*(\d+(?:[.,]\d+)?\s?%\s*)?{VAT}\b|{VAT}\b[\s:]*(\(?\d+(?:[.,]\d+)?\s?%\)?[\s:]*)?{SUM})[^()]{{0,20}}\)|\b({WITH}|{OF_IT})\b\.?( of)?\s*{SUM}\s*(\d+(?:[.,]\d+)?\s?%\s*)?{VAT}\b|"
                      rf"\b{OF_IT}\b\.?\s*(\d+(?:[.,]\d+)?\s?%\s*)?{VAT}\b[\s:]*(\(?\d+(?:[.,]\d+)?\s?%\)?[\s:]*)?{SUM}", re.I)
WITH_SENDS = re.compile(rf"\(?\b({WITH[1:-1]}|with|med|mit|and|og|och|und)\b\.?\s*(free |gratis |fri )?(shipping|delivery|postage|fragt|frakt|levering|leverans|versand(kosten)?|lieferung|porto)\b\)?", re.I)
TOTAL = re.compile(r"\b[^\W\d_]*total(en|t|beløb|belopp|pris|summa|sum|e|is|preis|betrag)?\b|\bi alt\b|\b(til|at|å|att) ?betal(e|ing|a)\b|\bbetalas\b|\b(amount|sum) (due|payable|to pay)\b|\b(to pay|you pay|payable|balance due)\b|\bsamlet( pris| beløb| total)?\b|"
                   r"\bdue (today|now)\b|\b(gesamt|end)(summe|betrag|preis)?\b|\bsum(m[ae])?\b|\bzu zahlen\b|\btotaal\b|\bte betalen\b|\b(à|a) (payer|pagar)\b|\bimporte\b|\brazem\b|\bdo zapłaty\b|\b\w*summa\b|\b\w*(beløb|beløp|belopp|betrag)\b", re.I)
WEAK = re.compile(r"\b(cart|basket|bag|goods|kurv\w*|indkøbskurv\w*|handlekurv\w*|varukorg\w*|warenkorb\w*|sum|summa|summe|beløb|beløp|belopp|betrag)\b", re.I)
STRONG = re.compile(r"\b(order|ordre|grand|pay|payable|due|betal\w*|gesamt\w*|zahl\w*|att betala)\b", re.I)
SUBS = re.compile(r"\bsub[ -]?total|\bdelsum(ma)?\b|\bzwischensumme\b|\bsubtotaal\b|\bsous[ -]total", re.I)
PART = re.compile(r"\b(before|excl|exkl|ekskl|eks|exc|ex|excluding|exclusive|without|uden|uten|utan|før|före|netto?|zzgl|hors|ht|ohne)\b", re.I)
GOODS = re.compile(r"\b(items?|varer|products?|merchandise|goods|artikel) (i alt|total)|\btotal (for |of )?(items?|products?|varer|goods|merchandise)\b|\b(vare|produkt|waren)(total|sum|summe|wert)\w*\b", re.I)
BESIDE = re.compile(r"\btotal (shipping|delivery|postage|freight|fragt|frakt|levering|weight|vægt|vekt|vikt|savings?|saved|discounts?|rabat|quantity|qty|antal|units|pieces|points?|fees?|gebyr|tax(es)?|vat|moms|mva)\b|\b(savings?|weight|quantity|antal|rabatt?|moms|mva) (i alt|totalt?|samlet)\b|\b(fragt|frakt|versand|moms|mva|rabatt?)s?total\w*\b|\b(moms|mva|mwst|rabat\w*|fragt|frakt|versand|steuer|mehrwertsteuer|mindest|minimum|minste|minsta|teil|gebyr|avgifts?|spar\w*)-?\w*(beløb|beløp|belopp|betrag|summa)\b", re.I)
TAX = re.compile(rf"\b{VAT}\b", re.I)
LESS = re.compile(r"\b(discount|savings?|saved?|you save|rabat(t)?|spar(er|et)?|besparelse|coupon|kupon|rabatkode)\b", re.I)
VOUCHER = re.compile(r"\b(voucher|gift ?card|gavekort|presentkort|points?|bonus|credit)\b", re.I)
SENDS = re.compile(r"\b(shipping|delivery|postage|freight|handling|fragt|frakt|levering|leverans|forsendelse|porto|ekspedition|versand(kosten)?|lieferung|\w*gebyr\w*|\w*avgift\w*|\w*gebühr\w*|\w*(levering|fragt|frakt|leverans|lieferung|versand)|fees?|service charge|verzend\w*|livraison)\b", re.I)
SENT = r"(shipping|delivery|postage|freight|fragt|frakt|levering|leverans|porto|versand(kosten)?|lieferung|moms|mva|vat|mwst|must|tax(es)?|duty|duties|told|toll|customs|import (tax|fee)s?)"
ON_TOP = re.compile(rf"\b(exc?|net of|excl\w*|exkl\w*|ekskl\w*|eks|exclud\w*|zzgl|zuzüglich|hertil kommer|der ?til kommer|tillkommer|kommer i tillæg|i tillegg|plus|(not|ikke|inte|nicht) (yet )?(inkl\w*|incl\w*|enthalten|medregnet)|uden|utan|uten|without|ohne|hors)\b\.?(?:\W+\w+){{0,3}}?\W+{SENT}\b|"
                    rf"\b{SENT}\b(?:\W+\w+){{0,4}}?\W+(excluded|(not|ikke|inte|nicht) (yet )?(inkl\w*|incl\w*|enthalten|medregnet)|calculated|beregnes|beräknas|added|charged|separat\w*|tillægges|afregnes|opkræves|tillkommer|kommer|lægges til|legges til|zuzüglich|extra|ekstra|due on|may apply)\b", re.I)
PERIOD = r"(days?|weeks?|months?|years?|quarters?|dage?|uger?|uker?|veck(a|or)|måned(en|er)?|månad(en|er)?|md|år(et)?|kvartal|tage?n?|wochen?|monate?n?|jahre?n?|semaines?|mois|ans?|mes(es)?)"
LATER = re.compile(rf"\b(per|pr\.?|a|each|every|hver|hvert|varje|vart|om|pro|jeden|jedes|jede|alle|par|al|cada|tous les)( \d{{1,2}}\.?)? {PERIOD}\b|\bi (måneden|månaden)\b|/ ?(mo|mth|month|md|mdr|mån|måned|månad|year|yr|år|week|wk|uge|monat|mois)\b|"
                   r"\b(monthly|yearly|annually|weekly|quarterly|månedlig\w*|månatlig\w*|årlig\w*|monatlich\w*|jährlich\w*)\b", re.I)
PER = re.compile(rf"(\b(or|and|then|from|eller|og|och|fra|från|oder|und|ab|dann|derefter|därefter|as low as|\d+ ?x)\s+)*{SUM}[\s.]{{0,3}}(?={LATER.pattern})(?:{LATER.pattern})|\b(payments?|instal?ments?|betalinger|betalningar|rater|raten|afdrag)\s+(of|at|på|à|a|von|zu)\s+{SUM}", re.I)
FREE = r"\b(free|gratis|fri|kostenlos\w*|kostenfrei\w*|gratuit\w*)\b|\b(porto|versandkosten|frakt|fragt)fri\w*\b"
SENDS_FREE = re.compile(rf"({FREE}).*\b(ship\w*|deliver\w*|postage|fragt\w*|frakt\w*|levering|leverans|versand\w*|lieferung|porto)\b|\b(ship\w*|deliver\w*|postage|fragt|frakt|levering|leverans|versand\w*|lieferung|porto)\b.*({FREE})|\b(porto|versandkosten|frakt|fragt)fri\w*\b", re.I)
LIMIT = re.compile(rf"(({FREE})[^|\d]{{0,30}}\b(over|above|from|on|ved|fra|från|för|for|ab|når|över|orders?)\b[^|\d]{{0,12}}|\b(op til|opp til|upp till|up to|bis zu|bis|over|över|above|over|mindst|minimum)\s+){SUM}", re.I)
GRATIS = re.compile(rf"\W*({FREE})\W*", re.I)
EXTRA = re.compile(r"^[\s(,]*(\+|plus\b|(excl|exkl|ekskl|eks|exc|ex|excluding|exclusive|before|without|uden|uten|utan|zzgl|hors|ht|ohne|netto?)\b)", re.I)
FEES = re.compile(r"\b(\w*gebyr\w*|\w*avgift\w*|fees?|service|handling|ekspedition\w*|\w*gebühr\w*)\b", re.I)
SALES_TAX = re.compile(r"\bsales tax\b", re.I)
RATES = {"GBP": (20, 5), "DKK": (25,), "SEK": (25, 12, 6), "NOK": (25, 15, 12), "EUR": (5, 5.5, 6, 7, 8, 9, 10, 12, 13, 13.5, 14, 17, 19, 20, 21, 22, 23, 24, 25.5), "CHF": (8.1, 2.6, 3.8), "PLN": (23, 8, 5)}
CREDIT = re.compile(r"\b(affirm|klarna|afterpay|clearpay|viabill|anyday|sparxpress|resurs|santander|paypal|zip|as low as|instal?ments?|interest[ -]free|rater|afdrag|delbetal\w*|avbetal\w*|ratenzahlung|raten|finansier\w*|financ\w*)\b", re.I)
BINDS = re.compile(r"\b(subscri\w+|abonnement\w*|abonnér|prenumer\w+|auto-?renew\w*|renew(s|al|ed)?|fornyes|förnyas|verlängert|recurring|free trial|gratis prøve\w*|binding\w*)\b", re.I)
NEWS = re.compile(r"\b(newsletters?|nyhedsbrev\w*|nyhetsbrev\w*|e?-?mail(s| list)?|sms|offers|tilbud|updates)\b", re.I)
BESIDES = re.compile(r"\b(also like|recommend\w*|anbefal\w*|others bought|andre købte|free (shipping|delivery) (over|from|on)|fri (fragt|frakt) (over|ved|fra|för|for)|(free|gratis|fri|kostenlos\w*|kostenfrei\w*|portofrei\w*|versandkostenfrei\w*|fraktfritt?)\b.{0,30}\b(over|above|from|on|ved|fra|från|för|for|ab|når|orders?)|spend|away from free)\b", re.I)
WAS = re.compile(r"\b(was|before|før|normal ?pris|normally|vejl(edende)?\.?( pris)?|førpris|førpr\.?|tidligere|tidigare|innan|früher|regular price|original price|list price|rrp|ordinarie|ord\.? pris|statt|uvp)\b\.?:?", re.I)
COMES = re.compile(r"\b(arriv\w+|deliver(y|ed|s)?|get it|ships?|levering|leveres|leverans|levereras|afsendes|sendes|forventet|lieferung|lieferzeit)\b", re.I)
WHEN = re.compile(r"\b(\d{1,2}\.? ?(-|\u2013|to|til) ?\d{1,2}\.?|\d+|today|tomorrow|i dag|i morgen|mon|tue|wed|thu|fri|sat|sun|man|tir|ons|tor|fre|lør|søn)\w*\b", re.I)
NOT_WHEN = re.compile(r"\b(returns?|refunds?|exchange|retur\w*|fortryd\w*|ombyt\w*|within the next|order (within|before|in)|bestil (inden|før|senest)|(hours?|hrs?|timer|minutes?|mins?|minutter|seconds?|sekunder) (left|tilbage|and|og))\b|\d+:\d\d:\d\d|\b\d+ ?h \d+ ?m", re.I)
MEASURE = r"\s?(?:mm|cm|m|km|in|inch(?:es)?|px|g|kg|ml|cl|dl|l|x|×)\b"
MANY = re.compile(rf"(?<![\w.,])(?<![x×] )(?P<a>\d{{1,3}}) ?(?:x|×|stk\b\.?|pcs\b)(?![^\W\d])(?!\s?\d+(?:[.,]\d+)?{MEASURE})|(?<!\w)(?<!\d )(?:x|×) ?(?P<b>\d{{1,3}})(?![\w.,])(?!{MEASURE})|"
                  r"\b(?:qty|quantity|antal|menge|anzahl)\b\W{0,3}(?P<c>\d{1,3})\b", re.I)
CELL = re.compile(r"\|\s*(\d{1,3})\s*(?=\||$)")
THANKS = re.compile(r"\bthank(s| you)( very much| so much)?,?( \w+,?)? for (your|the|placing (your|an)) (order|purchase|payment)\b|\btak for (din|dit|jeres) (ordre|køb|bestilling|handel|betaling)|\btack för (din|ditt) (order|köp|beställning)|\btakk for (din |ditt )?(ordre|kjøp|bestilling)|"
                    r"\bvielen dank für (ihre|deine|ihren|deinen) (bestellung|einkauf)|\bbedankt voor (je|uw) (bestelling|aankoop)|\bmerci (pour|de) votre (commande|achat)|\bgracias por (tu|su) (pedido|compra)|"
                    r"\byour order (has been|is|was)? ?(confirmed|placed|received|complete)\b|\border (has been|is|was) (confirmed|placed|received|complete)\b|"
                    r"\b(din|vi har modtaget din) (ordre|bestilling)( er)? (bekræftet|modtaget|gennemført|afgivet)\b|\bpayment (successful|received|complete)\b|\bbetaling(en)?( er)? (gennemført|modtaget|godkendt)\b|"
                    r"\b(købet er gennemført|purchase complete)\b", re.I)
HEADED = re.compile(r"^order (confirmed|placed|received|complete)[!.]?$", re.I)
PAYMENT = r"\b(pengene|pengarna|beløbet|beloppet|mobilepay|vipps|swish|transactions?|transaktion\w*|payments?|pay|paid|payable|cards?|bank|transfer\w*|betal\w*|kort\w*|zahl\w*|bezahl\w*|karten?|överför\w*|overfør\w*|überweis\w*|order|ordren?|bestilling\w*|beställning\w*|bestellung\w*)\b"
UNDONE = (r"(\b(not|never|unfortunately|unsuccessful\w*|declin\w*|reject\w*|refus\w*|fail\w*|cancel\w*|pending|on hold|await\w*|required|due|approve|authori[sz]e|transfer|finish|incomplete|unpaid|outstanding|expired|"
          r"ikke|desværre|inte|tyvärr|nicht|leider|kein\w*|mangler|saknas|afvi\w*|avvi\w*|nekad\w*|mislyk\w*|misslyck\w*|annull\w*|afvent\w*|avvent\w*|venter|väntar|på vent|godkend|godkenn|godkänn|fejl\w*|feil\w*|fehl\w*|"
          r"abgelehnt|abgebrochen|storniert|ausstehend|offen|overfør|överför|überweisen)\b|n['\u2019]t\b|\b(please|bedes|venligst|bitte|vänligen) (pay|betal\w*|bezahl\w*|zahl\w*))")
FAILED = (r"\b(something went wrong|noget gik galt|något gick fel|noe gikk galt|ubetalte?|obetald\w*|unbezahlt\w*|declin\w*|reject\w*|refused|unsuccessful\w*|insufficient|fail(ed|ure)?|pending|on hold|await\w*|unpaid|outstanding|incomplete|(balance|amount) due|error|afvist|avvist|nekad\w*|mislyk\w*|misslyck\w*|afvent\w*|avvent\w*|väntar|på vent|"
          r"fejl(ede)?|feilet|fehl(er|geschlagen)|abgelehnt|abgebrochen|storniert|ausstehend|offener betrag|manglende dækning|skyldig\w*)\b")
FINE = re.compile(r"^(if|hvis|om|falls|wenn|dersom)\b.*\b(e-?mail|mail|confirmation|spam|bekræftelse\w*|bekräftelse\w*|bestätigung\w*)\b|\b(you (can|may)|du kan|sie können|du kannst)\b.{0,20}\b(cancel|return|annuller\w*|fortryd\w*|avbeställ\w*|avbestill\w*|stornier\w*|zurückgeben)\b", re.I)
STATUS = re.compile(r"(status\w*|:)$", re.I)
FAILED_NOW = re.compile(FAILED, re.I)
NOT_PAID = re.compile(rf"{FAILED}|(?=.*{PAYMENT})(?=.*{UNDONE})", re.I)
PROMISE = re.compile(r"\b(will|when|once|after|if|når|vil|efter|hvis|modtager du|får du|not|ikke|could|kunne|before|failed|fejl\w*|cancel\w*|annuller\w*)\b", re.I)
NAMED = re.compile(r"\b(?:order|ordre|bestilling|booking|reference)s?[- ]?(?:number|no\.?|nr\.?|nummer|id|ref)?\s*(?:is|er)?\s*[:#]?\s*#?([A-Z]{0,6}-?\d[A-Z0-9-]{2,24})\b", re.I)
SENT_TO = re.compile(r"^\W*(ship(s|ping|ped)? (to|address)|deliver(y|s|ed)? (to|address)|sen[dt] to|lever(es|ing)? til|leveringsadresse|levereras till|leveransadress|sendes til|lieferadresse|lieferung an|adresse de livraison|bezorgadres)\b[\s:]*", re.I)
IN_DAYS = re.compile(r"\b\d+( ?(-|\u2013|to|til|bis) ?\d+)? ?(working |business |hver|arbejds|werk|arbeits)?(days?|dage?|dagar|dager|tagen?|hours?|timer|stunden)\b", re.I)
CHANGE = re.compile(r"\b(change|edit|rediger|ændr|skift|ret|ändra|endre|ändern)\b", re.I)
HEADING = re.compile(r"^\W*(payment|billing|shipping|delivery|betaling|faktura\w*|levering\w*|fragt|contact|kontakt|order|ordre|your order|total|subtotal)\b", re.I)
PLACES = {"DKK": ("da", ".dk"), "SEK": ("sv", ".se"), "NOK": ("nb", "nn", "no", ".no"), "ISK": ("is", ".is")}
CROWNS = {"DKK": re.compile(r"\b(danish|danske?|dänische) (kron|crown)", re.I), "SEK": re.compile(r"\b(swedish|svenska?|svenske|schwedische) (kron|crown)", re.I), "NOK": re.compile(r"\b(norwegian|norske?|norska|norwegische) (kron|crown)", re.I)}
DOLLARS = re.compile(r"\b(CDN|CA|AU|NZ|HK|SG)(D?\$| [Dd]ollars?)|(?i:\b(canad\w*|kanad\w*|austral\w*|new[ -]zealand\w*|singap\w*|hong ?kong\w*|mexic\w*|mexik\w*|taiwan\w*|brazil\w*) (dollar|peso|real))|\b(CAD|AUD|NZD|SGD|HKD|MXN|TWD|BRL)\b|\b(CA|AU?|NZ|C|S|HK|MX|NT|R) ?\$")
DOLLAR_PLACES = (".ca", ".au", ".nz", ".sg", ".hk", ".mx", ".tw", ".br", ".ar", ".cl", ".co")
DOLLAR_LANGS = re.compile(r"-(ca|au|nz|sg|hk|mx|tw|br|ar|cl|co)\b", re.I)


class Unclear(Exception):
    """The page cannot be bought from by code. The name of why is one of hub/parts/browser/words.py."""


def tidy(text, limit=300):
    return " ".join(str(text or "").split())[:limit]


def minor(number):
    """An amount as whole hundredths: 1.299,00 and 1,299.00 and 1299 are all 129900."""
    number = re.sub(r"['\u2019 \u00a0\u202f]", "", number)
    whole, part = (number[:-3], number[-2:]) if re.search(r"[.,]\d{2}$", number) else (number, "00")
    return int(re.sub(r"[.,]", "", whole)) * 100 + int(part)


def read(text):
    """Every number of a line that may be money, as dicts: the words before it, the hundredths or None when it can be read in more than one
    way, the sign of its currency, what follows it, and whether it is a bare count."""
    out, last = [], 0
    for found in MONEY.finditer(text):
        sign, after = (found["before"] or found["after"] or "").lower(), text[found.end():]
        if PERCENT.match(after):
            continue
        broken = not found["after"] and RUNS_ON.match(after)
        value = None if broken else minor(found["number"])
        alone = re.search(r"\|\s*$", text[:found.start()]) and re.match(r"\s*\|", after)
        counts = not sign and not broken and re.fullmatch(r"\d{1,3}", found["number"]) and (alone or COUNTED.match(after))
        less = found["less"] or found["less2"]
        out.append({"label": text[last:found.start()].strip(" :|·-\u2013"), "value": -value if less and value else value, "sign": sign or None, "after": after, "count": bool(counts),
                    "whole": bool(re.fullmatch(r"\d+", found["number"]))})
        if sign:
            last = found.end()
    return out


def amounts(text):
    """The amounts of a line as (words before it, hundredths, sign of the currency or None for a bare number). What cannot be read is left out."""
    return [(each["label"], each["value"], each["sign"]) for each in read(text) if each["value"] is not None]


def kind(label):
    """What a line of a sum is about: beside, part, tax, less, total or sends. Empty for a line about a thing."""
    left = WITH_SENDS.sub(" ", WITH_TAX.sub(" ", TAX_NOTE.sub(" ", label)))
    if TAX.search(label) and not LETTERS.search(left):
        return "tax"
    if SENDS.search(left) and TOTAL.search(left):
        return "sends"
    label = left
    if PART.search(label) and not any(words.search(label) for words in (SUBS, GOODS, TOTAL)):
        return "tax" if TAX.search(label) else "sends" if SENDS.search(label) else "part"
    for name, words in (("beside", BESIDE), ("part", SUBS), ("part", GOODS), ("part", PART), ("less", LESS), ("tax", TAX), ("total", TOTAL), ("sends", SENDS)):
        if words.search(label):
            return name
    return ""


def codes_of(page):
    """The codes of currencies the page names. The reader leaves out the lists he can pick another one from."""
    return " ".join(page["codes"]) if "codes" in page else page["text"]


def currency(signs, page):
    """The one currency of the page. Raises Unclear when it has none that can be told, or more than one, or when what it says
    does not fit its language or country."""
    found = {SIGNS[sign] for sign in signs if sign}
    place, lang, text = page["host"], page["lang"].lower(), codes_of(page)
    if "" in found:
        found.discard("")
        found |= set(re.findall(r"\b(DKK|SEK|NOK|ISK)\b", text)) | {code for code, words in CROWNS.items() if words.search(text)}
        found |= {code for code, where in PLACES.items() if lang[:2] in where or place.endswith(where[-1])}
    if "$" in found:
        found.discard("$")
        found.add(None if DOLLARS.search(text) or place.endswith(DOLLAR_PLACES) or DOLLAR_LANGS.search(lang) else "USD")
    if not found:
        found = set(re.findall(r"\b(DKK|SEK|NOK|EUR|USD|GBP|CHF|PLN)\b", text))
    if len(found) != 1 or None in found:
        raise Unclear("no_currency")
    return found.pop()


def plainly(row):
    """A line without the amounts nobody pays now: the tax said to be in another, a price for each month, and the sum that makes the shipping free."""
    return LIMIT.sub(" ", PER.sub(" ", TAX_NOTE.sub(" ", row)))


def beside(row):
    """Whether what is left of a line is about something to be had, not about the sum."""
    return bool(BESIDES.search(row) or SENDS_FREE.search(row) and any(value for _, value, sign in amounts(row) if sign))


def totals_of(row):
    """The amounts a line gives as the total. Raises Unclear when the line has a number in it that leaves room for doubt."""
    out, about = [], ""
    for each in read(row):
        about = kind(each["label"]) if LETTERS.search(each["label"]) else about
        if about != "total" and not (about == "" and out and LETTERS.search(each["label"])) or each["count"] or EXTRA.search(each["after"]):
            continue
        if each["value"] is None:
            raise Unclear("odd_total")
        out.append({**each, "weak": bool(WEAK.search(each["label"]) and not STRONG.search(each["label"]))})
    if len({each["value"] for each in out}) > 1:
        raise Unclear("two_totals")
    return out


def the_total(rows, button):
    """The hundredths he pays, the signs that say in which currency, and whether only a word that may as well stand for the sum of the things
    says so. `rows` are the lines of the page, without what lies beside the cart."""
    totals = [each for row in rows for each in totals_of(row)]
    totals = [each for each in totals if each["sign"] or not each["whole"]]
    pressed = [each for each in read(button) if each["sign"] or each["value"] is None]
    if any(each["value"] is None for each in pressed):
        raise Unclear("odd_total")
    asked = {each["value"] for each in pressed}
    firm = [each for each in totals if not each["weak"]]
    found = {each["value"] for each in firm or ([] if asked else totals)}
    if len(found) > 1:
        added = extras(rows)
        steps = {one + other for one in (0, *added["sends"]) for other in (0, *added["fees"])}
        steps = {step + tax for step in steps for tax in (0, *added["tax"])}
        found = {max(found)} if all(max(found) - each in steps for each in found) else found
    if len(found | asked) > 1:
        raise Unclear("two_totals")
    if not found | asked:
        raise Unclear("no_total")
    total = (found | asked).pop()
    if total <= 0:
        raise Unclear("no_total")
    return total, [each["sign"] for each in totals + pressed], not firm and not asked


def extras(rows):
    """What the lines add to the things or take off them, as sets of hundredths: shipping, fees, tax, and what is off."""
    out = {"sends": set(), "fees": set(), "tax": set(), "less": set()}
    for row in rows:
        if beside(row):
            continue
        about = ""
        for each in read(row):
            about = kind(each["label"]) if LETTERS.search(each["label"]) else about
            if each["value"] is None or not each["sign"]:
                continue
            what = "less" if each["value"] < 0 else "fees" if about == "sends" and FEES.search(each["label"]) else about
            if what in out:
                out[what].add(abs(each["value"]))
    return out


def goods_of(total, rows, items):
    """What the page may mean as the sum of the things alone."""
    parts = {value for row in rows for label, value, sign in amounts(row) if sign and kind(label) == "part" and value > 0}
    return parts | {each["value"] for row in rows for each in totals_of(row) if each["weak"] and each["value"] != total} | ({sum(price for _, _, price in items), sum(price * (many or 1) for _, many, price in items)} if items else set())


def within(tax, total, money):
    """Whether a tax is the share of the total that it has when it is in it already."""
    return any(abs(tax - total * rate / (100 + rate)) <= 2 for rate in RATES.get(money, ()))


def on_top(line):
    """Whether a line says in words that a tax or the shipping comes on top."""
    return bool(ON_TOP.search(line)) and not kind(line) == "total" and not SUBS.search(line)


def unexplained(total, rows, items, money, lines=()):
    """The lines with an amount that is neither in the total, as far as the page tells, nor shown on the card in another place. `rows` are the
    lines as they stand. Such a line may be nothing, or something that is charged on top, so he sees it."""
    clear = [plainly(row) for row in rows]
    added, goods = extras(clear), goods_of(total, clear, items)
    less = {0, sum(added["less"]), *added["less"]}
    ways = ({sent, fee, tax} for each in goods for off in less for tax in (0, *added["tax"]) for sent in (0, *added["sends"]) for fee in (0, *added["fees"]) if each - off + sent + fee + tax == total)
    used = {total, *next(ways, ())}
    held = {*used, *goods, *added["less"], *(price for _, _, price in items), *(price * many for _, many, price in items)}
    charged, out = [], []
    for row in rows:
        rest, about = PER.sub(" ", LIMIT.sub(" ", row)), ""
        whole = {value for _, value, sign in amounts(rest) if sign} & held
        for each in read(rest):
            about = kind(each["label"]) if LETTERS.search(each["label"]) else about
            if each["value"] is None or not (each["sign"] or not each["whole"] and about in ("sends", "tax")) or each["value"] <= 0 or each["value"] in (used if about in ("sends", "tax") else held) or about == "less" or WAS.search(each["label"]):
                continue
            if any(value > each["value"] and value % each["value"] == 0 for value in whole if about == ""):
                continue
            if not (within(each["value"], total, money) and TAX.search(rest) and not PART.search(each["label"])):
                (charged if about in ("sends", "tax") else out).append(tidy(rest.replace("|", " "), NAME))
                break
    charged += [tidy(line, NAME) for line in lines if len(line) <= 300 and on_top(line)]
    said = " / ".join(dict.fromkeys(charged + out))
    return said if len(said) <= NOTE else f"{said[:NOTE - 1].rstrip()}…"


def lacks(total, weak, rows, items, money, free):
    """Whether something the page charges is not in the total: the shipping, a fee or a tax that comes on top. `free` says that the
    shipping can be had for nothing here."""
    added = extras(rows)
    goods = goods_of(total, rows, items)
    less = {0, sum(added["less"]), *added["less"]}
    sums = {each - off for each in goods for off in less}
    sends, fees = min(added["sends"], default=0), min(added["fees"], default=0)
    if (sends and (weak or not free)) and (total in {each + fee for each in sums for fee in (0, *added["fees"])} or weak and not goods):
        return True
    if fees and total in {each + sent for each in sums for sent in (0, *added["sends"])}:
        return True
    every = {each + sent + fee for each in sums for sent in (0, *added["sends"]) for fee in (0, *added["fees"])}
    if goods and total not in every:
        return False
    on_top = [value for row in rows for label, value, sign in amounts(row) if sign and value > 0 and kind(label) == "tax" and (money == "USD" or SALES_TAX.search(label))]
    close = lambda value, wanted: abs(value - wanted) <= 2
    rates = RATES.get(money, ())
    return bool(on_top) or any(any(close(tax, total * rate / 100) for rate in rates) and not within(tax, total, money) for tax in added["tax"])


def dearest(rows):
    """The largest amount of the lines that may be part of the sum, and what the lines take off it."""
    most, off = 0, 0
    for row in rows:
        if beside(row):
            continue
        about = ""
        for each in read(row):
            about = kind(each["label"]) if LETTERS.search(each["label"]) else about
            if each["value"] is None or not each["sign"]:
                continue
            off += abs(each["value"]) if each["value"] < 0 or about == "less" else 0
            if about not in ("less", "beside") and not WAS.search(each["label"]):
                most = max(most, each["value"])
    return most, off


def counted(row):
    """How many of a thing a line says there are, 0 when it does not say."""
    if row["count"]:
        return row["count"]
    many = MANY.search(row["text"])
    if many:
        return int(many["a"] or many["b"] or many["c"])
    alone = CELL.findall(row["text"])
    return int(alone[0]) if len(alone) == 1 else 0


def things(rows):
    """The things in the cart, as (name, how many or 0 when the page does not say, hundredths)."""
    out = []
    for row in rows:
        text = row["text"]
        found = [each for each in read(text) if each["sign"] and each["value"] is not None]
        if row["also"] or len(text) > 300 or not found or beside(text) or LATER.search(text) and not found[0]["label"]:
            continue
        first = WAS.sub(" ", found[0]["label"])
        about = kind(first)
        if about == "part" and not any(words.search(first) for words in (SUBS, GOODS, TOTAL, TAX)):
            about = ""
        if about in ("total", "part", "tax", "beside") or about in ("less", "sends") and not row["thing"] or found[0]["value"] < 0:
            continue
        price = next((each["value"] for each in reversed(found) if not WAS.search(each["label"]) and not LESS.search(each["label"])), found[-1]["value"])
        name = next((each["label"] for each in found if LETTERS.search(each["label"])), "") or found[-1]["after"]
        name = re.sub(r"\b(remove|fjern|edit|rediger|qty|quantity|antal|update|opdater)\b", " ", WAS.sub(" ", MANY.sub(" ", CELL.sub(" ", name) if counted(row) else name)), flags=re.I)
        name = tidy(name.replace("|", " "), NAME).strip(" ,:;|·-\u2013")
        if LETTERS.search(name):
            out.append((name, counted(row), price))
    if len(out) > ITEMS:
        raise Unclear("too_many")
    return out


def adds_up(items, rows, total, subtotal):
    """Whether the things found are all of what is paid for, as far as the page tells."""
    held = {"sends": 0, "less": 0, "tax": 0}
    for row in rows:
        for label, value, sign in amounts(row):
            if sign and kind(label) in held:
                held[kind(label)] += abs(value)
    sums = {base + less - tax for base in (subtotal, total, total - held["sends"], subtotal - held["sends"]) for less in (0, held["less"]) for tax in (0, held["tax"])}
    return bool(sums & {sum(price for _, _, price in items), sum(price * (many or 1) for _, many, price in items)})


def around(line, at, limit):
    """A piece of a long line with the place `at` in it."""
    if len(line) <= limit:
        return line
    start = max(0, min(at - limit // 3, len(line) - limit))
    return f"{'…' if start else ''}{line[start:start + limit].strip()}{'…' if start + limit < len(line) else ''}"


def binds(lines):
    """What the page says about paying again later: lines with the amount and how often first, then those about a subscription. An offer to pay this
    very sum in parts comes last."""
    sums, bound, parts = [], [], []
    for line in lines:
        for found in LATER.finditer(line):
            near = line[max(0, found.start() - 80):found.end() + 80]
            if any(sign for _, _, sign in amounts(near)):
                (parts if CREDIT.search(near) else sums).append(around(line, found.start(), NOTE))
                break
        else:
            for part in re.split(r"(?<=[.!?])\s+", line):
                found = BINDS.search(part)
                if found and not NEWS.search(part):
                    bound.append(around(part, found.start(), NOTE))
                    break
    said = ""
    for each in dict.fromkeys(sums + bound + parts):
        if not said or len(said) + len(each) + 3 <= NOTE:
            said = f"{said} / {each}" if said else each
    return said


def comes(lines):
    """When it arrives, as the page says it."""
    return next((tidy(line, CUT) for line in lines if len(line) <= 200 and COMES.search(line) and WHEN.search(line) and not NOT_WHEN.search(line) and not SENT_TO.search(line)), "")


def sent_to(lines, places, heads=()):
    """The address it goes to: what stands in the fields of the page, else the lines under the words that say so. Empty when the page does not show it."""
    if len(places) > 1:
        return tidy(", ".join(places), NOTE)
    spots = [(at, found, line[found.end():].strip(" .:")) for at, line in enumerate(lines) if len(line) <= 200 and (found := SENT_TO.search(line))]
    for at, found, rest in sorted(spots, key=lambda each: bool(each[2])):
        if IN_DAYS.search(rest):
            continue
        said = [rest] if rest else []
        for after in lines[at + 1:at + 6]:
            if len(after) > 80 or after in heads or HEADING.search(after) or len(said) >= 4 or any(sign for _, _, sign in amounts(after)):
                break
            if not CHANGE.fullmatch(after.strip(" .")) and not IN_DAYS.search(after):
                said.append(after)
        said = tidy(CHANGE.sub(" ", ", ".join(said)), NOTE).strip(" ,")
        if re.search(r"\d", said) and LETTERS.search(said):
            return said
    return ""


def made(page):
    """All of what the page says about the purchase. `page` is what the reader in shop.py found. Raises Unclear."""
    if page.get("many"):
        raise Unclear("too_many")
    button = tidy(page["button"], 100)
    every = [{"also": False, "count": 0, "thing": False, **(row if isinstance(row, dict) else {"text": row})} for row in page["rows"]]
    given, every = every, [{**row, "text": plainly(tidy(row["text"], 2000))} for row in every]
    rows = [row["text"] for row in every if not row["also"]]
    total, signs, weak = the_total(rows, button)
    most, off = dearest(rows)
    if most - off > total:
        raise Unclear("more_than_total")
    if not any(signs):
        signs = [sign for row in rows for _, _, sign in amounts(row)]
    lines = [tidy(line, 5000) for line in page["text"].splitlines() if line.strip()]
    parts = {value for row in rows for label, value, sign in amounts(row)[-1:] if kind(label) == "part" and sign}
    subtotal = parts.pop() if len(parts) == 1 else total
    subtotal = subtotal if 0 < subtotal <= total else total
    items, money = things(every), currency(signs, page)
    lower = {each["value"] for row in rows for each in totals_of(row) if each["weak"] and each["value"] != total}
    adds = (not items or adds_up(items, rows, total, subtotal)) and (bool(items or lower) or subtotal != total or not any(extras(rows)["sends"]))
    if weak and not adds or lacks(total, weak, rows, items, money, any(SENDS_FREE.search(line) and not LIMIT.search(line) or GRATIS.fullmatch(line) for line in lines)):
        raise Unclear("not_all")
    out = {
        "total": total, "currency": money, "items": items, "subtotal": subtotal, "adds": adds,
        "delivery": comes(lines), "to": sent_to(lines, page.get("places") or [], {tidy(each) for each in (*page["heads"], page["button"])}), "note": binds(lines),
        "beyond": unexplained(total, [tidy(row["text"], 2000) for row in given if not row["also"]], items, money, lines), "button": button, "goes": page.get("goes") or "",
    }
    return {**out, "digest": digest(page["host"], out)}


def digest(host, found):
    held = [host, *(found[key] for key in ("total", "currency", "items", "note", "beyond", "button", "delivery", "to", "goes"))]
    return hashlib.sha256(json.dumps(held).encode()).hexdigest()


def spoken(page):
    """The lines of a page, to know later which of them are new."""
    return {tidy(each) for line in [page["title"], *page["heads"], *page["text"].splitlines()] for each in [line, *re.split(r"(?<=[.!?])\s+", str(line))]}


def undone(line):
    """Whether a line says that a payment failed, still waits or asks for something."""
    return bool(FAILED_NOW.search(line) or NOT_PAID.search(line) and not FINE.search(line))


def bought(page, before=()):
    """The number an order got when the page says it went through, empty when it names none, and None when it does not say so. What
    stood there `before` the button was pressed, such as the name of the last step, does not count."""
    heads = [tidy(each) for each in [page["title"], *page["heads"]]]
    lines = [tidy(each) for line in page["text"].splitlines() for each in re.split(r"(?<=[.!?])\s+", line)]
    joined = [f"{line} {after}" for line, after in zip(lines, lines[1:]) if len(line) <= 40 and STATUS.search(line) and after not in before]
    said = [line for line in heads if HEADED.search(line)] + [line for line in heads + lines if len(line) <= 160 and THANKS.search(line) and not PROMISE.search(line)]
    if not any(line not in before for line in said) or any(undone(line) for line in [*heads, *lines, *joined] if line not in before):
        return None
    for line in heads + lines:
        found = NAMED.search(line)
        if found:
            return found[1]
    return ""


def host(address):
    return (urlsplit(address).hostname or "").removeprefix("www.")

"""The one code detector: finds the login or verification code in a mail, or says there is none.

Every path that tells the owner a code uses this (hub/parts/mailcodes/mailcodes.py), and the old booking watcher
(mail/mail_code_monitor.py) asks it for a booking PIN. Standard library only and no hub imports, so the
watcher can load it on its own.

A mail can be full of numbers: dates, clock times, order and issue numbers, postcodes, phone numbers,
tracking digits inside links. A code is told only where the mail's own structure says it is one:

- alone on its line, with a code word in the few lines above it or just below it
  ("Your code is:" then "123456", or "123456" then "Your login code for X")
- right after a code word ("Your verification code is: 123456", "PIN 318274", "use this code in the app: 12")
- right before one ("123456 is your verification code", "6614 er din kode", "615092 - din loginkode")
- in "Use 123456 to sign in", "Brug 123456 til at ..."

Before looking, links, mail addresses, clock times and HTML are taken out, so their digits never count.
Years (1900 to 2099 as four digits) are never a code. A code next to sale words (promo, discount, rabat,
checkout) is a coupon and does not count. A PIN in a mail about a booking or a stay is a booking PIN, kept
apart as kind "booking" so it is never told as a login code.
"""

import html
import re
from typing import NamedTuple

LOGIN = "login"
BOOKING = "booking"


class Found(NamedTuple):
    code: str      # as the user types it: spaces and dashes taken out
    kind: str      # LOGIN or BOOKING
    how: str       # which rule found it, for the logs and tests


# Words that say a code is near, English and Danish. Whole words only, so "codespace" or "encode" never count.
CODE_WORDS = (r"one[- ]?time[- ]?password|codes?|kode[nr]?|koder(?:ne)?|\w+kode[nr]?|pin|pins|pinkode[nr]?|otp|passcode"
              r"|password|passwort"
              r"|one[- ]?time[- ]?(?:pass)?code|verification|verify|verifikation|bekræft\w*|confirm\w*"
              r"|authori[sz]ation|authenticat\w*|2fa|two[- ]?factor|sign[- ]?in|log[- ]?in|login|logge (?:på|ind)"
              r"|log (?:på|ind)|single[- ]use|engangs\w*|token")
CODE_WORD_RE = re.compile(rf"(?<![\w-])(?:{CODE_WORDS})(?![\w])", re.I)
# The word right before a code: "code", "kode", "PIN", "OTP", "passcode", "password" in a one-time sense.
LABEL = (r"codes?|kode[nr]?|\w+kode[nr]?|pin|pinkode[nr]?|otp|passcode|one[- ]?time[- ]?password|engangs\w*"
         r"|single[- ]use code")
# Words before "code" that make it no login code: a coupon, a postcode, a program's code, a parcel locker.
NOT_LOGIN_RE = re.compile(r"(?<![\w-])(?:promo(?:tion(?:al)?)?|discount|rabat|rabatkode\w*|coupon|kupon\w*|voucher"
                          r"|gift(?:[- ]?card)?|gavekort\w*|referral|invite|invitation|source|qr|bar|zip|post(?:al)?"
                          r"|postnummer|area|country|country/region|dress|error|status|tracking|track|order"
                          r"|reference|reservation|ticket|billet\w*|pickup|pick-up|afhentning\w*|udlevering\w*"
                          r"|locker|pakkeboks\w*|colour|color|farve|style|sku|product|produkt|vare\w*|tax|vat|moms"
                          r"|swift|iban|bank|reg|konto\w*|cvr|ean|isbn|tariff|toldkode|campaign|kampagne\w*"
                          r"|licen[sc]\w*|lande\w*|registration|registrering\w*|company|offer|tilbud\w*|meeting)"
                          r"(?:[\s-]*(?:code|kode|nummer|number|no\.?))?$", re.I)
# Words around a code that make it a coupon, an offer or a meeting's passcode, never a login.
SALE_RE = re.compile(r"(?<![\w-])(?:promo\w*|discount\w*|rabat\w*|coupon\w*|kupon\w*|voucher\w*|checkout|check out at"
                     r"|off your|save|spar|tilbud\w*|sale|udsalg|gavekort\w*|gift card|referral|shop now|køb nu|offer"
                     r"|presale|pre-sale|forsalg|meeting id|møde-id|dial in|join (?:the )?meeting)(?![\w])"
                     r"|\d\s?%\s?(?:off|rabat)", re.I)
# Words that make a PIN or an access code a booking's. Strong ones only: a login mail may say "guest" or "host".
BOOKING_RE = re.compile(r"(?<![\w-])(?:booking\w*|reservation\w*|reservering\w*|bekræftelsesnummer|confirmation number"
                        r"|confirmation:|check[- ]?in|indtjekning|your stay|dit ophold|hotel\w*|hostel\w*"
                        r"|accommodation|overnatning\w*)(?![\w])", re.I)
LOGIN_LABEL_RE = re.compile(r"(?<![\w-])(?:log[- ]?in|login|sign[- ]?in|verification|verify|security|2fa|otp|one[- ]?time)"
                            r"(?![\w])", re.I)
# An abbreviation before "code" names an institution or a standard (FI code, BIC code), except the login ones.
ACRONYM_RE = re.compile(r"^(?!(?:OTP|SMS|MFA|2FA|TOTP|PIN|ID)\b)[A-Z]{2,5}[\s-]+(?:code|kode)$")
# A password under "Password:" is a login's password, not a code to type once.
PASSWORD_RE = re.compile(r"password|passwort|\w*adgangskode[nr]?", re.I)
# Labels that only ever mean a door or a stay, never a login.
STAY_LABEL_RE = re.compile(r"(?:entry|door|key|keybox|key box|lockbox|gate|check[- ]?in|dør|nøgle\w*)[\s-]*"
                           r"(?:code|kode)$", re.I)
ACCESS_LABEL_RE = re.compile(r"(?:access|adgangs)[\s-]*(?:code|kode)$", re.I)

# A code: 4 to 10 digits, or digits in two to four groups (427 815, 418-206, 1234 5678), or 5 to 10 letters and
# digits with at least one of each, upper case (KQ7M2X, X7K-9P2), or lower case (9c41d0ab) where the rule allows it.
DIGITS = r"\d{4,10}|\d{2,5}(?:[ \-]\d{2,5}){1,3}"
UPPER = r"(?=[A-Z0-9\-]*\d)(?=[A-Z0-9\-]*[A-Z])[A-Z0-9]{2,6}(?:-[A-Z0-9]{2,6})?"
LOWER = r"(?=[a-z0-9]*\d)(?=[a-z0-9]*[a-z])[a-z0-9]{6,10}"
EDGE_L = r"(?<![\w.,/:#+@€$£\-])"
EDGE_R = r"(?![\w/@%€$£]|[.,:\-]\w|\s?(?:%|kr\b|dkk\b|eur\b|usd\b|sek\b|nok\b|,-))"


def token(kinds="du"):
    """The pattern for a code, case-sensitive even inside a pattern that ignores case."""
    parts = {"d": DIGITS, "u": UPPER, "l": LOWER}
    return "(?-i:" + "|".join(parts[k] for k in kinds) + ")"


ALONE_RE = re.compile(rf"^[\s\"'“”‘’(\[<>*:_]*({token('dul')})[\s\"'“”‘’)\]>*.!_]*$")
AFTER_RE = re.compile(rf"(?<![\w-])((?:[\w-]+[ -])?(?:{LABEL}))(?![\w])"
                      rf"(?:(?:\s+(?!\w*(?:nummer|number)\b|id\b|no\b)[^\s\d:.!?]+){{0,4}}?\s*"
                      rf"(?::|\bis\b|\ber\b|\blyder\b|\bwas\b|\bbelow\b|\bnedenfor\b))?"
                      rf"[\s:=\-\u2013\u2014]*[\"'“‘(\[*]?{EDGE_L}({token('dul')}){EDGE_R}", re.I)
BEFORE_RE = re.compile(rf"{EDGE_L}({token('du')}){EDGE_R}[\"'”’)\]*]?\s*(?:[:|=\u2013\u2014]|-\s|\bis\b|\ber\b)\s*"
                       rf"(?:is|er|your|din|dit|the|this)?\b[^\n.!?\d,;]{{0,40}}?"
                       rf"(?<!\w)(?:{LABEL})(?![\w])", re.I)
USE_RE = re.compile(rf"(?<![\w-])(?:use|brug|enter|indtast|type|skriv|angiv)\s+{EDGE_L}({token('du')}){EDGE_R}\s+"
                    rf"(?:to|til|for|as|som|in|i|on|på)\b", re.I)

URL_RE = re.compile(r"\(?\s*<?(?:https?://|www\.)[^\s>)\]]*[>)\]]?|\S+@\S+\.\w+|\[cid:[^\]]*\]|\[[\w .-]+\.(?:png|jpe?g|gif)\]",
                    re.I)
TIME_RE = re.compile(r"(?<!\d)\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s*[AaPp]\.?[Mm]\.?)?(?:\s*\(?[A-Z]{2,5}\)?)?(?!\d)"
                     r"|(?<!\d)\d{1,2}\s*[AaPp]\.?[Mm]\.?(?![a-z])")
DATE_RE = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)|(?<!\d)\d{1,2}[./-]\d{1,2}[./-]\d{2,4}(?!\d)")
YEAR_RE = re.compile(r"(?:19|20)\d\d")
PART_RE = re.compile(r"<#/?part[^>]*>")
STYLE_RE = re.compile(r"<(style|script|head)\b.*?</\1\s*>", re.I | re.S)
BREAK_RE = re.compile(r"<br\s*/?>|</(?:p|div|tr|td|th|h\d|li|table|center|section)\s*>|<(?:p|div|tr|li|table|h\d)\b[^>]*>",
                      re.I)
TAG_RE = re.compile(r"<[a-zA-Z/!][^>]*>")
INVISIBLE_RE = re.compile("[\u00ad\u034f\u200b-\u200f\u2060-\u2064\ufeff]")
NEAR_BEFORE = 4
NEAR_AFTER = 2


def plain_text(body):
    """The body as lines of words: HTML turned to text, links, addresses, times and dates taken out."""
    text = PART_RE.sub("\n", str(body or ""))
    if re.search(r"<(?:html|body|div|td|table|p|br|span|tr)\b", text, re.I):
        text = STYLE_RE.sub(" ", text)
        text = BREAK_RE.sub("\n", text)
        text = TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = INVISIBLE_RE.sub("", text).replace("\u00a0", " ").replace("\u202f", " ").replace("\r", "")
    text = URL_RE.sub(" ", text)
    text = DATE_RE.sub(" ", text)
    text = TIME_RE.sub(" ", text)
    return [" ".join(line.replace("|", " ").split()) for line in text.split("\n")]


def normal(raw):
    return re.sub(r"[\s\-]", "", raw)


def plausible(raw):
    code = normal(raw)
    if not 4 <= len(code) <= 10:
        return False
    if code.isdigit():
        if YEAR_RE.fullmatch(code) and len(code) == 4:
            return False
        if re.search(r"[ \-]", raw.strip()):
            groups = re.split(r"[ \-]", raw.strip())
            return len(code) >= 6 and all(len(g) >= 2 for g in groups) and max(len(g) for g in groups) >= 3
        return True
    return len(code) >= 5 and any(ch.isdigit() for ch in code) and any(ch.isalpha() for ch in code)


def label_ok(label, context):
    """Whether the word before "code" makes it a login code, not a coupon, a postcode or a door code."""
    words = " ".join(str(label or "").split())
    if PASSWORD_RE.search(words) and not re.search(r"one[- ]?time|engangs", words, re.I):
        return False
    return not NOT_LOGIN_RE.search(words) and not ACRONYM_RE.search(words) and not SALE_RE.search(context)


def kind_of(label, context):
    """BOOKING for a door or stay code, LOGIN for the rest. A label with a login word ("login PIN") is a login."""
    words = " ".join(str(label or "").split())
    if LOGIN_LABEL_RE.search(words):
        return LOGIN
    if STAY_LABEL_RE.search(words):
        return BOOKING
    stay = re.search(r"(?<![\w-])(?:pin|pinkode[nr]?|pin code)$", words, re.I) or ACCESS_LABEL_RE.search(words)
    if stay and BOOKING_RE.search(context) and not LOGIN_LABEL_RE.search(context):
        return BOOKING
    return LOGIN


def window(lines, i, before=NEAR_BEFORE, after=NEAR_AFTER):
    """The nonblank lines around line i: up to before lines above it and after below it."""
    above, below = [], []
    j = i - 1
    while j >= 0 and len(above) < before:
        if lines[j]:
            above.insert(0, lines[j])
        j -= 1
    j = i + 1
    while j < len(lines) and len(below) < after:
        if lines[j]:
            below.append(lines[j])
        j += 1
    return above, below


def labelled(lines, subject_lines):
    """Codes named on the same line as their code word, in the subject and the body."""
    out = []
    for where, line_list in (("subject", subject_lines), ("body", lines)):
        for i, line in enumerate(line_list):
            if not line:
                continue
            above, below = window(line_list, i, 2, 1)
            context = " ".join(above + [line] + below)
            for rule, rx in (("after", AFTER_RE), ("before", BEFORE_RE), ("use", USE_RE)):
                for found in rx.finditer(line):
                    raw = found.group(2) if rule == "after" else found.group(1)
                    label = found.group(1) if rule == "after" else found.group(0)
                    if not plausible(raw):
                        continue
                    if rule == "after":
                        if not label_ok(label, context):
                            continue
                        between = found.group(0)[len(label):found.start(2) - found.start()]
                        if re.search(r"[a-z]", raw) and not re.search(r":|\bis\b|\ber\b", between):
                            continue
                    elif rule == "before":
                        tail = re.search(rf"((?:[\w-]+[ -])?(?:{LABEL}))$", found.group(0), re.I)
                        label = tail.group(1) if tail else ""
                        if not label_ok(label, context):
                            continue
                    elif SALE_RE.search(context):
                        continue
                    if raw.islower() and rule != "after":
                        continue
                    out.append((f"{where}-{rule}", raw, kind_of(label, context)))
    return out


def alone(lines):
    """Codes on a line of their own, with a code word just above or just below."""
    out = []
    for i, line in enumerate(lines):
        found = ALONE_RE.match(line) if line else None
        if not found or not plausible(found.group(1)):
            continue
        above, below = window(lines, i)
        near = above[-NEAR_BEFORE:] + below[:NEAR_AFTER]
        hits = [m for text in near for m in CODE_WORD_RE.finditer(text)]
        if not hits:
            continue
        context = " ".join(near)
        if SALE_RE.search(context):
            continue
        last_label = ""
        for text in reversed(above):
            labels = list(re.finditer(rf"((?:[\w-]+[ -])?(?:{LABEL}))(?![\w])", text, re.I))
            if labels:
                last_label = labels[-1].group(1)
                break
        if last_label and NOT_LOGIN_RE.search(" ".join(last_label.split())):
            continue
        closest = next((text for text in reversed(above) if CODE_WORD_RE.search(text)), "")
        if closest and all(PASSWORD_RE.fullmatch(m.group(0)) for m in CODE_WORD_RE.finditer(closest)):
            continue
        out.append(("alone", found.group(1), kind_of(last_label, context)))
    return out


def candidates(subject, body):
    """Every code the rules find, best first, as Found. Mostly one, often the same code twice."""
    subject_lines = plain_text(subject)
    lines = plain_text(body)
    flat = normal(" ".join(lines))
    found = []
    for how, raw, kind in labelled(lines, subject_lines):
        code = normal(raw)
        if how.startswith("subject") and code not in flat:
            how += "-only"
        found.append(Found(code, kind, how))
    for how, raw, kind in alone(lines):
        found.append(Found(normal(raw), kind, how))
    order = {"subject-after": 0, "subject-before": 0, "subject-use": 0, "body-after": 1, "body-before": 1,
             "body-use": 2, "alone": 2, "subject-after-only": 3, "subject-before-only": 3, "subject-use-only": 3}
    found.sort(key=lambda f: order.get(f.how, 3))
    out, seen = [], set()
    for item in found:
        if (item.code, item.kind) not in seen:
            seen.add((item.code, item.kind))
            out.append(item)
    return out


def find(subject, body):
    """The login code in this mail as Found, or None. A booking PIN is never one."""
    found = candidates(subject, body)
    pins = {item.code for item in found if item.kind == BOOKING}
    logins = [item for item in found if item.kind == LOGIN and item.code not in pins]
    return logins[0] if logins else None


def code(subject, body):
    """The login code as text, or an empty string."""
    found = find(subject, body)
    return found.code if found else ""


# A link in a mail that lets whoever holds it in: a new password, or a sign in with no password at all.
LETS_IN_RE = re.compile(r"(?<![\w-])(?:reset|forgot(?:ten)?|recover\w*|change|choose|create|set|nulstil\w*|gendan\w*|glemt|skift|vælg|opret)(?:\s+[\w'’]+){0,4}?\s+(?:password|passcode|adgangskode\w*|kodeord\w*)(?![\w-])"
                        r"|(?<![\w-])(?:password|adgangskode|kodeord)\s*-?\s*(?:reset|recovery|nulstilling)(?![\w-])"
                        r"|(?<![\w-])(?:magic|sign[- ]?in|log[- ]?in|login|one[- ]?time)[- ]?(?:link|url)(?![\w-])|(?<![\w-])(?:click|tap|klik|tryk)\b[^.\n]{0,40}\b(?:to|for at) (?:sign|log)(?:ge)?[- ]?(?:in|ind|på)(?![\w-])", re.I)
LINK_RE = re.compile(r"https?://|<a\s", re.I)


KEY_LINK_RE = re.compile(r"[?&#/](?:[\w-]*(?:token|magic|reset|recover|verif|confirm|sign-?in|log-?in|auth|activat|otp|invit|passw|session|secret|ticket|nonce)[\w-]*|key|code|sig|hash|t)(?:[=/?&#]|$)"
                         r"|[=/][\w-]*(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[\w-]{20,}", re.I)
WHOLE_LINK_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+|(?<![\w@.-])(?:[\w-]+\.)+[a-z]{2,}/[^\s<>\"')\]]+|(?<!\S)[?&][\w-]+=[^\s<>\"')\]]+", re.I)
PREFIXED_RE = re.compile(r"(?<![\w-])[A-Z]{1,3}-\d{4,8}(?![\w-])")
AROUND_RE = re.compile(rf"(?:{LABEL})", re.I)


# A mail that says here is your code, also when no code is found in it: find() is there to tell him one it is sure of, and what
# it misses would be handed over.
TALKS_OF_ONE_RE = re.compile(r"(?<![\w-])(?:(?:log[- ]?in|sign[- ]?in|verification|security|authentication|authenticator|one[- ]?time|2fa|two[- ]factor|confirmation|temporary|access|engangs|bekræftelses|login|sikkerheds|adgangs)"
                             r"[- ]?(?:code|kode|number|nummer|pin|passcode|password|phrase)|(?:your|din) (?:code|kode|pin|passcode|otp))\s*(?:is\b|er\b|:|below|nedenfor|here\b)", re.I)


def lets_in(subject, body=""):
    """Whether this mail is there to let somebody in: it holds a login code, or its subject speaks of a new password or a
    link to sign in with."""
    subject = str(subject or "")
    text = " ".join(plain_text(subject) + plain_text(body or ""))
    said = any(not SALE_RE.search(text[max(0, found.start() - 120):found.end() + 120]) and not (BOOKING_RE.search(text) and not LOGIN_LABEL_RE.search(found[0])) for found in TALKS_OF_ONE_RE.finditer(text))
    return bool(said or find(subject, body or "") or LETS_IN_RE.search(subject) or PREFIXED_RE.search(subject) and AROUND_RE.search(subject))


def shut(body):
    """The text of a mail with every link taken out that could let somebody in. When the mail speaks of a new password or of
    signing in by a link, that is all of them."""
    body = str(body or "")
    every = LETS_IN_RE.search(body)
    return WHOLE_LINK_RE.sub(lambda found: "(a link, left out)" if every or KEY_LINK_RE.search(found[0]) else found[0], body)


def hidden(message):
    """What the brain reads of a stored message: a code the hub told him stands on his card, and is no word of any turn."""
    text = str(message["text"] or "")
    for block in (message["meta"] or {}).get("objects") or [] if isinstance(message["meta"], dict) else []:
        code_told = str(block.get("code") or "") if isinstance(block, dict) and block.get("kind") != "code" else ""
        if code_told:
            spaced = r"[\s-]*".join(map(re.escape, normal(code_told) or code_told))
            text = re.sub(rf"(?<!\w){spaced}(?!\w)", "(left out)", text, flags=re.I)
    return text


def booking_pin(subject, body):
    """A booking or door PIN in this mail, or an empty string."""
    for item in candidates(subject, body):
        if item.kind == BOOKING:
            return item.code
    return ""


# A code a summary claims: one token with a digit right after a code word ("code 96", "code is 4821", "kode: 48 21"
# is two tokens, so only the first goes), or right before "is your code". Never a number with a unit after it.
SUMMARY_TOKEN = r"(?<![\w-])(?=[\w-]*\d)[\w-]{2,12}(?![\w-])(?!\s+(?:min\w*|sec\w*|hours?|timer|days?|dage|devices?|times?)\b)"
SUMMARY_AFTER_RE = re.compile(rf"(?<![\w-])(?:{LABEL})(?![\w])(\s*(?:is|er)?\s*:?\s*)({SUMMARY_TOKEN})", re.I)
SUMMARY_BEFORE_RE = re.compile(rf"({SUMMARY_TOKEN})(\s+(?:is|er)\s+(?:your|din|dit|the)\b[^\n.,;]{{0,30}}?(?<![\w-])(?:{LABEL})(?![\w]))",
                               re.I)


def scrub(summary, told=""):
    """A sorter's summary with any code it claims taken out, unless the detector found that same code. "Shop
    verification code 96" becomes "Shop verification code". Everything else in the summary stays as it was."""
    text = str(summary or "")
    keep = normal(told)

    def after(found):
        if keep and normal(found.group(2)) == keep:
            return found.group(0)
        return found.group(0)[:found.start(1) - found.start()]

    def before(found):
        if keep and normal(found.group(1)) == keep:
            return found.group(0)
        return "That" + found.group(2) if found.start() == 0 else "that" + found.group(2)

    text = SUMMARY_BEFORE_RE.sub(before, SUMMARY_AFTER_RE.sub(after, text))
    return " ".join(text.split()).replace(" ,", ",").replace(" .", ".")

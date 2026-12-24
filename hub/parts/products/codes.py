"""What a scanned text says: the product number (GTIN) in it, or why there is none.

A scan is untrusted. The text is only searched for a number whose check digit is right; a link in it is never opened."""

import re
from urllib.parse import unquote, urlsplit

MAX_TEXT = 4096
FOUND, NONE, WRONG = "found", "none", "wrong"
LINEAR = ("ean13", "ean8", "upc_a", "upc_e")
LENGTHS = (8, 12, 13, 14)
OWN_13 = ("02", "04", "2")
OWN_8 = ("0", "2")


def check_digit(body):
    """The last digit of a GTIN, from the digits before it."""
    total = sum(int(digit) * (3 if place % 2 == 0 else 1) for place, digit in enumerate(reversed(body)))
    return str(-total % 10)


def valid(digits):
    return bool(re.fullmatch(r"[0-9]+", digits)) and len(digits) in LENGTHS and digits.strip("0") != "" and check_digit(digits[:-1]) == digits[-1]


def expand_upc_e(digits):
    """The UPC-A behind the 8 digits under a UPC-E, or None when they are not one."""
    if not re.fullmatch(r"[01][0-9]{7}", digits):
        return None
    system, body, check = digits[0], digits[1:7], digits[7]
    last = body[5]
    if last in "012":
        middle = body[:2] + last + "0000" + body[2:5]
    elif last == "3":
        middle = body[:3] + "00000" + body[3:5]
    elif last == "4":
        middle = body[:4] + "00000" + body[4]
    else:
        middle = body[:5] + "0000" + last
    full = system + middle + check
    return full if valid(full) else None


def normal(digits):
    """One way to write a GTIN, whatever symbol it came from: 8, 13 or 14 digits, as the product databases keep it."""
    bare = digits.lstrip("0")
    return bare.zfill(8 if len(bare) <= 8 else 13 if len(bare) <= 13 else 14)


def own(code):
    """Whether a shop made this number up for itself, as on food it weighs and packs. Elsewhere it is another product."""
    return len(code) == 8 and code.startswith(OWN_8) or len(code) == 13 and code.startswith(OWN_13)


def of_digits(digits, kind=""):
    if kind == "upc_e":
        if len(digits) == 6:
            digits = "0" + digits + next((d for d in "0123456789" if expand_upc_e("0" + digits + d)), "x")
        full = expand_upc_e(digits) or (digits if len(digits) != 8 and valid(digits) else None)
        return normal(full) if full else None
    if valid(digits):
        return normal(digits)
    if not kind and len(digits) == 8:
        full = expand_upc_e(digits)
        return normal(full) if full else None
    return None


def of_link(text):
    """The digits after /01/ in a GS1 Digital Link, on any host, or None."""
    try:
        path = urlsplit(text).path
    except ValueError:
        return None
    steps = [unquote(step) for step in path.split("/") if step]
    for key, value in zip(steps, steps[1:]):
        if key in ("01", "gtin") and re.fullmatch(r"[0-9]{8,14}", value):
            return value
    return None


def of_elements(text):
    """The digits of element 01 in a GS1 code that is no link, as "(01)..." or "01...", or None."""
    text = re.sub(r"^\][A-Za-z][0-9]", "", text).lstrip("\x1d")
    found = re.match(r"\(01\)\s*([0-9]{14})(?![0-9])", text) or re.match(r"01([0-9]{14})(?=$|[^0-9]|[0-9]{2})", text)
    return found.group(1) if found else None


def read(text, kind=""):
    """(state, code): FOUND with the code, NONE when the scan holds no product number, WRONG when its check digit is off."""
    text = str(text or "").strip()
    if not text or len(text) > MAX_TEXT:
        return NONE, None
    kind = str(kind or "").strip().lower()
    if re.match(r"[a-z][a-z0-9+.-]*:", text, re.IGNORECASE):
        digits = of_link(text)
        if digits is None:
            return NONE, None
        code = of_digits(digits.zfill(14) if len(digits) not in LENGTHS else digits, "link")
        return (FOUND, code) if code else (WRONG, None)
    digits = re.sub(r"[\s-]", "", text)
    if re.fullmatch(r"[0-9]+", digits) and (len(digits) in LENGTHS or kind == "upc_e"):
        code = of_digits(digits, kind)
        return (FOUND, code) if code else (WRONG, None)
    digits = of_elements(text)
    if digits:
        code = of_digits(digits, "gs1")
        return (FOUND, code) if code else (WRONG, None)
    return (WRONG if kind in LINEAR else NONE), None

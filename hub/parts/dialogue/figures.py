"""Numbers and sums of money in what is said, in digits or in words, in Danish and English."""

import re

SPELLED = {"nul": "0", "en": "1", "et": "1", "to": "2", "tre": "3", "fire": "4", "fem": "5", "seks": "6", "syv": "7", "otte": "8", "ni": "9", "oh": "0",
           "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
TEENS = {word: str(10 + at) for words in ("ti elleve tolv tretten fjorten femten seksten sytten atten nitten", "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen")
         for at, word in enumerate(words.split())}
TENS = {word: 10 * (2 + at) for words in ("tyve tredive fyrre halvtreds tres halvfjerds firs halvfems", "twenty thirty forty fifty sixty seventy eighty ninety")
        for at, word in enumerate(words.split())}
SHARED = {"en", "et", "to", "oh"}
BIG = {"hundrede": 100, "hundred": 100, "tusind": 1000, "tusinde": 1000, "thousand": 1000, "million": 1000000, "millioner": 1000000, "millions": 1000000}
AND = re.compile(r"^(\w+?)og(\w+)$")
APART = re.compile(rf"\b({'|'.join(SPELLED)}) og ({'|'.join(TENS)})\b", re.I)
GLUED = re.compile(rf"\b({'|'.join((*SPELLED, *TEENS))})(hundrede|tusinde?)\b", re.I)
TIME = re.compile(r"(?<![\d.:/])([01]?\d|2[0-4])[:.][0-5]\d(\s?-\s?([01]?\d|2[0-4])[:.][0-5]\d)?(?![.:/]?\d)")
DATE = re.compile(r"(?<![\d./-])(\d{1,2}[./-]\d{1,2}[./-](20)?[2-4]\d|20[2-4]\d-\d\d-\d\d)(?![./-]?\d)")
SOFT, HARD = ",;:.", "?!"
RUN, SPLIT_RUN, TAIL = 5, 7, 3

UNITS = {"kr": "kr", "kroner": "kr", "krone": "kr", "dkk": "kr", "euro": "eur", "euros": "eur", "eur": "eur", "€": "eur", "dollar": "usd", "dollars": "usd", "usd": "usd", "$": "usd",
         "pund": "gbp", "pound": "gbp", "pounds": "gbp", "gbp": "gbp", "£": "gbp"}
PRICE = re.compile(r"\b(koster|pris(en)?|betale[rs]?|depositum|gebyr(et)?|costs?|price|pay|fee|deposit|charge)\b", re.I)
THANKS = re.compile(r"\b(mange )?(tusinde?|million\w*) (tak|thanks)\b|\bthanks a million\b|\ba (thousand|million) thanks\b", re.I)
SUM = re.compile(r"\d[\d.,]*\d|\d|[^\W\d]+|[€$£]|,-")


def only_digits(text):
    return re.sub(r"\D", "", text)


def spoken(word):
    """A number said as one word, as its digits: "to", "twelve", "tyve" and "fireogtredive"."""
    word = word.lower()
    both = AND.match(word)
    if both and both[1] in SPELLED and both[2] in TENS:
        return str(TENS[both[2]] + int(SPELLED[both[1]]))
    return SPELLED.get(word) or TEENS.get(word) or (str(TENS[word]) if word in TENS else word if word.isdecimal() else "")


def joined(text):
    """The text with a number that is several words made one: "fire og tredive" is "fireogtredive" and "femhundrede" is "fem hundrede"."""
    return GLUED.sub(r"\1 \2", APART.sub(r"\1og\2", text))


def runs(text):
    """Rows of numbers right after each other, each as its parts. A comma or a full stop begins a new part, any other word a new row."""
    row, part, english_ten = [], "", False
    tokens = re.findall(r"\w+|[^\w\s]", joined(text))
    for at, token in enumerate(tokens):
        digits = spoken(token)
        if token.lower() in SHARED and not any(one_digit(each) for each in (*tokens[max(at - 1, 0):at], *tokens[at + 1:at + 2])):
            digits = ""
        if digits:
            part = part[:-1] + digits if english_ten and len(digits) == 1 and digits != "0" and not token.isdecimal() else part + digits
        elif token in SOFT:
            row.append(part)
            part = ""
        elif token.isalnum() or token in HARD or "_" in token:
            yield [each for each in (*row, part) if each]
            row, part = [], ""
        english_ten = token.lower() in TENS and token.lower().endswith("ty") if digits else english_ten and token == "-"
    yield [each for each in (*row, part) if each]


def one_digit(token):
    return token.lower() in SPELLED and token.lower() not in SHARED


def numbers(text, times=True):
    """The long numbers in a text, however they are written or said. Without `times` the clock and the dates of these years are left out."""
    if not times:
        text = TIME.sub(" then ", DATE.sub(" then ", text))
    found = set()
    for row in runs(re.sub(r"(?<=\d)[./](?=\d)", " ", text)):
        found.update(each for each in row if len(each) >= RUN)
        if len(row) > 1 and len("".join(row)) >= SPLIT_RUN:
            found.add("".join(row))
    return found


def digits_in(text):
    """All the numbers in a text in a row, short ones too."""
    return "".join(part for row in runs(text) for part in row)


def ends_in_number(text):
    """Whether these words stop in what may be the middle of a long number."""
    row = list(runs(TIME.sub(" then ", text)))[-1]
    return len("".join(row)) >= TAIL


def value(tokens):
    """What the words of one number come to, or None: "to hundrede og halvtreds" is 250."""
    total = held = 0
    for token in tokens:
        word = token.lower()
        if word in ("og", "and"):
            continue
        if word in BIG:
            held = (held or 1) * BIG[word]
            if BIG[word] >= 1000:
                total, held = total + held, 0
        elif word == "a":
            held = 1
        elif re.fullmatch(r"\d[\d.,]*", word):
            held += int(only_digits(re.sub(r"[.,]\d{1,2}$", "", word)) or 0)
        elif spoken(word):
            held += int(spoken(word))
        else:
            return None
    return total + held


def counts(token):
    return bool(token[0].isdecimal() or token.lower() in BIG or spoken(token))


def amounts(text):
    """The sums of money in a text, as (how much, of what). A sum that cannot be read is None, and one whose money is not named is of ""."""
    tokens = SUM.findall(TIME.sub(" then ", DATE.sub(" then ", joined(THANKS.sub(" ", text)))))
    found, at = [], 0
    priced = bool(PRICE.search(text))
    while at < len(tokens):
        if not counts(tokens[at]):
            if tokens[at].lower() in UNITS and tokens[at] not in "€$£" and not (at + 1 < len(tokens) and tokens[at + 1][0].isdecimal()):
                found.append((None, UNITS[tokens[at].lower()]))
            at += 1
            continue
        start = at
        while at < len(tokens) and (counts(tokens[at]) or tokens[at].lower() in ("og", "and") and at + 1 < len(tokens) and counts(tokens[at + 1])):
            at += 1
        number = tokens[start:at]
        after = tokens[at].lower() if at < len(tokens) else ""
        before = tokens[start - 1].lower() if start else ""
        unit = UNITS.get(after) or ("kr" if after == ",-" else UNITS.get(before, ""))
        if after in UNITS or after == ",-":
            at += 1
        if unit or any(each.lower() in BIG for each in number) or priced and any(each[0].isdecimal() and value([each]) >= 20 for each in number):
            found.append((value(number), unit))
    return found

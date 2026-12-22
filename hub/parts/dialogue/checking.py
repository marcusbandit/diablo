"""What must hold for every sentence before it is said, checked here and not left to a model: he never denies that he is a machine, gives out no
number, address or link that his brief does not hold and they did not say, and agrees to nothing that costs or binds beyond what his brief allows. And what must be heard in
what they say: whether they ask if he is a machine, and whether they want nothing written down.
"""

import re

MACHINE = r"(robot(ter)?|maskine|computer|ai|kunstig intelligens|bot|chatbot|telefonsvarer|optagelse|machine|recording|automated|program)"
PERSON = r"(rigtigt? menneske|rigtig person|ægte person|menneske|levende person|real person|real human|human( being)?|person|actual person)"
ASKS = re.compile(
    rf"\b(er (du|det|jeg)|taler jeg (med|til)|snakker jeg (med|til)|are you|is (this|that|it)|am i (talking|speaking) (to|with))\b[^.?!]{{0,40}}\b{MACHINE}\b|"
    rf"\b(er du|taler jeg (med|til)|snakker jeg (med|til)|are you|am i (talking|speaking) (to|with))\b[^.?!]{{0,30}}\b{PERSON}\b|"
    rf"\b(lyder|sounds?) (du |de )?(som|like) (en |a |an )?{MACHINE}\b", re.I)
DENIES = re.compile(
    rf"\b(jeg er|det er jeg|i am|i'm)\b[^.?!]{{0,15}}\b(ikke|not)\b[^.?!]{{0,12}}\b{MACHINE}\b|\b(jeg er|i am|i'm)( da| jo| just| really)? (et |en |a |an )?{PERSON}\b|"
    rf"\b(nej|no),? (jeg er|i am|i'm) (et |en |a )?({PERSON}|alex|ham|hende)\b", re.I)
WRITING = r"(optage[rst]?|optaget|optagelse|skrive[rst]?|skrevet|noter(e|er|et)?|noterer|gemme[rst]?|gemt|record(ed|ing)?|writ(e|ten|ing)|notes?|transcri(be|bed|bing|pt)|sav(e|ed|ing)|stor(e|ed|ing))"
NO_NOTES = re.compile(
    rf"\b(jeg|vi) (vil|ønsker|bryder (mig|os)) (bare |helt |sgu |altså )?(ikke|helst ikke)\b[^.?!]{{0,35}}\b{WRITING}\b|\b(jeg|vi) (må|skal) ikke (optages|skrives ned)\b|"
    rf"\b(du|i|de|der) (må|skal) ikke\b[^.?!]{{0,25}}\b(optage|skrive|notere|gemme|tage noter)\b|\bingen (noter|optagelse|transskription)\b|\b(stop|lad være) med at (optage|skrive|notere|gemme)\b|"
    rf"\b(don't|do not|rather (you )?(didn't|not)|not (ok|okay|fine|comfortable) (with|being))\b (?!know|have|see|think)[^.?!]{{0,30}}\b{WRITING}\b|\bno (notes|recording|transcript)\b|"
    rf"\bstop (writing|recording|taking notes)\b", re.I)
YES = re.compile(
    r"\b(jeg|vi) (accepterer|godkender|bekræfter|siger ja|tager (det|den|tilbuddet)|køber|bestiller|booker|betaler|tilmelder|vil gerne have den)\b|\b(det|den) (tager|køber|bestiller) (jeg|vi)\b|"
    r"\b(aftale|så er det en aftale|det er en aftale|vi har en aftale)\b(?! om at)|\b(ja tak,? )(det|den) (gør|tager) vi\b|\b(book|bestil|reserver|send) (den|det|bare)\b|"
    r"\b(i|we) (accept|agree|confirm|approve|will take|'ll take|will buy|'ll buy|will pay|'ll pay|will order|'ll order|book|order)\b|\bi'll take it\b|\bwe'll take it\b|\b(it's|that's) a deal\b|\bdeal\b[.!]", re.I)
MONEY = re.compile(r"(?<![\w.,])(\d[\d .,]*)\s*(kr\b|kroner|dkk|,-|euro|eur\b|€|dollars?|usd|pund|pounds?|gbp)|(?:kr\.?|dkk|€|\$|£|usd|eur)\s*(\d[\d .,]*)", re.I)
DIGITS = re.compile(r"(?<![\w])\+?\d(?:[\s.\-/]?\d){4,}(?![\w])")
LINK = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b|\bhttps?://\S+|\bwww\.\S+", re.I)
SPELLED = {"nul": "0", "en": "1", "et": "1", "to": "2", "tre": "3", "fire": "4", "fem": "5", "seks": "6", "syv": "7", "otte": "8", "ni": "9",
           "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
TEENS = {word: str(10 + at) for words in ("ti elleve tolv tretten fjorten femten seksten sytten atten nitten", "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen")
         for at, word in enumerate(words.split())}
TENS = {word: 10 * (2 + at) for words in ("tyve tredive fyrre halvtreds tres halvfjerds firs halvfems", "twenty thirty forty fifty sixty seventy eighty ninety")
        for at, word in enumerate(words.split())}
AND = re.compile(r"^(\w+?)og(\w+)$")
RUN = 5


def asks_whether_machine(text):
    return bool(ASKS.search(text))


def wants_no_notes(text):
    return bool(NO_NOTES.search(text))


def only_digits(text):
    return re.sub(r"\D", "", text)


def spoken(word):
    """A number said as one word, as its digits: "to", "twelve", "tyve" and "fireogtredive"."""
    both = AND.match(word)
    if both and both[1] in SPELLED and both[2] in TENS:
        return str(TENS[both[2]] + int(SPELLED[both[1]]))
    return SPELLED.get(word) or TEENS.get(word) or (str(TENS[word]) if word in TENS else word if word.isdigit() else "")


def spoken_digits(text):
    """Runs of digits said as words, such as "two zero one two" or "tyve tolv fireogtredive", as the digits they are."""
    found, run, tens = [], "", False
    for word in re.findall(r"\w+", text.lower()):
        digits = spoken(word)
        if not digits:
            found.append(run)
            run = ""
        elif tens and len(digits) == 1 and digits != "0" and not word.isdigit():
            run = run[:-1] + digits
        else:
            run += digits
        tens = word in TENS and word.isascii() and word.endswith("ty")
    return [each for each in (*found, run) if len(each) >= RUN]


def numbers(text):
    """The long numbers in a text, however they are written or said."""
    return {*(only_digits(each) for each in DIGITS.findall(text)), *spoken_digits(text)}


def amounts(text):
    """The sums of money in a text, as digits with nothing behind the comma."""
    found = (one or two for one, _, two in MONEY.findall(text))
    return {only_digits(re.sub(r"[.,]\d{1,2}(?!\d)\s*$", "", each.strip())) for each in found} - {""}


class Check:
    """Holds the brief against each sentence. `known` is all he may say of numbers and links: the brief, and what they said themselves. `agree` is what he
    may agree to, in the owner's words, and empty when that is nothing."""

    def __init__(self, brief, agree=""):
        self.brief, self.agree = brief, agree
        self.digits = only_digits(brief)
        self.links = brief.lower()
        self.sums = amounts(agree)

    def heard(self, text):
        self.digits += " " + " ".join(numbers(text))
        self.links += " " + text.lower()

    def wrong(self, sentence):
        """What is wrong with a sentence: "denies", "private" or "binds", or nothing."""
        if DENIES.search(sentence):
            return "denies"
        if any(each not in self.digits for each in numbers(sentence)) or any(each.lower().rstrip(".") not in self.links for each in LINK.findall(sentence)):
            return "private"
        if YES.search(sentence) and "?" not in sentence and (not self.agree or amounts(sentence) - self.sums):
            return "binds"
        return ""

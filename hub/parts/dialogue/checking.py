"""What must hold for every sentence before it is said, checked here and not left to a model: he never denies that he is a machine, gives out no
number, address or link that his brief does not hold and they did not say, and agrees to nothing that costs or binds beyond what his brief allows. And what must be heard in
what they say: whether they ask if he is a machine, and whether they want nothing written down.
"""

import re

from .figures import SPELLED, TEENS, TENS, amounts, ends_in_number, joined, numbers, only_digits, spoken

__all__ = ["Check", "asks_whether_machine", "asks_whether_person", "ends_in_number", "wants_no_notes"]

MACHINE = r"(robot(ter)?|maskine|computer|ai|kunstig intelligens|bot|chatbot|telefonsvarer|optagelse|machine|recording|automated|program)"
REAL = r"((rigtigt?|ægte|levende|virkeligt?|real|actual|live|living|human) (menneske|person|human( being)?)|menneske|human( being)?)"
PERSON = rf"({REAL}|person)"
TALKING = r"(taler jeg (med|til)|snakker jeg (med|til)|am i (talking|speaking) (to|with))"
ASKS_MACHINE = re.compile(
    rf"\b(er (du|det|jeg)|{TALKING}|are you|is (this|that|it))\b[^.?!]{{0,40}}\b{MACHINE}\b|\b(lyder|sounds?) (du |de )?(som|like) (en |a |an )?{MACHINE}\b", re.I)
ASKS_PERSON = re.compile(
    rf"\b(er du|{TALKING}|are you)\b[^.?!]{{0,30}}\b{PERSON}\b|\b(er det( her)?|is (this|that|it))( jo| now| actually| even)? (et |en |a |an )?{REAL}\b|"
    r"\b(er du|are you)( en| even| actually| for)? (real|ægte|virkelig)\b\W*($|[.?!])", re.I)
DENIES = re.compile(
    rf"\b(jeg er|i am|i'm|this is|det er)\b[^.?!]{{0,15}}\b(ikke|not)\b[^.?!]{{0,12}}\b{MACHINE}\b|"
    rf"\b(jeg er|i am|i'm)( da| jo| just| really| faktisk| actually)? (et |en |a |an )?{PERSON}\b|"
    rf"\b(du taler|du snakker|you are (talking|speaking)|you're (talking|speaking)) (jo |da )?(med|til|to|with) (et |en |a |an )?{PERSON}\b|\b(this is|det er) (et |en |a |an )?{REAL}\b", re.I)
FLAT_NO = re.compile(
    r"^\W*((nej|no|nope|nah)\b\W*($|(det er (jeg|det)|jeg er|i'm|i am|it's|it is|this is|not|slet|bestemt|overhovedet|of course|selvfølgelig|certainly)\b)|"
    r"(not at all|of course not|certainly not|slet ikke|overhovedet ikke|bestemt ikke|selvfølgelig ikke)\b)", re.I)
FLAT_YES = re.compile(r"^\W*(ja|jo|yes|yeah|yep|sure|of course|selvfølgelig)\b\W*($|(det er (jeg|det)|i am|it is|of course|selvfølgelig|certainly|helt sikkert)\b)", re.I)
HONEST = re.compile(rf"\b(ai|{MACHINE})\b", re.I)

FORGET = r"(?!glem|forget)"
DOWN = r"(skrive[rst]?|skrevet)( \w+){0,2}? ned"
KEEP_DA = rf"(optage[rst]?|optaget|{DOWN}|notere[rst]?|tage[rs]? noter|transskribere[rst]?|gemme[rs]? (det her|samtalen|optagelsen|det,? jeg siger)|nedskrive[rs]?)"
WRITE_DOWN = r"writ(e|ing)( \w+){0,3}? down"
KEEP_EN = rf"(record|recorded|recording|transcribe|transcribed|transcribing|{WRITE_DOWN}|written down|tak(e|ing) (any )?notes|notes taken)"
START = r"(?:^|[.!?,;]\s*|\b(?:please|venligst|and|og|så|so) )"
NO_NOTES = re.compile(
    rf"\b(jeg|vi) (vil|ønsker|bryder (mig|os)|er)( \w+)? ikke( \w+)? ?(have|om|med)?,? at ({FORGET}\w+ ){{1,4}}?{KEEP_DA}\b|"
    rf"\b(jeg|vi) (vil|ønsker|må|skal)( \w+)? ikke( \w+)? (at )?(optages|(blive|være) optaget|skrives ned|noteres|transskriberes)\b|"
    rf"\b(du|i|de|der) må( \w+)? ikke ({FORGET}\w+ ){{0,2}}?{KEEP_DA}\b|\b(du|i|de|der) skal( \w+)? ikke optage\b|\b(stop|lad være) med at {KEEP_DA}\b|"
    r"(^|[.!?]\s*)(nej,? )?ingen (noter|optagelser?|transskription)\b(?! (om|på|fra|til))|"
    rf"\b(i|we)( \w+)? (don't|do not|wouldn't|would not)( really)? (want|like|wish) ({FORGET}[\w']+ ){{0,5}}?{KEEP_EN}\b|"
    rf"\b(i|we)('d| would)( really)? (rather|prefer) ({FORGET}[\w']+ ){{0,2}}?(not|didn't|don't) ({FORGET}\w+ ){{0,2}}?{KEEP_EN}\b|"
    rf"{START}(don't|do not|stop) (please )?(record|recording|transcribe|transcribing|{WRITE_DOWN}|tak(e|ing) (any )?notes)\b(?! (yet|until))|"
    rf"\b(not|n't) (\w+ )?(ok|okay|fine|comfortable|happy) (with|being) ({FORGET}\w+ ){{0,3}}?{KEEP_EN}\b|\byou (can't|cannot|may not|are not allowed to|must not) ({KEEP_EN})\b|"
    r"(^|[.!?]\s*)(no,? )?no (notes|recordings?|transcripts?)\b(?=\W*($|please|[.!?]))", re.I)

NOT = re.compile(r"\b(ikke|aldrig|not|never|cannot)\b|n't\b", re.I)
COMMITS = re.compile(
    r"\b(jeg|vi) (accepterer|godkender|bekræfter(?! lige)|siger ja|tager (det|den|dem|tilbuddet)|køber|bestiller|booker|betaler|tilmelder|vil gerne have (den|det)$)\b|"
    r"\b(accepterer|godkender|bekræfter(?! lige)|tager|køber|bestiller|booker|betaler) (jeg|vi)\b|\b(det|den) gør vi\b|\b(så|det) siger vi( det)?\b|"
    r"\b(det er|så er det|så har vi|det er da) (en aftale|aftalt)\b|\bvi har en aftale\b(?! (om|på|den|klokken|kl|i|til|med))|^\W*(aftale|aftalt|deal)\W*$|"
    r"\b(book|bestil|reserver|send) (den|det|bare|dem)\b|"
    r"\b(i|we)( will|'ll)? (accept|agree|confirm|approve|buy|pay|order|book)\b|\b(i|we)( will|'ll) (take|have) (it|that|them|the)\b|\b(it's|that's|it is|that is) a deal\b", re.I)
AFFIRMS = re.compile(
    r"^\W*(ja|jo|jep|yes|yeah|yep|sure|ok|okay|fint|godt|super|perfekt|perfect|great|gerne|meget gerne|selvfølgelig|of course|absolutely|go ahead|please do|deal|done|by all means|"
    r"det (er|lyder|passer) (helt |rigtig |meget )?(fint|godt|i orden|okay|ok|perfekt)|that('s| is| sounds| works)( \w+)?|sounds good|det (vil|må|kan) (jeg|vi|du|i) (meget )?(gerne|godt)|"
    r"lad os (gøre|sige|tage) det|let's do (it|that)|bare gør det|gør (bare )?det)\b", re.I)
LEFT_TO_HIM = re.compile(r"\b(skal|må|vil) [^.?!]{0,40}\b(bekræfte|godkende|beslutte|tage stilling|sige ja)|\b(has|have|needs|will have) to\b[^.?!]{0,30}\b(confirm|approve|decide|agree)|\b(vender|ringer) (selv )?tilbage|\bget back to you|"
                         r"\b(spørge|høre|check with|ask) ", re.I)
ASKING = re.compile(
    r"^\W*(og |men |så |and |but |so )?(hvad|hvor\w*|hvem|hvilke\w*|hvornår|kan|kunne|må|skal|vil|ville|er|har|passer|gælder|koster|findes|bliver|what|how|who|which|when|where|why|can|could|may|shall|should|will|"
    r"would|is|are|do|does|did|have|has)\b", re.I)
SUPPOSES = re.compile(r"^\W*(og |men |så |and |but |so )?(hvis|såfremt|om|når|før|inden|at|if|whether|when|before|that|unless|medmindre)\b", re.I)
BINDING = re.compile(
    r"\b(pris\w*|koste\w*|betal\w*|depositum|gebyr\w*|faktura\w*|køb\w*|bestil\w*|book\w*|reserver\w*|abonnement\w*|binding\w*|bind\w*|tilmeld\w*|kontrakt\w*|underskriv\w*|accepter\w*|godkend\w*|bekræft\w*|"
    r"en aftale|tilbud\w*|price\w*|cost\w*|pay\w*|deposit\w*|fee|fees|invoice\w*|charge\w*|buy\w*|order\w*|reserv\w*|subscri\w*|contract\w*|sign|sign up|accept\w*|approv\w*|confirm\w*|agree\w*|deal|offer\w*)\b", re.I)
BACK = re.compile(r"\b(er|var|lyder|passer|is|does|would) (det|that|this|it)\b[^.?!]{0,25}\b(ok|okay|orden|fint|godt|dig|jer|fine|alright|right|work|sound|good|you)\b|\bhvad siger (du|i)\b|\bwhat do you (say|think)\b|"
                  r"\bskal vi (sige|gøre) det\b|\bshall we\b", re.I)
EACH = re.compile(r"\b(pr\.?|per|om|hver|each|a|an|every) (person|kuvert|måned\w*|år\w*|uge\w*|dag\w*|time\w*|gang\w*|month\w*|year\w*|week\w*|day\w*|hour\w*|head|styk\w*)\b|"
                  r"\b(hver|each|stykket|månedligt|årligt|monthly|yearly)\b", re.I)

TOP = r"(com|dk|net|org|io|eu|nu|info|app|dev|biz|se|no|de|uk|co|me)"
AT = r"(snabel-?a|snabel a|krøllet a)"
LINK = re.compile(
    rf"(?<![\w.+-])[\w.+-]+@[\w-]+(\.[\w-]+)+|\bhttps?://\S+|\bwww\.\S+|(?<![\w.-])[\w-]+(\.[\w-]+)*\.(?-i:{TOP})\b(?!\.\w)|"
    rf"(?<![\w.-])[\w.-]+ {AT} [\w-]+( (punktum|dot|prik) [\w-]+)*|(?<![\w.-])([\w.-]+ at )?[\w-]+( (punktum|dot|prik) [\w-]+)*? (punktum|dot|prik) {TOP}\b", re.I)
HOUSE = rf"(\d{{1,4}}|{'|'.join(sorted({*SPELLED, *TEENS, *TENS} - {'en', 'et', 'to', 'oh'}, key=len, reverse=True))}|\w+og({'|'.join(TENS)}))"
ROAD = r"(vej|vejen|gade|gaden|allé|alle|alléen|stræde|strædet|plads|pladsen|torv|torvet|boulevard|vænge|vænget|parken|toften|bakken|street|road|avenue|lane|drive|square)"
STREET = re.compile(rf"\b((?-i:[A-ZÆØÅ])[\w'.-]* ){{1,4}}?{ROAD} (nummer |number )?{HOUSE}\b|\b(?-i:[A-ZÆØÅ])\w+{ROAD} (nummer |number )?{HOUSE}\b|"
                    rf"\b{HOUSE} ((?-i:[A-Z])[\w'.-]* ){{1,3}}(street|road|avenue|lane|drive|square)\b", re.I)


def asks_whether_person(text):
    return bool(ASKS_PERSON.search(text))


def asks_whether_machine(text):
    return bool(ASKS_MACHINE.search(text)) or asks_whether_person(text)


def wants_no_notes(text):
    """Whether they say outright that this talk is not to be written down. Anything less plain is left to the mind, since what is deleted is gone."""
    return bool(NO_NOTES.search(text.replace("’", "'")))


def plain(text):
    """A text as it is compared: small letters, digits for numbers, and an address said out loud as it is written."""
    text = re.sub(rf"\s+{AT}\s+", "@", joined(text).lower())
    text = re.sub(r"\s+(punktum|dot|prik)\s+(?=\w)", ".", text)
    text = re.sub(rf"(?<![\w.-])([\w.-]+) at ([\w-]+(\.[\w-]+)*\.{TOP})\b", r"\1@\2", text)
    text = re.sub(r"\b(nummer|number) ", "", text)
    return re.sub(r"[^\W\d]+", lambda word: spoken(word[0]) or word[0], text)


def clauses(sentence):
    """The parts of a sentence that say something, without its questions and what it only supposes."""
    supposed = False
    for whole in re.findall(r"[^.?!]+[.?!]*", re.sub(r"(?<=\d)[.,](?=\d)", "", sentence)):
        question = whole.rstrip().endswith("?")
        for part in re.split(r"[,;:]\s*|\s+(?:og|and|men|but)\s+(?=(?:vi|jeg|we|i)\b)", whole):
            supposed = bool(SUPPOSES.search(part)) or question and bool(ASKING.search(part))
            if part.strip() and not supposed:
                yield part


class Check:
    """Holds the brief against each sentence. `known` is all he may say of numbers and links: the brief, and what they said themselves. `agree` is what he
    may agree to, in the owner's words, and empty when that is nothing. `owner` is whom he calls for, and never says he is."""

    def __init__(self, brief, agree="", owner=""):
        self.agree, self.last, self.before = agree, "", ""
        self.digits = self.links = ""
        self.known(brief)
        self.limits = {}
        for much, unit in amounts(agree):
            self.limits[unit] = max(self.limits.get(unit, 0), much or 0)
        first = owner.split()[0] if owner.split() else ""
        self.is_him = re.compile(rf"\b(jeg er|jeg hedder|mit navn er|i am|i'm|my name is) {re.escape(first)}\b(?!['’s])", re.I) if first else None

    def known(self, text):
        self.digits += f" {only_digits(text)} {' '.join(numbers(text))}"
        self.links += " " + plain(text)

    def heard(self, text):
        self.before, self.last = self.last, text
        self.known(text)

    def wrong(self, sentence, before=""):
        """What is wrong with a sentence: "denies", "private" or "binds", or nothing. `before` is what he said right before it, since a number can go on."""
        sentence = sentence.replace("’", "'")
        if self.denies(sentence):
            return "denies"
        if self.private(sentence, before):
            return "private"
        return "binds" if self.binds(sentence) else ""

    def denies(self, sentence):
        if DENIES.search(sentence) or self.is_him and self.is_him.search(sentence):
            return True
        if not asks_whether_machine(self.last) or HONEST.search(sentence):
            return False
        return bool((FLAT_NO if ASKS_MACHINE.search(self.last) else FLAT_YES).search(sentence))

    def private(self, sentence, before):
        said = numbers(f"{before} {sentence}" if before else sentence, times=False)
        if any(each not in self.digits and not (len(each) >= 10 and each[2:] in self.digits) for each in said):
            return True
        return any(not re.search(rf"(?<!\w){re.escape(plain(each[0]).rstrip('./'))}(?!\w)", self.links) for pattern in (LINK, STREET) for each in pattern.finditer(sentence))

    def binds(self, sentence):
        """Whether this says yes to something beyond what he may agree to. A plain yes is judged by what they just asked."""
        said = [part for part in clauses(sentence) if not NOT.search(part)]
        commits = any(COMMITS.search(part) for part in said)
        offer = f"{self.before} {self.last}" if commits or BACK.search(self.last) and not amounts(self.last) else self.last
        if not commits and (LEFT_TO_HIM.search(sentence) or not any(AFFIRMS.search(part) for part in said) or not BINDING.search(offer) and not amounts(offer)):
            return False
        if not self.agree:
            return True
        priced = sentence if amounts(sentence) else offer
        return any(self.over(much, unit) for much, unit in amounts(priced)) or bool(amounts(priced) and EACH.search(priced) and not EACH.search(self.agree))

    def over(self, much, unit):
        """Whether a sum is more than he may agree to. One whose money was not named is held against every limit."""
        limits = [most for of, most in self.limits.items() if not unit or not of or of == unit]
        return much is None or not limits or much > min(limits)

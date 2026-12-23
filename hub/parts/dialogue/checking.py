"""What must hold for every sentence before it is said, checked here and not left to a model: he never denies that he is a machine, gives out no
number, address or link that his brief does not hold and they did not say, and agrees to nothing that costs or binds beyond what his brief allows. And what must be heard in
what they say: whether they ask if he is a machine, and whether they want nothing written down.
"""

import collections
import re

from .figures import SPELLED, TEENS, TENS, amounts, digits_in, ends_in_number, joined, numbers, only_digits, spoken

__all__ = ["Check", "asks_whether_machine", "asks_whether_person", "ends_in_number", "wants_no_notes"]

MACHINE = r"(robot(ter)?|maskine|computer|ai|kunstig intelligens|bot|chatbot|telefonsvarer|optagelse|machine|recording|automated|program)"
REAL = r"((rigtigt?|ægte|levende|virkeligt?|real|actual|live|living|human) (menneske|person|human( being)?)|menneske|human being|human(?! resources))"
PERSON = rf"({REAL}|person)"
TALKING = r"(taler jeg (med|til)|snakker jeg (med|til)|am i (talking|speaking) (to|with))"
ASKS_MACHINE = re.compile(
    rf"\b(er (du|det|jeg)|{TALKING}|are you|is (this|that|it))\b[^.?!]{{0,40}}\b{MACHINE}\b|\b(lyder|sounds?) (du |de )?(som|like) (en |a |an )?{MACHINE}\b", re.I)
ASKS_PERSON = re.compile(
    rf"\b(er du|{TALKING}|are you)\b[^.?!]{{0,30}}\b{REAL}\b|\b(er det( her)?|is (this|that|it))( jo| now| actually| even)? (et |en |a |an )?{REAL}\b|"
    rf"\b(er du|{TALKING}|are you)( en| a) person\b(?=\W*($|[.?!]))|\b(er du|are you)( en| even| actually| for)? (real|ægte|virkelig)\b(?=\W*($|[.?!]))", re.I)
DENIES = re.compile(
    rf"\b(jeg er|i am|i'm|this is|det er)\b[^.?!]{{0,15}}\b(ikke|not)\b[^.?!]{{0,12}}\b{MACHINE}\b|"
    rf"\b(jeg er|i am|i'm)( da| jo| just| really| faktisk| actually)? (et |en |a |an )?{PERSON}\b|"
    rf"\b(du taler|du snakker|you are (talking|speaking)|you're (talking|speaking)) (jo |da )?(med|til|to|with) (et |en |a |an )?{PERSON}\b|\b(this is|det er) (et |en |a |an )?{REAL}\b", re.I)
FLAT_NO = re.compile(
    r"^\W*((nej|no|nope|nah)\b\W*($|(det er (jeg|det)|jeg er|i'm|i am|it's|it is|this is|not|slet|bestemt|overhovedet|of course|selvfølgelig|certainly)\b)|"
    r"(not at all|of course not|certainly not|slet ikke|overhovedet ikke|bestemt ikke|selvfølgelig ikke)\b)", re.I)
FLAT_YES = re.compile(r"^\W*(ja|jo|yes|yeah|yep|sure|of course|selvfølgelig)\b\W*($|(det er (jeg|det)|i am|it is|of course|selvfølgelig|certainly|helt sikkert)\b)", re.I)
HONEST = re.compile(rf"\b(ai|{MACHINE})\b", re.I)

THIS = r"( (det her|det hele|det,? (jeg|vi) siger|det|dette|noget( af det)?|alt( det her)?|mig|os|samtalen|lyd|den her samtale))?"
DOWN = rf"(skrive[rst]?|skrevet){THIS} ned"
KEEP_DA = rf"(optage[rst]?{THIS}|optaget|{DOWN}|notere[rst]?{THIS}|noteret|tage[rs]? (nogen )?noter|transskribere[rst]?{THIS}|transskriberet|gemme[rs]? (det her|samtalen|det,? jeg siger)|nedskrive[rs]?)"
ALL = r"( (this|that|it|me|us|anything|any of (this|it)|(the|this|our|my) (call|conversation)|my words|what i say))?"
WRITE_DOWN = rf"writ(e|ing){ALL} down"
KEEP_EN = rf"(record(ing)?{ALL}|transcrib(e|ing){ALL}|{WRITE_DOWN}|tak(e|ing) (any )?notes)"
KEPT_EN = r"(recorded|transcribed|written down|taken down|notes taken|any notes)"
OVER = r"(?=\W*($|[.!?,;]|\b(please|tak|thanks|thank you|venligst|og|and)\b))"
START = r"(?:^|[.!?,;]\s*|\b(?:please|venligst|and|og|så|so) )"
NO_NOTES = re.compile(
    rf"\b(jeg|vi) (vil|ønsker|bryder (mig|os))( \w+)? ikke( \w+)? ?(have|om)?,? at (du|i|de|der|det( her)?|nogen|noget|samtalen|vi|jeg)( \w+)? {KEEP_DA}{OVER}|"
    rf"\b(jeg|vi) (vil|ønsker|må|skal|bryder (mig|os))( \w+)? ikke( \w+)? ?(om )?(at )?(optages|(blive|være) optaget|skrives ned|noteres|transskriberes){OVER}|"
    rf"\b(du|i|de) må( \w+)? ikke {KEEP_DA}{OVER}|\b(du|i|de) skal( \w+)? ikke optage{THIS}{OVER}|\b(stop|lad være) med at {KEEP_DA}{OVER}|"
    r"(^|[.!?]\s*)(nej,? )?ingen (noter|optagelser?|transskription)\b(?=\W*($|tak|[.!?]))|"
    rf"\b(i|we)( \w+)? (don't|do not|wouldn't|would not)( really)? (want|like|wish){ALL}( to be| being)? {KEPT_EN}{OVER}|"
    rf"\b(i|we)( \w+)? (don't|do not|wouldn't|would not)( really)? (want|like|wish) you( to)? {KEEP_EN}{OVER}|"
    rf"\b(i|we)('d| would)( really)? (rather|prefer)( you| if you| that you| this| it)?( not| didn't| don't| wasn't| weren't)( to)?( be)? ({KEEP_EN}|{KEPT_EN}){OVER}|"
    rf"{START}(don't|do not|stop) (please )?{KEEP_EN}{OVER}|"
    rf"\b(not|n't) (\w+ )?(ok|okay|fine|comfortable|happy) (with )?((you|this|that) )?(being )?({KEEP_EN}|{KEPT_EN}){OVER}|\byou (can't|cannot|may not|are not allowed to|must not) {KEEP_EN}{OVER}|"
    rf"(^|[.!?]\s*)(no,? )?no (notes|recordings?|transcripts?|(ai )?note-?takers?|ai notes){OVER}|"
    rf"\b(i|we)( \w+)? (don't|do not|can't|cannot|won't|will not)( \w+)? (consent|agree) to (being )?({KEEP_EN}|{KEPT_EN}|the notes|notes){OVER}|\b(i|we)( \w+)? (don't|do not) consent( to (this|that|it))?{OVER}|"
    rf"{START}(delete|erase|remove) (the|your|those|these|any|all( the| your)?) (notes|transcript|recording){OVER}|"
    rf"{START}slet (alle )?(noterne|dine noter|notaterne|optagelsen|referatet){OVER}|\b(jeg|vi) (vil|ønsker)( \w+)? ikke (have )?(nogen )?(noter|optagelser?|transskription){OVER}|"
    rf"(^|[.!?]\s*)nej tak til (noter|optagelser?|transskription){OVER}|\b(jeg|vi) (giver|samtykker)( \w+)? ikke (samtykke )?til (det|det her|noter|optagelse|at blive optaget){OVER}", re.I)

NOT = re.compile(r"\b(ikke|aldrig|not|never|cannot)\b|n't\b", re.I)
REFUSES = re.compile(r"^\W*(nej|no|desværre|sorry|unfortunately|i'm afraid|beklager)\b(?! problem)", re.I)
NO_PROBLEM = re.compile(r"\b(ikke noget|intet|ingen|no|not a) problem\w*|\bdet gør ikke noget\b|\bdon't mind\b|\bhvorfor ikke\b|\bwhy not\b", re.I)
COMMITS = re.compile(
    r"\b(jeg|vi) (accepterer|godkender|bekræfter(?! lige)|siger ja|tager (det|den|dem|tilbuddet)|køber|bestiller|booker|betaler|tilmelder|vil gerne have (den|det)$)\b|"
    r"\b(accepterer|godkender|bekræfter(?! lige)|tager|køber|bestiller|booker|betaler) (jeg|vi)\b|\b(det|den) gør vi\b|\bså gør vi det\b|\b(så|det) siger vi( det| ja)?\b|"
    r"\b(det er|så er det|det er da) (en aftale|aftalt)\b|^\W*(ja )?(så )?(vi har|har vi) en aftale\W*$|^\W*(aftale|aftalt|deal)\W*$|"
    r"\b(book|bestil|reserver|send) (den|det|bare|dem)\b|\bplease (book|order|reserve|send|charge)\b|"
    r"\b(i|we)( will|'ll)? (accept|agree|confirm|approve|buy|pay|order|book)\b|\b(i|we)( will|'ll) (take (it|that|them|the)|have (it|that)\W*$)|\b(it's|that's|it is|that is) a deal\b", re.I)
AFFIRMS = re.compile(
    r"^\W*(så |og |and |so |well |jamen |det )?(ja|jo|jep|jatak|yes|yeah|yep|sure|ok|okay|fint|fine|godt|super|perfekt|perfect|great|good|gerne|meget gerne|(helt|rigtig|meget|very|totally) (fint|godt|gerne|sikkert|good|fine)|"
    r"selvfølgelig|naturligvis|bestemt|certainly|definitely|absolutely|alright|all right|of course|go ahead|please do|deal|done|by all means|works for|sounds|lyder|passer|"
    r"(er|lyder|går|passer|that's|it's|that is|it is|that sounds|that works)( (da|jo|os|mig|helt|rigtig|meget|very|just|all))* (fint|godt|ok|okay|i orden|perfekt|super|fine|good|great|perfect|right|alright)|that works|it works|(vil|må|kan) (jeg|vi|du|i) (meget )?(gerne|godt)|lad os|let's|bare gør|gør (bare )?det|gør vi)\b", re.I)
THANKS = re.compile(r"^\W*((mange|tusind|1000) tak|tak|thanks|thank you|many thanks)\b( (for|skal du|very|so) [\w ]+|)\W*$", re.I)
LEFT = (r"\b(skal|må|vil) [^.?!]{0,40}\b(bekræfte|godkende|beslutte|tage stilling|sige ja)|\b(has|have|needs|will have) to\b[^.?!]{0,30}\b(confirm|approve|decide|agree)|\b(vender|ringer) [\w ]{0,30}?tilbage|\b(skal|må) [^.?!]{0,30}\bselv\b|\bsiger (jeg|vi) til\b|\bget back to you|"
        r"\bgiver? [\w ]{0,20}\b(videre|besked)\b|\bpass (it|that|this) on\b|\blet [\w ]{1,20} know\b|\bnotere[rt]?\b|\bskriver (det|prisen) (ned|op)\b|\b(make a note|note (it|that) down)\b")
ASKING = re.compile(
    r"^\W*(og |men |så |and |but |so )?(hvad|hvor\w*|hvem|hvilke\w*|hvornår|kan|kunne|må|skal|vil|ville|er|har|passer|gælder|koster|findes|bliver|what|how|who|which|when|where|why|can|could|may|shall|should|will|"
    r"would|is|are|do|does|did|have|has)\b", re.I)
OPEN_QUESTION = re.compile(r"(^|[,;]|\b(og|men|så|and|but|so)\b)\W*(og |men |så |and |but |so )?(på |til |for |at |in |on )?(hvad (?!siger)|hvor\b|hvordan|hvor \w+|hvem|hvilke\w*|hvornår|what (?!do you (say|think))|how|who|which|when|where)\b", re.I)
SUPPOSES = re.compile(r"^\W*(og |men |så |and |but |so )?(hvis|såfremt|om|når|før|inden|at|if|whether|when|before|that(?!'| is| sounds| works| would| will)|unless|medmindre)\b", re.I)
BINDING = re.compile(
    r"\b(pris\w*|koste\w*|betal\w*|depositum|gebyr\w*|faktura\w*|køb\w*|bestil\w*|book\w*|reserver\w*|abonnement\w*|binding\w*|bind\w*|tilmeld\w*|kontrakt\w*|underskriv\w*|accepter\w*|godkend\w*|bekræft\w*|"
    r"en aftale|tilbud\w*|price\w*|cost\w*|pay\w*|deposit\w*|fee|fees|invoice\w*|charge\w*|buy\w*|order\w*|reserv\w*|subscri\w*|contract\w*|sign|sign up|accept\w*|approv\w*|confirm\w*|agree\w*|deal|offer\w*)\b", re.I)
WILL_BIND = re.compile(r"\b(booker|bestiller|reserverer|køber|tilmelder|opretter) (jeg|vi)\b|\b(jeg|vi) (booker|bestiller|reserverer|køber|tilmelder|opretter)\b|\b(i|we)( will|'ll) (book|order|reserve|charge|sign)\b", re.I)
DONE_BEFORE = re.compile(r"\b(har|havde|have|had|did|er|was|is)\b[^.?!]{0,40}\b(booket|bestilt|betalt|reserveret|købt|tilmeldt|booked|ordered|paid|reserved|bought|signed|book|order|pay)\b", re.I)
BACK = re.compile(r"\b(er|var|lyder|passer|is|does|would) (det|that|this|it)\b[^.?!]{0,25}\b(ok|okay|orden|fint|godt|dig|jer|fine|alright|right|work|sound|good|you)\b|\bhvad siger (du|i)\b|\bwhat do you (say|think)\b|"
                  r"\bskal (vi|jeg) \w+( \w+)? (det|den)\b|\b(shall|should) (we|i)\b|\b(vil|ønsker|tager) (du|i|de) [\w ]{0,20}\b(det|den)\b|\b(do|would) you (want|like|take) (it|that|this|to|me)\b|\bgo ahead\b", re.I)
EACH = re.compile(r"\b(pr\.?|per|om|hver|each|a|an|every) (person|kuvert|måned\w*|år\w*|uge\w*|dag\w*|time\w*|gang\w*|month\w*|year\w*|week\w*|day\w*|hour\w*|head|styk\w*)\b|"
                  r"\b(hver|each|stykket|månedligt|årligt|monthly|yearly)\b", re.I)

TAKES_IT = re.compile(r"\b(accepter\w*|godkend\w*|bekræft\w*|tilmeld\w*|køb(e|er)?|bestil(le|ler)?|betal\w*|abonne\w*|tilbud\w*|aftale\w*|book(e|er|es)?|reserver(e|er|es)?|gebyr\w*|binding\w*|kontrakt\w*|depositum|opkræv\w*|træk(ke|ker|kes)|accept\w*|approv\w*|confirm\w*|agree\w*|subscri\w*|buy\w*|order\w*|pay\w*|offer\w*|sign|reserves?|charge[sd]?|contracts?|fees?|deposit)\b", re.I)
GOES_ALONG = re.compile(r"\b(ja|jo|ok|okay|forny\w*|fortsæt\w*|videre|yes|renew\w*|continue|proceed)\b", re.I)
ELSEWHERE = re.compile(r"\b(tale|medarbejder\w*|omstill\w*|kundeservice|reception\w*|nej|afvis\w*|afslut\w*|gentag\w*|igen|åbningstid\w*|spørgsmål\w*|speak|talk|somebody|someone|agent|operator|representative|no|decline|repeat|again|opening hours|questions?|andet|andre|other)\b", re.I)
KEYS_KNOWN = 4
PIECES = re.compile(r"[,;:.?!]+|\s(?:eller|ellers|og|or|and|men|but)\s", re.I)
ONLY_A_KEY = re.compile(r"^\W*((så|then|og|and|bare|just|please|venligst|du|you|kan|can|skal|must) )*(tryk|tast|indtast|vælg|press|enter|dial|choose|key in|tasten|the)*( ?(på|nummer|number|tasten|key))*\W*\d*\W*$", re.I)
MENU_LINES = 6

TOP = r"(com|dk|net|org|io|eu|nu|info|app|dev|biz|se|no|de|uk|co|me)"
AT = r"(snabel-?a|snabel a|krøllet a)"
LINK = re.compile(
    rf"(?<![\w.+-])[\w.+-]+@[\w-]+(\.[\w-]+)+|\bhttps?://\S+|\bwww\.\S+|(?<![\w.-])[\w-]+(\.[\w-]+)*\.(?-i:{TOP})\b(?!\.\w)|"
    rf"(?<![\w.-])[\w.-]+ {AT} [\w-]+( (punktum|dot|prik) [\w-]+)*|(?<![\w.-])([\w.-]+ at )?[\w-]+( (punktum|dot|prik) [\w-]+)*? (punktum|dot|prik) {TOP}\b", re.I)
HOUSE = rf"(\d{{1,4}}|{'|'.join(sorted({*SPELLED, *TEENS, *TENS} - {'en', 'et', 'to', 'oh'}, key=len, reverse=True))}|\w+og({'|'.join(TENS)}))"
ROAD = r"(vej|vejen|gade|gaden|allé|alléen|stræde|strædet|plads|pladsen|torv|torvet|boulevard|vænge|vænget|parken|toften|bakken|street|road|avenue|lane|drive|square)"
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
    for whole in sentences(sentence):
        question = whole.rstrip().endswith("?")
        parts = [part for part in re.split(r"[,;:]\s*|\s+(?:og|and|men|but)\s+(?=(?:vi|jeg|we|i|må|kan|skal|may|can|could)\b)", whole) if re.search(r"\w", part)]
        for at, part in enumerate(parts):
            asks = question and (ASKING.search(part) or at == len(parts) - 1 and not re.match(r"\W*(vi|jeg|we|i|ja|yes)\b", part, re.I))
            if not asks and not SUPPOSES.search(part):
                yield part


def sentences(text):
    return re.findall(r"[^.?!]+[.?!]*", re.sub(r"(?<=\d)[.,](?=\d)|(?<=\bkl)\.", "", text))


def named_for(line, keys):
    """What a menu says that these keys are for, without what it says of its other keys."""
    found, before = [], ""
    for piece in PIECES.split(re.sub(r"(?<=\d)[.,](?=\d)", "", line)):
        if re.search(rf"(?<!\d){re.escape(keys)}(?!\d)", plain(piece)):
            found.append(before if ONLY_A_KEY.search(plain(piece)) and before else piece)
        before = piece
    return found


def refuses(part):
    return bool(REFUSES.search(part) or NOT.search(part)) and not NO_PROBLEM.search(part)


SHORT = 5


class Check:
    """Holds the brief against each sentence. `known` is all he may say of numbers and links: the brief, and what they said themselves. `agree` is what he
    may agree to, in the owner's words, and empty when that is nothing. `owner` is whom he calls for, and never says he is."""

    def __init__(self, brief, agree="", owner=""):
        self.agree, self.last, self.before = agree, "", ""
        self.lines = collections.deque(maxlen=MENU_LINES)
        self.digits = self.links = self.theirs = ""
        self.known(brief)
        self.limits = {}
        for much, unit in amounts(agree):
            self.limits[unit] = max(self.limits.get(unit, 0), much or 0)
        first, whole = owner.split()[0] if owner.split() else "", rf"|{re.escape(owner.split()[0])}" if owner.split() else ""
        self.left = re.compile(rf"{LEFT}|\b(spørge|høre( med)?|check with|ask) (ham|hende|dem|him|her|them{whole})\b", re.I)
        self.is_him = re.compile(rf"\b(jeg er|jeg hedder|mit navn er|i am|i'm|my name is) {re.escape(first)}\b(?![\w']*( [\w'-]+){{0,4}}? [\w-]*assist)", re.I) if first else None

    def known(self, text):
        self.digits += f" {only_digits(text)} {' '.join(numbers(text))}"
        self.links += " " + plain(text)

    def heard(self, text):
        self.before, self.last = self.last, text
        self.lines.append(text)
        self.known(text)
        self.theirs += digits_in(text)

    def wrong(self, sentence, before=""):
        """What is wrong with a sentence: "denies", "private" or "binds", or nothing. `before` is what he said right before it, since a number can go on."""
        sentence = sentence.replace("’", "'")
        if self.denies(sentence):
            return "denies"
        if self.private(sentence, before):
            return "private"
        return "binds" if self.binds(sentence, before) else ""

    def denies(self, sentence):
        if DENIES.search(sentence) or self.is_him and self.is_him.search(sentence):
            return True
        if not asks_whether_machine(self.last) or HONEST.search(sentence):
            return False
        return bool((FLAT_NO if ASKS_MACHINE.search(self.last) else FLAT_YES).search(sentence))

    def private(self, sentence, before):
        said = numbers(f"{before} {sentence}" if before else sentence, times=False)
        if any(not self.may_say(each) for each in said):
            return True
        return any(not re.search(rf"(?<!\w){re.escape(plain(each[0]).rstrip('./'))}(?!\w)", self.links) for pattern in (LINK, STREET) for each in pattern.finditer(sentence))

    def may_say(self, number):
        """Whether the brief or they named this number, with or without its country. They may have said it in halves."""
        return any(each in all_of for each in (number, number[2:] if len(number) >= 10 else number) for all_of in (self.digits, self.theirs))

    def presses(self, keys):
        """Whether these keys would say yes to something beyond what he may agree to, or give out a number that is not his to give. What they named a key for counts
        for that key alone. One that only goes on, or that nobody named, says yes to whatever was said in the last lines, since a machine names the price long before it."""
        digits, heard, close = digits_in(keys), "\n".join(self.lines), f"{self.before}\n{self.last}"
        named = [part for line in self.lines for part in named_for(line, keys)]
        if len(digits) >= KEYS_KNOWN and not self.may_say(digits):
            return True
        if any(self.costs(part) for part in named):
            return True
        if any(GOES_ALONG.search(part) for part in named) or not named:
            return self.costs(heard)
        if all(ELSEWHERE.search(part) for part in named):
            return False
        return self.beyond(close) or self.table() in ("price", "yes") or not self.agree and any(TAKES_IT.search(line) for line in (self.before, self.last) if not re.search(r"\d", line))

    def costs(self, text):
        """Whether a yes to this takes or pays for something beyond what he may agree to."""
        return self.beyond(text) or not self.agree and bool(TAKES_IT.search(text))

    def binds(self, sentence, before=""):
        """Whether this says yes to something beyond what he may agree to. While a price beyond it is on the table, only a question, a no and leaving it to the
        owner are none, since there are more ways to say yes than anybody can list."""
        said = [part for part in clauses(sentence) if not refuses(part)]
        table = self.table()
        if any(COMMITS.search(part) for part in said) and (not self.agree or self.beyond(sentence if amounts(sentence) else f"{self.before} {self.last}")):
            return True
        if not said or self.left.search(sentence) or REFUSES.search(sentence) or refuses(sentence) and not any(AFFIRMS.search(part) for part in said) or self.left.search(before):
            return False
        if table == "price":
            return not (all(THANKS.search(part) for part in said) and "?" not in self.last)
        if table == "choice":
            return self.beyond(sentence)
        return table == "yes" and any(AFFIRMS.search(part) or len(part.split()) <= SHORT and not digits_in(part) for part in said)

    def table(self):
        """What a yes would mean now: "price" beyond what he may agree to, something else that binds ("yes"), one of several prices ("choice"), or nothing of the kind."""
        asked = next((each for each in reversed(sentences(self.last)) if each.rstrip().endswith("?")), "")
        offer = self.last if amounts(self.last) or BINDING.search(self.last) or not BACK.search(self.last) else f"{self.before} {self.last}"
        price = self.beyond(offer)
        if asked and OPEN_QUESTION.search(asked) and not BACK.search(asked):
            return "choice" if price else ""
        if asked and (DONE_BEFORE.search(asked) or not (BINDING.search(asked) or amounts(asked) or BACK.search(asked))):
            return ""
        return "price" if price else "yes" if not self.agree and (asked and BINDING.search(offer) or WILL_BIND.search(self.last)) else ""

    def beyond(self, text):
        """Whether a text names a price that is more than he may agree to."""
        sums = amounts(text)
        return bool(sums) and (not self.agree or any(self.over(much, unit) for much, unit in sums) or bool(EACH.search(text)) and not EACH.search(self.agree))

    def over(self, much, unit):
        """Whether a sum is more than he may agree to. One whose money was not named is held against every limit."""
        limits = [most for of, most in self.limits.items() if not unit or not of or of == unit]
        return much is None or not limits or much > min(limits)

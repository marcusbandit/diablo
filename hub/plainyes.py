"""Whether words of his are a clear yes to a command as root, and what in them takes the yes back.

read() judges a whole line of his that answers a question asked in plain words. A word such as "sure" or
"definitely" opens many lines that are no yes, so it only counts alone. limit() judges the words he added to a yes he already gave, such as beside a picked option. Both follow the same rule: what he says about
other things leaves the yes alone, and a word that could limit it, put it off or withdraw it makes it no yes.

Only a few turns of phrase with a no in them are known to be about something else: a closing "no?" or
"right?", "no problem", "so you don't have to ...", "don't ask me again", "without the cards", "tell me when
it is done". They are set aside first, unless they name something the command names. Whatever is left with a
"not", a "but", an "after" or a time of day in it counts as a limit, and so does a question back.
What is left then has to be known: the yes again, the words of the question or the command, or a request that is plainly
about something else (beyond). Any other word is no yes. So a doubt refuses, and the reason says which word it was.
"""

import re
from typing import NamedTuple

WORD_RE = re.compile(r"[a-z0-9æøå']+")
NEGATIONS = {"no", "not", "don't", "dont", "never", "nope", "nah", "nej", "ikke", "neither", "nor", "without", "except", "but"}


def split(text):
    """The words of a line in lower case, punctuation left out."""
    return WORD_RE.findall(str(text or "").lower())


TEXT_MAX = 600
SNIPPET = 160

YES = re.compile(
    r"(?:yes|yeah|yea|yep|yup|yah|go ahead|go for it|do it|do that|do so|please do|run it(?! (?:by|past))|run them(?! (?:by|past))"
    r"|make it so|approved|affirmative|permission granted|ja|jo|jep|jeps|gør det|kør|kør det|kør bare)\b(?!')", re.I)
SOFT_YES = re.compile(r"(?:ok|okay|okey|alright|all right|fine|that's fine|that is fine|sounds good|no problem|be my guest"
                      r"|sure(?: thing)?|absolutely|definitely|certainly|of course|by all means|you may|javel|selvfølgelig|gerne|det er fint|fint)\b(?!')", re.I)
LEAD = re.compile(r"(?:good (?:morning|evening|afternoon)|godmorgen|godaften|oh|ah|um+|uh+|er|hmm*|well|so|right|good|great|perfect|and|then|now|sir|please|diablo|milim|hey|nå|så|altså)\b(?!')", re.I)
POLITE = re.compile(r"(?:then|now|right now|sir|please|thanks|thank you|diablo|milim|by me|with me|why not|no problem|no worries|you (?:can|may|should)|just this once|tak|nu|så|bare)\b", re.I)
BACK = re.compile(r"(?:(?:and|but|so|oh|um|uh|well|og|men) )*(?:what|what's|whats|why|how|who|where|which|will (?:that|it|this|they|there|you)|would|does|did|is (?:it|that|this|there)"
                  r"|are (?:you|there|they|we)|can (?:it|that|we|they|you (?:show|tell|explain|say|check|read|first))|could|should|shall|any|hvad|hvorfor|hvordan|hvem|hvor|hvilken|kan (?:det|du|vi))\b", re.I)
NO = re.compile(r"(?:no|nope|nah|not|never|don't|dont|do not|stop|cancel|abort|leave (?:it|that|them)|skip (?:it|that)|forget (?:it|that|about it)"
                r"|hell no|no way|absolutely not|nej|næ|ikke|aldrig|lad være)\b", re.I)

# Words that hand the rest of a job over, and so are no condition on the yes beside them (ASIDES; broad reads the narrower HANDS_OVER).
BROAD_SAID = (r"\b(?:(?:just )?do (?:it all|all of it|everything|the rest|whatever it takes)|(?:you(?:'re| are)|you're) (?:completely |fully |totally |entirely |now )?"
              r"in (?:control|charge)(?: (?:right )?now| here| of (?:this|it|everything|the rest))?|you (?:have|got) (?:all|everything)(?: the)?(?: (?:info|information|details|you need))?"
              r"|(?:be|you can be|you may be|go) (?:fully |completely )?autonomous|(?:you )?(?:decide|take it from here|handle (?:it|the rest))|i trust you|carry on|keep going"
              r"|stop (?:asking|bothering)(?: me)?(?: (?:questions|for (?:permission|a yes)|every time|all the time))*|no more (?:questions|cards)"
              r"|(?:gør|klar) det hele|du bestemmer|bare kør på)\b")
REST = r"(?:(?!\b(?:but|and|wait|until|till|unless|if|only|before|after|now|later|tonight|tomorrow|men|og|vent)\b)[^,.;:!?\n])*(?=\s*(?:$|[,.;:!?\n]|\b(?:and|but|og|men)\b))"
NEGATED = r"(?:don't|dont|do not|never|stop|without|needn't|no need to|no need for|no more|no|instead of|ikke|uden)"
BETWEEN = (r"(?: (?:you|ever|even|always|just|keep|have to|need to|want to|want|like|need|use|using|show|showing|send|sending|give|giving|put|rely on|relying on"
           r"|bother with|ask|asking|me|with|the|these|those|this|that|any|a|an|more|such|silly|option|options))*")
END = r"(?=\s*(?:$|[,.;:!?\n]|(?:and|just|so|again|please|anymore|any more|next time|in the future|from now on|og|bare)\b))"
ASIDES = tuple(re.compile(pattern, re.I) for pattern in (
    r"(?<=\w)\s*[,.;]?\s+(?:no|right|okay|ok|yeah|yes|isn't it|don't you think|nej|ikke|ikke også|ikke sandt)\s*\?+\s*$",
    r"\b(?:(?:it's |that's )?(?:no|not a) (?:problem|worries|doubt|issue|objections?)|why not|hvorfor ikke|(?:det er )?ikke (?:noget |et )?problem)\b",
    r"\b(?:(?:just|only) )?(?:this once|for once|at once|once again|once more|one time)\b",
    r"\bso (?:that )?(?:you|we|i) (?:don't|dont|do not|won't|wont|will not|wouldn't|never|no longer)(?: ever| again)* (?:have|need|needed|got) to\b" + REST,
    r"\b" + NEGATED + r"(?: (?:you|ever|even|have to|need to|keep|always|to))* (?:ask|asking|spørge?)\b"
    r"(?: (?:me|mig|again|igen|about|it|this|that|these|those|every|time|each|for|permission|next|anymore|any more|lov|questions?|spørgsmål|so much|all the time))*" + END,
    r"\b" + NEGATED + BETWEEN + r" (?:cards?|buttons?|multiple choice|pop-?ups?)\b" + END,
    r"\b(?:as soon as (?:possible|you can)|that(?:'s| is) (?:exactly )?what i want)\b",
    r"\b(?:tell me|let me know|say so|report back|ping me|notify me|text me|message me)"
    r"(?: (?:when|once|after|as soon as) (?:it|they|that|you|everything|all|it's|it is|it has|they're|they are|they have|that's|that is|you're|you are|everything is|all is)"
    r"(?: all)?(?: been)? (?:done|finished|finishes|completes?|completed|removed|gone|over|through)"
    r"| if (?:it|anything|something|that) (?:fails|failed|breaks|broke|goes wrong|went wrong)| how (?:it|that) (?:went|goes)|(?=\s*(?:$|[,.;:!?\n])))",
    r"\b(?:sig til|giv besked)(?: når (?:det|den|de|du) er (?:færdige?|færdigt|ovre|gjort|klaret)|(?=\s*(?:$|[,.;:!?\n])))",
    r"\b(?:good (?:morning|evening|afternoon)|godmorgen|godaften)\b",
    BROAD_SAID,
))

# The narrower part of BROAD_SAID that hands a whole job over, as words of their own: a bare "decide" or "keep going" is said of
# many other things.
HANDS_OVER = re.compile(
    r"\b(?:(?:just )?do (?:it all|all of it|everything|the rest)|(?:you(?:'re| are)) (?:completely |fully |totally |entirely |now )?in (?:control|charge)"
    r"|you (?:have|got) all (?:the )?(?:info|information|details)(?: you need)?|(?:be|you can be|go) (?:fully |completely )?autonomous"
    r"|take it from here|handle the rest|stop asking(?: me)?(?: (?:questions|for (?:permission|a yes)|every time|all the time))*|no more (?:questions|cards)"
    r"|gør det hele|klar det hele)\b", re.I)
REFUSED = re.compile(r"\b(?:\w+n't|not|never|cannot|dont|no|ikke|aldrig)\b(?:\W+\w+){0,3}\W*$", re.I)


def broad(text):
    """Whether a line of his hands over the rest of the job: "do it all", "you are in control", "stop asking me", "be autonomous".
    Not when a no stands right before it, as in "I can't do it all" or "don't stop asking"."""
    text = plain(text)
    return any(not REFUSED.search(text[:found.start()]) for found in HANDS_OVER.finditer(text))


AMOUNT = r"(?:a|an|one|two|three|four|five|ten|fifteen|twenty|thirty|half|some|couple|few|et|en|to|tre|fem|ti|\d+)"
LIMIT = re.compile(
    r"\b(?:\w+n't|not|never|cannot|dont|doesnt|wont|cant|shouldnt|no|nope|nah|stop|wait|hold|without|except|excluding|unless|if|when|whenever|once|after"
    r"|until|till|before|later|soon|tomorrow|tonight|maybe|perhaps|almost|said|says|ask|asks|but|only|first|last|leave|keep|skip|cancel|abort"
    r"|instead|rather|apart|aside|minus|although|though|however|provided|assuming|or|guess|think|suppose|probably|possibly|unsure|kidding|joking"
    r"|(?:tell|show) me (?:what|why|how|which|about|more)|explain|run it by|forget|nevermind|scratch that|undo|myself|manually|hang on"
    r"|changed my mind|take (?:it|that) back|let me (?:think|check|see|look|read)|(?:a|one) (?:moment|minute|second|sec)\b|glem|fortryd|half|partly|partially|dry[- ]run|sandbox|simulate|back ?up|other than|as long as|in case|(?:one|some|part|most|half) of"
    r"|just (?:the|one|this one|that one|two|three|some|a)"
    r"|bad|terrible|awful|horrible|stupid|risky|dangerous|wrong|worried|afraid|scared|crazy|insane|yeah,? right(?! now| away)"
    r"|mornings?|afternoon|evening|night|overnight|noon|midnight|weekends?|eventually|some ?day|one day|some ?time|another time|some point|while|during"
    r"|(?:around|by|from|past|kl\.?|klokken) \d+|\d+ ?(?:am|pm)|\d+ o'?clock|\d{1,2}:\d\d|(?:in|until) (?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r"|(?:man|tirs|ons|tors|fre|lør|søn)dag|morgen(?:en)?|aften(?:en)?|nat(?:ten)?|formiddag|eftermiddag|middag|weekenden|mens|imens|en dag|en anden gang"
    r"|next (?:time|week|month|year|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
    r"|(?:mon|tues|wednes|thurs|fri|satur|sun)day|this (?:evening|afternoon|weekend)|at (?:\d\S*|noon|midnight|night)"
    r"|in (?:" + AMOUNT + r" )+(?:of )?(?:seconds?|minutes?|mins?|hours?|days?|weeks?|while|bit|moment)"
    r"|ikke|aldrig|nej|vent|uden|undtagen|medmindre|hvis|når|efter|inden|indtil|før|senere|måske|spørg|men|kun|først|behold|undlad|lad|bortset|så længe"
    r"|i morgen|i aften|næste (?:gang|uge)|om " + AMOUNT + r" \w+)\b", re.I)
OWN_VERBS = {"stop", "hold", "keep", "leave", "skip", "cancel", "abort"}
COMMON = set("""sudo doas bash sh the and for you your not with all any yes now that this them then off out from into onto over
run start stop restart reload reboot shutdown enable disable mask unmask remove delete purge install reinstall update upgrade add set get
clean clear clone copy move make mount umount unmount status apply create edit write read open close kill hold keep leave skip cancel abort
user users group system service services file files folder package packages command commands card cards option options line machine box
true false none auto force quiet verbose""".split())


KNOWN = set("""a an the it its them they that this these those all both everything whole lot of on in at from for to with here there i you we us
me my your m s re ll ve d am is are be will can may should want let go going ahead just really finally already again too also as well right away now
today please sir thanks thank sure agree trust fine good great ok okay correct perfect exactly happy do run execute carry out through commands command
machine computer box line yes yeah then diablo milim absolutely definitely certainly obviously course permission have
den det dem de alle alt nu i på her der du jeg vi må kan skal gerne bare fint godt tak også maskinen computeren""".split())
VERBS = tuple(set(group.split()) for group in (
    "remove delete uninstall purge clear clean wipe erase drop get rid rm rns rs unlink prune fjern slet afinstaller ryd",
    "restart reboot reload bounce genstart", "install add update upgrade apt pacman dnf installer opdater", "start enable activate tænd",
    "stop disable kill shutdown", "copy cp move mv", "write save edit tee", "mount", "create mkdir make"))
EXTRA = re.compile(r"(?:figure out|fix|sort out|dim|turn (?:on|off|up|down)|play|remind|remember|buy|order|note|improve|learn|dæmp|husk|køb|spil|fiks)\b", re.I)
CHANGES = set("""command commands line path typo spelling name flag option version script file what why how whether which who where
kommandoen linjen stien hvad hvorfor hvordan""".split())
TAKES_BACK = re.compile(r"\b(?:stop|wait|hold|cancel|abort|never ?mind|forget (?:it|that|about)|don't|dont|do not|undo|take (?:it|that) back|changed my mind|vent|lad være|glem det)\b", re.I)


class Heard(NamedTuple):
    """said is yes, no or "" when it is neither; why says what kept it from being a clear yes."""

    said: str
    why: str = ""


def plain(text):
    return " ".join(str(text or "").replace("’", "'").split())


def quoted(text):
    text = plain(text)
    return f'"{text}"' if len(text) <= SNIPPET else f'"{text[:SNIPPET].rstrip()}..."'


def words(text):
    return re.findall(r"[a-z0-9æøåäöü]+", str(text or "").lower())


def named(text, commands):
    """The telling words of the commands, such as a package, that this text holds."""
    own = {word for command in commands for part in command for word in words(part) if len(word) > 2 and word not in COMMON}
    return sorted(own.intersection(words(text)))


def targets(commands):
    """What each command is given to work on, as the telling words of each: no option, no verb, not its program."""
    out = []
    for command in commands:
        for word in list(command)[1:]:
            telling = {one for one in words(word) if len(one) > 2 and one not in COMMON}
            if telling and not word.startswith("-") and telling not in out:
                out.append(telling)
    return out


def partial(said, commands, asked=""):
    """The words of his that name only part of what the commands touch, or []. Saying the question's own
    words back names all it asked about."""
    touched = targets(commands)
    everything = set().union(*touched)
    used = everything & said
    from_question = everything & set(words(asked))
    if not used or used <= from_question <= said:
        return []
    return sorted(used) if any(not one & said for one in touched) else []


def limit(text, commands=(), asked="", names=()):
    """What in these words of his limits, puts off or withdraws a yes, as a reason, or "" when nothing does.
    commands is what would run, each as its words, asked the question he answered and names the machines he has."""
    text = plain(text)
    if not text:
        return ""
    if len(text) > TEXT_MAX:
        return "his answer is too long to be sure it holds no condition"
    if re.search(r"\b(?:or|eller) (?:no|not|nej|ej|ikke)\b", text, re.I):
        return f"he asked rather than said yes: {quoted(text)}"
    rest = text
    for aside in ASIDES:
        for found in list(aside.finditer(rest)):
            if named(found[0], commands):
                return f"his answer may limit it, it names {', '.join(named(found[0], commands))}: {quoted(text)}"
        rest = aside.sub(" ", rest)
    for found in LIMIT.finditer(rest):
        word = found[0].lower()
        if word in OWN_VERBS and any(word in words(" ".join(command)) for command in commands) and orders(rest[found.end():], commands, asked):
            continue
        return f'his answer has a condition or a no in it, "{word}": {quoted(text)}'
    if "?" in rest or any(BACK.match(opened(clause)[1]) for clause in re.split(r"[,.;:!\n]+|\band\b|\bog\b", rest)):
        return f"he asked something back: {quoted(text)}"
    part = partial(set(words(text)), commands, asked)
    if part:
        return f"he named only part of what it touches, {', '.join(part)}: {quoted(text)}"
    more = beyond(rest, commands, asked, names)
    return f"there is more in his answer than a yes, {quoted(more)}: {quoted(text)}" if more else ""


def beyond(text, commands, asked, names=()):
    """The first part of his answer that neither repeats the yes in known words nor plainly asks for something
    else as well, such as the lights, or "". A word nobody listed is a reason to ask again, never to run."""
    own = {word for command in commands for part in command for word in words(part)} | set(words(asked))
    allowed = KNOWN | own | {word for name in names for word in words(name)}
    for group in VERBS:
        if group & own:
            allowed |= group
    for clause in re.split(r"[,.;:!?\n]+|\b(?:and|og)\b", text):
        clause = re.sub(r"^(?:(?:also|then|so|just|please|too|plus|også|så|bare) )+", "", opened(clause)[1], flags=re.I).strip()
        unknown = set(words(clause)) - allowed
        if unknown and not (EXTRA.match(clause) and not set(words(EXTRA.sub("", clause, count=1))) & CHANGES and not named(clause, commands)):
            return clause
    return ""


def takes_back(text):
    """Whether a later line of his withdraws a yes he gave: a no, or a short line with a stop in it."""
    text = plain(text)
    return bool(NO.match(opened(text)[1])) or len(words(text)) <= 10 and bool(TAKES_BACK.search(text))


def orders(after, commands, asked):
    """Whether the words after a verb such as stop name what the commands work on, so the verb is the order itself."""
    first = re.match(r"\s+(?:(?:the|that|this|those|these|my|old|den|det|de)\s+)*([\w-]+)", after)
    said = set(words(first[1])) if first else set()
    touched = set().union(*targets(commands))
    return bool(said & (touched | {word for word in words(asked) if len(word) > 2 and word not in COMMON and any(word in one or one in word for one in touched)}))


def opened(text):
    """("yes", "soft" or "", what follows) for how a line opens, past a name and words such as "well"."""
    rest, soft = plain(text), ""
    while True:
        rest = rest.lstrip(" ,.;:!-\"'")
        found = YES.match(rest)
        if found:
            return "yes", rest[found.end():].strip(" ,.;:!-\"'")
        found = SOFT_YES.match(rest)
        if found:
            soft = "soft"
        else:
            found = LEAD.match(rest)
        if not found:
            return soft, rest
        rest = rest[found.end():]


def read(text, commands=(), asked="", names=()):
    """What a whole line of his says to "shall I run this?", where asked is how it was asked and names the machines he has."""
    text = plain(text)
    kind, rest = opened(text)
    if not kind:
        return Heard("no", f"he said no: {quoted(text)}") if NO.match(rest) else Heard("", f"his answer was no clear yes: {quoted(text)}")
    if kind == "soft":
        while rest and (found := POLITE.match(rest)):
            rest = rest[found.end():].strip(" ,.;:!-\"'")
        if rest:
            return Heard("no", f"he said no: {quoted(text)}") if NO.match(rest) else Heard("", f"his answer was no clear yes: {quoted(text)}")
    if text.endswith("?") and (not words(rest) or re.fullmatch(r"(?:no|right|okay|ok|nej|ikke)\s*\?+", rest, re.I)):
        return Heard("", f"he asked rather than said yes: {quoted(text)}")
    why = limit(text, commands, asked, names)
    return Heard("", why) if why else Heard("yes")

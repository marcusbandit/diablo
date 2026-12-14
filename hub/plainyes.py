"""Whether words of his are a clear yes to a command as root, and what in them takes the yes back.

read() judges a whole line of his that answers a question asked in plain words. limit() judges the words he
added to a yes he already gave, such as beside a picked option. Both follow the same rule: what he says about
other things leaves the yes alone, and a word that could limit it, put it off or withdraw it makes it no yes.

Only a few turns of phrase with a no in them are known to be about something else: a closing "no?" or
"right?", "no problem", "so you don't have to ...", "don't ask me again", "without the cards", "tell me when
it is done". They are set aside first, unless they name something the command names. Whatever is left with a
"not", a "but" or an "after" in it counts as a limit. So a doubt refuses, and the reason says which word it was.
"""

import re
from typing import NamedTuple

TEXT_MAX = 600
SNIPPET = 160

YES = re.compile(
    r"(?:yes|yeah|yea|yep|yup|yah|sure(?: thing)?|absolutely|definitely|certainly|of course|by all means|go ahead|go for it"
    r"|do it|do that|do so|please do|run it(?! by)|run them(?! by)|make it so|approved|affirmative|you may|permission granted"
    r"|ja|jo|jep|jeps|javel|selvfølgelig|gerne|gør det|kør|kør det|kør bare)\b(?!')", re.I)
SOFT_YES = re.compile(r"(?:ok|okay|okey|alright|all right|fine|that's fine|that is fine|sounds good|no problem|be my guest|det er fint|fint)\b(?!')", re.I)
LEAD = re.compile(r"(?:oh|ah|um+|uh+|er|hmm*|well|so|right|good|great|perfect|and|then|now|sir|please|diablo|milim|hey|nå|så|altså)\b(?!')", re.I)
POLITE = re.compile(r"(?:then|now|right now|sir|please|thanks|thank you|diablo|milim|by me|with me|tak|nu|så|bare)\b", re.I)
NO = re.compile(r"(?:no|nope|nah|not|never|don't|dont|do not|stop|cancel|abort|leave (?:it|that|them)|skip (?:it|that)|forget (?:it|that|about it)"
                r"|hell no|no way|absolutely not|nej|næ|ikke|aldrig|lad være)\b", re.I)
ASKING = re.compile(r"(?:(?:and|but|so|oh|um|uh|well|og|men) )*(?:should|shall|do|does|did|is|are|was|were|has|have|am|what|what's|whats|why|how|who|where|which|when|will it|would it"
                    r"|could it|can it|skal|er|har|hvad|hvorfor|hvordan|hvem|hvor|hvilken)\b", re.I)

REST = r"[^,.;:!?\n]*"
NEGATED = r"(?:don't|dont|do not|never|stop|without|needn't|no need to|no need for|no more|no|instead of|ikke|uden)"
BETWEEN = (r"(?: (?:you|ever|even|always|just|keep|have to|need to|want to|want|like|need|use|using|show|showing|send|sending|give|giving|put|rely on|relying on"
           r"|bother with|me|with|the|these|those|this|that|any|a|an|more|such|silly|option|options))*")
END = r"(?=\s*(?:$|[,.;:!?\n]|(?:and|just|so|again|please|anymore|any more|next time|in the future|from now on|og|bare)\b))"
ASIDES = tuple(re.compile(pattern, re.I) for pattern in (
    r"(?<=\w)\s*[,.;]?\s+(?:no|right|okay|ok|yeah|yes|isn't it|don't you think|nej|ikke|ikke også|ikke sandt)\s*\?+\s*$",
    r"\b(?:(?:it's |that's )?(?:no|not a) (?:problem|worries|doubt|issue|objections?)|why not|hvorfor ikke|(?:det er )?ikke (?:noget |et )?problem)\b",
    r"\b(?:(?:just|only) )?(?:this once|for once|at once|once again|once more|one time)\b",
    r"\bso (?:that )?(?:you|we|i) (?:don't|dont|do not|won't|wont|will not|wouldn't|never|no longer)(?: ever| again)* (?:have|need|needed|got) to\b" + REST,
    r"\b" + NEGATED + r"(?: (?:you|ever|even|have to|need to|keep|always|to))* (?:ask|asking|spørge?)\b"
    r"(?: (?:me|mig|again|igen|about|it|this|that|these|those|every|time|each|for|permission|next|anymore|any more|lov))*" + END,
    r"\b" + NEGATED + BETWEEN + r" (?:cards?|buttons?|multiple choice|pop-?ups?)\b" + END,
    r"\bas soon as (?:possible|you can)\b",
    r"\b(?:tell me|let me know|say so|report back|ping me|notify me|text me|message me|sig til|giv besked)\b(?! (?:what|why|how|which|about|more|hvad|hvorfor|hvordan)\b)"
    r"(?:(?!\b(?:before|until|till|unless|but|not|don't|only|wait|first|før|inden|men|kun|først)\b)[^,.;:!?\n])*",
))

AMOUNT = r"(?:a|an|one|two|three|four|five|ten|fifteen|twenty|thirty|half|some|couple|few|et|en|to|tre|fem|ti|\d+)"
LIMIT = re.compile(
    r"\b(?:\w+n't|not|never|cannot|dont|doesnt|wont|cant|shouldnt|no|nope|nah|stop|wait|hold|without|except|excluding|unless|if|when|whenever|once|after"
    r"|until|till|before|later|soon|tomorrow|tonight|maybe|perhaps|almost|said|says|ask|asks|but|only|first|last|leave|keep|skip|cancel|abort"
    r"|instead|rather|apart|aside|minus|although|though|however|provided|assuming|or|guess|think|suppose|probably|possibly|unsure|kidding|joking"
    r"|(?:tell|show) me (?:what|why|how|which|about|more)|explain|run it by|forget|nevermind|scratch that|undo|myself|manually|hang on"
    r"|changed my mind|take (?:it|that) back|let me (?:think|check|see|look|read)|(?:a|one) (?:moment|minute|second|sec)\b|glem|fortryd|half|partly|partially|dry run|back ?up|other than|as long as|in case|(?:one|some|part|most|half) of"
    r"|just (?:the|one|this one|that one|two|three|some|a)"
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


def limit(text, commands=()):
    """What in these words of his limits, puts off or withdraws a yes, as a reason, or "" when nothing does.
    commands is what would run, each as its words."""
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
        if word in OWN_VERBS and any(word in words(" ".join(command)) for command in commands) and re.match(r"\s+\w", rest[found.end():]):
            continue
        return f'his answer has a condition or a no in it, "{word}": {quoted(text)}'
    for sentence in re.findall(r"[^.!?\n]+\?", rest):
        if ASKING.match(opened(sentence)[1]):
            return f"he asked something back: {quoted(text)}"
    said, touched = set(words(text)), targets(commands)
    picked = [one for one in touched if one & said]
    if picked and len(picked) < len(touched):
        return f"he named only part of what it touches, {', '.join(sorted(set().union(*picked) & said))}: {quoted(text)}"
    return ""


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


def read(text, commands=()):
    """What a whole line of his says to "shall I run this?"."""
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
    why = limit(text, commands)
    return Heard("", why) if why else Heard("yes")

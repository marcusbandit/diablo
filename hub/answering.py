"""Whether a new line from the owner answers the question that is open in its conversation.

A question asked with ask_user stays open, with its buttons in his apps and its cards on his
desk, until he really answers it. Each line he says or types while one is open is judged here:

- rule: an option by its number or label ("two", "option three", "Hall A"), or an Always on an
  approval, is a pick at once (questions.parse_answer). So is a whole line that is a clear yes, also with words around it that
  limit nothing ("Yes, you are in control", "Yes, and stop asking. Do it all"), on a question with one yes option (plain_yes).
  A whole line that drops it ("let it go")
  is an answer in his own words. A short line that only asks for time
  ("give me a moment", "let me think", "hold on") and a question about the options ("what does
  option two mean?") are no answer, also at once.
- a pick by a bare yes, no or number, or one Jev read out of a line that names nothing of the option, is
  unsure when he was asked something else since the question went up (asked_elsewhere).
- jev: anything else goes to Jev (hub/jev.py), who says which option he chooses, own (a real
  answer in his own words) or no (he defers, asks about the options, or talks about something
  else), and how sure he is. He gets the question, its options and the line, nothing else. It
  waits at most questions.judge_timeout seconds.

A choice counts only when Jev is sure of it (PICK_SURE, OWN_SURE), and surer still when a wrong yes could
cost him: an approval, a purchase, a merge, a message (weighty). Anything below that is unsure, and
unsure is never an answer.

A pick or an answer in his own words is recorded on the question, which closes it and takes the
cards down. Everything else, a timeout or a failed call included, leaves the question open and the
cards up; the brain's turn then carries a note saying so, so it never withdraws the question for a
line that did not answer it.

A question in plain words about a command as root (questions.clean_command) is stricter: no model reads
the answer, and his very next line settles it. A clear yes or no that can only be meant for it answers it.
Anything else closes it, and the turn carries a note with the reason.
"""

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field

from . import answerwindow, db, doors, jev, money, needs, owner, parts, personas, plainyes, questions, sections, settings

logger = logging.getLogger(__name__)

TIMEOUT_S = 2.5
DEFER_WORDS = 14
LINE_CHARS = 600
CARD_SAID_S = 15 * 60

PICK_SURE = 0.65
OWN_SURE = 0.6
NO_SURE = 0.7
WEIGHTY_SURE = 0.9
UNCHECKED = "unchecked"
ASKING = {"shall", "should", "can", "may", "could", "would", "want", "wants", "did", "does", "me", "now", "still", "so", "sir", "right", "to", "we", "are", "you", "sure", "good", "skal", "må", "kan", "jeg", "nu"}
SMALL = {"the", "for", "with", "from", "into", "out", "off", "and", "too", "all", "new", "put", "get", "til", "med", "fra", "ind", "ud"}
GO_ON = {"go", "ahead", "do", "it", "that", "this", "them", "one", "ones", "put", "in", "proceed", "continue", "start", "run", "yes", "no", "det", "den", "gør"}
# The ways to ask for a card's own thing without naming it: "Ready to go?"
GO_SAYS = (GO_ON | {"ready", "approve", "happy", "klar"}) - {"yes", "no", "run", "start", "them", "ones"}
# How it stands, and small words that name no other thing: "They passed. Shall I merge the fix now?"
STANDS = {"green", "ready", "check", "checks", "tests", "files", "lines", "commits", "passed", "pass", "passing", "done", "finished", "status", "yet", "has", "have", "been",
          "everything", "looks", "pr", "pull", "request", "then", "since", "is", "was", "fix", "change", "changes", "tonight", "today", "happy",
          "they", "these", "those", "there", "its", "it's", "they're", "the", "for", "with", "from", "in", "on", "at", "of", "til", "med", "fra", "i", "på", "grøn",
          "klar", "færdig", "away", "straight", "off"}
# What a merge card may be called without its name, and what is a thing of its own on any other card.
MERGED = {"files", "lines", "commits", "tests", "check", "checks", "fix", "change", "changes", "pr", "pull", "request"}
# Words for something else than the card: "Shall I put that right?"
OTHER_RE = re.compile(r"\bthat one\b|\bput (?:it|that|this|them|things) right\b", re.I)
# How a sentence asks whether something has happened or how it stands, which a yes to a card never answers.
HAPPENED_RE = re.compile(r"^\W*(?:(?:so|and|ok|okay|but|well|oh|sir|then)\W+)*(?:did(?! you want)|has|have|had|was|were|is|isn't|er|har|blev|when|which|who|what|how|why|where)\b", re.I)
# The short form of a question between things: "Which project?" for "Which project gets the new thread?".
WHICH_RE = re.compile(r"^(?:which|who|what|where|when)\b", re.I)
WAS = {"did", "has", "have", "had", "was", "were", "har", "blev"}
# Words that ask for leave, or say where a merge goes when the card does not.
MAY_I_RE = re.compile(r"\b(?:is (?:it|that) |(?:are )?(?:we|you) )?(?:all )?(?:ok(?:ay)?|fine|alright|all right|good|set)(?: with you)? (?:if i|for me to|to)\b", re.I)
# "Is that okay with you?" asks to go on.
LEAVE_RE = re.compile(r"^\W*is (?:it|that|this) (?:all )?(?:ok(?:ay)?|fine|alright|right)(?: (?:with|by) you)?(?:,? sir)?\W*$", re.I)
INTO_MAIN_RE = re.compile(r"\binto main\b", re.I)
NUMBERS = {word: str(number) for number, word in enumerate("""two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen
seventeen eighteen nineteen twenty""".split(), 2)}
NUMBERS_RE = re.compile(rf"\b(?:{'|'.join(NUMBERS)})\b", re.I)
# A number that only counts something names nothing.
COUNTED_RE = re.compile(r"\d+(?:[.,:]\d+)*\s*(?:%|(?:of|out of|/)\s*\d+|(?:new |changed |more |of the )?(?:checks?|tests?|files?|lines?|commits?|attachments?|photos?|pages?|messages?|items?"
                        r"|people|seconds?|minutes?|hours?|days?|weeks?|months?|years?|times|[kmgt]i?b)\b)|\b(?:clos|fix|solv)(?:es|ed)? #?\d+", re.I)
OWN, NO, SOME = "own", "no", "some"
OWN_MEANS = "he really answers the question, but with something that is none of the options, or with a condition"
NO_MEANS = "he does not answer it: he hesitates, asks for time, asks something back, only comments, or talks about something else"
WEIGHTY_RE = re.compile(
    r"\b(?:buy|order|pay|purchas|subscrib|book(?:s|ed|ing)?\b|merg|deploy|ship|releas|publish|post|send|repl[yi]|delet|remov|eras|wip(?:e|ing)|overwrit"
    r"|cancel|install|uninstall|reboot|restart|shut(?:ting)? ?down|root|sudo|approv|allow|live\b(?! view)|køb|bestil|betal|slet)", re.I)

DEFER_RE = re.compile(
    r"\b(give me (a|one|some) (moment|minute|min|sec|second|bit)( more)?|(one|a|just a) (moment|minute|min|sec|second)"
    r"|let me (think|see|check|look|mull|sleep on)|i( need| have| want)? to think|need (a|some|more) time"
    r"|thinking( about)?|think about|hold on|hang on|wait|not (yet|sure yet)|i'?ll (think|get back|decide|let you know)"
    r"|in a (moment|minute|bit)|vent|et (øjeblik|sekund)|lad mig (tænke|se)|jeg skal (lige )?tænke)\b")
DEFER_REST = set("""to about this that it the a please sir diablo milim ok okay just so i me let need more bit think
first yeah yes actually on for now still hmm hmmm um umm uh er well one sec moment""".split())
CLARIFY_RE = re.compile(
    r"\b(mean|meaning|means|difference|differ|explain|tell me more|more about|what is|what's|whats|what are"
    r"|what does|how does|which is|hvad betyder|forskel)\b")


@dataclass
class Verdict:
    kind: str
    choices: list = field(default_factory=list)
    always: bool = False
    by: str = "rule"
    why: str = ""

    @property
    def answers(self):
        return self.kind in ("pick", "own", "plain")


def _on():
    return str(settings.get("questions.judge") or "on").strip().lower() not in ("0", "off", "false", "no")


def timeout():
    try:
        return max(0.2, float(settings.get("questions.judge_timeout") or TIMEOUT_S))
    except (TypeError, ValueError):
        return TIMEOUT_S


def names_an_option(question, words):
    """Whether the line mentions an option by a number in range or a word of its label."""
    options = question.get("options") or []
    for word in words:
        value = int(word) if word.isdigit() else questions.NUMBER_WORDS.get(word)
        if word in ("one", "to", "en", "fire"):
            value = None
        if value is not None and 1 <= value <= len(options):
            return True
    label_words = {w for o in options for w in questions._words(o.get("label")) if w not in questions.FILLER and len(w) > 2}
    return bool(label_words.intersection(words))


def by_sound(question, text):
    """The one option a short line names by a word that sounds like its label though speech to text
    spelled it otherwise ("I like the auto better" for Ado), or None. Never on a no or a question."""
    words = questions._words(text)
    if not words or len(words) > questions.REPLY_WORDS + 4 or NOT_RE.search(" ".join(words)):
        return None
    if words[0] in ("what", "which", "how", "why", "whats", "is", "does", "hvad", "hvilken"):
        return None
    if str(text).strip().endswith("?"):
        return None
    labels = [str(o.get("label") or "") for o in question.get("options") or []]
    named = {index for index, label in enumerate(labels) if answerwindow.heard_as(text, answerwindow.names_in(label))}
    return named.pop() if len(named) == 1 else None


NOT_RE = re.compile(r"\b(not|no|never|don'?t|dont|neither|nor|but|except|instead|rather|without|other|ikke|nej|aldrig)\b")


def by_rule(question, text, spoken=False):
    """The verdict the rules alone can give, or None when the line needs Jev. spoken: the line
    came through speech to text, so an option named by sound counts (by_sound)."""
    choices, always = questions.parse_answer(question, text)
    if choices is not None:
        return Verdict("pick", choices, always)
    yes = plain_yes(question, text)
    if yes is not None:
        return Verdict("pick", [yes])
    words = questions._words(text)
    if not words:
        return Verdict("other")
    if question.get("allow_text") and needs.is_let_go(text):
        return Verdict("own")
    normal = " ".join(words)
    if len(words) <= DEFER_WORDS and DEFER_RE.search(normal) and not names_an_option(question, words):
        rest = DEFER_RE.sub(" ", normal).split()
        if all(w in DEFER_REST for w in rest):
            return Verdict("defer")
    asks = str(text).strip().endswith("?") or words[0] in ("what", "which", "how", "why", "whats", "hvad", "hvilken")
    if asks and CLARIFY_RE.search(normal):
        return Verdict("clarify")
    if spoken and not asks and not DEFER_RE.search(normal):
        heard = by_sound(question, text)
        if heard is not None:
            return Verdict("pick", [heard])
    return None


def plain_yes(question, text):
    """The one option that says yes, when his whole line is a clear yes to the question (plainyes.read), with words around it that
    limit nothing: "Yes, you are completely in control right now", "Yes, and stop asking me. Just do it all". Never on a card that
    spends money, where he says what he buys, nor on one he may pick several options of."""
    if question.get("money") or question.get("multi") or question.get("plain"):
        return None
    yeses = [index for index, option in enumerate(question.get("options") or []) if questions._words(option.get("label"))[:1] in (["yes"], ["ja"])]
    if len(yeses) != 1:
        return None
    return yeses[0] if plainyes.read(text, asked=str(question.get("question") or "")).said == "yes" else None


def weighty(question):
    """Whether a wrong yes to this question could cost him: it approves or sets off something, or its words say so."""
    said = [question.get("question")] + [option.get("label") for option in question.get("options") or []]
    return bool(question.get("approval") or question.get("action") or WEIGHTY_RE.search(" ".join(str(each or "") for each in said)))


def _option(option):
    detail = questions._flat(option.get("description"), 160)
    return questions._flat(option.get("label"), 80) + (f" ({detail})" if detail else "")


def state(question, text):
    """What Jev reads: the question, its options and his line."""
    named = "; ".join(f"{index + 1}. {_option(option)}" for index, option in enumerate(question.get("options") or []))
    return (f"The assistant asked {owner.called()} this question: {json.dumps(questions._flat(question.get('question'), 400), ensure_ascii=False)}\n"
            f"Options: {named}\nHis next line, from speech to text that mishears names: "
            f"{json.dumps(questions._flat(text, LINE_CHARS), ensure_ascii=False)}")


def criteria(question):
    """The questions for Jev. When he may pick several, each option is asked about on its own."""
    options = question.get("options") or []
    if not question.get("multi"):
        picks = {f"o{index + 1}": f"he chooses this one, by its name or in other words: {_option(option)}" for index, option in enumerate(options)}
        return {"answer": {"type": "choice", "criteria": {**picks, OWN: OWN_MEANS, NO: NO_MEANS},
                           "instructions": "Does his line answer the question, and with which option. Unsure is no"}}
    asked = {"answer": {"type": "choice", "criteria": {SOME: "he chooses one or more of the options", OWN: OWN_MEANS, NO: NO_MEANS},
                        "instructions": "Does his line answer the question. Unsure is no"}}
    for index, option in enumerate(options):
        asked[f"o{index + 1}"] = {"type": "choice", "criteria": {"yes": "he chooses this option", NO: "he does not choose it, or leaves it out"},
                                  "instructions": f"Whether his line chooses option {index + 1}: {_option(option)}"}
    return asked


def read(answer, question):
    """The verdict in Jev's answer. Not sure enough is unsure, never a pick."""
    if not answer:
        return Verdict("unsure", by="timeout")
    least = WEIGHTY_SURE if weighty(question) else PICK_SURE
    got = answer.get("answer")
    if got in (NO, OWN):
        kind, least = ("own", OWN_SURE) if got == OWN else ("other", NO_SURE)
        return Verdict(kind if jev.sure(answer, "answer", least) else "unsure", by="jev")
    if not jev.sure(answer, "answer", least):
        return Verdict("unsure", by="jev")
    count = len(question.get("options") or [])
    if question.get("multi"):
        each = [jev.sure(answer, f"o{index + 1}", least) for index in range(count)]
        choices = [index for index, said in enumerate(each) if said == "yes"]
        return Verdict("pick", choices, by="jev") if got == SOME and choices and all(each) else Verdict("unsure", by="jev")
    choices = [index for index in range(count) if got == f"o{index + 1}"]
    return Verdict("pick", choices, by="jev") if choices else Verdict("unsure", by="jev")


def ask(question, text):
    return jev.choose(state(question, text), criteria(question), timeout(), origin="jev answer", again=jev.again_s())


async def judge(question, text, spoken=False):
    """Whether this line answers the question. Never raises; a slow or failed call is no answer."""
    found = by_rule(question, text, spoken)
    if found is not None:
        return found
    if not _on():
        return Verdict("unsure", by="off")
    call = asyncio.get_running_loop().run_in_executor(None, ask, question, text)
    try:
        verdict = read(await asyncio.wait_for(call, timeout() + 0.2), question)
    except asyncio.TimeoutError:
        logger.info("answer judge timed out for %s", question.get("id"))
        return Verdict("unsure", by="timeout")
    except Exception as error:
        logger.info("answer judge failed for %s: %s", question.get("id"), error)
        return Verdict("unsure", by="error")
    logger.info("answer judge for %s: %s %s", question.get("id"), verdict.kind, verdict.choices)
    return verdict


async def match(conv, text, judged=True, spoken=False, about="", to=None, skip=None, unheard=(), window=None, called=None, before=None,
                room=sections.MAIN_ID, cards=(), later=()):
    """The question in conv he was asked last and the verdict on this line, or (None, None). In the main
    conversation the questions the hub asks about task cards count too. judged false keeps to the rules,
    for lines that are not his, like another agent's. about, to, skip and unheard tell whether his line can be meant
    for a question in plain words (questions.astray). window is the persona whose spoken question the line
    answers, and then it answers nobody else's. called is the persona he said it to: their own question
    goes before the other one's, and a line that drops one ("let it go") never drops the other one's.

    A question in plain words is held against every line, whoever of the two it was for, since only his very
    next one may answer it. One that was for the other persona then still answers their own question.

    before is when he wrote a line that waited in the queue (hub/lineup.py): what he was asked after that he had
    not seen, so the line neither answers nor closes it.

    room is the section he says it in, and cards are the ids of the questions on the message it replies to.
    later is what he was told since in a room that keeps its own lines."""
    if judged:
        questions.take_back(conv, text)
    found = [question for question in open_in(conv) if before is None or questions.seen_at(question) <= before]
    if judged:
        for question in found[1:]:
            if question.get("plain"):
                questions.close(question, "he was asked something else before he answered it")
    plain = verdict = None
    if found and found[0].get("plain"):
        plain = found[0]
        verdict = settle(plain, text, about, to or personas.named(text), skip, unheard, spoken) if judged else Verdict("other", by="unjudged")
        if verdict.answers or questions.whose(plain) == (window or called or questions.whose(plain)):
            return plain, verdict
    found = [q for q in found if not q.get("plain") and questions.theirs(q, window)]
    if called and found:
        found.sort(key=lambda q: questions.whose(q) != called)
        if needs.is_let_go(text) and questions.whose(found[0]) != called:
            found = []
    if not found:
        return plain, verdict
    if not judged:
        verdict = by_rule(found[0], text)
        verdict = verdict if verdict is not None and verdict.kind == "pick" else Verdict("other", by="unjudged")
    else:
        verdict = await judge(found[0], text, spoken)
    where = None if spoken and weighty(found[0]) else room
    if verdict.kind == "pick" and found[0]["id"] not in cards and not (about and _is_for(found[0], about, _lines(found[0], conv, where, skip))):
        if not names_its_pick(found[0], text, verdict, spoken, _asked_words(found[0], conv, where, about, later, skip)) and (
                asked_elsewhere(found[0], conv, where, about, later=later, to=questions.whose(found[0]) if questions.whose(found[0]) in (called, window) else None)
                or weighty(found[0]) and moved_on(found[0], conv, where, skip)):
            return found[0], Verdict("unsure", by="asked since")
    return found[0], verdict


def names_its_pick(question, text, verdict, spoken=False, besides=()):
    """Whether his line says in words which option it takes. A bare yes, no or number does not, and neither does a line Jev
    read as a yes that could cost him. besides are the words of what else he was asked: they tell nothing apart."""
    options = question.get("options") or []
    taken = {word for index in verdict.choices for word in questions._words(options[index].get("label"))}
    said = set(questions._words(text)) - questions.FILLER - questions.POLITE - questions.NEGATIONS - set(questions.NUMBER_WORDS) - questions.ANSWER_ONLY
    said = {word for word in said if not word.isdigit() and word not in besides}
    left = " ".join(word for word in questions._words(text) if word not in besides)
    if any(len(word) > 2 and word in taken for word in said) or spoken and by_sound(question, left) is not None:
        return True
    return bool(said) and not weighty(question)


def _lines(question, conv, room, skip=None):
    """What was said since this question where he can see it, without the line skip. A room of None is every room, for a
    line he speaks: he hears them all."""
    lines = _since(question, room)
    if str(conv).startswith("web-"):
        lines = (line for line in db.messages_since(questions.stamp(question)) if (line["meta"] or {}).get("chat") == conv[len("web-"):])
    return [line for line in lines if skip is None or line["id"] != skip]


def _asked_words(question, conv, room, about="", later=(), skip=None):
    """The words of everything else he was asked since this question."""
    moment = questions.stamp(question)
    lines = _lines(question, conv, room, skip)
    kept = _only_about(question, lines)
    texts = [about, *later, *(line["text"] for line in lines
                              if line["role"] != "user" and not ((_shows(line, question) or kept) and _fits(line["text"], question)))]
    asked = [part for text in texts for part in questions_in(text) if not is_it(part, question)]
    asked += [str(each.get("question") or "") for each in questions.live(None) if each["id"] != question["id"] and questions.seen_at(each) > moment]
    return {word for part in asked for word in questions._words(part)}


def moved_on(question, conv, room=sections.MAIN_ID, skip=None):
    """Whether he said something since he was last asked this, so a bare yes may be for what came back."""
    said, lines = False, _lines(question, conv, room, skip)
    kept = _only_about(question, lines)
    for line in lines:
        if line["role"] == "user":
            said = True
        elif any(is_it(part, question) for part in questions_in(line["text"])) or kept and _asks_again(line, question) or _shows(line, question):
            said = False
    return said


def _doing(question):
    """The question and its options that do something, as one text."""
    options = question.get("options") or []
    return " \n".join(str(each or "") for each in (question.get("question"), *(option.get(key) for index, option in enumerate(options) if not leaves_it(question, index)
                                                                              for key in ("label", "description"))))


def _numbers(text, card=""):
    """The numbers a text names something by. A price names nothing beside a card that has none."""
    text = COUNTED_RE.sub(" ", NUMBERS_RE.sub(lambda found: NUMBERS[found[0].lower()], str(text or "")))
    return set(re.findall(r"\d+", text if money.SUM.search(card) else money.SUM.sub(" ", text)))


def _names_a_number(text, question):
    """Whether a text names a number the card does not."""
    card = _doing(question)
    return not _numbers(text, card) <= _numbers(card, card)


def _acts(text):
    """What a text would do, by its verbs: merg, delet, send."""
    return {found[0].lower() for pattern in (WEIGHTY_RE, COSTLY_RE) for found in pattern.finditer(str(text or ""))}


def _says_no(text, question):
    """Whether a text speaks of leaving it: "Shall I leave it open?", "You don't want me to?". Not when the question itself does."""
    return any(word in LEAVES | CALLS_OFF or word.endswith("n't") for word in set(questions._words(text)) - set(questions._words(question.get("question"))))


def _only_about(question, lines):
    """Whether nothing in these lines names anything the card does not, and he did not turn it down, so an "it" in them is
    what the card asks about."""
    known = _telling(_doing(question)) | GO_SAYS | STANDS
    return all({word for word in _telling(line["text"]) if not word.isdigit()} <= known and not _names_a_number(line["text"], question)
               and not (line["role"] == "user" and _says_no(line["text"], question)) for line in lines)


def _asks_again(line, question):
    """Whether a line of hers asks for this once more, in other words."""
    return line["role"] != "user" and bool(questions_in(line["text"])) and _fits(line["text"], question)


def _shows(line, question):
    return any(questions.asks(each) and each.get("id") == question["id"] for each in (line["meta"] or {}).get("objects") or [])


def _fits(text, question):
    """Whether everything a text asks can be this question in other words: it shares a telling word, or only says to go on.
    When a wrong yes could cost him it has to ask for the same action, and the text names no number the card does not."""
    if costly(question):
        return not _names_a_number(text, question) and all(is_it(part, question) or _asks_for_it(part, question) for part in questions_in(text))
    options = [option.get("label") for index, option in enumerate(question.get("options") or []) if not leaves_it(question, index)]
    known = {word for said in (question.get("question"), *options) for word in _telling(said) if len(word) > 2 and word not in SMALL}
    return all(_telling(part) & known or _telling(part) <= GO_ON for part in questions_in(text))


def _asks_for_it(part, question):
    """Whether a sentence asks for just what a yes to this question does: only to go on, or the same action, with nothing
    named the card does not name and in the same order."""
    doing = _doing(question)
    if LEAVE_RE.match(part):
        return True
    if OTHER_RE.search(part):
        return False
    part = MAY_I_RE.sub("shall i", part)
    if not re.search(r"\binto\b", doing, re.I):
        part = INTO_MAIN_RE.sub(" ", part)
    which = questions._words(part)[:1] == questions._words(question.get("question"))[:1] and WHICH_RE.match(part) and not _was_done(part, question)
    if _says_no(part, question) or HAPPENED_RE.match(part) and not which:
        return False
    said = _telling(part)
    if said <= GO_SAYS:
        return True
    acts = _acts(doing)
    shared = said & _telling(question.get("question")) - STANDS
    if not (_acts(part) <= acts and (_acts(part) or shared & {"run", "start"} and said <= GO_SAYS | _telling(doing)) if acts else shared):
        return False
    asked = questions._words(question.get("question"))
    stands = STANDS if re.search(r"\bmerg", doing, re.I) else STANDS - MERGED
    named = [word for word in questions._words(part) if word in said - stands - GO_SAYS]
    places = [asked.index(word) for word in named if word in asked]
    return set(named) <= _telling(doing) and places == sorted(places)


def _is_for(question, about, lines=()):
    """Whether the text his line answers asks this question. lines are what was said since."""
    return asks_about(about, question) or _said_with(question, about) or bool(questions_in(about)) and weighty(question) and _only_about(question, lines) and any(
        " ".join(str(about).split()) in " ".join(line["text"].split()) and _asks_again(line, question) for line in lines)


def asked_elsewhere(question, conv, room=sections.MAIN_ID, about="", to=None, later=()):
    """Whether he was asked something else after this question, so a short answer may be for that. about, the text his line
    answers, settles it when it holds this question's words."""
    if about and _is_for(question, about, _lines(question, conv, room)):
        return False
    if about and ASKS_RE.search(about):
        return True
    if any(ASKS_RE.search(text) and not asks_about(text, question) for text in later):
        return True
    if conv == questions.MAIN:
        return asked_since(question, room, to)
    if str(conv).startswith("web-"):
        return _asks_in(question, _lines(question, conv, room), to)
    moment = questions.stamp(question)
    return any(questions.seen_at(each) > moment and questions.theirs(each, to) for each in questions.live(conv)) \
        or room != sections.MAIN_ID and _asks_in(question, [line for line in _since(question, room) if room is None or (line["meta"] or {}).get("section") == room], to)


def _said_with(question, text):
    """Whether these words stand in the reply that showed the card of this question, which may ask it in other words."""
    said = " ".join(str(text).split())
    if weighty(question) and not _fits(text, question):
        return False
    return any(said in " ".join(line["text"].split()) and not (weighty(question) and _names_a_number(line["text"], question))
               for line in db.messages_since(questions.stamp(question)) if _shows(line, question))


def questions_in(text):
    """The sentences of a text that ask something."""
    return [part for part in re.split(r"(?<=[.!?\uff1f])\s*(?![A-Za-z0-9_])|\n+", str(text or "")) if ASKS_RE.search(part)]


def _telling(text):
    return set(questions._words(text)) - questions.FILLER - questions.POLITE - ASKING


def _was_done(part, question):
    """Whether a sentence speaks of what was done and the question does not: "Which one did I delete?"."""
    return bool(set(questions._words(part)) & WAS - set(questions._words(question.get("question"))))


def is_it(part, question):
    """Whether a sentence asks this very question: the same telling words in the same order and no other, and not whether it
    was done already."""
    wanted, given = (list(dict.fromkeys(word for word in questions._words(said) if word in _telling(said))) for said in (question.get("question"), part))
    return bool(wanted) and wanted == given and (not HAPPENED_RE.match(str(part)) or HAPPENED_RE.match(str(question.get("question"))) is not None
                                                 and not _was_done(part, question))


def asks_about(text, question):
    """Whether a text asks this question and nothing else."""
    asked = questions_in(text) or [text]
    return all(is_it(part, question) for part in asked)


def settle(question, text, about="", to=None, skip=None, unheard=(), spoken=False):
    """The verdict on his line after a plain question: plain when it is a clear yes or no to it, else the
    question is closed here with the reason."""
    why = questions.astray(question, about, to, skip, unheard, spoken)
    heard = questions.hears(question, text)
    if not why and heard.said:
        return Verdict("plain")
    why = why or heard.why
    questions.close(question, why)
    return Verdict("other", why=why)


def open_in(conv):
    """The questions a line in conv may answer, the one he was asked last first."""
    if conv != questions.MAIN:
        return questions.live(conv)
    return [q for q in questions.live() if q["conv"] == conv or q.get("about")]


def record(question, verdict, text, source):
    """Records a verdict that answers on its question; the answered question, or None when it cannot count.
    A pick Jev read from a longer line keeps his words beside it when the question takes words."""
    if verdict.kind == "plain":
        return questions.heard(question, text, source)
    words = ""
    if verdict.kind == "own" or (verdict.by == "jev" and question.get("allow_text")):
        words = text
    if verdict.kind == "own" and not question.get("allow_text"):
        return None
    try:
        return questions.choose(question, verdict.choices, words, source, always=verdict.always)
    except questions.Problem:
        return None


COSTLY_RE = re.compile(
    r"\b(?:push|transfer|trash|format|reset|drop|purge|clear|empty|discard|destroy|send money|donat|tip\b|sign(?:s|ed|ing)?\b|share|grant|unlock|disable|turn off|publicer|udgiv|fjern|send"
    r"|call\b|text\b|forward|invit|accept|upgrad|renew|commit|kill|public\b|door\b|gate\b|let \w+ in\b|ring til|opgrader|forny|accepter|åbn"
    r"|spen[dt]\b|costs?\b|price|wire\b|sell\b|rent\b|migrat|\bbin\b|charge\b(?! (?:the |your |my )?(?:phone|watch|laptop|headphones|battery))|withdraw|unsubscri"
    r"|stop\b(?! (?:the |this |my )?(?:music|timer|alarm|song|video|track|radio|playback|countdown))|revert|roll(?:ing)? ?back|undo\b|access\b|flet|hæv\b|afmeld|træk\b|adgang"
    r"|overfør|del\b|nulstil|tøm|afbestil|installer|afinstaller|genstart)", re.I)
LEAVES = questions.NEGATIONS | {"leave", "keep", "wait", "later", "lad", "behold", "vent"}
CALLS_OFF = {"cancel", "skip", "stop", "annuller"}
SAFE_KINDS = {"reminder", "proactive"}
FOR_A_THREAD = {"t3_held", "t3_pick"}


def costly(question):
    """Whether a yes to this question runs a command as root, approves or sets off something, spends money, or deletes, sends or merges."""
    action = question.get("action") or {}
    if action.get("kind") in SAFE_KINDS and action.get("checkin") not in FOR_A_THREAD:
        return False
    options = question.get("options") or []
    said = " ".join(str(each or "") for each in (question.get("question"), *(option.get(key) for option in options for key in ("label", "description"))))
    # A card about an ordinary step on his desktop carries an approval but sets nothing off by itself: only its words can make it costly.
    weighs = not question.get("ordinary") and weighty(question)
    return bool(question.get("plain") or money.spends(question) or weighs or COSTLY_RE.search(said) or WEIGHTY_RE.search(said)
                or money.SUM.search(said))


def leaves_it(question, index):
    """Whether an option leaves things as they are, by the word it starts with: "No, keep it", "Leave it open". A bare
    "Cancel" does too, unless the question is about calling something off."""
    first = [questions._words(option.get("label"))[:2] for option in question.get("options") or []]
    asked = questions._words(question.get("question"))
    stays = [each[:1] != [] and (each[0] in LEAVES and not (each[0] == "leave" and "leave" in asked) or each == ["let", "it"]) for each in first]
    words = questions._words((question.get("options") or [])[index].get("label"))
    return stays[index] or len(words) == 1 and words[0] in CALLS_OFF and not any(stays) and words[0] not in asked


def only_no(text):
    """Whether a whole line says no and nothing more."""
    words = questions._words(text)
    return bool(questions.NEGATIONS.intersection(words)) and not set(words) - questions.NEGATIONS - questions.FILLER - questions.POLITE


def unknown_voice(question, voice, text="", choices=None):
    """Whether this line would say yes to a costly question in a voice the ears could not tell. A no always counts."""
    if not question or voice != UNCHECKED or not costly(question) or needs.is_let_go(text):
        return False
    if question.get("plain"):
        return questions.hears(question, text).said != "no"
    options = question.get("options") or []
    if choices is None:
        choices, _ = questions.parse_answer(question, text)
    if not choices:
        return not only_no(text)
    return not all(leaves_it(question, index) for index in choices)


def voice_note(question):
    """The note on a turn whose line was too short to tell by the voice whose yes it is."""
    if question.get("plain"):
        return ("[his line was too short to tell his voice, so when it was a yes to your question about running a command as root, it does not "
                "count: call ask_user with that question again and ask him to answer in a whole sentence.]")
    return (f"[question {question['id']} is still open: his line was too short to tell his voice, and a yes to this one has to be told. When this "
            "line is his answer to it, ask him for the answer in a whole sentence, or a tap on the card.]")


def elsewhere_note(question):
    """The note on a turn whose line would answer a card that counts only from a device he paired or his Telegram."""
    if not questions.barred(question):
        return None
    return (f"[question {question['id']} is still open: he can answer it only on his phone, in the web app or in Telegram, not by voice "
            "at the desk. When this line is his answer to it, tell him so.]")


def money_note(question):
    """The note on a turn from a chat app whose line would answer a card that spends money."""
    if not money.spends(question):
        return None
    return (f"[question {question['id']} spends money and is still open: he can answer it only in his own app, never in a chat app. When this "
            "line is his answer to it, tell him so.]")


def still_open_note(question, verdict):
    """The note on a turn whose line left the question open."""
    if verdict is None or verdict.answers or question is None or verdict.by == "unjudged":
        return None
    if question.get("plain"):
        return (f"[the command you asked him about in question {question['id']} may not run: {verdict.why}. Answer his line. When he still wants it, "
                "ask again with ask_user, question and command.]")
    if verdict.kind in ("unsure",):
        return (f"[question {question['id']} is still open with its options on his screen. Only if this line really "
                "answers it, carry on from his answer and cancel_question it; otherwise leave it open.]")
    return (f"[question {question['id']} is still open with its options on his screen: this line does not answer it. "
            "Leave the question and its cards up, do not cancel_question it or hide them.]")


# Cards whose yes the hub carries out itself (the "own card" hook). Each sits in a conversation of its own, so several can
# wait and no later question takes the place of one.

def cards(now=None):
    """The cards that wait for him, newest first."""
    return [each for each in questions.pending(now=now) if parts.ask("own card", each)]


ASKS_RE = re.compile(r"[?\uff1f](?![A-Za-z0-9_])")


def _since(question, room):
    """Every line since this question went up in the main conversation and in the room he answers from. Another chat of the
    web app is a conversation of its own."""
    for line in db.messages_since(questions.stamp(question)):
        meta = line["meta"] or {}
        if (room is None or meta.get("section", sections.MAIN_ID) in (sections.MAIN_ID, room)) and meta.get("chat") in (None, "", "scratch", questions.MAIN):
            yield line


def asked_since(question, room=sections.MAIN_ID, to=None, now=None, lines=True):
    """Whether he was asked anything else after this question the hub put to him itself, a card or an offer, so his answer
    may be for that: another question that waits, counted from when he could read it, or, as lines says, a line with one
    where he can see it (_since). to: only what that persona asked counts."""
    moment = questions.stamp(question)
    if any(questions.seen_at(each) > moment and questions.theirs(each, to) and not doors.apart(each["conv"])
           for each in questions.live(None, now)):
        return True
    return bool(lines) and _asks_in(question, _since(question, room), to)


def _asks_in(question, lines, to=None):
    """Whether one of these lines asks him anything but this question."""
    lines = list(lines)
    kept = _only_about(question, lines)
    for line in lines:
        blocks = [each for each in (line["meta"] or {}).get("objects") or [] if questions.asks(each)]
        if line["role"] == "user" or to and personas.of_message(line) != to:
            continue
        if any(each.get("id") == question["id"] for each in blocks):
            if weighty(question) and not _fits(line["text"], question):
                return True
            continue
        if blocks or ASKS_RE.search(line["text"]) and not asks_about(line["text"], question) \
                and not (kept and _asks_again(line, question)):
            return True
    return False


def card_said(text, to=None, now=None, room=sections.MAIN_ID):
    """(the card, the choice) for a short yes or no right after one went up, else (None, None). Once he has said anything
    else or was asked anything else, the yes may be for that, and with several cards up only a tap can say which. room is
    the section he says it in."""
    now = time.time() if now is None else now
    found = [each for each in cards(now) if questions.theirs(each, to)]
    if len(found) != 1 or now - questions.stamp(found[0]) > CARD_SAID_S:
        return None, None
    card = found[0]
    choices, _ = questions.parse_answer(card, text)
    choice = choices[0] if choices else {"yes": 0, "no": 1}.get(_short(text))
    if choice not in (0, 1):
        return None, None
    if asked_since(card, room, now=now) or not _left_at(card, room):
        return None, None
    return card, choice


def _short(text):
    """"yes" or "no" for a line that is that and no more. A longer one goes to the brain."""
    return plainyes.read(text).said if len(plainyes.words(text)) <= 4 else ""


def _left_at(card, room):
    """Whether he said nothing since the card went up in the main conversation, or in the room he answers from. Any other
    room must also hold the reply to the turn that put the card up, or what he reads there last is older than the card."""
    replied = room == sections.MAIN_ID
    for line in _since(card, room):
        if line["role"] == "user":
            return False
        replied = replied or (line["meta"] or {}).get("section") == room
    return replied

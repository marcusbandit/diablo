"""Whether a new line from the owner answers the question that is open in its conversation.

A question asked with ask_user stays open, with its buttons in his apps and its cards on his
desk, until he really answers it. Each line he says or types while one is open is judged here:

- rule: an option by its number or label ("two", "option three", "Hall A"), or an Always on an
  approval, is a pick at once (questions.parse_answer), and a whole line that drops it ("let it go")
  is an answer in his own words. A short line that only asks for time
  ("give me a moment", "let me think", "hold on") and a question about the options ("what does
  option two mean?") are no answer, also at once.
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
OWN, NO, SOME = "own", "no", "some"
OWN_MEANS = "he really answers the question, but with something that is none of the options, or with a condition"
NO_MEANS = "he does not answer it: he hesitates, asks for time, asks something back, only comments, or talks about something else"
WEIGHTY_RE = re.compile(
    r"\b(?:buy|order|pay|purchas|subscrib|book|merg|deploy|ship|releas|publish|post|send|repl[yi]|delet|remov|eras|wip(?:e|ing)|overwrit"
    r"|cancel|install|uninstall|reboot|restart|shut(?:ting)? ?down|root|sudo|approv|allow|live\b|køb|bestil|betal|slet)", re.I)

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


async def match(conv, text, judged=True, spoken=False, about="", to=None, skip=None, unheard=(), window=None, called=None, before=None):
    """The question in conv he was asked last and the verdict on this line, or (None, None). In the main
    conversation the questions the hub asks about task cards count too. judged false keeps to the rules,
    for lines that are not his, like another agent's. about, to, skip and unheard tell whether his line can be meant
    for a question in plain words (questions.astray). window is the persona whose spoken question the line
    answers, and then it answers nobody else's. called is the persona he said it to: their own question
    goes before the other one's, and a line that drops one ("let it go") never drops the other one's.

    A question in plain words is held against every line, whoever of the two it was for, since only his very
    next one may answer it. One that was for the other persona then still answers their own question.

    before is when he wrote a line that waited in the queue (hub/lineup.py): what he was asked after that he had
    not seen, so the line neither answers nor closes it."""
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
        return found[0], verdict if verdict is not None and verdict.kind == "pick" else Verdict("other", by="unjudged")
    return found[0], await judge(found[0], text, spoken)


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
        if meta.get("section", sections.MAIN_ID) in (sections.MAIN_ID, room) and meta.get("chat") in (None, "", "scratch", questions.MAIN):
            yield line


def asked_since(question, room=sections.MAIN_ID, to=None, now=None, lines=True):
    """Whether he was asked anything else after this question the hub put to him itself, a card or an offer, so his answer
    may be for that: another question that waits, counted from when he could read it, or, as lines says, a line with one
    where he can see it (_since). to: only what that persona asked counts."""
    moment = questions.stamp(question)
    if any(questions.seen_at(each) > moment and questions.theirs(each, to) and not doors.apart(each["conv"])
           for each in questions.live(None, now)):
        return True
    for line in _since(question, room) if lines else ():
        blocks = [each for each in (line["meta"] or {}).get("objects") or [] if questions.asks(each)]
        if line["role"] == "user" or any(each.get("id") == question["id"] for each in blocks) or to and personas.of_message(line) != to:
            continue
        if blocks or ASKS_RE.search(line["text"]):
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

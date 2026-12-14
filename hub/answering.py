"""Whether a new line from Marcus answers the question that is open in its conversation.

A question asked with ask_user stays open, with its buttons in his apps and its cards on his
desk, until he really answers it. Each line he says or types while one is open is judged here:

- rule: an option by its number or label ("two", "option three", "Hall A"), or an Always on an
  approval, is a pick at once (questions.parse_answer), and a whole line that drops it ("let it go")
  is an answer in his own words. A short line that only asks for time
  ("give me a moment", "let me think", "hold on") and a question about the options ("what does
  option two mean?") are no answer, also at once.
- model: anything else goes to a one-shot Haiku call that says pick (and which option), own (a
  real answer in his own words) or no (he defers, asks about the options, or talks about
  something else). It waits at most questions.judge_timeout seconds.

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
from dataclasses import dataclass, field

from . import answerwindow, personas, questions, settings, threads, waiting

logger = logging.getLogger(__name__)

TIMEOUT_S = 2.5
DEFER_WORDS = 14
LINE_CHARS = 600

SYSTEM = """You decide whether Marcus's newest line answers an open question that his assistant asked him with numbered options. Reply with one JSON object and nothing else:
{"verdict": "pick", "options": [N]} when he chooses an option, by its number, its label, or a paraphrase of it (N counts from 1);
{"verdict": "own"} when he gives a real answer to the question in his own words that is none of the options;
{"verdict": "no"} when the line does not answer the question: he asks for time or says he is still thinking, he asks about the options or the question, or he talks about something else.
His line is a speech to text transcript that often mishears names: a word that sounds like an option's label ("auto" for Ado) names that option.
When you are unsure, say no."""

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
    """The verdict the rules alone can give, or None when the line needs the model. spoken: the line
    came through speech to text, so an option named by sound counts (by_sound)."""
    choices, always = questions.parse_answer(question, text)
    if choices is not None:
        return Verdict("pick", choices, always)
    words = questions._words(text)
    if not words:
        return Verdict("other")
    if question.get("allow_text") and waiting.is_let_go(text):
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


def prompt(question, text):
    lines = [f"Question: {questions._flat(question.get('question'), 400)}", "Options:"]
    for index, option in enumerate(question.get("options") or []):
        detail = questions._flat(option.get("description"), 160)
        lines.append(f"{index + 1}. {questions._flat(option.get('label'), 80)}" + (f": {detail}" if detail else ""))
    if question.get("multi"):
        lines.append("He may pick more than one.")
    lines.append(f"His line: {json.dumps(questions._flat(text, LINE_CHARS), ensure_ascii=False)}")
    return "\n".join(lines)


def parse(raw, question):
    """The model's verdict, or one of kind no when it said something else."""
    found = re.search(r"\{.*\}", str(raw or ""), re.S)
    if not found:
        return Verdict("other", by="model")
    try:
        data = json.loads(found.group(0))
    except ValueError:
        return Verdict("other", by="model")
    kind = str(data.get("verdict") or "").strip().lower()
    if kind == "own":
        return Verdict("own", by="model")
    if kind != "pick":
        return Verdict("other", by="model")
    picked = data.get("options")
    if picked is None and data.get("option") is not None:
        picked = [data.get("option")]
    count = len(question.get("options") or [])
    choices = []
    for value in picked if isinstance(picked, list) else []:
        try:
            index = int(value) - 1
        except (TypeError, ValueError):
            return Verdict("other", by="model")
        if not 0 <= index < count:
            return Verdict("other", by="model")
        if index not in choices:
            choices.append(index)
    if not choices or (len(choices) > 1 and not question.get("multi")):
        return Verdict("other", by="model")
    return Verdict("pick", choices, by="model")


quick = threads.Quick(SYSTEM, spare=False)
_loop = {"loop": None}


async def judge(question, text, spoken=False):
    """Whether this line answers the question. Never raises; a slow or failed model call is no answer."""
    found = by_rule(question, text, spoken)
    if found is not None:
        return found
    if not _on():
        return Verdict("unsure", by="off")
    call = asyncio.create_task(quick.ask(prompt(question, text)))
    try:
        raw = await asyncio.wait_for(asyncio.shield(call), timeout())
    except asyncio.TimeoutError:
        call.add_done_callback(lambda task: task.exception() if not task.cancelled() else None)
        logger.info("answer judge timed out for %s", question.get("id"))
        return Verdict("unsure", by="timeout")
    except Exception as error:
        logger.info("answer judge failed for %s: %s", question.get("id"), error)
        return Verdict("unsure", by="error")
    finally:
        _prepare()
    verdict = parse(raw, question)
    logger.info("answer judge for %s: %s %s", question.get("id"), verdict.kind, verdict.choices)
    return verdict


async def match(conv, text, judged=True, spoken=False, about="", to=None, skip=None, unheard=(), window=None, called=None):
    """The question in conv he was asked last and the verdict on this line, or (None, None). In the main
    conversation the questions the hub asks about task cards count too. judged false keeps to the rules,
    for lines that are not his, like another agent's. about, to, skip and unheard tell whether his line can be meant
    for a question in plain words (questions.astray). window is the persona whose spoken question the line
    answers, and then it answers nobody else's. called is the persona he said it to: their own question
    goes before the other one's, and a line that drops one ("let it go") never drops the other one's.

    A question in plain words is held against every line, whoever of the two it was for, since only his very
    next one may answer it. One that was for the other persona then still answers their own question."""
    if judged:
        questions.take_back(conv, text)
    found = open_in(conv)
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
        if waiting.is_let_go(text) and questions.whose(found[0]) != called:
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
    A pick the model read from a longer line keeps his words beside it when the question takes words."""
    if verdict.kind == "plain":
        return questions.heard(question, text, source)
    words = ""
    if verdict.kind == "own" or (verdict.by == "model" and question.get("allow_text")):
        words = text
    if verdict.kind == "own" and not question.get("allow_text"):
        return None
    try:
        return questions.choose(question, verdict.choices, words, source, always=verdict.always)
    except questions.Problem:
        return None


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


def watch(loop):
    """Keeps a Haiku process ready while a question is open, so judging his next line pays only the
    model time, and lets it go once nothing is open."""
    _loop["loop"] = loop
    if on_question not in questions.listeners:
        questions.listeners.append(on_question)
    if questions.live():
        loop.call_soon(_prepare)


def on_question(question):
    loop = _loop["loop"]
    if loop is None or loop.is_closed():
        return
    if question.get("state") == "pending":
        loop.call_soon_threadsafe(_prepare)
    else:
        loop.call_soon_threadsafe(_drop)


def _prepare():
    if not _on() or quick.spare is not None or not threads.executable() or not questions.live():
        return
    try:
        quick.spare = asyncio.get_running_loop().create_task(quick._spawn())
    except RuntimeError:
        pass


def _drop():
    if questions.live():
        return
    task, quick.spare = quick.spare, None
    if task is None:
        return

    def kill(done):
        try:
            proc = done.result()
        except BaseException:
            return
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass

    task.add_done_callback(kill)

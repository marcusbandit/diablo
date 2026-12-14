"""The intro line: the first thing he hears after a spoken turn, written by a fast model.

The moment a spoken line reaches the hub, Haiku writes one short sentence that names what he
asked for ("Of course, adding that to the settings page now."). It reads his words as the next line
of the conversation (conversation), and it may choose to say nothing: when he answers a question,
chats or thinks aloud there is no work to wait for, and a line written before the main brain has
thought only risks disagreeing with it. Then no beat plays in its place. The model names the kind of
line first (read), which keeps its own thinking from ever being said, and is told to answer without
thinking it over (AT_ONCE): a thought before the line took a second or two and was what made most
lines miss the budget (#553). It runs beside everything else
the turn does, the main brain included, and the ears say it the moment it is in. The main brain
gets its exact words in the turn's bracket, so it never acknowledges a second time, and only its
final words after the work are spoken (brains.ClaudeSession._read holds every message's words
until it knows no tool call follows them, on every turn).

Gate holds one turn's intro. brains._ask starts it on arrival, opens it once the full brain has
the turn (a direct light change, a desktop act or a locked desk cancels it), and waits on it
just before the main brain's message goes out, at most until the budget runs out. An intro not
written within voice.intro_budget_ms is dropped and the ears' cached beat plays instead. A
main line that is ready before the intro drops it too, so two acknowledgements never play.

A plain general knowledge question ("is Tokyo on the east or the west coast?") is answered by the
intro itself, never stalled with "let me check"; the main brain then repeats those exact words for
the chat, and Gate.repeats keeps them from being said a second time.

Settings: voice.intro (on/off), voice.intro_budget_ms (ms from the line's arrival).
"""

import asyncio
import logging
import random
import re
import time

from . import answerwindow, coach, context, cues, db, japanese, personas, sentences, settings, threads

logger = logging.getLogger("diablo.hub.intro")

MODEL = "claude-haiku-5-5"
EFFORT = "medium"
BUDGET_MS = 2000
SIR_SHARE = 0.25
MAX_CHARS = 160
HEARD_CHARS = 600

SILENT = "SILENT"
SAID_LABELS = ("ORDER", "LOOKUP", "FACT", "PICK")
SILENT_LABELS = ("HIS_ANSWER", "CHAT")
ANY_LABEL = "|".join(SAID_LABELS + SILENT_LABELS)
DASHES = chr(8211) + chr(8212)
LABEL = re.compile(rf"^\s*(?P<cue>\[[a-z ]+\])?\W*(?P<kind>{ANY_LABEL})\b[\s:.*\-{DASHES}]*", re.S)
NEXT_LABEL = re.compile(rf"[\s*]*\b(?:{ANY_LABEL})\b\**\s*(?:[:\-{DASHES}]|$)", re.S)
THINKING = re.compile(r"\bhmm\b|\bwait,? (?:no|i'?m|that)\b|\bnot what he\b"
                      r"|(?:^|[.!?]\s+)(?:so |then |but )?(?:(?:that's|that is|this is) an? (?:request|order|question|answer|pick)"
                      r"|his (?:new )?words|he (?:wants|asks|is asking|is answering))\b", re.I)
TALK_SCAN = 60
TALK_LINES = 8
TALK_S = 1800
TALK_OWN_S = 21600
TALK_LAST_CHARS = 700
TALK_CHARS = 180

RULES = (
    "You write the first thing said aloud the moment Marcus stops speaking. A slower mind gives the full answer in "
    "the same voice a few seconds later, so your line and that answer must sound like one person who followed the "
    "conversation. You get the conversation so far, oldest first, then his new words, a speech to text transcript "
    "that may mishear a word. Read his new words as the next line of that conversation.\n"
    "He is waiting in silence, so never think first: the first thing you write is one of these six labels, whichever "
    "fits at first sight. There are no other labels.\n"
    "ORDER: he wants something done, opened, played, changed, saved, logged, fixed, started or looked into, wants to "
    "be reminded, says yes to something you offered to do, or complains that something does not work. Name what he "
    "asked for: \"ORDER: Of course, adding that to the settings page now.\" or \"ORDER: Certainly, I will look into "
    "why the build failed.\"\n"
    "LOOKUP: he asks something you have to look up or work out: his day, his data, his machines, the weather, the "
    "time, prices, a product, anything recent or anything you are unsure of. Say what you are finding out and never "
    "guess at it: \"LOOKUP: Let me check tomorrow's weather.\"\n"
    "FACT: he asks a plain question of settled general knowledge that needs nothing about him, his things, today or "
    "the news, and that you know for certain. Answer it outright, with no preamble: \"FACT: Tokyo is on the east "
    "coast, on Tokyo Bay.\" Never say you will check such a question.\n"
    "PICK: you offered him a choice and he says which one he wants or likes better. Name the pick: \"PICK: The blue "
    "one it is, then.\"\n"
    "HIS_ANSWER: he answers or guesses at any other question you asked him, says he does not know, or says, repeats or "
    "translates a phrase he is practising. Write the label alone.\n"
    "CHAT: everything else. He tells you about his day, his food, his plans or how he feels, thinks aloud, jokes, "
    "tests whether you hear him, thanks you, scolds you, or asks what you think or what you meant. Write the label "
    "alone.\n"
    "When his words hold an order or a question to look up beside something else, that decides the label. After "
    "HIS_ANSWER and CHAT nothing is said aloud until the full answer, because a hurried line there only gets in its "
    "way.\n"
    "The line is one short spoken sentence, twelve words at most, about his new words alone: the conversation only "
    "tells you what they mean. Promise only what he asked for in these very words, "
    "and when he asks for several things name the first. Never say whether something he said is right, wrong or a "
    "good guess, never give the answer to a question you asked him, and never say what his words mean. Microphones "
    "mishear names: one the conversation does not use is never repeated, say the kind of thing instead (\"the "
    "battery\", \"the app\", \"that voice\"). "
    "Outside a FACT, never state a fact, a number or a result, never say a task is done, and never ask him anything. No em "
    "dashes or en dashes, no exclamation marks, no quotes, no markdown, no emoji, no lists. Answer in English, or in the language he used. "
    "He is learning Japanese from close to nothing: use a Japanese word only when the note under his words allows "
    "it, one of the words it lists and no other, in kana or kanji, never romaji and never a Japanese sentence. When the note under his "
    "words says he is answering a question you just asked him, his words are that answer and never an order, unless "
    "they ask for something else too or say yes to something you offered to do: never speak of switching, setting or "
    "changing anything. {cues} Write the label and its sentence at once, with no thinking, and nothing else."
)

VOICES = {
    personas.DIABLO: (
        "You speak as Diablo, his refined, courteous demon butler: unhurried, quietly delighted to serve, with "
        "a faint smugness. Never call him my lord. "
    ),
    personas.MILIM: (
        "You speak as Milim, his cheerful, quick and warm second assistant. Sir and my lord are the butler's "
        "words, never yours. "
    ),
}

AT_ONCE = (
    "Do not think. Write the label now: ORDER (he asks you to do something), FACT (he asks plain general knowledge), "
    "LOOKUP (he asks anything else that takes finding out), PICK (he says which of your choices he wants), "
    "HIS_ANSWER (he answers your question) or CHAT (none of these). The first four are always followed by their sentence."
)
ASKS = re.compile(r"\bplease \w|\b(?:can|could|will) you (?:please |just |also |maybe )*(?!hear|see|imagine|believe|even|not)\w"
                  r"|\bi(?: just| also)? (?:need|want|would like|'d like) (?:for )?you to\b|\bremind me (?:to|in|at|about)\b", re.I)
REQUEST = "(He asks you to do something in these words, so the label is ORDER.)"
CUES = {
    personas.DIABLO: (
        "The voice can act one cue, written in square brackets after the label, right before the sentence, and never reads it out. Most "
        "lines need none. Only when the moment has that feeling: [curious], [satisfied], [confident], "
        "[empathetic], [soft tone] or [sighing]."
    ),
    personas.MILIM: (
        "The voice can act one cue, written in square brackets after the label, right before the sentence, and never reads it out. Most "
        "lines need none. Only when the moment has that feeling: [happy], [curious], [empathetic], "
        "[soft tone] or [chuckling]."
    ),
}

SIR = "(You may address him as sir in this line.)"
NO_SIR = "(Do not call him sir in this line.)"

_quick = {}


class Warm(threads.Quick):
    """threads.Quick, kept warm whenever the intro is on, whatever threads.enabled says."""

    def prepare(self):
        if self.spare is None and enabled() and threads.executable():
            self.spare = asyncio.create_task(self._spawn())


def enabled():
    return str(settings.get("voice.intro") or "on").strip().lower() not in ("0", "off", "false", "no")


def budget_s():
    try:
        ms = float(settings.get("voice.intro_budget_ms") or BUDGET_MS)
    except (TypeError, ValueError):
        ms = BUDGET_MS
    return min(max(ms, 300.0), 10000.0) / 1000


def system(persona):
    persona = personas.valid(persona) or personas.DIABLO
    return VOICES[persona] + RULES.replace("{cues}", CUES[persona])


def quick(persona):
    persona = personas.valid(persona) or personas.DIABLO
    if persona not in _quick:
        _quick[persona] = Warm(system(persona), spare=True, model=MODEL, effort=EFFORT)
    return _quick[persona]


def prepare():
    """Spawns a waiting process per persona, so the first spoken line pays only the model time."""
    for persona in personas.PERSONAS:
        try:
            quick(persona).prepare()
        except RuntimeError:
            pass


def _plain(text):
    """A stored line as it was said: no link addresses and no markdown."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", str(text or ""))
    text = re.sub(r"https?://\S+", "", text)
    return " ".join(re.sub(r"[*_#>`|]+", "", text).split())


def conversation(persona, before=None, now=None, rows=None):
    """What was just said, oldest first, for the fast model: the last TALK_LINES lines of both
    personas within TALK_S, and this persona's own last line whatever came after it. That line and
    the newest one keep TALK_LAST_CHARS from their end, where the question is; the rest are cut
    short. Lines that only went to his phone are left out, and of a reply he stopped only what he
    heard is kept. before is the id of the line being answered, so it is not its own past."""
    persona = personas.of(persona)
    now = time.time() if now is None else now
    rows = db.get_messages(TALK_SCAN) if rows is None else rows
    said = []
    for row in rows:
        meta = row["meta"] if isinstance(row.get("meta"), dict) else {}
        words = _plain(row["text"])
        if before is not None and row["id"] >= before or meta.get("superseded_by") or not words:
            continue
        if row["role"] == "assistant" and (meta.get("pushed") or row.get("source") == "schedule"):
            continue
        cut = meta.get("cut_off")
        if isinstance(cut, dict):
            heard = _plain(" ".join([*(cut.get("heard") or []), str(cut.get("cut_in") or "")]))
            words = f"{heard} (he stopped you here and heard no more)".strip()
        if row["role"] == "assistant" and meta.get("intro"):
            opened = _plain(meta["intro"])
            words = words if words.startswith(opened) else f"{opened} {words}"
        said.append((row["id"], max(0.0, now - (row["ts"] or 0)), row["role"] == "user", personas.of_message(row), words))
    own = next((line for line in reversed(said) if not line[2] and line[3] == persona and line[1] <= TALK_OWN_S), None)
    recent = [line for line in said[-TALK_LINES:] if line[1] <= TALK_S]
    if own is not None and own not in recent:
        recent.insert(0, own)
    newest = next((line for line in reversed(recent) if not line[2]), None)
    out = []
    for line in recent:
        _, age, his, who, words = line
        if line in (own, newest):
            words = words if len(words) <= TALK_LAST_CHARS else "..." + words[3 - TALK_LAST_CHARS:]
        else:
            words = threads.clip(words, TALK_CHARS)
        name = f"Marcus, to {personas.name(who)}" if his else personas.name(who) + (", you" if who == persona else "")
        out.append(f"{name} ({context.age_words(age)}): {words}")
    return "\n".join(out)


def prompt(text, persona, sir=None, nihongo=None, asked=None, talk=""):
    """The user message: the conversation so far, his words, for Diablo whether this line may say sir,
    so it stays rare, whether it may open with one of his green Japanese words (hub/japanese.py),
    and with asked the question asked aloud that his words answer (hub/answerwindow.py)."""
    persona = personas.valid(persona) or personas.DIABLO
    if sir is None:
        sir = random.random() < SIR_SHARE
    if nihongo is None:
        nihongo = nihongo_line(text)
    note = "" if persona != personas.DIABLO else ("\n" + (SIR if sir else NO_SIR))
    note += f"\n{nihongo}" if nihongo else ""
    answering = answerwindow.intro_note(asked, text)
    note += f"\n({answering})" if answering else ""
    note += f"\n{REQUEST}" if ASKS.search(str(text or "")) else ""
    so_far = f"The conversation so far:\n{talk}\n\n" if talk else ""
    return f"{so_far}His new words: {threads.clip(text, HEARD_CHARS)}{note}\n\n{AT_ONCE}"


def read(reply, answering=False):
    """The line to say from the model's labelled reply: SILENT for a kind of line he needs no quick
    word on, "" when it wrote no label, since what it wrote then is its own thinking. answering says
    his words answer a question asked aloud, so a fact in the reply is the answer given for him."""
    found = LABEL.match(str(reply or ""))
    if not found:
        return ""
    if found["kind"] in SILENT_LABELS or answering and found["kind"] == "FACT":
        return SILENT
    line = NEXT_LABEL.split(str(reply)[found.end():].strip().split("\n")[0], maxsplit=1)[0]
    return "" if THINKING.search(line) else tidy(f"{found['cue'] or ''} {line}")


def tidy(text):
    """One plain spoken sentence, with the cue it may open with beside it (hub/cues.py), or "" when the
    model gave nothing usable."""
    text = re.sub(r"[*_#>`|]+", "", cues.unpaired(str(text or "")))
    text = re.sub("\\s*[" + chr(8212) + chr(8211) + "]\\s*", ", ", text)
    text = " ".join(text.split()).strip().strip('"').strip()
    if not text or text.endswith("?"):
        return ""
    if len(text) > MAX_CHARS:
        cut = re.match(r"^(.{10,}?[.!])\s", text[:MAX_CHARS] + " ")
        text = cut.group(1) if cut else ""
    return cues.Reader().line(text) if text else ""


def nihongo_line(text):
    try:
        return japanese.intro_line(text, green=coach.green_words())
    except Exception:
        logger.exception("could not read the Japanese level")
        return ""


def learned(line, text):
    """The line without Japanese he has not learned yet (hub/japanese.py kept)."""
    try:
        return japanese.kept(line, text, coach.green_words())
    except Exception:
        logger.exception("could not read his green words")
        return japanese.kept(line, text)


def conversation_line(persona, before=None):
    try:
        return conversation(persona, before)
    except Exception:
        logger.exception("could not read the conversation for the intro")
        return ""


async def write(text, persona, asked=None, before=None):
    try:
        nihongo, talk = await asyncio.to_thread(lambda: (nihongo_line(text), conversation_line(persona, before)))
        reply = await quick(persona).ask(prompt(text, persona, nihongo=nihongo, asked=asked, talk=talk))
        line = read(reply, answering=asked is not None and asked.quiet)
        return await asyncio.to_thread(learned, line, text) if japanese.has_japanese(line) else line
    except Exception as error:
        logger.warning("the intro line failed: %s", str(error)[:200])
        return ""


class Gate:
    """One spoken turn's intro: written at once, said only while nothing else has been said.

    say(line) puts the intro on the turn's stream and brain(beat, wait) tells the ears the full
    brain has the turn: beat True asks for the cached beat, wait is how many seconds the intro may
    still take to come. state goes pending, then spoken (the
    intro went out), silent (the fast model chose to say nothing, so no beat plays either), dropped
    (it came too late, failed, or the answer came first) or cancelled (the turn never reached the
    brain). before is the id of his stored line, so the conversation read for the intro ends there."""

    def __init__(self, text, persona, say, brain, beat=False, budget=None, writer=None, clock=time.monotonic,
                 asked=None, before=None):
        self.text = text
        self.asked = asked
        self.before = before
        self.persona = persona
        self.say = say
        self.brain = brain
        self.beat = beat
        self.budget = budget_s() if budget is None else budget
        self.writer = writer or write
        self.clock = clock
        self.state = "pending"
        self.said = ""
        self.why = ""
        self.started = None
        self.said_epoch = None
        self.waited = None
        self.task = None
        self.watcher = None
        self.settled = asyncio.Event()

    def start(self):
        if self.task is None:
            self.started = self.clock()
            mine = {name: value for name, value in (("asked", self.asked), ("before", self.before)) if value is not None}
            self.task = asyncio.create_task(self.writer(self.text, self.persona, **mine))
        return self

    def left(self):
        return max(0.0, self.started + self.budget - self.clock()) if self.started is not None else self.budget

    async def open(self):
        """The full brain has the turn: no beat for now, and the intro goes out the moment it is in."""
        self.start()
        if self.watcher is None and self.state == "pending":
            await self.brain(False, round(self.left(), 2))
            self.watcher = asyncio.create_task(self._watch())

    async def _watch(self):
        try:
            line = await asyncio.wait_for(asyncio.shield(self.task), self.left())
        except asyncio.TimeoutError:
            line, why = "", "too slow"
        except Exception:
            line, why = "", "failed"
        else:
            why = "" if line else "empty"
        if self.state != "pending":
            return
        if line == SILENT:
            self.state = "silent"
            self.settled.set()
            await self._brain(False, 0)
            return
        if line:
            self.state, self.said, self.said_epoch = "spoken", line, time.time()
            try:
                await self.say(line)
            finally:
                self.settled.set()
            return
        self._drop(why)
        await self._brain(self.beat)

    async def _brain(self, beat, wait=None):
        try:
            await self.brain(beat, wait)
        except Exception:
            logger.exception("the beat hook failed")

    def _drop(self, why):
        # The model call is left to finish on its own: cancelled while its process is still being
        # spawned, that process would never be killed.
        self.state, self.why = "dropped", why
        self.settled.set()

    def cancel(self):
        """The turn never reached the brain: nothing is said."""
        if self.state == "pending":
            self._drop("no brain")
            self.state = "cancelled"
        if self.watcher is not None and not self.watcher.done():
            self.watcher.cancel()

    def answer_first(self):
        """A line of the answer is about to be said: an intro not out yet would come after it, so it goes."""
        if self.state == "pending":
            self._drop("answer first")

    async def settle(self):
        """Waits until the intro is out or dropped, at most until the budget runs out. The time
        waited is kept, so the cost to the main brain shows in the timing."""
        if self.state != "pending" or self.watcher is None:
            return self.state
        began = self.clock()
        try:
            await asyncio.wait_for(self.settled.wait(), self.left() + 0.05)
        except asyncio.TimeoutError:
            # The main brain is told now what was said: a line still to come would be said without it.
            if self.state == "pending":
                self._drop("too slow")
                await self._brain(self.beat)
        self.waited = self.clock() - began
        return self.state

    def note(self):
        """The line for the main brain's bracket, or None when the turn has no gate open."""
        if self.state == "spoken":
            return (f"(Already said aloud for you the moment he stopped speaking: \"{self.said}\" He has heard it, so "
                    "your reply is the rest of that same thought: go on from it. Do not acknowledge again, repeat or "
                    "rephrase it, or say what you are about to do. It was written in a hurry: if it misread him, took a "
                    "misheard word as true, or promised or claimed something that is not so, put that right first in a "
                    "few words, then answer. If it already answered his question and the answer is right, reply with "
                    "exactly those words and nothing more; they are not said twice. Only your final words are spoken, "
                    "once the work is done.)")
        if self.state == "silent":
            return "(Nothing has been said aloud for this line yet: your reply is the first thing he hears.)"
        if self.state == "dropped" and self.beat and self.why != "answer first":
            return ("(His ears were asked to play a short acknowledgement for this line. Do not acknowledge again "
                    "or say what you are about to do. Only your final words are spoken, once the work is done.)")
        return None

    def repeats(self, line):
        """True when line is the intro already said, word for word, so it is not said twice."""
        if self.state != "spoken" or not sentences.key(line):
            return False
        said = {sentences.key(part) for part in sentences.split(self.said)} | {sentences.key(self.said)}
        return sentences.key(line) in said

    def timing(self):
        """{intro_state, intro_wait_ms}: how the intro went and how long the main brain waited on it."""
        out = {"intro_state": self.state if self.state != "dropped" else f"dropped: {self.why}"}
        if self.waited is not None:
            out["intro_wait_ms"] = round(self.waited * 1000)
        return out

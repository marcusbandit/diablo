"""The intro line: the first thing he hears after a spoken turn, written by a fast model.

The moment a spoken line reaches the hub, Haiku writes one short sentence that names what he
asked for ("Of course, adding that to the settings page now."). It runs beside everything else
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

from . import answerwindow, coach, cues, japanese, owner, personas, sentences, settings, threads

logger = logging.getLogger("diablo.hub.intro")

MODEL = "claude-haiku-5-5"
EFFORT = "medium"
BUDGET_MS = 2000
SIR_SHARE = 0.25
MAX_CHARS = 160
HEARD_CHARS = 600

RULES = (
    f"You write the first thing said aloud the moment {owner.called()} stops speaking, while the real work on his words "
    "starts elsewhere. You get his words, a speech to text transcript that may mishear a word; read it as the "
    "nearest thing that makes sense. Reply with one short spoken sentence, twelve words at most, that shows you "
    "understood and names what he asked for, such as \"Of course, adding that to the settings page now.\" or "
    "\"Certainly, I will look into why the build failed.\" A plain question of settled general knowledge that "
    "needs nothing about him, his things, today or the news, and that you know for certain, you answer outright "
    "in that sentence, with no preamble: \"Tokyo is on the east coast, on Tokyo Bay.\" Never say you will check "
    "such a question. Any other question, one about his day, his data, the weather, the time, prices, anything "
    "recent or anything you are unsure of, you say what you are finding out: \"Let me check tomorrow's weather.\" "
    "and never guess at it. For small talk or thanks, a warm short reply that leaves room for more. Outside "
    "such a general knowledge answer, never state a fact, a number or a result, never say a task is done, and "
    "never ask him anything: the real work follows. No em dashes or en dashes, no quotes, no markdown, no emoji, no "
    "lists. Answer in English, or in the language he used. He is learning Japanese from close to nothing: use a "
    "Japanese word only when the note under his words allows it, one of the words it lists and no other, in kana or "
    "kanji, never romaji and never a Japanese sentence. When the note under his words says he is answering a question you just asked "
    "him, his words are that answer and never an order: acknowledge the answer in a few words, naming what he "
    "chose when it is clear, such as \"Ado it is, then.\", and never speak of switching, setting or changing "
    "anything. {cues} Reply with the sentence and nothing else."
)

VOICES = {
    personas.DIABLO: (
        "You speak as Diablo, his refined, courteous demon butler: unhurried, quietly delighted to serve, with "
        "a faint smugness. Never call him my lord. "
    ),
    personas.MILIM: (
        "You speak as Milim, his cheerful, quick and warm second assistant. " + owner.fill("{Title}") + " and my lord are the butler's "
        "words, never yours. "
    ),
}

CUES = {
    personas.DIABLO: (
        "The voice can act one cue, written in square brackets at the very start, and never reads it out. Most "
        "lines need none. Only when the moment has that feeling: [curious], [satisfied], [confident], "
        "[empathetic], [soft tone] or [sighing]."
    ),
    personas.MILIM: (
        "The voice can act one cue, written in square brackets at the very start, and never reads it out. Most "
        "lines need none. Only when the moment has that feeling: [happy], [excited], [curious], [empathetic], "
        "[soft tone] or [chuckling]."
    ),
}

SIR = f"(You may address him as {owner.title()} in this line.)"
NO_SIR = f"(Do not call him {owner.title()} in this line.)"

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


def prompt(text, persona, sir=None, nihongo=None, asked=None):
    """The user message: his words, for Diablo whether this line may use his title, so it stays rare,
    whether it may open with one of his green Japanese words (hub/japanese.py), and with asked
    the question asked aloud that his words answer (hub/answerwindow.py)."""
    persona = personas.valid(persona) or personas.DIABLO
    if sir is None:
        sir = random.random() < SIR_SHARE
    if nihongo is None:
        nihongo = nihongo_line(text)
    note = "" if persona != personas.DIABLO else ("\n" + (SIR if sir else NO_SIR))
    note += f"\n{nihongo}" if nihongo else ""
    answering = answerwindow.intro_note(asked, text)
    note += f"\n({answering})" if answering else ""
    return f"His words: {threads.clip(text, HEARD_CHARS)}{note}"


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


async def write(text, persona, asked=None):
    try:
        nihongo = await asyncio.to_thread(nihongo_line, text)
        line = tidy(await quick(persona).ask(prompt(text, persona, nihongo=nihongo, asked=asked)))
        return await asyncio.to_thread(learned, line, text) if japanese.has_japanese(line) else line
    except Exception as error:
        logger.warning("the intro line failed: %s", str(error)[:200])
        return ""


class Gate:
    """One spoken turn's intro: written at once, said only while nothing else has been said.

    say(line) puts the intro on the turn's stream and brain(beat, wait) tells the ears the full
    brain has the turn: beat True asks for the cached beat, wait is how many seconds the intro may
    still take to come. state goes pending, then spoken (the
    intro went out), dropped (it came too late, failed, or the answer came first) or cancelled
    (the turn never reached the brain)."""

    def __init__(self, text, persona, say, brain, beat=False, budget=None, writer=None, clock=time.monotonic,
                 asked=None):
        self.text = text
        self.asked = asked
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
            mine = {"asked": self.asked} if self.asked is not None else {}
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
        if line:
            self.state, self.said, self.said_epoch = "spoken", line, time.time()
            try:
                await self.say(line)
            finally:
                self.settled.set()
            return
        self._drop(why)
        try:
            await self.brain(self.beat, None)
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
            pass
        self.waited = self.clock() - began
        return self.state

    def note(self):
        """The line for the main brain's bracket, or None when the turn has no gate open."""
        if self.state == "spoken":
            return (f"(Already said aloud for you the moment he stopped speaking: \"{self.said}\" He has heard it. "
                    "If it only acknowledged his line, that is your acknowledgement. Do not acknowledge again, repeat "
                    "or rephrase that acknowledgement, or say what you are about to do. If it already answered his question and the "
                    "answer is right, reply with exactly those words and nothing more; they are not said twice. "
                    "If that answer is wrong, open with the correction. Only your final words are spoken, once "
                    "the work is done.)")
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

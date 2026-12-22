"""The intro line: the first thing he hears after a spoken turn, prepared here and chosen in a moment.

The moment a spoken line reaches the hub, Jev says what kind of line it is and what it is about, in the call he
already gets for it (hub/jev.py decide, questions()). An order, a question to look up or a pick gets one short
sentence prepared for that subject (hub/intro_lines.json, and a part's own beside it), such as "Certainly, I will see to the reminder." When he answers a
question, chats or thinks aloud there is no work to wait for, and when he asks plain general knowledge the answer
itself comes next: nothing is said and no beat plays in its place. The lines know the subject and never the details, so
they cannot promise something he did not ask for. Jev unsure, slow or off means no line, and the cached beat stands in as before.

A line that answers a question asked aloud gets no Jev call of its own in the turn (brains._ask), so the gate asks these two
questions alone (ask()). It runs beside everything else the turn does, the main brain included. The main brain
gets the exact words in the turn's bracket, so it never acknowledges a second time, and only its
final words after the work are spoken (brains.ClaudeSession._read holds every message's words
until it knows no tool call follows them, on every turn).

Until 2026-12-16 a small model wrote the line. It took 1.7 s in the middle and a quarter of its lines came too late (#790).

Gate holds one turn's intro. brains._ask starts it on arrival, hands it Jev's answer (heard()), opens it once the full brain has
the turn (a direct light change, a desktop act or a locked desk cancels it), and waits on it
just before the main brain's message goes out, at most until the budget runs out. An intro not
there within voice.intro_budget_ms is dropped and the ears' cached beat plays instead. A
main line that is ready before the intro drops it too, so two acknowledgements never play.

Settings: voice.intro (on/off), voice.intro_budget_ms (ms from the line's arrival).
"""

import asyncio
import collections
import json
import logging
import random
import re
import time
from pathlib import Path

from . import answerwindow, cues, db, japanese, jev, owner, parts, personas, sentences, settings
from .part import Topic

logger = logging.getLogger("diablo.hub.intro")


def prepared():
    """The prepared lines by persona, kind of line and topic: the core's, with those of every part that has topics."""
    merged = json.loads((Path(__file__).parent / "intro_lines.json").read_text())
    for part in parts.PARTS:
        if part.topics:
            for persona, kinds in json.loads((Path(parts.__file__).parent / part.id / "intro_lines.json").read_text()).items():
                for kind, lines in kinds.items():
                    merged[persona][kind].update(lines)
    return merged


LINES = prepared()
BUDGET_MS = 2000
SIR_SHARE = 0.25
KIND_SURE = 0.4
TOPIC_SURE = 0.7
TOPIC_WORDS = 4
NAME_CHARS = 40
LAST_CHARS = 300
LAST_S = 600
SCAN = 20
RECENT = 24

SILENT = "SILENT"
KIND, TOPIC = "intro", "intro_topic"
ORDER, LOOKUP, FACT, PICK, ANSWER, CHAT = "order", "lookup", "fact", "pick", "answer", "chat"
OTHER = "other"
KINDS = {
    ORDER: ("he wants something done: opened, played, changed, saved, written down, fixed, started, read out again or said in another way, "
            "looked into, or he wants to be reminded; also yes to something the assistant just offered to do, and a complaint that something "
            "does not work"),
    LOOKUP: ("he asks something that has to be looked up or worked out: his day, his data, his machines, the weather, the time, a price, a "
             "product, news"),
    FACT: ("he asks a plain question of settled general knowledge, like geography, science or what a word means, that needs nothing about him "
           "and nothing recent"),
    PICK: "the assistant offered him a choice between named things and he says which one he wants",
    ANSWER: ("he answers or guesses at another question the assistant asked him, says he does not know, or says a phrase he is practising, in "
             "any language"),
    CHAT: ("anything else: he tells about his day or how he feels, thinks aloud, jokes, thanks, scolds, greets, tests whether he is heard, or "
           "asks what the assistant meant or thinks"),
}
TOPICS = {topic.name: topic.what for topic in sorted((
    Topic("reminder", "a reminder, an alarm or a timer", 0),
    Topic("calendar", "his calendar, his plans or an appointment", 10),
    Topic("list", "a shopping list or a to do list", 20),
    Topic("note", "writing something down, or something he told the assistant before", 30),
    Topic("sound", "music, a song, a video, the volume or the sound", 50),
    Topic("screen", "a window, an app, a page or something to show on his computer screen", 60),
    Topic("again", "saying or reading the last thing again, shorter, or in another language", 70),
    Topic("code", "building, fixing or changing an app, a website, code or a project, or a coding thread", 80),
    Topic("work", "how a build, a thread, a pull request or a running job is going", 90),
    Topic("machine", "a computer or a server: its state, restarting it", 100),
    Topic("shop", "buying, ordering, a product or a price", 120),
    Topic("weather", "the weather", 130),
    Topic("time", "what time or date it is", 140),
    Topic("travel", "a route, a train, a bus, a flight or a trip", 170),
    Topic("research", "finding out or reading up on something on the web", 180),
    Topic(OTHER, "none of these, or several at once", 190),
    *(topic for part in parts.PARTS for topic in part.topics),
), key=lambda topic: topic.order)}

ALSO_ASKS = re.compile(r"[.!?]\s+(?:[\w']+[, ]+){0,3}(?:can|could|will|would) you\b", re.I)
COMPUTER_ORDER = re.compile(
    r"\b(?:open(?: up)?|close|click|press|tap|scroll|go to|switch to|focus|stage|center|type|write|search for|navigate to|"
    r"(?:start )?play(?:ing)? (?:it|a video|the video|something|one|another)|see something from|find something (?:from|else)|"
    r"watch something from|see what \S+.{0,30}(?:making|posting|uploading)|full ?screen|"
    r"new tab|next tab|previous tab|volume up|volume down|mute|unmute|pause|resume|rewind|fast forward|youtube|browser|workspace)\b",
    re.I,
)
QUESTION_START = re.compile(
    r"^\W*(?:(?:hey|hi|ok|okay)\W+)?(?:(?:diablo|milim)\W+)?(?:what|when|who|which|why|how|where|is|are|tell me|check if)\b",
    re.I,
)

_recent = collections.deque(maxlen=RECENT)


def enabled():
    return str(settings.get("voice.intro") or "on").strip().lower() not in ("0", "off", "false", "no")


def budget_s():
    try:
        ms = float(settings.get("voice.intro_budget_ms") or BUDGET_MS)
    except (TypeError, ValueError):
        ms = BUDGET_MS
    return min(max(ms, 300.0), 10000.0) / 1000


def questions():
    """What Jev is asked about the line beside everything else."""
    return {
        KIND: {"type": "choice", "criteria": KINDS, "instructions": (
            "What kind of line the new line is. An order, or a question to look up, beside something else decides it")},
        TOPIC: {"type": "choice", "criteria": TOPICS, "instructions": "What the new line asks for or asks about"},
    }


def _plain(text):
    """A stored line as it was said: no link addresses and no markdown."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", str(text or ""))
    text = re.sub(r"https?://\S+", "", text)
    return " ".join(re.sub(r"[*_#>`|]+", "", text).split())


def before_line(persona, asked=None, before=None, now=None, rows=None):
    """What the assistant said last, for Jev, or "": the question asked aloud that the line answers, else the end of a
    reply of the last minutes that held a question. Everything else he needs is in the line itself, so nothing else goes out."""
    if asked is not None:
        said = _plain(asked.said) if asked.said and asked.question in asked.said else _plain(asked.question)
        return _told(said)
    now = time.time() if now is None else now
    for row in reversed(db.get_messages(SCAN) if rows is None else rows):
        meta = row["meta"] if isinstance(row.get("meta"), dict) else {}
        if before is not None and row["id"] >= before or row["role"] != "assistant" or meta.get("superseded_by"):
            continue
        if meta.get("pushed") or row.get("source") == "schedule" or personas.of_message(row) != personas.of(persona):
            continue
        said = _plain(row["text"])
        return _told(said) if "?" in said[-LAST_CHARS:] and now - (row["ts"] or 0) <= LAST_S else ""
    return ""


def _told(said):
    if not said:
        return ""
    return f"The last thing the assistant said to him, a moment ago: \"{said if len(said) <= LAST_CHARS else '...' + said[3 - LAST_CHARS:]}\""


def told_before(persona, asked=None, before=None):
    try:
        return before_line(persona, asked, before)
    except Exception:
        logger.exception("could not read the last reply for the intro")
        return ""


def ask(text, persona, asked=None, before=None):
    """Jev on these two questions alone, for a line the turn itself does not ask him about. None when he has no answer."""
    return jev.choose(state(text, persona, told_before(persona, asked, before)), questions(), origin="jev intro")


def state(text, persona, told=""):
    """What Jev reads when he is asked about the line alone."""
    return (told + "\n\n" if told else "") + f"New line {owner.called()} said to his assistant {personas.name(persona)}: {str(text)[:1200]}"


def _sure(answer, name):
    return float(answer.get(f"{name}_confidence") or 0)


def _one_of(lines, rng):
    """One of the lines, not one said lately while there is another."""
    fresh = [line for line in lines if line not in _recent] or list(lines)
    line = rng.choice(fresh)
    _recent.append(line)
    return line


def sirred(line, persona, rng):
    """Diablo calls him sir now and then, so it stays rare. Milim never does."""
    if persona != personas.DIABLO or rng.random() >= SIR_SHARE or not line.endswith("."):
        return line
    return f"{line[:-1]}, sir."


def greened(line, text, rng):
    """The line opening with a Japanese word he has learned, now and then (hub/japanese.py opened)."""
    try:
        return japanese.opened(line, text, rng=rng, green=parts.ask("green words") or ())
    except Exception:
        logger.exception("could not read his Japanese words for the intro")
        return line


def compose(text, persona, answer, asked=None, rng=random):
    """The line to say for Jev's answer: SILENT for a kind of line that gets none, "" when he is not sure enough."""
    persona = personas.valid(persona) or personas.DIABLO
    if not answer or answer.get(KIND) not in KINDS or _sure(answer, KIND) < KIND_SURE:
        return ""
    kind, mine = answer[KIND], LINES[persona]
    if kind == ANSWER and ALSO_ASKS.search(str(text)):
        kind = ORDER
    answering = asked is not None and asked.quiet
    if answering and kind == LOOKUP or kind not in (ORDER, LOOKUP, PICK):
        return SILENT
    raw_text = " ".join(str(text or "").split())
    if kind in (ORDER, LOOKUP):
        topic_guess = answer.get(TOPIC)
        if kind == ORDER and topic_guess in ("screen", "sound") and _sure(answer, TOPIC) >= TOPIC_SURE:
            return SILENT
        if COMPUTER_ORDER.search(raw_text) and not QUESTION_START.match(raw_text) and "?" not in raw_text:
            return SILENT
    if kind == PICK:
        named = answerwindow.heard_as(text, asked.options) if asked is not None else []
        name = named[0][1] if len(named) == 1 else next((each for each in (asked.options if asked is not None else []) if _says(text, each)), "")
        line = _one_of(mine["pick_named"], rng).format(name=name) if name and len(name) <= NAME_CHARS else _one_of(mine["pick"], rng)
    else:
        topic = answer.get(TOPIC) if _sure(answer, TOPIC) >= TOPIC_SURE and len(str(text).split()) >= TOPIC_WORDS else OTHER
        line = _one_of(mine[kind].get(topic) or mine[kind][OTHER], rng)
    return cues.Reader().line(sirred(greened(line, text, rng), persona, rng))


def _says(text, name):
    return bool(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", str(text or ""), re.I))


class Gate:
    """One spoken turn's intro: ready as soon as Jev has read the line, said only while nothing else has been said.

    say(line) puts the intro on the turn's stream and brain(beat, wait) tells the ears the full
    brain has the turn: beat True asks for the cached beat, wait is how many seconds the intro may
    still take to come. state goes pending, then spoken (the
    intro went out), silent (the line needs none, so no beat plays either), dropped
    (it came too late, failed, or the answer came first) or cancelled (the turn never reached the
    brain). before is the id of his stored line, so what was said last is read up to there. writer stands in for Jev and
    the prepared lines in tests."""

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
        self.writer = writer or self._write
        self.reading = asyncio.get_running_loop().create_future() if writer is None else None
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

    def heard(self, answer):
        """Jev's answer to the turn's own call, with questions() in it. None when he gave none."""
        if self.reading is not None and not self.reading.done():
            self.reading.set_result(answer)

    def ask(self):
        """The turn asks Jev nothing about this line, so it is asked here, beside the turn."""
        if self.reading is None or self.reading.done():
            return
        call = asyncio.get_running_loop().run_in_executor(None, ask, self.text, self.persona, self.asked, self.before)
        call.add_done_callback(lambda done: self.heard(None if done.cancelled() or done.exception() else done.result()))

    async def _write(self, text, persona, asked=None, before=None):
        return await asyncio.to_thread(compose, text, persona, await self.reading, asked)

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
                    "rephrase it, or say what you are about to do. It was chosen in a hurry: if it misread him "
                    "or promised something you will not do, put that right first in a few words, then answer. Only your final words are spoken, "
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

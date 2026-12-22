"""One conversation with somebody who is not him, over a line whose sound comes and goes as it happens (line.py).

Their sound is read at every short pause (ears.py) and an answer is begun at once (mind.py), before it is sure that they are done. When they go on, it is
thrown away. When the quiet has lasted long enough, what is ready is said (voice.py), sentence by sentence as it is written, each held against what must hold
first (checking.py). When nothing is ready HOLD_S after their last word, a short word that was made beforehand fills the gap. They can cut in at any time, except
in the first sentence and in those that must be heard whole.

Everything runs on the hub's own loop: listen() takes every piece of sound and decides, and reading, thinking and speaking are tasks beside it.
"""

import asyncio
import contextlib
import logging
import random
import re
import sqlite3
import time
from dataclasses import dataclass, field
from functools import partial

from ... import events
from . import checking, store
from .ears import Deaf
from .line import RATE, WIDTH, seconds
from .mind import Lost
from .pieces import Pieces
from .quiet import BEGIN_S, Quiet
from .store import HE, NOTE, OWNER, THEY
from .voice import Mute
from .words import GO_ON, HE_SAID, HEARD_HALF, HEARD_NONE, INSTEAD, NOT_PRESSED, PLACES, SAID, SAID_ALREADY, UNSAID

log = logging.getLogger("diablo.dialogue")

PAUSE_S = 0.16
ASKED_S, DONE_S, UNSURE_S, NUMBER_S = 0.4, 0.55, 0.85, 1.2
CUT_IN_S = 0.32
GO_ON_S = 0.12
HOLD_S, COMING_S = 1.25, 0.15
GREET_S, GREETED_S, GREETING_MOST_S = 2.0, 0.5, 25
STILL_S, WAIT_S, NAME_S = 9.0, 120.0, 3.0
ANSWERED_S = 1.2
LAST_S = 14
TURN_S, APART_S = 2.5, 1.0
LAST_READ_S, LAST_LOOK_S = 6, 45
WAITING_MOST = 1500
AGREES = {"ja", "jo", "nej", "ok", "okay", "mhm", "nemlig", "præcis", "fint", "godt", "super", "yes", "yeah", "right", "sure", "no", "uh", "øh"}
GOES_ON = re.compile(r"(,|\b(og|eller|men|så|at|som|fordi|med|til|på|i|en|et|den|det|øh+|uh+|um+|and|or|but|so|that|with|to|the|a|because))\W*$", re.I)
NUMBER = re.compile(r"\d(\W?\d){1,}\W*$")
SILENT = "(Nobody has said anything for a while. If this is an answering machine, leave the message in two sentences and hang up. Else ask whether they are there.)"
LINES_MOST, LINES_BEFORE = 60, 12
live = {}


@dataclass
class Brief:
    """What a conversation is about. `opening` is the first thing he says, whole. `named` are the names he answers to; with none he answers everything.
    `most_s` is when he has to be done, and `greeted` whether he waits for the other one to say hello. `place` is where it is, one of PLACES in words.py, and
    `live_s` how often somebody who goes on speaking is read meanwhile. `doubts` looks at lines that may ask for nothing to be written down in words of their own,
    as hub/parts/meetings/objecting.py does."""

    language: str
    owner: str
    opening: str
    check: checking.Check
    named: tuple = ()
    most_s: float = 600
    greeted: bool = True
    place: str = "call"
    live_s: float = 1.2
    notice: str = ""
    doubts: object = None


@dataclass
class Speech:
    """What he says now. `firm` when they cannot cut in. `text` is what went to the voice, `sent_s` how long that is, `typed` the owner's own line."""

    firm: bool = False
    who: str = HE
    text: list = field(default_factory=list)
    sent_s: float = 0.0
    task: object = None
    utterance: object = None
    thought: object = None
    leave: str = ""
    typed: str = ""
    begun: bool = False


class Thought:
    """An answer being written. Its pieces wait in a queue, so writing never waits for the voice."""

    def __init__(self, asked, told):
        self.asked, self.told = asked, told
        self.pieces = asyncio.Queue()
        self.task = None
        self.given = False


def agrees(text):
    """Whether this only says that they listen, such as "ja, ja" or "mmm"."""
    words = re.findall(r"\w+", text.lower())
    return bool(words) and all(word in AGREES or not word.strip("m") for word in words)


def named_in(text, names):
    return any(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I) for name in names if name)


def enough(text):
    """How long they must be quiet after these words before they are done."""
    if NUMBER.search(text):
        return NUMBER_S
    if text.rstrip().endswith("?"):
        return ASKED_S
    return UNSURE_S if GOES_ON.search(text) or not re.search(r"[.!]\W*$", text) else DONE_S


class Talk:
    def __init__(self, found, ears, voice, mind, brief, keeps=True):
        self.id, self.line, self.ears, self.voice, self.mind, self.brief = found, None, ears, voice, mind, brief
        self.keeps = keeps
        self.quiet = Quiet()
        self.said = {key: value.format(name=brief.owner) if isinstance(value, str) else value for key, value in {**SAID[brief.language], **PLACES[brief.place][brief.language]}.items()}
        self.began = self.spoken_at = self.quiet_since = 0.0
        self.looking = None
        self.looked = self.lived = 0
        self.reading = ""
        self.sure = False
        self.thought = self.speech = None
        self.opened = False
        self.to_say, self.given, self.aloud = [], set(), []
        self.doubtful, self.asked_about, self.looking_at = [], [], None
        self.told = []
        self.unseen = []
        self.waits = []
        self.called_until = 0.0
        self.silences = 0
        self.closing = self.waiting = False
        self.characters = 0
        self.now = {}
        self.jobs = set()
        self.writing = set()
        self.lines = []
        self.spoke_from = 0.0
        self.off = None
        self.whose, self.gap, self.parting, self.owed = "", None, None, ""
        self.spoke_before = float("-inf")
        self.shown, self.shown_at = "", 0.0

    def clock(self):
        return asyncio.get_running_loop().time()

    async def prepare(self):
        """Starts what takes seconds to start, before the line is open: the mind, the ears, and the sound of what he always says."""
        self.ears.warm()
        firm = [self.brief.opening, self.said["machine"], self.said["person"], self.said["no_notes"], self.said["lost"], self.said["limit"], *self.said["wait"]]
        self.characters += sum(map(len, firm))
        for problem in await asyncio.gather(self.mind.open(), self.voice.ready([each for each in firm if each]), return_exceptions=True):
            if isinstance(problem, BaseException):
                raise problem

    def rings(self, off):
        """Shows the talk while the line is not open yet. `off` ends it until then."""
        self.off = off
        live[self.id] = self

    async def run(self, line):
        """Talks on this line until it is over, and says why it ended."""
        self.line = line
        self.began = self.spoken_at = self.quiet_since = self.clock()
        live[self.id] = self
        try:
            async for pcm in self.line.heard():
                await self.listen(pcm)
        except Exception:
            log.exception("the conversation broke off")
            await self.line.hang_up("lost")
        finally:
            live.pop(self.id, None)
            if not self.line.ended:
                await self.line.hang_up("lost")
            await self.line.gone()
            await self.end()
        return self.line.ended or "lost"

    async def end(self):
        await self.last_words()
        if self.looking_at is not None:
            await asyncio.wait({self.looking_at}, timeout=LAST_LOOK_S)
            if self.keeps and any(refusal for _, refusal in (*self.asked_about, *self.doubtful)):
                self.forget()
        if self.speech:
            self.stop_speaking()
        for job in list(self.jobs):
            job.cancel()
        await asyncio.gather(*self.jobs, return_exceptions=True)
        for text in self.to_say:
            self.keep(NOTE, UNSAID.format(text=text))
        self.to_say.clear()
        if self.keeps:
            self.note(partial(store.written, store.late, self.id, list(self.waits)))
        await asyncio.gather(*self.writing, return_exceptions=True)
        await self.close()

    async def last_words(self):
        """Reads what they said right before it was over, since that may be that they want nothing kept."""
        if self.parting is not None:
            await asyncio.wait({self.parting}, timeout=LAST_READ_S)
        if not self.ears.length:
            return
        if not self.sure:
            with contextlib.suppress(Deaf, asyncio.TimeoutError):
                self.reading = await asyncio.wait_for(self.ears.look(), LAST_READ_S) or self.reading
        if not self.reading:
            return
        if checking.wants_no_notes(self.reading):
            self.forget()
        else:
            self.keep(THEY, self.reading, self.line.speaker())
            self.doubt(self.reading)

    async def close(self):
        """Lets go of the mind and the voice."""
        live.pop(self.id, None)
        for each in (self.mind, self.voice):
            with contextlib.suppress(Exception):
                await each.close()

    async def stop(self):
        """The owner hangs up: at once, without a goodbye."""
        if self.line is None:
            await self.off()
            return
        self.closing = True
        self.line.hush()
        await self.line.hang_up("he")

    def job(self, work):
        task = asyncio.create_task(work)
        self.jobs.add(task)
        task.add_done_callback(self.jobs.discard)
        return task

    async def listen(self, pcm):
        """Takes one piece of their sound, and does what is due."""
        before, at = self.quiet.talking, self.ears.length
        now, talking = self.clock(), self.quiet.feed(pcm)
        if talking and not self.ears.length:
            self.spoke_before = self.spoken_at if self.spoke_from else float("-inf")
            self.spoke_from, self.whose, self.gap = now, "", None
        self.ears.feed(pcm, talking)
        if self.brief.named and self.opened and not self.closing:
            self.follow(now, talking and not before, at)
        if talking:
            self.spoken_at = self.quiet_since = now
            self.silences = 0
            self.goes_on()
        elif self.playing():
            self.quiet_since = now
        if self.closing:
            return
        if not self.opened:
            return self.open(now)
        if now - self.began > self.brief.most_s - LAST_S:
            return self.leave(self.said["limit"], "limit")
        if self.to_say and not talking and not (self.speech and self.speech.firm):
            return self.say_his(self.to_say.pop(0))
        free = not self.ears.length and not self.busy() and self.quiet.still > DONE_S
        if self.aloud and free:
            self.recite(self.aloud.pop(0))
        elif self.owed and free:
            self.answer_owed()
        elif self.ears.length and not talking:
            self.pause(now)
        elif not self.ears.length and not self.brief.named and not self.busy() and now - self.quiet_since > (WAIT_S if self.waiting else STILL_S):
            self.nobody(now)
        elif talking and self.ears.length / (RATE * WIDTH) - self.lived > self.brief.live_s and self.looking is None:
            self.look(False)

    def playing(self):
        return self.speech is not None or self.line.left() > 0

    def busy(self):
        return self.playing() or self.thought is not None

    def open(self, now):
        """Says the first sentence, once they have said hello or said nothing for a moment."""
        waited, spoke = now - self.began, self.ears.length > 0
        if self.looking is not None:
            return
        if spoke and not self.sure and self.quiet.still > PAUSE_S:
            return self.look(True, think=False)
        if self.brief.greeted and waited < GREETING_MOST_S and (not self.sure or self.quiet.still < GREETED_S if spoke else waited < GREET_S):
            return
        self.opened = True
        greeting = self.reading
        if greeting:
            self.they(greeting)
        self.fresh()
        if checking.wants_no_notes(greeting):
            return self.unkept(asked=True)
        if self.brief.opening:
            self.recite(self.brief.opening)

    def fresh(self):
        self.ears.over()
        self.reading, self.sure, self.looked, self.lived = "", False, 0, 0

    def goes_on(self):
        """They speak: what was begun because they were quiet is not wanted any more, and he stops when they cut in."""
        self.sure = False
        if self.speech and self.speech.begun and not self.speech.firm and self.quiet.lasted > CUT_IN_S and not self.brief.named:
            self.stop_speaking()
        if self.thought and not self.speech and self.quiet.lasted > GO_ON_S:
            self.drop_thought()

    def pause(self, now):
        """They are quiet: reads what they said, and when the quiet has lasted answers it."""
        if self.looking is None and self.looked < self.ears.length and not self.sure and self.quiet.still > PAUSE_S:
            return self.look(True)
        if not self.sure or self.speech and self.speech.firm:
            return
        if not self.reading:
            return self.fresh()
        if self.quiet.still > enough(self.reading):
            self.done()

    def follow(self, now, began, at):
        """In a meeting: whose words these are. Whoever takes over begins a go of their own, and so does the one who speaks after a long quiet. A line may
        say up to TURN_S late who speaks, so the go is parted at the last pause before that. When it names the next one in a moment of quiet, what was heard is
        over, unless the name it showed until then may still be of the one who spoke before."""
        who, sure = self.line.speaker(), self.shown_at > min(self.spoke_from, self.spoke_before + APART_S)
        if who != self.shown:
            self.shown, self.shown_at = who, now
        if began and at:
            start = max(at - int(BEGIN_S * RATE) * WIDTH, 0)
            if now - self.spoken_at > APART_S:
                self.part(start)
            else:
                self.gap = now, start
        if not who or who == self.whose:
            return
        if self.whose and self.ears.length:
            if self.gap and now - self.gap[0] < TURN_S:
                self.part(self.gap[1])
            elif now - self.spoke_from > TURN_S or self.quiet.still and sure:
                self.part(self.ears.length)
        self.whose = who

    def part(self, at):
        """Ends a go in the middle of the sound. What came before is read beside what goes on, and before it."""
        done, pcm = self.ears.part(at)
        self.drop_thought()
        self.reading, self.sure, self.looked, self.lived, self.gap = "", False, 0, 0, None
        self.spoke_from = self.clock() - self.ears.length / (RATE * WIDTH)
        self.parting = self.job(self.parted(self.parting, done, pcm, self.whose))

    async def parted(self, before, done, pcm, who):
        if before is not None:
            await asyncio.wait({before})
        try:
            text = f"{done} {await self.ears.hear(pcm)}".strip()
        except Deaf:
            text = done
        if not text:
            return
        self.they(text, who)
        if checking.wants_no_notes(text):
            return self.unkept(asked=named_in(text, self.brief.named))
        if self.closing:
            return
        if named_in(text, self.brief.named):
            self.owed = text

    def answer_owed(self):
        """Somebody asked him, and another one spoke right after it."""
        self.think(self.owed, taken=True)
        self.owed = ""
        self.unseen.clear()
        self.answer()

    def look(self, sure, think=True):
        self.looked = self.ears.length
        self.lived = self.looked / (RATE * WIDTH)
        self.looking = self.job(self.read(sure, think))

    async def read(self, sure, think):
        spoken, go = self.spoken_at, self.ears.go
        try:
            if self.parting is not None:
                await asyncio.wait({self.parting})
            text = await self.ears.look()
        except Deaf:
            return self.leave(self.said["lost"], "lost")
        finally:
            self.looking = None
        if go != self.ears.go:
            return
        self.reading = text
        if text:
            self.show(THEY, text, self.line.speaker())
        if not sure or spoken != self.spoken_at:
            return
        self.sure = True
        if text and think and self.wanted(text) and not (self.speech and self.speech.firm) and not checking.wants_no_notes(text) and not checking.asks_whether_machine(text):
            self.think(text)

    def wanted(self, text):
        """Whether he answers this: always on a call, and in a meeting only when his name was said, or was said just before."""
        return not self.brief.named or bool(self.owed) or named_in(text, self.brief.named) or self.spoke_from < self.called_until

    def typed(self, speaker, text):
        """Somebody on the line wrote this where all can read it, such as in the chat of a meeting. It counts as said, also while he is leaving."""
        self.they(text, speaker)
        if checking.wants_no_notes(text):
            return self.unkept(asked=named_in(text, self.brief.named))
        if not self.closing and self.brief.named and named_in(text, self.brief.named):
            self.owed = text

    def they(self, text, speaker=None):
        speaker = self.line.speaker() if speaker is None else speaker
        self.keep(THEY, text, speaker)
        self.brief.check.heard(text)
        self.unseen.append(f"{speaker}: {text}" if speaker else text)
        del self.unseen[:-WAITING_MOST]
        self.doubt(text)

    def doubt(self, text):
        """Has a line looked at that may say, in words of its own, that nothing is to be written down. The talk goes on meanwhile."""
        if self.brief.doubts is None or not self.keeps or checking.wants_no_notes(text) or not self.brief.doubts.may(text, self.line.just_told()):
            return
        self.doubtful.append((text, self.brief.doubts.refuses(text)))
        if self.looking_at is None:
            self.looking_at = self.job(self.look_at_doubts())

    async def look_at_doubts(self):
        """Asks about all lines that came meanwhile at once, and once more when nobody can tell. Then a refusal counts."""
        try:
            while self.doubtful and self.keeps:
                self.asked_about, self.doubtful = self.doubtful, []
                if await self.objects(self.asked_about) and self.keeps:
                    self.forget() if self.line.ended else self.unkept(asked=False)
                self.asked_about = []
        finally:
            self.looking_at = None

    async def objects(self, doubtful):
        for _ in range(2):
            try:
                return await self.brief.doubts.objects(self.lines[-LINES_BEFORE:], [text for text, _ in doubtful], self.brief.notice)
            except Exception as error:
                log.warning("nobody could tell whether they want no notes: %s", type(error).__name__)
        return any(refusal for _, refusal in doubtful)

    def done(self):
        """They are done with what they had to say."""
        text, wanted = self.reading, self.wanted(self.reading)
        if self.speech and agrees(text) and not self.answers_him():
            self.they(text)
            self.drop_thought()
            return self.fresh()
        self.they(text)
        self.fresh()
        self.waiting = False
        if checking.wants_no_notes(text):
            return self.unkept(asked=wanted)
        if not wanted:
            return self.drop_thought()
        if self.brief.named and named_in(text, self.brief.named) and len(re.findall(r"\w+", text)) <= 2:
            self.called_until = self.clock() + NAME_S
            return self.drop_thought()
        self.called_until, self.owed = 0.0, ""
        if self.speech:
            self.stop_speaking()
        honest = self.said["person" if checking.asks_whether_person(text) else "machine"] if checking.asks_whether_machine(text) else ""
        if honest:
            self.told.append(SAID_ALREADY.format(text=honest))
        if self.told or self.thought is None or self.thought.asked != text:
            self.think(text, taken=True)
        self.unseen.clear()
        self.answer(first=honest)

    def answers_him(self):
        """Whether a short word over the end of his sentence is an answer, since he just asked something."""
        return bool(self.speech.text) and self.speech.text[-1].rstrip().endswith("?") and self.line.left() < ANSWERED_S

    def think(self, text, taken=False):
        """Begins an answer to all they said since the last one."""
        went_on = self.thought is not None or self.told and self.told[-1] == GO_ON
        self.drop_thought()
        told = [each for each in self.told if each != GO_ON]
        self.told = []
        asked = "\n".join(self.unseen if taken else [*self.unseen, text])
        thought = self.thought = Thought(text, told)
        thought.task = self.job(self.write(thought, "".join(told) + (GO_ON if went_on else "") + asked))

    async def write(self, thought, asked):
        try:
            for again in (False, True):
                try:
                    async with contextlib.aclosing(self.mind.answer(asked)) as pieces:
                        async for piece in pieces:
                            thought.given = True
                            thought.pieces.put_nowait(piece)
                    break
                except Lost as error:
                    log.warning("no answer to what they said: %s", error)
                    if again or thought.given:
                        thought.pieces.put_nowait(Lost(str(error)))
                        return
                    asked = self.whole_story() + asked
        finally:
            thought.pieces.put_nowait(None)

    def whole_story(self):
        """All of it so far, for a mind that has to start over."""
        return "(You were cut off and start again here. So far:\n" + "\n".join(self.lines) + "\nNow they say:)\n" if self.lines else ""

    def drop_thought(self):
        thought, self.thought = self.thought, None
        if thought is None:
            return
        thought.task.cancel()
        self.told = [*thought.told, *(each for each in self.told if each != GO_ON), GO_ON]

    def answer(self, first=""):
        """Says what is being written, from its first piece on."""
        thought, self.thought = self.thought, None
        speech = self.speech = Speech(thought=thought)
        speech.task = self.job(self.speak(speech, thought, first))

    async def speak(self, speech, thought, first=""):
        utterance = speech.utterance = self.voice.utter()
        sound = self.job(self.pump(speech, utterance))
        holding = self.job(self.hold(speech))
        try:
            if first:
                speech.firm = True
                self.play(speech, first, self.voice.made(first))
                speech.firm = False
            pieces = Pieces(whole=lambda clause: bool(self.brief.check.wrong(clause)) or checking.ends_in_number(clause))
            going = True
            while going:
                piece = await thought.pieces.get()
                if isinstance(piece, Lost):
                    speech.leave = "lost"
                    break
                going = piece is not None
                for kind, what in (pieces.feed(piece) if going else pieces.end()):
                    if speech.leave:
                        break
                    if kind == "say":
                        await self.say(speech, utterance, what)
                    elif what == "hang up":
                        speech.leave = "he"
                    elif what == "no notes":
                        return self.unkept(asked=True)
                    elif what == "wait":
                        self.waiting = True
                        holding.cancel()
                    else:
                        await self.press(what.removeprefix("press "))
            await utterance.end()
            await sound
            holding.cancel()
            while self.line.left() > 0 and not self.line.ended:
                await asyncio.sleep(0.03)
        except Mute as error:
            log.warning("he cannot speak: %s", error)
            speech.leave = "lost"
        finally:
            for each in (sound, holding):
                each.cancel()
        self.told_whole(speech)
        if speech.leave == "lost":
            self.leave(self.said["lost"], "lost")
        elif speech.leave:
            self.closing = True
            await self.line.hang_up("he")

    async def say(self, speech, utterance, sentence):
        wrong = self.brief.check.wrong(sentence, " ".join(speech.text))
        if wrong:
            log.info("a sentence was held back: %s", wrong)
            sentence = self.said[{"denies": "honest"}.get(wrong, wrong)]
            self.told.append(INSTEAD.format(text=sentence))
            if sentence in speech.text:
                return
        speech.text.append(sentence)
        self.show(HE, " ".join(speech.text))
        await utterance.say(sentence)

    async def pump(self, speech, utterance):
        """Hands the sound of the voice to the line as it comes."""
        async for pcm in utterance.sound():
            self.heard_first(speech)
            speech.sent_s += seconds(pcm)
            self.line.play(pcm)

    def heard_first(self, speech, holding=False):
        """Notes how long they waited, at the first sound after their last word."""
        if speech.begun:
            return
        speech.begun = not holding
        if self.waits and self.waits[-1].get("at") == self.spoken_at:
            self.waits[-1]["answer"] = round((self.clock() - self.spoken_at) * 1000)
        else:
            late = round((self.clock() - self.spoken_at) * 1000)
            self.waits.append({"at": self.spoken_at, "first": late, **({} if holding else {"answer": late})})

    async def hold(self, speech):
        """Fills the gap when the answer is not there yet."""
        await asyncio.sleep(max(self.spoken_at + HOLD_S - self.clock(), 0))
        if speech.text and not speech.begun:
            await asyncio.sleep(COMING_S)
        if not speech.begun and not self.quiet.talking and not self.brief.named:
            pcm = self.voice.made(random.choice(self.said["wait"]))
            if pcm:
                self.heard_first(speech, holding=True)
                self.line.play(pcm)

    def play(self, speech, text, pcm):
        self.heard_first(speech)
        speech.text.append(text)
        speech.sent_s += seconds(pcm)
        self.show(speech.who, " ".join(speech.text))
        self.line.play(pcm)

    def recite(self, text, firm=True, who=HE, leave=""):
        """Says a text of the hub or of the owner, word for word."""
        speech = self.speech = Speech(firm=firm, who=who, leave=leave)
        speech.task = self.job(self.reciting(speech, text))

    async def reciting(self, speech, text):
        try:
            pcm = self.voice.made(text)
            if pcm:
                self.play(speech, text, pcm)
            else:
                utterance = speech.utterance = self.voice.utter()
                speech.text.append(text)
                self.show(speech.who, text)
                await utterance.say(text)
                await utterance.end()
                await self.pump(speech, utterance)
            while self.line.left() > 0 and not self.line.ended:
                await asyncio.sleep(0.03)
        except Mute as error:
            log.warning("he cannot speak: %s", error)
            speech.leave = speech.leave or "lost"
        self.told_whole(speech)
        if speech.leave:
            self.closing = True
            await self.line.hang_up(speech.leave)

    def told_whole(self, speech):
        """He said all of it."""
        if self.speech is speech:
            self.speech = None
        if speech.text:
            self.keep(speech.who, " ".join(speech.text))
        self.quiet_since = self.clock()

    def stop_speaking(self):
        """They cut in: he is silent at once, and his next answer knows how much of this one they heard."""
        speech, self.speech = self.speech, None
        speech.task.cancel()
        if speech.utterance:
            self.job(speech.utterance.cut())
        if speech.thought:
            speech.thought.task.cancel()
        unheard, text = self.line.hush(), " ".join(speech.text)
        share = max(0.0, 1 - unheard / speech.sent_s) if speech.sent_s else 0.0
        heard = text[:int(len(text) * share)].rpartition(" ")[0] if share < 1 else text
        if heard:
            self.keep(speech.who, heard if heard == text else f"{heard} ...")
        elif speech.typed:
            self.to_say.insert(0, speech.typed)
        if speech.who == HE and heard != text:
            self.told.append(HEARD_HALF.format(heard=heard) if heard else HEARD_NONE)

    def nobody(self, now):
        """Nobody says anything: he asks once, and then hangs up."""
        self.quiet_since = now
        self.silences += 1
        if self.silences > 2:
            return self.leave(self.said["gone"], "he")
        self.spoken_at = now
        self.think(SILENT)
        self.answer()

    async def press(self, keys):
        if self.brief.check.presses(keys):
            log.info("a key was held back")
            self.told.append(NOT_PRESSED.format(keys=keys))
            return
        if await self.line.press(keys):
            self.keep(NOTE, f"Pressed {keys}")

    def leave(self, text, why, asked=False):
        """Says one last thing and ends it. Among several people, where nobody `asked` him, he writes it instead of saying it."""
        if self.closing:
            return
        self.closing = True
        self.drop_thought()
        if self.speech:
            self.stop_speaking()
        if self.brief.named and not asked:
            self.job(self.write_and_go(text, why))
        else:
            self.recite(text, leave=why)

    async def write_and_go(self, text, why):
        await self.line.write(text)
        await self.line.hang_up(why)

    def unkept(self, asked):
        """They want nothing written down: what was goes, and so does he."""
        self.forget()
        self.leave(self.said["no_notes"], "he", asked)

    def forget(self):
        self.keeps = False
        self.lines.clear()
        self.now = {}
        store.hide(self.id)
        self.note(partial(store.surely, store.forget, self.id))

    def give(self, text, client_id=""):
        """Takes a line the owner typed, to be said as soon as they are quiet. One that comes twice with the same id is said once."""
        if client_id and client_id in self.given:
            return
        self.given.add(client_id)
        self.to_say.append(text)

    def say_his(self, text):
        """Has him say what the owner typed, word for word."""
        self.drop_thought()
        if self.speech:
            self.stop_speaking()
        self.told.append(HE_SAID.format(name=self.brief.owner, text=text))
        self.recite(text, firm=True, who=OWNER)
        self.speech.typed = text

    def keep(self, who, text, name=""):
        """Keeps a line and shows it on his screens."""
        if who in (HE, OWNER):
            self.characters += len(text)
        if self.keeps:
            self.lines.append(f"{'You' if who in (HE, OWNER) else name or 'They'}: {text}")
            del self.lines[:-LINES_MOST]
            self.note(partial(store.written, store.add, self.id, who, text, name, time.time()))
        self.now = {}

    def note(self, write):
        """Has something written in the database, in its turn and on a thread, since a write can wait for another one and the sound must not."""
        writing = asyncio.create_task(self.written(write))
        self.writing.add(writing)
        writing.add_done_callback(self.writing.discard)

    async def written(self, write):
        try:
            await write()
        except sqlite3.Error:
            log.exception("what was said could not be written down")
        self.changed()

    def show(self, who, text, name=""):
        """What is being said right now, before it is a line."""
        self.now = {"who": who, "name": name, "text": text}
        self.changed()

    def changed(self):
        """Has his screens read this talk again. The words are not in it, since a screen that others see hides them (routes.py)."""
        events.publish({"kind": "dialogue", "id": self.id})

"""A turn that begins before he is known to be done with his line (POST /v1/chat with "tentative").

The client hears a short quiet and sends the words it has. The hub reads them, asks Jev, builds the bracket and lets the
model begin, and the first lines of the answer go to the client, which plays none of them yet. Then the client says what it
was (POST /v1/chat/settle): keep makes it an ordinary turn, and anything else leaves nothing behind.

Nothing with an effect happens before that. This module only reads. It runs the same steps as a turn of brains.py
(read_line, how_things_stand, bracket), so the kept turn, which does everything a turn does, finds them done and takes over the answer
under way. It stops short of the model (Halt) wherever the ordinary turn would do something else with the line than
answer it: a plain order, an answer to something that waits for him, work beside a busy turn.

The model runs in the conversation's own session, so what is kept is already part of it. A tool that only looks something up runs at
once (Tool.looks in hub/part.py); any other waits in the lock guard until the kept turn arms its own limits
(lockguard.hold, waited). A dropped start is interrupted and its message taken out of the session again
(ClaudeSession.take_back), and the conversation goes on as if it had never been said.

What a dropped start costs is the model's reading of the conversation, from the cache, and the words written until then. So
only so many an hour may be dropped (headstart.dropped_per_hour), and none begin while a plan window is nearly used
up (headstart.limit_share). Past either the hub still reads the line ahead, which costs next to nothing.
"""

import asyncio
import collections
import json
import logging
import time
import types
import uuid

from . import begun, brains, duty, followup, hearing, hisline, lockguard, outside, packs, parts, personas, questions, quick, rolling, sentences, settings, threads

logger = logging.getLogger(__name__)

SETTLE_S = 20
LOOK_S = 0.4
UNDO_S = 6
HOUR_S = 3600
SETTLED_S = 60
MAIN = "main"

_dropped = collections.deque(maxlen=500)
counts = collections.Counter()
_settled = {}


class Halt(Exception):
    """The line is not answered ahead. What was read of it stands."""


def enabled():
    return str(settings.get("headstart.enabled") or "on").strip().lower() not in ("0", "off", "false", "no") and not duty.is_standby()


def _number(key):
    try:
        return max(0, int(float(settings.get(key))))
    except (TypeError, ValueError):
        return int(settings.DEFAULTS[key])


def used_up(now=None):
    """The share of the fullest plan window that is still open, in percent."""
    now = time.time() if now is None else now
    try:
        windows = json.loads(settings.get("limits.claude") or "{}").get("windows") or {}
    except (ValueError, AttributeError):
        return 0
    return max((float(each.get("utilization") or 0) * 100 for each in windows.values()
                if isinstance(each, dict) and float(each.get("resetsAt") or 0) > now), default=0)


def held_back(now=None):
    """Why no model may begin ahead just now, or nothing."""
    now = time.time() if now is None else now
    if sum(now - at <= HOUR_S for at in _dropped) >= _number("headstart.dropped_per_hour"):
        return "enough were dropped this hour"
    if used_up(now) >= _number("headstart.limit_share"):
        return "a plan window is nearly used up"
    return ""


def report(now=None):
    """What the starts came to since the hub started, for GET /v1/voice/timing."""
    now = time.time() if now is None else now
    return {**{name: counts[name] for name in ("begun", "answered", "kept", "taken_over", "dropped", "dropped_answers", "dropped_tokens", "not_taken_back")},
            "dropped_last_hour": sum(now - at <= HOUR_S for at in _dropped), "held_back": held_back(now)}


def awaited(line):
    """Whether something may take this line before the brain does, so it is no line to answer ahead."""
    return bool(questions.live()) or any(hook(line) for hook in parts.hooks("awaits his line"))


class Later:
    """Stands in for what the kept turn shows of the model's work. Calls made before there is one are made then, in order."""

    def __init__(self):
        self.calls, self.target = [], None

    def add(self, piece):
        self._call("add", piece)

    def aside(self):
        self._call("aside")

    def block(self):
        self._call("block")

    def stands(self):
        self._call("stands")

    def answered(self):
        self._call("answered")

    def _call(self, name, *args):
        if self.target is None:
            self.calls.append((name, args))
        elif self.target:
            getattr(self.target, name)(*args)

    def go(self, target):
        """target False: nobody shows it."""
        self.target = target or False
        for name, args in self.calls if target else ():
            getattr(target, name)(*args)
        self.calls.clear()


class Start:
    """One line answered ahead.

    line       the hisline.Line, its text as the turn reads it
    who        the device it came from
    persona    who answers, called whether he said it after a wake word, and who_now what says who would answer it by now
    shown      the origin as the brain reads it, and notes what the client says of the moment
    gate       the intro's (hub/intro.py), on_brain the hook for the beat when there is none
    state      pending, then kept, dropped, or gone when the hub gave it up by itself"""

    def __init__(self, line, who, persona, *, called=False, who_now=None, shown="", notes=(), images=None, desktop=None, gate=None, on_say=None, on_brain=None, on_persona=None):
        self.id = uuid.uuid4().hex
        self.line, self.who, self.persona, self.called = line, who, persona, called
        self.who_now = who_now
        self.shown, self.notes, self.images, self.desktop = shown or line.origin, list(notes), images, desktop
        self.gate, self.on_say, self.on_brain, self.on_persona = gate, on_say, on_brain, on_persona
        self.arrived = time.time()
        self.state = "pending"
        self.settled_at = None
        self.settled, self.over = asyncio.Event(), asyncio.Event()
        self.opened = self.read = self.model = self.session = None
        self.made = asyncio.get_running_loop().create_future()
        self.known = None
        self.marks = {}
        self.told_brain = False
        self.voice = ""
        self.showed = False
        self.entry = None
        self.said = []
        self.holding = False
        self.taken = self.adopted = False
        self.why = ""
        self.steps, self.on_step = [], None
        self.words = Later()
        counts["begun"] += 1
        self.task = asyncio.create_task(self._run())

    @property
    def key(self):
        return str(self.line.body.client_id)

    @property
    def pending(self):
        return self.state == "pending"

    @property
    def running(self):
        """Whether the model answers the line, or may do so yet. A kept one is then the brain's and nobody else's."""
        return not self.task.done()

    def alone(self):
        """Whether no line before it is worked on, which its turn would go into."""
        return not (self.running or self.showed) or not followup.lines.get(self.line.conv)

    def settle(self, state):
        """A kept line stands among those that are worked on from here on, so whatever he says next finds it."""
        if self.pending:
            self.state, self.settled_at = state, time.time()
            if state == "kept" and self.called and self.line.conv:
                self.entry = followup.begin(self.line.conv, self.line.text, self.persona, place=self.line.origin)
            if begun.starts.get(self.key) is self:
                begun.starts.pop(self.key)
            now = time.monotonic()
            for old in [key for key, each in _settled.items() if now - each[2] > SETTLED_S]:
                _settled.pop(old)
            _settled[self.key] = (self.who, state, now)
            self.settled.set()
            if state != "kept":
                self.over.set()
                if self.gate is not None:
                    self.gate.cancel()

    async def outcome(self, gone=None):
        """Waits for the client's word. gone: whether it hung up, which drops the start like no word at all does."""
        until = time.monotonic() + SETTLE_S
        while self.pending:
            left = until - time.monotonic()
            if left <= 0 or gone is not None and await gone():
                self.settle("gone")
                break
            try:
                await asyncio.wait_for(self.settled.wait(), min(left, LOOK_S))
            except asyncio.TimeoutError:
                continue
        counts["kept" if self.state == "kept" else "dropped"] += 1
        return self.state

    async def close(self):
        """The turn is over, or there is none: what nobody took over is taken back."""
        self.settle("gone")
        self.over.set()
        if self.entry is not None:
            self.entry.stored(None)
            followup.end(self.entry)
        await asyncio.shield(self.task)

    async def release(self):
        """Lets the conversation go. What the kept turn did not take over is taken back first. One that does not hold it yet never
        will (_go_on), so nobody waits for that."""
        self.over.set()
        if self.holding:
            await asyncio.shield(self.task)

    def fits(self, conv, text):
        """Whether this is the line it was begun for."""
        return conv == self.line.conv and text == self.line.text

    async def _run(self):
        try:
            await self._prepare()
        except Halt as why:
            self.why = str(why)
            logger.info("a line from %s was not answered ahead: %s", self.line.source, why)
        except Exception:
            logger.exception("a head start failed")
            self.why = "failed"
        finally:
            if not self.made.done():
                self.made.set_result(None)
            if self.known is not None and not self.adopted:
                self.known.news.heard(False)

    def _go_on(self):
        if self.over.is_set():
            raise Halt("settled before the model began")

    async def _prepare(self):
        line, text, origin, persona = self.line, self.line.text, self.line.origin, self.persona
        if not (line.plain and line.conv == MAIN):
            raise Halt("more than a plain line")
        if brains.turn_backend(origin, None) != "claude" or not rolling.enabled() or brains.handed_over(line.conv):
            raise Halt("not a line for the main session")
        if brains.busy(line.conv) or followup.lines.get(line.conv) or threads.command(text) or await asyncio.to_thread(awaited, line):
            raise Halt("it may be for something else")
        if self.on_persona is not None:
            self.on_persona(persona)
        looking = asyncio.create_task(asyncio.to_thread(lockguard.for_turn, origin))
        if threads.enabled():
            self.opened = asyncio.create_task(asyncio.to_thread(threads.open_pick, text, skip=text))
        opened = await self.opened if self.opened is not None else None
        if self.gate is not None:
            self.gate.start()
        self.read = asyncio.create_task(brains.read_line(line.conv, text, origin, opened, persona, desktop=self.desktop, images=self.images, gate=self.gate))
        read = await asyncio.shield(self.read)
        self._mark("asked")
        if self.gate is not None:
            self.gate.heard(read.answer)
        event, needs_context = brains.pick_event(line.conv, text, read.events, read.labels, read.answer)
        decision = brains.pick_tier(line.conv, text, self.images, origin, read.answer, event=event, needs_context=needs_context, tentative=True)
        if decision is not None and (decision.direct or decision.handoff or decision.background) or quick.of(decision) is not None \
                or read.asked and parts.ask("desk command", read.answer, text, self.desktop):
            raise Halt("an order, not a line to answer")
        guard = await looking
        self._mark("guarded")
        if guard.restricted:
            raise Halt("the screen is locked")
        self._go_on()
        self.showed = True
        if self.gate is not None:
            self.gate.beat = brains.wants_beat(text)
            await self.gate.open()
        elif self.on_brain is not None:
            self.told_brain = True
            await self.on_brain(beat=brains.wants_beat(text))
        self.known = await brains.how_things_stand(line.conv, text, origin, persona, guard, tentative=True)
        notes = self.known.before + ([brains.CONTEXT_NOTE] if needs_context else []) + self.notes + [note.text for note in self.known.noted]
        needed = await brains.packs_for(text, False, self.known.noted, read.answer) if packs.enabled() else []
        needed = list(dict.fromkeys(needed))
        if self.known.news.text:
            notes.append(self.known.news.text)
        self._mark("noted")
        picked = threads.guess(opened, read.answer) if opened is not None else None
        self._mark("picked")
        why = held_back()
        if why:
            raise Halt(why)
        if brains.busy(line.conv) or self.pending and followup.lines.get(line.conv):
            raise Halt("another line came first")
        self._go_on()
        async with brains.in_turn(line.conv, persona, True) as beside:
            if beside:
                raise Halt("another line came first")
            self.holding = True
            self._mark("locked")
            read_before = outside.kept(line.conv)
            before = lockguard.hold(line.conv, guard, self.id)
            try:
                lockguard.note_turn(lockguard.turn_path(line.conv), origin, None, text, persona=persona)
                try:
                    await self._answer(notes, needed, picked, read, decision)
                except Exception:
                    logger.exception("a head start failed")
                if self.model is None:
                    self.made.set_result(None)
                await self.over.wait()
            finally:
                try:
                    if not self.adopted:
                        await self._undo()
                finally:
                    if not self.adopted and lockguard.put_back(line.conv, before, self.id):
                        outside.put_back(line.conv, read_before)

    async def _answer(self, notes, needed, picked, read, decision):
        line, text, persona = self.line, self.line.text, self.persona
        self.session = session = await brains.conv_session(line.conv, persona)
        if self.called:
            notes = brains.with_heard(notes, persona)
        made = await brains.bracket(line.conv, text, text, self.shown, persona, session, gate=self.gate, room=read.room, needed=needed, notes=notes,
                                    picked=picked if picked is not None and picked.source not in ("off", "error") else None)
        self._mark("context")
        if self.over.is_set():
            return
        session.said, session.needed = text, needed
        session.begins_ahead()
        counts["answered"] += 1
        self.model = asyncio.create_task(brains.run_claude(
            line.conv, made.message, self.images, self._stepped, decision, session=session, persona=persona,
            on_text=self.words, **({"on_say": self._say} if self.on_say is not None else {})))
        self.made.set_result(made)

    async def _say(self, text):
        if self.gate is not None:
            if self.gate.repeats(text):
                return
            self.gate.answer_first()
        self.said.append(text)
        await self.on_say(text)

    async def _stepped(self, label):
        if self.on_step is None:
            self.steps.append(label)
        else:
            await self.on_step(label)

    def _mark(self, name):
        self.marks[name] = time.time()

    async def _undo(self):
        """Stops the model and takes the line out of the session."""
        if self.model is None:
            return
        _dropped.append(time.time())
        counts["dropped_answers"] += 1
        try:
            tokens, clean = await self.session.take_back(self.model, UNDO_S)
        except Exception:
            logger.exception("a head start could not be taken back")
            self.session.kill()
            self.session.forget()
            tokens, clean = 0, False
        counts["dropped_tokens"] += tokens
        counts["not_taken_back"] += not clean

    async def heard(self):
        """What was read of the line, for the kept turn. None when it was not."""
        if self.read is None:
            return None
        try:
            return await asyncio.shield(self.read)
        except Exception:
            return None

    def claims(self, persona):
        """Whether the model already answers this turn. Once it says no, the start leaves the line to the turn."""
        if self.holding and not self.over.is_set() and not self.task.done() and persona == self.persona:
            self.taken = True
            return True
        self.over.set()
        return False

    async def message(self):
        """The bracket the model was sent, or None when it never was."""
        return await self.made

    def place(self):
        """The conversation is held by the start until the kept turn is done with it."""
        return _Place(self)

    async def answer(self, on_step, on_text):
        """The turn of the model, whose steps and words show from here on."""
        for label in self.steps:
            await on_step(label)
        self.on_step = on_step
        self.words.go(on_text)
        counts["taken_over"] += 1
        self.adopted = True
        self.session.is_his()
        try:
            return await asyncio.shield(self.model)
        except asyncio.CancelledError:
            self.model.cancel()
            raise


class _Place:
    def __init__(self, start):
        self.start = start

    async def __aenter__(self):
        return False

    async def __aexit__(self, *_):
        self.start.over.set()


def begin(*args, **kwargs):
    start = Start(*args, **kwargs)
    older = begun.starts.get(start.key)
    if older is not None:
        older.settle("gone")
    begun.starts[start.key] = start
    return start


def waiting(client_id, who, text):
    """A start that only waits for its settle, for a line the hub does nothing about before."""
    return begin(hisline.Line(text=text, source="", section={}, conv="", body=types.SimpleNamespace(client_id=client_id), plain=False), who, personas.DIABLO)


def stands(start):
    """Whether the kept turn would go on with what was begun: nothing else may take the line by now, and the same persona
    answers. What the client already got of the answer would be said beside another one otherwise."""
    if start.who_now is not None and start.who_now() != start.persona:
        return False
    return not (start.running and start.line.conv and awaited(start.line))


async def settle(who, client_id, keep, text=None, voice=""):
    """What came of a start: kept, dropped, or gone when the client has to send the line the ordinary way. Asked again within
    SETTLED_S it says the same, so a client whose settle got no answer just asks once more."""
    key = str(client_id)
    start = begun.starts.get(key)
    if start is None:
        owner, state, at = _settled.get(key) or (None, "gone", 0.0)
        if owner != who or time.monotonic() - at > SETTLED_S:
            return "gone"
    elif start.who != who:
        return "gone"
    else:
        if not keep:
            start.settle("dropped")
        elif text is not None and sentences.key(hearing.fix(text)) != sentences.key(hearing.fix(start.line.text)):
            start.settle("gone")
        else:
            start.voice = voice
            same = await asyncio.to_thread(stands, start)
            start.settle("kept" if same and start.alone() else "gone")
        state = start.state
    return "gone" if keep and state == "dropped" else state

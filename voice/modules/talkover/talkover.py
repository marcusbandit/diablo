"""He talks over a reply without the name: his voice goes quiet at once, and either stops there or goes on.

The version before this one stopped a reply for good on a quarter of a second of anything that sounded like
speech, so a cough or a video cut him off. Here the first sign of speech only makes him go quiet with the
place kept (Speaker.hush). Then two questions are asked of what is being said, on a thread of their own: is it
the owner's voice, and are there real words in it that are not his own line. Two yeses stop the reply, and the
words so far open the next line. Anything else and he goes on from the same word (Speaker.go_on).

A Watch is one reply. feed() takes every mic block in order and says HUSH, GO_ON or CUT when that is due. All
its times are the blocks' own stamps, so the bench (evals/talkover) replays hours in minutes through the same code.

After somebody else who talked on although he was quiet, or DIPS_MAX dips that came to nothing, it is wary: he keeps
talking until a second of the speech sounds like the owner, or less when a pause follows it, and stops only for a voice
that is surely the owner's. A video in
the room so costs one dip and no more. The next reply starts wary too, for WARY_S. The talk since its last pause is
kept meanwhile, so the first words are there however late he goes quiet for them.

    ears.talk_over    1 lets him talk over a reply without the name, 0 leaves it to the name (default 0)
"""

import collections
import logging
import threading

import numpy as np

from . import words
from .words import only_stop, waits  # noqa: F401

log = logging.getLogger("diablo.talkover")

RATE = 16000
FRAME = 512
STEP_S = FRAME / RATE
HUSH, GO_ON, CUT = "hush", "go on", "cut"
HIS, OTHER = 1, -1

SPEECH_PROB = 0.6
START, START_OF = 6, 8
FLOOR_DB = -50.0
PRE_ROLL_S = 1.2
FIRST_ASK_S = 0.5
ASK_STEP_S = 0.4
PAUSE_S = 0.2
END_S = 0.4
LIMIT_S = 2.4
WARY_WINDOW_S = 1.0
WARY_STEP_S = 0.4
WARY_BAR = 0.36
WARY_LEAST_S = 0.6
STILL_S = 0.1
WARY_S = 90.0
KEPT_S = 6.0
GAP_S = 0.6
LEAD_S = 0.3
VOICE_S = 3.0
OPEN_S = 2.6
OPEN_GAP_S = 0.8
DIPS_MAX = 2
SPOKEN_S = 0.5
OWN_MOST = 2
OWN_WITHIN_S = 1.5


BARS = ((0.0, 0.40, 0.10), (0.7, 0.42, 0.18), (1.1, 0.45, 0.20), (1.5, 0.50, 0.25))
SURE = 0.45
STOP_BAR = 0.28
PIECE_S = 0.8
STOP_S = 0.9
AGAIN_S = 6.0


def whose(score, spoken_s, sure=False):
    """HIS, OTHER or None for a score on this many seconds of speech. The more there is the higher the owner comes out, and
    a voice much like the owner's hardly does, so the bar rises with it."""
    if score is None:
        return None
    his, other = next((his, other) for least, his, other in reversed(BARS) if spoken_s >= least)
    return HIS if score >= (max(SURE, his) if sure else his) else OTHER if score < other else None


def level_db(audio):
    return 10.0 * float(np.log10(float(np.mean(np.square(audio))) + 1e-12)) if len(audio) else -120.0


class Answer:
    """What a look at the speech so far came to. voice is HIS, OTHER or None when it cannot be told, from what was said
    between since and upto, spoken_s of it speech, both the score of a stop together with the one just before. known is
    whether a word like "stop" sounds as the owner says it, None while nobody knows how that is."""

    def __init__(self, voice=None, score=None, text="", upto=0.0, since=0.0, spoken_s=0.0, both=None, known=None):
        self.voice, self.score, self.text, self.upto, self.since, self.spoken_s, self.both = voice, score, text, upto, since, spoken_s, both
        self.known = known


class Piece:
    """A piece of a dip: from which chunk on, whether a pause came before it, how much of it is speech, and the speech itself."""

    def __init__(self, begin, paused, spoken_s, voiced):
        self.begin, self.paused, self.spoken_s, self.voiced = begin, paused, spoken_s, voiced


def pieces(said):
    """A dip, given as chunks each with whether it is speech, cut at every pause, and what goes on longer than PIECE_S cut
    into pieces of that from its end back, the first up to half as long again. A moment on either side of speech belongs to it."""
    begins, quiet = [], None
    for n, (_, speech) in enumerate(said):
        if speech and (quiet is None or quiet * STEP_S >= PAUSE_S):
            begins.append(max(0, n - 1))
        quiet = 0 if speech else None if quiet is None else quiet + 1
    near, size, found = [any(speech for _, speech in said[max(0, n - 1):n + 2]) for n in range(len(said))], int(PIECE_S / STEP_S), []
    for begin, end in zip(begins, [*begins[1:], len(said)]):
        while begin < end and not near[end - 1]:
            end -= 1
        cuts = [end]
        while cuts[0] - begin >= 1.5 * size:
            cuts.insert(0, cuts[0] - size)
        for first, last in zip([begin, *cuts], cuts):
            found.append(Piece(first, first == begin, sum(speech for _, speech in said[first:last]) * STEP_S, np.concatenate([said[n][0] for n in range(first, last) if near[n]])))
    return found


class Before:
    """A word like "stop" that nothing came of because it could not be told whose it was: the speech of it, voiced, counts
    when it is said again. Nothing else is kept, so a "yeah" of his never lends somebody else his voice."""

    def __init__(self, at, voiced):
        self.at, self.voiced = at, voiced


class Threaded:
    """One look at a time, on a thread of its own, so the mic is never kept waiting. The answer of a look nobody waits
    for any more is dropped."""

    def __init__(self):
        self.answer, self.asked = None, 0

    def start(self, look, stamp):
        self.asked, self.answer = self.asked + 1, None
        mine = self.asked

        def run():
            try:
                answer = look()
            except Exception:
                log.exception("what was said over him could not be judged")
                answer = Answer()
            if mine == self.asked:
                self.answer = answer

        threading.Thread(target=run, name="talk-over", daemon=True).start()

    def take(self, stamp):
        answer = self.answer
        if answer is not None:
            self.answer = None
        return answer


class Watch:
    """voice(clip) is how much the speech in clip sounds like the owner, or None. read(clip) is its words, line() what
    he is saying now, away() whether the owner is talking to somebody else, own(clip) whether the clip is only his
    own voice, which the echo canceller let through, known(text, clip) whether a word alone sounds as the owner says that
    word, or None when it cannot be told (takes.py)."""

    def __init__(self, vad, voice, read, line=lambda: "", looks=None, away=lambda: False, lately=None, own=lambda clip: False,
                 known=lambda text, clip: None):
        self.vad, self.voice, self.read, self.line, self.away, self.own, self.known = vad, voice, read, line, away, own, known
        self.looks = looks or Threaded()
        self.lately = {} if lately is None else lately
        self.wary = None
        self.off = self.ended = False
        self.before = None
        self.dips = self.others = 0
        self.why = ""
        self.last = None
        vad.reset()
        self.rest = np.zeros(0, dtype=np.float32)
        self.kept = collections.deque(maxlen=int(KEPT_S / STEP_S))
        self.owned = collections.deque(maxlen=OWN_MOST)
        self._listen()

    def _listen(self):
        self.hushed_at = None
        self.flags = collections.deque(maxlen=START_OF)
        self.loud = collections.deque(maxlen=START_OF)
        self.speech = collections.deque(maxlen=int(WARY_WINDOW_S / STEP_S))
        self.fresh = 0
        self.busy = False
        self.clip, self.first, self.began, self.spoken, self.quiet = [], 0, None, 0, 0
        self.asked, self.covered = 0.0, 0

    def skip(self, stamp, block):
        """A block that could not be cleaned: nothing before it counts. While he is hushed it is one of silence, so he
        never waits on a mic that hears nothing."""
        if self.hushed_at is not None:
            return self.feed(stamp, np.zeros_like(block))
        return self._forget()

    def drop(self, why):
        """Nothing said now is for him, as when the owner dictates: he goes on if he was hushed."""
        due = self._go_on(why) if self.hushed_at is not None else None
        self._forget()
        return due

    def _forget(self):
        self.vad.reset()
        self.rest = self.rest[:0]
        self.before = None
        self.kept.clear()
        self._listen()

    def feed(self, stamp, block):
        """HUSH, GO_ON or CUT when this block brought one. After a CUT the rest of it waits for taken()."""
        if self.off:
            return self._forget()
        if self.wary is None:
            self.wary = stamp - self.lately.get("others", -WARY_S) < WARY_S
        self.rest = np.concatenate([self.rest, np.asarray(block, dtype=np.float32)])
        due = None
        while len(self.rest) >= FRAME:
            chunk, self.rest = self.rest[:FRAME], self.rest[FRAME:]
            at = stamp - len(self.rest) / RATE
            speech = self.vad.prob(chunk) >= SPEECH_PROB
            self.kept.append((chunk, speech))
            due = (self._hushed(at, chunk, speech) if self.hushed_at is not None else self._listening(at, chunk, speech)) or due
            if due == CUT:
                break
        return due

    def _listening(self, at, chunk, speech):
        self.flags.append(speech)
        self.loud.append(level_db(chunk) if speech else -120.0)
        started = sum(self.flags) >= START and max(self.loud) >= FLOOR_DB
        if not self.wary:
            if not started:
                return None
            if self._only_own(at):
                return None
            before = list(self.kept)[-int(PRE_ROLL_S / STEP_S):]
            return self._hush(at, before, len(before) - START_OF - int(0.2 / STEP_S), sum(self.flags))
        self.quiet = 0 if speech else self.quiet + 1
        if speech:
            self.speech.append(chunk)
            self.fresh += 1
        if self.busy:
            answer = self.looks.take(at)
            if answer is not None:
                self.busy = False
                self.last = answer
                if answer.voice == HIS and self.quiet * STEP_S < GAP_S:
                    talk = self._stretch()
                    return self._hush(at, talk, 0, sum(speech for _, speech in talk), heard=FIRST_ASK_S)
        elif self._due(started):
            clip, self.fresh, self.busy = np.concatenate(self.speech), 0, True
            self.looks.start(lambda: self._glance(clip, at), at)
        return None

    def _only_own(self, at):
        """Whether what started is his own voice let through, and no reason to go quiet. The owner may have begun over it, so
        that much of it is kept, and it is never his own voice more than OWN_MOST times in a row."""
        heard = list(self.kept)[-START_OF - 2:]
        if len(self.owned) == OWN_MOST and at - self.owned[0] < OWN_WITHIN_S or not self.own(np.concatenate([chunk for chunk, _ in heard])):
            return False
        self.owned.append(at)
        self.flags.clear()
        self.loud.clear()
        self.kept.clear()
        self.kept.extend(heard)
        return True

    def _due(self, started):
        """Whether to look at whose voice it is while on guard: at a second of speech, and at less when a pause follows."""
        if started and self.fresh * STEP_S >= WARY_STEP_S and len(self.speech) == self.speech.maxlen:
            return True
        return self.quiet * STEP_S >= PAUSE_S and self.quiet * STEP_S < GAP_S and self.fresh * STEP_S >= WARY_LEAST_S

    def _stretch(self):
        """What was kept from the start of the talk going on now, with a moment before it: back to the last pause."""
        kept, gap, start = list(self.kept), 0, 0
        for n in range(len(kept) - 1, -1, -1):
            gap = 0 if kept[n][1] else gap + 1
            if gap * STEP_S >= GAP_S:
                start = n + gap - int(LEAD_S / STEP_S)
                break
        return kept[max(0, start):]

    def _glance(self, clip, at):
        """Only whose voice it is, for a watch that is wary: not enough to stop him, enough to go quiet for."""
        score = None if self.away() else self.voice(clip)
        return Answer(HIS if score is not None and score >= WARY_BAR else None, score, "", at)

    def _hush(self, at, clip, first, spoken, heard=START_OF * STEP_S):
        """clip is what was said so far, each chunk with whether it is speech, asked about from chunk first on, heard how
        long he has been listened to."""
        self.hushed_at, self.began = at, at - heard
        self.clip, self.first, self.spoken, self.quiet = clip, max(0, first), spoken, 0
        self.asked, self.covered, self.busy, self.heard_s = 0.0, 0, False, 0.0
        self.looks.take(at)
        self.last = None
        return HUSH

    def _hushed(self, at, chunk, speech):
        self.clip.append((chunk, speech))
        self.spoken += speech
        self.quiet = 0 if speech else self.quiet + 1
        since, paused, over = at - self.began, self.quiet * STEP_S >= PAUSE_S, self.quiet * STEP_S >= END_S
        if self.busy:
            answer = self.looks.take(at)
            if answer is None:
                return self._go_on("too slow") if since >= LIMIT_S * 2 else None
            self.busy, self.last = False, answer
            due = self._judge(answer)
            if due:
                return due
        news = self.spoken > self.covered
        if news and since >= FIRST_ASK_S and (paused or at - self.asked >= ASK_STEP_S):
            self._ask(at)
            return None
        if over and not news:
            return self._stops(self.last) or self._go_on("nothing said")
        return self._go_on("undecided") if since >= LIMIT_S else None

    def _ask(self, at):
        said = self.clip[self.first:]
        clip, heard = np.concatenate([chunk for chunk, _ in said]), pieces(said)
        self.voiced = np.concatenate([piece.voiced for piece in heard])
        before = self.before if self.before is not None and at - self.before.at <= AGAIN_S else None
        self.asked, self.covered, self.busy = at, self.spoken, True
        self.heard_s, self.near = self.spoken * STEP_S, self.line()
        self.looks.start(lambda: self._look(clip, heard, at, before), at)

    def _look(self, clip, heard, at, before=None):
        """Whose voice is told from the speech alone: the silence round a word makes anybody's voice less their own. Two may
        talk in one dip, a "yeah" of his and somebody's answer or the other way round, and the two together sound enough like
        him. So the last piece has to sound like him by itself, and what counts begins at the first pause after the last piece
        that does not: with no pause between them, where the one ends and the other begins cannot be told."""
        if self.away():
            return Answer(OTHER, None, "", at)
        score, spoken_s = self._score(heard), sum(piece.spoken_s for piece in heard)
        voice, since = whose(score, spoken_s, sure=self.wary), 0
        if voice == OTHER:
            return Answer(OTHER, score, "", at)
        if len(heard) > 1:
            since = next((n for n in range(len(heard), 0, -1) if not self._like_him(heard[n - 1])), 0)
            while since and since < len(heard) and not heard[since].paused:
                since += 1
            if since == len(heard):
                return Answer(None, score, "", at)
        if since:
            heard, before, clip = heard[since:], None, clip[heard[since].begin * FRAME:]
            score, spoken_s = self._score(heard), sum(piece.spoken_s for piece in heard)
            voice = whose(score, spoken_s, sure=self.wary)
        both = self._score([before, *heard]) if before is not None and voice is None else None
        text = self.read(clip) if voice != OTHER else ""
        known = self._known(text, heard, before) if voice is None and only_stop(text) else None
        return Answer(voice, score, text, at, at - len(clip) / RATE, spoken_s, both, known)

    def _score(self, heard):
        return self.voice(self._voiced(heard))

    def _voiced(self, heard):
        return np.concatenate([piece.voiced for piece in heard])[-int(VOICE_S * RATE):]

    def _known(self, text, heard, before):
        """Whether the word sounds as he says it, by itself or together with the one just before."""
        said = [self.known(text, self._voiced(each)) for each in ([heard] if before is None else [heard, [before, *heard]])]
        return None if None in said else any(said)

    def _like_him(self, piece):
        score = self.voice(piece.voiced)
        return score is not None and score >= STOP_BAR

    def _judge(self, answer):
        if answer.voice == OTHER:
            self.others += 1
            if self._still("somebody else") or self.others >= DIPS_MAX:
                self.lately["others"] = answer.upto
            return self._go_on("somebody else")
        said = words.kind(answer.text, self.near)
        if answer.voice != HIS or said not in (words.STOP, words.WORDS):
            return self._stops(answer)
        if said == words.WORDS and answer.spoken_s < SPOKEN_S:
            return None
        self.why = said
        return CUT

    def _stops(self, answer):
        """CUT for a word like "stop" with nothing before or after it, which is too short to be sure whose it is: it takes
        less of a voice than anything else he says, and one said again is judged together with the first. Once it is known
        how the owner says that word, that decides instead."""
        if self.wary or not self._bare(answer) or self.quiet * STEP_S < PAUSE_S or self.spoken > self.covered:
            return None
        if not (max(answer.score, answer.both or 0.0) >= STOP_BAR if answer.known is None else answer.known):
            return None
        self.why = words.STOP
        return CUT

    def _bare(self, answer):
        return answer is not None and answer.score is not None and self.heard_s <= STOP_S and words.only_stop(answer.text)

    def _go_on(self, why):
        self.why = why
        self.dips += 1
        self.before = Before(self.began, self.voiced) if self._bare(self.last) and self.last.voice is None else None
        self.wary = self.wary or self.ended or self.dips >= DIPS_MAX or self._still(why)
        self._listen()
        return GO_ON

    def _still(self, why):
        """Whether the talk goes on although he went quiet. What ends the moment he does was likely his own voice in the room."""
        return self.quiet * STEP_S < (STILL_S if why == "somebody else" else END_S)

    def his(self):
        """Whether he is being heard out right now."""
        return self.hushed_at is not None

    def open(self, late):
        """Whether to listen on, late seconds after the window to answer a reply closed: he may have begun just before, and
        a short pause in what he says does not close it."""
        lately = sum(speech for _, speech in list(self.kept)[-int(OPEN_GAP_S / STEP_S):])
        return self.his() or late < OPEN_S and (self.busy or lately >= START)

    def after(self):
        """The reply is over: from here on only what is surely the owner's counts, after the dip he may be in."""
        self.ended = True
        if self.hushed_at is None:
            self.wary = True

    def taken(self):
        """What he said so far, for the line he has begun, with a moment before his first word."""
        return np.concatenate([*(chunk for chunk, _ in self.clip or list(self.kept)[-int(PRE_ROLL_S / STEP_S):]), self.rest])


DEFAULT = "0"
_LATELY = {}
_kept = {"vad": None}


def wanted(cfg):
    return str((cfg or {}).get("ears.talk_over", DEFAULT)).strip().lower() not in ("0", "false", "off", "no", "")


def _score():
    from . import voice

    mine = voice.his()
    if mine is None:
        return None

    def score(clip):
        found = voice.embed(clip)
        return None if found is None else float(mine @ found)

    return score


def watch(cfg, read, line=lambda: "", away=lambda: False, own=lambda clip: False):
    """The watch on one reply, or None before the owner's print is made. It hears nothing until away() has said that
    the owner is not talking to somebody else, which is asked on a thread since it may take a moment."""
    from . import takes

    score = _score()
    if score is None:
        return None
    if _kept["vad"] is None:
        from ...vad import SileroVAD

        _kept["vad"] = SileroVAD(cfg["silero_path"])
    made = Watch(_kept["vad"], score, read, line=line, away=away, lately=_LATELY, own=own, known=takes.known)
    made.off = True

    def ask():
        try:
            made.off = bool(away())
        except Exception:
            log.exception("nobody knows whether he is talking to somebody else, so the name it is")

    threading.Thread(target=ask, name="talk-over-away", daemon=True).start()
    return made

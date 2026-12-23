"""One evening at the desk, replayed: replies play on the ears' own output (voice/playback.py) on a clock of their own,
the room answers, and the watch (voice/modules/talkover) hears what the ears would."""

from types import SimpleNamespace

import numpy as np

from voice import playback
from voice.modules.talkover import talkover
from voice.modules.talkover.voice import MODELS

from .room import BLOCK, RATE, STEP, MicPath

DEVICE_S = 0.03
BETWEEN_S = 0.25
REPLY_S = 15.0
AFTER_S = 4.0
TAIL_S = 0.35
ANSWER = "answer"
VOICE_S = 0.05


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class NoGate:
    def open(self, at=None, expected=None):
        return 0

    def close(self, token, at=None):
        pass

    def extend(self, token, seconds):
        pass


class Looks:
    """The looks of a watch, each due after as long as it took on the desk box: the work is done at once, and the
    answer handed over late. delay(read) is how long, by whether the words were read or only the voice was heard, and each
    time a voice was heard after the first takes VOICE_S more. voice.known, when there is one, is how a word alone is told."""

    def __init__(self, delay, read, voice):
        self.delay, self._read, self._voice, self.answer, self.due = delay, read, voice, None, 0.0
        self._known = getattr(voice, "known", lambda text, clip: None)
        self.count = self.reads = self.heard = 0

    def voice(self, clip):
        self.heard += 1
        return self._voice(clip)

    def known(self, text, clip):
        self.heard += len(MODELS)
        return self._known(text, clip)

    def read(self, clip):
        self.reads += 1
        return self._read(clip)

    def start(self, look, stamp):
        self.count, before, self.heard = self.count + 1, self.reads, 0
        self.answer = look()
        self.due = stamp + self.delay(self.reads > before) + VOICE_S * max(0, self.heard - 1)

    def take(self, stamp):
        if self.answer is None or stamp < self.due:
            return None
        answer, self.answer = self.answer, None
        return answer


class Player:
    """Reply after reply on the real Output, its callback driven by the replay's clock."""

    def __init__(self, clock, replies, again_s=1.0):
        self.clock, self.replies, self.again_s = clock, iter(replies), again_s
        self.output = playback.Output(opener=self._open, clock=clock, wall=clock, idle_s=1e9, own=NoGate())
        self.clip = self.reply = None
        self.next_at = 0.3
        self.over = False
        self.output.prime(RATE)
        self.output._cancel_close()

    def _open(self, rate, callback):
        self.callback = callback
        return SimpleNamespace(stop=lambda: None, close=lambda: None)

    @property
    def talking(self):
        return self.clip is not None

    def step(self):
        if self.clip is not None and self.clip.finished.is_set():
            self.clip, self.next_at = None, self.clock.now + (BETWEEN_S if not self.clip.cut else self.again_s)
        if self.clip is None and not self.over and not self.output.held and self.clock.now >= self.next_at:
            self.reply = next(self.replies, None)
            if self.reply is None:
                self.over = True
            else:
                self.clip = self.output.play(self.reply["audio"], RATE)
                self.clip.starts = [start for _, start, _ in self.reply.get("words") or []]
        out = np.zeros((STEP, 1), dtype=np.float32)
        self.callback(out, STEP, SimpleNamespace(outputBufferDacTime=DEVICE_S, currentTime=0.0), None)
        return out[:, 0]

    def line(self):
        return " ".join(word for word, _, _ in (self.reply or {}).get("words") or [])

    def cut(self):
        if self.clip is not None:
            self.output.cut(self.clip)
        self.output._held = False


def play(replies, near, vad, voice, read, ir, delay, seconds=None, media=None, make=talkover.Watch, seed=0, wary=False, floor_db=-67.0,
         stop_at_cut=False, reply_s=REPLY_S, bend=0.0, gaps=(), earlier=None):
    """Replays it. near is the room's own sound, media what else the speakers play. A reply is as many lines as fill
    reply_s. Each gets a watch of its own as in the ears, off its guard as after a quiet minute, or on it with wary, and
    listens on for AFTER_S once it is over. gaps are the mic pieces that go missing, each (seconds, pieces), and earlier the
    lines of the reply before, other ones than it begins with: the same sound twice in a row lines up with either. Returns
    the events, each (seconds, what, why) with ANSWER for a line taken after a reply, the watch's lead at each cut, and the
    seconds it listened: while he spoke, of those off its guard, and after."""
    clock = Clock()
    player, path = Player(clock, replies), MicPath(ir, floor_db=floor_db, seed=seed, bend=bend)
    path.learn(np.concatenate([line["audio"] for line in reversed(earlier or replies)]))
    looks = Looks(delay, read, voice)
    events, leads, heard, spoke = [], [], {"over": 0.0, "off_guard": 0.0, "after": 0.0}, -1.0
    device = np.zeros(int(DEVICE_S * RATE), dtype=np.float32)
    watch, since, watches, over = None, 0.0, 0, None
    steps = int((seconds or len(near) / RATE) * RATE) // STEP
    gaps = {int(second * RATE) // STEP: pieces for second, pieces in gaps}
    for n in range(steps):
        at = n * STEP
        clock.now = at / RATE
        out = player.step()
        talking = player.talking
        spoke = clock.now if talking else spoke
        gated = spoke >= 0.0 and clock.now - spoke <= TAIL_S
        if media is not None and at < len(media):
            piece = media[at:at + STEP]
            out = out + np.pad(piece, (0, STEP - len(piece)))
        device = np.concatenate([device, out])
        far, device = device[:STEP], device[STEP:]
        if n in gaps:
            path.lose(gaps[n])
        piece = near[at:at + STEP]
        got = path.step(far, np.pad(piece, (0, STEP - len(piece))), active=gated)
        if got is None:
            continue
        block, cleaned = got
        stamp = (at + STEP) / RATE
        if over is None and not talking and watch is not None and stamp - since >= reply_s:
            watch.after()
            over = stamp + AFTER_S
            player.next_at = over + talkover.OPEN_S + BETWEEN_S
        if over is not None and stamp > over and (watch is None or talking or not watch.open(stamp - over)):
            watch = over = None
        if talking and watch is None:
            looks.take(float("inf"))
            watch = make(vad, looks.voice, looks.read, line=player.line, looks=looks, lately={"others": stamp} if wary else {}, own=path.echo.own, known=looks.known)
            since, watches = stamp, watches + 1
        if watch is None:
            continue
        usable = cleaned or not gated
        for part, counts in (("over", usable and over is None), ("off_guard", usable and over is None and not watch.wary), ("after", usable and over is not None)):
            heard[part] += BLOCK / RATE if counts else 0.0
        due = watch.feed(stamp, block) if usable else watch.skip(stamp, block)
        if over is not None:
            if due == talkover.GO_ON:
                player.output.go_on()
            if due == talkover.CUT:
                events.append((round(stamp, 3), ANSWER, watch.why))
                leads.append((stamp, watch.taken(), watch.last))
                watch = None
                if stop_at_cut:
                    break
            continue
        if due is None:
            continue
        events.append((round(stamp, 3), due, watch.why if due != talkover.HUSH else ""))
        if due == talkover.HUSH:
            player.output.hold()
        elif due == talkover.GO_ON:
            player.output.go_on(playback.Clip.word_start)
        else:
            leads.append((stamp, watch.taken(), watch.last))
            player.cut()
            watch = None
            if stop_at_cut:
                break
        if player.over and not talking and over is None:
            break
    path.close()
    return SimpleNamespace(events=events, leads=leads, looks=looks.count, replies=watches, **heard)

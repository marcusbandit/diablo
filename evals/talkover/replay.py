"""One evening at the desk, replayed: replies play on the ears' own output (voice/playback.py) on a clock of their own,
the room answers, and the watch (voice/modules/talkover) hears what the ears would."""

from types import SimpleNamespace

import numpy as np

from voice import playback
from voice.modules.talkover import talkover

from .room import BLOCK, RATE, STEP, MicPath

DEVICE_S = 0.03
BETWEEN_S = 0.25
REPLY_S = 15.0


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
    answer handed over late."""

    def __init__(self, delay):
        self.delay, self.answer, self.due = delay, None, 0.0
        self.count = 0

    def start(self, look, stamp):
        self.count += 1
        self.answer = look()
        self.due = stamp + self.delay(self.answer)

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
         stop_at_cut=False, warm_s=3.0, reply_s=REPLY_S, bend=0.0):
    """Replays it. near is the room's own sound, media what else the speakers play. A reply is as many lines as fill
    reply_s, and each gets a watch of its own, as in the ears. Returns the events, each (seconds, what, why), the
    watch's lead at each cut, and the seconds he was talking."""
    clock = Clock()
    player, path = Player(clock, replies), MicPath(ir, floor_db=floor_db, seed=seed, bend=bend)
    looks = Looks(delay)
    events, leads, talked = [], [], 0.0
    device = np.zeros(int(DEVICE_S * RATE), dtype=np.float32)
    watch, since, watches, lately = None, 0.0, 0, {"others": 0.0} if wary else {}
    steps = int((seconds or len(near) / RATE) * RATE) // STEP
    for n in range(steps):
        at = n * STEP
        clock.now = at / RATE
        out = player.step()
        talking = player.talking
        talked += STEP / RATE if talking else 0.0
        if media is not None and at < len(media):
            piece = media[at:at + STEP]
            out = out + np.pad(piece, (0, STEP - len(piece)))
        device = np.concatenate([device, out])
        far, device = device[:STEP], device[STEP:]
        piece = near[at:at + STEP]
        block = path.step(far, np.pad(piece, (0, STEP - len(piece))))
        if block is None:
            continue
        stamp = (at + STEP) / RATE
        if not talking and watch is not None and watch.hushed_at is None and stamp - since >= reply_s:
            watch = None
        if talking and watch is None and stamp >= warm_s:
            looks.take(float("inf"))
            watch, since, watches = make(vad, voice, read, line=player.line, looks=looks, lately=lately), stamp, watches + 1
        if watch is None:
            continue
        due = watch.feed(stamp, block)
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
        if player.over and not talking:
            break
    path.close()
    return SimpleNamespace(events=events, leads=leads, talked=talked, looks=looks.count, seconds=clock.now, replies=watches)

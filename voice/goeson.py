"""He goes on after his line closed, and what he says joins that line.

A line closes on quiet, and now and then he was only thinking. The burst (voice/burst.py) joins a line
that comes soon after, but only one that woke the ears with the name: the mic was drained once the line
was sent, so "and the one in the hall too" was never heard. A Watch listens for ears.go_on_s after a line
is sent, while its answer is on its way. The answer is held back from the moment he talks. Once enough
of it is there to know the voice by, ears.py takes it as a line of its own that continues the one
before (`continues` on /v1/chat), and the hub answers both as one (hub/followup.py).

No name opens this, so the voice has to be his for certain: ownvoice.surely_his against the print of the
line he just said and his talk print. Talk too short to judge, or that could be somebody else's, is let
go and the answer is said. A wake with the name always goes first.

    ears.go_on_s    seconds after a line is sent in which he can go on without the name, 0 for off (default 5)
"""

import numpy as np

RATE = 16000
FRAME = 512
STEP_S = FRAME / RATE
SPEECH_PROB = 0.5
TALK_S = 0.2
BREAK_S = 0.6
PRE_ROLL_S = 1.0
JUDGE_S = 1.6
JUDGE_STEP_S = 0.64
SHORTEST_S = 1.2
QUIET_S = 1.0
UNDECIDED_S = 4.0
BACKLOG = 2


class Watch:
    """Fed every mic block by the loop, in order. holds() is True while an answer has to wait, clip() is the
    speech to judge once there is enough of it, and take() ends the watch and hands over what he said."""

    def __init__(self):
        self.vad = None
        self.close()

    def open(self, vad, after, wait_s, tl, mine):
        """after: the mic time his line was read to. tl: the line's Timeline. mine: the print of his voice in it."""
        self.close()
        self.vad, self.after, self.wait_s, self.tl, self.mine = vad, after, wait_s, tl, mine
        vad.reset()
        self.active = wait_s > 0

    def close(self):
        self.active = self.talking = False
        self.after = self.wait_s = 0.0
        self.tl = self.mine = None
        self._rest()
        self.pieces, self.at = [], None

    def _rest(self):
        self.speech, self.quiet_s, self.judged = [], 0.0, 0.0
        self.pending = np.zeros(0, dtype=np.float32)

    @property
    def speech_s(self):
        return len(self.speech) * STEP_S

    def feed(self, stamp, block, own=False):
        """One mic block. own: the ears' own sound was playing, so it is kept but never counts as talk."""
        if not self.active or stamp <= self.after:
            return
        if not self.talking and stamp - self.after > self.wait_s:
            self.close()
            return
        self.pieces.append(block)
        self.at = stamp
        if not self.talking:
            keep = max(int(PRE_ROLL_S * RATE / max(len(block), 1)), 1)
            self.pieces = self.pieces[-keep:]
        self.pending = np.concatenate([self.pending, block])
        while len(self.pending) >= FRAME:
            chunk, self.pending = self.pending[:FRAME], self.pending[FRAME:]
            if self.vad.prob(chunk) >= SPEECH_PROB and not own:
                self.speech.append(chunk)
                self.quiet_s = 0.0
            else:
                self.quiet_s += STEP_S
        if self.speech_s >= TALK_S:
            self.talking = True
        elif self.speech and self.quiet_s >= BREAK_S:
            self.speech = []

    def holds(self, backlog=0):
        """Whether what is ready to be said has to wait: he is talking, or blocks from after his line are still to
        be read."""
        return self.active and (self.talking or backlog > BACKLOG)

    def glance(self, blocks):
        """Whether the (stamp, block, own) still in the queue hold him talking on, or done with it. Nothing is taken."""
        if not self.active:
            return False
        self.vad.reset()
        speech = quiet = 0
        pending = np.zeros(0, dtype=np.float32)
        for stamp, block, own in blocks:
            if stamp <= self.after:
                continue
            pending = np.concatenate([pending, block])
            while len(pending) >= FRAME and speech * STEP_S < TALK_S:
                chunk, pending = pending[:FRAME], pending[FRAME:]
                if self.vad.prob(chunk) >= SPEECH_PROB and not own:
                    speech, quiet = speech + 1, 0
                else:
                    quiet += 1
                    speech = 0 if quiet * STEP_S >= BREAK_S else speech
        self.vad.reset()
        return speech * STEP_S >= TALK_S

    def over(self):
        """Whether he has stopped again."""
        return self.quiet_s >= QUIET_S

    def clip(self):
        """The speech so far when it is time to judge whose it is, else None."""
        if not self.talking:
            return None
        due = max(JUDGE_S, self.judged + JUDGE_STEP_S)
        if self.speech_s < due and not self.over():
            return None
        self.judged = self.speech_s
        return np.concatenate(self.speech)

    def settle(self, his):
        """What the judge made of clip(): True takes it, False and a doubt that has lasted let it go. Whether he
        is to be taken."""
        if his:
            return True
        if his is False or self.over() or self.speech_s >= UNDECIDED_S:
            self.close()
        return False

    def take(self):
        """What he said so far, for turn(): the audio, the mic time it runs to, and the line it goes on from."""
        went = {"audio": np.concatenate(self.pieces), "until": self.at, "tl": self.tl, "mine": self.mine}
        self.close()
        return went

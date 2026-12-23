"""The short step he starts himself under Your voice: he says "stop" a few times, then "no", and how he says them is
learned at once (takes.py). It runs as a setup of the ears (voice/ears_train.py) and is drawn as one, but nothing it hears
is written down: only the voiceprint of each word is kept.
"""

import logging
import time

import numpy as np

from ... import chime, ears_api, speakers
from ...ears_train import PAUSED_LINE, Session
from . import takes, voice

log = logging.getLogger("diablo.talkover")

TIMES = 8
QUIET_S = 1.2
ASKS = (("stop", "Say “stop” eight times. Leave a short pause between each."), ("no", "Now say “no” eight times, the same way."))
NONE_HEARD = "I did not hear either word. Nothing has changed."
LEARNED = "Done. I know how you say them now."
UNSAVED = "I could not save what I learned."


class Teach(Session):
    STOPPED = "Stopped early."
    NO_MIC = "No sound from the microphone."

    def __init__(self, cfg, mic, settings, vad=None, **kw):
        super().__init__(cfg, mic, settings, **kw)
        self.vad = vad
        self._set(word=ears_api.STOPS)

    def _steps(self):
        try:
            with speakers.Hush() as hush:
                self._set(paused=list(hush.paused), stage="intro")
                if hush.paused:
                    self.say(PAUSED_LINE)
                new = sum([self._learn(word, ask) for word, ask in ASKS])
                self.say(LEARNED if new else NONE_HEARD)
        finally:
            if not takes.following():
                voice.rest()

    def _learn(self, word, ask):
        self._set(stage="intro", names=0, heard_s=0.0, takes=[])
        self.say(ask)
        began = time.time()
        blocks, _, lost = self.hear(TIMES, QUIET_S)
        if lost is not None:
            raise lost
        self._check()
        self.vad = self.vad or takes.own_vad()
        found = list(takes.said_again(np.concatenate(blocks), self.vad)) if blocks else []
        prints = [each for each, _ in found if each is not None]
        self._set(names=len(prints), takes=[{"ok": each is not None, "why": "", "seconds": round(seconds, 2)} for each, seconds in found])
        try:
            new = takes.add(word, prints, began)
        except OSError as error:
            log.warning("how he says %s could not be saved: %s", word, error)
            raise RuntimeError(UNSAVED) from error
        if prints:
            chime.play("done")
        return new

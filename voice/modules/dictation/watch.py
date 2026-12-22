"""Whether gvoice is taking a dictation. Loaded only while the module is on (voice/modules/dictation.py)."""

import logging
import threading
import time

from ... import stt

log = logging.getLogger("diablo.ears")


class DictationWatch:
    """Knows whether he is dictating, or was in the last couple of seconds.

    The dictation daemon (gvoice) shares the mic. Its name in a dictated sentence must
    never wake him, including the name said just as dictation stops, so a wake counts
    only when dictation has been idle for QUIET_S.
    """

    QUIET_S = 2.0

    def __init__(self, cfg, poll=0.25):
        self.cfg, self.poll = cfg, poll
        self.last_busy = 0.0
        self.stopped = threading.Event()
        threading.Thread(target=self._watch, name="dictation-watch", daemon=True).start()

    def _watch(self):
        while not self.stopped.is_set():
            try:
                status = stt.dictation_status(self.cfg)
                if status.get("listening") or status.get("phase") not in (None, "idle"):
                    self.last_busy = time.monotonic()
            except FileNotFoundError:
                log.info("no dictation daemon set up; not watching for it")
                return
            except Exception:
                pass
            self.stopped.wait(self.poll)

    def busy(self):
        return time.monotonic() - self.last_busy < self.QUIET_S

    def stop(self):
        self.stopped.set()

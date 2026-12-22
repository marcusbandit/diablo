"""The session the replay talks to: voice/modules/live/live.py as it is, but deaf to the mouse and keys on this desk, which are not
the rig's. With "judges" it also writes what Jev and Opus were asked and said to stderr; all of it is invented here."""

import sys
import time

from voice.modules.live import handwatch, live, liveplan


def told(cls, name, show):
    real = getattr(cls, name)

    def heard(self, *said):
        *asked, back = said
        at = time.monotonic()

        def answer(got):
            print(f"  {time.monotonic():.2f} {cls.__name__}.{name} {time.monotonic() - at:.2f}s {show(*asked)} -> {got}", file=sys.stderr, flush=True)
            back(got)
        real(self, *asked, answer)
    setattr(cls, name, heard)


def written(planner):
    real = planner.ask

    def ask(self, text, each, done):
        at = time.monotonic()
        said = lambda what: print(f"  {time.monotonic():.2f} steps {time.monotonic() - at:.2f}s {what}", file=sys.stderr, flush=True)
        said(text.splitlines()[-1])
        real(self, text, lambda line: (said(line), each(line)), lambda ok: (said("written" if ok else "failed"), done(ok)))
    planner.ask = ask


if __name__ == "__main__":
    handwatch.start = lambda *a, **k: None
    if "judges" in sys.argv:
        told(live.Guess, "pick", lambda asked, near, recent: (asked.words, [e.text for e in near]))
        told(live.Guess, "safe", lambda target, app: target.text)
        told(live.Mind, "ask", lambda asked, done, acted, recent: (done, asked.words, acted, [e.text for e in asked.view.rows][:6]))
        written(liveplan.Planner)
    sys.exit(live.main(["run"]))

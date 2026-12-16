"""A pointer that moves as the real one does: ydotool sends relative motion, the compositor speeds it up, and the
"absolute" motion starts from the top left corner of the outermost monitor."""

from voice import desktop


class FakePointer:
    def __init__(self, at=(100, 100), monitor=(0, 0, 5120, 1440), gain=1.0, dead=False):
        self.at, self.monitor, self.gain, self.dead, self.calls = tuple(at), monitor, gain, dead, []
        self.clicks = []

    def run(self, args, timeout=15):
        self.calls.append(list(args))
        if args[0] == "click":
            self.clicks.append(self.at)
        if args[0] != "mousemove" or "--wheel" in args or self.dead:
            return "ok"
        x, y = (int(args[args.index(flag) + 1]) for flag in ("-x", "-y"))
        left, top, wide, high = self.monitor
        if "--absolute" in args:
            self.at = (left, top)
        speed = lambda n: self.gain(abs(n)) if callable(self.gain) else self.gain
        self.at = (int(min(left + wide - 1, max(left, self.at[0] + x * speed(x)))), int(min(top + high - 1, max(top, self.at[1] + y * speed(y)))))
        return "ok"

    def read(self):
        return self.at

    def on(self, monkeypatch):
        monkeypatch.setattr(desktop, "_run", self.run)
        monkeypatch.setattr(desktop, "_cursorpos", self.read)
        monkeypatch.setattr(desktop, "SETTLE_S", 0.004)
        return self

"""The terminal side of the wizard. Every question has an id, so a run can be scripted: an answers
file maps ids to answers, --yes takes every default, and stdin that is not a terminal is read line
by line. A secret is never written back, only whether one is kept."""

import getpass
import os
import sys
import textwrap

YES = {"y", "yes", "j", "ja", "1", "true", "on"}
NO = {"n", "no", "nej", "0", "false", "off"}
HIDDEN = "(hidden)"


class Console:
    def __init__(self, out=None, inp=None, answers=None, assume_yes=False, color=None, width=78):
        self.out = out or sys.stdout
        self.inp = inp or sys.stdin
        self.answers = dict(answers or {})
        self.assume_yes = assume_yes
        if color is None:
            color = hasattr(self.out, "isatty") and self.out.isatty() and not os.environ.get("NO_COLOR")
        self.color = color
        self.width = width

    def _tty(self):
        return self.inp is sys.stdin and hasattr(sys.stdin, "isatty") and sys.stdin.isatty()

    def paint(self, code, text):
        return f"\033[{code}m{text}\033[0m" if self.color else text

    def line(self, text=""):
        print(text, file=self.out, flush=True)

    def title(self, text):
        self.line()
        self.line(self.paint("1", text))

    def para(self, text):
        for block in str(text).split("\n"):
            self.line(textwrap.fill(block, self.width) if block.strip() else "")

    def ok(self, text):
        self.line(self.paint("32", "  ok  ") + text)

    def warn(self, text):
        self.line(self.paint("33", "  --  ") + text)

    def fail(self, text):
        self.line(self.paint("31", "  no  ") + text)

    def note(self, text):
        self.line(self.paint("2", "      " + text))

    def _read(self, prompt, secret):
        if secret and self._tty():
            return getpass.getpass(prompt, stream=self.out)
        self.out.write(prompt)
        self.out.flush()
        line = self.inp.readline()
        if not line:
            raise EOFError
        if not self._tty():
            self.out.write("\n")
        return line.rstrip("\n")

    def _answer(self, qid, prompt, secret, default_shown):
        if qid in self.answers:
            value = self.answers[qid]
            shown = HIDDEN if secret and value else value
            if isinstance(shown, bool):
                shown = "yes" if shown else "no"
            self.line(prompt + str(shown))
            return value
        if self.assume_yes:
            self.line(prompt + default_shown)
            return None
        try:
            return self._read(prompt, secret)
        except EOFError:
            self.line()
            return None

    def ask(self, qid, label, default="", example="", secret=False):
        default = "" if default is None else str(default)
        if default:
            hint = f" [{HIDDEN}]" if secret else f" [{default}]"
        elif example:
            hint = f" ({example})"
        else:
            hint = ""
        value = self._answer(qid, f"{label}{hint}: ", secret, "" if secret else default)
        value = "" if value is None else str(value).strip()
        return value or default

    def confirm(self, qid, label, default=True):
        hint = " [Y/n]: " if default else " [y/N]: "
        while True:
            value = self._answer(qid, label + hint, False, "yes" if default else "no")
            if value is None or value == "":
                return default
            if isinstance(value, bool):
                return value
            word = str(value).strip().lower()
            if word in YES:
                return True
            if word in NO:
                return False
            if qid in self.answers:
                return default

    def choose(self, qid, label, options, default=None, many=False):
        values = [value for value, _ in options]
        self.line(label)
        for number, (value, text) in enumerate(options, 1):
            self.line(f"  {number}  {text}")
        if many:
            shown = ",".join(default or [])
        else:
            shown = default or ""
        while True:
            raw = self._answer(qid, f"> [{shown}]: " if shown else "> ", False, shown)
            if raw is None or raw == "":
                return list(default or []) if many else default
            if isinstance(raw, (list, tuple)):
                words = [str(word) for word in raw]
            else:
                words = [word for word in str(raw).replace(",", " ").split() if word]
            picked = []
            for word in words:
                if word.isdigit() and 1 <= int(word) <= len(values):
                    word = values[int(word) - 1]
                if word in values and word not in picked:
                    picked.append(word)
            if picked and (many or len(picked) == 1):
                return picked if many else picked[0]
            if qid in self.answers:
                return list(default or []) if many else default

    def pause(self, qid, label):
        self._answer(qid, label + " ", False, "")

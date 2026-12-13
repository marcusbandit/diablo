"""Runs the commands in the cards, for shell.qml and CommandRun.qml, and reads his terminal's look.

    terminal.py palette                            foot's colours and font as one JSON line, includes followed
    terminal.py run CODE LANGUAGE FOLDER COLUMNS   runs CODE in the card: its output as JSON lines
    terminal.py open CODE LANGUAGE FOLDER          runs CODE in a new foot window, left open afterwards

CODE is a single argument all the way to the shell that runs it, so nothing on the way reads or
expands it. The block's own shell runs it, with the environment his login shell sets up. Nothing
starts unless the screen is known to be unlocked.

`run` prints {"first", "from", "rows"}: rows `from` and on are now these, as rich text, and the ones
before `first` are gone. It ends with {"end": "done", "failed", "stopped" or "terminal"}; "terminal"
means the command wants a real one. Its output is a terminal, so it keeps its colours, but it has no
keyboard and no controlling terminal, so a password prompt fails at once instead of waiting. A program
that takes the whole screen, or the keyboard, is stopped. SIGTERM stops the command and all it started,
and so does anything that ends this process: a reload of the orb kills it with no warning, and the
guard then reads the end of its pipe.
"""

import codecs
import fcntl
import html
import json
import os
import pty
import re
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

LOCKED, NO_FOLDER, NO_TERMINAL = 2, 3, 4
COLOR = re.compile(r"[0-9a-fA-F]{6}")
SHELLS = ("sh", "bash", "zsh")
INNER = 'exec "$0" -c "$1"'
WINDOW = 'trap : INT; "$SHELL" -i +m -c \'' + INNER + '\' "$1" "$2"; exec "$SHELL" -i'
GUARD = 'read -r _; exec systemctl --user stop "$1"'
KEEP_ROWS = 2000
MARK = "diablo-environment"
FLUSH_S = 0.06
STOP_S = 3


def foot_config():
    home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return home / "foot" / "foot.ini"


def read_ini(path, found=None, depth=0):
    """Every `key = value` as {section: {key: value}}, included files where they are included."""
    found = {} if found is None else found
    try:
        text = path.read_text()
    except (OSError, UnicodeDecodeError):
        return found
    section = "main"
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
        elif "=" in line and not line.startswith("#"):
            key, value = (part.strip() for part in line.split("=", 1))
            if key == "include" and depth < 8:
                read_ini(path.parent / Path(value).expanduser(), found, depth + 1)
            else:
                found.setdefault(section, {})[key] = value
    return found


def palette(path=None):
    """{background, foreground, color0 to color15, font}, only what the config sets."""
    config = read_ini(path or foot_config())
    theme = "light" if config.get("main", {}).get("initial-color-theme") == "light" else "dark"
    colors = {**(config.get("colors", {}) if theme == "dark" else {}), **config.get(f"colors-{theme}", {})}
    names = {"background": "background", "foreground": "foreground"}
    names.update({f"regular{n}": f"color{n}" for n in range(8)})
    names.update({f"bright{n}": f"color{n + 8}" for n in range(8)})
    out = {name: "#" + colors[key][:6] for key, name in names.items() if COLOR.match(colors.get(key, ""))}
    font = config.get("main", {}).get("font", "").split(",")[0].split(":")[0].strip()
    if font:
        out["font"] = font
    return out


class Screen:
    """What the output looks like once its colours, returns and cursor moves are played: rows of
    [character, style], the newest KEEP_ROWS of them."""

    TOKEN = re.compile(r"\x1b\[([0-9;:?<=>]*)[ -/]*([@-~])|\x1b[\]PX^_].*?(?:\x07|\x1b\\)|\x1b[()*+][0-9A-Za-z]|\x1b[^\[\]PX^_()*+]|([\x00-\x1a\x1c-\x1f\x7f])|([^\x00-\x1f\x7f]+)", re.S)
    ALTERNATE = {"47", "1047", "1049"}

    def __init__(self, colors=None, columns=80):
        self.colors, self.columns = colors or {}, columns
        self.rows, self.first, self.row, self.column = [[]], 0, 0, 0
        self.style, self.left, self.dirty, self.full_screen = {}, "", 0, False

    def feed(self, text):
        text, self.left = self.left + text, ""
        at = 0
        while at < len(text):
            found = self.TOKEN.match(text, at)
            if not found:
                if text[at] == "\x1b" and len(text) - at < 4096:
                    self.left = text[at:]
                    return
                at += 1
                continue
            at = found.end()
            if found[4]:
                self.write(found[4])
            elif found[3]:
                self.control(found[3])
            elif found[2]:
                self.sequence(found[1], found[2])

    def write(self, text):
        for ch in text:
            if self.column >= self.columns:
                self.control("\n")
                self.column = 0
            row = self.rows[self.row]
            row.extend([" ", {}] for _ in range(self.column - len(row)))
            row[self.column:self.column + 1] = [[ch, self.style]]
            self.column += 1
        self.touch()

    def touch(self):
        self.dirty = min(self.dirty, self.first + self.row)

    def control(self, ch):
        if ch == "\n":
            self.row += 1
            if self.row == len(self.rows):
                self.rows.append([])
                if len(self.rows) > KEEP_ROWS:
                    del self.rows[0]
                    self.first += 1
                    self.row -= 1
            self.touch()
        elif ch == "\r":
            self.column = 0
        elif ch == "\b":
            self.column = max(0, self.column - 1)
        elif ch == "\t":
            self.column = min(self.columns, self.column // 8 * 8 + 8)

    def sequence(self, given, kind):
        if given.startswith("?"):
            self.full_screen = self.full_screen or (kind == "h" and bool(self.ALTERNATE & set(given[1:].split(";"))))
            return
        numbers = [int(part) if part.isdigit() else 0 for part in re.split("[;:]", given)]
        count = max(1, min(numbers[0], self.columns))
        if kind == "m":
            self.paint(numbers)
        elif kind in "AF":
            self.row = max(0, self.row - count)
        elif kind in "BE":
            self.row = min(len(self.rows) - 1, self.row + count)
        elif kind == "C":
            self.column = min(self.columns, self.column + count)
        elif kind == "D":
            self.column = max(0, self.column - count)
        elif kind == "G":
            self.column = count - 1
        elif kind == "K":
            row = self.rows[self.row]
            if numbers[0] == 0:
                del row[self.column:]
            elif numbers[0] == 1:
                row[:self.column + 1] = [[" ", {}] for _ in row[:self.column + 1]]
            else:
                row.clear()
            self.touch()
        elif kind == "J":
            if numbers[0] == 0:
                del self.rows[self.row][self.column:]
            else:
                self.row = self.column = 0
                self.rows[0].clear()
            del self.rows[self.row + 1:]
            self.touch()
        if kind in "EF":
            self.column = 0

    def paint(self, numbers):
        style, left = dict(self.style), list(numbers)
        while left:
            n = left.pop(0)
            if n == 0:
                style = {}
            elif n in (1, 2, 3, 4, 7):
                style[n] = True
            elif n in (22, 23, 24, 27):
                for off in {22: (1, 2)}.get(n, (n - 20,)):
                    style.pop(off, None)
            elif 30 <= n <= 37 or 90 <= n <= 97:
                style["fg"] = self.colors.get(f"color{n - 30 if n < 90 else n - 82}")
            elif 40 <= n <= 47 or 100 <= n <= 107:
                style["bg"] = self.colors.get(f"color{n - 40 if n < 100 else n - 92}")
            elif n in (39, 49):
                style.pop("fg" if n == 39 else "bg", None)
            elif n in (38, 48) and left:
                mode = left.pop(0)
                take = 1 if mode == 5 else 3 if mode == 2 else 0
                value, left = [min(255, x) for x in left[:take]], left[take:]
                if take and len(value) == take:
                    style["fg" if n == 38 else "bg"] = self.indexed(value[0]) if take == 1 else "#%02x%02x%02x" % tuple(value)
        self.style = style

    def indexed(self, n):
        if n < 16:
            return self.colors.get(f"color{n}")
        if n >= 232:
            return "#%02x%02x%02x" % ((8 + (n - 232) * 10,) * 3)
        return "#%02x%02x%02x" % tuple(0 if x == 0 else 55 + x * 40 for x in ((n - 16) // 36, (n - 16) // 6 % 6, (n - 16) % 6))

    def css(self, style):
        fg, bg = style.get("fg"), style.get("bg")
        if style.get(7):
            fg, bg = bg or self.colors.get("background"), fg or self.colors.get("foreground")
        parts = [f"color:{fg}" if fg else "", f"background-color:{bg}" if bg else "", "font-weight:600" if style.get(1) else "",
                 "font-style:italic" if style.get(3) else "", "text-decoration:underline" if style.get(4) else ""]
        return ";".join(part for part in parts if part)

    def rich(self, row):
        out, run, css = [], "", ""
        for ch, style in [*row, ["", None]]:
            now = css if style is None else self.css(style) if style else ""
            if run and (now != css or style is None):
                text = html.escape(run)
                out.append(f'<span style="{css}">{text}</span>' if css else text)
                run = ""
            run, css = run + ch, now
        return "".join(out)

    def changes(self):
        """The rows touched since the last call, or None."""
        start = max(self.dirty, self.first)
        if start >= self.first + len(self.rows):
            return None
        self.dirty = self.first + len(self.rows)
        return {"first": self.first, "from": start, "rows": [self.rich(row) for row in self.rows[start - self.first:]]}


def unlocked():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from hub import lockguard

    return lockguard.probe(target=socket.gethostname()) == "unlocked"


def refused(folder):
    if not unlocked():
        return LOCKED
    return 0 if folder.is_absolute() and folder.is_dir() else NO_FOLDER


def shell_of(language):
    return language if language in SHELLS and shutil.which(language) else "bash"


def scope(*more):
    """Its own systemd scope: outside the orb's memory cap, and a restart of the orb leaves it be."""
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--expand-environment=no", *more, "--"]


def environment():
    return {"SHELL": "/bin/sh", **os.environ, "NO_TMUX": "1"}


def his_environment():
    """What his own shell sets up, his PATH above all. Into a file, so nothing his shell leaves
    running can hold this up."""
    env = environment()
    with tempfile.TemporaryFile() as out:
        try:
            subprocess.run([env["SHELL"], "-i", "+m", "-c", f"printf '\\0{MARK}\\0'; exec env -0"], env=env, timeout=10, start_new_session=True,
                           stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return env
        out.seek(0)
        found = os.fsdecode(out.read()).partition(f"\0{MARK}\0")[2]
    return dict(part.split("=", 1) for part in found.split("\0") if "=" in part) or env


def window(code, language, folder):
    return [*scope(), "foot", f"--working-directory={folder}", "--", "sh", "-c", WINDOW, "sh", shell_of(language), code]


def open_window(code, language, folder, start=subprocess.Popen):
    folder = Path(folder or "~").expanduser()
    why = refused(folder)
    if why:
        return why
    if not shutil.which("foot"):
        return NO_TERMINAL
    started = start(window(code, language, folder), env=environment(), start_new_session=True,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        return NO_TERMINAL if started.wait(0.5) else 0
    except subprocess.TimeoutExpired:
        return 0


def say(event):
    print(json.dumps(event), flush=True)


def wants_keyboard(master):
    return not termios.tcgetattr(master)[3] & termios.ICANON


def run(code, language, folder, columns, wrap=scope, emit=say):
    folder = Path(folder or "~").expanduser()
    why = refused(folder)
    if why:
        emit({"end": "failed", "why": why})
        return why
    unit = f"diablo-command-{os.getpid()}.scope"
    stopped = []
    signal.signal(signal.SIGTERM, lambda *_: stopped.append("stopped"))
    master, output = pty.openpty()
    fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 24, columns, 0, 0))
    env = {**his_environment(), "TERM": "xterm-256color", "COLORTERM": "truecolor", "PAGER": "cat", "GIT_PAGER": "cat", "SYSTEMD_PAGER": "cat"}
    job = subprocess.Popen([*wrap(f"--unit={unit}", f"--property=TimeoutStopSec={STOP_S}"), shell_of(language), "-c", code],
                           cwd=folder, env=env, start_new_session=True, stdin=subprocess.DEVNULL, stdout=output, stderr=output)
    os.close(output)
    guard = subprocess.Popen(["sh", "-c", GUARD, "sh", unit], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        status = follow(master, job, unit, Screen(palette(), columns), stopped, emit)
    except BaseException:
        end(unit, job)
        raise
    finally:
        os.close(master)
        guard.stdin.close()
        guard.wait()
    emit({"end": stopped[0] if stopped else "failed" if status else "done"})
    return status


def follow(master, job, unit, screen, stopped, emit):
    """Until the command and all that still writes here are gone. Its exit status."""
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    writing, killed, sent = True, False, 0.0
    while writing or job.poll() is None:
        if not writing:
            time.sleep(FLUSH_S)
        elif select.select([master], [], [], FLUSH_S)[0]:
            try:
                screen.feed(decoder.decode(os.read(master, 65536)))
            except OSError:
                writing = False
        if writing and not stopped and (screen.full_screen or wants_keyboard(master)):
            stopped.append("terminal")
        if stopped and not killed:
            killed = True
            end(unit, job)
        if time.monotonic() - sent >= FLUSH_S or not writing:
            sent = time.monotonic()
            changed = screen.changes()
            if changed:
                emit(changed)
    if not screen.rows[-1]:
        emit({"first": screen.first, "from": screen.first + len(screen.rows) - 1, "rows": []})
    return job.wait()


def end(unit, job):
    """Everything the command started, not only its shell."""
    subprocess.run(["systemctl", "--user", "stop", unit], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if job.poll() is None:
        try:
            os.killpg(job.pid, signal.SIGKILL)
            job.wait(STOP_S)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            pass


def main(argv):
    if argv == ["palette"]:
        say(palette())
        return 0
    if argv[:1] == ["open"] and len(argv) == 4:
        return open_window(*argv[1:])
    if argv[:1] == ["run"] and len(argv) == 5:
        run(*argv[1:4], max(20, min(400, int(argv[4]))))
        return 0
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

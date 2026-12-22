"""What a shell line really runs: every simple command in it, also the ones inside ssh, sh -c, $(...),
xargs, a heredoc fed to a shell or a wrapper such as timeout, each with the machine it runs on.

The rules in hub/rules.py ask this instead of searching the text, so `grep sudo notes.txt` is a grep
and `ssh box "sh -c 'sudo reboot'"` is a reboot as root on box. It reads, it never runs anything. A
line it cannot make sense of raises Unreadable, and the caller decides what that means.

With sure set, as hub/reading.py asks, everything it could only guess at raises too: a command that comes out of a
variable, a variable with two values, a shell fed by a pipe, a machine outside his own network. A sign that was quoted, so
that no shell acts on it, then stands in the words as its stand-in (see bare), and one that still acts stands as itself.
"""

import ipaddress
import os
import re
import shlex
from typing import NamedTuple

ROOT_TOOLS = {"sudo", "sudo-rs", "sudoedit", "doas", "pkexec", "su", "run0", "sudo_claude"}
ROOT_VALUED = {
    "sudo": "ughpCcrtTURDa", "sudo-rs": "ughpCcrtTURDa", "sudoedit": "ughpCcrtTURDa", "doas": "uC", "run0": "ugDM",
}
ROOT_LONG = {"--user", "--group", "--host", "--prompt", "--close-from", "--chdir", "--chroot", "--role", "--type",
             "--other-user", "--command-timeout", "--unit", "--property", "--setenv", "--background", "--machine", "--nice"}
ROOT_ASKS_NOTHING = {"-V", "--version", "-k", "-K", "--reset-timestamp", "--remove-timestamp", "-h", "--help"}
ROOT_SAYS_NOTHING = {"-n", "--non-interactive", "-S", "--stdin", "-H", "--set-home", "--"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "ash", "fish", "busybox"}
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "time", "coproc"}
ENDS = {"}", "fi", "done", "esac"}
SKIPPED = {"for", "case", "select", "function", "in"}
SSH_VALUED = "BbcDEeFIiJLlmOopQRSWw"
WRAPPERS = {
    "env": ("uSC", {"--unset", "--chdir", "--split-string"}), "nohup": ("", set()), "command": ("", set()), "builtin": ("", set()),
    "exec": ("a", set()), "nice": ("n", {"--adjustment"}), "ionice": ("cnp", {"--class", "--classdata"}),
    "setsid": ("", set()), "stdbuf": ("ioe", {"--input", "--output", "--error"}),
    "timeout": ("ks", {"--kill-after", "--signal"}), "gtimeout": ("ks", {"--kill-after", "--signal"}),
    "time": ("fo", set()), "xargs": ("aEIidLnPs", {"--arg-file", "--delimiter", "--max-args", "--max-procs", "--max-lines", "--replace"}),
    "watch": ("n", {"--interval"}), "flock": ("wE", {"--timeout", "--conflict-exit-code"}), "chronic": ("", set()),
    "unbuffer": ("", set()), "caffeinate": ("tw", set()), "systemd-inhibit": ("", set()), "uwsm-app": ("", set()),
}
TAKES_FIRST = {"timeout": 1, "gtimeout": 1, "flock": 1}
TERMINALS = {"kitty", "foot", "alacritty", "xterm", "konsole", "gnome-terminal", "ghostty", "wezterm"}
CODE = re.compile(r"^(?:python[\d.]*|perl|ruby|node|bun|deno|php)$")
ROOT_IN_CODE = re.compile(
    r"(['\"])(?:sudo|doas|pkexec|run0|su)\1\s*,"
    r"|(?:system|popen|run|call|check_output|check_call|getoutput|getstatusoutput|exec\w*|spawn\w*)\s*\(\s*[rbfu]*"
    r"(['\"`])(?:(?!\2).)*?(?<=[\s;&|(/'\"`])(?:sudo|doas|pkexec|run0|su)\s", re.I | re.S)
ASSIGNED = re.compile(r"^([A-Za-z_]\w*)\+?=(.*)$", re.S)
VARIABLE = re.compile(r"\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))")
DEPTH = 8
ACTS = "$`{*?["
QUOTED = {ord(sign): 0xE100 + at for at, sign in enumerate(ACTS)}
UNQUOTED = {there: sign for sign, there in QUOTED.items()}
OWN_HOME = r"\$(?:HOME|\{HOME\})(?=/|\s|$)"
FREE_NAME = re.compile(r"^(?!(?:path|fpath|cdpath|manpath|mailpath|module_path|fignore|prompt|status|argv|\w+_proxy)$)(?:[a-z_][a-z0-9_]*|[A-Z])$")
PLAIN_VALUE = re.compile(r"^\$\{(?:#?\w+|\w+(?:##?|%%?|:-)[\w./*-]*|\w+:\d+(?::\d+)?)\}$")
SURE_WRAPPERS = {"timeout", "nice", "ionice", "stdbuf", "xargs", "command"}
SURE_XARGS = re.compile(r"^(?:-[0rtx]*(?:[nLPdIsEa].*)?|--null|--no-run-if-empty)$")
SURE_SSH = re.compile(r"^-(?:[46CTnqtvx]+|p\s*\d+|o\s*(?:ConnectTimeout|ConnectionAttempts|BatchMode|LogLevel|ServerAlive\w+|StrictHostKeyChecking|RequestTTY)[= ][\w-]+)$", re.I)
HEREDOC = re.compile(r"(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([A-Za-z_][\w.-]*))")


class Unreadable(ValueError):
    pass


def bare(text):
    """A text with every quoted sign back in place."""
    return str(text).translate(UNQUOTED)


def acts(word):
    """Whether a shell would still make something else of this word."""
    word = re.sub("^" + OWN_HOME, "", word)
    return "$" in word or "`" in word or word[:1] in ("*", "?", "[") and len(word) > 1 or bool(re.search(r"\{[^}]*(?:,|\.\.)", word))


def his(host):
    """Whether a machine can only be one of his own network: a name with no domain, or a private address."""
    if re.fullmatch(r"\d+(?:\.\d+){3}", host):
        try:
            return ipaddress.ip_address(host).is_private or ipaddress.ip_address(host) in ipaddress.ip_network("100.64.0.0/10")
        except ValueError:
            return False
    return re.fullmatch(r"(?!0x)[A-Za-z][A-Za-z0-9_-]{0,62}", host) is not None


class Command(NamedTuple):
    """One simple command. root names the tool that makes it run as root, and words is then what root runs.
    stdin is the text it is given, when that is in the line; fed is the command whose output it reads, into
    the files its own output goes to, each with whether it is added at the end, runs the text of every $(...)
    whose output it is given, under what a root tool was told, such as another user, and handed whether xargs adds
    words nobody can see."""

    words: tuple
    host: str = ""
    root: str = ""
    cwd: str = ""
    stdin: str = ""
    reads: tuple = ()
    env: tuple = ()
    fed: str = ""
    into: tuple = ()
    runs: tuple = ()
    under: tuple = ()
    handed: bool = False

    @property
    def name(self):
        return os.path.basename(self.words[0]) if self.words else ""


class _Scanner:
    def __init__(self, text, sure=False):
        self.text, self.at, self.sure, self.inputs = text, 0, sure, 0
        self.found, self.inside = [], []
        self.words, self.word = [], None
        self.redirect, self.reads, self.stdin = "", [], ""
        self.waiting, self.into, self.runs = [], [], []

    def add(self, part):
        self.word = (self.word or "") + part

    def still(self, text):
        """Text no shell acts on."""
        return text.translate(QUOTED) if self.sure else text

    def end_word(self):
        if self.word is None:
            return
        word, self.word = self.word, None
        kind, self.redirect = self.redirect, ""
        if kind == "<":
            self.reads.append(word)
        elif kind == "<<<":
            self.stdin = word
        elif kind in (">", ">>"):
            self.into.append((word, kind == ">>"))
        elif not kind:
            self.words.append(word)

    def end_command(self, piped=False):
        self.end_word()
        if self.sure and self.inputs > 1:
            raise Unreadable("it has two inputs")
        self.inputs = 0
        if self.words or self.stdin or self.waiting or self.into:
            entry = {"words": self.words, "stdin": self.stdin, "reads": self.reads, "piped": piped, "into": self.into, "runs": self.runs}
            for item in self.waiting:
                item.setdefault("entry", entry)
            self.found.append(entry)
        self.words, self.reads, self.stdin, self.redirect, self.into, self.runs = [], [], "", "", [], []

    def ran(self, inner):
        self.inside.append(inner)
        self.runs.append(inner)

    def until(self, close):
        end = self.text.find(close, self.at)
        if end < 0:
            raise Unreadable(f"a {close} is missing")
        part, self.at = self.text[self.at:end], end + len(close)
        return part

    def substitution(self):
        """The text inside a ( that was just passed, up to its own )."""
        start, depth, ends = self.at, 1, []
        while self.at < len(self.text):
            char = self.text[self.at]
            self.at += 1
            if char == "\\":
                self.at += 1
            elif char == "<" and self.text.startswith("<<", self.at):
                self.at += 2
            elif char == "<" and self.text.startswith("<", self.at) and (found := HEREDOC.match(self.text, self.at + 1)):
                ends.append(found[2] or found[3] or found[4])
                self.at = found.end()
            elif char == "\n" and ends:
                while ends and self.at < len(self.text):
                    end = self.text.find("\n", self.at)
                    end = len(self.text) if end < 0 else end
                    line = self.text[self.at:end]
                    if line.strip() == ends[0]:
                        ends.pop(0)
                    elif line.lstrip().startswith(ends[0] + ")"):
                        self.at = end - len(line) + line.index(")")
                        ends.pop(0)
                        break
                    self.at = min(end + 1, len(self.text))
            elif char == "'":
                self.until("'")
            elif char == '"':
                self.quoted(collect=False)
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if not depth:
                    return self.text[start:self.at - 1]
        raise Unreadable("a ) is missing")

    def backtick(self):
        start = self.at
        while self.at < len(self.text):
            char = self.text[self.at]
            self.at += 2 if char == "\\" else 1
            if char == "`":
                return self.text[start:self.at - 1].replace("\\`", "`")
        raise Unreadable("a ` is missing")

    def dollar(self, collect=True):
        """What follows a $ that was just passed, as it stands in the word."""
        if self.text.startswith("((", self.at):
            if self.sure:
                raise Unreadable("it works out a number")
            self.at += 1
            return "$(" + self.substitution() + ")"
        if self.text.startswith("(", self.at):
            self.at += 1
            inner = self.substitution()
            if collect:
                self.ran(inner)
            return f"$({inner})"
        if self.text.startswith("{", self.at):
            self.at += 1
            value = "${" + self.until("}") + "}"
            if self.sure and not PLAIN_VALUE.match(value):
                raise Unreadable("a variable is worked on")
            return value
        return "$" if re.match(r"[\w@*#?!$\"-]", self.text[self.at:self.at + 1]) else self.still("$")

    def quoted(self, collect=True):
        out = ""
        while self.at < len(self.text):
            char = self.text[self.at]
            self.at += 1
            if char == '"':
                return out
            if char == "\\" and self.at < len(self.text):
                follows = self.text[self.at]
                self.at += 1
                out += "" if follows == "\n" else self.still(follows) if follows in '"$`\\' else "\\" + self.still(follows)
            elif char == "$":
                out += self.dollar(collect)
            elif char == "`":
                inner = self.backtick()
                if collect:
                    self.ran(inner)
                out += f"$({inner})"
            else:
                out += self.still(char)
        raise Unreadable('a " is missing')

    def bodies(self):
        """The heredocs that start on the line after their command."""
        for item in self.waiting:
            lines = []
            while self.at < len(self.text):
                end = self.text.find("\n", self.at)
                line = self.text[self.at:] if end < 0 else self.text[self.at:end]
                self.at = len(self.text) if end < 0 else end + 1
                if (line.lstrip("\t") if item["tabs"] else line) == item["until"]:
                    break
                lines.append(line)
            body = "\n".join(lines)
            item["entry"]["stdin"] = self.still(body) if item["plain"] else body
            if not item["plain"]:
                inner = _Scanner(body + '"', self.sure)
                try:
                    inner.quoted()
                except Unreadable:
                    if self.sure:
                        raise
                self.inside += inner.inside
                item["entry"]["runs"] += inner.inside
        self.waiting = []

    def heredoc(self):
        self.inputs += 1
        tabs = self.text.startswith("-", self.at)
        self.at += tabs
        while self.text[self.at:self.at + 1] in (" ", "\t"):
            self.at += 1
        found = re.compile(r"'([^'\n]*)'|\"([^\"\n]*)\"|\\?([^\s;&|<>()]+)").match(self.text, self.at)
        if found is None:
            raise Unreadable("a heredoc has no end word")
        self.at = found.end()
        until = next(part for part in found.groups() if part is not None)
        self.waiting.append({"until": until, "tabs": tabs, "plain": found.group(3) is None or found.group(0)[0] == "\\"})

    def scan(self):
        text = self.text
        while self.at < len(text):
            char = text[self.at]
            self.at += 1
            if char in " \t\r":
                self.end_word()
            elif char == "\n":
                self.end_command()
                if self.waiting:
                    self.bodies()
            elif char == "#" and self.word is None:
                end = text.find("\n", self.at)
                self.at = len(text) if end < 0 else end
            elif char == "\\":
                follows = text[self.at:self.at + 1]
                self.at += 1
                if follows != "\n":
                    self.add(self.still(follows))
            elif char == "'":
                self.add(self.still(self.until("'")))
            elif char == '"':
                self.add(self.quoted())
            elif char == "$" and text.startswith("'", self.at):
                self.at += 1
                found = re.compile(r"(?:[^'\\]|\\.)*'", re.S).match(text, self.at)
                if found is None:
                    raise Unreadable("a ' is missing")
                self.at = found.end()
                if self.sure and re.search(r"\\[^nt'\"\\]", found[0]):
                    raise Unreadable("a sign is written as a number")
                self.add(self.still(re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m[1], m[1]), found[0][:-1], flags=re.S)))
            elif char == "$":
                self.add(self.dollar())
            elif char == "`":
                inner = self.backtick()
                self.ran(inner)
                self.add(f"$({inner})")
            elif char in "<>":
                if text.startswith("(", self.at):
                    self.at += 1
                    inner = self.substitution()
                    self.ran(inner)
                    self.add(f"{char}({inner})")
                    continue
                if self.word is not None and self.word.isdigit():
                    self.word = None
                self.end_word()
                if char == "<" and text.startswith("<<", self.at):
                    self.at += 2
                    self.inputs += 1
                    self.redirect = "<<<"
                elif char == "<" and text.startswith("<", self.at):
                    self.at += 1
                    self.heredoc()
                else:
                    self.inputs += char == "<"
                    self.redirect = char
                    while (follows := text[self.at:self.at + 1]) and follows in ">|&":
                        self.at += 1
                        self.redirect = ">>" if char == follows == ">" else ">"
            elif char == "&" and text.startswith(">", self.at):
                self.end_word()
                self.at += 1
                self.redirect = ">"
                if text.startswith(">", self.at):
                    self.at += 1
                    self.redirect = ">>"
            elif char == "|" and not text.startswith("|", self.at):
                if text.startswith("&", self.at):
                    self.at += 1
                self.end_command(piped=True)
            elif char in ";&|()":
                self.end_command()
            else:
                self.add(char)
        self.end_command()
        if self.waiting:
            self.bodies()
        return self.found, self.inside


def _options(words, valued="", long=()):
    """The index of the first word that is no option, given the letters and long names that take a value."""
    at = 0
    while at < len(words):
        word = words[at]
        if word == "--":
            return at + 1
        if not word.startswith("-") or word == "-":
            return at
        if word.startswith("--"):
            at += 2 if word in long else 1
            continue
        takes = next((i for i, letter in enumerate(word[1:], 1) if letter in valued), None)
        at += 2 if takes == len(word) - 1 else 1
    return at


def _known(word, values):
    return VARIABLE.sub(lambda m: values.get(m[1] or m[2], m[0]), word)


def _option(words, names):
    """The value of the first of these options, given apart, or "" ."""
    for at, word in enumerate(words):
        for name in names:
            if word == name:
                return words[at + 1] if at + 1 < len(words) else ""
            if name.startswith("--") and word.startswith(name + "="):
                return word[len(name) + 1:]
    return ""


class _Names:
    """The variables of one text. With sure, one that gets a second value, or that a shell or a program goes by, raises."""

    def __init__(self, sure):
        self.sure, self.values, self.open = sure, {}, set()

    def give(self, name, value, more=False):
        if self.sure and (more or name in self.values or name in self.open or not (FREE_NAME.match(name) or self.sure.match(name))):
            raise Unreadable("a variable changes")
        self.values[name] = value

    def leave(self, names):
        """These get a value nobody can see here."""
        for name in names:
            if name in self.values or not FREE_NAME.match(name):
                raise Unreadable("a variable changes")
            self.open.add(name)

    def put_in(self, word):
        if not self.sure:
            return _known(word, self.values)
        return _known(word, {name: value for name, value in self.values.items() if not re.search(r"[\s*?\[]", bare(value))})


def _named(words):
    """The variables a loop or read gives a value."""
    if words[0] == "function" or words[0] in ("for", "select", "read") and len(words) < 2:
        raise Unreadable("it is not known what that names")
    if words[0] in ("for", "select"):
        return words[1:2]
    if words[0] != "read":
        return []
    if any(word.startswith("-") and word != "-r" for word in words[1:]):
        raise Unreadable("read is told more than names")
    return [word for word in words[1:] if word != "-r"]


def read(text, host="", cwd="", _depth=0, _stdin="", sure=None):
    """Every Command in a shell text, in order. Raises Unreadable. sure: a pattern of the variables that change nothing for a
    command, and with it all that is a guess raises."""
    if _depth > DEPTH:
        raise Unreadable("it is nested too deep")
    text = str(text or "").replace("\r\n", "\n")
    if sure and bare(text) != text:
        raise Unreadable("it holds the stand-in of a sign")
    entries, inside = _Scanner(text, bool(sure)).scan()
    out, before, feeder = [], _stdin or None, ""
    names, valued, carried = _Names(sure), {}, ()

    def deeper(inner, where=host, at=None, stdin="", raw=False):
        if sure and not raw and any(sign in re.sub(OWN_HOME, "", inner) for sign in ACTS):
            raise Unreadable("a shell gets words nobody can see here")
        out.extend(read(bare(inner) if sure else inner, where, cwd if at is None else at, _depth + 1, stdin, sure))

    for inner in inside:
        deeper(inner, raw=True)
    for entry in entries:
        runs = [*entry["runs"], *(run for word in (*entry["words"], entry["stdin"]) for name in VARIABLE.findall(word) for run in valued.get(name[0] or name[1], ()))]
        words, env = [names.put_in(word) for word in entry["words"]], []
        while words:
            assigned = ASSIGNED.match(words[0])
            if words[0] in KEYWORDS or words[0] in ENDS:
                words.pop(0)
            elif assigned:
                names.give(assigned[1], assigned[2], words[0][len(assigned[1])] == "+")
                valued[assigned[1]] = tuple(runs)
                env.append((assigned[1], assigned[2]))
                words.pop(0)
            else:
                break
        stdin = names.put_in(entry["stdin"])
        if not stdin and before is not None:
            stdin = before
        before, fed, feeder = None, feeder, ""
        runs, carried = tuple(dict.fromkeys((*runs, *carried))), ()
        into = tuple((names.put_in(word), more) for word, more in entry["into"])
        if sure and words:
            names.leave(_named(words))
        if words[:2] == ["builtin", "cd"]:
            words.pop(0)
        if not words or words[0] in SKIPPED:
            if into or sure and entry["reads"]:
                out.append(Command(("{",), host, "", cwd, "", tuple(entry["reads"]), into=into))
            continue
        if " " in words[0] and words[0].split()[0] in ROOT_TOOLS | set(WRAPPERS) | SHELLS | {"ssh", "gh", "git"}:
            if sure:
                raise Unreadable("a command holds a space")
            words = words[0].split() + words[1:]
        command = Command(tuple(words), host, "", cwd, stdin, tuple(entry["reads"]), tuple(env), fed, into, runs)
        if entry["piped"]:
            carried = runs
            before, feeder = said(command), " | ".join(filter(None, (fed, shlex.join(words))))
        if command.name in ("cd", "pushd"):
            target = bare(next((word for word in words[1:] if not word.startswith("-")), "~"))
            cwd = target if host and target.startswith("~") else joined(cwd, target)
            continue
        out.extend(_unwrapped(command, deeper, sure))
    return out


def joined(cwd, target):
    target = os.path.expanduser(target) if target.startswith("~") else target
    return os.path.normpath(os.path.join(cwd, target)) if cwd or os.path.isabs(target) else target


def said(command):
    """The text a command is sure to print, for the shell it is piped into, or None."""
    if command.name in ("echo", "printf"):
        return " ".join(word for word in command.words[1:] if word not in ("-e", "-n", "-ne", "-en"))
    if command.name == "cat" and len(command.words) == 1:
        return command.stdin
    return None


def _unwrapped(command, deeper, sure=None):
    """The command itself, freed of what only wraps it. What a shell, ssh or eval is given is read by deeper."""
    words = list(command.words)
    while words:
        name, rest = os.path.basename(words[0]), words[1:]
        if sure:
            _surely(command, words, name, rest, sure)
        if ASSIGNED.match(words[0]):
            words = rest
            continue
        if name in ROOT_TOOLS or name == "machinectl" and "shell" in rest or name == "systemd-run" and "--user" not in rest:
            return _as_root(command, name, rest, deeper)
        if name == "ssh":
            return _ssh(command, rest, deeper, sure)
        if name == "tailscale" and rest[:1] == ["ssh"]:
            return _ssh(command, rest[1:], deeper, sure)
        if name == "adb" and "shell" in rest:
            deeper(" ".join(rest[rest.index("shell") + 1:]))
            return [command._replace(words=tuple(words))]
        if name in SHELLS:
            return _shell(command, words, rest, deeper)
        if name == "eval":
            deeper(" ".join(rest))
            return []
        if name == "script":
            inner = _option(rest, ("-c", "--command")) or next(
                (rest[at + 1] for at, word in enumerate(rest[:-1]) if re.fullmatch(r"-[a-zA-Z]*c", word)), "")
            if inner:
                deeper(inner)
            return [command._replace(words=tuple(words))]
        if name in ("tmux", "screen", "zellij") or name == "hyprctl" and "exec" in rest:
            for word in rest:
                if " " in word:
                    deeper(word)
            return [command._replace(words=tuple(words))]
        if name in TERMINALS:
            at = next((i for i, word in enumerate(rest) if word in ("-e", "--", "-x")), None)
            if at is None:
                return [command._replace(words=tuple(words))]
            words = rest[at + 1:]
            if len(words) == 1 and " " in words[0]:
                deeper(words[0])
                return []
            continue
        if name == "find":
            at = next((i for i, word in enumerate(rest) if word in ("-exec", "-execdir", "-ok", "-okdir")), None)
            plain = [command._replace(words=tuple(words))]
            if at is None:
                return plain
            return plain + _unwrapped(command._replace(words=tuple(rest[at + 1:])), deeper, sure)
        if CODE.match(name):
            code = next((rest[at + 1] for at, word in enumerate(rest[:-1]) if word in ("-c", "-e", "--eval", "-r", "-E")), "")
            code = code or (command.stdin if not rest or rest[0] == "-" else "")
            if code and ROOT_IN_CODE.search(code):
                return [command._replace(words=(name, *code.split()), root="sudo")]
            return [command._replace(words=tuple(words))]
        if name in WRAPPERS:
            if name == "command" and rest[:1] in (["-v"], ["-V"]):
                return [command._replace(words=tuple(words))]
            at = _options(rest, *WRAPPERS[name])
            inner = rest[at:]
            if name == "xargs":
                command = command._replace(handed=True)
            while name == "env" and inner and ASSIGNED.match(inner[0]):
                inner = inner[1:]
            inner = inner[TAKES_FIRST.get(name, 0):]
            if name == "flock" and inner[:1] == ["-c"] or name == "watch" and len(inner) == 1:
                deeper(inner[-1])
                return []
            if not inner:
                return [command._replace(words=tuple(words))]
            words = inner
            continue
        return [command._replace(words=tuple(words))]
    return []


def _surely(command, words, name, rest, sure):
    """Raises for a command whose name is not plain, and for a wrapper or a shell that may do more than its words tell."""
    if acts(words[0]) or "/" in words[0] and not words[0].startswith(("/usr/bin/", "/bin/")) or ASSIGNED.match(words[0]):
        raise Unreadable("it is not known what runs")
    if name == "env":
        given = next((at for at, word in enumerate(rest) if not ASSIGNED.match(word)), len(rest))
        if rest[given:] and rest[given].startswith("-") or not all(sure.match(word.partition("=")[0]) for word in rest[:given]):
            raise Unreadable("it changes what a command goes by")
    elif name in ("eval", "busybox") or name in WRAPPERS and name not in SURE_WRAPPERS:
        raise Unreadable(f"{name} may do more")
    elif name == "xargs":
        at = _options(rest, *WRAPPERS[name])
        if any(word.startswith("-") and not SURE_XARGS.match(word) for word in rest[:at]) or rest[at:] and os.path.basename(rest[at]) in SHELLS | set(WRAPPERS) | {"ssh", "tailscale", "eval"}:
            raise Unreadable("xargs hands on words nobody can see")
    elif name in SHELLS and (command.fed or command.handed or command.reads or _script(rest) and not re.fullmatch(r"-[lixeu]*c", rest[0])):
        raise Unreadable("a shell reads what nobody can see")


def _as_root(command, name, rest, deeper):
    if rest and all(word in ROOT_ASKS_NOTHING for word in rest):
        return []
    if name == "systemd-run" and any(word in ("--version", "--help", "-h") for word in rest):
        return []
    at = 0 if name in ("su", "sudo_claude", "machinectl") else _options(rest, ROOT_VALUED.get(name, ""), ROOT_LONG)
    given, under = rest[at:], tuple(word for word in rest[:at] if word not in ROOT_SAYS_NOTHING)
    if under in (("-u", "root"), ("-uroot",), ("--user=root",), ("--user", "root")):
        under = ()
    inner = given
    while inner and ASSIGNED.match(inner[0]):
        inner = inner[1:]
    if inner:
        shell = os.path.basename(inner[0])
        if shell in SHELLS and (text := _script(inner[1:])):
            deeper(text)
    return [command._replace(words=tuple(given) or (name,), root=name, under=under)]


def _script(rest):
    """The text of sh -c, or ""."""
    for at, word in enumerate(rest[:-1]):
        if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", word):
            return next((later for later in rest[at + 1:] if not later.startswith("-")), "")
        if not word.startswith(("-", "+")):
            return ""
    return ""


def _shell(command, words, rest, deeper):
    if os.path.basename(words[0]) == "busybox":
        return _unwrapped(command._replace(words=tuple(rest)), deeper) if rest else []
    text = _script(rest)
    if not text and all(word.startswith("-") for word in rest):
        text = command.stdin
    if text:
        deeper(text)
        return []
    return [command._replace(words=tuple(words))]


def _ssh(command, rest, deeper, sure=None):
    """ssh reads options before the machine and after it, up to the first word that is none."""
    options = []

    def passed(at):
        while at < len(rest) and rest[at].startswith("-") and rest[at] != "--":
            step = 2 if len(rest[at]) == 2 and rest[at][1] in SSH_VALUED else 1
            options.append(" ".join(rest[at:at + step]))
            at += step
        return at + (rest[at:at + 1] == ["--"])

    at = passed(0)
    if at >= len(rest):
        return []
    target, inner = rest[at].removeprefix("ssh://"), rest[passed(at + 1):]
    user, _, box = target.rpartition("@")
    if sure and (acts(target) or not his(box) or not all(map(SURE_SSH.match, options)) or not inner and (command.fed or command.reads or not command.stdin)):
        raise Unreadable("ssh goes somewhere, or does something, nobody can see here")
    box = box.split(":")[0].lower()
    box = box if re.fullmatch(r"[\d.]+", box) else box.split(".")[0]
    for option in options:
        named = re.match(r"-l\s*(\S+)|-o\s*User=(\S+)", option, re.I)
        if named:
            user = named[1] or named[2]
    text = " ".join(inner)
    given = "" if sure and command.fed else command.stdin
    if not text and "-N" not in options:
        text, given = given, ""
    if user == "root":
        return [command._replace(words=tuple(text.split()) or ("ssh",), host=box, root="ssh as root")]
    if text:
        deeper(text, box, "", given)
    return []

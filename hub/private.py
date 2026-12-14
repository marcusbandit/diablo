"""His private details, and whether a text on its way into a repo, an issue or a pull request holds one.

The details are never written here. details() gathers them from this box when asked: local.env, the hub's
config.toml, the settings and the facts in the hub's database, and the name git commits with. Each is kept
as a kind and a pattern, so a refusal can say "a phone number" and never the number. Shapes that are
always secret, such as a private key or a GitHub token, are refused whether or not the box knows them.

outgoing() finds the text: the command itself, the files it hands to gh, what git is about to commit and
the commits a push would send. Who wrote a commit is public and not looked at, nor is his GitHub handle.
"""

import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import NamedTuple

from . import approval, localenv, sensitive, shellread

STRICT = {"a private key", "an API key", "a GitHub token", "a Slack token", "an AWS key", "a Google key", "a bot token", "a web token",
          "a personal id number"}
SECRET_KEY = re.compile(r"(?:^|[_.-])(?:api[_-]?key|app[_-]?key|key|token|secret|password|passphrase|pin)s?$", re.I)
PLACEHOLDER = re.compile(r"[\s/]|^[A-Z_]+$|^(?:your|change|example)", re.M)
MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PUBLIC_MAIL = re.compile(r"@(?:[\w-]+\.)*(?:example\.(?:com|org|net)|example|invalid|test|users\.noreply\.github\.com)$|^(?:no-?reply|git)@", re.I)
PHONE = re.compile(r"(?<![\w.,-])(?:\+\d{2}[ .-]?)(?:\d[ .-]?){7,11}\d(?![\w-])")
PHONE_NAMED = re.compile(r"(?:phone|mobile|mobil|tlf|telefon|cell)\b[^\d\n]{0,24}((?:\d[ .-]?){7}\d)(?![\w-])", re.I)
COMPANY = re.compile(r"\b(?:cvr|vat|company (?:number|no|id)|org(?:anisation|anization)? (?:number|no))\b[^\d\n]{0,24}((?:\d[ .-]?){7}\d)(?!\d)", re.I)
STREET = re.compile(
    r"\b((?:[A-ZÆØÅ][\wæøåéüö.'-]*\s){0,3}[A-ZÆØÅ][\wæøåéüö.'-]*(?:vej|gade|stræde|allé|alle|plads|torv|boulevard|vænge|parken|stien|bakken|kaj)"
    r"|(?:[A-ZÆØÅ][\wæøåéüö.'-]*\s){1,4}(?:Vej|Gade|Allé|Alle|Plads|Torv|Boulevard|Street|Road|Avenue|Lane|Drive|Square|Kaj))\s+(\d{1,4}\s?[A-Za-z]?)\b")
ADDRESS_FACT = re.compile(r"\b(?:address|adresse|lives (?:at|on|in)|bor (?:på|i)|home is|dorm|postcode|postal|zip|postnummer)\b", re.I)
BEFORE_POSTCODE = re.compile(r"\b([A-ZÆØÅ][\wæøåéüö.'-]+(?:\s[A-ZÆØÅ]?[\wæøåéüö.'-]+){0,2}\s\d{1,4}[A-Za-z]?)\s*,[^\n]{0,30}?\b\d{4}\s[A-ZÆØÅ]")
POSTCODE = re.compile(r"\b(\d{4}\s[A-ZÆØÅ][a-zæøåéüö]{2,}(?:\s[A-ZÆØÅ][a-zæøåéüö]*)?)\b")
PLACE = re.compile(r"^(-?\d{1,3}\.\d{3,}),\s*(-?\d{1,3}\.\d{3,})$")
NETWORK = re.compile(r"\b(?:(?:[0-9a-f]{2}:){5}[0-9a-f]{2}|tail[0-9a-f]+\.ts\.net|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3})\b", re.I)
EXAMPLE_NETWORK = re.compile(r"^(?:100\.64\.0\.\d+|(?:00:){5}00)$")
FULL_NAME = re.compile(r"\b(?:full name|legal name|fulde navn)\b\W{0,3}(?:is|er)?\s*([A-ZÆØÅ][\w'-]+(?:\s[A-ZÆØÅ][\w'-]+)+)")
TRAILER = re.compile(r"^[ \t+]*(?:co-authored-by|signed-off-by|reviewed-by):.*$", re.I | re.M)
IDENTITY = re.compile(r"""--author(?:=|\s+)(?:"[^"]*"|'[^']*'|\S+)|user\.(?:name|email)(?:=|\s+)(?:"[^"]*"|'[^']*'|\S+)|GIT_(?:AUTHOR|COMMITTER)_(?:NAME|EMAIL)=(?:"[^"]*"|'[^']*'|\S+)""")
SSH_TARGET = re.compile(r"\bssh\s+(?:-[A-Za-z]+\s+(?:[\w.]+=\S+\s+)?)*[\w.@:-]+")
LISTED, LISTED_FILE = "DIABLO_PRIVATE", "DIABLO_PRIVATE_FILE"
TEXT_MAX = 20_000_000
FILE_MAX = 2_000_000


class Detail(NamedTuple):
    kind: str
    pattern: re.Pattern


class Unread(ValueError):
    """A text that would be published cannot be looked at first."""


def literal(value):
    parts = [re.escape(part) for part in str(value).split()]
    return re.compile(r"(?<!\w)" + r"\s+".join(parts) + r"(?!\w)", re.I)


def number(value):
    digits = re.sub(r"\D", "", value)
    return re.compile(r"(?<![\d.])" + r"[ .-]?".join(digits) + r"(?![\d])")


def from_prose(text, tags=()):
    """The private details a fact holds, as (kind, pattern)."""
    text = str(text or "")
    for value in MAIL.findall(text):
        if not PUBLIC_MAIL.search(value):
            yield "a mail address", literal(value)
    for match in PHONE.finditer(text):
        yield "a phone number", number(re.sub(r"\D", "", match[0])[2:])
    for match in PHONE_NAMED.finditer(text):
        yield "a phone number", number(match[1])
    for match in COMPANY.finditer(text):
        yield "his company number", number(match[1])
    for match in STREET.finditer(text):
        yield "a street address", literal(f"{match[1]} {match[2]}")
    if ADDRESS_FACT.search(text) or {"address", "home", "location"} & set(tags):
        for match in BEFORE_POSTCODE.finditer(text):
            yield "a street address", literal(match[1])
        for match in POSTCODE.finditer(text):
            yield "a postcode and town", literal(match[1])
    for match in FULL_NAME.finditer(text):
        yield "his full name", literal(match[1])
    for match in NETWORK.finditer(text):
        if not EXAMPLE_NETWORK.match(match[0]):
            yield "a network address of his machines", literal(match[0])


def from_value(key, value):
    """The private details in one setting of this box."""
    value = str(value or "").strip()
    if not value:
        return
    place = PLACE.match(value)
    if place:
        for part in place.groups():
            yield "a location", re.compile(r"(?<![\d.])" + re.escape(part[: part.index(".") + 4]))
    elif SECRET_KEY.search(str(key)) and len(value) >= 8 and not PLACEHOLDER.search(value):
        yield "a secret of this box", re.compile(re.escape(value))
    else:
        yield from from_prose(value)


def listed(lines):
    """What this box was told to keep private on top of what it finds itself, one thing a line."""
    for line in lines:
        line = line.strip()
        if len(line) < 4 or line.startswith("#"):
            continue
        digits = re.sub(r"\D", "", line)
        if len(digits) >= 6 and re.fullmatch(r"[\d +-]+", line):
            yield "a private number", number(digits)
            if len(digits) > 8:
                yield "a private number", number(digits[-8:])
        else:
            yield "a private detail", re.compile(re.escape(line), re.I)


def flat(data, path=""):
    for key, value in data.items():
        name = f"{path}.{key}" if path else str(key)
        if isinstance(value, dict):
            yield from flat(value, name)
        elif isinstance(value, (list, tuple)):
            for item in value:
                if isinstance(item, (str, int)):
                    yield name, item
        else:
            yield name, value


def details():
    """Every private detail this box knows, as Details. Raises when the database cannot be read: then
    nobody can say that a text is clean."""
    found = []
    try:
        values = localenv.parse(localenv.PATH.read_text())
    except FileNotFoundError:
        values = {}
    for key, value in values.items():
        if key == LISTED_FILE:
            found += listed(Path(value).expanduser().read_text().splitlines())
        elif key == LISTED:
            found += listed(value.split(";"))
        else:
            found += from_value(key, value)
    import tomllib

    config = Path(os.environ.get("DIABLO_HUB_CONFIG") or Path.home() / "diablo-hub" / "config.toml")
    if config.exists():
        for key, value in flat(tomllib.loads(config.read_text())):
            found += from_value(key, value)
    conn = approval.database()
    try:
        for row in conn.execute("SELECT key, value FROM settings"):
            found += from_value(row["key"], row["value"])
        for row in conn.execute("SELECT text, tags FROM facts"):
            try:
                tags = json.loads(row["tags"] or "[]")
            except ValueError:
                tags = []
            found += from_prose(row["text"], tags if isinstance(tags, list) else ())
    finally:
        conn.close()
    name = " ".join(_git(["config", "--global", "user.name"], "", "", quiet=True).split())
    if " " in name:
        found.append(("his full name", literal(name)))
    return [Detail(kind, pattern) for kind, pattern in {(kind, pattern) for kind, pattern in found}]


def holds(text, known=None):
    """The kind of private detail this text holds, or None."""
    text = IDENTITY.sub(" ", TRAILER.sub("", str(text or "")))
    for kind, pattern in sensitive.PATTERNS:
        if kind in STRICT and pattern.search(text):
            return kind
    for detail in details() if known is None else known:
        if detail.pattern.search(text):
            return detail.kind
    return None


GH_WRITES = {
    "pr": {"create", "edit", "comment", "review", "merge", "close", "reopen"}, "issue": {"create", "edit", "comment", "close", "reopen"},
    "release": {"create", "edit", "upload"}, "gist": {"create", "edit"}, "repo": {"create", "edit"}, "label": {"create", "edit"},
    "discussion": {"create", "edit", "comment"},
}
FILE_OPTIONS = ("-F", "--body-file", "--notes-file", "--input")
COMMITS = {"commit", "push", "tag", "merge", "am", "cherry-pick", "revert", "notes"}


def verb(command):
    """What a git command does and the words after it, past the options before it."""
    at = shellread._options(command.words[1:], "Cc", {"--git-dir", "--work-tree", "--namespace"})
    rest = list(command.words[1 + at:])
    return (rest[0], rest[1:]) if rest else ("", [])


def writes(command):
    """Whether a command sends text to GitHub or into a repo's history."""
    if command.name == "git":
        return verb(command)[0] in COMMITS
    line = " ".join(command.words)
    if command.name == "gh":
        plain = [word for word in command.words[1:] if not word.startswith("-")]
        if plain[:1] == ["api"]:
            return re.search(r"(?:-X|--method)[ =]?(?:POST|PUT|PATCH)\b|(?:^| )(?:-f|-F|--field|--raw-field|--input)\b", line, re.I) is not None
        return any(group in GH_WRITES and GH_WRITES[group] & set(plain[at + 1:at + 2]) for at, group in enumerate(plain[:2]))
    if command.name in ("curl", "wget", "http", "xh"):
        return "github.com" in line and re.search(r"(?:^| )(?:-X ?(?:POST|PUT|PATCH)|-d|--data\S*|--json|-F|--form|-T|--post-\S+)\b", line) is not None
    return "github.com" in line and shellread.CODE.match(command.name) is not None


def outgoing(text, host="", cwd=""):
    """The (where, text) pairs a shell line would put in a repo or on GitHub. Nothing when it sends nothing."""
    commands = shellread.read(text, host, cwd)
    sent = [command for command in commands if writes(command)]
    if not sent:
        return
    yield "the command", SSH_TARGET.sub(" ", text)
    added = [command for command in commands if command.name == "git" and verb(command)[0] in ("add", "stage", "rm", "mv")]
    for command in commands:
        if command.name in ("cat", "head", "tail", "sed", "jq") or command in sent:
            given = [word for word in command.words[1:] if command not in sent and not word.startswith("-")]
            for path in (*given, *command.reads):
                yield from _file(path, command, text, must=command in sent)
    for command in sent:
        if command.name == "git":
            yield from _commits(command, text, bool(added))
        elif command.name == "gh":
            yield from _handed(command, text)
            plain = [word for word in command.words[1:] if not word.startswith("-")]
            if plain[:2] == ["pr", "create"] or plain[:2] == ["repo", "create"] and "--push" in command.words:
                if command.host or _git(["rev-parse", "--is-inside-work-tree"], _place(command), "", quiet=True).strip() == "true":
                    yield from _unpushed(command, [])
        else:
            for word in command.words[1:]:
                if word.startswith("@"):
                    yield from _file(word[1:], command, text)
            if command.fed and not command.stdin:
                raise Unread("what is piped into it")


def _handed(command, text):
    words = command.words[1:]
    api = "api" in words[:2]
    for at, word in enumerate(words):
        name, _, value = word.partition("=") if word.startswith("--") else (word, "", "")
        if name not in FILE_OPTIONS and not (api and name in ("-f", "--field")):
            continue
        value = value or (words[at + 1] if at + 1 < len(words) else "")
        if api and name in ("-F", "--field", "-f"):
            value = value.partition("=")[2]
            if not value.startswith("@"):
                continue
            value = value[1:]
        if value == "-":
            if not command.stdin:
                raise Unread("what is piped into it")
            yield "the text it is given", command.stdin
        elif value:
            yield from _file(value, command, text)
    if "upload" in words or "gist" in words[:1] or "release" in words[:1]:
        for word in words:
            if not word.startswith("-") and _local(word, command) and Path(_local(word, command)).is_file():
                yield from _file(word, command, text)


def _local(path, command):
    return None if command.host or "$" in path else shellread.joined(command.cwd, path)


def _file(path, command, text, must=True):
    """One file that goes out. A file this same line writes is already read with the line."""
    if path in ("/dev/null", "/dev/stdin", "-"):
        return
    if command.host:
        try:
            yield path, _remote(command.host, f"{_there(command.cwd)}head -c {FILE_MAX} -- {_quoted(path)}")
        except Unread:
            if must and text.count(os.path.basename(path)) < 2:
                raise
        return
    if "mktemp" in path:
        return
    if "$" in path:
        if must:
            raise Unread(f"the file {path}")
        return
    full = Path(shellread.joined(command.cwd, path))
    try:
        if full.is_file():
            with open(full, "rb") as handle:
                data = handle.read(FILE_MAX)
            if b"\0" not in data[:8000]:
                yield path, data.decode("utf-8", "replace")
            return
    except OSError:
        pass
    if must and text.count(os.path.basename(path)) < 2:
        raise Unread(f"the file {path}")


def _run(argv, cwd=None, timeout=12):
    try:
        done = subprocess.run(argv, capture_output=True, timeout=timeout, cwd=cwd or None, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Unread(f"it, {type(error).__name__}")
    if len(done.stdout) > TEXT_MAX:
        raise Unread("that much text at once")
    return done.returncode, done.stdout.decode("utf-8", "replace")


def _remote(host, line):
    code, out = _run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", host, line])
    if code:
        raise Unread(f"it on {host}")
    return out


def _quoted(path):
    """A path for a shell on another box, whose ~ is that box's own."""
    return "~/" + shlex.quote(path[2:]) if path.startswith("~/") else shlex.quote(path)


def _there(cwd):
    return f"cd {_quoted(cwd)} && " if cwd and cwd != "~" else ""


def _git(arguments, cwd, host, quiet=False):
    if host:
        return _remote(host, _there(cwd) + shlex.join(["git", *arguments]))
    try:
        code, out = _run(["git", *arguments], cwd)
    except Unread:
        if quiet:
            return ""
        raise
    if code and not quiet:
        raise Unread(f"what git has there ({' '.join(arguments[:2])} failed)")
    return out


def _place(command):
    given = shellread._option(command.words, ("-C",))
    place = shellread.joined(command.cwd, given) if given else command.cwd
    if "$" in place:
        raise Unread(f"the repo in {place}")
    return place


def added_lines(diff):
    """Only what a diff adds, with the names of the files it adds to."""
    return "\n".join(line[1:] if line.startswith("+") else line for line in diff.splitlines()
                     if line.startswith("+") and not line.startswith("+++ /dev/null") or line.startswith("rename to "))


def _commits(command, text, added):
    """What a git command puts in the history, or sends."""
    what, rest = verb(command)
    place = _place(command)
    if what == "push":
        yield from _unpushed(command, rest)
        return
    for at, word in enumerate(rest):
        if word in ("-F", "--file") and at + 1 < len(rest):
            if rest[at + 1] == "-" and not command.stdin:
                raise Unread("what is piped into it")
            yield from _file(rest[at + 1], command, text)
        elif word.startswith("--file="):
            yield from _file(word[7:], command, text)
    if what != "commit":
        return
    everything = added or any(re.fullmatch(r"-[a-zA-Z]*a[a-zA-Z]*|--all|--include|--only|-o|-i", word) for word in rest) or any(
        not word.startswith("-") for word in _paths(rest))
    if not command.host and place and not Path(place).exists():
        raise Unread(f"the repo in {place}")
    if _git(["rev-parse", "--verify", "-q", "HEAD"], place, command.host, quiet=True) if not command.host else True:
        yield "what is about to be committed", added_lines(_git(["diff", "--no-color", "--no-ext-diff", "-U0", *(["HEAD"] if everything else ["--cached"])], place, command.host))
    else:
        yield "what is about to be committed", added_lines(_git(["diff", "--no-color", "--no-ext-diff", "-U0", "--cached"], place, command.host))
    if added:
        fresh = _git(["ls-files", "--others", "--exclude-standard", "-z"], place, command.host).split("\0")
        for name in filter(None, fresh[:2000]):
            yield name, name
            yield from _file(name, shellread.Command(("git",), command.host, cwd=place), text, must=False)


VALUED = {"-m", "--message", "-F", "--file", "-C", "-c", "--reuse-message", "--author", "--date", "-t", "--template", "--fixup", "--squash", "--trailer"}


def _paths(rest):
    """The files a commit names itself."""
    out, skip = [], False
    for word in rest:
        if skip:
            skip = False
        elif word in VALUED or re.fullmatch(r"-[a-zA-Z]*[mF]", word):
            skip = True
        elif not word.startswith("-"):
            out.append(word)
    return out


def _unpushed(command, rest):
    """The commits no remote has yet, with their messages."""
    place = _place(command)
    names = [word for word in rest if not word.startswith("-")][1:]
    tips = ["--branches", "--tags"] if {"--all", "--mirror", "--tags"} & set(rest) else [
        name.lstrip("+").split(":")[0] for name in names if not name.lstrip("+").startswith(":")] or ["HEAD"]
    if any("$" in tip for tip in tips):
        raise Unread("which branch goes out")
    if "--delete" in rest or "-d" in rest:
        return
    out = _git(["log", "-p", "--no-color", "--no-ext-diff", "-U0", "--format=commit%n+%B", *tips, "--not", "--remotes"], place, command.host)
    kept, message = [], False
    for line in out.splitlines():
        message = line == "commit" or message and not line.startswith("diff --git ")
        if message or line.startswith("+") and not line.startswith("+++ /dev/null"):
            kept.append(line.removeprefix("+"))
    yield "the commits about to be pushed", "\n".join(kept)


def in_call(name, arguments, cwd="", known=None):
    """(kind, where) for a tool call that would publish a private detail, else None. Raises Unread."""
    arguments = arguments if isinstance(arguments, dict) else {}
    short = str(name or "").split("__")[-1]
    if short in ("Bash", "run_shell", "fleet_run"):
        host = str(arguments.get("host") or "").split(".")[0].lower() if short == "fleet_run" else ""
        texts = outgoing(str(arguments.get("command") or ""), host, "" if host else str(cwd or ""))
    else:
        texts = [("the text", "\n".join(_strings(arguments)))]
    for where, text in texts:
        if known is None:
            known = details()
        kind = holds(text, known)
        if kind:
            return kind, where
    return None


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for inner in value.values():
            yield from _strings(inner)
    elif isinstance(value, (list, tuple)):
        for inner in value:
            yield from _strings(inner)

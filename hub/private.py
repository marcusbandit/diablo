"""His private details, and whether a text on its way into a repo, an issue or a pull request holds one.

The details are never written here. details() gathers them from this box when asked: local.env, the hub's
config.toml, the settings and the facts in the hub's database, and the name git commits with. Each is kept
as a kind and a pattern, so a refusal can say "a phone number" and never the number. Shapes that are
always secret, such as a private key or a GitHub token, are refused whether or not the box knows them.

outgoing() finds the text: the command itself, the files it hands to gh, what git is about to commit and
the commits a push would send. Who wrote a commit is public and not looked at, nor is his GitHub handle.
"""

import glob
import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import NamedTuple

from . import approval, ghline, localenv, sandbox, sensitive, shellread, tools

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


CURL_SENDS = re.compile(r"(?:^| )(?:-[a-zA-Z]*X ?(?:POST|PUT|PATCH)\b|--request[ =](?:POST|PUT|PATCH)\b|-[sSfLkivg]*[dFT]|--(?:data|json|form|upload-file|post-|body-)"
                        r"|(?:POST|PUT|PATCH) )")
SAYS = {"echo", "which", "printf", "date", "git", "gh", "basename", "dirname", "pwd", "mktemp", "seq", "wc", "tr", "test", "[", "true", "false", ":"}
PRINTS_FILES = {"cat", "head", "tail", "sort", "uniq", "cut"}
PRINTS_PARTS = {"sed", "jq", "grep", "awk"}
LEAVES_AS_IS = SAYS | PRINTS_FILES | PRINTS_PARTS | shellread.DECLARES | {"rm", "ls", "chmod", "touch", "mkdir", "stat", "file", "diff", "cmp", "less", "cd"}
READS_INTO = {"read": "adinNptu", "mapfile": "cCdnOsu", "readarray": "cCdnOsu"}
LOOPS_OVER = re.compile(r"\bfor\s+(\w+)\s+in\s+([^;\n]*)")
INNER = re.compile(r"\$\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)")
OPENED_OUT = re.compile(r"\$\{(\w+)\[[@*]\]")
PACKED = re.compile(r"^(?:-\w|--[\w-]+)\s+\S")
ALL_GIVEN = re.compile(r"\$(?:[@*]|\{[@*])")
SENDS_A_FILE = re.compile(r"(?:^|[\s'\"])(?:-\w*[FTa]|--(?:body-file|notes-file|from-file|env-file|input|field|template|recover|attach|add)\b)|=@")
ARG_FILE = re.compile(r"\bxargs\b(?:\s+-(?!a)\S+|\s+\d+)*?\s+(?:-a\s*|--arg-file[= ])(\S+)")
BINARY = re.compile(r"\.(?:apk|aab|zip|gz|tgz|xz|zst|bz2|png|jpe?g|webp|gif|mp4|webm|exe|msi|dmg|deb|rpm|appimage|wasm|so|whl|jar)$", re.I)
FILTERS_TAKE = {"cut": "dfbc", "head": "nc", "tail": "nc", "sort": "kt", "awk": "Fv", "uniq": "fsw"}
EITHER = re.compile(r"(?<!\$)\{([^{}]*,[^{}]*)\}")
DONE_WITH = re.compile(r"\bdone\s*<<")
NEW_FILES_MAX = 2000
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
        gh = ghline.read(command.words[1:])
        return gh.sends or bool(gh.alias) and any(writes(each) for each in shellread.read(gh.alias, command.host, command.cwd))
    if command.name in ("curl", "wget", "http", "xh"):
        return "github.com" in line and CURL_SENDS.search(line) is not None
    return "github.com" in line and shellread.CODE.match(command.name) is not None


def outgoing(text, host="", cwd=""):
    """The (where, text) pairs a shell line would put in a repo or on GitHub. Nothing when it sends nothing.

    It looks before the line runs, so what an earlier part of the line will write is taken from that part
    when its text is plain, and is Unread when only running it would tell."""
    commands = shellread.read(text, host, cwd)
    if not any(writes(command) for command in commands):
        return
    yield "the command", SSH_TARGET.sub(" ", text)
    made, adds, committed, looped = {}, [], False, _looped(text, commands)
    for command in commands:
        if writes(command):
            for run in command.runs:
                yield from _printed(shellread.read(run, command.host, command.cwd), made)
            if command.name == "git":
                if verb(command)[0] == "push" and committed and None in made.values():
                    raise Unread("a file this line makes and commits")
                yield from _commits(command, made, adds)
                committed = True
            elif command.name == "gh":
                gh = ghline.read(command.words[1:])
                if any(ALL_GIVEN.match(word) for word in command.words[1:]):
                    raise Unread("what $@ holds")
                if any(PACKED.match(word) and SENDS_A_FILE.search(word) for word in command.words[1:]):
                    raise Unread("the file a name in it stands for")
                for name in {name for word in command.words[1:] for name in OPENED_OUT.findall(word)}:
                    if any(SENDS_A_FILE.search(held) or "$(" in held or "`" in held for held in _held(name, text)):
                        raise Unread(f"what ${name} holds")
                if gh.alias:
                    raise Unread("what a new alias would send")
                told = [value for option, value in gh.options if option not in ("-R", "--repo")] + (list(gh.rest) if gh.group in ("release", "label", "gist") else [])
                if given := looped.intersection(name for value in told for name in shellread.USED.findall(value)):
                    raise Unread(f"what ${min(given)} holds")
                if "xargs" in text and (command.fed or command.reads or command.stdin):
                    yield from _piped(command, made)
                if gh.group == "release":
                    for given in (given for name, given in LOOPS_OVER.findall(text) if name in {each for word in gh.rest for each in shellread.USED.findall(word)}):
                        for path in (path for word in given.split() if "$" not in word for path in _matching(word, command)):
                            yield from _file(path, command, made, must=False)
                for path in ARG_FILE.findall(text):
                    yield from _file(path.strip("'\""), command, made)
                yield from _handed(command, made)
                if gh.verb in ("create", "new") and (gh.group == "pr" or gh.group == "repo" and gh.has("--push")):
                    if command.host or _git(["rev-parse", "--is-inside-work-tree"], _place(command), "", quiet=True).strip() == "true":
                        yield from _unpushed(command, [])
            else:
                yield from _sent(command, made)
        elif command.name == "git" and verb(command)[0] in ("add", "stage", "rm", "mv"):
            adds.append(command)
        _note(command, made)


def _held(name, text):
    """What a line puts in a list, NAME=(...) and NAME+=(...), up to the bracket that closes it."""
    for start in re.finditer(rf"\b{name}\+?=\(", text):
        quote, depth, at = "", 1, start.end()
        while at < len(text) and depth:
            char = text[at]
            if char == "\\" and quote != "'":
                at += 1
            elif quote:
                quote = "" if char == quote else quote
            elif char in "'\"":
                quote = char
            else:
                depth += (char == "(") - (char == ")")
            at += 1
        yield text[start.end():at]


def _looped(text, commands):
    """The names a loop or read fills with what only running the line tells."""
    names = {name for name, given in LOOPS_OVER.findall(text) if re.search(r"[$`]", given) and not _only_says(f"echo {given}", text)}
    heredoc = DONE_WITH.search(text) and "$(" not in text[DONE_WITH.search(text).end():] and not re.search(r"\bdone\s*<(?!<)", text)
    for command in commands:
        if command.name not in READS_INTO or command.fed and _only_says(command.fed, text):
            continue
        if not command.fed and not command.reads and (heredoc if not command.stdin else "$(" not in command.stdin and not names.intersection(shellread.USED.findall(command.stdin))):
            continue
        words, letters = list(command.words[1:]), READS_INTO[command.name]
        while words and words[0].startswith("-"):
            word = words.pop(0)
            if words and word[-1] in letters:
                names.add(words.pop(0))
        names |= {*words, "REPLY", "MAPFILE"}
    return names


def _only_says(line, text=""):
    """Whether what a line prints comes from GitHub, a count or the line itself, not from a file of his. text is the whole
    line it stands in, where a name it uses is given its value."""
    left = INNER.sub("", line)
    for name in shellread.USED.findall(left):
        put = re.search(rf"\b{name}=([^\n;]*)", text)
        if put is None or re.search(r"[$`]", put[1]):
            return False
    try:
        return all(each.name in SAYS or each.fed and not each.reads and (each.name in PRINTS_FILES and not _named(each) or each.name in PRINTS_PARTS and len(_named(each)) < 2)
                   for each in shellread.read(line))
    except shellread.Unreadable:
        return False


def _named(command):
    """The words of a filter that are no option, count or an option's value."""
    takes = FILTERS_TAKE.get(command.name, "")
    return [word for before, word in zip(command.words, command.words[1:]) if not word.startswith("-") and not word.isdigit()
            and not (len(before) == 2 and before[0] == "-" and before[1] in takes)]


def _key(path, command):
    return command.host, path if "$" in path else shellread.joined(command.cwd, path)


def _note(command, made):
    """Remember the files a command writes, as the texts that go in, or None when nobody can know them."""
    into = list(command.into)
    if command.name == "tee":
        into += [(word, "-a" in command.words or "--append" in command.words) for word in command.words[1:] if not word.startswith("-")]
    elif command.name not in LEAVES_AS_IS and not writes(command):
        for word in command.words[-1:] if command.name in ("cp", "mv", "ln", "install") else command.words[1:]:
            made[_key(word.rpartition("=")[2], command)] = None
        for word in re.findall(r"[\w./~-]+\.\w+", " ".join((command.stdin, *(word for word in command.words[1:] if " " in word)))):
            made[_key(word, command)] = None
    if not any(path != "/dev/null" for path, _ in into):
        return
    try:
        texts = [*_printed([command], made)]
        for run in command.runs:
            texts += _printed(shellread.read(run, command.host, command.cwd), made)
        if command.fed and not command.stdin:
            texts += _printed(shellread.read(command.fed, command.host, command.cwd), made)
    except Unread:
        texts = None
    for path, more in into:
        key, before = _key(path, command), []
        if more and texts is not None:
            try:
                before = [*_file(path, command, made, must="$" in path)]
            except Unread:
                before = None
        made[key] = None if texts is None or before is None else [*before, *texts]


def _printed(commands, made):
    """What these commands print, apart from what stands in the line. Raises Unread for one only running tells."""
    for command in commands:
        if command.name in SAYS or command.name == "tee":
            continue
        if command.name not in PRINTS_FILES | PRINTS_PARTS:
            raise Unread(f"what {command.name} prints")
        given = _named(command)
        paths = given if command.name in PRINTS_FILES else given[1:]
        if not (paths or command.reads or command.stdin or command.fed):
            raise Unread(f"what {command.name} is given")
        for path in paths:
            yield from _file(path, command, made, must=command.name in ("cat", "head", "tail") or path == paths[-1])
        for path in command.reads:
            yield from _file(path, command, made)


def _piped(command, made):
    """The text a command reads from its input."""
    if command.stdin:
        yield "the text it is given", command.stdin
    elif command.reads:
        for path in command.reads:
            yield from _file(path, command, made)
    elif command.fed:
        yield from _printed(shellread.read(command.fed, command.host, command.cwd), made)
    else:
        raise Unread("what is piped into it")


def _given(words, letters, names, plain=""):
    """(option, value) for each of these options, also written as -Fbody.md, -F=body.md or behind the letters
    in plain, which take no value."""
    short = re.compile(rf"-[{plain}]*([{letters}])=?(.*)", re.S) if plain else re.compile(rf"-([{letters}])=?(.*)", re.S)
    for at, word in enumerate(words):
        after = words[at + 1] if at + 1 < len(words) else ""
        name, eq, value = word.partition("=")
        if name in names:
            yield name, value if eq else after
        elif not word.startswith("--") and (found := short.fullmatch(word)):
            yield "-" + found[1], found[2] or after


def _handed(command, made):
    """The files gh is told to send."""
    gh = ghline.read(command.words[1:])
    files, maybe = [], []
    for name, value in gh.options:
        if (gh.group, gh.verb) == ("workflow", "run") or gh.group == "api":
            if name == "--input":
                files.append(value)
            elif name in ("-F", "--field") and value.partition("=")[2].startswith("@"):
                files.append(value.partition("=")[2][1:])
        elif name in ("-F", "--body-file", "--notes-file", "--from-file", "--env-file") or gh.group == "variable" and name == "-f":
            files.append(value)
        elif name in ("-T", "--template", "--recover") and gh.verb in ("create", "new"):
            maybe.append(value)
        elif name == "--attach" or gh.group == "gist" and name in ("-a", "--add"):
            files += _matching(value.partition("#")[0], command)
    if (gh.group, gh.verb) == ("workflow", "run") and gh.has("--json"):
        files.append("-")
    if (gh.group, gh.verb) == ("variable", "set") and not files and not gh.last("-b", "--body"):
        files.append("-")
    if gh.group == "gist" and gh.verb in ("create", "new"):
        files += [each for word in gh.rest or ("-",) for each in _matching(word, command)]
    elif gh.group in ("release", "gist") or (gh.group, gh.verb) == ("issue", "artifact"):
        for word in gh.rest[2 if gh.group == "issue" else 1:]:
            into = files if gh.group == "gist" and word in ghline.STDIN else maybe
            into += _matching(word.partition("#")[0], command)
    for value in maybe:
        yield from _file(value, command, made, must=_key(value, command) in made)
    for value in files:
        yield from _piped(command, made) if value in ghline.STDIN else _file(value, command, made)


def _matching(word, command):
    """The files a word stands for, when the shell would fill it in."""
    if either := EITHER.search(word):
        return [each for part in either[1].split(",") for each in _matching(word[:either.start()] + part + word[either.end():], command)]
    if not re.search(r"[*?\[]", INNER.sub("", word)):
        return [word]
    if BINARY.search(word):
        return []
    if command.host or "$" in word:
        raise Unread(f"the files {word}")
    return glob.glob(shellread.joined(command.cwd, word)) or [word]


def _sent(command, made):
    """The files curl, wget or a script is told to send."""
    words, files = command.words[1:], []
    for name, value in _given(words, "dFT", ("--data", "--data-binary", "--data-ascii", "--data-raw", "--data-urlencode", "--json", "--form", "--upload-file",
                                             "--post-file", "--body-file"), "sSfLkivg"):
        if name in ("-T", "--upload-file", "--post-file", "--body-file"):
            files.append(value)
        elif name in ("-F", "--form"):
            found = re.match(r"[^=]*=[@<]([^;]+)", value)
            files += [found[1].strip('"')] if found else []
        elif name == "--data-urlencode":
            files += [value.partition("@")[2]] if re.match(r"[\w-]*@", value) else []
        elif value.startswith("@") and name != "--data-raw":
            files.append(value[1:])
    if command.name in ("http", "xh"):
        files += [found[1] for word in words if (found := re.match(r"[\w-]*(?::?=)?@(.+)", word))]
    for value in files:
        yield from _piped(command, made) if value in {*ghline.STDIN, "."} else _file(value, command, made)
    if command.fed and not command.stdin and not files:
        yield from _piped(command, made)


def _file(path, command, made, must=True):
    """One file that goes out, as it will be by then."""
    if path in ("/dev/null", "/dev/stdin", "-", "") or path.startswith(("<(", ">(")):
        return
    key = _key(path, command)
    if key in made:
        if made[key] is not None:
            yield from made[key]
        elif must:
            raise Unread(f"the file {path}, which this same line makes,")
        return
    if "$" in path:
        if must:
            raise Unread(f"the file {path}")
        return
    if command.host:
        try:
            yield path, _remote(command.host, f"{_there(command.cwd)}head -c {FILE_MAX} -- {_quoted(path)}")
        except Unread:
            if must:
                raise
        return
    try:
        with sandbox.opened(shellread.joined(command.cwd, path)) as handle:
            data = handle.read(FILE_MAX + 1)
    except OSError:
        if must:
            raise Unread(f"the file {path}")
        return
    if b"\0" in data[:8000]:
        return
    if len(data) > FILE_MAX:
        raise Unread(f"all of the file {path}")
    if data:
        yield path, data.decode("utf-8", "replace")


def _run(argv, cwd=None, timeout=12):
    try:
        done = sandbox.run(argv, capture_output=True, timeout=timeout, cwd=cwd or None, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Unread(f"it, {type(error).__name__}")
    if len(done.stdout) > TEXT_MAX:
        raise Unread("that much text at once")
    return done.returncode, done.stdout.decode("utf-8", "replace")


def _remote(host, line):
    code, out = _run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "--", host, line])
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


def _commits(command, made, adds):
    """What a git command puts in the history, or sends."""
    what, rest = verb(command)
    if what == "push":
        yield from _unpushed(command, rest)
        return
    for _, value in _given(rest, "F", ("--file",), "aqsvenpzio"):
        yield from _piped(command, made) if value in ghline.STDIN else _file(value, command, made)
    if what != "commit":
        return
    place = _place(command)
    everything = adds or any(re.fullmatch(r"-[a-zA-Z]*a[a-zA-Z]*|--all|--include|--only|-o|-i", word) for word in rest) or _paths(rest)
    if not command.host and place and not os.path.exists(sandbox.outside(place)):
        raise Unread(f"the repo in {place}")
    born = command.host or _git(["rev-parse", "--verify", "-q", "HEAD"], place, command.host, quiet=True)
    yield "what is about to be committed", added_lines(
        _git(["diff", "--no-color", "--no-ext-diff", "-U0", "HEAD" if everything and born else "--cached"], place, command.host))
    for add in adds:
        if verb(add)[0] in ("add", "stage"):
            yield from _new_files(add, made)


def _new_files(add, made):
    """The files git does not know yet that this git add takes in."""
    rest = verb(add)[1]
    place = _place(add)
    names = [os.path.expanduser(word) if not add.host else word for word in rest if not word.startswith("-")]
    if any("$" in name for name in names):
        raise Unread("which files it adds")
    if not names or any("{" in name for name in names):
        names = [":/"]
    force = any(re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*|--force", word) for word in rest)
    listed = _git(["ls-files", "--others", *([] if force else ["--exclude-standard"]), "-z", "--", *names], place, add.host)
    fresh = [name for name in listed.split("\0") if name]
    if len(fresh) > (NEW_FILES_MAX if not add.host else NEW_FILES_MAX // 10):
        raise Unread(f"{len(fresh)} new files at once")
    if fresh and add.host:
        yield "the new files", "\n".join(fresh)
        yield "the new files", _remote(add.host, f"{_there(place)}head -c {FILE_MAX} -- {shlex.join(fresh)}")
        return
    for name in fresh:
        yield name, name
        yield from _file(name, add._replace(cwd=place), made, must=False)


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
    shell = tools.shell(name)
    if shell:
        host = str(arguments.get("host") or "").split(".")[0].lower() if shell == "host" else ""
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

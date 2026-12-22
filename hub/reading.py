"""Whether a shell line only looks things up, and whether it brings in text from outside.

Only a turn that read something from outside is held to this (hub/outside.py). What is not on the lists here counts as a
change, so a command nobody thought of is asked about and never let through. That goes for options too: a command that
could write or run something with one has a list of those it may be given, and a word the shell still makes something of
(shellread.acts) is on none of them."""

import os
import re
import urllib.parse

from . import sensitive, shellread

FREE = set("""ls cat head tail grep egrep fgrep wc stat du df ps pgrep pidof echo pwd whoami uname which type true false [ jq cut tr nl column diff cmp comm md5sum
sha1sum sha256sum basename dirname realpath readlink id uptime free lsblk lscpu lsusb lspci tac seq strings sleep : cal nproc groups test printf break continue exit
read""".split())
AFTER_XARGS = {"grep", "egrep", "fgrep", "cat", "head", "tail", "wc", "ls", "stat", "du", "basename", "dirname", "echo", "cut", "tr", "jq"}
QUIET_ENV = re.compile(r"^(?:LANG|LC_\w+|TZ|COLUMNS|NO_COLOR|TERM|DISPLAY|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS|HYPRLAND_INSTANCE_SIGNATURE|_ZO_DOCTOR)$")
PASSING = re.compile(r"^/tmp/[\w-]{1,80}\.(?:txt|json|jsonl|csv|tsv|md|log|out|err|html|xml|png|jpe?g|webp|pdf|diff|patch)$")
PART = r"(?:\\[^/|#,\n]|[^/|#,\\\n])*"
STEP = (rf"(?:(?:(?:\d+|\$|/{PART}/)(?:,(?:\d+|\$|\+\d+|/{PART}/))?)?[ \t]*"
        r"(?:[pdq=]|s([/|#,])(?:\\(?!\1)[^\n]|(?!\1)[^\\\n])*\1(?:\\(?!\1)[^\n]|(?!\1)[^\\\n])*\1[gIp\d]*)[ \t]*(?:[;\n]|$)\s*)")
SED_LOOKS = re.compile(rf"^{STEP}+$")
AWK_ACTS = re.compile(r"[>|@]|\bsystem\b|\bgetline\b|\bclose\b")
GIT = {"status", "log", "diff", "show", "rev-parse", "ls-files", "ls-tree", "blame", "describe", "shortlog", "cat-file", "grep", "rev-list", "merge-base", "name-rev"}
GIT_RUNS = ("--output", "--open-files-in-pager", "--ext-diff", "--textconv", "--filters", "--upload-pack", "--exec", "--exec-path", "--config-env")
SHOWN = r"--(?:sort|format)=.*|--no-color|--porcelain"
GIT_LISTS = {"branch": r"-[arv]+|--all|--remotes|--show-current|--merged|--no-merged|" + SHOWN, "remote": r"-v|--verbose", "tag": SHOWN}
SYSTEMCTL = {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-timers", "list-unit-files", "show", "cat"}
CONTAINERS = {"ps", "logs", "images", "inspect", "stats", "top", "port", "version", "info"}
HYPRCTL = {"clients", "monitors", "workspaces", "activewindow", "activeworkspace", "devices", "binds", "version", "layers", "getoption", "locked", "systeminfo"}
GH = {"view", "list", "diff", "checks", "status", "item-list", "field-list"}
CURL_FLAGS = re.compile(r"^(?:-[sSfLgikIvG46]+|--(?:silent|show-error|fail|location|globoff|include|insecure|head|verbose|compressed|get|ipv4|ipv6|http1\.1|http2))$")
CURL_VALUED = {"-m", "--max-time", "--connect-timeout", "--retry", "-A", "--user-agent", "-H", "--header", "-X", "--request", "-w", "--write-out", "-o", "--output", "--url"}
CURL_SAYS = {"-A", "--user-agent", "-H", "--header"}
NOWHERE = {"/dev/null", "/dev/stderr", "/dev/stdout"}
JOINED = re.compile(r">&\s*[12-](?![\w.])")
ADDRESS_MOST, QUERY_MOST = 300, 200
FETCHES = {"curl", "wget", "lynx", "w3m", "links", "http", "https", "httpie", "xh"}
HUB_ITSELF = re.compile(r"^(?:https?://)?(?:localhost|127\.\d+\.\d+\.\d+|\[::1\]|0\.0\.0\.0)(?=[:/?\"']|$)", re.I)
URL = re.compile(r"https?://", re.I)
IN_CODE = re.compile(r"\burllib\b|\brequests\.(?:get|post)\b|\bhttpx\b|\bfetch\(", re.I)
WEB = re.compile(r"\b(?:curl|wget|lynx|w3m|links|https?|httpie|xh|gh|git|npm|pnpm|yarn|pip3?|cargo|paru|yay)\b", re.I)
PACKAGES = {"npm": {"view", "info", "show", "search", "docs"}, "pnpm": {"view", "info", "show", "search"}, "yarn": {"info"}, "pip": {"index", "search", "download"},
            "pip3": {"index", "search", "download"}, "cargo": {"search", "info"}}


def looks(command, cwd=""):
    """Whether every command in this shell line only looks something up. cwd: where it starts, when that is known."""
    text = str(command or "")
    try:
        found = shellread.read(text, cwd=cwd, sure=QUIET_ENV)
    except (shellread.Unreadable, ValueError):
        return False
    kept = NOWHERE | {"1", "2", "-"} if JOINED.search(text) else NOWHERE
    return bool(found) and all(_looks(each, kept) for each in found)


def _looks(command, kept):
    if command.root or any(not QUIET_ENV.match(name) for name, _ in command.env):
        return False
    if any(target not in kept and not _passing(target) for target, _ in command.into) \
            or any(shellread.acts(place) or re.search(r"/dev/(?:tcp|udp)", place) for place in command.reads):
        return False
    name, words = command.name, [shellread.bare(word) for word in command.words[1:]]
    if name == "{":
        return True
    if command.handed and name not in AFTER_XARGS:
        return False
    if name in FREE:
        return _counts(name, words, command.words[1:])
    if name == "export":
        return all(QUIET_ENV.match(word.partition("=")[0]) for word in words)
    own = OWN.get(name)
    return own is not None and not any(map(shellread.acts, command.words[1:])) and bool(own(words, command))


def _counts(name, words, given):
    """Whether a word the shell itself works out as a number is one: zsh runs a command written inside it."""
    if name in ("break", "continue", "exit"):
        return all(re.fullmatch(r"\d+|\$\?", word) for word in words)
    if name in ("test", "["):
        return not {"-v", "-R"} & set(words) and all(after.isdigit() for word, after in zip(words, words[1:]) if word == "-t")
    if name != "printf":
        return True
    if {"-v", "-R"} & set(words):
        return False
    shape = words[1:] if words[:1] == ["--"] else words
    only_text = shape and not shellread.acts(given[len(words) - len(shape)]) and "$" not in shape[0] \
        and not re.sub(r"%(?:%|-?\d*(?:\.\d+)?[sbqc])", "", shape[0]).count("%")
    return bool(only_text) or all(re.fullmatch(r"[-+]?[\d.]+", word) for word in shape[1:]) and "$" not in "".join(shape[:1])


def _passing(target):
    """Whether a file is one of the moment: a text or a picture right in /tmp, which nothing runs or goes by."""
    return PASSING.match(target) is not None


def _split(words, valued=()):
    """(the options, each with its value when it takes one, the other words in order)."""
    options, others, at = [], [], 0
    while at < len(words):
        word = words[at]
        if word in valued:
            options.append((word, words[at + 1] if at + 1 < len(words) else ""))
            at += 2
            continue
        if word.startswith("-") and word != "-":
            options.append((word, ""))
        else:
            others.append(word)
        at += 1
    return options, others


def _only(pattern, valued=(), most=None):
    """A command that may be given these options, and no more than so many other words."""
    allowed = re.compile(rf"^(?:{pattern})$", re.S)

    def own(words, _):
        options, others = _split(words, valued)
        return all(word in valued or allowed.match(word) for word, _ in options) and (most is None or len(others) <= most)
    return own


def _verb(allowed, before="", after=""):
    """A command whose first word says what it does, with these options before it and those after it."""
    first, later = re.compile(rf"^(?:{before})$"), re.compile(rf"^(?:{after})$", re.S)

    def own(words, _):
        words = list(words)
        while words and words[0] and first.match(words[0]):
            words.pop(0)
        return bool(words) and words[0] in allowed and all(not word.startswith("-") or later.match(word) for word in words[1:])
    return own


FIND_VALUED = {"-name", "-iname", "-path", "-ipath", "-regex", "-iregex", "-type", "-size", "-mtime", "-mmin", "-ctime", "-cmin", "-atime", "-amin", "-newer", "-newermt", "-maxdepth",
               "-mindepth", "-printf", "-user", "-group", "-perm", "-links", "-inum", "-samefile", "-regextype"}


def _sed(words, _):
    scripts, others, at = [], [], 0
    while at < len(words):
        word = words[at]
        if re.match(r"^(?:-[nErsuz]*e|--expression)$", word):
            scripts += words[at + 1:at + 2] or [""]
            at += 2
            continue
        if word.startswith("-") and not re.match(r"^(?:-[nErsuz]+|--quiet|--silent|--regexp-extended)$", word):
            return False
        if not word.startswith("-"):
            others.append(word)
        at += 1
    scripts = scripts or others[:1]
    return bool(scripts) and all(SED_LOOKS.match(script) for script in scripts)


def _awk(words, _):
    options, others = _split(words, {"-F", "-v"})
    return all(re.match(r"^-[Fv]", word) for word, _ in options) and bool(others) and not AWK_ACTS.search(others[0])


def _anybodys(command, place):
    """Whether a folder is one anybody could have filled, so that git would go by a configuration that is not his."""
    whole = os.path.normpath(shellread.joined(command.cwd, place)) + "/"
    return "$" in command.cwd or whole.startswith(("/tmp/", "/var/tmp/", "/dev/shm/"))


def _git(words, command):
    place = "."
    while words and words[0] in ("-C", "--no-pager", "-P"):
        if words[0] == "-C":
            place = os.path.join(place, *words[1:2])
        words = words[2 if words[0] == "-C" else 1:]
    if not words or _anybodys(command, place):
        return False
    name, rest = words[0], words[1:]
    options, others = [word for word in rest if word.startswith("-")], [word for word in rest if not word.startswith("-")]
    if any(re.match(r"^-[a-zA-Z]*O", word) or len(word) > 3 and any(run.startswith(word.partition("=")[0]) or word.startswith(run) for run in GIT_RUNS) for word in options):
        return False
    if name == "remote" and others:
        return rest[0] in ("get-url", "show") and not options
    if name in GIT_LISTS:
        listed = {"-l", "--list"} & set(options)
        return all(word in listed or re.match(rf"^(?:{GIT_LISTS[name]})$", word) for word in options) and bool(listed or not others)
    if name in ("stash", "worktree"):
        return rest[:1] == ["list"] or name == "stash" and rest[:1] == ["show"]
    if name == "config":
        rest = [word for word in rest if word not in ("--global", "--local", "--show-origin", "--show-scope")]
        return rest[:1] in (["--get"], ["--get-all"], ["--list"], ["-l"]) and not any(word.startswith("-") for word in rest[1:])
    if name == "ls-remote":
        return bool(others) and all(word in ("--heads", "--tags", "--symref", "-q") for word in options) and re.match(r"^[\w-]+$", others[0]) is not None
    return name in GIT


def _throwaway(words, _):
    names = [word for word in words if word != "-f"]
    return bool(names) and all(map(_passing, names))


def _scp(words, _):
    """A copy from another machine of his into a file of the moment."""
    named = [word for word in words if word not in ("-q", "-p", "-C")]
    if len(named) != 2 or named[0].startswith("-") or ":" not in named[0].split("/")[0]:
        return False
    return _passing(named[1]) and shellread.his(named[0].partition(":")[0].rpartition("@")[2])


def _adb(words, _):
    if words[:1] == ["-s"]:
        words = words[2:]
    if words[:1] in (["devices"], ["get-state"], ["version"]):
        return True
    inner = " ".join(words[1:]).split()
    if words[:1] != ["shell"] or re.search(r"[;&|<>`$(){}\n]", " ".join(words)):
        return False
    return inner[:1] == ["getprop"] or inner[:1] == ["dumpsys"] and _dumpsys(inner[1:], None)


def _dumpsys(words, _):
    return len(words) < 2 or words[0] not in ("battery", "deviceidle")


def _ping(words, _):
    options, others = _split(words, {"-c", "-W", "-w", "-i"})
    return all(re.match(r"^-(?:[cWwi][\d.]*|[46nq]+)$", word) for word, _ in options) and len(others) == 1 \
        and (shellread.his(others[0]) or re.fullmatch(r"\d+(?:\.\d+){3}", others[0]) is not None)


def _ip(words, _):
    words = [word for word in words if not re.match(r"^-(?:4|6|br|brief|c|j|o|s|d|p|json|color=\w+)$", word)]
    return not words or re.match(r"^(?:a|addr|address|r|route|l|link|n|neigh|rule|maddr)$", words[0]) is not None and (len(words) == 1 or words[1] in ("show", "list", "ls", "get"))


def _date(words, _):
    options, others = _split(words, {"-d", "--date", "-r"})
    return all(re.match(r"^(?:-[dr].*|-[uR]|-I\w*|--date|--date=.*|--utc|--iso-8601(?:=\w+)?)$", word, re.S) for word, _ in options) and all(word.startswith("+") for word in others)


def _web(words, command):
    """A fetch that sends nothing but its address."""
    if command.runs:
        return False
    at, addresses, told = 0, [], 0
    while at < len(words):
        word = words[at]
        if word in CURL_VALUED:
            value = words[at + 1] if at + 1 < len(words) else ""
            if word in ("-X", "--request") and value.upper() not in ("GET", "HEAD") or word in ("-o", "--output") and value not in ("/dev/null", "-") \
                    or word in CURL_SAYS and (value.startswith("@") or sensitive.problem(value)) or word in ("-w", "--write-out") and (value.startswith("@") or "output{" in value):
                return False
            told += len(value) if word in CURL_SAYS else 0
            if word == "--url":
                addresses.append(value)
            at += 2
            continue
        if word.startswith("-") and not CURL_FLAGS.match(word):
            return False
        if not word.startswith("-"):
            addresses.append(word)
        at += 1
    return bool(addresses) and all(address(each) for each in addresses) and told + sum(map(len, addresses)) <= ADDRESS_MOST + 100


def _wget(words, command):
    out = [at for at, word in enumerate(words) if re.match(r"^(?:-[a-zA-Z]*O|--output-d)", word)]
    if len(out) != 1:
        return False
    at, apart = out[0], words[out[0]] in ("-O", "-qO")
    if words[at + 1:at + 2] != ["-"] if apart else words[at] not in ("-O-", "-qO-", "--output-document=-"):
        return False
    rest = [word for word in words[:at] + words[at + 1 + apart:] if word not in ("-q", "--quiet", "-nv")]
    return bool(rest) and all(URL.match(word) for word in rest) and _web(rest, command)


def _gh(words, command):
    if command.runs or len(words) < 2 or sum(map(len, words)) > ADDRESS_MOST or sensitive.problem(" ".join(words)) or words[0].startswith("-"):
        return False
    if words[0] == "api":
        return "graphql" not in " ".join(words[1:]) and "://" not in " ".join(words[1:]) and all(not word.startswith("-") or word in ("--paginate", "--jq", "-q", "--slurp") for word in words[1:])
    if any("://" in word and not word.startswith("https://github.com/") or re.match(r"^(?:-R|--repo=)?[\w-]+\.[\w.-]+/[^/]+/[^/]+$", word) for word in words):
        return False
    return not {"--web", "-w"} & set(words) and (words[0] == "search" or words[1] in GH) and not words[1].startswith("-")


OWN = {
    "find": _only(r"-(?:print0?|ls|empty|prune|not|a|o|and|or|xdev|mount|L|H|P|quit|follow|readable|writable|executable|daystart|depth|true|false)", FIND_VALUED),
    "sed": _sed, "awk": _awk, "git": _git, "curl": _web, "wget": _wget, "gh": _gh, "rm": _throwaway, "scp": _scp, "adb": _adb, "getprop": lambda *_: True, "dumpsys": _dumpsys, "ip": _ip, "ping": _ping, "date": _date,
    "mktemp": _only("-d", most=0),
    "rg": lambda words, _: not any(word.startswith(("--pre", "--hostname-bin")) for word in words),
    "fd": _only(r"-[HIugsaipLF0l]+|-[HIugsaipLF0l]*[eEtdS1].*|--(?:hidden|no-ignore|glob|absolute-path|full-path|follow)|--(?:type|extension|max-depth|exclude)=.*",
                {"-e", "-E", "-t", "-d", "--type", "--extension", "--max-depth", "--exclude"}),
    "sort": _only(r"-[bdfghiMnRrsuVcCz]*(?:k[\d.,bdfgiMhnRrV]*|t.?)?|--(?:reverse|unique|numeric-sort|human-numeric-sort|version-sort|(?:key|field-separator)=.*)", {"-k", "-t"}),
    "uniq": _only(r"-[cdDiuz]+|-[fsw]\d+", {"-f", "-s", "-w"}, 1), "xxd": _only(r"-(?:[abeiupr]|ps|[clgso]\d+)", {"-l", "-c", "-g", "-s", "-o"}, 1),
    "tree": _only(r"-[adfilpsuhDCFrtLIP]+|--(?:noreport|dirsfirst|du|prune|gitignore)", {"-L", "-I", "-P"}), "file": _only(r"-[bikLs]+|--(?:brief|mime|mime-type|mime-encoding)"),
    "less": _only("-[RSNFX]+"), "more": _only("-s"), "sensors": _only("-[ujA]"), "hostname": _only("-[fsiId]", most=0), "wl-paste": _only("-[nlp]|--(?:no-newline|list-types|primary)", most=0),
    "journalctl": _only(r"-[qrefxka]*(?:[unbpotgSU].*)?|--(?:user|system|no-pager|no-hostname|reverse|disk-usage|list-boots|boot|dmesg|utc|all|quiet|catalog)"
                        r"|--(?:since|until|grep|output|unit|user-unit|identifier|priority|lines|boot)=.*",
                        {"-u", "-n", "-p", "-o", "-t", "-g", "-S", "-U", "--since", "--until", "--grep", "--output", "--unit", "--user-unit", "--identifier", "--priority", "--lines"}, 1),
    "systemctl": _verb(SYSTEMCTL, r"--(?:user|system|no-pager|full|all|plain|no-legend|failed|quiet)|-[laq]+",
                       r"-[laqrn]+\d*|-[pto]|--(?:user|no-pager|full|all|plain|no-legend|failed|quiet|value)|--(?:property|type|state|lines|output)=.*"),
    "docker": _verb(CONTAINERS, after=r"-[aqsfnl]+\d*|--(?:all|quiet|no-trunc|no-stream|follow|timestamps|size)|--(?:format|filter|tail|since|until)(?:=.*)?"),
    "hyprctl": _verb(HYPRCTL, "-j", "-j|all"), "tailscale": _verb({"status", "ip", "version", "netcheck", "whois"}, after=r"--json|--peers(?:=.*)?|--active|-4|-6"),
    "playerctl": _verb({"status", "metadata"}, "-a", "--format=.*|-f|-a"), "pactl": _verb({"list", "info", "get-default-sink", "get-default-source", "get-sink-volume", "get-sink-mute"}),
    "pacman": lambda words, _: bool(words) and re.match(r"^-(?:Q[a-z]*|S[si]+|F[lxq]*)$", words[0]) and not any(word.startswith("-") for word in words[1:]),
    "set": lambda words, _: all(re.match(r"^[-+][euo]+$|^pipefail$", word) for word in words), "command": lambda words, _: words[:1] in (["-v"], ["-V"]),
    "grim": lambda words, _: bool(words) and _passing(words[-1]) and all(re.match(r"^(?:-[cgosqtl]|[\w,. x-]+)$", word) for word in words[:-1]),
}
OWN["podman"] = OWN["docker"]


def address(url):
    """Whether opening this address tells the other side no more than which page is wanted. A long one or a key in it could
    carry away what the turn has read."""
    text = str(url or "")
    if "://" in text and not URL.match(text):
        return False
    parts = urllib.parse.urlsplit(text if "//" in text else f"//{text}")
    told = len(parts.query) + len(parts.fragment)
    return told <= QUERY_MOST and told + len(parts.path) <= ADDRESS_MOST and len(parts.hostname or "") <= 100 and not (parts.username or parts.password) \
        and not sensitive.problem(urllib.parse.unquote(text))


def brings(command):
    """Whether a shell line brings in text from outside: a page, an issue, a repository, what a service answers. The hub's own
    address is not outside. A line nobody can read here counts by the words in it."""
    text = str(command or "")
    if IN_CODE.search(text) and not (URL.search(text) and all(HUB_ITSELF.match(text[found.start():]) for found in URL.finditer(text))):
        return True
    if not WEB.search(text):
        return False
    try:
        found = shellread.read(text)
    except (shellread.Unreadable, ValueError):
        found = [shellread.Command(tuple(part.split())) for part in re.split(r"[;&|()\n`]+", text) if part.split()]
    return any(map(_brings, found))


def _brings(command):
    name, words = command.name, command.words[1:]
    plain = [word for word in words if not word.startswith("-")]
    if name in FETCHES:
        named = [word for word in plain if HUB_ITSELF.match(word) or URL.match(word) or re.match(r"^[\w-]+(?:\.[\w-]+)+(?:[:/?]|$)", word)]
        return not named or not all(HUB_ITSELF.match(word) for word in named)
    if name == "gh":
        return bool(plain) and plain[0] not in ("auth", "config", "alias")
    if name == "git":
        return "clone" in plain or bool({"fetch", "pull"} & set(plain)) and any(sign in word for word in plain for sign in ("pull/", "://", "@"))
    if name in ("paru", "yay"):
        return any(re.match(r"^-(?:S[si]|G)", word) for word in words)
    return bool(plain) and plain[0] in PACKAGES.get(name, ())

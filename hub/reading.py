"""Whether a shell line only looks things up, and whether it brings in text from outside.

Only a turn that read something from outside is held to this (hub/outside.py). What is not on the lists here counts as a
change, so a command nobody thought of is asked about and never let through."""

import re
import urllib.parse

from . import sensitive, shellread

LOOKS = set("""ls cat head tail grep egrep fgrep rg wc stat file du df ps pgrep pidof echo printf pwd whoami uname which type true false test [ jq cut tr nl column
diff cmp comm md5sum sha1sum sha256sum basename dirname realpath readlink id uptime free lsblk lscpu lsusb lspci sensors tac seq xxd strings sleep : cal nproc groups
hostname date uniq sort find fd tree sed awk git systemctl journalctl docker podman tailscale curl wget gh hyprctl export set cd read break continue exit command
mktemp mkdir rm grim scp ip ping pacman wl-paste playerctl pactl adb getprop dumpsys less more""".split())
AFTER_XARGS = {"grep", "egrep", "fgrep", "rg", "cat", "head", "tail", "wc", "ls", "stat", "file", "du", "basename", "dirname", "echo", "cut", "tr", "jq"}
QUIET_ENV = re.compile(r"^(?:LANG|LC_\w+|TZ|COLUMNS|NO_COLOR|TERM|DISPLAY|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS|HYPRLAND_INSTANCE_SIGNATURE)$")
SED_LOOKS = re.compile(r"^(?:(?:(?:\d+|\$|/[^/]*/)(?:,(?:\d+|\$|\+\d+|/[^/]*/))?)?\s*(?:[pdq=]|s([/|#,])(?:(?!\1).)*\1(?:(?!\1).)*\1[gIp\d]*)\s*(?:;|$)\s*)+$")
AWK_ACTS = re.compile(r"[>|]|\bsystem\b|\bgetline\b|\bclose\b")
GIT = {"status", "log", "diff", "show", "rev-parse", "ls-files", "ls-tree", "blame", "describe", "shortlog", "ls-remote", "cat-file", "grep", "rev-list", "merge-base", "name-rev"}
GIT_WITH = {"branch": {"-a", "-r", "-v", "-vv", "--list", "--show-current", "--all"}, "remote": {"-v", "--verbose", "get-url", "show"}, "stash": {"list", "show"},
            "worktree": {"list"}, "tag": {"-l", "--list"}, "config": {"--get", "--list", "-l", "--get-all"}}
SYSTEMCTL = {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-timers", "list-unit-files", "show", "cat"}
CONTAINERS = {"ps", "logs", "images", "inspect", "stats", "top", "port", "version", "info"}
HYPRCTL = {"clients", "monitors", "workspaces", "activewindow", "activeworkspace", "devices", "binds", "version", "layers", "getoption", "locked", "systeminfo"}
GH = {"view", "list", "diff", "checks", "status"}
WRITES = {
    "find": ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"), "sort": ("-o", "--output", "--compress-program"),
    "tree": ("-o", "--output"), "date": ("-s", "--set"), "rg": ("--pre", "--hostname-bin"), "fd": ("-x", "-X", "--exec", "--exec-batch"), "file": ("-C", "--compile"),
    "journalctl": ("--vacuum", "--rotate", "--flush", "--sync", "--relinquish", "--smart-relinquish", "--setup-keys", "--update-catalog", "--cursor-file"),
    "git": ("--output", "-O", "--open-files-in-pager", "--ext-diff", "--textconv", "--upload-pack", "--exec-path", "-c", "--config-env"),
    "sed": ("-i", "--in-place", "-f", "--file"), "awk": ("-f", "--file", "-i", "--include", "-l", "--load"),
}
CURL_FLAGS = re.compile(r"^(?:-[sSfLgikIvG46]+|--(?:silent|show-error|fail|location|globoff|include|insecure|head|verbose|compressed|get|ipv4|ipv6|http1\.1|http2))$")
CURL_VALUED = {"-m", "--max-time", "--connect-timeout", "--retry", "-A", "--user-agent", "-H", "--header", "-X", "--request", "-w", "--write-out", "-o", "--output", "--url"}
NOWHERE = {"/dev/null", "/dev/stderr", "/dev/stdout"}
JOINED = re.compile(r">&\s*[12-](?![\w.])")
SSH_RUNS = re.compile(r"proxycommand|localcommand|knownhostscommand|(?:^|\s)-F\s", re.I)
QUERY_MOST = 200
WEB = re.compile(r"\b(?:curl|wget|lynx|w3m|links|httpie|xh)\b|\bgh\s+(?:issue|pr|api|search|release|run|gist|repo)\b|\burllib\b|\brequests\.(?:get|post)\b|\bhttpx\b|\bfetch\(", re.I)
HOME = re.compile(r"https?://(?:localhost|127\.\d+\.\d+\.\d+|\[::1\]|0\.0\.0\.0)(?=[:/\s\"']|$)", re.I)
URL = re.compile(r"https?://", re.I)


def looks(command, host=""):
    """Whether every command in this shell line only looks something up."""
    text = str(command or "")
    if SSH_RUNS.search(text):
        return False
    try:
        found = shellread.read(text, host)
    except (shellread.Unreadable, ValueError):
        return False
    handed = "xargs" in text
    kept = NOWHERE | {"1", "2", "-"} if JOINED.search(text) else NOWHERE
    return bool(found) and all(_looks(each, kept) and (not handed or not each.fed or each.name in AFTER_XARGS) for each in found)


def _looks(command, kept):
    if command.root or any(not QUIET_ENV.match(name) for name, _ in command.env):
        return False
    if any(target not in kept and not _passing(target) for target, _ in command.into):
        return False
    name, words = command.name, list(command.words[1:])
    if name == "{":
        return True
    if name not in LOOKS or "/" in command.words[0] and not command.words[0].startswith(("/usr/bin/", "/bin/")):
        return False
    if any(word == flag or word.startswith(flag + "=") or not flag.startswith("--") and len(flag) == 2 and re.match(rf"^-[A-Za-z]*{flag[1]}", word) and name in ("sed", "sort", "date", "tree")
           for word in words for flag in WRITES.get(name, ())):
        return False
    own = OWN.get(name)
    return own(words, command) if own else True


def _passing(target):
    """Whether a file is one of the moment. Running what stands in it is a change of its own."""
    return target.startswith("/tmp/") and ".." not in target and "$" not in target


def _plain(words):
    return [word for word in words if not word.startswith("-")]


def _find(words, _):
    return not any(word.startswith(("-exec", "-ok", "-fprint")) for word in words)


def _sed(words, _):
    scripts = [words[at + 1] for at, word in enumerate(words[:-1]) if word in ("-e", "--expression")]
    return bool(scripts or _plain(words)) and all(SED_LOOKS.match(script) for script in scripts or _plain(words)[:1])


def _awk(words, _):
    return not any(AWK_ACTS.search(word) for word in words)


def _git(words, _):
    while words and words[0] in ("-C", "--no-pager", "-P", "--git-dir", "--work-tree"):
        words = words[2 if words[0] in ("-C", "--git-dir", "--work-tree") else 1:]
    if not words:
        return False
    if words[0] in GIT_WITH:
        return len(words) == 1 and words[0] in ("branch", "remote", "tag") or len(words) > 1 and words[1] in GIT_WITH[words[0]] and not {"-d", "-D", "-m", "--unset"} & set(words)
    return words[0] in GIT


def _all_passing(words, _):
    return bool(_plain(words)) and all(map(_passing, _plain(words)))


def _export(words, _):
    return all(not word.startswith("-") and QUIET_ENV.match(word.partition("=")[0]) for word in words)


def _scp(words, _):
    """A copy from another machine into a file of the moment."""
    named = _plain(words)
    return len(named) > 1 and _passing(named[-1]) and set(words) - set(named) <= {"-q", "-r", "-p", "-C"} and all(":" in each.split("/")[0] for each in named[:-1])


def _adb(words, _):
    if words[:1] == ["-s"]:
        words = words[2:]
    return words[:1] in (["devices"], ["get-state"], ["version"]) or words[:2] in (["shell", "getprop"], ["shell", "dumpsys"]) and not any(re.search(r"[;&|<>`$]", word) for word in words)


def _pacman(words, _):
    return bool(words) and bool(re.match(r"^-(?:Q[a-z]*|S[si]+|F[lxq]*)$", words[0])) and "--noconfirm" not in words


def _first(allowed):
    return lambda words, _: next(iter(_plain(words)), "") in allowed


def _web(words, command):
    """A fetch that sends nothing but its address."""
    if command.runs or any("$" in word or "`" in word for word in words):
        return False
    at, addresses = 0, []
    while at < len(words):
        word = words[at]
        if word in CURL_VALUED:
            value = words[at + 1] if at + 1 < len(words) else ""
            if word in ("-X", "--request") and value.upper() not in ("GET", "HEAD") or word in ("-o", "--output") and value not in ("/dev/null", "-") \
                    or word in ("-H", "--header", "-A", "--user-agent") and (value.startswith("@") or len(value) > QUERY_MOST or sensitive.problem(value)) \
                    or word in ("-w", "--write-out") and "output{" in value:
                return False
            if word == "--url":
                addresses.append(value)
            at += 2
            continue
        if word.startswith("-") and not CURL_FLAGS.match(word):
            return False
        if not word.startswith("-"):
            addresses.append(word)
        at += 1
    return bool(addresses) and all(address(each) for each in addresses)


def _wget(words, command):
    rest = [word for word in words if word not in ("-qO-", "-q", "-O-", "-O", "-", "--quiet", "--output-document=-")]
    to_screen = "-qO-" in words or "-O-" in words or "--output-document=-" in words or "-O" in words and words[words.index("-O") + 1:][:1] == ["-"]
    return to_screen and bool(rest) and not any(word.startswith("-") for word in rest) and _web(rest, command)


def _gh(words, command):
    if command.runs:
        return False
    named = _plain(words)
    if named[:1] == ["search"]:
        return True
    if named[:1] == ["api"]:
        return "graphql" not in named and all(not word.startswith("-") or word in ("--paginate", "--jq", "-q") for word in words)
    return len(named) > 1 and named[1] in GH and not {"--web", "-w"} & set(words)


OWN = {
    "find": _find, "sed": _sed, "awk": _awk, "git": _git, "systemctl": _first(SYSTEMCTL), "docker": _first(CONTAINERS), "podman": _first(CONTAINERS),
    "hyprctl": _first(HYPRCTL), "tailscale": _first({"status", "ip", "ping", "version", "netcheck", "whois"}), "curl": _web, "wget": _wget, "gh": _gh,
    "export": _export, "set": lambda words, _: all(re.match(r"^[-+][euxo]+$|^pipefail$", word) for word in words), "command": lambda words, _: words[:1] in (["-v"], ["-V"]),
    "mkdir": _all_passing, "rm": _all_passing, "mktemp": lambda words, _: not _plain(words) or _all_passing(words, _), "grim": lambda words, _: bool(_plain(words)) and _passing(_plain(words)[-1]), "scp": _scp, "adb": _adb, "pacman": _pacman,
    "ip": lambda words, _: not {"add", "del", "delete", "set", "flush", "change", "replace", "exec", "netns"} & set(words), "ping": lambda words, _: "-f" not in words,
    "playerctl": lambda words, _: _plain(words)[:1] in (["status"], ["metadata"]) or _plain(words) in (["position"], ["volume"]), "pactl": _first({"list", "info", "get-default-sink", "get-default-source", "get-sink-volume", "get-sink-mute"}),
    "wl-paste": lambda words, _: not {"-w", "--watch"} & set(words), "less": lambda words, _: not any(word.startswith("+") or word in ("-o", "-O") for word in words),
    "hostname": lambda words, _: not _plain(words), "uniq": lambda words, _: len(_plain(words)) < 2, "date": lambda words, _: all(word.startswith("+") for word in _plain(words)) or bool({"-d", "--date", "-r"} & set(words)),
}


def address(url):
    """Whether opening this address tells the other side no more than which page is wanted. A long query or a key in it could
    carry away what the turn has read."""
    text = str(url or "")
    parts = urllib.parse.urlsplit(text if "//" in text else f"//{text}")
    return len(parts.query) + len(parts.fragment) <= QUERY_MOST and len(parts.hostname or "") <= 100 and not (parts.username or parts.password) \
        and not sensitive.problem(urllib.parse.unquote(text))


def brings(command):
    """Whether a shell line brings in text from outside: a page, an issue, what a service answers. The hub's own address is not outside."""
    text = str(command or "")
    if not WEB.search(text):
        return False
    return not HOME.search(text) or bool(URL.search(HOME.sub("", text)))

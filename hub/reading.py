"""Whether a shell line only looks things up, and whether it brings in text from outside.

Only a turn that read something from outside is held to this (hub/outside.py). A line counts as a look when it is plain
(hub/plainline.py) and every command in it is on the lists here with options that only look. It is harmless when every
command in it looks or only plays, pauses or turns his media up and down, or moves the focus on his desktop: nothing that
stays, nothing sent. All the rest counts as a change: it is weighed against what he asked for, which takes a moment, and is
never let through because nobody thought of it. Each goes by the whole line, so a harmless command chained to another
is only as harmless as the other."""

import ipaddress
import os
import re
import subprocess
import urllib.parse

from . import plainline, sensitive

FREE = set("""ls cat head tail wc stat du df ps pgrep pidof echo pwd whoami uname which type true false jq cut tr nl column diff cmp comm md5sum sha1sum sha256sum
basename dirname realpath readlink id uptime free lsblk lscpu lsusb lspci tac seq strings sleep : cal nproc groups""".split())
# What he may have another program for under the same name (alias cat=bat), so only options that are harmless in both.
SHOWS = {"cat": re.compile(r"^-[AbEnstTuv]*$"),
         "ls": re.compile(r"^(?:-\w+|--(?:all|almost-all|color(?:=\w+)?|full-time|group-directories-first|human-readable|recursive|reverse|size|sort=\w+|time-style=[\w-]+))$"),
         "du": re.compile(r"^(?:-[a-zA-Z]+\d*|--(?:max-depth=\d+|human-readable|summarize|total|all|apparent-size|exclude=[\w.*-]+))$"),
         "df": re.compile(r"^(?:-\w+|--(?:human-readable|total|output(?:=[\w,]+)?|type=\w+))$"),
         "ps": re.compile(r"^(?:-\w+|--(?:sort=[\w,%+-]+|no-headers|forest|format=[\w,%=]+|(?:pid|ppid|user)(?:=[\w,]+)?))$")}
AFTER_XARGS = {"grep", "cat", "head", "tail", "wc", "ls", "stat", "du", "basename", "dirname", "echo", "cut", "jq"}
LOOSE = FREE | {"grep", "egrep", "fgrep", "rg", "sed", "sort"}
QUIET_ENV = re.compile(r"^(?:(?:LANG|LC_\w+|TZ|NO_COLOR|TERM|DISPLAY|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|HYPRLAND_INSTANCE_SIGNATURE)=[\w./:,@+-]*|COLUMNS=\d+)$", re.A)
# What may be given the words a $(...) puts out: those only print them back, so they cannot be made options that act.
SPLIT_ONLY = {"basename", "dirname", "echo"}
PASSING = re.compile(r"^/tmp/[\w-]{1,80}\.(?:txt|json|jsonl|csv|tsv|md|log|out|err|html|xml|png|jpe?g|webp|pdf|diff|patch)$")
SET = r"\[(?:\^?[\w .:;=+-]+|\[:\w+:\])\]"
PART = rf"(?:\\[^/|#,\n]|{SET}|[^/|#,\\\n\[])*"
SAID = rf"(?:\\(?!\1)[^\n]|{SET}|(?!\1)[^\\\n\[])*"
STEP = (rf"(?:(?:(?:\d+|\$|/{PART}/)(?:,(?:\d+|\$|\+\d+|/{PART}/))?)?[ \t]*"
        rf"(?:[pdq=]|s([/|#,]){SAID}\1(?:\\(?!\1)[^\n]|(?!\1)[^\\\n])*\1[gIp\d]*)[ \t]*(?:[;\n]|$)\s*)")
SED_LOOKS = re.compile(rf"^{STEP}+$")
AWK_ACTS = re.compile(r"[>|@]|system|getline|close|ARG|SYMTAB|PROCINFO|ENVIRON|inet")
GIT = {"status", "log", "diff", "show", "rev-parse", "ls-files", "ls-tree", "blame", "describe", "shortlog", "cat-file", "grep", "rev-list", "merge-base", "name-rev"}
GIT_RUNS = ("--output", "--open-files-in-pager", "--ext-diff", "--textconv", "--filters", "--upload-pack", "--exec", "--exec-path", "--config-env")
SHOWN = r"--(?:sort|format)=.*|--no-color|--porcelain"
SETS_ONLY = re.compile(r"^(?:core\.(?:repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|precomposeunicode|symlinks|autocrlf|eol|quotepath|compression|abbrev|untrackedcache|preloadindex)"
                       r"|remote\..+\.(?:url|pushurl|fetch|tagopt|prune|gh-resolved)|branch\..+\.(?:remote|merge|rebase|pushremote|description|[\w-]*merge-base[\w-]*)|user\.(?:name|email)"
                       r"|pull\.\w+|push\.\w+|fetch\.\w+|submodule\.(?:.+\.(?:url|active|branch)|active|recurse)|extensions\.(?:worktreeconfig|objectformat)|noai\.enabled)$", re.I)
GIT_S = 5
GIT_LISTS = {"branch": r"-[arv]+|--all|--remotes|--show-current|--merged|--no-merged|" + SHOWN, "remote": r"-v|--verbose", "tag": SHOWN}
SYSTEMCTL = {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-timers", "list-unit-files", "show", "cat"}
CONTAINERS = {"ps", "logs", "images", "inspect", "stats", "top", "port", "version", "info"}
HYPRCTL = {"clients", "monitors", "workspaces", "activewindow", "activeworkspace", "devices", "binds", "version", "layers", "getoption", "locked", "systeminfo"}
GH_ABOUT = {"pr", "issue", "repo", "release", "run", "workflow", "label", "project"}
GH = {"view", "list", "diff", "checks", "status", "item-list", "field-list"}
CURL_FLAGS = re.compile(r"^(?:-[sSfLgikIvG46]+|--(?:silent|show-error|fail|location|globoff|include|insecure|head|verbose|compressed|get|ipv4|ipv6|http1\.1|http2))$")
CURL_VALUED = {"-m", "--max-time", "--connect-timeout", "--retry", "-A", "--user-agent", "-H", "--header", "-X", "--request", "-w", "--write-out", "-o", "--output"}
CURL_SAYS = {"-A", "--user-agent", "-H", "--header"}
FOLDERS_MOST = 20
NOWHERE = {"/dev/null", "/dev/stderr", "/dev/stdout"}
ADDRESS_MOST, QUERY_MOST = 300, 200
NAMED = r"(?:(?<![\w./-])|(?<=/bin/))"
FETCHES = re.compile(NAMED + r"(?:curl|wget|lynx|w3m|links|https?|httpie|xh)(?=\s)")
HUB_ITSELF = re.compile(r"^(?:https?://)?(?![^/?#\s]*@)(?:localhost|127\.\d+\.\d+\.\d+|\[::1\]|0\.0\.0\.0)(?=[:/?\"']|$)", re.I)
URL = re.compile(r"https?://", re.I)
BARE_URL = re.compile(r"[\w-]+(?:\.[\w-]+)*(?::\d+)?(?:[/?#]|$)", re.A)
IN_CODE = re.compile(r"\burllib\b|\brequests\.(?:get|post)\b|\bhttpx\b|\bfetch\(", re.I)
BRINGS = re.compile(NAMED + r"(?:gh\s+(?!auth\b|config\b|alias\b|--version)[\w-]|git\s(?:[^\n;|&]*\s)?(?:clone|submodule|remote\s+update|(?:fetch|pull)\s[^\n;|&]*(?:pull/|@))\b"
                    r"|(?:npm|pnpm|yarn)\s+(?:view|info|show|search|docs)|pip3?\s+(?:index|search|download)|cargo\s+(?:search|info)|(?:paru|yay)\s+-(?:S[si]|G)|(?:dig|host|nslookup|whois|yt-dlp)\s)")


def looks(command, cwd=""):
    """Whether every command in this shell line only looks something up. cwd: where it starts, his home when that is not known."""
    try:
        return _all_look(command, [os.path.expanduser(cwd or "~")])
    except (plainline.Unplain, ValueError, OSError):
        return False


def harmless(command, cwd=""):
    """Whether every command in this shell line only looks, plays or pauses his media, sets its volume or moves the focus on
    his desktop, here or on another machine of his."""
    try:
        return _all_look(command, [os.path.expanduser(cwd or "~")], True)
    except (plainline.Unplain, ValueError, OSError):
        return False


def _all_look(text, folders, controls=False):
    """folders are all those the line may stand in by now, since a cd can fail. None on another machine."""
    found = plainline.read(text)
    for each in found:
        if each.split and re.sub(r"^/(?:usr/)?bin/", "", next((word for word in each.words if not QUIET_ENV.match(word)), "")) not in SPLIT_ONLY:
            return False
        if not all(_all_look(inner, folders, False) for inner in each.asked):
            return False
        if not all(target in NOWHERE or _passing(target) for target in each.into):
            return False
        words = list(each.words)
        while words and QUIET_ENV.match(words[0]):
            words.pop(0)
        if words[:1] == ["timeout"] and len(words) > 2 and re.fullmatch(r"\d+[smh]?", words[1]):
            words = words[2:]
        if words[:1] == ["cd"]:
            if len(words) != 2 or words[1][:1] in ("-", "+", "") or each.loose or folders is not None and not _there(folders, words[1]):
                return False
            folders = folders and list(dict.fromkeys([*folders, *(way(os.path.join(folder, words[1])) for folder in folders for way in (os.path.normpath, os.path.realpath))]))
            continue
        if not words or not _looks(words, each, folders, controls):
            return False
    return bool(found)


def _there(folders, target):
    """Whether a folder is there wherever the line may stand by now. A cd of his to one that is not can jump to another by that name."""
    return len(folders) <= FOLDERS_MOST and all(os.path.isdir(way(os.path.join(folder, target))) for folder in folders for way in (os.path.normpath, os.path.realpath))


def _looks(words, command, folders, controls=False):
    name = re.sub(r"^/(?:usr/)?bin/(?=[\w.-]+$)", "", words[0])
    words = words[1:]
    if command.loose and (name not in LOOSE or name == "sed" and any(SED_LOOKS.match(word) and re.search(r"[*?]", word) for word in words)):
        return False
    if name in FREE:
        shown = SHOWS.get(name)
        return all(not word.startswith("-") or (shown.match(word) if shown else "pager" not in word) for word in words)
    if name == "ssh":
        return folders is not None and _ssh(words, controls)
    if name in ("git", "gh") and (folders is None or not all(map(_his_repository, _places(folders, words if name == "git" else [])))):
        return False
    own = (CONTROLS.get(name) if controls else None) or OWN.get(name)
    return own is not None and bool(own(words))


def his(host):
    """Whether a machine can only be one of his own network: a name with no domain, or a private address."""
    if re.fullmatch(r"\d+(?:\.\d+){3}", host):
        try:
            return ipaddress.ip_address(host).is_private or ipaddress.ip_address(host) in ipaddress.ip_network("100.64.0.0/10")
        except ValueError:
            return False
    return re.fullmatch(r"(?!0x)[A-Za-z][A-Za-z0-9_-]{0,62}", host) is not None


def _ssh(words, controls=False):
    """A line for another machine of his, read like one of this machine. What git would go by over there cannot be seen."""
    while words and words[0].startswith("-"):
        if words[0] == "-o" and re.fullmatch(r"ConnectTimeout=\d+|BatchMode=yes", " ".join(words[1:2])):
            words = words[2:]
        elif re.fullmatch(r"-[qnT46]+|-oConnectTimeout=\d+|-oBatchMode=yes", words[0]):
            words = words[1:]
        else:
            return False
    return len(words) > 1 and "\\" not in " ".join(words[1:]) and his(words[0].rpartition("@")[2]) and not words[0].startswith("-") and _all_look(" ".join(words[1:]), None, controls)


def _xargs(words):
    while words and re.fullmatch(r"-0|-r|-[nPL]\d+|-d", words[0]):
        words = words[2 if words[0] == "-d" else 1:]
    return bool(words) and words[0] in AFTER_XARGS


def _printf(words):
    """Only %s and its like: a word that has to be a number is worked out by the shell, and zsh runs a command written in it."""
    return bool(words) and not words[0].startswith("-") and "%" not in re.sub(r"%(?:%|-?\d*(?:\.\d+)?[sbqc])", "", words[0])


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

    def own(words):
        options, others = _split(words, valued)
        return all(word in valued or allowed.match(word) for word, _ in options) and (most is None or len(others) <= most)
    return own


def _verb(allowed, before="", after=""):
    """A command whose first word says what it does, with these options before it and those after it."""
    first, later = re.compile(rf"^(?:{before})$"), re.compile(rf"^(?:{after})$", re.S)

    def own(words):
        words = list(words)
        while words and words[0] and first.match(words[0]):
            words.pop(0)
        return bool(words) and words[0] in allowed and all(not word.startswith("-") or later.match(word) for word in words[1:])
    return own


FIND_VALUED = {"-name", "-iname", "-path", "-ipath", "-regex", "-iregex", "-type", "-size", "-mtime", "-mmin", "-ctime", "-cmin", "-atime", "-amin", "-newer", "-newermt", "-maxdepth",
               "-mindepth", "-printf", "-user", "-group", "-perm", "-links", "-inum", "-samefile", "-regextype"}


def _sed(words):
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


def _awk(words):
    options, others = _split(words, {"-F", "-v"})
    return all(re.match(r"^-[Fv]", word) for word, _ in options) and bool(others) and not AWK_ACTS.search(others[0]) and "inet" not in " ".join(words)


def _places(folders, words):
    """Where git would stand, for each folder the line may be in."""
    found = list(folders)
    while words and words[0] in ("-C", "--no-pager", "-P"):
        if words[0] == "-C":
            found = [os.path.join(folder, *words[1:2]) for folder in found]
        words = words[2 if words[0] == "-C" else 1:]
    return found


def _his_repository(place):
    """Whether git can go by the settings it finds here. Those of a folder that came from somewhere else can name a program to
    run, also for a plain status. A folder with a HEAD that is not called .git may be taken for a repository though it is only
    files of one, so there it is never sure."""
    at = os.path.realpath(place)
    if (at + "/").startswith(("/tmp/", "/var/tmp/", "/dev/shm/", "/proc/")):
        return False
    while True:
        kept = os.path.join(at, ".git")
        if os.path.lexists(os.path.join(at, "HEAD")):
            return os.path.basename(at) == ".git" and _quiet(at)
        if os.path.isfile(kept):
            with open(kept) as pointer:
                return _quiet(os.path.realpath(os.path.join(at, pointer.read(4096).removeprefix("gitdir:").strip())))
        if os.path.lexists(kept):
            return os.path.isfile(os.path.join(kept, "HEAD")) and _quiet(kept)
        if at == os.path.dirname(at):
            return True
        at = os.path.dirname(at)


def _quiet(kept):
    """Whether all that a repository is set to is known to run nothing. git itself reads the settings, from the files alone."""
    folders, shared = [kept], os.path.join(kept, "commondir")
    if os.path.isfile(shared):
        with open(shared) as pointer:
            folders.append(os.path.realpath(os.path.join(kept, pointer.read(4096).strip())))
    if any(os.path.lexists(os.path.join(folder, "hooks", "post-index-change")) for folder in folders):
        return False
    for path in (os.path.join(folder, name) for folder in folders for name in ("config", "config.worktree")):
        if not os.path.lexists(path):
            continue
        read = subprocess.run(["git", "config", "--file", path, "--no-includes", "--list", "-z"], cwd="/", stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=GIT_S)
        if read.returncode or "ext::" in read.stdout.lower() or not all(SETS_ONLY.match(each.partition("\n")[0]) for each in read.stdout.split("\0") if each):
            return False
    return True


def _git(words):
    while words and words[0] in ("-C", "--no-pager", "-P"):
        words = words[2 if words[0] == "-C" else 1:]
    if not words:
        return False
    name, rest = words[0], words[1:]
    options, others = [word for word in rest if word.startswith("-")], [word for word in rest if not word.startswith("-")]
    if any(re.match(r"^-[a-zA-Z]*O", word) or len(word) > 3 and any(run.startswith(word.partition("=")[0]) or word.startswith(run) for run in GIT_RUNS) for word in options):
        return False
    if name == "remote" and others:
        return rest[0] in ("get-url", "show") and not options and all(re.match(r"^[\w-]+$", word) for word in rest[1:])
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


def _throwaway(words):
    names = [word for word in words if word != "-f"]
    return bool(names) and all(map(_passing, names))


def _scp(words):
    """A copy from another machine of his into a file of the moment."""
    named = [word for word in words if word not in ("-q", "-p", "-C")]
    if len(named) != 2 or not re.fullmatch(r"[\w@.-]+:(?!//)[\w./~-]+", named[0], re.A) or named[0].startswith("-"):
        return False
    return _passing(named[1]) and his(named[0].partition(":")[0].rpartition("@")[2])


def _adb(words):
    if words[:1] == ["-s"]:
        words = words[2:]
    if words[:1] in (["devices"], ["get-state"], ["version"]):
        return True
    inner = " ".join(words[1:]).split()
    if words[:1] != ["shell"] or not re.fullmatch(r"[\w. -]+", " ".join(words), re.A):
        return False
    return inner[:1] == ["getprop"] or inner[:1] == ["dumpsys"] and _dumpsys(inner[1:])


def _dumpsys(words):
    return all(re.fullmatch(r"[\w.]+", word) for word in words[:1]) and all(word in ("--checkin", "--proto", "--noredact") for word in words[1:]) \
        or len(words) == 2 and words[0] == "package" and re.fullmatch(r"\w+(?:\.\w+)+", words[1]) is not None


def _ping(words):
    options, others = _split(words, {"-c", "-W", "-w", "-i"})
    return all(re.match(r"^-(?:[cWwi][\d.]*|[46nq]+)$", word) for word, _ in options) and len(others) == 1 \
        and (his(others[0]) or re.fullmatch(r"\d+(?:\.\d+){3}", others[0]) is not None)


def _ip(words):
    words = [word for word in words if not re.match(r"^-(?:4|6|br|brief|c|j|o|s|d|p|json|color=\w+)$", word)]
    return not words or re.match(r"^(?:a|addr|address|r|route|l|link|n|neigh|rule|maddr)$", words[0]) is not None and (len(words) == 1 or words[1] in ("show", "list", "ls", "get"))


def _hyprctl(words, controls=False):
    """Its words go to the desktop as one line, in which a ; begins another command."""
    words = [word for word in words if word not in ("-j", "all")]
    if controls and words[:1] == ["dispatch"] and len(words) in (3, 4) and words[1] in FOCUS:
        return all(re.fullmatch(r"[\w:.+-]+", word, re.A) for word in words[2:])
    return bool(words) and words[0] in HYPRCTL and (len(words) == 1 or words[0] == "getoption" and len(words) == 2 and re.fullmatch(r"[\w:.-]+", words[1], re.A) is not None)


FOCUS = {"focuswindow", "focusmonitor", "workspace", "movefocus", "focusurgentorlast", "focuscurrentorlast"}
PLAYS = {"play", "pause", "play-pause", "stop", "next", "previous"}
PLAYER = r"[\w.,%-]+"
SINK = r"@DEFAULT_(?:SINK|SOURCE|AUDIO_SINK|AUDIO_SOURCE)@|[\w.-]+"
# What the controls may turn up or down: only what he hears, never a microphone, and never which device is the default.
OUTPUT = r"@DEFAULT_(?:AUDIO_)?SINK@"


def _player(words, controls=False):
    """playerctl: what plays and how, and with controls also play, pause, skip, volume and opening something of Spotify's."""
    words = list(words)
    while words:
        if words[0] in ("-a", "--all-players", "-s", "--no-messages"):
            words = words[1:]
        elif words[0] in ("-p", "--player", "-i", "--ignore-player") and len(words) > 1 and re.fullmatch(PLAYER, words[1], re.A):
            words = words[2:]
        elif re.fullmatch(rf"--(?:player|ignore-player)={PLAYER}", words[0], re.A):
            words = words[1:]
        else:
            break
    if not words:
        return False
    verb, rest = words[0], words[1:]
    if verb in ("status", "metadata"):
        return all(not word.startswith("-") or re.fullmatch(r"-f|--format(?:=.*)?", word, re.S) for word in rest)
    if not controls:
        return False
    if verb in PLAYS:
        return not rest
    if verb == "shuffle":
        return rest in ([], ["on"], ["off"], ["toggle"])
    if verb == "loop":
        return rest in ([], ["none"], ["track"], ["playlist"])
    if verb in ("volume", "position"):
        return len(rest) <= 1 and all(re.fullmatch(r"\d+(?:\.\d+)?[+-]?", word) for word in rest)
    return verb == "open" and len(rest) == 1 and re.fullmatch(r"spotify:[\w:]+", rest[0], re.A) is not None


def _pactl(words):
    """pactl with controls: the volume and mute of what he hears."""
    if len(words) == 3 and words[0] == "set-sink-volume":
        return re.fullmatch(OUTPUT, words[1], re.A) is not None and re.fullmatch(r"[+-]?\d+(?:\.\d+)?%?", words[2]) is not None
    if len(words) == 3 and words[0] == "set-sink-mute":
        return re.fullmatch(OUTPUT, words[1], re.A) is not None and words[2] in ("0", "1", "toggle", "true", "false", "yes", "no")
    return bool(OWN["pactl"](words))


def _wpctl(words):
    """wpctl: what plays, and with controls the volume and mute of what he hears."""
    if words[:1] == ["status"] and all(word in ("-k", "--nick", "-n", "--name") for word in words[1:]):
        return True
    if len(words) == 2 and words[0] == "get-volume":
        return re.fullmatch(SINK, words[1], re.A) is not None
    if len(words) in (3, 5) and words[0] == "set-volume":
        limit = words[3:] == [] or words[3] in ("-l", "--limit") and re.fullmatch(r"\d+(?:\.\d+)?", words[4]) is not None
        return limit and re.fullmatch(OUTPUT, words[1], re.A) is not None and re.fullmatch(r"\d+(?:\.\d+)?%?[+-]?", words[2]) is not None
    if len(words) == 3 and words[0] == "set-mute":
        return re.fullmatch(OUTPUT, words[1], re.A) is not None and words[2] in ("0", "1", "toggle")
    return False


def _date(words):
    options, others = _split(words, {"-d", "--date", "-r"})
    return all(re.match(r"^(?:-[dr].*|-[uR]|-I\w*|--date|--date=.*|--utc|--iso-8601(?:=\w+)?)$", word, re.S) for word, _ in options) and all(word.startswith("+") for word in others)


def _web(words):
    """A fetch that sends nothing but its address."""
    at, addresses, told = 0, [], 0
    while at < len(words):
        word = words[at]
        if word in CURL_VALUED:
            value = words[at + 1] if at + 1 < len(words) else ""
            if word in ("-X", "--request") and value.upper() not in ("GET", "HEAD") or word in ("-o", "--output") and value not in ("/dev/null", "-") \
                    or word in CURL_SAYS and (value.startswith("@") or sensitive.problem(value)) or word in ("-w", "--write-out") and (value.startswith("@") or "output{" in value):
                return False
            told += len(value) if word in CURL_SAYS else 0
            at += 2
            continue
        if word.startswith("-") and not CURL_FLAGS.match(word):
            return False
        if not word.startswith("-"):
            addresses.append(word)
        at += 1
    return bool(addresses) and all(address(each) for each in addresses) and told + sum(map(len, addresses)) <= ADDRESS_MOST + 100


def _wget(words):
    out = [at for at, word in enumerate(words) if re.match(r"^(?:-[a-zA-Z]*O|--output-d)", word)]
    if len(out) != 1:
        return False
    at, apart = out[0], words[out[0]] in ("-O", "-qO")
    if words[at + 1:at + 2] != ["-"] if apart else words[at] not in ("-O-", "-qO-", "--output-document=-"):
        return False
    rest = [word for word in words[:at] + words[at + 1 + apart:] if word not in ("-q", "--quiet", "-nv")]
    return bool(rest) and all(URL.match(word) for word in rest) and _web(rest)


def _gh(words):
    if len(words) < 2 or sum(map(len, words)) > ADDRESS_MOST or sensitive.problem(" ".join(words)) or words[0].startswith("-"):
        return False
    if words[0] == "api":
        return "graphql" not in " ".join(words[1:]) and "://" not in " ".join(words[1:]) and all(not word.startswith("-") or word in ("--paginate", "--jq", "-q", "--slurp") for word in words[1:])
    if any(not word.startswith("https://github.com/") and (word.count("/") > 1 or "://" in word or re.match(r"[^\s/]*@", word) or word.startswith("-R=")) for word in words):
        return False
    return not {"--web", "-w"} & set(words) and (words[0] == "search" or words[0] in GH_ABOUT and words[1] in GH) and not words[1].startswith("-")


GREP = _only(r"-[A-PR-Za-z]*\d*|--(?:include|exclude|exclude-dir|color|colour|count|line-number|ignore-case|recursive|only-matching|files-with-matches|files-without-match|after-context"
             r"|before-context|context|max-count|no-filename|with-filename|perl-regexp|extended-regexp|fixed-strings|invert-match|word-regexp|text|null|line-buffered|regexp|no-messages|quiet)(?:=.*)?",
             {"-e", "-A", "-B", "-C", "-m"})

OWN = {
    "xargs": _xargs, "printf": _printf, "exit": lambda words: len(words) < 2 and all(re.fullmatch(r"\d+", word) for word in words),
    "grep": GREP, "egrep": GREP, "fgrep": GREP,
    "find": _only(r"-(?:print0?|ls|empty|prune|not|a|o|and|or|xdev|mount|L|H|P|quit|follow|readable|writable|executable|daystart|depth|true|false)", FIND_VALUED),
    "sed": _sed, "awk": _awk, "git": _git, "curl": _web, "wget": _wget, "gh": _gh, "rm": _throwaway, "scp": _scp, "adb": _adb, "getprop": lambda words: True, "dumpsys": _dumpsys, "ip": _ip, "ping": _ping, "date": _date,
    "mktemp": _only("-d", most=0),
    "rg": lambda words: not any(word.startswith(("--pre", "--hostname-bin")) for word in words),
    "fd": _only(r"-[HIugsaipLF0l]+|-[HIugsaipLF0l]*[eEtdS1].*|--(?:hidden|no-ignore|glob|absolute-path|full-path|follow)|--(?:type|extension|max-depth|exclude)=.*",
                {"-e", "-E", "-t", "-d", "--type", "--extension", "--max-depth", "--exclude"}),
    "sort": _only(r"-[bdfghiMnRrsuVcCz]*(?:k[\d.,bdfgiMhnRrV]*|t.?)?|--(?:reverse|unique|numeric-sort|human-numeric-sort|version-sort|(?:key|field-separator)=.*)", {"-k", "-t"}),
    "uniq": _only(r"-[cdDiuz]+|-[fsw]\d+", {"-f", "-s", "-w"}, 1), "xxd": _only(r"-(?:[abeiupr]|ps|[clgso]\d+)", {"-l", "-c", "-g", "-s", "-o"}, 1),
    "tree": _only(r"-[adfilpsuhDCFrtLIP]+|--(?:noreport|dirsfirst|du|prune|gitignore)", {"-L", "-I", "-P"}), "file": _only(r"-[bikLs]+|--(?:brief|mime|mime-type|mime-encoding)"),
    "sensors": _only("-[ujA]"), "hostname": _only("-[fsiId]", most=0), "wl-paste": _only("-[nlp]|--(?:no-newline|list-types|primary)", most=0),
    "journalctl": _only(r"-[qrefxka]*(?:[unbpotgSU].*)?|--(?:user|system|no-pager|no-hostname|reverse|disk-usage|list-boots|boot|dmesg|utc|all|quiet|catalog)"
                        r"|--(?:since|until|grep|output|unit|user-unit|identifier|priority|lines|boot)=.*",
                        {"-u", "-n", "-p", "-o", "-t", "-g", "-S", "-U", "--since", "--until", "--grep", "--output", "--unit", "--user-unit", "--identifier", "--priority", "--lines"}, 1),
    "systemctl": _verb(SYSTEMCTL, r"--(?:user|system|no-pager|full|all|plain|no-legend|failed|quiet)|-[laq]+",
                       r"-[laqrn]+\d*|-[pto]|--(?:user|no-pager|full|all|plain|no-legend|failed|quiet|value)|--(?:property|type|state|lines|output)=.*"),
    "docker": _verb(CONTAINERS, after=r"-[aqsfnl]+\d*|--(?:all|quiet|no-trunc|no-stream|follow|timestamps|size)|--(?:format|filter|tail|since|until)(?:=.*)?"),
    "hyprctl": _hyprctl, "tailscale": _verb({"status", "ip", "version", "netcheck", "whois"}, after=r"--json|--peers(?:=.*)?|--active|-4|-6"),
    "playerctl": _player, "export": lambda words: bool(words) and all(QUIET_ENV.match(word) for word in words),
    "wpctl": lambda words: bool(words) and words[0] in ("status", "get-volume") and _wpctl(words), "pactl": _verb({"list", "info", "get-default-sink", "get-default-source", "get-sink-volume", "get-sink-mute"}),
    "pacman": lambda words: bool(words) and re.match(r"^-(?:Q[a-z]*|S[si]+|F[lxq]*)$", words[0]) and not any(word.startswith("-") for word in words[1:]),
    "command": lambda words: words[:1] in (["-v"], ["-V"]),
    "grim": lambda words: bool(words) and (_passing(words[-1]) or words[-1] == "-") and all(re.match(r"^(?:-[cgosqtl]|[\w,. x-]+)$", word) for word in words[:-1]),
}
OWN["podman"] = OWN["docker"]
# What may also run in a harmless line: what plays, how loud, and where the focus is.
CONTROLS = {"playerctl": lambda words: _player(words, True), "pactl": _pactl, "wpctl": _wpctl, "hyprctl": lambda words: _hyprctl(words, True)}


def address(url):
    """Whether opening this address tells the other side no more than which page is wanted. A long one or a key in it could
    carry away what the turn has read."""
    text = str(url or "")
    if not URL.match(text) and not BARE_URL.match(text) or "\\" in text:
        return False
    parts = urllib.parse.urlsplit(text if "//" in text else f"//{text}")
    told = len(parts.query) + len(parts.fragment)
    return told <= QUERY_MOST and told + len(parts.path) <= ADDRESS_MOST and len(parts.hostname or "") <= 100 and not (parts.username or parts.password) \
        and not sensitive.problem(urllib.parse.unquote(text))


# What a page may hold and still reach nobody: these tags, with no address in them.
REACHES_OUT = re.compile(r"//|\\|&(?!(?:amp|lt|gt|quot|nbsp|middot|times|deg|hellip|euro|pound|copy);|\s)|<\s*/?(?!(?:html|head|body|style|title|div|span|p|h[1-6]|ul|ol|li|dl|dt|dd|table|thead|tbody|tfoot|tr|td|th|caption"
                         r"|b|i|em|strong|small|mark|s|u|sub|sup|br|hr|pre|code|kbd|section|article|header|footer|main|figure|figcaption|time|blockquote|svg|g|path|circle|ellipse|rect|line|polyline|polygon|text|tspan|defs"
                         r"|lineargradient|radialgradient|stop)[\s/>])[a-z!?]|\b(?:src|srcset|href|poster|background|action|formaction|data|ping|content|http-equiv)\s*=|\bon[a-z]+\s*=|script:|https?:|ftp:|wss?:"
                         r"|@import|url|image-set|image\(|cross-fade|\bsrc\(", re.I)


def reaches_out(html):
    """Whether a page has a script or an address in it, by which it could send away what the turn has read."""
    return REACHES_OUT.search(str(html or "")) is not None


MARKUP = re.compile(r"<\s*[a-z!?/]", re.I)


def texts(given):
    """Every text in a value, however deep."""
    if isinstance(given, str):
        yield given
    elif isinstance(given, (list, tuple)):
        for each in given:
            yield from texts(each)
    elif isinstance(given, dict):
        for each in given.values():
            yield from texts(each)


def marked_up(given):
    """Whether a text in this value holds markup with an address or a script in it."""
    return any(MARKUP.search(text) and reaches_out(text) for text in texts(given))


def brings(command):
    """Whether a shell line brings in text from outside: a page, an issue, a repository, what a service answers. The hub's own
    address is not outside. This goes by the words in the line, so one that only names an address counts too."""
    text = str(command or "")
    pages = [found.start() for found in URL.finditer(text)]
    if any(not HUB_ITSELF.match(text[at:]) for at in pages) or IN_CODE.search(text) and not pages:
        return True
    for found in FETCHES.finditer(text):
        named = re.split(r"[\n;|]|&&", text[found.end():], maxsplit=1)[0].split()
        named = [word.strip("\"'") for word in named]
        if "$" in "".join(named) or not any(HUB_ITSELF.match(word) for word in named) \
                or any(re.match(r"^[\w-]+(?:\.[\w-]+)+(?:[:/?]|$)", word) and not HUB_ITSELF.match(word) for word in named):
            return True
    return BRINGS.search(text) is not None

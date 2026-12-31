"""The actions that need his yes, found in a tool call: a command as root, a merge, and deleting a T3
project, thread or worktree.

found() takes the tool call as it is about to run and returns one Action for each such thing in it, also
when the shell hides it in ssh or sh -c (hub/shellread.py). It names what would happen exactly enough to
compare with his own words or with the card he said yes to (hub/approval.py). Something that clearly is
one of these but does not say which, such as `gh pr merge $N`, raises Unclear with what to write instead.
"""

import json
import os
import re
import shlex
import subprocess
from typing import NamedTuple

from . import ghline, sandbox, shellread, tools

T3 = re.compile(r"^mcp__t3-(.+?)__(\w+)$")
T3_DELETE = re.compile(r"^(?:t3_)?(?:(project|thread|worktree)s?_(?:delete|remove)|(?:delete|remove)_(project|thread|worktree)s?)$")
T3_WORD = re.compile(r"t3_\w*(?:delete|remove)\w*|\b(?:project|thread|worktree)\.(?:delete|remove)\b")
T3_MERGE = "pull_request_merge"
MERGE_LABEL = "automerge"
GRAPHQL_MERGE = re.compile(r"\b(?:mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest)\b")
API_MERGE = re.compile(r"repos/([^/\s'\"]+/[^/\s'\"]+)/(?:pulls/([^/\s'\"]+)/merge|merges)\b")
API_LABEL = re.compile(r"repos/([^/\s'\"]+/[^/\s'\"]+)/(?:issues|pulls)/([^/\s'\"]+)(?:/labels)?\b")
API_WORDS = re.compile(r"/(?:issues|pulls)/[^/\s'\"]+/(?!labels)\w")
FILE_TOOLS = {"rm", "rmdir", "mv", "cp", "chown", "chmod", "chgrp", "tee", "ln", "touch", "install", "dd", "sh", "bash", "zsh", "python", "python3", "truncate",
              "shred", "mkdir", "tar", "unzip", "rsync", "make", "sed", "chattr", "setfacl"}
READ_MAX = 1 << 18
NAMED_HERE = re.compile(r"(?:^|[;&|\n])\s*GH_REPO=[\w./-]+\s+gh\b")
PR_VERBS = {"", *"checkout checks close co comment create diff edit help list lock ls merge new ready reopen revert review status unlock update-branch view".split()}
ISSUE_VERBS = {"", *"artifact close comment create delete develop edit help list lock ls new pin reopen status transfer unlock unpin view".split()}
MERGES = re.compile(r"\bpr\s+(?:-\S+\s+)*merge\b|\bautomerge\b", re.I)
# Several words a name stood for: A="12 --add-label bug"; gh pr edit $A
PACKED = re.compile(r"^(?:#?\d+|--?[\w-]+|https://\S+)\s+(?:--?\w|#?\d+\s|\S+$)")
FILLED_IN = re.compile(r"[$`{}]")
MODE = re.compile(r"^\d+$")
PULL_URL = re.compile(r"github\.com/([^/\s]+/[^/\s]+)/pull/(\d+)")
SLUG = re.compile(r"^[\w.-]+/[\w.-]+$")
WORKTREES = re.compile(r"/\.t3/(worktrees|projects)(?:/|$)")
OWN_ANSWER = re.compile(r"/v1/questions/[^/\s'\"]+/answer|/v1/chat\b(?!/completions)|\bhub[./]deviceask\b")
COMPLETIONS = re.compile(r"/v1/chat/completions")
HUB = re.compile(r":8755\b|diablo|\$", re.I)
AS_ROOT = re.compile(r"\b(?:sudo\w*|doas|pkexec|run0|su|systemd-run|machinectl)\b|\broot@")
READERS = {"grep", "rg", "egrep", "fgrep", "ag", "echo", "printf", "cat", "sed", "awk", "head", "tail", "less", "man", "git"}


class Action(NamedTuple):
    """kind is root, merge or delete. For root, what is the command and where the machine ("" is this one).
    For a merge, what is the number and where is owner/name. For a delete, what is the id or the path,
    where the T3 machine, and thing the project, thread or worktree. folder is where a root command runs, when
    it names something in it."""

    kind: str
    what: str
    where: str = ""
    thing: str = ""
    title: str = ""
    words: tuple = ()
    folder: str = ""

    @property
    def key(self):
        return json.dumps([self.kind, self.thing, self.where.lower(), " ".join(self.what.split()), self.folder])


class Unclear(ValueError):
    """A risky action whose target cannot be told. rule says which rule, the text what to write instead."""

    def __init__(self, rule, text):
        super().__init__(text)
        self.rule = rule


def found(name, arguments, cwd=""):
    """Every risky Action in one tool call, in order and without repeats."""
    arguments = arguments if isinstance(arguments, dict) else {}
    shell = tools.shell(name)
    tool = T3.match(str(name or ""))
    if tool:
        out = in_t3(tool[1], tool[2], arguments)
    elif shell:
        host = str(arguments.get("host") or "").split(".")[0].lower() if shell == "host" else ""
        out = in_shell(str(arguments.get("command") or ""), host, "" if host else str(cwd or ""))
    else:
        out = []
    return list(dict.fromkeys(out))


def in_t3(env, tool, arguments):
    deleted = T3_DELETE.match(tool)
    if deleted:
        thing = deleted[1] or deleted[2]
        key = next((key for key in (f"{thing}Id", "threadId", "projectId", "worktreePath", "path", "id") if arguments.get(key)), None)
        if key is None:
            raise Unclear("delete", f"name the {thing} by its id")
        return [Action("delete", str(arguments[key]), env, thing)]
    if tool == T3_MERGE:
        return [merge(arguments.get("repository"), arguments.get("number"), "give repository (owner/name) and number")]
    if tool == "pull_request_create" and MERGE_LABEL in str(arguments.get("labels") or "").lower():
        raise Unclear("merge", f"open it without the {MERGE_LABEL} label; merging it is a step of its own")
    if tool == "pull_request_update" and MERGE_LABEL in str(arguments.get("addLabels") or "").lower():
        return [merge(arguments.get("repository"), arguments.get("number"), "give repository (owner/name) and number")]
    return []


def merge(repo, number, instead):
    repo, number = str(repo or "").strip().lower().removesuffix(".git"), str(number or "").lstrip("#")
    if not SLUG.match(repo) or not number.isdigit():
        raise Unclear("merge", instead)
    return Action("merge", str(int(number)), repo)


def in_shell(text, host="", cwd=""):
    out = []
    commands = shellread.read(text, host, cwd)
    if any(command.name == "gh" and "graphql" in command.words for command in commands) and any(
            GRAPHQL_MERGE.search(" ".join((*command.words, command.stdin))) for command in commands if command.name not in READERS or command.into):
        raise Unclear("merge", "write it as gh pr merge <number> -R owner/name")
    loose = "GH_REPO" in NAMED_HERE.sub(" ", text)
    wrote = {shellread.joined(command.cwd, name): " ".join((*command.words, command.stdin, *command.runs)) for command in commands for name, _ in command.into}
    for command in commands:
        out += in_command(command, loose, wrote, text)
    return out


def line_of(arguments):
    """The whole command line of a shell call and the machine it is given to, "" for this one."""
    from . import fleet

    host = str(arguments.get("host") or "").split(".")[0].lower()
    return str(arguments.get("command") or "").replace("\r\n", "\n").strip(), "" if host in {name.lower() for name in fleet.LOCAL} else host


def speaks_for_him(name, words, line):
    """Whether this command talks to the hub as if it were him: his answer to a question, or a line in the
    chat. Other model servers have a chat completions path too, so that one counts only at the hub."""
    if name in READERS or name == "gh" and words[1:2] != ["api"]:
        return False
    if OWN_ANSWER.search(line):
        return True
    own = os.environ.get("DIABLO_HUB_URL", "").partition("://")[2].rstrip("/")
    return bool(COMPLETIONS.search(line) and (HUB.search(line) or own and own in line))


def in_command(command, loose=False, wrote=None, text=""):
    out = []
    if command.words and command.words[0].startswith("$") and MERGES.search(text):
        raise Unclear("merge", "write the gh line itself instead of a name for it")
    if command.root:
        fed = ("<", *filter(None, (command.stdin or command.fed, *command.reads))) if command.stdin or command.fed or command.reads else ()
        words = (*command.under, *command.words, *fed)
        folder = command.cwd or "the folder it starts in" if names_here(command) else ""
        out.append(Action("root", shlex.join(words), command.host, words=words, folder=folder))
    name, words = command.name, list(command.words)
    line = " ".join(words)
    if name == "gh":
        out += in_gh(command, words[1:], loose, wrote, text)
    elif name not in READERS and "github.com" in line:
        out += by_api(command, line + " " + command.stdin)
    if name not in READERS and T3_WORD.search(line):
        raise Unclear("delete", "use the T3 tool itself, so it is clear what goes")
    if name not in READERS and "pull_request_merge" in line:
        raise Unclear("merge", "use gh pr merge with the number and -R owner/name")
    if speaks_for_him(name, words, "\n".join(filter(None, (line, command.stdin)))):
        raise Unclear("answer", "only he answers a question or speaks in his own name; wait for his answer")
    if name.startswith("t3") and len(words) > 1:
        thing = next((word.rstrip("s") for word in words if word.rstrip("s") in ("project", "thread", "worktree")), "")
        if thing and any(word in ("delete", "remove", "rm") for word in words):
            out.append(Action("delete", words[-1], command.host, thing))
    out += deleted_paths(command, name, words)
    return out


def names_here(command):
    """Whether a command names a file by where it stands, so the folder it runs in is part of what it does."""
    given = [word for word in command.words[1:] if not word.startswith(("-", "/", "~", "$"))]
    if command.name in FILE_TOOLS:
        return any(not MODE.match(word) for word in given[command.name in ("chown", "chgrp", "chmod"):])
    return command.words[0].startswith(("./", "../")) or any("/" in word and "://" not in word and not word.startswith("@") and " " not in word for word in given)


def labels(line):
    """Every label a gh command gives."""
    return [label.strip() for name, value in line.options if name in ("--add-label", "--label", "-l") for label in value.lower().split(",")]


def hidden(word, command, text):
    """Whether a line holds this word somewhere else than in this command."""
    return text.lower().count(word) > " ".join((*command.words, "" if "xargs" in text else command.stdin)).lower().count(word)


def in_gh(command, words, loose=False, wrote=None, text=""):
    if ghline.read(words)[:2] in (("pr", "edit"), ("issue", "edit"), ("pr", "merge")):
        words = [part for word in words for part in (word.split() if PACKED.match(word) else [word])]
    line = ghline.read(words)
    given, sets = command.fed or command.reads or "xargs" in text and command.stdin, line.verb in ("create", "new", "edit")
    known = PR_VERBS if line.group == "pr" else ISSUE_VERBS if line.group == "issue" else None
    if "$" in line.group + line.verb or known and line.verb not in known or given and (not line.group or known and not line.verb) \
            or sets and (any(FILLED_IN.search(label) for label in labels(line)) or given and (MERGE_LABEL in labels(line) or "" in labels(line))):
        raise Unclear("merge", "write out what gh is to do, to which number, and every label in the line itself, so it can be read first")
    held = MERGE_LABEL if line.verb == "edit" else "/merge" if line.group == "api" and line.asks != "GET" else ""
    if held and hidden(held, command, text) and any("$" in word or given for word in line.rest or ("",)):
        raise Unclear("merge", "write it as gh pr merge <number> -R owner/name")
    if line.group == "api":
        text = " ".join((*words, command.stdin))
        if "graphql" in line.rest or API_LABEL.search(text) and not API_WORDS.search(text):
            text = " ".join((text, *in_files(command, line, wrote or {})))
        return by_api(command, text, line.asks)
    if line.group == "alias" and (line.verb == "import" or line.verb == "set" and "-" in line.rest):
        raise Unclear("merge", "set one alias at a time: gh alias set <name> '<what it runs>'")
    if line.alias:
        return in_shell(line.alias, command.host, command.cwd)
    repo = line.last("-R", "--repo") or dict(command.env).get("GH_REPO", "")
    labelled = MERGE_LABEL in labels(line)
    if line.has("--disable-auto") or line.has("--help", "-h") or (line.group, line.verb) != ("pr", "merge") and not labelled:
        return []
    if labelled and line.verb in ("create", "new"):
        raise Unclear("merge", f"open it without the {MERGE_LABEL} label; merging it is a step of its own, gh pr merge <number> -R owner/name")
    if line.verb not in ("merge", "edit"):
        return []
    links = [link for link in map(PULL_URL.search, line.rest) if link]
    if line.verb == "merge":
        links = links[:1]
    if len(links) == len(line.rest) or links and line.verb == "merge":
        return [merge(link[1], link[2], "") for link in links]
    if loose and not line.last("-R", "--repo"):
        raise Unclear("merge", "write it as gh pr merge <number> -R owner/name")
    where, how = repo or origin(command), "write it as gh pr merge <number> -R owner/name"
    if line.verb == "merge":
        return [merge(where, next((word.lstrip("#") for word in line.rest if word.lstrip("#").isdigit()), ""), how)]
    return [merge(link[1], link[2], how) if (link := PULL_URL.search(word)) else merge(where, word, how) for word in line.rest or ("",)]


def in_files(command, line, wrote):
    """What the files hold that `gh api` is told to send. wrote is what this same line puts in a file first."""
    given = [value if name == "--input" else value.partition("=")[2][1:] for name, value in line.options
             if name == "--input" or name in ("-F", "--field") and value.partition("=")[2].startswith("@")]
    for run in command.runs:
        for each in shellread.read(run, command.host, command.cwd):
            given += [*each.reads, *(word for word in each.words[1:] if each.name in ("cat", "head", "tail") and not word.startswith("-") and not word.isdigit())]
    if any(path in ghline.STDIN for path in given):
        yield command.fed
        given += [*command.reads, *(word for word in command.fed.split() if "/" in word or "." in word)]
    sure = {path for path in given if path not in command.fed.split()}
    for path in given:
        if path in ghline.STDIN:
            continue
        if (put := wrote.get(shellread.joined(command.cwd, path))) is not None:
            yield put
            continue
        try:
            if command.host or "$" in path:
                raise OSError(path)
            with sandbox.opened(shellread.joined(command.cwd, path)) as handle:
                yield handle.read(READ_MAX).decode(errors="replace")
        except OSError:
            if path in sure:
                raise Unclear("merge", "write what is sent in the line itself, so it can be read first")


def by_api(command, text, asks=""):
    if GRAPHQL_MERGE.search(text):
        raise Unclear("merge", "write it as gh pr merge <number> -R owner/name")
    asked = API_MERGE.search(text) or MERGE_LABEL in text.lower() and API_LABEL.search(text)
    if not asked:
        return []
    if not asked[2]:
        raise Unclear("merge", "merge through a pull request: gh pr merge <number> -R owner/name")
    if asks == "GET" or asks == "DELETE" and not API_MERGE.search(text) or not asks and re.search(r"(?:-X|--method|--request)[ =]?GET\b", text):
        return []
    repo = asked[1]
    if repo.startswith(("{", ":")):
        repo = origin(command)
    return [merge(repo, asked[2], "write it as gh pr merge <number> -R owner/name")]


def origin(command):
    """owner/name of the checkout the command runs in, when that is on this machine."""
    if command.host or "$" in command.cwd:
        return ""
    try:
        done = sandbox.run(["git", "-C", command.cwd or ".", "remote", "get-url", "origin"], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    match = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?\s*$", done.stdout)
    return match[1] if match else ""


def whole(path):
    """Whether a path is a T3 worktree, a project folder or one of the folders that hold them, not a file inside one."""
    at = WORKTREES.search(path)
    if not at:
        return path.endswith("/.t3")
    inside = [part for part in path[at.end():].split("/") if part]
    return len(inside) <= (2 if at[1] == "worktrees" else 1)


def deleted_paths(command, name, words):
    if name == "git" and "worktree" in words and "remove" in words[words.index("worktree"):]:
        given = shellread._option(words, ("-C",))
        paths, base = [word for word in words[words.index("remove") + 1:] if not word.startswith("-")], given or command.cwd
    elif name in ("rm", "rmdir", "trash", "trash-put", "gio"):
        paths, base = [word for word in words[1:] if not word.startswith("-")], command.cwd
    elif name == "find" and ("-delete" in words or "rm" in words):
        paths, base = words[1:2], command.cwd
    else:
        return []
    out = []
    for path in paths:
        full = path.replace("${HOME}", "~").replace("$HOME", "~")
        full = "/home" + full if full.startswith("~") and command.host else shellread.joined(base, full)
        full = full.rstrip("/")
        if whole(full) or whole(os.path.expanduser(full)):
            thing = "worktree" if "/worktrees" in full else "project"
            home = os.path.expanduser("~")
            shown = "~" + full[len(home):] if full.startswith(home + "/") else full.replace("/home~", "~", 1)
            out.append(Action("delete", shown, command.host, thing, title=os.path.basename(full)))
    return out

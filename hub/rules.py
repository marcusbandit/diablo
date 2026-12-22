"""The rules that hold by themselves, whatever the model remembers: one PreToolUse layer for them all.

The charter asks for manners; these are the few things a session of the hub must not be able to forget.
lockguard.hook_settings() puts entries() behind the lock guard in every claude session, of both voices,
resumed ones too, and hub/agent.py asks refusal() for the API brains. T3 threads run outside the hub and
are not bound by any of it.

    root       a command as root on any machine needs his yes to that command        hub/risky.py
    merge      merging a pull request needs his yes, or his standing yes for the repo
    delete     deleting a T3 project, thread or worktree needs his yes
    private    his private details never go into a repo, an issue or a pull request  hub/private.py
    background a command still running after 30 seconds goes to the background       footprint.environment
               (the CLI does that itself; here only one that starts with sleep is made to count)
    full send  every brief that starts a T3 thread starts with "Full send."             hub/fullsend.py

A yes comes from the hub's records and covers one action once (hub/approval.py). The first four refuse
when they cannot decide: a crash, a command that cannot be read or a file that cannot be opened all end
in a refusal that says so. The last two only ever let the call through.

A plain command costs one sh that looks for a telling word (hub/rules.sh). Only a match starts Python. A further hook
for the same layer, such as one for mail, adds its entry in lockguard.hook_settings() too.

Each time a rule fires it is written to rules.jsonl beside the lock guard's log: which rule, what it did
and the kind of thing, never the command, the text or the detail itself.
"""

import json
import os
import re
import shlex
import sys
import time
from pathlib import Path

from . import lockguard

LOG = "rules.jsonl"
LOG_BYTES = 512 * 1024
T3_MATCHER = (r"mcp__t3-.*__(\w*(delete|remove|merge)\w*|pull_request_(create|update|respond|review)"
              r"|write_pull_request_guides|create_issue|comment_on_issue|t3_thread_launch|delegate_task|create_threads)")
PRIVATE_T3 = re.compile(r"^mcp__t3-.+__(?:pull_request_(?:create|update|respond|review|merge)|write_pull_request_guides|create_issue|comment_on_issue)$")
RISKY = re.compile(r"\b(?:sudo\w*|doas|pkexec|run0|machinectl|systemd-run|su|root|merge\w*|automerge|worktrees?|gh|commit|push|git (?:am|tag)|t3_\w+|t3 \w+|(?:project|thread|worktree)\.(?:delete|remove))\b|\.t3\b|github\.com|v1/questions|v1/chat")
CRASHED = ("refused: the check for root, merges, deletes and private details {what}, so this did not run. "
           "Tell him in a line that the hub's rule check is broken; do not try another way around it.")

ASK = {
    "root": ("refused: this runs as root{on}, and he has not said yes to exactly this command{why}. Ask him in plain words: call ask_user with "
             "question and command, this whole line as you will run it{field}, with no options, and end your turn with the question in one "
             "ordinary sentence. Run it unchanged once he says yes; one yes covers one run."),
    "merge": ("refused: merging {repo}#{number} needs his yes, and he has not given it. Ask him with ask_user, with an approval of kind "
              "merge_pr, target {repo} and a field Pull request with #{number}. One yes covers one merge, unless he answers always."),
    "delete": ("refused: deleting this T3 {thing} needs his yes, and he has not given it. Ask him with ask_user, with an approval whose "
               "fields hold {shown} with its title, and Delete with exactly {what}. One yes covers one delete."),
}
UNCLEAR = {
    "root": "refused: this would run as root and it is not clear what. {instead}.",
    "merge": "refused: this merges a pull request and it is not clear which one, so no yes can cover it: {instead}.",
    "delete": "refused: this deletes a T3 project, thread or worktree and it is not clear which one: {instead}.",
    "answer": "refused: {instead}.",
}
PRIVATE = ("refused: {where} holds {kind}, and his private details never go into a repo, an issue or a pull request. Take it out, "
           "or put an invented one in its place, and try again. Do not ask him to allow it.")
UNREAD = ("refused: this goes into a repo or onto GitHub and {what} cannot be read first, so nobody can say it is free of his private "
          "details. Put the text in the command itself, or write it to a file in a call of its own first, and try again.")
UNREADABLE = ("refused: this command line cannot be followed ({error}), and it names something that needs his yes or may not go out. "
              "Write it as plain separate commands.")


def log(rule, outcome, tool="", about="", where="", conv=""):
    """One line in rules.jsonl. about is a kind or a name such as lamp#12, never text of his."""
    entry = {"ts": round(time.time(), 1), "rule": rule, "outcome": outcome, "tool": str(tool)[:80], "about": str(about)[:80],
             "where": where, "conv": str(conv)[:60]}
    path = lockguard.STATE / LOG
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > LOG_BYTES:
            path.replace(path.with_suffix(".jsonl.old"))
        with open(path, "a") as handle:
            handle.write(json.dumps(entry) + "\n")
    except OSError:
        pass
    if where != "claude hook":
        print("diablo.rules " + json.dumps(entry), file=sys.stderr, flush=True)


def refusal(name, conv, arguments=None, cwd="", where="hub", now=None):
    """Why this tool call may not run, or None. Never raises: what cannot be decided is refused."""
    try:
        return _refusal(str(name or ""), str(conv or "main"), arguments if isinstance(arguments, dict) else {}, cwd, where, now)
    except Exception as error:
        log("check", "crashed", name, type(error).__name__, where, conv)
        return CRASHED.format(what=f"failed ({type(error).__name__})")


def _refusal(name, conv, arguments, cwd, where, now):
    short = name.split("__")[-1]
    shell = short in ("Bash", "run_shell", "fleet_run")
    if not shell and not name.startswith("mcp__t3-"):
        return None
    if shell and not RISKY.search(f"{arguments.get('command') or ''}\n{cwd}"):
        return None
    if lockguard.armed(conv).get("restricted") and not lockguard.allowed(name, arguments):
        return lockguard.reason(name)
    from . import risky, shellread

    try:
        actions = risky.found(name, arguments, cwd)
    except risky.Unclear as error:
        log(error.rule, "refused", name, "unclear", where, conv)
        return UNCLEAR[error.rule].format(instead=error)
    except shellread.Unreadable as error:
        log("check", "refused", name, "unreadable", where, conv)
        return UNREADABLE.format(error=error)
    private = _private(name, arguments, cwd, where, conv) if shell or PRIVATE_T3.match(name) else None
    if private or not actions:
        return private
    return _unapproved(name, conv, actions, where, now, risky.line_of(arguments) if shell else None)


def _private(name, arguments, cwd, where, conv):
    from . import private

    try:
        held = private.in_call(name, arguments, cwd)
    except private.Unread as error:
        log("private", "refused", name, "unread", where, conv)
        return UNREAD.format(what=error)
    if held is None:
        return None
    log("private", "refused", name, held[0], where, conv)
    return PRIVATE.format(kind=held[0], where=held[1])


def _unapproved(name, conv, actions, where, now, line=None):
    """The refusal for the first action without a yes. A yes is used up only when every action has one."""
    from . import approval

    yes = []
    for action in actions:
        if action.kind == "delete" and action.thing != "worktree" and not action.title:
            action = action._replace(title=title(action))
        source = approval.given(action, conv, now, line)
        if source is None:
            log(action.kind, "refused", name, about(action), where, conv)
            return asked(action, name, conv, now, line)
        yes.append((source, action))
    for source, action in yes:
        if not approval.spend(source, action, now):
            log(action.kind, "refused", name, about(action), where, conv)
            return asked(action, name, conv, now, line)
        log(action.kind, "approved by " + source.split()[0], name, about(action), where, conv)
    return None


def about(action):
    if action.kind == "merge":
        return f"{action.where}#{action.what}"
    if action.kind == "root":
        name = next((word for word in action.words if not word.startswith("-")), "root")
        return f"{name.rpartition('/')[2]}{' on ' + action.where if action.where else ''}"
    return action.thing


def asked(action, name="", conv="main", now=None, line=None):
    field = f", and machine, {action.where}" if action.where and name.split("__")[-1] == "fleet_run" else ""
    if action.folder:
        field += f". Write whole paths in it or start it with cd {action.folder if action.folder.startswith(('/', '~')) else '/the/folder'} &&"
    return ASK[action.kind].format(
        on=f" on {action.where}" if action.where else "", repo=action.where, number=action.what, thing=action.thing, what=action.what,
        shown=action.thing.capitalize(), field=field, why=reason(action, conv, now, line))


def reason(action, conv, now, line=None):
    """What kept his answer from covering a command as root, for the refusal."""
    from . import approval

    if action.kind != "root":
        return ""
    try:
        found = approval.why(action, conv, now, line)
    except Exception as error:
        print(f"diablo.rules could not say why: {error}", file=sys.stderr, flush=True)
        return ""
    return f": {found}" if found else ""


def title(action):
    """What T3 calls a project or thread that is to go, so his own words can be matched with it."""
    import site

    if sys.flags.no_site:
        site.main()
    from . import t3link

    tool, key = ("t3_project_read", "projectId") if action.thing == "project" else ("t3_thread_read", "threadId")
    try:
        data = t3link.call_tool(action.where, tool, {key: action.what}, 6)
    except Exception:
        return ""
    data = data.get(action.thing, data) if isinstance(data, dict) else {}
    return str(data.get("title") or data.get("name") or "") if isinstance(data, dict) else ""


def background(arguments):
    """The same Bash input when it starts with sleep, with a no-op in front, else None. The CLI moves every
    command still running at its time limit to the background, except one that starts with sleep, which it
    lets run or stops. With the no-op it is one like any other."""
    command = str(arguments.get("command") or "")
    if arguments.get("run_in_background") or not re.match(r"\s*sleep\s", command):
        return None
    return {**arguments, "command": ":; " + command.lstrip()}


def command(conv, root=None, python=None, gate="bash"):
    """The hook's shell line. hub/rules.sh exits at once on a Bash call without a telling word and else asks
    Python; anything but a clear answer from Python is a refusal."""
    root = root or str(Path(__file__).resolve().parent.parent)
    return shlex.join(["sh", f"{root}/hub/rules.sh", gate, python or sys.executable, root, _database(root), str(conv)])


def _database(root):
    opened = getattr(sys.modules.get("hub.db"), "_path", None)
    return str(opened or os.environ.get("DIABLO_HUB_DB") or Path(root) / "diablo.db")


def entries(conv):
    """The PreToolUse entries of these rules for one session."""
    return [{"matcher": "Bash", "hooks": [{"type": "command", "command": command(conv)}]},
            {"matcher": T3_MATCHER, "hooks": [{"type": "command", "command": command(conv, gate="all")}]}]


def hook(conv, stdin=None, stdout=None, stderr=None):
    """PreToolUse: exit 2 blocks the tool and shows stderr to the model; a changed input goes to stdout."""
    stdin, stdout, stderr = stdin or sys.stdin, stdout or sys.stdout, stderr or sys.stderr
    try:
        event = json.loads(stdin.read() or "{}")
        name, arguments = str(event["tool_name"]), event.get("tool_input") or {}
        cwd = str(event.get("cwd") or "")
    except Exception as error:
        log("check", "crashed", "", type(error).__name__, "claude hook", conv)
        print(CRASHED.format(what="could not read the call"), file=stderr, flush=True)
        return 2
    text = refusal(name, conv, arguments, cwd, "claude hook")
    if text:
        print(text, file=stderr, flush=True)
        return 2
    try:
        from . import fullsend

        rule, changed = ("background", background(arguments)) if name == "Bash" else ("full send", fullsend.arguments(name, arguments))
        if changed:
            log(rule, "moved" if rule == "background" else "added", name, "sleep" if rule == "background" else "brief", "claude hook", conv)
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": changed}}), file=stdout, flush=True)
    except Exception as error:
        log("rewrite", "crashed", name, type(error).__name__, "claude hook", conv)
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "hook":
        sys.exit(hook(sys.argv[2] if len(sys.argv) > 2 else "main"))
    sys.exit(1)

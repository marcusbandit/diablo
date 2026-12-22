"""Every task Diablo hands to a T3 thread runs as a full send (#878).

When he tells Diablo to do something, the thread that does it uses the full-send skill: it finishes the
change, proves it, opens the pull request, sees it through checks and merges it. The skill starts on the
words "full send", so the first brief of every new work thread starts with them. The brain's launches get
them from this module's PreToolUse hook (lockguard.hook_settings puts it in every session), the hub's own
launches (self-test fixes and the like) from hub/t3link.py.

    t3_thread_launch   message
    delegate_task      task
    create_threads     threads[].prompt

Left alone: a brief that already starts with "full send", an idle thread with no brief (he types it), a
scratch launch (no repo to merge into), a delegate for research or review or to a model other than Claude
(no skill there), and messages to a thread that already runs (t3_thread_send).

The hook only ever adds words. Whatever goes wrong in it, the call goes through unchanged: a launch is
never blocked by it.
"""

import json
import re
import shlex
import sys
from pathlib import Path

PREFIX = "Full send. "
SAID = re.compile(r"\s*full[\s_-]*send\b", re.I)
TOOLS = ("t3_thread_launch", "delegate_task", "create_threads")
NOT_WORK = ("research", "review")
HOOK_TIMEOUT_S = 10


def brief(text):
    """The brief with "Full send." in front, unless it already starts so or is empty."""
    if not isinstance(text, str) or not text.strip() or SAID.match(text):
        return text
    return PREFIX + text.lstrip()


def _claude(target):
    """True unless the target names a provider or model, and none of them is Claude."""
    target = target if isinstance(target, dict) else {}
    named = [str(target.get(key) or "").lower() for key in ("providerInstanceId", "driverKind", "model")]
    named = [value for value in named if value]
    return not named or any("claude" in value or value in ("opus", "sonnet", "haiku") for value in named)


def arguments(name, given):
    """The tool's arguments with every brief in it made a full send, or None when nothing changes."""
    short = str(name or "").split("__")[-1]
    if short not in TOOLS or not isinstance(given, dict):
        return None
    changed = dict(given)
    if short == "create_threads":
        threads = given.get("threads")
        if not isinstance(threads, list):
            return None
        changed["threads"] = [{**one, "prompt": brief(one["prompt"])} if isinstance(one, dict) and "prompt" in one else one
                              for one in threads]
    elif short == "t3_thread_launch":
        if "message" not in given or given.get("scratch"):
            return None
        changed["message"] = brief(given["message"])
    else:
        if "task" not in given or given.get("role") in NOT_WORK or not _claude(given.get("target")):
            return None
        changed["task"] = brief(given["task"])
    return None if changed == given else changed


def hook_entry(root=None, python=None):
    """The PreToolUse entry for the launch tools. It ends in exit 0 whatever happens."""
    root = root or str(Path(__file__).resolve().parent.parent)
    python = python or sys.executable
    line = (f"timeout {HOOK_TIMEOUT_S} env PYTHONPATH={shlex.quote(root)} {shlex.quote(python)} -S -m hub.fullsend hook; exit 0")
    return {"matcher": "mcp__t3-.*__(" + "|".join(TOOLS) + ")", "hooks": [{"type": "command", "command": line}]}


def hook(stdin=None, stdout=None):
    """PreToolUse: a changed input goes to stdout; anything else, including a failure, lets the call through."""
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    try:
        event = json.loads(stdin.read() or "{}")
        changed = arguments(event.get("tool_name"), event.get("tool_input"))
        if changed:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": changed}}), file=stdout, flush=True)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "hook":
        sys.exit(hook())
    sys.exit(0)

"""Every task Diablo hands to a T3 thread runs as a full send (#878).

When he tells Diablo to do something, the thread that does it uses the full-send skill: it finishes the
change, proves it, opens the pull request, sees it through checks and merges it. The skill starts on the
words "full send", so the first brief of every new thread starts with them. The brain's own launches get
them from the rules hook (hub/rules.py), the hub's launches (self-test fixes and the like) from
hub/t3link.py. A brief that already says "full send" stays as it is, and an idle thread, with no brief,
gets none: he types its first message himself.

    t3_thread_launch   message
    delegate_task      task
    create_threads     threads[].prompt

Messages to a thread that already runs (t3_thread_send) are left alone: its first brief set the mode.
"""

import re

PREFIX = "Full send. "
SAID = re.compile(r"\bfull[\s_-]*send\b", re.I)
TOOLS = ("t3_thread_launch", "delegate_task", "create_threads")


def brief(text):
    """The brief with "Full send." in front, unless it already says so or is empty."""
    if not isinstance(text, str) or not text.strip() or SAID.search(text):
        return text
    return PREFIX + text.lstrip()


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
        changed["threads"] = [{**one, "prompt": brief(one.get("prompt"))} if isinstance(one, dict) else one for one in threads]
    else:
        key = "message" if short == "t3_thread_launch" else "task"
        if key in given:
            changed[key] = brief(given[key])
    return None if changed == given else changed

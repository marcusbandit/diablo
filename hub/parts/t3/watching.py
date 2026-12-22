"""The watch_t3_thread tool: a thread gets a task card, and he hears of it when it is done or stuck."""

import os
import re

from ... import db, fleet, mcp_server, owner, tasks
from . import t3link
from . import cards, store

TOOLS = owner.fill_all([
    {
        "name": "watch_t3_thread",
        "description": "Watch a T3 Code thread, or change the title or kind of one that is watched. Every thread you launch or message with the T3 tools is watched already, so that needs no call. The hub keeps its task card live for {owner} from then on, with no turn from you. You get a new turn when it waits on an approval or a question, when it fails, when only {owner} can say how it ends, and when partner work finishes; finished self-improvement work only updates its card. The hub then carries the thread to its end: it has an open pull request finished and settles the thread.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "environment": {"type": "string", "description": f"the T3 environment, like {' or '.join(fleet.t3_hosts()[:2]) or 'the name of a T3 box'}"},
                "thread_id": {"type": "string"},
                "title": {"type": "string", "description": "a few words naming the work, shown on its task card"},
                "kind": {"type": "string", "enum": list(tasks.KINDS), "description": "self_improvement for work on yourself (the diablo repo, or anything you started for yourself), partner for his other projects or anything he asked for. Leave it out to decide from the thread's project"},
            },
            "required": ["environment", "thread_id"],
        },
    },
])
MEANT = re.compile(r"did you mean\W+([\w:-]+)", re.IGNORECASE)


def real_thread_id(env, thread_id):
    """The id T3 knows the thread by. One given without its prefix could never be read, so T3's own
    correction is taken over it."""
    if ":" in thread_id:
        return thread_id
    try:
        t3link.call_tool(env, "t3_thread_read", {"threadId": thread_id, "limit": 1, "maxCharsPerItem": 1, "runLimit": 1}, 10)
    except Exception as error:
        found = MEANT.search(str(error)) if "thread_not_found" in str(error) else None
        return found.group(1) if found else thread_id
    return thread_id


def watch(arguments):
    env = str(arguments.get("environment") or "").strip()
    thread_id = str(arguments.get("thread_id") or "").strip()
    if not env or not thread_id:
        return "environment and thread_id are both needed"
    conv = os.environ.get("DIABLO_CONVERSATION") or "main"
    title = str(arguments.get("title") or "").strip()
    thread_id = real_thread_id(env, thread_id)
    store.add_watch(thread_id, env, title, conv)
    kind = str(arguments.get("kind") or "").strip()
    source = "arg"
    known = db.get_task(thread_id)
    if kind not in tasks.KINDS and known and known.get("kind_source") in ("arg", "project"):
        kind, source = known["kind"], known["kind_source"]
    elif kind not in tasks.KINDS:
        kind, source = cards.kind_at_watch(env, thread_id)
    fields = {"kind": kind, "kind_source": source, "machine": env, "state": "working", "step": "Starting",
              "source": f"t3:{thread_id}"}
    if title:
        fields["title"] = title
    try:
        task = mcp_server.save_task(thread_id, fields)
    except mcp_server.TaskRefused as error:
        return f"watching {thread_id} on {env}, but {error}"
    when = "when it waits on him or fails" if kind == "self_improvement" else "when it finishes, fails or waits on him"
    return f"watching {thread_id} on {env}; its task card ({task['kind']}) shows him the progress, you get a turn {when}"

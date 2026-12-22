"""Every T3 thread a session of the hub launches or writes to is watched, without the model asking for it.

The hub reads each session's stream anyway. A t3_thread_launch or t3_thread_send in it is remembered by its
id, and when its result comes back without an error the thread is watched the way watch_t3_thread does it
(hub/mcp_server.py): one watch per thread and one task card, so a watch the model asks for as well changes
the title and kind of the same card and never adds another. What he or the model named stays.

A watch that cannot be set is logged and the turn goes on.
"""

import json
import logging
import re
import threading

from . import db, rules, tasks
from .parts.t3 import cards, store

logger = logging.getLogger("diablo.autowatch")

CALL = re.compile(r"^(?:mcp__)?t3-(.+?)_{1,2}(t3_thread_(?:launch|send))$")
REMEMBERED = 200


class Watcher:
    """The launches and messages of one session that have no result yet."""

    def __init__(self, conv):
        self.conv = conv
        self.open = {}

    def note(self, event):
        """One event of a claude stream. Safe to call twice with the same one."""
        try:
            kind = event.get("type")
            if kind not in ("assistant", "user"):
                return
            blocks = (event.get("message") or {}).get("content")
            for block in blocks if isinstance(blocks, list) else []:
                if not isinstance(block, dict):
                    continue
                if kind == "assistant" and block.get("type") == "tool_use":
                    self.called(block.get("id"), block.get("name"), block.get("input"))
                elif kind == "user" and block.get("type") == "tool_result":
                    self.returned(block.get("tool_use_id"), block.get("content"), bool(block.get("is_error")))
        except Exception:
            logger.exception("could not read a T3 call from the stream")
            rules.log("watch", "crashed", where="hub", conv=self.conv)

    def called(self, use, name, arguments):
        match = CALL.match(str(name or ""))
        if match and use and use not in self.open:
            self.open[use] = (match[1], match[2], arguments if isinstance(arguments, dict) else {})
            while len(self.open) > REMEMBERED:
                self.open.pop(next(iter(self.open)))

    def returned(self, use, content, failed):
        call = self.open.pop(use, None)
        if call is None or failed:
            return
        env, tool, arguments = call
        thread_id = thread_of(content) or (str(arguments.get("threadId") or "") if tool.endswith("send") else "")
        if not thread_id:
            logger.warning("%s on %s came back without a thread id, so nothing is watched", tool, env)
            rules.log("watch", "no thread id", tool, where="hub", conv=self.conv)
            return
        begin(thread_id, env, str(arguments.get("title") or "").strip(), self.conv, tool)


def thread_of(content):
    """The thread id in a tool result, whose content is JSON text, alone or in blocks."""
    if isinstance(content, list):
        content = "\n".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
    text = str(content or "").strip()
    try:
        data = json.loads(text)
    except ValueError:
        found = re.search(r'"threadId"\s*:\s*"([^"]+)"', text)
        return found[1] if found else ""
    if not isinstance(data, dict):
        return ""
    inner = data.get("thread") if isinstance(data.get("thread"), dict) else {}
    return str(data.get("threadId") or inner.get("id") or "")


def begin(thread_id, env, title, conv, tool=""):
    """Watch the thread off the event loop: naming its kind asks T3."""
    threading.Thread(target=watch, args=(thread_id, env, title, conv, tool), daemon=True, name="autowatch").start()


def watch(thread_id, env, title="", conv="main", tool=""):
    try:
        store.add_watch(thread_id, env, title, conv)
        known = db.get_task(thread_id)
        fields = {"machine": env, "state": "working", "step": "Starting", "source": f"t3:{thread_id}"}
        if not known or known.get("kind_source") not in ("arg", "project"):
            kind, source = cards.kind_at_watch(env, thread_id)
            known = db.get_task(thread_id)
            if not known or known.get("kind_source") not in ("arg", "project"):
                fields.update(kind=kind, kind_source=source)
        if title and not (known and known.get("title") not in (None, "", "Untitled")):
            fields["title"] = title
        tasks.save(thread_id, fields)
        rules.log("watch", "watched", tool, env, "hub", conv)
    except Exception:
        logger.exception("could not watch %s on %s", thread_id, env)
        rules.log("watch", "crashed", tool, env, "hub", conv)

"""What the T3 part answers when the hub asks: a card for a new thread, whether a machine's T3 is up, and what T3 calls a thing."""

import functools

from ... import questions
from . import newthread, t3link


def new_thread(question):
    """An answered card about a new thread: the thread is made, or the next page of his projects is asked."""
    return newthread.answer(question, newthread.projects(), question.get("conv") or "main",
                            ask_fn=functools.partial(questions.ask, persona=questions.asked_by(question)))


def up(name):
    """Whether T3 answers on a machine; None for one without T3."""
    return t3link.is_up(name) if name in t3link.environments() else None


def title(action):
    """What T3 calls the project or thread an action is about."""
    tool, key = ("t3_project_read", "projectId") if action.thing == "project" else ("t3_thread_read", "threadId")
    try:
        data = t3link.call_tool(action.where, tool, {key: action.what}, 6)
    except Exception:
        return ""
    data = data.get(action.thing, data) if isinstance(data, dict) else {}
    return str(data.get("title") or data.get("name") or "") if isinstance(data, dict) else ""

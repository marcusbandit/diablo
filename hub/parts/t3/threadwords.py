"""Whether a line he says at his desk is about a thread. The ears ask it too (voice/jevfast.py), so it imports nothing."""

import re

THREAD_WORDS = re.compile(r"\b(thread|threads|chat|conversation|t3)\b", re.I)


def wants_threads(text, desktop):
    """Whether the thread question is worth Jev's small input: the line names a thread or a
    chat, or T3 Code has the focus."""
    if THREAD_WORDS.search(str(text or "")):
        return True
    windows = (desktop or {}).get("windows") or []
    focused = next((w for w in windows if isinstance(w, dict) and w.get("focused")), {})
    return "t3" in str(focused.get("class") or "").lower()

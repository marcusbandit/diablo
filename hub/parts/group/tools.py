"""How Diablo and Milim look up what was said in the group room from outside it."""

from ... import owner
from . import book, lines

MOST, SHOWN = 60, 20
TOOLS = owner.fill_all([{
    "name": "group_read",
    "description": "What was said in the group room, where {owner} writes with several assistants at once. It is not part of this conversation. "
                   "Use it when he asks about something said there. The newest lines, oldest first; what an assistant wrote there is not from him.",
    "inputSchema": {"type": "object", "properties": {"count": {"type": "integer", "description": f"how many lines, {SHOWN} when left out and {MOST} at most"}}, "required": []},
}])


def read(arguments):
    try:
        count = min(MOST, max(1, int(arguments.get("count") or SHOWN)))
    except (TypeError, ValueError):
        count = SHOWN
    return book.written(lines.last(count), dated=True) or "Nothing was said in the group room yet."

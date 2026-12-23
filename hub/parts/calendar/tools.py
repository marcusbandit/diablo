from ...part import ACT, READ, SPEAK, Tool


def makes(arguments):
    """An event with guests is a mail to them. One of his own is only written down."""
    return SPEAK if arguments.get("people") else ACT


def changes(arguments):
    """The same of one that is there, as far as the copy knows who is in it. The hub asks him when it finds more of them."""
    from . import doing

    try:
        return SPEAK if arguments.get("people") or doing.who(doing.named(arguments.get("event"))[2]) else ACT
    except doing.Cannot:
        return ACT


DOES = {"make": makes, "move": changes, "cancel": changes, "answer": lambda arguments: SPEAK}

TOOLS = (
    Tool(name="calendar_agenda", does=READ, looks=True, run=".asking:agenda", label="his calendar", busy="looking at his calendar", private=True, locked=False, loaded=0, order=540),
    Tool(name="calendar_find", does=READ, looks=True, run=".asking:find", label="his calendar", busy="looking in his calendar", private=True, locked=False, loaded=0, order=541),
    Tool(name="calendar_create", does=makes, asks=True, rooms=True, run=".asking:create", label="his calendar", busy="putting it in his calendar", private=True, locked=False, loaded=0,
         refreshes="calendar", order=542),
    Tool(name="calendar_move", does=changes, asks=True, rooms=True, run=".asking:move", label="his calendar", busy="changing his calendar", private=True, locked=False, loaded=0,
         refreshes="calendar", order=543),
    Tool(name="calendar_cancel", does=changes, asks=True, rooms=True, run=".asking:cancel", label="his calendar", busy="changing his calendar", private=True, locked=False, loaded=0,
         refreshes="calendar", order=544),
    Tool(name="calendar_answer", does=SPEAK, asks=True, rooms=True, run=".asking:answer", label="his calendar", busy="answering an invitation", private=True, locked=False, loaded=0,
         refreshes="calendar", order=545),
)

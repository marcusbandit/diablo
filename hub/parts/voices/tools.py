from ...part import ACT, Tool


def kept(arguments):
    return bool(arguments.get("keep"))


def not_kept(arguments):
    """A voice for one reply may be picked while the screen is locked, not a new default."""
    return not kept(arguments)


TOOLS = (
    Tool(name="choose_voice", does=ACT, run=".voicebook:choose_tool", label="choose voice", private=False, locked=not_kept, loaded=16,
         guests=kept, order=50),
    Tool(name="catalogue_voice", does=ACT, run=".voicebook:add_tool", label="catalogue voice", private=False, locked=False, loaded=0,
         guests=True, order=60),
)

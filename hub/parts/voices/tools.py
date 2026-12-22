from ...part import Tool


def not_kept(arguments):
    """A voice for one reply may be picked while the screen is locked, not a new default."""
    return not arguments.get("keep")


TOOLS = (
    Tool(name="choose_voice", run="...voicebook:choose_tool", label="choose voice", private=False, locked=not_kept, loaded=16, order=50),
    Tool(name="catalogue_voice", run="...voicebook:add_tool", label="catalogue voice", private=False, locked=False, loaded=0, order=60),
)

from ...part import READ, Tool

TOOLS = (
    Tool(name="self_test", does=READ, run=".panel:call", label="self test", private=False, locked=False, loaded=0, order=830),
)

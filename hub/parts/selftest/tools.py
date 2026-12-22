from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="self_test", does=lambda arguments: ACT if arguments.get("run") else READ, run=".panel:call", label="self test", private=False, locked=False, loaded=0, order=830),
)

from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="artifact_create", does=ACT, run=".tool:tool", label="an artifact", private=False, locked=True, loaded=0, busy="making an artifact"),
    Tool(name="artifact_update", does=ACT, run=".tool:tool", label="an artifact", private=False, locked=False, loaded=0, busy="changing an artifact"),
    Tool(name="artifact_read", does=READ, looks=True, brings="an artifact", run=".tool:tool", label="an artifact", private=True, locked=False, loaded=0),
    Tool(name="artifact_find", does=READ, looks=True, run=".tool:tool", label="his artifacts", private=True, locked=False, loaded=0),
    Tool(name="artifact_show", does=READ, run=".tool:tool", label="an artifact", private=True, locked=False, loaded=0),
    Tool(name="artifact_change", does=ACT, run=".tool:tool", label="an artifact", private=False, locked=False, loaded=0),
)

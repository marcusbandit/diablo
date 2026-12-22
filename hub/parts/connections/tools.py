from ...part import ACT, Tool

TOOLS = (
    Tool(name="connection_propose", does=ACT, run=".proposing:propose", label="a new connection", private=False, locked=False, loaded=0, order=905),
)

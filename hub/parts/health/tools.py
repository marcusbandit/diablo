from ...part import READ, Tool

TOOLS = (
    Tool(name="health_status", does=READ, looks=True, run=".health:call", label="his health data", private=True, locked=True, loaded=0, order=540),
    Tool(name="health_query", does=READ, looks=True, run=".health:call", label="his health data", private=True, locked=True, loaded=0, order=550),
)

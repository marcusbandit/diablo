from ...part import READ, Tool

TOOLS = (
    Tool(name="health_status", does=READ, run=".health:call", label="his health data", private=True, locked=True, loaded=0, order=540),
    Tool(name="health_query", does=READ, run=".health:call", label="his health data", private=True, locked=True, loaded=0, order=550),
)

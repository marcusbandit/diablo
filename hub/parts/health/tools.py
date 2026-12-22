from ...part import Tool

TOOLS = (
    Tool(name="health_status", run=".health:call", label="his health data", private=True, locked=True, loaded=0, order=540),
    Tool(name="health_query", run=".health:call", label="his health data", private=True, locked=True, loaded=0, order=550),
)

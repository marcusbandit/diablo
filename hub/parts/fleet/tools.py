from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="fleet_run", does=ACT, run=".remote:run_tool", label="the fleet", private=True, locked=False, loaded=0, brain="api", shell="host",
         order=113),
    Tool(name="fleet_fetch", does=READ, run=".remote:fetch_tool", label="the fleet", private=True, locked=False, loaded=0, brain="api", order=114),
    Tool(name="fleet_put", does=ACT, run=".remote:put_tool", label="the fleet", private=False, locked=False, loaded=0, brain="api", order=115),
)

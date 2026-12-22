from ...part import Tool

TOOLS = (
    Tool(name="fleet_run", run="...fleet:run_tool", label="the fleet", private=True, locked=False, loaded=0, brain="api", shell="host",
         order=113),
    Tool(name="fleet_fetch", run="...fleet:fetch_tool", label="the fleet", private=True, locked=False, loaded=0, brain="api", order=114),
    Tool(name="fleet_put", run="...fleet:put_tool", label="the fleet", private=False, locked=False, loaded=0, brain="api", order=115),
)

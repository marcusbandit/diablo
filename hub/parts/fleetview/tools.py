from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="fleet_power", does=ACT, run=".fleetview:power_tool", label="the fleet", private=False, locked=False, loaded=0, order=160),
    Tool(name="fleet_where", does=READ, looks=True, run=".fleetview:where_tool", label="the fleet", private=True, locked=True, loaded=9, order=170),
)

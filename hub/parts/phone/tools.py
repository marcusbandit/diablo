from ...part import Tool

TOOLS = (
    Tool(name="phone_status", run="...parts.fleetview.fleetview:phone_tool", label="your phone", private=True, locked=True, loaded=4, order=150),
    Tool(name="phone_trip", run="...modules.phone:call", label="your phone", private=True, locked=True, loaded=0, order=560),
    Tool(name="phone_command", run="...modules.phone:call", label="your phone", private=True, locked=False, loaded=0, order=570),
    Tool(name="phone_recipe_save", run="...modules.phone:call", label="your phone", private=False, locked=False, loaded=0,
         refreshes="phone", order=580),
    Tool(name="phone_recipes", run="...modules.phone:call", label="your phone", private=True, locked=False, loaded=0, order=590),
    Tool(name="phone_recipe_forget", run="...modules.phone:call", label="your phone", private=False, locked=False, loaded=0,
         refreshes="phone", order=600),
    Tool(name="phone_hooks", run="...modules.phone:call", label="your phone", private=False, locked=True, loaded=0, order=610),
)

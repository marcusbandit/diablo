from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="phone_status", does=READ, run=".status:phone_tool", label="your phone", private=True, locked=True, loaded=4, order=150),
    Tool(name="phone_trip", does=READ, run=".phone:call", label="your phone", private=True, locked=True, loaded=0, order=560),
    Tool(name="phone_command", does=ACT, run=".phone:call", label="your phone", private=True, locked=False, loaded=0, order=570),
    Tool(name="phone_recipe_save", does=ACT, run=".phone:call", label="your phone", private=False, locked=False, loaded=0,
         refreshes="phone", order=580),
    Tool(name="phone_recipes", does=READ, run=".phone:call", label="your phone", private=True, locked=False, loaded=0, order=590),
    Tool(name="phone_recipe_forget", does=ACT, run=".phone:call", label="your phone", private=False, locked=False, loaded=0,
         refreshes="phone", order=600),
    Tool(name="phone_hooks", does=READ, run=".phone:call", label="your phone", private=False, locked=True, loaded=0, order=610),
)

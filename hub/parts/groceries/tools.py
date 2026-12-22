from ...part import Tool

TOOLS = (
    Tool(name="grocery_add", run="...modules.groceries:call", label="the shopping list", private=False, locked=True, loaded=0,
         refreshes="groceries", order=280),
    Tool(name="grocery_list", run="...modules.groceries:call", label="the shopping list", private=False, locked=True, loaded=0, order=290),
    Tool(name="grocery_mark", run="...modules.groceries:call", label="the shopping list", private=False, locked=False, loaded=0,
         refreshes="groceries", order=300),
)

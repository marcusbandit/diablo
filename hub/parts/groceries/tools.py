from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="grocery_add", does=ACT, run=".groceries:call", label="the shopping list", private=False, locked=True, loaded=0,
         refreshes="groceries", order=280),
    Tool(name="grocery_list", does=READ, looks=True, run=".groceries:call", label="the shopping list", private=False, locked=True, loaded=0, order=290),
    Tool(name="grocery_mark", does=ACT, run=".groceries:call", label="the shopping list", private=False, locked=False, loaded=0,
         refreshes="groceries", order=300),
)

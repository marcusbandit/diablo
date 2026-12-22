from ...part import READ, Tool

TOOLS = (
    Tool(name="food_delivery_options", does=READ, run=".food:call", label="Uber Eats", private=False, locked=True, loaded=0, order=350),
    Tool(name="pizza_size", does=READ, run=".food:call", label="Uber Eats", private=False, locked=True, loaded=0, order=360),
)

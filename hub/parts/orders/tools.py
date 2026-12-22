from ...part import ACT, Tool

TOOLS = (
    Tool(name="order_add", does=ACT, run=".chat:tool", label="standing orders", private=False, locked=False, loaded=0,
         busy="setting up a standing order", order=704),
    Tool(name="order_change", does=ACT, run=".chat:tool", label="standing orders", private=True, locked=False, loaded=0,
         busy="looking at standing orders", order=705),
)

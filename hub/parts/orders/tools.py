from ...part import Tool

TOOLS = (
    Tool(name="order_add", run=".chat:tool", label="standing orders", private=False, locked=False, loaded=0,
         busy="setting up a standing order", order=704),
    Tool(name="order_change", run=".chat:tool", label="standing orders", private=True, locked=False, loaded=0,
         busy="looking at standing orders", order=705),
)

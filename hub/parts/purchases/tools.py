from ...part import ACT, MONEY, READ, Tool

TOOLS = (
    Tool(name="purchase_search", does=READ, brings="a shop's page", run=".purchase:call_tool", label="the shop", private=True, locked=True, loaded=0, order=370),
    Tool(name="purchase_quote", does=ACT, brings="a shop's page", run=".purchase:call_tool", label="the shop", private=True, locked=False, loaded=0, order=380),
    Tool(name="purchase_confirm", does=MONEY, run=".purchase:call_tool", label="the shop", private=False, locked=False, loaded=0,
         asks=True, refreshes="purchase", order=390),
    Tool(name="purchase_status", does=READ, run=".purchase:call_tool", label="his orders", private=True, locked=True, loaded=0, order=400),
)

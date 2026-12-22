from ...part import Tool

TOOLS = (
    Tool(name="purchase_search", run="...modules.purchase:call_tool", label="the shop", private=True, locked=True, loaded=0, order=370),
    Tool(name="purchase_quote", run="...modules.purchase:call_tool", label="the shop", private=True, locked=False, loaded=0, order=380),
    Tool(name="purchase_confirm", run="...modules.purchase:call_tool", label="the shop", private=False, locked=False, loaded=0,
         refreshes="purchase", order=390),
    Tool(name="purchase_status", run="...modules.purchase:call_tool", label="his orders", private=True, locked=True, loaded=0, order=400),
)

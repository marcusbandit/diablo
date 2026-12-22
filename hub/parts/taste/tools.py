from ...part import Tool

TOOLS = (
    Tool(name="taste_add", run="...modules.taste:call", label="his taste profile", private=False, locked=True, loaded=0, refreshes="taste",
         order=410),
    Tool(name="taste_list", run="...modules.taste:call", label="his taste profile", private=True, locked=True, loaded=0, order=420),
    Tool(name="taste_update", run="...modules.taste:call", label="his taste profile", private=False, locked=False, loaded=0,
         refreshes="taste", order=430),
    Tool(name="taste_remove", run="...modules.taste:call", label="his taste profile", private=False, locked=False, loaded=0,
         refreshes="taste", order=440),
)

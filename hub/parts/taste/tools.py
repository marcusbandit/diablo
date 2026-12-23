from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="taste_add", does=ACT, run=".taste:call", label="his taste profile", private=False, locked=True, loaded=0, refreshes="taste",
         order=410),
    Tool(name="taste_list", does=READ, looks=True, run=".taste:call", label="his taste profile", private=True, locked=True, loaded=0, order=420),
    Tool(name="taste_update", does=ACT, run=".taste:call", label="his taste profile", private=False, locked=False, loaded=0,
         refreshes="taste", order=430),
    Tool(name="taste_remove", does=ACT, run=".taste:call", label="his taste profile", private=False, locked=False, loaded=0,
         refreshes="taste", order=440),
)

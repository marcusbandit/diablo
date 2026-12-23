from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="brain_search", does=READ, looks=True, run=".brain:search_tool", label="the vault", private=True, locked=False, loaded=0,
         busy="searching the vault", order=120),
    Tool(name="brain_read", does=READ, looks=True, run=".brain:read_tool", label="the vault", private=True, locked=False, loaded=0, busy="reading the vault",
         order=130),
    Tool(name="brain_log", does=ACT, unasked=True, run=".brain:log_tool", label="the vault", private=False, locked=False, loaded=0, busy="writing the vault",
         order=140),
)

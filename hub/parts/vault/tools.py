from ...part import Tool

TOOLS = (
    Tool(name="brain_search", run="...brain:search_tool", label="the vault", private=True, locked=False, loaded=0,
         busy="searching the vault", order=120),
    Tool(name="brain_read", run="...brain:read_tool", label="the vault", private=True, locked=False, loaded=0, busy="reading the vault",
         order=130),
    Tool(name="brain_log", run="...brain:log_tool", label="the vault", private=False, locked=False, loaded=0, busy="writing the vault",
         order=140),
)

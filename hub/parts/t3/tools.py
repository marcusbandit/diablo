from ...part import Tool

TOOLS = (
    Tool(name="t3_where", run="...t3link:where_tool", label="T3", private=False, locked=True, loaded=10, busy="checking T3",
         brain="session", order=1020),
    Tool(name="watch_t3_thread", run="...mcp_server:watch", label="T3", private=False, locked=True, loaded=11, busy="watching T3",
         brain="session", order=1050),
)

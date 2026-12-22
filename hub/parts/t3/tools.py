from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="t3_where", does=READ, run=".t3link:where_tool", label="T3", private=False, locked=True, loaded=10, busy="checking T3",
         brain="session", order=1020),
    Tool(name="watch_t3_thread", does=ACT, run=".watching:watch", label="T3", private=False, locked=True, loaded=11, busy="watching T3",
         brain="session", order=1050),
)

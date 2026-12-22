from ...part import Tool

TOOLS = (
    Tool(name="send_voice", run="...mcp_server:voice_tool", label="his voice", private=False, locked=False, loaded=0, busy="speaking",
         brain="session", order=980),
)

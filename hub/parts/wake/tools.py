from ...part import Tool

TOOLS = (
    Tool(name="wake_desktop", run="...mcp_server:wake", label="the desktop", private=False, locked=False, loaded=0, brain="session",
         order=1030),
)

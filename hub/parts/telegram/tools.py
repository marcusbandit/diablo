from ...part import READ, Tool

TOOLS = (
    Tool(name="send_voice", does=READ, run=".voicenotes:voice_tool", label="his voice", private=False, locked=False, loaded=0, busy="speaking",
         brain="session", order=980),
)

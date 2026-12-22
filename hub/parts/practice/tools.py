from ...part import ACT, Tool

TOOLS = (
    Tool(name="japanese_level", does=ACT, run=".japanese:tool", label="japanese level", private=False, locked=True, loaded=0, order=70),
    Tool(name="japanese_coach", does=ACT, run=".coach:tool", label="japanese coach", private=False, locked=True, loaded=17, order=80),
)

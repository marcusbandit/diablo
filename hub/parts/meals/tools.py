from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="meal_log", does=ACT, run=".meals:call", label="the meal log", private=False, locked=True, loaded=0, refreshes="meals",
         order=310),
    Tool(name="meal_status", does=READ, looks=True, run=".meals:call", label="the meal log", private=True, locked=True, loaded=0, order=320),
    Tool(name="meal_kind", does=ACT, run=".meals:call", label="the meal log", private=False, locked=True, loaded=0, refreshes="meals",
         order=330),
    Tool(name="meal_remove", does=ACT, run=".meals:call", label="the meal log", private=False, locked=False, loaded=0, refreshes="meals",
         order=340),
)

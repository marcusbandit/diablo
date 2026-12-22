from ...part import Tool

TOOLS = (
    Tool(name="meal_log", run="...modules.meals:call", label="the meal log", private=False, locked=True, loaded=0, refreshes="meals",
         order=310),
    Tool(name="meal_status", run="...modules.meals:call", label="the meal log", private=True, locked=True, loaded=0, order=320),
    Tool(name="meal_kind", run="...modules.meals:call", label="the meal log", private=False, locked=True, loaded=0, refreshes="meals",
         order=330),
    Tool(name="meal_remove", run="...modules.meals:call", label="the meal log", private=False, locked=False, loaded=0, refreshes="meals",
         order=340),
)

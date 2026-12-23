from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="study_plan", does=READ, looks=True, run=".calendar:call", label="his study plan", private=False, locked=False, loaded=0, order=450),
    Tool(name="study_course", does=ACT, run=".calendar:call", label="his study plan", private=False, locked=False, loaded=0,
         refreshes="calendar", order=460),
    Tool(name="study_remove", does=ACT, run=".calendar:call", label="his study plan", private=False, locked=False, loaded=0,
         refreshes="calendar", order=470),
    Tool(name="study_term", does=ACT, run=".calendar:call", label="his study plan", private=False, locked=False, loaded=0,
         refreshes="calendar", order=480),
    Tool(name="study_degree", does=ACT, run=".calendar:call", label="his study plan", private=False, locked=False, loaded=0,
         refreshes="calendar", order=490),
    Tool(name="study_variant", does=ACT, run=".calendar:call", label="his study plan", private=False, locked=False, loaded=0,
         refreshes="calendar", order=500),
    Tool(name="calendar_add", does=ACT, run=".calendar:call", label="his calendar", private=False, locked=False, loaded=0,
         refreshes="calendar", order=510),
    Tool(name="calendar_list", does=READ, looks=True, run=".calendar:call", label="his calendar", private=True, locked=False, loaded=0, order=520),
    Tool(name="calendar_remove", does=ACT, run=".calendar:call", label="his calendar", private=False, locked=False, loaded=0,
         refreshes="calendar", order=530),
)

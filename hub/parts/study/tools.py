from ...part import Tool

TOOLS = (
    Tool(name="study_plan", run="...modules.calendar:call", label="his study plan", private=False, locked=False, loaded=0, order=450),
    Tool(name="study_course", run="...modules.calendar:call", label="his study plan", private=False, locked=False, loaded=0,
         refreshes="calendar", order=460),
    Tool(name="study_remove", run="...modules.calendar:call", label="his study plan", private=False, locked=False, loaded=0,
         refreshes="calendar", order=470),
    Tool(name="study_term", run="...modules.calendar:call", label="his study plan", private=False, locked=False, loaded=0,
         refreshes="calendar", order=480),
    Tool(name="study_degree", run="...modules.calendar:call", label="his study plan", private=False, locked=False, loaded=0,
         refreshes="calendar", order=490),
    Tool(name="study_variant", run="...modules.calendar:call", label="his study plan", private=False, locked=False, loaded=0,
         refreshes="calendar", order=500),
    Tool(name="calendar_add", run="...modules.calendar:call", label="his calendar", private=False, locked=False, loaded=0,
         refreshes="calendar", order=510),
    Tool(name="calendar_list", run="...modules.calendar:call", label="his calendar", private=True, locked=False, loaded=0, order=520),
    Tool(name="calendar_remove", run="...modules.calendar:call", label="his calendar", private=False, locked=False, loaded=0,
         refreshes="calendar", order=530),
)

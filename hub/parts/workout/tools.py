from ...part import Tool

TOOLS = (
    Tool(name="workout_log", run="...modules.workout:call", label="the workout log", private=False, locked=False, loaded=0,
         refreshes="workout", order=220),
    Tool(name="workout_card", run="...modules.workout:call", label="workout card", private=False, locked=False, loaded=0,
         refreshes="workout", order=230),
    Tool(name="workout_stats", run="...modules.workout:call", label="the workout log", private=True, locked=True, loaded=0, order=240),
    Tool(name="workout_exercises", run="...modules.workout:call", label="the workout log", private=True, locked=True, loaded=0, order=250),
    Tool(name="workout_config", run="...modules.workout:call", label="workout config", private=False, locked=False, loaded=0,
         refreshes="workout", order=260),
    Tool(name="workout_plan", run="...modules.workout:call", label="the workout log", private=False, locked=False, loaded=0, order=270),
)

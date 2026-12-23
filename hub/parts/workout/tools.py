from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="workout_log", does=ACT, run=".workout:call", label="the workout log", private=False, locked=False, loaded=0,
         refreshes="workout", order=220),
    Tool(name="workout_card", does=ACT, run=".workout:call", label="workout card", private=False, locked=False, loaded=0,
         refreshes="workout", order=230),
    Tool(name="workout_stats", does=READ, looks=True, run=".workout:call", label="the workout log", private=True, locked=True, loaded=0, order=240),
    Tool(name="workout_exercises", does=READ, looks=True, run=".workout:call", label="the workout log", private=True, locked=True, loaded=0, order=250),
    Tool(name="workout_config", does=ACT, run=".workout:call", label="workout config", private=False, locked=False, loaded=0,
         refreshes="workout", order=260),
    Tool(name="workout_plan", does=lambda arguments: ACT if arguments.get("schedule") else READ, run=".workout:call", label="the workout log", private=False, locked=False, loaded=0, order=270),
)

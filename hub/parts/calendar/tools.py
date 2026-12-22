from ...part import READ, SPEAK, Tool

TOOLS = (
    Tool(name="calendar_agenda", does=READ, run=".asking:agenda", label="his calendar", busy="looking at his calendar", private=True, locked=False, loaded=0, order=540),
    Tool(name="calendar_find", does=READ, run=".asking:find", label="his calendar", busy="looking in his calendar", private=True, locked=False, loaded=0, order=541),
    Tool(name="calendar_create", does=SPEAK, asks=True, rooms=True, run=".asking:create", label="his calendar", busy="putting it in his calendar", private=True, locked=False, loaded=0,
         refreshes="calendar", order=542),
    Tool(name="calendar_move", does=SPEAK, asks=True, rooms=True, run=".asking:move", label="his calendar", busy="changing his calendar", private=True, locked=False, loaded=0,
         refreshes="calendar", order=543),
    Tool(name="calendar_cancel", does=SPEAK, asks=True, rooms=True, run=".asking:cancel", label="his calendar", busy="changing his calendar", private=True, locked=False, loaded=0,
         refreshes="calendar", order=544),
    Tool(name="calendar_answer", does=SPEAK, asks=True, rooms=True, run=".asking:answer", label="his calendar", busy="answering an invitation", private=True, locked=False, loaded=0,
         refreshes="calendar", order=545),
)

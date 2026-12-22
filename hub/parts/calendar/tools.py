from ...part import Tool

TOOLS = (
    Tool(name="calendar_agenda", run=".asking:agenda", label="his calendar", busy="looking at his calendar", private=True, locked=False, loaded=0, order=540),
    Tool(name="calendar_find", run=".asking:find", label="his calendar", busy="looking in his calendar", private=True, locked=False, loaded=0, order=541),
    Tool(name="calendar_create", run=".asking:create", label="his calendar", busy="putting it in his calendar", private=True, locked=False, loaded=0, refreshes="calendar", order=542),
    Tool(name="calendar_move", run=".asking:move", label="his calendar", busy="changing his calendar", private=True, locked=False, loaded=0, refreshes="calendar", order=543),
    Tool(name="calendar_cancel", run=".asking:cancel", label="his calendar", busy="changing his calendar", private=True, locked=False, loaded=0, refreshes="calendar", order=544),
    Tool(name="calendar_answer", run=".asking:answer", label="his calendar", busy="answering an invitation", private=True, locked=False, loaded=0, refreshes="calendar", order=545),
)

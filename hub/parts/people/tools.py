from ...part import Tool

TOOLS = (
    Tool(name="people_show", run="...modules.people:call", label="people show", private=True, locked=False, loaded=0, order=620),
    Tool(name="people_list", run="...modules.people:call", label="people list", private=True, locked=False, loaded=0, order=630),
    Tool(name="people_unnamed", run="...modules.people:call", label="people unnamed", private=True, locked=False, loaded=0, order=640),
    Tool(name="people_name", run="...modules.people:call", label="people name", private=True, locked=False, loaded=0, order=650),
    Tool(name="people_forget", run="...modules.people:call", label="people forget", private=False, locked=False, loaded=0, order=660),
)

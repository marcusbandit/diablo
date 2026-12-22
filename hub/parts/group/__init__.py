from ...part import READ, Part, Screen, Tool, Uses

PART = Part(
    id="group",
    title="Group room",
    order=330,
    screens=(Screen("group", "Group room", icon="group", words="assistants together milim team round table", place=47),),
    tools=(Tool(name="group_read", does=READ, brings="the group room", run=".tools:read", label="the group room", private=True, locked=False, loaded=0, busy="reading the group room", order=1185),),
    hooks={"card answered": ".turns:answered"},
    tables=".lines:TABLES",
    routes=".routes:router",
    settings={"group.members": "", "group.model": "", "group.effort": ""},
    keys=("group.members",),
    uses=(Uses("group.added", "Assistants you add", "group.model", "group.effort"),),
    doc="docs/group.md",
)

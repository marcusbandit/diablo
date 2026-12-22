from ...part import Loop, Part, Screen
from .tools import TOOLS

PART = Part(
    id="connections",
    title="Connections",
    order=330,
    tools=TOOLS,
    tables=".store:TABLES",
    screens=(Screen("connections", "Connections", icon="connections", words="mcp server service tools", place=43),),
    routes=".routes:router",
    open_routes=".routes:landing",
    loops=(Loop("connections", ".checking:run"),),
    hooks={
        "session servers": ".gateway:servers_for",
        "tool guards": ".keyring:hook_entry",
        "kept from his shell": ".keyring:folders",
        "api tools": ".gateway:listed_for_api",
        "api tool": ".gateway:called_by_api",
        "question": ".asking:settled",
        "shown in turn": ".asking:shown",
        "action connection": ".asking:decided",
    },
    offers={"keyring": ".keyring", "looking": ".looking"},
    doc="docs/connections.md",
)

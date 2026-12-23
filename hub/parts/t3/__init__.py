from ...part import Field, Loop, Part, Reply, Room, Row, Trigger, any_of, setting, t3
from .packs import PACKS
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="t3",
    title="T3 Code",
    order=60,
    needs=(
        any_of(t3(), setting("t3.environments"), label="a machine with t3 in DIABLO_FLEET"),
    ),
    tools=TOOLS,
    charter=".charter:CHARTER",
    packs=PACKS,
    hooks={
        "session servers": ".t3link:mcp_servers",
        "awaits his line": ".said:awaits",
        "servers looked at": ".t3link:look_again",
        "keep warm": ".t3link:refresh_tools",
        "session watcher": ".autowatch:Watcher",
        "pack questions": ".packs:ask",
        "pack picks": ".packs:pick",
        "packs needed": ".packs:needed",
        "handoff": ".charter:handoff_note",
        "watches": ".store:watches_in",
        "watch": ".store:get_watch",
        "start thread": ".launching:start",
        "action new_thread": ".asked:new_thread",
        "machine up": ".asked:up",
        "title in T3": ".asked:title",
        "card held": ".t3settle:held",
        "tool guards": ".fullsend:hook_entry",
        "let go": ".t3settle:let_go",
        "new thread line": ".newthread:command",
        "beside the line": ".said:beside",
        "about to speak": ".t3threads:voice_threads",
    },
    offers={"t3link": ".t3link", "t3settle": ".t3settle", "boxes": ".charter:t3_boxes", "threadwords": ".threadwords"},
    tables=".store:TABLES",
    loops=(Loop("T3 links", ".watch:keep_links"), Loop("T3 watches", ".watch:run"), Loop("T3 threads", ".t3threads:run")),
    rooms=(
        Room(
            id="projects", name="Projects", icon="folder", accent="#f2a516", position=2,
            brief="Code and projects across the machines. Hand real work to T3 Code threads.",
        ),
    ),
    settings=SETTINGS,
    doc="docs/components.md",
    routes=".routes:router",
    page=(
        Row("checkins.t3", "speaks", "Tells you when T3 Code needs you"),
    ),
    keys=("t3", "wake.pending"),
    triggers=(
        Trigger("t3.thread", "A T3 thread stops", "Work in T3 that Diablo watches is done, failed or waits on an answer.",
                fields=(Field("state", "State", (("done", "Done"), ("failed", "Failed"), ("asking", "Needs an answer"))), Field("title", "Title")),
                own=True, order=40),
    ),
    replies=(Reply(".said:settled", 50), Reply(".said:opened", 70)),
)

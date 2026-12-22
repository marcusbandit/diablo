from ... import fleet
from ...part import Pack, Part, check, program
from .tools import TOOLS

PART = Part(
    id="fleet",
    title="Machines over ssh",
    order=20,
    needs=(
        check("fleet", fleet.others, "another machine in DIABLO_FLEET"),
        program("ssh"),
    ),
    tools=TOOLS,
    hooks={
        "api prompt": ".charter:api",
        "charter end": ".charter:fleet_lines",
    },
    packs=(
        Pack(
            name="fleet",
            what="his machines, shells, waking and shutting down, restarting yourself",
            when="the line is about his computers or servers: whether one is up, waking, shutting down, running a command, or restarting Diablo",
            tools=("fleet_power", "restart_self", "wake_*", "focus_window", "stage_window"),
            text=".charter:pack",
            order=100,
        ),
    ),
    doc="docs/components.md",
)

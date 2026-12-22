from ...part import Pack, Part, Screen
from .tools import TOOLS

PART = Part(
    id="artifacts",
    title="Artifacts",
    order=315,
    tools=TOOLS,
    hooks={"shown in turn": ".artifacts:claim", "written beside": ".artifacts:about", "stored file": ".media:stored"},
    offers={"artifacts": ".artifacts", "media": ".media", "tool": ".tool"},
    tables=".store:TABLES",
    packs=(
        Pack(
            name="artifacts",
            what="pages, charts and code he keeps",
            when="the line asks to make, change, find or open something he keeps: a web page, a small tool or game, a document, a drawing, a chart, a table or a script, or carries a note naming an artifact",
            tools=("artifact_*",),
            text=".charter:ARTIFACTS",
            order=115,
        ),
    ),
    screens=(Screen("artifacts", "Artifacts", icon="artifacts", words="pages documents charts made", place=45),),
    routes=".routes:router",
    writable=(("*", "/v1/artifacts/"),),
    kept=("/v1/artifacts/take",),
    doc="docs/artifacts.md",
)

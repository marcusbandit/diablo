from ...part import Loop, Part, Uses

MODEL, EFFORT = "claude-opus-5-5", "medium"

PART = Part(
    id="dialogue",
    title="Talking to others",
    settings={"dialogue.model": MODEL, "dialogue.effort": EFFORT, "dialogue.keep_days": "90"},
    his=("dialogue.*",),
    keys=("dialogue",),
    uses=(Uses("dialogue.mind", "Calls and meetings", "dialogue.model", "dialogue.effort", model=MODEL, effort=EFFORT),),
    tables=".store:TABLES",
    routes=".routes:router",
    loops=(Loop("what was said with others", ".keeping:run"),),
    hooks={"restart reasons": ".keeping:restart_reasons"},
    doc="docs/dialogue.md",
)

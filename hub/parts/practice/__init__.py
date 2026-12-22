from ...part import Loop, Part, setting

PART = Part(
    id="practice",
    title="Language practice",
    order=180,
    needs=(
        setting("practice.language"),
    ),
    tools=("japanese_level", "japanese_coach"),
    packs=("japanese",),
    loops=(Loop("practice"),),
    rooms=("japanese",),
    used=("coach_sessions", "japanese_tries", "japanese_said"),
    doc="docs/learning.md",
    keys=("japanese", "practice"),
)

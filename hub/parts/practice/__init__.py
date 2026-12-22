from ...part import Loop, Part, setting
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="practice",
    title="Language practice",
    order=180,
    needs=(
        setting("practice.language"),
    ),
    tools=TOOLS,
    packs=("japanese",),
    loops=(Loop("practice", "...practice:run"),),
    rooms=("japanese",),
    used=("coach_sessions", "japanese_tries", "japanese_said"),
    settings=SETTINGS,
    doc="docs/learning.md",
    keys=("japanese", "practice"),
)

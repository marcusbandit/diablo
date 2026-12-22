from ...part import Part
from .tools import TOOLS

PART = Part(
    id="study",
    title="Study plan and calendar",
    order=320,
    modules=("calendar",),
    tools=TOOLS,
    packs=("study",),
    used=("calendar_entries", "study_plans"),
)

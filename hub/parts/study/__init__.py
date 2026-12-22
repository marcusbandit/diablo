from ...part import Part

PART = Part(
    id="study",
    title="Study plan and calendar",
    order=320,
    modules=("calendar",),
    packs=("study",),
    used=("calendar_entries", "study_plans"),
)

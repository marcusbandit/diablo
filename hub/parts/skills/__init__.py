from ...part import Part, Screen

PART = Part(
    id="skills",
    title="Skills",
    order=320,
    screens=(Screen("skills", "Skills", icon="skills", words="learned teach how to", place=42),),
    routes=".routes:router",
    doc="docs/learning.md",
)

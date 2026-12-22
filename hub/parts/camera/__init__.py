from ...part import Part, any_of, env
from .tools import TOOLS

PART = Part(
    id="camera",
    title="Room camera",
    order=130,
    needs=(
        any_of(env("DIABLO_CAMERA_URL"), env("DIABLO_STANDBY_URL"), label="DIABLO_CAMERA_URL"),
    ),
    tools=TOOLS,
    doc="docs/camera.md",
    routes=".routes:router",
)

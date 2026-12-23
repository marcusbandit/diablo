from ...part import ACT, Tool

TOOLS = (
    Tool(name="room_camera", does=ACT, run=".camera:tool", label="camera", private=True, locked=False, loaded=0, busy="the camera", order=200),
    Tool(name="room_guard", does=ACT, run=".guard:tool", label="room guard", private=True, locked=False, loaded=0, busy="the room guard", order=201),
)

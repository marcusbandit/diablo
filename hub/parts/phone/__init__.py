from ...part import Loop, Module, Pack, Part, Row, setting
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="phone",
    title="His phone",
    order=140,
    needs=(
        setting("phone.received", "a phone whose Diablo app has checked in"),
    ),
    modules=(Module("phone", ".phone", order=90),),
    tools=TOOLS,
    charter=".charter:CHARTER",
    packs=(
        Pack(
            name="phone",
            what="making his phone act, calls, alarms, navigation, the running trip, the camera and the guard in his room",
            when="the line wants his phone to do something: call or text someone, navigate, set an alarm or timer, open an app, asks how long the drive or ride he is on right now takes, or wants the camera or the guard in his room off or on",
            tools=("phone_trip", "phone_command", "phone_recipe*", "phone_hooks", "desk_call", "room_camera", "room_guard"),
            text=".charter:pack",
            order=30,
        ),
    ),
    loops=(Loop("bedtime", ".bedtime:run"), Loop("wake-up", ".wakeup:run")),
    hooks={"reminder": ".wakeup:due", "asleep": ".wakeup:asleep", "phone command": ".phone:send", "phone report": ".status:ask_phone",
           "last phone report": ".reports:last", "phone that reports": ".reports:sender",
           "under way": ".phone:under_way"},
    offers={"phone": ".phone", "bedtime": ".bedtime", "reports": ".reports"},
    settings=SETTINGS,
    doc="docs/phone.md",
    routes=".routes:router",
    writable=(("POST", "/v1/phone/report"),),
    open_routes=".routes:opened",
    setup=("/v1/phone/report", "/api/phone", "/api/events", "/v1/wake/{file}"),
    page=(
        Row("bedtime.reading", "speaks", "Bedtime reminder"),
        Row("wake.routine", "speaks", "Wakes you up"),
    ),
    keys=("bedtime", "wake", "phone"),
)

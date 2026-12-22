from ...part import Field, Loop, Module, Panel, Part, Trigger, program
from .settings import SETTINGS

PART = Part(
    id="network",
    title="Network panel",
    order=240,
    needs=(
        program("tailscale"),
    ),
    modules=(Module("network", ".network", order=160),),
    panels=(Panel("home", "network", order=10),),
    settings=SETTINGS,
    loops=(Loop("devices", ".coming:run"),),
    triggers=(
        Trigger("network.device", "A device comes or goes", "A device on his own network went offline or came back, and stayed so for some minutes.",
                fields=(Field("device", "Device"), Field("state", "State", (("offline", "Offline"), ("online", "Online")))), own=True, order=50),
    ),
    offers={"network": ".network"},
)

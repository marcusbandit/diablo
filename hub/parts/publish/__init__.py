from ...part import Pack, Part, Screen, check, component
from .settings import SETTINGS
from .tools import TOOLS


def ready():
    from . import online

    return online.ready()


PART = Part(
    id="publish",
    title="Online",
    order=318,
    needs=(component("artifacts"), component("connections"), check("publish", ready, "to be connected to a host on the Online page of the web app")),
    settings=SETTINGS,
    tables=".store:TABLES",
    tools=TOOLS,
    screens=(Screen("publish", "Online", icon="web", words="publish share web site page cloudflare link", place=47, setup=True),),
    routes=".routes:router",
    setup=("/v1/publish", "/v1/publish/connect", "/v1/publish/disconnect"),
    his=("publish.*",),
    packs=(
        Pack(
            name="publish",
            what="putting an artifact online",
            when="he wants to share a page, document, drawing or chart with others by an address, or asks what is online",
            tools=("publish_put", "publish_down", "publish_list"),
            text=".charter:pack",
            order=117,
        ),
    ),
    doc="docs/publish.md",
)

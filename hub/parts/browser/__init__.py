from ...part import NUMBER, TEXT, Loop, Pack, Part, Row, Screen, check, component
from .settings import SETTINGS
from .tools import TOOLS


def ready():
    from . import link

    return link.ready()


PART = Part(
    id="browser",
    title="His own browser",
    order=335,
    needs=(component("connections"), check("browser", ready, "to be set up on the Browser page of the web app")),
    settings=SETTINGS,
    tables=".store:TABLES",
    tools=TOOLS,
    screens=(Screen("browser", "Browser", icon="browser", words="web chrome site page internet", place=44, setup=True),),
    routes=".routes:router",
    setup=("/v1/browser", "/v1/browser/setup", "/v1/browser/use"),
    kept=("/v1/browser/stop",),
    his=("browser.*",),
    loops=(Loop("browser", ".setup:keep"),),
    hooks={"setting changed": ".setup:switched"},
    packs=(
        Pack(
            name="browser",
            what="your own web browser",
            when="he names a site, or a page needs a login or a real browser",
            tools=("browser_*",),
            text=".charter:pack",
            order=105,
        ),
    ),
    page=(
        Row("browser.minutes", "himself", "Time in his browser for one answer", NUMBER, low=1, high=60, step=1, unit="min"),
        Row("browser.only", "himself", "Only sites his browser opens", TEXT),
        Row("browser.never", "himself", "Sites his browser never opens", TEXT),
    ),
    doc="docs/browser.md",
)

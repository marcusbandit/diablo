from ...part import CHOICE, NUMBER, Loop, Pack, Part, Row, Screen, check, component
from .catalog import PICTURE, VIDEO, choices
from .settings import SETTINGS
from .tools import TOOLS


def ready():
    from . import making

    return making.ready()


PART = Part(
    id="pictures",
    title="Pictures and videos",
    order=316,
    needs=(component("artifacts"), check("pictures", ready, "to be turned on on the Pictures page of the web app")),
    settings=SETTINGS,
    tables=".store:TABLES",
    tools=TOOLS,
    screens=(Screen("pictures", "Pictures", icon="picture", words="image photo draw video film", place=46, setup=True),),
    page=(
        Row("pictures.model", "himself", "Makes pictures with", CHOICE, choices(PICTURE), usable=".catalog:usable"),
        Row("pictures.video_model", "himself", "Makes videos with", CHOICE, choices(VIDEO), usable=".catalog:usable"),
        Row("pictures.day_cap", "himself", "Daily limit for pictures and videos", NUMBER, low=0, high=50, step=0.5, unit="$"),
    ),
    routes=".routes:router",
    setup=("/v1/pictures",),
    his=("pictures.*",),
    loops=(Loop("pictures", ".making:keep", unfinished=".making:unfinished"),),
    packs=(
        Pack(
            name="pictures",
            what="making pictures and videos",
            when="he asks for a picture, a photo, a drawing or a video to be made or changed",
            tools=("picture_make", "video_make"),
            text=".charter:pack",
            order=116,
        ),
    ),
    doc="docs/pictures.md",
)

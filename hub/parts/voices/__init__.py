from ...part import Pack, Part, Row, check
from .settings import SETTINGS
from .tools import TOOLS


def key():
    from ... import fishaudio, settings

    return bool(fishaudio.key(settings.peek))


PART = Part(
    id="voices",
    title="Fish Audio voices",
    order=220,
    needs=(
        check("fish key", key, "a Fish Audio key: fish.api_key or FISH_API_KEY"),
    ),
    tools=TOOLS,
    settings=SETTINGS,
    packs=(
        Pack(
            name="voice",
            what="voices and how you sound, recordings of his wake words",
            when="the line is about how the assistant sounds, its voice, or recordings of its name being said",
            tools=("catalogue_voice", "review_wake_clips", "play_at_desk"),
            text=".charter:pack",
            order=90,
        ),
    ),
    hooks={
        "turn note": ".turns:note",
        "reply voice": ".turns:voice",
    },
    doc="docs/voice.md",
    page=(
        Row("voice.vibes", "voice", "Voice matches the mood"),
    ),
    keys=("fish",),
)

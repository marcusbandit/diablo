from ...part import Part, Row, check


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
    tools=("choose_voice", "catalogue_voice"),
    packs=("voice",),
    doc="docs/voice.md",
    page=(
        Row("voice.vibes", "voice", "Voice matches the mood"),
    ),
    keys=("fish",),
)

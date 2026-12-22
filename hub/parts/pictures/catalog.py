"""The models that make pictures and videos through a key the hub already has a place for, and what each one takes.

The prices are the providers' own, read on CHECKED: openrouter.ai/api/v1/images/models/<id>/endpoints and
/api/v1/videos/models, and ai.google.dev/gemini-api/docs/pricing. A picture is made at 1K and a video at 720p with
sound. What a call really cost comes back with it from OpenRouter and is what counts afterwards.
"""

from dataclasses import dataclass

CHECKED = "2026-12-22"
PICTURE, VIDEO = "image", "video"
SHAPES = {PICTURE: {"square": "1:1", "wide": "16:9", "tall": "9:16"}, VIDEO: {"wide": "16:9", "tall": "9:16"}}
RESOLUTION = {PICTURE: "1K", VIDEO: "720p"}
KEYS = {PICTURE: "pictures.model", VIDEO: "pictures.video_model"}
USUAL_SECONDS = 5


@dataclass(frozen=True)
class Model:
    provider: str
    model: str
    name: str
    kind: str
    # Dollars for one picture, or for one second of video.
    price: float
    # Dollars for each picture it is given to work from.
    given: float = 0.0
    seconds: tuple = ()

    @property
    def id(self):
        return f"{self.provider}:{self.model}"

    def cost(self, seconds=0, given=0):
        """What one call costs in dollars, by the provider's list."""
        return round(self.price * (seconds if self.kind == VIDEO else 1) + self.given * given, 6)


PROVIDERS = {"openrouter": "OpenRouter", "gemini": "Gemini"}
MODELS = (
    Model("openrouter", "google/gemini-nano-banana-3", "Nano Banana 3", PICTURE, 0.0336, 0.0017),
    Model("openrouter", "bytedance-seed/seedream-5-5", "Seedream 5.5", PICTURE, 0.02, 0.008),
    Model("openrouter", "google/gemini-3-pro-image", "Nano Banana Pro", PICTURE, 0.134, 0.0023),
    Model("gemini", "gemini-nano-banana-3", "Nano Banana 3", PICTURE, 0.0336, 0.0017),
    Model("gemini", "gemini-3-pro-image", "Nano Banana Pro", PICTURE, 0.134, 0.0023),
    Model("openrouter", "google/gemini-omni-1.2-flash", "Gemini Omni 1.2 Flash", VIDEO, 0.069504, 0.0017, tuple(range(3, 16))),
    Model("openrouter", "google/veo-3.1-lite", "Veo 3.1 Lite", VIDEO, 0.05, 0.0, (4, 6, 8)),
    Model("openrouter", "x-ai/grok-imagine-video-1.5-lite", "Grok Imagine 1.5 Lite", VIDEO, 0.03, 0.01, tuple(range(1, 16))),
)
BY_ID = {model.id: model for model in MODELS}


def money(value):
    """A price as he reads it: a tenth of a cent below ten cents, a cent above."""
    return f"${value:.2f}" if value >= 0.0995 or value == 0 else f"${value:.3f}"


def priced(model):
    """The price as it stands beside the model."""
    if model.kind == PICTURE:
        return f"{money(model.price)} a picture"
    return f"{money(model.price)} a second"


def choices(kind):
    """The (value, label) pairs of the settings page, each with its price."""
    return tuple((model.id, f"{model.name} on {PROVIDERS[model.provider]}, {priced(model)}") for model in MODELS if model.kind == kind)


def keyed(provider):
    from ... import llm, settings

    return bool(settings.get(llm.provider_key(provider, "api_key")))


def usable(model_id):
    """Whether the provider of a model has a key."""
    model = BY_ID.get(model_id)
    return model is not None and keyed(model.provider)


def picked(kind):
    """The model he picked, or the first one that has a key when that one has none; None when no provider has one."""
    from ... import settings

    chosen = BY_ID.get(str(settings.get(KEYS[kind]) or ""))
    ready = [model for model in ([chosen] if chosen else []) + list(MODELS) if model.kind == kind and keyed(model.provider)]
    return ready[0] if ready else None

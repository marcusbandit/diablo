"""Which speech to text backends the settings name, in the order they are asked (hub/stt.py)."""

from . import settings

LEGACY = {"base_url": "transcription_base_url", "api_key": "transcription_api_key",
          "model": "transcription_model"}


def stored():
    """Every transcription setting there is, read in one go."""
    return {key: value for key, value in settings.get_all().items() if key.startswith("transcription")}


def _get(values, key):
    return values.get(key) or settings.DEFAULTS.get(key, "")


def order(values=None, caller=""):
    values = values if values is not None else stored()
    raw = _get(values, f"transcription.{caller}.backends") if caller else ""
    raw = raw or _get(values, "transcription.backends")
    return [name.strip() for name in str(raw).split(",") if name.strip()]


def backend(name, values=None):
    values = values if values is not None else stored()

    def pick(field):
        value = _get(values, f"transcription.{name}.{field}")
        if not value and name == "cloud" and field in LEGACY:
            value = _get(values, LEGACY[field])
        return str(value or "").strip()

    try:
        timeout = float(pick("timeout") or 120)
    except ValueError:
        timeout = 120.0
    return {
        "name": name,
        "base_url": pick("base_url").rstrip("/"),
        "api_key": pick("api_key"),
        "model": pick("model"),
        "checked": pick("health").lower() in ("on", "true", "1", "yes"),
        "timeout": timeout,
        "kind": pick("kind").lower() or "openai",
    }


def configured(values=None, caller=""):
    values = values if values is not None else stored()
    found = (backend(name, values) for name in order(values, caller))
    return [b for b in found if b["base_url"] and b["model"] and b["api_key"]]

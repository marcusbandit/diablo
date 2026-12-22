"""The keys of the services he uses: typed once, checked with a real call, never shown again (docs/api.md, Keys).

A key is stored only after its service took it. A new address drops the old key, so a key never goes to an address it
was not typed for. Nothing here answers a key, a part of one, or an error that could hold one.
"""

import logging
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from . import brainlist, components, events, fishaudio, llm, settings, usage
from .brainlist import Problem

logger = logging.getLogger(__name__)

TIMEOUT_S = 15
NEW_ID = re.compile(r"^[a-z][a-z0-9-]{1,23}$")
CARTESIA_VERSION = usage.CARTESIA_VERSION


@dataclass(frozen=True)
class Service:
    """One key outside the model providers. check(key) raises httpx.HTTPError when the service does not take it."""
    id: str
    name: str
    group: str
    key: str
    page: str
    check: object
    # What else has to be set for the key to be used, as {setting: value}.
    also: tuple = ()


def _get(url, headers, params=None):
    reply = httpx.get(url, headers=headers, params=params, timeout=TIMEOUT_S)
    reply.raise_for_status()


def _groq(key):
    _get(str(settings.get("transcription_base_url")).rstrip("/") + "/models", llm.headers(key))


def _cartesia(key):
    _get(f"{usage.CARTESIA}/voices", {"X-API-Key": key, "Cartesia-Version": CARTESIA_VERSION}, {"limit": 1})


def _cartesia_admin(key):
    start, end = usage.billing_period(usage.time.time(), usage.renews_day())
    _get(f"{usage.CARTESIA}/usage/credits", {"Authorization": f"Bearer {key}", "Cartesia-Version": CARTESIA_VERSION},
         {"start_ts": usage._stamp(start.astimezone()), "end_ts": usage._stamp(end.astimezone())})


def _elevenlabs(key):
    try:
        _get("https://api.elevenlabs.io/v1/models", {"xi-api-key": key})
    except httpx.HTTPStatusError as error:
        # A key made for speech to text alone may not list the models. It is a good key all the same.
        if "missing_permissions" not in error.response.text:
            raise


SERVICES = (
    Service("fish", "Fish Audio", "voice", "fish.api_key", "https://fish.audio/app/api-keys/",
            lambda key: fishaudio.spend(key, TIMEOUT_S)),
    Service("cartesia", "Cartesia", "voice", "tts_api_key", "https://play.cartesia.ai/keys", _cartesia,
            also=(("tts_provider", "cartesia"),)),
    Service("transcription", "Groq", "voice", "transcription_api_key", "https://console.groq.com/keys", _groq),
    Service("elevenlabs", "ElevenLabs", "voice", "transcription.eleven.api_key",
            "https://elevenlabs.io/app/settings/api-keys", _elevenlabs),
    Service("openrouter-usage", "OpenRouter management key", "usage", "usage.openrouter.management_key",
            "https://openrouter.ai/settings/management-keys",
            lambda key: _get(f"{usage.OPENROUTER}/credits", llm.headers(key))),
    Service("cartesia-usage", "Cartesia admin key", "usage", "usage.cartesia.admin_key",
            "https://play.cartesia.ai/keys/admin", _cartesia_admin),
)
BY_ID = {service.id: service for service in SERVICES}
# The usage card (hub/usage.py) that reads with the key, by the setting that holds it.
CARDS = {"provider.openrouter.api_key": "openrouter", "usage.openrouter.management_key": "openrouter",
         "llm_api_key": "fireworks", "fish.api_key": "fish", "usage.cartesia.admin_key": "cartesia"}


def _name(service):
    if service.id != "transcription":
        return service.name
    host = urlsplit(str(settings.get("transcription_base_url"))).hostname or ""
    return service.name if host == "api.groq.com" else host or service.name


def _service_row(service):
    return {"id": service.id, "name": _name(service), "group": service.group, "key": service.key,
            "set": bool(settings.get(service.key)), "keyless": False, "page": service.page, "address": None,
            "can_move": False, "can_remove": False}


def _provider_row(row):
    preset = any(row.id == each.id for each in brainlist.PROVIDERS)
    return {"id": row.id, "name": row.name, "group": "models", "key": llm.provider_key(row.id, "api_key"),
            "set": bool(settings.get(llm.provider_key(row.id, "api_key"))), "keyless": row.keyless, "page": row.page or None,
            "address": brainlist._address(row.id), "can_move": not preset or row.id == "ollama",
            "can_remove": not preset and row.id != llm.DEFAULT_PROVIDER}


def listing():
    return [_provider_row(row) for row in brainlist.providers()] + [_service_row(service) for service in SERVICES]


def _refused(name, error):
    status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else 0
    if status in (400, 401, 403):
        return Problem(400, f"{name} refused the key. It was not saved.")
    if status:
        return Problem(502, f"{name} answered with an error ({status}). The key was not saved.")
    return Problem(502, f"{name} could not be reached. The key was not saved.")


def _checked_address(address):
    address = str(address).strip().rstrip("/")
    parts = urlsplit(address)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query or parts.fragment \
            or len(address) > 300:
        raise Problem(400, "That is not a web address.")
    return address


def _checked_key(key):
    key = str(key or "").strip()
    if len(key) > 500 or any(not 32 < ord(letter) < 127 for letter in key):
        raise Problem(400, "That does not look like a key.")
    return key


def _provider(sid, address):
    """The provider the id names, or a new one when it comes with an address."""
    found = next((row for row in brainlist.providers() if row.id == sid), None)
    found = found or next((row for row in brainlist.PROVIDERS if row.id == sid), None)
    if found is not None:
        return found
    if not address or not NEW_ID.match(sid) or sid == brainlist.CLAUDE or sid in BY_ID:
        raise Problem(404, "no such service")
    return brainlist.Provider(sid, sid.capitalize(), keyless=True)


def _save_provider(sid, key, address):
    row = _provider(sid, address)
    before = brainlist._address(sid)
    preset = any(sid == each.id for each in brainlist.PROVIDERS) and sid != "ollama"
    where = _checked_address(address) if address else before
    if preset and where != before:
        raise Problem(400, f"{row.name} keeps its own address.")
    if not where:
        raise Problem(400, f"{row.name} needs an address.")
    moved = where != before
    key = key or ("" if moved else str(settings.get(llm.provider_key(sid, "api_key")) or ""))
    known = brainlist.HOSTS.get(brainlist._host(where))
    if not key and (known or not (row.keyless or moved)):
        raise Problem(400, "Type the key first.")
    try:
        _get(where + ((known or row).key_check or "/models"), llm.headers(key))
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        logger.warning("%s did not take a key: %s", sid, type(error).__name__)
        raise _refused(row.name if not moved else brainlist._host(where), error) from None
    return {llm.provider_key(sid, "base_url"): where, llm.provider_key(sid, "api_key"): key}


def _save_service(service, key, address):
    if address:
        raise Problem(400, f"{service.name} keeps its own address.")
    if not key:
        raise Problem(400, "Type the key first.")
    try:
        service.check(key)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
        logger.warning("%s did not take a key: %s", service.id, type(error).__name__)
        raise _refused(_name(service), error) from None
    return {service.key: key, **dict(service.also)}


def save(sid, key="", address=""):
    """Checks a key, and an address when one comes with it, against the service and stores them. Answers listing()."""
    key = _checked_key(key)
    writes = _save_service(BY_ID[sid], key, address) if sid in BY_ID else _save_provider(sid, key, address)
    _write(writes)
    return listing()


def remove(sid):
    """Forgets a key, and a provider he added himself with it. Refused for what answers him now."""
    if sid in BY_ID:
        unused = {key: settings.DEFAULTS.get(key, "") for key, value in BY_ID[sid].also if settings.get(key) == value}
        _write({BY_ID[sid].key: "", **unused})
        return listing()
    row = brainlist.provider(sid)
    if brainlist.current() == sid:
        raise Problem(409, f"{row.name} answers him now. Pick another interface first.")
    writes = {llm.provider_key(sid, "api_key"): ""}
    if _provider_row(row)["can_remove"]:
        writes.update({llm.provider_key(sid, "base_url"): "", llm.provider_key(sid, "model"): ""})
    _write(writes)
    return listing()


def _write(writes):
    """Stores them. A key whose address moves is dropped first, so no call in between takes the old one there."""
    before = components.showing()
    for key, value in writes.items():
        if key.endswith("base_url") and str(settings.get(key)).rstrip("/") != value:
            for old in settings.keys_for(key):
                settings.set_setting(old, "")
    for key, value in writes.items():
        settings.set_setting(key, value)
    components.forget()
    if components.showing() != before:
        events.publish({"kind": "sections"})
    for card in {CARDS[key] for key in writes if key in CARDS}:
        usage.reread(card)

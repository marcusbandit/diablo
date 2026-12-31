import logging
import re
import threading

from . import db, fleet, localenv, models, parts, personas

logger = logging.getLogger(__name__)

DEFAULTS = {
    "llm_base_url": "https://api.fireworks.ai/inference/v1",
    "llm_api_key": "",
    "llm_model": "accounts/fireworks/models/glm-5p3-flash",
    "gate_base_url": "",
    "gate_api_key": "",
    "transcription_base_url": "https://api.groq.com/openai/v1",
    "transcription_api_key": "",
    "transcription_model": "whisper-large-v3-turbo",
    "transcription.backends": "local,cloud",
    "transcription.local.base_url": localenv.get("DIABLO_STT_URL") or (
        f"http://{localenv.host(fleet.by_role('desktop'))}:8757/v1" if fleet.by_role("desktop") else ""),
    "transcription.local.model": "large-v3-turbo",
    "transcription.local.health": "on",
    "transcription.local.timeout": "60",
    "transcription.cloud.health": "off",
    "transcription.eleven.base_url": "https://api.elevenlabs.io/v1",
    "transcription.eleven.model": "scribe_v3",
    "transcription.eleven.kind": "elevenlabs",
    "transcription.eleven.health": "off",
    "transcription.eleven.timeout": "30",
    "transcription.phone.backends": "",
    "tts_provider": "none",
    "tts_api_key": "",
    "tts_model": "sonic-latest",
    "tts_voice_id": "",
    "milim.voice_id": "",
    "kokoro.voice": "bm_george",
    "kokoro.ja_voice": "jm_kumo",
    "milim.kokoro_voice": "af_heart",
    "milim.kokoro_ja_voice": "jf_alpha",
    "tts.order": "fish,cartesia,openai,kokoro,piper",
    "fish.api_key": "",
    "fish.model": personas.FISH_MODEL,
    "fish.voice_id": personas.FISH_DEFAULTS[personas.DIABLO],
    "milim.fish_voice_id": personas.FISH_DEFAULTS[personas.MILIM],
    "fish.latency": "balanced",
    "fish.speed": personas.FISH_SPEED_DEFAULTS[personas.DIABLO],
    "milim.fish_speed": personas.FISH_SPEED_DEFAULTS[personas.MILIM],
    "fish.volume": "0",
    "speech_rate": "1.0",
    "rank.imp": "",
    "rank.baron": "",
    "rank.marquis": "",
    "rank.duke": "",
    "rank.lord": "",
    "speaking_mode": "off",
    "brain.backend": "claude",
    "brain.claude.model": "claude-sonnet-5-5",
    "brain.claude.effort": "medium",
    "brain.tools": "hub",
    "brain.sandbox": "on",
    "brain.writes": "~/Obsidian, ~/Pictures, ~/Documents, ~/Downloads, ~/Music, ~/Videos",
    "brain.fallback": "api",
    "brain.fallback.gemini": "openrouter|google/gemini-3.8-flash",
    "brain.api.provider": "",
    "brain.api.effort": "low",
    "route.max_tier": "chat",
    "brain.scheduled": "",
    "reply.model": "claude-opus-5-5|medium",
    "provider.openrouter.base_url": "https://openrouter.ai/api/v1",
    "provider.openai.base_url": "https://api.openai.com/v1",
    "provider.gemini.base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
    "provider.groq.base_url": "https://api.groq.com/openai/v1",
    "provider.mistral.base_url": "https://api.mistral.ai/v1",
    "provider.ollama.base_url": "http://127.0.0.1:11434/v1",
    "restart.allowed": "on",
    "restart.min_interval_s": "300",
    "lock.enabled": "on",
    "lock.host": fleet.by_role("desktop"),
    "origin.laptops": ",".join(fleet.with_role("laptop")),
    "jev.again_ms": "450",
    "voice.intro": "on",
    "voice.intro_budget_ms": "2000",
    "voice.say_early": "on",
    "voice.short_quiet": "off",
    "headstart.enabled": "on",
    "headstart.dropped_per_hour": "20",
    "headstart.limit_share": "80",
    "learn.skills": "on",
    "learn.facts": "on",
    "tasks.waiting_bare_s": "3600",
    "hearing.words": "",
    "usage.claude.plan_month": "",
    "usage.fish.credit_start": "",
    "usage.fish.topup_at": "",
    "usage.fish.topup_adds": "",
    "usage.fish.spent_before": "",
    "usage.openrouter.topup_at": "",
    "usage.openrouter.topup_adds": "",
    "usage.openrouter.management_key": "",
    "usage.cartesia.monthly_credits": "",
    "usage.cartesia.renews_day": "",
    "usage.cartesia.admin_key": "",
    "upcoming.enabled": "on",
    "upcoming.horizon_h": "24",
    "upcoming.sleep_h": "12",
}
DEFAULTS.update(parts.settings(DEFAULTS))


BRAIN_BACKENDS = ("claude", "api")
SECRET_RE = re.compile(r"(?:^|[._])(?:api_?key|key|token|secret|password|passwd|cookies?|credentials?)$", re.I)


def secret(key):
    """Whether a setting holds a key or a password, which a paired device may set and never read."""
    return bool(SECRET_RE.search(str(key or "")))


def brain_backend():
    chosen = str(get("brain.backend") or "claude").strip().lower()
    return chosen if chosen in BRAIN_BACKENDS else "claude"


class Unread(threading.local):
    """Whether a setting could not be read in this thread since somebody set this back (hub/components.py)."""

    failed = False


unread = Unread()


def get(key):
    try:
        value = db.get_setting(key)
    except Exception:
        unread.failed = True
        raise
    if value is None or value == "":
        return DEFAULTS.get(key, "")
    return models.setting(key, value)


def stored():
    """The settings somebody set, as they are read."""
    return [{"key": row["key"], "value": models.setting(row["key"], row["value"])} for row in db.get_all_settings()]


def peek(key):
    """get(), or nothing while no database is open."""
    try:
        return get(key)
    except Exception:
        return ""


def lock_host():
    """The box whose screen lock counts: the lock.host setting, else the desktop in DIABLO_FLEET, else none."""
    return str(peek("lock.host") or "").strip() or fleet.by_role("desktop")


def desktop_host():
    """The desktop box: the desktop.host setting, else the host the screen lock is read on."""
    return str(peek("desktop.host") or "").strip() or lock_host()


def get_all():
    merged = dict(DEFAULTS)
    merged.update((row["key"], row["value"]) for row in stored())
    return merged


def readable():
    """(settings, secrets) for a paired device: everything but the keys, and for each key whether it is set."""
    merged = get_all()
    secrets = {key: bool(value) for key, value in merged.items() if secret(key)}
    return {key: value for key, value in merged.items() if key not in secrets}, secrets


def keys_for(key):
    """The keys the hub sends to the address this setting holds. Empty for any other setting."""
    name = str(key or "")
    if not name.endswith("base_url"):
        return []
    keys = [name[:-len("base_url")] + "api_key"]
    if name == "transcription.cloud.base_url":
        keys.append("transcription_api_key")
    return keys


# Held while an address and the key that goes to it change together (here and in hub/keys.py).
KEYS_LOCK = threading.RLock()


def moved_by_device(key, value):
    """A paired device points an address somewhere else: the keys that went to the old one are dropped, so none is
    ever sent to an address the device picked. Answers the keys dropped."""
    with KEYS_LOCK:
        keys = keys_for(key)
        before = get(key)
        set_setting(key, value)
        if not keys or str(get(key)).strip().rstrip("/") == str(before).strip().rstrip("/"):
            return []
        dropped = [name for name in keys if get(name)]
        for name in dropped:
            db.set_setting(name, "")
        return dropped


def machine_only(key):
    """Addresses that get a login kept outside the settings, so a paired device may not move them."""
    name = str(key or "")
    return name.startswith("t3.") and name.endswith(".url")


def held(key):
    """Whether only he may write a setting: one that says who he is, since his yes in Telegram counts by his chat, or one that says
    what a tool may do without him (hub/permissions.py)."""
    return str(key or "") == "gate.tools" or str(key or "") in parts.guarded()


STEERS = ("brain.", "llm_", "provider.", "route.", "gate_")


def steers(key):
    """Whether a setting says what answers him or what that may touch (devices.steers)."""
    name = str(key or "").strip()
    return name.lower().startswith(STEERS) or name in models_kept()


def models_kept():
    """The settings that name the model a part of the hub works with (hub/brainlist.py)."""
    from . import brainlist

    return {key for part in brainlist.PARTS for key in (part.key, part.effort_key) if key}


def keyed(key):
    """Whether a setting is a key, or the address one is sent to."""
    return secret(key) or str(key or "").strip().endswith("base_url")


def minds(key):
    """Whether a setting says who may speak at the desk, or whether his line is read as an answer."""
    return str(key or "").strip().lower() in ("lock.enabled", "lock.host", "questions.judge")


def set_setting(key, value):
    db.set_setting(key, models.setting(key, value))


def retire_models():
    """Moves the stored model settings that name Haiku to Opus, at start. Answers the keys it moved."""
    moved = models.moved(db.get_all_settings())
    for key, value in moved:
        db.set_setting(key, value)
        logger.info("the setting %s named a retired model, it is %s now", key, value)
    return [key for key, _ in moved]


def is_on(value):
    return str(value or "").strip().lower() not in ("0", "off", "false", "no", "")

import logging
import re
import threading

from . import db, fishaudio, fleet, localenv, models, parts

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
    "fish.model": fishaudio.MODEL,
    "fish.voice_id": fishaudio.VOICE,
    "milim.fish_voice_id": fishaudio.MILIM_VOICE,
    "fish.latency": "balanced",
    "fish.speed": str(fishaudio.SPEED),
    "milim.fish_speed": str(fishaudio.MILIM_SPEED),
    "fish.volume": "0",
    "speech_rate": "1.0",
    "rank.imp": "",
    "rank.baron": "",
    "rank.marquis": "",
    "rank.duke": "",
    "rank.lord": "",
    "telegram_bot_token": "",
    "delivery.telegram": "replies",
    "speaking_mode": "off",
    "brain.backend": "claude",
    "brain.claude.model": "claude-sonnet-5-5",
    "brain.claude.effort": "medium",
    "brain.fallback": "api",
    "brain.fallback.gemini": "openrouter|google/gemini-3.8-flash",
    "brain.api.provider": "",
    "brain.api.effort": "low",
    "route.max_tier": "chat",
    "brain.scheduled": "",
    "provider.openrouter.base_url": "https://openrouter.ai/api/v1",
    "provider.openai.base_url": "https://api.openai.com/v1",
    "provider.gemini.base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
    "provider.groq.base_url": "https://api.groq.com/openai/v1",
    "provider.mistral.base_url": "https://api.mistral.ai/v1",
    "provider.ollama.base_url": "http://127.0.0.1:11434/v1",
    "restart.allowed": "on",
    "restart.min_interval_s": "300",
    "t3.environments": ",".join(fleet.t3_hosts()),
    "t3.auto_settle": "on",
    "network.home_subnet": localenv.home_subnet(),
    "network.phone": "",
    "network.kinds": "",
    "fleet.url": localenv.get("DIABLO_FLEET_URL"),
    "lock.enabled": "on",
    "lock.host": fleet.by_role("desktop"),
    "origin.laptops": ",".join(fleet.with_role("laptop")),
    "voice.intro": "on",
    "voice.vibes": "on",
    "voice.vibes_chance": "0.15",
    "voice.intro_budget_ms": "2000",
    "japanese.mix": "on",
    "japanese.level": "0",
    "japanese.days_per_level": "21",
    "japanese.green_days": "3",
    "japanese.coach": "off",
    "japanese.grammar": "on",
    "japanese.accent": "on",
    "japanese.tutor": "fireworks|accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast|medium",
    "practice.language": "ja",
    "practice.length": "0",
    "practice.kinds": "",
    "ears.silence_s": "2.0",
    "ears.silence_open_s": "4.5",
    "ears.silence_long_s": "4.5",
    "ears.silence_think_s": "7.0",
    "ears.go_on_s": "5",
    "ears.silence_short_s": "1.0",
    "ears.turn_max_s": "480",
    "ears.loop_turn_max_s": "90",
    "ears.adaptive": "1",
    "ears.own_voice_end": "1",
    "ears.own_speech_gate": "1",
    "ears.own_speech_tail_s": "0.35",
    "ears.barge": "1",
    "ears.barge_floor_db": "-42",
    "ears.barge_floor_named_db": "-34",
    "learn.skills": "on",
    "learn.facts": "on",
    "workout.session_gap_min": "20",
    "workout.per_day": "3",
    "workout.window": "10:00-20:00",
    "workout.rest_day": "sun",
    "tasks.waiting_bare_s": "3600",
    "hearing.words": "",
    "proactive.enabled": "on",
    "proactive.quiet_min": "20",
    "proactive.active_min": "5",
    "proactive.cooldown_min": "75",
    "proactive.daily_cap": "3",
    "proactive.night": "23:00-09:00",
    "proactive.poll_s": "60",
    "proactive.after_turn_min": "5",
    "usage.watch": "on",
    "usage.watch_min": "15",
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
    "selftest.enabled": "on",
    "selftest.every_min": "45",
    "selftest.units": localenv.get("DIABLO_SELFTEST_UNITS") or (
        "system:diablo-hub,diablo-door,diablo-reminders,mail-code-monitor,diablo-standby,diablo-ears,diablo-presence,"
        "diablo-fast,diablo-pool,diablo-stt,diablo-stagehand,pushup,fleet-web,vitals-agent"
    ),
    "selftest.repeat": "3",
    "selftest.retest_s": "90",
    "selftest.disk_pct": "90",
    "selftest.mem_pct": "8",
    "selftest.phone_stale_h": "24",
    "selftest.fix": "on",
    "selftest.fix_envs": localenv.get("DIABLO_SELFTEST_FIX_ENVS"),
    "selftest.fix_model": "claude-opus-5-6",
    "selftest.fix_effort": "high",
    "selftest.fix_backoff_h": "6",
    "selftest.fix_attempts": "3",
    "selftest.quiet_h": "6",
    "selftest.speak": "on",
    "mail.announce": "on",
    "mail.announce_spoken": "on",
    "asks.desk": "on",
    "checkins.meal": "on",
    "checkins.github": "on",
    "checkins.t3": "on",
    "checkins.creatine": "on",
    "checkins.creatine_buffer_min": "4",
    "checkins.creatine_remind_min": "30",
    "checkins.meal_usual": "19:00",
    "checkins.meal_grace_min": "60",
    "checkins.meal_gap_h": "12",
    "checkins.meal_long_h": "16",
    "checkins.meal_wake": "12:00",
    "checkins.meal_wake_h": "4",
    "checkins.meal_settle_h": "2",
    "checkins.meal_rest_h": "3",
    "checkins.meal_two_by": "13:00",
    "checkins.meal_second_h": "6",
    "checkins.meal_again_min": "120",
    "checkins.meal_daily_cap": "3",
    "checkins.meal_talk_min": "90",
    "checkins.github_poll_min": "5",
    "checkins.github_self": "",
    "reminders.speak": "on",
    "reminders.fit": "on",
    "upcoming.enabled": "on",
    "upcoming.horizon_h": "24",
    "upcoming.sleep_h": "12",
    "bedtime.reading": "on",
    "bedtime.browsers": "on",
    "bedtime.after_min": "15",
    "bedtime.again_min": "20",
    "bedtime.poll_min": "3",
    "bedtime.idle_min": "10",
    "bedtime.never": "11:00-02:00",
    "bedtime.lights_out": "03:15",
    "wake.routine": "on",
    "wake.time": "",
    "wake.min_sleep_h": "7.5",
    "wake.latest": "14:00",
    "wake.escalate_min": "15",
    "wake.recheck_min": "5",
    "wake.look_min": "10",
    "wake.still_min": "45",
    "wake.night_from": "21:00",
    "wake.lights_off": "on",
    "wake.hold_reminders": "on",
    "wake.playlist": "",
    "health.keep_days": "400",
    "food.target_kcal": "",
    "meals.creatine_g_per_ml": "0.6",
    "food.deficit_kcal": "300",
    "food.service_pct": "11",
    "food.service_min_kr": "9",
    "food.service_max_kr": "26",
    "food.small_order_kr": "75",
    "food.small_order_fee_kr": "9",
    "food.uber_one_until": "",
    "food.uber_one_min_kr": "100",
    "food.delivery_guess_kr": "39",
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


def get(key):
    value = db.get_setting(key)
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


def set_setting(key, value):
    db.set_setting(key, models.setting(key, value))


def retire_models():
    """Moves the stored model settings that name Haiku to Opus, at start. Answers the keys it moved."""
    moved = models.moved(db.get_all_settings())
    for key, value in moved:
        db.set_setting(key, value)
        logger.info("the setting %s named a retired model, it is %s now", key, value)
    return [key for key, _ in moved]

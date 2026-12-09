from . import db, localenv

DEFAULTS = {
    "llm_base_url": "https://api.fireworks.ai/inference/v1",
    "llm_api_key": "",
    "llm_model": "accounts/fireworks/models/glm-5p3-flash",
    "gate_base_url": "",
    "gate_api_key": "",
    "gate_model": "",
    "transcription_base_url": "https://api.groq.com/openai/v1",
    "transcription_api_key": "",
    "transcription_model": "whisper-large-v3-turbo",
    "transcription.backends": "local,cloud",
    "transcription.local.base_url": localenv.get("DIABLO_STT_URL") or f"http://{localenv.host('banditbox')}:8757/v1",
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
    "milim.voice_id": "62ae83ad-4f6a-430b-af41-a9bede9286ca",
    "speech_rate": "1.0",
    "ack_base_url": "",
    "ack_api_key": "",
    "ack_model": "",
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
    "brain.opencode.model": "fireworks-ai/accounts/fireworks/models/glm-5p3-flash",
    "brain.fallback": "api",
    "brain.fallback.gemini": "openrouter|google/gemini-3.8-flash",
    "provider.openrouter.base_url": "https://openrouter.ai/api/v1",
    "restart.allowed": "on",
    "restart.min_interval_s": "300",
    "t3.environments": "nemurenai,banditbox,diablo-pi,kangaeru",
    "network.home_subnet": localenv.home_subnet(),
    "network.phone": "",
    "network.kinds": "",
    "fleet.url": localenv.get("DIABLO_FLEET_URL") or f"http://{localenv.host('nemurenai')}:8780",
    "lock.enabled": "on",
    "lock.host": "banditbox",
    "ears.silence_s": "2.0",
    "ears.silence_open_s": "4.5",
    "ears.silence_long_s": "4.5",
    "ears.silence_short_s": "1.0",
    "ears.turn_max_s": "480",
    "ears.loop_turn_max_s": "90",
    "ears.adaptive": "1",
    "ears.own_voice_end": "1",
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
    "mail.announce": "on",
    "mail.announce_spoken": "on",
    "checkins.meal": "on",
    "checkins.github": "on",
    "checkins.t3": "on",
    "checkins.meal_after_h": "4.5",
    "checkins.meal_again_min": "120",
    "checkins.meal_daily_cap": "3",
    "checkins.meal_talk_min": "90",
    "checkins.github_poll_min": "5",
    "checkins.github_self": "",
    "health.keep_days": "400",
}


def get(key):
    value = db.get_setting(key)
    if value is None or value == "":
        return DEFAULTS.get(key, "")
    return value


def get_all():
    merged = dict(DEFAULTS)
    for row in db.get_all_settings():
        merged[row["key"]] = row["value"]
    return merged


def set_setting(key, value):
    db.set_setting(key, value)

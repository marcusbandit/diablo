"""Which files, tables, setting keys and routes belong to a part while they still sit outside its
folder in hub/parts (#915). A step that moves some of them takes their line out here."""

FILES = {
    "telegram": "bot",
    "desktop": "onscreen pointing diagram timeline textplace choices proactive interview checkins waiting showcase",
    "t3": "t3link t3settle t3threads watch autowatch newthread pulls fullsend",
    "phone": "modules.phone bedtime wakeup hooknames",
    "practice": "practice practice_aids practice_lines practice_scenes practice_settings practice_tones practice_words "
                "coach tutor teaching wordtap green accent_lesson",
    "reminders": "modules.reminders duereminders reminderfit moments",
    "workout": "modules.workout modules.exercises",
    "meals": "modules.meals modules.goals modules.deficit modules.mealsync creatine creatinefill",
}
TABLES = {}
SETTINGS = {
    "telegram": "telegram_bot_token telegram_chat_id",
    "fleetview": "fleet.url",
    "desktop": "proactive. checkins. asks.desk",
    "t3": "t3.",
    "hue": "hue_",
    "mail": "mail.",
    "phone": "bedtime. wake. phone.",
    "health": "health.",
    "food": "food.",
    "practice": "practice. japanese.",
    "people": "people.",
    "reminders": "reminders.",
    "network": "network.",
    "selftest": "selftest.",
    "autoship": "autoship.",
    "workout": "workout.",
    "meals": "meals.",
    "spendwatch": "usage.watch",
}
ROUTES = {
    "desktop": "/v1/screen /v1/proactive /v1/interviews",
    "t3": "/v1/t3",
    "hue": "/v1/lights",
    "standby": "/v1/standby",
    "camera": "/v1/camera",
    "phone": "/v1/phone /api/phone /api/events /v1/wake",
    "health": "/v1/health/records /v1/health/meals /v1/activity",
    "practice": "/v1/coach /v1/japanese",
    "people": "/v1/people",
    "reminders": "/v1/reminders",
    "workout": "/v1/workout /v1/resolve",
    "meals": "/v1/meals /v1/creatine",
}

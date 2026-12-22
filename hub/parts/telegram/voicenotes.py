"""A voice note in his Telegram chat."""

import httpx

from ... import deliver, mcp_server, owner, settings, tts
from . import copies


TOOLS = owner.fill_all([
    {
        "name": "send_voice",
        "description": "Send {owner} a Telegram voice note in your own voice, spoken from text, on a turn he wrote on Telegram; on any other turn the text goes to his app instead. Use it whenever he asks you to say, read or speak something aloud, or to answer as a voice note. Write the text in the script of its language, Japanese in kana and kanji, never romaji.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "what to say"},
                "language": {"type": "string", "description": "two letter code of the text: en, ja or da. Defaults to en"},
            },
            "required": ["text"],
        },
    },
])


def send_voice(text, language):
    text = str(text or "").strip()[:2000]
    language = str(language or "en").strip().lower()[:2] or "en"
    if not text:
        return "nothing to say"
    if not copies.wanted(mcp_server.turn_origin()):
        said = mcp_server.notify(text, "voice")
        return f"{said}, as text: voice notes go to Telegram only on a turn he wrote there"
    token = settings.get("telegram_bot_token")
    chat_id = settings.get("telegram_chat_id")
    if not token or not chat_id:
        return "telegram is not set up, no chat to send to"
    try:
        audio = tts.speak(text, True, language)
    except Exception as error:
        return f"speech failed: {error}"
    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{token}/sendVoice",
            data={"chat_id": int(chat_id)},
            files={"voice": ("voice.ogg", audio, "audio/ogg")},
            timeout=60,
        )
    except httpx.HTTPError as error:
        return f"telegram failed: {error}"
    if response.status_code != 200:
        return f"telegram refused: {response.text[:200]}"
    deliver.store(text, "voice", meta={"voice_reply": True})
    return "voice note sent"


def voice_tool(arguments):
    return send_voice(arguments.get("text"), arguments.get("language"))

from ...part import Loop, Part, check
from .settings import SETTINGS
from .tools import TOOLS


def token():
    from ...config import get_config
    from ... import settings

    found = str(settings.peek("telegram_bot_token") or get_config().get("telegram_bot_token") or "").strip()
    return found not in ("", "CHANGE_ME", "...")


PART = Part(
    id="telegram",
    title="Telegram",
    order=10,
    needs=(
        check("telegram_bot_token", token, "a bot token: the telegram_bot_token setting or config.toml"),
    ),
    tools=TOOLS,
    loops=(Loop("telegram bot", ".loops:bot"),),
    hooks={
        "chat app": ".app:shown",
        "copy out": ".bot:copy",
        "card out": ".bot:push_card_of",
        "question": ".bot:on_question",
        "action telegram owner": ".claim:decided",
    },
    settings=SETTINGS,
    doc="docs/setup.md",
    keys=("telegram_bot_token", "telegram_chat_id", "telegram_owner", "delivery"),
    guarded=("telegram_chat_id", "telegram_owner"),
)

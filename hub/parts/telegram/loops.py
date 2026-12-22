import logging

logger = logging.getLogger(__name__)


async def bot():
    """The bot, for as long as the hub runs. A hub without its library, or with a token Telegram refuses, keeps answering."""
    from ... import settings
    from ...config import get_config

    cfg = get_config()
    token = settings.get("telegram_bot_token") or str(cfg.get("telegram_bot_token") or "")
    try:
        from ...bot import start_bot

        await start_bot(cfg, token)
    except Exception:
        logger.exception("telegram bot failed, api keeps running")

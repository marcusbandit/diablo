import logging

logger = logging.getLogger(__name__)


async def bot():
    """The bot, until its part is switched off. A hub without its library, or with a token Telegram refuses, keeps answering."""
    from ... import loops, settings
    from ...config import get_config

    cfg = get_config()
    token = settings.get("telegram_bot_token") or str(cfg.get("telegram_bot_token") or "")
    try:
        from .bot import start_bot, stop_bot
    except Exception:
        logger.exception("telegram bot failed, api keeps running")
        return
    try:
        await start_bot(cfg, token)
        await loops.rest()
        await stop_bot()
    except Exception:
        logger.exception("telegram bot failed, api keeps running")

"""Send Telegram messages using a business bot token."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

logger = logging.getLogger("bookbot.telegram")


async def send_telegram_message(
    token: str,
    chat_id: int,
    text: str,
    *,
    parse_mode: ParseMode | None = None,
) -> bool:
    if not token or not chat_id or not text:
        return False
    bot = Bot(token=token, default=DefaultBotProperties(parse_mode=parse_mode))
    try:
        await bot.send_message(chat_id=chat_id, text=text)
        return True
    except Exception:
        logger.exception("Failed to send Telegram message to chat_id=%s", chat_id)
        return False
    finally:
        await bot.session.close()

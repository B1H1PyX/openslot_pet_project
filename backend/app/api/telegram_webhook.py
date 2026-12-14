"""Inbound Telegram webhook endpoint — how OpenSlot serves hosted bots in production.

When ``BASE_URL`` is publicly reachable, the dashboard registers each tenant's
bot with Telegram to push updates here instead of long-polling. One FastAPI
process then serves every tenant's bot; no per-business worker is required.
"""

from __future__ import annotations

import hmac
import logging

from aiogram import Bot as AiogramBot
from aiogram import Dispatcher
from aiogram.types import Update
from fastapi import APIRouter, Header, HTTPException, Request

from app.bot.run import build_dispatcher
from app.core.deps import DbSession
from app.db.models import Bot as BotRow

logger = logging.getLogger("bookbot.telegram_webhook")

router = APIRouter(tags=["telegram-webhook"])

# Per-process cache of (token, aiogram Bot, Dispatcher) keyed by bots.id, so FSM
# state (MemoryStorage) and the aiogram Bot session survive across requests.
_dispatcher_cache: dict[int, tuple[str, AiogramBot, Dispatcher]] = {}
# Platform support bot — separate token/secret from tenant bots.
_support_cache: tuple[str, AiogramBot, Dispatcher] | None = None


async def _load_bot_row(db, bot_id: int) -> BotRow | None:
    return await db.get(BotRow, bot_id)


def _get_or_build_dispatcher(bot_row: BotRow) -> tuple[AiogramBot, Dispatcher]:
    cached = _dispatcher_cache.get(bot_row.id)
    if cached and cached[0] == bot_row.token:
        return cached[1], cached[2]

    aiogram_bot = AiogramBot(token=bot_row.token)
    dp = build_dispatcher(bound_business_id=bot_row.business_id, bot_token=bot_row.token)
    _dispatcher_cache[bot_row.id] = (bot_row.token, aiogram_bot, dp)
    return aiogram_bot, dp


def _get_or_build_support_dispatcher(token: str) -> tuple[AiogramBot, Dispatcher]:
    global _support_cache
    if _support_cache and _support_cache[0] == token:
        return _support_cache[1], _support_cache[2]
    from app.bot.support import build_support_dispatcher

    aiogram_bot = AiogramBot(token=token)
    dp = build_support_dispatcher()
    _support_cache = (token, aiogram_bot, dp)
    return aiogram_bot, dp


def reset_dispatcher_cache() -> None:
    """Test helper: drop cached dispatchers/bots."""
    global _support_cache
    _dispatcher_cache.clear()
    _support_cache = None


def reset_support_dispatcher_cache() -> None:
    global _support_cache
    _support_cache = None


@router.post("/telegram/webhook/support")
async def telegram_support_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
):
    """Fail-closed webhook for the platform support bot.

    Registered before ``/telegram/webhook/{bot_id}`` so the literal path wins.
    """
    from app.bot.support import support_bot_token, support_webhook_secret

    token = support_bot_token()
    expected = support_webhook_secret()
    # Fail closed: no token or no secret → reject (do not process).
    if not token or not expected:
        raise HTTPException(status_code=403, detail="Support bot webhook not configured")
    if not hmac.compare_digest((x_telegram_bot_api_secret_token or "").encode(), expected.encode()):
        raise HTTPException(status_code=403, detail="Invalid secret token")

    try:
        payload = await request.json()
        update = Update.model_validate(payload)
    except Exception:
        logger.warning("Malformed support webhook payload")
        return {"ok": False}

    aiogram_bot, dp = _get_or_build_support_dispatcher(token)
    try:
        await dp.feed_webhook_update(bot=aiogram_bot, update=update)
    except Exception:
        logger.exception("Failed handling support webhook update")
    return {"ok": True}


@router.post("/telegram/webhook/{bot_id}")
async def telegram_webhook(
    bot_id: int,
    request: Request,
    db: DbSession,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
):
    bot_row = await _load_bot_row(db, bot_id)
    if not bot_row or not bot_row.is_active or not bot_row.token:
        raise HTTPException(status_code=404, detail="Unknown bot")

    # Never accept webhook traffic without a configured secret (open webhook = takeover).
    expected = (bot_row.webhook_secret or "").strip()
    if not expected or not hmac.compare_digest(
        (x_telegram_bot_api_secret_token or "").encode(), expected.encode()
    ):
        raise HTTPException(status_code=403, detail="Invalid secret token")

    try:
        payload = await request.json()
        update = Update.model_validate(payload)
    except Exception:
        logger.warning("Malformed webhook payload for bot_id=%s", bot_id)
        return {"ok": False}

    aiogram_bot, dp = _get_or_build_dispatcher(bot_row)
    try:
        await dp.feed_webhook_update(bot=aiogram_bot, update=update)
    except Exception:
        logger.exception("Failed handling webhook update for bot_id=%s", bot_id)
    return {"ok": True}

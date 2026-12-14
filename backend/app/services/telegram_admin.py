"""Platform-side Telegram bot administration: token validation and webhook management.

OpenSlot hosts every tenant's bot itself — business owners only paste a token from
BotFather, they never run a worker. Depending on ``BASE_URL``:

- If it is a publicly reachable http(s) URL, we register a Telegram webhook that
  points back at this very app (``/telegram/webhook/{bot_id}``); Telegram then
  pushes updates to us and no extra process is needed.
- If it is not publicly reachable (e.g. local dev on 127.0.0.1/localhost), we fall
  back to long-polling, handled by the supervisor in ``app.bot.run`` — an
  *operator*-run process, never something a tenant has to start.
"""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from aiogram import Bot

from app.core.config import get_settings

logger = logging.getLogger("bookbot.telegram_admin")

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1"}  # noqa: S104  # nosec B104


def is_public_base_url(base_url: str | None = None) -> bool:
    """True when BASE_URL looks like something Telegram servers can reach."""
    url = (base_url if base_url is not None else get_settings().base_url) or ""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").lower()
    if not host or host in _LOCAL_HOSTS:
        return False
    return not host.endswith(".local")


def should_embed_bot_polling(
    *,
    base_url: str | None = None,
    embed_flag: bool | None = None,
) -> bool:
    """Whether the FastAPI process itself should long-poll tenant bots.

    Local/dev without a public BASE_URL cannot use Telegram webhooks, so the API
    hosts bots via polling unless the operator runs a separate ``app.bot.run``
    (compose sets ``EMBED_BOT_POLLING=false`` on the api service).
    """
    flag = get_settings().embed_bot_polling if embed_flag is None else embed_flag
    if not flag:
        return False
    return not is_public_base_url(base_url)


def webhook_path(bot_id: int) -> str:
    return f"/telegram/webhook/{bot_id}"


def webhook_url_for(bot_id: int, base_url: str | None = None) -> str:
    base = (base_url if base_url is not None else get_settings().base_url) or ""
    return base.rstrip("/") + webhook_path(bot_id)


def mask_bot_token(token: str) -> str:
    if not token:
        return ""
    head = token.split(":", 1)[0]
    return f"{head}:***"


# Back-compat for internal call sites that still use the private name.
_mask = mask_bot_token


async def validate_bot_token(token: str, *, timeout: int = 10) -> tuple[bool, str]:
    """Call Telegram's getMe to check the token is real.

    Returns (ok, info). On success `info` is the bot's @username (without @).
    On failure `info` is a short human-readable reason. Never raises.
    """
    token = (token or "").strip()
    if not token:
        return False, "Порожній токен"
    bot = Bot(token=token)
    try:
        me = await bot.get_me(request_timeout=timeout)
        return True, (me.username or "")
    except Exception as exc:  # noqa: BLE001 - want fail-open info, not a crash
        logger.warning("getMe failed for token=%s: %s", mask_bot_token(token), exc)
        return False, str(exc)
    finally:
        await bot.session.close()


async def set_webhook_for_bot(
    token: str, bot_id: int, secret: str, *, timeout: int = 10
) -> tuple[bool, str]:
    """Register the webhook for a bot with Telegram. Returns (ok, error)."""
    token = (token or "").strip()
    if not token:
        return False, "Порожній токен"
    url = webhook_url_for(bot_id)
    bot = Bot(token=token)
    try:
        await bot.set_webhook(
            url=url,
            secret_token=secret or None,
            drop_pending_updates=False,
            allowed_updates=["message", "callback_query", "my_chat_member"],
            request_timeout=timeout,
        )
        logger.info("Webhook set for bot_id=%s token=%s", bot_id, mask_bot_token(token))
        return True, ""
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "setWebhook failed for bot_id=%s token=%s: %s", bot_id, mask_bot_token(token), exc
        )
        return False, str(exc)
    finally:
        await bot.session.close()


async def delete_webhook_for_bot(token: str, *, timeout: int = 10) -> bool:
    """Remove a bot's webhook (e.g. before switching it to polling)."""
    token = (token or "").strip()
    if not token:
        return True
    bot = Bot(token=token)
    try:
        await bot.delete_webhook(drop_pending_updates=False, request_timeout=timeout)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("deleteWebhook failed for token=%s: %s", mask_bot_token(token), exc)
        return False
    finally:
        await bot.session.close()


async def set_webhook_for_url(
    token: str, url: str, secret: str, *, timeout: int = 10
) -> tuple[bool, str]:
    """Register an arbitrary webhook URL (used by the platform support bot).

    Fail-closed: refuses to call Telegram when ``secret`` is empty.
    """
    token = (token or "").strip()
    secret = (secret or "").strip()
    url = (url or "").strip()
    if not token:
        return False, "Порожній токен"
    if not secret:
        return False, "Порожній webhook secret (fail-closed)"
    if not url:
        return False, "Порожній webhook URL"
    bot = Bot(token=token)
    try:
        await bot.set_webhook(
            url=url,
            secret_token=secret,
            drop_pending_updates=False,
            allowed_updates=["message", "callback_query"],
            request_timeout=timeout,
        )
        logger.info("Webhook set for url=%s token=%s", url, mask_bot_token(token))
        return True, ""
    except Exception as exc:  # noqa: BLE001
        logger.warning("setWebhook failed for url=%s token=%s: %s", url, mask_bot_token(token), exc)
        return False, str(exc)
    finally:
        await bot.session.close()

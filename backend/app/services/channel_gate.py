"""Telegram channel membership checks for booking gate."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

logger = logging.getLogger("bookbot.channel")


@dataclass
class ChannelCheckResult:
    ok: bool
    is_member: bool
    error: str | None = None
    fail_open: bool = False


MEMBER_STATUSES = {"creator", "administrator", "member", "restricted"}


async def check_channel_subscription(
    bot_token: str,
    channel: str,
    user_telegram_id: int,
) -> ChannelCheckResult:
    """
    Call getChatMember. Fail open with clear error if bot cannot check
    (not admin, wrong channel, network).
    """
    if not bot_token:
        return ChannelCheckResult(
            ok=False,
            is_member=False,
            error="Бот не налаштований (немає токена).",
            fail_open=True,
        )
    chat_id = (channel or "").strip()
    if not chat_id:
        return ChannelCheckResult(
            ok=False,
            is_member=False,
            error="Канал не вказано в налаштуваннях.",
            fail_open=True,
        )
    if chat_id.startswith("@") or chat_id.lstrip("-").isdigit():
        pass
    else:
        chat_id = f"@{chat_id}"

    url = f"https://api.telegram.org/bot{bot_token}/getChatMember"
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(url, params={"chat_id": chat_id, "user_id": user_telegram_id})
            data = resp.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("getChatMember network error: %s", exc)
        return ChannelCheckResult(
            ok=False,
            is_member=False,
            error="Не вдалося перевірити підписку (мережа). Спробуйте пізніше.",
            fail_open=True,
        )

    if not data.get("ok"):
        desc = data.get("description") or "невідома помилка"
        logger.info("getChatMember failed: %s", desc)
        return ChannelCheckResult(
            ok=False,
            is_member=False,
            error=(
                f"Не вдалося перевірити підписку: {desc}. "
                "Переконайтесь, що бот — адміністратор каналу."
            ),
            fail_open=True,
        )

    status = (data.get("result") or {}).get("status") or ""
    is_member = status in MEMBER_STATUSES
    return ChannelCheckResult(ok=True, is_member=is_member, error=None, fail_open=False)


def channel_invite_hint(link: str, channel_id: str) -> str:
    if link:
        return link.strip()
    cid = (channel_id or "").strip()
    if cid.startswith("@"):
        return f"https://t.me/{cid.lstrip('@')}"
    if cid and not cid.lstrip("-").isdigit():
        return f"https://t.me/{cid}"
    return ""

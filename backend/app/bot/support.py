"""Platform support Telegram bot (OpenSlot, not tenant bots).

Hosted by the same multi-bot supervisor as tenant bots. Uses a separate token
and webhook secret from env. Free-text messages land in the platform-admin
inbox; FAQ shortcuts answer common questions in Ukrainian.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from typing import Any

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup

from app.core.config import get_settings

logger = logging.getLogger("bookbot.support_bot")

# Runtime status for /admin (never stores the raw token).
_RUNTIME: dict[str, Any] = {
    "running": False,
    "mode": "",  # "polling" | "webhook" | ""
    "error": "",
    "username": "",
}

FAQ_START = "Як почати"
FAQ_PRICING = "Тарифи"
FAQ_PAYMENT = "Проблема з оплатою"
FAQ_HUMAN = "Написати людині"

FAQ_ANSWERS = {
    FAQ_START: (
        "Щоб почати:\n"
        "1) Зареєструйтесь на сайті OpenSlot\n"
        "2) Додайте послугу або товар\n"
        "3) Підключіть бота в кабінеті (розділ Telegram)\n"
        "4) Поділіться посиланням клієнтам\n\n"
        "Сайт: {base_url}"
    ),
    FAQ_PRICING: (
        "Тарифи OpenSlot:\n"
        "• Start — безкоштовно\n"
        "• Basic / Pro / Plus — з trial {trial_days} днів\n"
        "• Business — індивідуально\n\n"
        "Деталі: {base_url}/pricing"
    ),
    FAQ_PAYMENT: (
        "Якщо оплата не пройшла або доступ не оновився:\n"
        "1) Перевірте статус у кабінеті → Підписка\n"
        "2) Зачекайте кілька хвилин після оплати\n"
        "3) Напишіть нам на {contact_email} — допоможемо вручну\n\n"
        "Або натисніть «{faq_human}» і опишіть проблему тут."
    ),
    FAQ_HUMAN: (
        "Напишіть повідомлення сюди — ми передамо його команді підтримки.\n"
        "Також можна на email: {contact_email}"
    ),
}


def _mask_token(token: str) -> str:
    if not token:
        return ""
    head = token.split(":", 1)[0]
    return f"{head}:***"


def support_bot_token() -> str:
    return (get_settings().support_bot_token or "").strip()


def support_bot_username_from_env() -> str:
    return (get_settings().support_bot_username or "").strip().lstrip("@")


def support_webhook_secret() -> str:
    """Separate secret for the platform support webhook (fail-closed if empty).

    Prefer SUPPORT_BOT_WEBHOOK_SECRET; otherwise derive a stable digest so
    operators need not set two values for local/dev. Never log the result.
    """
    settings = get_settings()
    explicit = (settings.support_bot_webhook_secret or "").strip()
    if explicit:
        return explicit
    token = support_bot_token()
    if not token:
        return ""
    raw = f"openslot-support:{token}:{settings.secret_key}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:48]


def set_runtime_status(
    *,
    running: bool | None = None,
    mode: str | None = None,
    error: str | None = None,
    username: str | None = None,
) -> None:
    if running is not None:
        _RUNTIME["running"] = bool(running)
    if mode is not None:
        _RUNTIME["mode"] = mode
    if error is not None:
        _RUNTIME["error"] = (error or "")[:500]
    if username is not None:
        _RUNTIME["username"] = (username or "").lstrip("@")


def get_runtime_status() -> dict[str, Any]:
    return dict(_RUNTIME)


def support_bot_admin_status() -> dict[str, Any]:
    """Status payload for /admin — never includes the token."""
    settings = get_settings()
    from app.services.platform import resolve_support_telegram_username

    username = resolve_support_telegram_username()
    token = support_bot_token()
    runtime = get_runtime_status()
    has_token = bool(token)
    running = bool(runtime.get("running"))
    error = (runtime.get("error") or "").strip()

    if not has_token:
        state = "offline"
        detail = "додайте токен SUPPORT_BOT_TOKEN у .env"
    elif error:
        state = "error"
        detail = error
    elif running:
        state = "online"
        mode = runtime.get("mode") or ""
        detail = f"працює ({mode})" if mode else "працює"
    else:
        state = "offline"
        detail = "токен є, але супервізор ще не підняв бота"

    return {
        "username": username or support_bot_username_from_env(),
        "url": (
            f"https://t.me/{(username or support_bot_username_from_env()).lstrip('@')}"
            if (username or support_bot_username_from_env())
            else ""
        ),
        "has_token": has_token,
        "state": state,  # online | offline | error
        "detail": detail,
        "mode": runtime.get("mode") or "",
        "token_masked": _mask_token(token) if has_token else "",
        "contact_email": settings.contact_email,
    }


def _faq_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=FAQ_START), KeyboardButton(text=FAQ_PRICING)],
            [KeyboardButton(text=FAQ_PAYMENT)],
            [KeyboardButton(text=FAQ_HUMAN)],
        ],
        resize_keyboard=True,
    )


def _format_faq(template: str) -> str:
    settings = get_settings()
    from app.services.platform import cached_platform

    plat = cached_platform()
    email = plat.get("contact_email") or settings.contact_email
    trial = plat.get("trial_days") or settings.trial_days
    return template.format(
        base_url=settings.base_url.rstrip("/"),
        contact_email=email,
        trial_days=trial,
        faq_human=FAQ_HUMAN,
    )


def _welcome_text() -> str:
    settings = get_settings()
    from app.services.platform import cached_platform

    plat = cached_platform()
    email = plat.get("contact_email") or settings.contact_email
    return (
        f"Вітаємо в підтримці {settings.app_name}!\n\n"
        "Оберіть тему нижче або напишіть своє питання.\n"
        f"Якщо потрібна людина — оберіть «{FAQ_HUMAN}» або напишіть на {email}."
    )


async def _save_inbox_message(
    *,
    telegram_user_id: int | None,
    telegram_username: str,
    full_name: str,
    text: str,
    kind: str = "message",
) -> None:
    from app.db.models import SupportMessage
    from app.db.session import SessionLocal

    body = (text or "").strip()
    if not body:
        return
    async with SessionLocal() as db:
        db.add(
            SupportMessage(
                telegram_user_id=telegram_user_id,
                telegram_username=(telegram_username or "")[:255],
                full_name=(full_name or "")[:255],
                text=body[:4000],
                kind=kind[:32],
            )
        )
        await db.commit()


def build_support_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())

    @dp.message(CommandStart())
    async def on_start(message: Message) -> None:
        await message.answer(_welcome_text(), reply_markup=_faq_keyboard())

    @dp.message(Command("help"))
    async def on_help(message: Message) -> None:
        await message.answer(_welcome_text(), reply_markup=_faq_keyboard())

    @dp.message(F.text.in_(list(FAQ_ANSWERS)))
    async def on_faq(message: Message) -> None:
        label = (message.text or "").strip()
        template = FAQ_ANSWERS.get(label)
        if not template:
            return
        await message.answer(_format_faq(template), reply_markup=_faq_keyboard())
        if label == FAQ_HUMAN:
            # Soft mark so inbox shows intent without requiring extra text yet.
            user = message.from_user
            await _save_inbox_message(
                telegram_user_id=user.id if user else None,
                telegram_username=(user.username or "") if user else "",
                full_name=(
                    " ".join(
                        p
                        for p in [
                            (user.first_name if user else "") or "",
                            (user.last_name if user else "") or "",
                        ]
                        if p
                    )
                ),
                text=f"[Запит контакту з людиною] {label}",
                kind="escalate",
            )

    @dp.message(F.text)
    async def on_text(message: Message) -> None:
        user = message.from_user
        text_in = (message.text or "").strip()
        if not text_in:
            return
        await _save_inbox_message(
            telegram_user_id=user.id if user else None,
            telegram_username=(user.username or "") if user else "",
            full_name=(
                " ".join(
                    p
                    for p in [
                        (user.first_name if user else "") or "",
                        (user.last_name if user else "") or "",
                    ]
                    if p
                )
            ),
            text=text_in,
            kind="message",
        )
        settings = get_settings()
        from app.services.platform import cached_platform

        email = cached_platform().get("contact_email") or settings.contact_email
        await message.answer(
            "Дякуємо! Повідомлення передано команді підтримки.\n"
            f"Якщо терміново — напишіть також на {email}.",
            reply_markup=_faq_keyboard(),
        )

    return dp


async def poll_support_bot() -> None:
    """Long-poll the platform support bot until cancelled."""
    import asyncio

    token = support_bot_token()
    if not token:
        set_runtime_status(running=False, mode="", error="")
        return

    bot = Bot(token=token)
    dp = build_support_dispatcher()
    username = support_bot_username_from_env()
    try:
        try:
            me = await bot.get_me()
            username = (me.username or username or "").lstrip("@")
        except Exception as exc:  # noqa: BLE001
            set_runtime_status(
                running=False,
                mode="polling",
                error=f"getMe: {exc}",
                username=username,
            )
            logger.warning("Support bot getMe failed token=%s: %s", _mask_token(token), exc)
            return

        set_runtime_status(running=True, mode="polling", error="", username=username)
        logger.info("Support bot polling started (@%s)", username or "?")
        await dp.start_polling(bot, handle_signals=False)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        set_runtime_status(running=False, mode="polling", error=str(exc), username=username)
        logger.exception("Support bot polling crashed token=%s", _mask_token(token))
    finally:
        set_runtime_status(running=False)
        await bot.session.close()


def new_support_webhook_secret() -> str:
    """Generate a fresh secret when operators want to rotate."""
    return secrets.token_urlsafe(24)

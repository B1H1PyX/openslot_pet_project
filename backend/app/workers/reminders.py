"""Reminder worker — 24h appointment reminders + trial expiry notices via Telegram.

Runnable: python -m app.workers.reminders
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.security import as_utc, utcnow
from app.db.models import (
    Appointment,
    AppointmentStatus,
    Bot,
    Business,
    Subscription,
    SubscriptionStatus,
)
from app.db.session import SessionLocal
from app.services.addons import has_email_reminders
from app.services.email_notify import send_email
from app.services.plans import has_feature
from app.services.telegram_notify import send_telegram_message

logger = logging.getLogger("bookbot.reminders")


async def _bot_token_for_business(db, business_id: int) -> str:
    bot = (
        await db.execute(select(Bot).where(Bot.business_id == business_id, Bot.is_active.is_(True)))
    ).scalar_one_or_none()
    return bot.token if bot and bot.token else ""


async def send_appointment_reminders() -> int:
    """Send 24h reminders to customers with telegram_id; mark reminder_sent_at."""
    now = utcnow()
    window_start = now + timedelta(hours=23)
    window_end = now + timedelta(hours=25)
    sent = 0

    async with SessionLocal() as db:
        rows = (
            (
                await db.execute(
                    select(Appointment)
                    .where(
                        Appointment.status.in_(
                            [AppointmentStatus.confirmed, AppointmentStatus.pending]
                        ),
                        Appointment.reminder_sent_at.is_(None),
                        Appointment.starts_at >= window_start,
                        Appointment.starts_at <= window_end,
                    )
                    .options(
                        selectinload(Appointment.customer),
                        selectinload(Appointment.service),
                        selectinload(Appointment.business).selectinload(Business.subscription),
                    )
                )
            )
            .scalars()
            .all()
        )

        for appt in rows:
            if await deliver_appointment_reminder(db, appt):
                sent += 1

        await db.commit()
    return sent


def _reminder_copy(appt, business) -> tuple[str, str]:
    tz_name = business.timezone or "Europe/Kyiv"
    try:
        local = as_utc(appt.starts_at).astimezone(ZoneInfo(tz_name))
    except Exception:
        local = as_utc(appt.starts_at)
    when = local.strftime("%d.%m.%Y %H:%M")
    body = f"Нагадування: завтра у вас запис у «{business.name}».\n{appt.service_label} · {when}"
    subject = f"Нагадування про запис · {business.name}"
    return subject, body


async def deliver_appointment_reminder(db, appt) -> bool:
    """Send Telegram and/or email reminder. Marks reminder_sent_at only on success."""
    customer = appt.customer
    business = appt.business
    if not customer or not business:
        return False
    if appt.reminder_sent_at is not None:
        return False

    subject, body = _reminder_copy(appt, business)
    sent = False

    if customer.telegram_id and has_feature(business.subscription, "reminders"):
        token = await _bot_token_for_business(db, business.id)
        if token:
            sent = await send_telegram_message(token, int(customer.telegram_id), body)
            if sent:
                logger.info("Reminder sent appt=%s chat=%s", appt.id, customer.telegram_id)

    if not sent and customer.email and has_email_reminders(business.subscription):
        sent = await send_email(customer.email, subject, body)
        if sent:
            logger.info("Email reminder sent appt=%s to=%s", appt.id, customer.email)

    if sent:
        appt.reminder_sent_at = utcnow()
        return True
    logger.info(
        "Skip reminder appt=%s: no telegram/email channel",
        appt.id,
    )
    return False


async def send_trial_expiry_notices() -> int:
    """Notify owners whose trial ends within 48h (once)."""
    now = utcnow()
    horizon = now + timedelta(hours=48)
    sent = 0

    async with SessionLocal() as db:
        subs = (
            (
                await db.execute(
                    select(Subscription)
                    .where(
                        Subscription.status == SubscriptionStatus.trialing,
                        Subscription.trial_notice_sent_at.is_(None),
                        Subscription.trial_ends_at <= horizon,
                        Subscription.trial_ends_at >= now,
                    )
                    .options(selectinload(Subscription.business))
                )
            )
            .scalars()
            .all()
        )

        for sub in subs:
            business = sub.business
            if not business or not business.owner_telegram_id:
                logger.info(
                    "Skip trial notice business=%s: no owner_telegram_id",
                    sub.business_id,
                )
                sub.trial_notice_sent_at = now
                continue

            token = await _bot_token_for_business(db, business.id)
            if not token:
                logger.warning(
                    "Skip trial notice business=%s: no bot token",
                    business.id,
                )
                continue

            ends = as_utc(sub.trial_ends_at)
            text = (
                f"Нагадування OpenSlot: пробний період «{business.name}» "
                f"закінчується {ends.strftime('%d.%m.%Y %H:%M')} UTC.\n"
                f"Оплатіть підписку в кабінеті, щоб записи лишались доступними."
            )
            ok = await send_telegram_message(token, int(business.owner_telegram_id), text)
            if ok:
                sub.trial_notice_sent_at = now
                sent += 1
                logger.info("Trial notice sent business=%s", business.id)
            else:
                logger.warning("Trial notice failed business=%s", business.id)

        await db.commit()
    return sent


async def tick() -> dict[str, int]:
    reminders = await send_appointment_reminders()
    trial = await send_trial_expiry_notices()
    return {"reminders": reminders, "trial_notices": trial}


async def main() -> None:
    from app.core.logging import configure_logging

    configure_logging()
    logger.info("Reminders worker started")
    while True:
        try:
            stats = await tick()
            logger.info(
                "Processed reminders=%s trial_notices=%s",
                stats["reminders"],
                stats["trial_notices"],
            )
        except Exception:
            logger.exception("Reminders tick failed")
        await asyncio.sleep(60)


if __name__ == "__main__":
    asyncio.run(main())

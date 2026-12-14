"""Customer identity shared by bookings and shop orders."""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Customer

CRM_STAGES = (
    ("new", "Нові"),
    ("in_progress", "В роботі"),
    ("regular", "Постійні"),
    ("inactive", "Неактивні"),
)

CRM_STAGE_CODES = {code for code, _label in CRM_STAGES}


class CustomerError(ValueError):
    pass


def advance_customer_stage(customer: Customer) -> None:
    stage = (customer.stage or "new").strip() or "new"
    if stage in {"new", "inactive"}:
        customer.stage = "in_progress"
    elif stage == "in_progress":
        customer.stage = "regular"


_PHONE_RE = re.compile(r"\+?[0-9]{7,15}")


def normalize_phone(raw: str) -> str:
    """Strip separators and check the shape (7-15 digits, optional leading +)."""
    compact = re.sub(r"[\s()\-.]", "", raw or "")
    if not _PHONE_RE.fullmatch(compact):
        raise CustomerError("Вкажіть телефон у форматі +380XXXXXXXXX")
    return compact


async def get_or_create_customer(
    db: AsyncSession,
    *,
    business_id: int,
    name: str,
    phone: str,
    telegram_id: int | None = None,
    source: str = "",
    email: str = "",
) -> Customer:
    phone = phone.strip()
    name = name.strip() or "Клієнт"
    email = (email or "").strip()[:255]
    if not phone:
        raise CustomerError("Вкажіть телефон")
    row = (
        await db.execute(
            select(Customer).where(Customer.business_id == business_id, Customer.phone == phone)
        )
    ).scalar_one_or_none()
    if row:
        # Knowing a phone number must not let anyone rename a customer or
        # redirect their reminders to another Telegram chat.
        if telegram_id and not row.telegram_id:
            row.telegram_id = telegram_id
        if source and not row.source:
            row.source = source
        if email and not row.email:
            row.email = email
        advance_customer_stage(row)
        return row
    row = Customer(
        business_id=business_id,
        name=name,
        phone=phone,
        telegram_id=telegram_id,
        source=source,
        email=email,
        stage="new",
    )
    db.add(row)
    await db.flush()
    return row

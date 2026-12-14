"""Telegram deep-link opt-in so web-booked clients can receive reminders.

Payload shape (Telegram /start argument, ≤64 chars)::

    remind_<customer_id>_<sig8>

``sig8`` is the first 8 hex chars of HMAC-SHA256 over
``remind:{business_id}:{customer_id}`` with ``SECRET_KEY``.
The existing reminders worker already sends when ``customer.telegram_id`` is set.
"""

from __future__ import annotations

import hashlib
import hmac
import re

from app.core.config import get_settings

_PAYLOAD_RE = re.compile(r"^remind_(\d+)_([0-9a-f]{8})$")


def _sig(business_id: int, customer_id: int) -> str:
    secret = (get_settings().secret_key or "").encode("utf-8")
    msg = f"remind:{business_id}:{customer_id}".encode()
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()[:8]


def make_remind_payload(customer_id: int, business_id: int) -> str:
    return f"remind_{int(customer_id)}_{_sig(business_id, customer_id)}"


def verify_remind_payload(payload: str, business_id: int) -> int | None:
    """Return customer_id if payload is valid for this business, else None."""
    m = _PAYLOAD_RE.match((payload or "").strip())
    if not m:
        return None
    customer_id = int(m.group(1))
    got = m.group(2)
    expected = _sig(business_id, customer_id)
    if not hmac.compare_digest(got, expected):
        return None
    return customer_id


def remind_deep_link(bot_username: str | None, customer_id: int, business_id: int) -> str | None:
    user = (bot_username or "").strip().lstrip("@")
    if not user:
        return None
    payload = make_remind_payload(customer_id, business_id)
    return f"https://t.me/{user}?start={payload}"


async def bind_customer_telegram(db, *, business_id: int, customer_id: int, telegram_id: int):
    """Attach telegram_id to a customer of this business. Returns Customer or None."""
    from app.db.models import Customer

    row = await db.get(Customer, customer_id)
    if not row or row.business_id != business_id:
        return None
    row.telegram_id = int(telegram_id)
    await db.commit()
    await db.refresh(row)
    return row

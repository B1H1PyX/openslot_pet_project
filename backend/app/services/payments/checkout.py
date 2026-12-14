"""Hosted-checkout flow on top of a ``PaymentGateway``.

Flow: owner starts checkout -> pending ``PaymentRecord`` with a random order id ->
card form on the hosted page -> gateway charge -> signed callback -> this module
verifies the signature and applies the payment through the regular billing rules
(plan activation, addon assembly or wallet top-up). The callback handler is the
only place that changes payment state, so the in-process sandbox and the public
webhook endpoint share one code path.
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import as_utc, utcnow
from app.db.models import PaymentRecord, PaymentStatus
from app.services.acquiring import acquiring_state
from app.services.billing import (
    confirm_payment,
    get_subscription,
    request_assembly_payment,
    request_balance_topup,
    request_manual_payment,
)
from app.services.payments.cards import CardInput
from app.services.payments.gateway import CallbackPayload, PaymentGateway
from app.services.payments.sandbox import FAILURE_MESSAGES_UK

logger = logging.getLogger("app.payments")

OrderKind = Literal["plan", "assembly", "topup"]
MAX_TOPUP_UAH = 50_000


class CheckoutError(ValueError):
    """User-facing checkout problem (message is safe to display)."""


@dataclass(frozen=True)
class OrderSpec:
    """What the owner wants to pay for. Amounts are always computed server-side."""

    kind: OrderKind = "plan"
    plan_code: str = ""
    period: str = "monthly"
    bot_channel: str | None = None
    addon_codes: tuple[str, ...] | None = None
    qty: dict[str, int] = field(default_factory=dict)
    topup_uah: int = 0

    @classmethod
    def from_payment(cls, payment: PaymentRecord) -> OrderSpec:
        """Rebuild the request behind an earlier order (used by "try again")."""
        period = "annual" if (payment.period_months or 1) >= 12 else "monthly"
        if (payment.kind or "subscription") == "topup":
            return cls(kind="topup", topup_uah=payment.amount_uah)
        if payment.addon_qty is not None:
            return cls(kind="assembly", period=period, qty=dict(payment.addon_qty))
        return cls(
            kind="plan",
            plan_code=payment.plan_code,
            period=period,
            bot_channel=payment.bot_channel,
            addon_codes=tuple(payment.addon_codes or ()),
        )


def card_checkout_available() -> bool:
    """Card payments are on only when the admin picked the sandbox acquirer."""
    state = acquiring_state()
    return bool(state["live"]) and state["provider"] == "sandbox"


def new_order_id() -> str:
    return f"os_{secrets.token_urlsafe(12)}"


def is_expired(payment: PaymentRecord) -> bool:
    ttl = timedelta(minutes=get_settings().checkout_ttl_minutes)
    return as_utc(payment.created_at) + ttl <= utcnow()


async def _supersede_open_orders(db: AsyncSession, business_id: int, provider: str) -> None:
    """Close abandoned card orders so they never block the pending-payment cap."""
    rows = (
        await db.execute(
            select(PaymentRecord).where(
                PaymentRecord.business_id == business_id,
                PaymentRecord.provider == provider,
                PaymentRecord.status == PaymentStatus.pending,
            )
        )
    ).scalars()
    for payment in rows:
        payment.status = PaymentStatus.rejected
        payment.note = "Замовлення закрите: розпочато нову оплату"
    await db.flush()


async def _create_request(
    db: AsyncSession, business_id: int, user_id: int, spec: OrderSpec
) -> PaymentRecord:
    if spec.kind == "topup":
        if spec.topup_uah > MAX_TOPUP_UAH:
            raise CheckoutError(f"Максимальне поповнення — {MAX_TOPUP_UAH} грн")
        return await request_balance_topup(db, business_id, user_id, spec.topup_uah)
    if spec.kind == "assembly":
        sub = await get_subscription(db, business_id)
        if sub is not None and (sub.builder_config or sub.pending_builder_config):
            # Same rule as apply_addon_assembly: never charge for a plan we cannot apply.
            raise CheckoutError("Підписка зібрана в конструкторі — оплатіть її там")
        return await request_assembly_payment(db, business_id, user_id, spec.qty, spec.period)
    return await request_manual_payment(
        db,
        business_id,
        user_id,
        plan_code=spec.plan_code or None,
        period=spec.period,
        bot_channel=spec.bot_channel,
        addon_codes=list(spec.addon_codes) if spec.addon_codes is not None else None,
    )


async def start_checkout(
    db: AsyncSession,
    business_id: int,
    user_id: int,
    spec: OrderSpec,
    gateway: PaymentGateway,
) -> PaymentRecord:
    """Create a payable card order. Raises ``ValueError`` with a user-facing message."""
    if not card_checkout_available():
        raise CheckoutError("Оплата карткою зараз вимкнена")
    await _supersede_open_orders(db, business_id, gateway.name)
    payment = await _create_request(db, business_id, user_id, spec)
    payment.provider = gateway.name
    payment.order_id = new_order_id()
    payment.note = payment.note.replace("Очікує підтвердження", "Очікує оплати карткою", 1)
    await db.flush()
    return payment


async def get_order(db: AsyncSession, order_id: str) -> PaymentRecord | None:
    return (
        await db.execute(select(PaymentRecord).where(PaymentRecord.order_id == order_id))
    ).scalar_one_or_none()


async def pay_with_card(
    db: AsyncSession, payment: PaymentRecord, card: CardInput, gateway: PaymentGateway
) -> PaymentRecord:
    if payment.status != PaymentStatus.pending:
        raise CheckoutError("Це замовлення вже оброблене")
    if is_expired(payment):
        raise CheckoutError("Час на оплату минув — почніть оплату ще раз")
    if payment.order_id is None:
        raise CheckoutError("Це не карткове замовлення")
    result = gateway.charge(payment.order_id, payment.amount_uah, card)
    payload = CallbackPayload(
        order_id=payment.order_id,
        amount_uah=payment.amount_uah,
        status="success" if result.success else "failure",
        transaction_id=result.transaction_id,
        card_last4=card.last4,
        card_brand=card.brand,
        failure_code=result.failure_code,
    )
    data, signature = gateway.build_callback(payload)
    return await apply_callback(db, data, signature, gateway)


async def apply_callback(
    db: AsyncSession, data: str, signature: str, gateway: PaymentGateway
) -> PaymentRecord:
    """Verify and apply a gateway callback. Idempotent for repeated deliveries."""
    payload = gateway.parse_callback(data, signature)  # raises SignatureError
    payment = await get_order(db, payload.order_id)
    if payment is None or payment.provider != gateway.name:
        raise CheckoutError("Невідоме замовлення")
    if payment.status != PaymentStatus.pending:
        # Providers retry callbacks; a replay must not re-extend the subscription.
        return payment
    if payload.amount_uah != payment.amount_uah:
        logger.warning("Amount mismatch for order %s", payment.order_id)
        raise CheckoutError("Сума платежу не збігається із замовленням")

    payment.provider_txn_id = payload.transaction_id[:64]
    payment.card_last4 = payload.card_last4[-4:]
    payment.card_brand = payload.card_brand[:16]
    if payload.status == "success":
        await confirm_payment(db, payment.id)
        payment.note = f"Оплачено карткою •••• {payment.card_last4}"
        logger.info("Order %s paid via %s", payment.order_id, gateway.name)
    else:
        reason = FAILURE_MESSAGES_UK.get(payload.failure_code, "Платіж не пройшов")
        payment.status = PaymentStatus.rejected
        payment.reject_reason = reason
        payment.note = reason
        logger.info("Order %s declined: %s", payment.order_id, payload.failure_code)
    await db.flush()
    return payment

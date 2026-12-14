from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import as_utc, utcnow
from app.db.models import (
    Business,
    PaymentRecord,
    PaymentStatus,
    PlanCode,
    Referral,
    ReferralStatus,
    Subscription,
    SubscriptionStatus,
)
from app.services.addons import (
    addon_price_for_period,
    feature_addons_price_for_period,
    normalize_addon_codes,
    normalize_bot_channel,
)
from app.services.plans import (
    get_plan,
    normalize_billing_period,
    normalize_plan_code,
    period_months,
    plan_price_for_period,
)

MAX_PENDING_PAYMENTS_PER_BUSINESS = 3
PAST_DUE_GRACE_DAYS = 7


async def _count_pending_payments(db: AsyncSession, business_id: int) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(PaymentRecord)
            .where(
                PaymentRecord.business_id == business_id,
                PaymentRecord.status == PaymentStatus.pending,
            )
        )
    ).scalar_one()


async def _ensure_pending_payment_slot(db: AsyncSession, business_id: int) -> None:
    """Cap concurrent pending PaymentRecords to limit spam / double-submit abuse."""
    pending = await _count_pending_payments(db, business_id)
    if pending >= MAX_PENDING_PAYMENTS_PER_BUSINESS:
        raise ValueError(
            "Забагато заявок на оплату в очікуванні. "
            "Дочекайтесь підтвердження або відхилення попередніх."
        )


def _is_free_assembly(sub: Subscription) -> bool:
    from app.services.billing_catalog import addon_qty_price_uah, parse_addon_qty

    qty = getattr(sub, "addon_qty", None)
    if qty is not None:
        return addon_qty_price_uah(parse_addon_qty(qty)) <= 0
    return normalize_plan_code(sub.plan_code) == PlanCode.start.value


def _renewal_start(sub: Subscription) -> datetime:
    """Paying early extends the paid period (or the trial) instead of discarding days left."""
    now = utcnow()
    end = sub.current_period_end
    if sub.status == SubscriptionStatus.active and end is not None and as_utc(end) > now:
        return as_utc(end)
    trial_end = sub.trial_ends_at
    # Paying during the trial keeps the trial days the owner was promised.
    trial_left = trial_end is not None and as_utc(trial_end) > now
    if sub.status == SubscriptionStatus.trialing and trial_left:
        return as_utc(trial_end)
    return now


async def get_subscription(db: AsyncSession, business_id: int) -> Subscription | None:
    result = await db.execute(select(Subscription).where(Subscription.business_id == business_id))
    return result.scalar_one_or_none()


async def sync_subscription_status(db: AsyncSession, sub: Subscription) -> Subscription:
    now = utcnow()
    if sub.status == SubscriptionStatus.trialing and as_utc(sub.trial_ends_at) <= now:
        sub.status = SubscriptionStatus.expired
    elif (
        sub.status == SubscriptionStatus.active
        and sub.current_period_end
        and as_utc(sub.current_period_end) <= now
        and not _is_free_assembly(sub)
    ):
        # Period ended without renewal — enter dunning (past_due) before expire.
        sub.status = SubscriptionStatus.past_due
    elif (
        sub.status == SubscriptionStatus.past_due
        and sub.current_period_end
        and as_utc(sub.current_period_end) + timedelta(days=PAST_DUE_GRACE_DAYS) <= now
        and not _is_free_assembly(sub)
    ):
        sub.status = SubscriptionStatus.expired
    return sub


async def business_can_accept_bookings(db: AsyncSession, business_id: int) -> bool:
    business = await db.get(Business, business_id)
    if business is None or not business.is_active:
        return False
    sub = await get_subscription(db, business_id)
    if not sub:
        return False
    await sync_subscription_status(db, sub)
    if sub.status == SubscriptionStatus.trialing:
        return as_utc(sub.trial_ends_at) > utcnow()
    if sub.status == SubscriptionStatus.active:
        if _is_free_assembly(sub):
            return True
        return bool(sub.current_period_end and as_utc(sub.current_period_end) > utcnow())
    return False


def amount_due_uah(
    sub: Subscription,
    plan_code: str | None = None,
    period: str | None = None,
    bot_channel: str | None = None,
    addon_codes: list[str] | None = None,
) -> tuple[int, int]:
    """Return (amount, discount_percent) for next payment of selected plan + add-ons."""
    settings = get_settings()
    code = normalize_plan_code(plan_code or sub.plan_code)
    plan = get_plan(code)
    if plan.price_uah is None:
        raise ValueError("Цей тариф має індивідуальну ціну — зверніться до нас")
    channel = normalize_bot_channel(
        bot_channel if bot_channel is not None else getattr(sub, "bot_channel", None)
    )
    codes = normalize_addon_codes(
        addon_codes if addon_codes is not None else getattr(sub, "addon_codes", None)
    )
    months = period_months(period)
    addon = addon_price_for_period(channel, months)
    features = feature_addons_price_for_period(codes, months)
    if (plan.price_uah or 0) <= 0 and addon <= 0 and features <= 0:
        return 0, 0
    price = plan_price_for_period(plan, period) or 0
    total = price + addon + features
    if total <= 0:
        return 0, 0
    if (getattr(sub, "referral_discount_months_bank", 0) or 0) > 0:
        pct = settings.referral_discount_percent
        amount = int(round(total * (100 - pct) / 100))
        return amount, pct
    return total, 0


async def activate_free_plan(
    db: AsyncSession,
    business_id: int,
    plan_code: str = PlanCode.start.value,
    bot_channel: str | None = None,
    addon_codes: list[str] | None = None,
) -> Subscription:
    """Activate Start (or any 0 UAH plan+addon) without payment."""
    sub = await get_subscription(db, business_id)
    if not sub:
        raise ValueError("Немає підписки")
    code = normalize_plan_code(plan_code)
    plan = get_plan(code)
    if plan.price_uah is None:
        raise ValueError("Цей тариф має індивідуальну ціну — зверніться до нас")
    channel = normalize_bot_channel(bot_channel)
    codes = normalize_addon_codes(addon_codes)
    months = 1
    addon = addon_price_for_period(channel, months)
    features = feature_addons_price_for_period(codes, months)
    if (plan.price_uah or 0) > 0 or addon > 0 or features > 0:
        raise ValueError("Цей тариф потребує оплати")
    sub.plan_code = code
    sub.price_uah = plan.price_uah or 0
    sub.billing_period = "monthly"
    sub.bot_channel = channel
    sub.addon_codes = codes
    sub.status = SubscriptionStatus.active
    sub.current_period_end = None
    sub.discount_percent_this_period = 0
    await db.flush()
    return sub


async def request_manual_payment(
    db: AsyncSession,
    business_id: int,
    user_id: int | None = None,
    plan_code: str | None = None,
    period: str | None = None,
    bot_channel: str | None = None,
    addon_codes: list[str] | None = None,
) -> PaymentRecord:
    sub = await get_subscription(db, business_id)
    if not sub:
        raise ValueError("Немає підписки")
    code = normalize_plan_code(plan_code or sub.plan_code)
    plan = get_plan(code)
    if plan.price_uah is None:
        raise ValueError("Цей тариф має індивідуальну ціну — зверніться до нас")
    billing_period = normalize_billing_period(period)
    months = period_months(billing_period)
    channel = normalize_bot_channel(
        bot_channel if bot_channel is not None else getattr(sub, "bot_channel", None)
    )
    codes = normalize_addon_codes(
        addon_codes if addon_codes is not None else getattr(sub, "addon_codes", None)
    )
    amount, pct = amount_due_uah(sub, code, billing_period, channel, codes)
    if amount <= 0:
        raise ValueError("Для безкоштовного тарифу оплата не потрібна")
    await _ensure_pending_payment_slot(db, business_id)
    period_label = "рік" if months >= 12 else "місяць"
    from app.services.addons import CHANNEL_LABELS, FEATURE_LABELS

    channel_note = CHANNEL_LABELS.get(channel, channel)
    feature_note = ", ".join(FEATURE_LABELS[c] for c in codes) or "без аддонів"
    payment = PaymentRecord(
        subscription_id=sub.id,
        business_id=business_id,
        amount_uah=amount,
        discount_percent=pct,
        plan_code=code,
        period_months=months,
        bot_channel=channel,
        addon_codes=codes,
        status=PaymentStatus.pending,
        note=(
            f"Очікує підтвердження · тариф {plan.name} · {period_label} · "
            f"{channel_note} · {feature_note}"
        ),
        marked_by_user_id=user_id,
    )
    db.add(payment)
    await db.flush()
    return payment


async def confirm_payment(
    db: AsyncSession, payment_id: int, admin_user_id: int | None = None
) -> PaymentRecord:
    payment = await db.get(PaymentRecord, payment_id)
    if not payment:
        raise ValueError("Платіж не знайдено")
    if payment.status == PaymentStatus.confirmed:
        return payment
    if payment.status != PaymentStatus.pending:
        raise ValueError("Можна підтвердити лише платіж в очікуванні")

    if (getattr(payment, "kind", None) or "subscription") == "topup":
        from app.services.wallet import credit_wallet

        owner_id = payment.marked_by_user_id
        if owner_id:
            await credit_wallet(
                db,
                owner_id,
                payment.amount_uah,
                kind="topup",
                note="Поповнення балансу",
            )
        payment.status = PaymentStatus.confirmed
        payment.paid_at = utcnow()
        payment.marked_by_user_id = admin_user_id or payment.marked_by_user_id
        await db.flush()
        return payment

    sub = await db.get(Subscription, payment.subscription_id)
    if not sub:
        raise ValueError("Підписка не знайдена")

    if payment.discount_percent > 0 and sub.referral_discount_months_bank > 0:
        sub.referral_discount_months_bank -= 1

    qty = getattr(payment, "addon_qty", None)
    if qty is not None:
        await apply_addon_assembly(
            db,
            payment.business_id,
            qty,
            period="annual" if (payment.period_months or 1) >= 12 else "monthly",
            user_id=payment.marked_by_user_id,
        )
        payment.status = PaymentStatus.confirmed
        payment.paid_at = utcnow()
        payment.marked_by_user_id = admin_user_id or payment.marked_by_user_id
        await _credit_referrer_if_needed(db, payment.business_id)
        await db.flush()
        return payment

    code = normalize_plan_code(payment.plan_code or sub.plan_code)
    plan = get_plan(code)
    months = payment.period_months or 1
    sub.plan_code = code
    sub.price_uah = plan.price_uah or 0
    sub.billing_period = "annual" if months >= 12 else "monthly"
    sub.bot_channel = normalize_bot_channel(
        getattr(payment, "bot_channel", None) or getattr(sub, "bot_channel", None)
    )
    from app.services.addons import parse_addon_codes

    sub.addon_codes = parse_addon_codes(
        getattr(payment, "addon_codes", None)
        if getattr(payment, "addon_codes", None) is not None
        else getattr(sub, "addon_codes", None)
    )
    sub.discount_percent_this_period = payment.discount_percent
    renew_from = _renewal_start(sub)
    sub.status = SubscriptionStatus.active
    sub.current_period_end = renew_from + timedelta(days=365 if months >= 12 else 30 * months)
    from app.services.subscription_builder import promote_pending_builder_config

    promote_pending_builder_config(sub)
    payment.status = PaymentStatus.confirmed
    payment.paid_at = utcnow()
    payment.marked_by_user_id = admin_user_id or payment.marked_by_user_id

    await _credit_referrer_if_needed(db, payment.business_id)
    await db.flush()
    return payment


async def reject_payment(
    db: AsyncSession,
    payment_id: int,
    admin_user_id: int | None = None,
    reason: str | None = None,
) -> PaymentRecord:
    payment = await db.get(PaymentRecord, payment_id)
    if not payment:
        raise ValueError("Платіж не знайдено")
    if payment.status == PaymentStatus.rejected:
        return payment
    if payment.status != PaymentStatus.pending:
        raise ValueError("Можна відхилити лише платіж в очікуванні")
    cleaned = (reason or "").strip()
    if not cleaned:
        raise ValueError("Вкажіть причину відхилення")
    payment.status = PaymentStatus.rejected
    payment.reject_reason = cleaned[:2000]
    payment.marked_by_user_id = admin_user_id or payment.marked_by_user_id
    await db.flush()
    return payment


async def _credit_referrer_if_needed(db: AsyncSession, referee_business_id: int) -> None:
    result = await db.execute(
        select(Referral).where(
            Referral.referee_business_id == referee_business_id,
            Referral.status == ReferralStatus.pending,
        )
    )
    ref = result.scalar_one_or_none()
    if not ref:
        return

    # Only on the FIRST confirmed subscription payment (ignore topups / later renewals).
    paid_before = await db.execute(
        select(PaymentRecord).where(
            PaymentRecord.business_id == referee_business_id,
            PaymentRecord.status == PaymentStatus.confirmed,
            PaymentRecord.kind != "topup",
        )
    )
    confirmed = list(paid_before.scalars())
    if len(confirmed) != 1:
        return

    referrer_sub = await get_subscription(db, ref.referrer_business_id)
    if not referrer_sub:
        return

    ref.status = ReferralStatus.credited
    ref.credited_at = utcnow()
    referrer_sub.referral_discount_months_bank += 1


async def apply_addon_assembly(
    db: AsyncSession,
    business_id: int,
    qty: dict,
    *,
    period: str = "monthly",
    user_id: int | None = None,
) -> Subscription:
    from app.services.billing_catalog import (
        addon_qty_price_uah,
        channel_from_qty,
        feature_codes_from_qty,
        parse_addon_qty,
        split_qty,
    )
    from app.services.wallet import get_or_create_wallet

    sub = await get_subscription(db, business_id)
    if not sub:
        raise ValueError("Немає підписки")
    # P0.6 / T-Price-13: never wipe visual-builder snapshots. Refuse legacy
    # assemble before any mutation — change the plan in /app/billing/builder.
    existing = getattr(sub, "builder_config", None)
    pending = getattr(sub, "pending_builder_config", None)
    if (isinstance(existing, dict) and existing) or (isinstance(pending, dict) and pending):
        raise PermissionError(
            "Підписка зібрана в конструкторі. Змінюйте план у /app/billing/builder — "
            "legacy-збірка не може перезаписати builder_config."
        )
    parsed = parse_addon_qty(qty)
    project_qty, account_qty = split_qty(parsed)
    months = period_months(period)
    monthly = addon_qty_price_uah(parsed)
    sub.addon_qty = project_qty
    sub.addon_codes = feature_codes_from_qty(project_qty)
    sub.bot_channel = channel_from_qty(project_qty)
    sub.plan_code = "custom" if parsed else PlanCode.start.value
    sub.price_uah = monthly
    sub.billing_period = normalize_billing_period(period)
    renew_from = _renewal_start(sub)
    sub.status = SubscriptionStatus.active
    sub.discount_percent_this_period = 0
    if monthly > 0:
        sub.current_period_end = renew_from + timedelta(days=365 if months >= 12 else 30 * months)
    else:
        sub.current_period_end = None
    if user_id:
        wallet = await get_or_create_wallet(db, user_id)
        wallet.account_addons = account_qty
    await db.flush()
    return sub


async def pay_assembly_from_wallet(
    db: AsyncSession,
    *,
    business_id: int,
    user_id: int,
    qty: dict,
    period: str = "monthly",
) -> Subscription:
    from app.services.billing_catalog import addon_qty_price_uah, parse_addon_qty
    from app.services.wallet import debit_wallet

    # Refuse before wallet debit if a builder snapshot already owns the plan.
    sub = await get_subscription(db, business_id)
    if not sub:
        raise ValueError("Немає підписки")
    existing = getattr(sub, "builder_config", None)
    pending = getattr(sub, "pending_builder_config", None)
    if (isinstance(existing, dict) and existing) or (isinstance(pending, dict) and pending):
        raise PermissionError(
            "Підписка зібрана в конструкторі. Змінюйте план у /app/billing/builder — "
            "legacy-збірка не може перезаписати builder_config."
        )
    parsed = parse_addon_qty(qty)
    months = period_months(period)
    amount = addon_qty_price_uah(parsed, months)
    if amount > 0:
        await debit_wallet(
            db,
            user_id,
            amount,
            kind="spend",
            note="Оплата збірки підписки",
        )
    return await apply_addon_assembly(db, business_id, parsed, period=period, user_id=user_id)


async def request_assembly_payment(
    db: AsyncSession,
    business_id: int,
    user_id: int | None,
    qty: dict,
    period: str | None = None,
) -> PaymentRecord:
    from app.services.billing_catalog import addon_qty_price_uah, parse_addon_qty

    sub = await get_subscription(db, business_id)
    if not sub:
        raise ValueError("Немає підписки")
    parsed = parse_addon_qty(qty)
    billing_period = normalize_billing_period(period)
    months = period_months(billing_period)
    amount = addon_qty_price_uah(parsed, months)
    if amount <= 0:
        raise ValueError("Для безкоштовної збірки оплата не потрібна")
    await _ensure_pending_payment_slot(db, business_id)
    payment = PaymentRecord(
        subscription_id=sub.id,
        business_id=business_id,
        amount_uah=amount,
        discount_percent=0,
        plan_code="custom",
        period_months=months,
        addon_qty=parsed,
        addon_codes=[],
        bot_channel="none",
        kind="subscription",
        status=PaymentStatus.pending,
        note="Очікує підтвердження · збірка з аддонів",
        marked_by_user_id=user_id,
    )
    db.add(payment)
    await db.flush()
    return payment


async def request_balance_topup(
    db: AsyncSession,
    business_id: int,
    user_id: int,
    amount_uah: int,
) -> PaymentRecord:
    if amount_uah <= 0:
        raise ValueError("Вкажіть суму поповнення")
    sub = await get_subscription(db, business_id)
    if not sub:
        raise ValueError("Немає підписки")
    await _ensure_pending_payment_slot(db, business_id)
    payment = PaymentRecord(
        subscription_id=sub.id,
        business_id=business_id,
        amount_uah=amount_uah,
        plan_code="topup",
        period_months=1,
        kind="topup",
        status=PaymentStatus.pending,
        note=f"Поповнення балансу на {amount_uah} грн",
        marked_by_user_id=user_id,
    )
    db.add(payment)
    await db.flush()
    return payment

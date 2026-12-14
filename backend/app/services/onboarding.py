from __future__ import annotations

from datetime import time, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import utcnow
from app.db.models import (
    BotUiConfig,
    Business,
    BusinessMember,
    MemberRole,
    Referral,
    ReferralCode,
    ReferralStatus,
    Resource,
    Subscription,
    SubscriptionStatus,
    User,
    WorkingHours,
    gen_referral_code,
    gen_slug,
)
from app.services.bot_flow import default_bot_ui_config


async def create_business_for_user(
    db: AsyncSession,
    user: User,
    *,
    name: str,
    business_type: str = "beauty",
    timezone: str = "Europe/Kyiv",
    phone: str = "",
    referral_code: str | None = None,
    mode: str = "appointments",
) -> Business:
    settings = get_settings()
    business = Business(
        name=name,
        slug=gen_slug(),
        business_type=business_type,
        mode=mode,
        timezone=timezone,
        phone=phone,
    )
    db.add(business)
    await db.flush()

    db.add(BusinessMember(business_id=business.id, user_id=user.id, role=MemberRole.owner))
    db.add(Resource(business_id=business.id, name="Основний", resource_type="staff"))

    # default Mon-Fri 10-19, Sat 10-16, Sun off
    defaults = {
        0: (time(10, 0), time(19, 0), False),
        1: (time(10, 0), time(19, 0), False),
        2: (time(10, 0), time(19, 0), False),
        3: (time(10, 0), time(19, 0), False),
        4: (time(10, 0), time(19, 0), False),
        5: (time(10, 0), time(16, 0), False),
        6: (time(10, 0), time(16, 0), True),
    }
    for weekday, (start, end, day_off) in defaults.items():
        db.add(
            WorkingHours(
                business_id=business.id,
                weekday=weekday,
                start_time=start,
                end_time=end,
                is_day_off=day_off,
            )
        )

    db.add(
        BotUiConfig(
            business_id=business.id,
            config=default_bot_ui_config(name),
        )
    )
    db.add(ReferralCode(business_id=business.id, code=gen_referral_code()))

    trial_days = settings.trial_days
    referrer_business_id: int | None = None
    if referral_code:
        from sqlalchemy import select

        code_row = (
            await db.execute(select(ReferralCode).where(ReferralCode.code == referral_code.upper()))
        ).scalar_one_or_none()
        if code_row and code_row.business_id != business.id:
            # anti self-ref by same owner checked via memberships
            from sqlalchemy import select as sel

            owner_same = (
                await db.execute(
                    sel(BusinessMember).where(
                        BusinessMember.business_id == code_row.business_id,
                        BusinessMember.user_id == user.id,
                    )
                )
            ).scalar_one_or_none()
            if not owner_same:
                trial_days = settings.referral_trial_days
                referrer_business_id = code_row.business_id

    from app.services.subscription_builder import calculate, trial_full_snapshot

    trial_snapshot = trial_full_snapshot(getattr(business, "mode", None))
    trial_price = calculate(trial_snapshot)["price_uah"]
    db.add(
        Subscription(
            business_id=business.id,
            status=SubscriptionStatus.trialing,
            trial_ends_at=utcnow() + timedelta(days=trial_days),
            plan_code="pro",
            price_uah=trial_price,
            builder_config=trial_snapshot,
            bot_channel=trial_snapshot["modules"]["channel"],
            addon_codes=[code for code in ("crm", "email") if trial_snapshot["modules"].get(code)],
        )
    )

    if referrer_business_id:
        db.add(
            Referral(
                referrer_business_id=referrer_business_id,
                referee_business_id=business.id,
                status=ReferralStatus.credited,
                credited_at=utcnow(),
            )
        )
        from app.services.wallet import credit_referral_rewards

        await credit_referral_rewards(db, referrer_business_id, user.id)

    await db.flush()
    return business

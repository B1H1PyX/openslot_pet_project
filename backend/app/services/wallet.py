"""User wallet: bonus and paid balance with an append-only ledger."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import BusinessMember, MemberRole, UserWallet, WalletLedger
from app.services.platform import cached_platform


class WalletError(ValueError):
    pass


def wallet_bonus_uah(key: str, fallback: int) -> int:
    data = cached_platform().get("wallet") or {}
    try:
        return max(0, int(data.get(key, fallback)))
    except (TypeError, ValueError):
        return fallback


def signup_bonus_uah() -> int:
    return wallet_bonus_uah("signup_bonus_uah", get_settings().signup_bonus_uah)


def referral_referrer_bonus_uah() -> int:
    return wallet_bonus_uah(
        "referral_referrer_bonus_uah", get_settings().referral_referrer_bonus_uah
    )


def referral_referee_bonus_uah() -> int:
    return wallet_bonus_uah("referral_referee_bonus_uah", get_settings().referral_referee_bonus_uah)


async def get_or_create_wallet(db: AsyncSession, user_id: int) -> UserWallet:
    row = (
        await db.execute(select(UserWallet).where(UserWallet.user_id == user_id))
    ).scalar_one_or_none()
    if row:
        return row
    row = UserWallet(user_id=user_id, balance_uah=0, account_addons={})
    db.add(row)
    await db.flush()
    return row


async def credit_wallet(
    db: AsyncSession,
    user_id: int,
    amount_uah: int,
    *,
    kind: str,
    note: str = "",
) -> UserWallet:
    if amount_uah <= 0:
        return await get_or_create_wallet(db, user_id)
    wallet = await get_or_create_wallet(db, user_id)
    wallet.balance_uah = int(wallet.balance_uah or 0) + amount_uah
    db.add(
        WalletLedger(
            user_id=user_id,
            amount_uah=amount_uah,
            kind=kind,
            note=note[:255],
            balance_after=wallet.balance_uah,
        )
    )
    await db.flush()
    return wallet


async def debit_wallet(
    db: AsyncSession,
    user_id: int,
    amount_uah: int,
    *,
    kind: str,
    note: str = "",
) -> UserWallet:
    if amount_uah <= 0:
        return await get_or_create_wallet(db, user_id)
    wallet = await get_or_create_wallet(db, user_id)
    if int(wallet.balance_uah or 0) < amount_uah:
        raise WalletError("Недостатньо коштів на балансі")
    wallet.balance_uah = int(wallet.balance_uah or 0) - amount_uah
    db.add(
        WalletLedger(
            user_id=user_id,
            amount_uah=-amount_uah,
            kind=kind,
            note=note[:255],
            balance_after=wallet.balance_uah,
        )
    )
    await db.flush()
    return wallet


async def _has_kind(db: AsyncSession, user_id: int, kind: str) -> bool:
    row = (
        await db.execute(
            select(WalletLedger.id)
            .where(WalletLedger.user_id == user_id, WalletLedger.kind == kind)
            .limit(1)
        )
    ).first()
    return row is not None


async def credit_signup_bonus(db: AsyncSession, user_id: int) -> UserWallet:
    amount = signup_bonus_uah()
    if amount <= 0 or await _has_kind(db, user_id, "signup_bonus"):
        return await get_or_create_wallet(db, user_id)
    return await credit_wallet(
        db,
        user_id,
        amount,
        kind="signup_bonus",
        note="Бонус за реєстрацію",
    )


async def credit_referral_rewards(
    db: AsyncSession, referrer_business_id: int, referee_user_id: int
) -> None:
    owner = (
        await db.execute(
            select(BusinessMember).where(
                BusinessMember.business_id == referrer_business_id,
                BusinessMember.role == MemberRole.owner,
            )
        )
    ).scalar_one_or_none()
    if owner:
        await credit_wallet(
            db,
            owner.user_id,
            referral_referrer_bonus_uah(),
            kind="referral_referrer",
            note="Бонус за запрошеного користувача",
        )
    await credit_wallet(
        db,
        referee_user_id,
        referral_referee_bonus_uah(),
        kind="referral_referee",
        note="Бонус за реєстрацію за реферальним кодом",
    )

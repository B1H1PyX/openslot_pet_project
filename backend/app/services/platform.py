"""Admin-editable platform settings with env-file defaults.

A single `platform_config` row (id=1) stores overrides. Missing keys fall back to
`Settings` so a fresh install keeps working without an admin visit.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import PlatformConfig

_CACHE: dict[str, Any] = {}


def _telegram_url_from_username(username: str | None) -> str:
    user = (username or "").strip().lstrip("@")
    if not user:
        return ""
    return f"https://t.me/{user}"


def resolve_support_telegram_username() -> str:
    """Public support @username from admin platform config, else env."""
    data = cached_platform()
    user = (data.get("support_telegram_username") or "").strip().lstrip("@")
    if user:
        return user
    s = get_settings()
    return (s.support_bot_username or "").strip().lstrip("@")


def resolve_support_telegram_url() -> str:
    """Canonical site link: https://t.me/<username> from admin config."""
    user = resolve_support_telegram_username()
    if user:
        return _telegram_url_from_username(user)
    data = cached_platform()
    legacy = (data.get("contact_telegram") or "").strip()
    if legacy:
        return legacy
    return (get_settings().contact_telegram or "").strip()


def default_platform_data() -> dict[str, Any]:
    s = get_settings()
    return {
        "prices": {
            "start": s.plan_start_price_uah,
            "basic": s.plan_basic_price_uah,
            "pro": s.plan_pro_price_uah,
            "plus": s.plan_plus_price_uah,
            "business_from": s.plan_business_from_uah,
        },
        "limits": {
            "start_max_services": s.plan_start_max_services,
            "basic_max_services": s.plan_basic_max_services,
            "pro_max_services": s.plan_pro_max_services,
            "plus_max_services": s.plan_plus_max_services,
            "business_max_services": s.plan_business_max_services,
            "start_max_blocks": s.plan_start_max_blocks,
            "basic_max_blocks": s.plan_basic_max_blocks,
            "pro_max_blocks": s.plan_pro_max_blocks,
            "plus_max_blocks": s.plan_plus_max_blocks,
            "business_max_blocks": s.plan_business_max_blocks,
            "start_max_products": s.plan_start_max_products,
            "basic_max_products": s.plan_basic_max_products,
            "pro_max_products": s.plan_pro_max_products,
            "plus_max_products": s.plan_plus_max_products,
            "business_max_products": s.plan_business_max_products,
            "basic_portfolio_limit": s.plan_basic_portfolio_limit,
            "pro_portfolio_limit": s.plan_pro_portfolio_limit,
            "plus_portfolio_limit": s.plan_plus_portfolio_limit,
            "business_portfolio_limit": s.plan_business_portfolio_limit,
            "start_max_projects": s.plan_start_max_projects,
            "basic_max_projects": s.plan_basic_max_projects,
            "pro_max_projects": s.plan_pro_max_projects,
            "plus_max_projects": s.plan_plus_max_projects,
            "business_max_projects": s.plan_business_max_projects,
            "start_max_members": s.plan_start_max_members,
            "basic_max_members": s.plan_basic_max_members,
            "pro_max_members": s.plan_pro_max_members,
            "plus_max_members": s.plan_plus_max_members,
            "business_max_members": s.plan_business_max_members,
        },
        "addons": {
            "none": 0,
            "text": s.addon_text_uah,
            "miniapp": s.addon_miniapp_uah,
            "both": s.addon_both_uah,
            "crm": s.addon_crm_uah,
            "email": s.addon_email_uah,
        },
        "trial_days": s.trial_days,
        "referral_trial_days": s.referral_trial_days,
        "referral_discount_percent": s.referral_discount_percent,
        "annual_months_free": s.annual_months_free,
        "wallet": {
            "signup_bonus_uah": s.signup_bonus_uah,
            "referral_referrer_bonus_uah": s.referral_referrer_bonus_uah,
            "referral_referee_bonus_uah": s.referral_referee_bonus_uah,
        },
        "catalog": {"prices": {}, "units": {}, "disabled": []},
        "builder": {
            "min_price": 199,
            "limit_steps": {
                "staff": {"floor": 1, "step": 1, "price": 50, "max": 21},
                "catalog": {"floor": 5, "step": 5, "price": 20, "max": 200},
                "volume": {"floor": 50, "step": 50, "price": 30, "max": 2000},
            },
            "modules": {
                "miniapp": s.addon_miniapp_uah,
                "both": s.addon_both_uah,
                "crm": s.addon_crm_uah,
                "email": s.addon_email_uah,
                "reminders": 20,
                "reviews": 20,
                "waitlist": 20,
                "remove_branding": 40,
            },
        },
        "payment_instructions": s.payment_instructions,
        "contact_email": s.contact_email,
        # Username without @; public link is always https://t.me/<username>.
        "support_telegram_username": (s.support_bot_username or "").lstrip("@")
        or "OpenSlotSupport",
        "contact_telegram": _telegram_url_from_username(
            (s.support_bot_username or "").lstrip("@") or "OpenSlotSupport"
        )
        or s.contact_telegram,
        "acquiring": {
            "provider": s.acquiring_provider,
            "liqpay_public_key": s.liqpay_public_key,
            "liqpay_private_key": s.liqpay_private_key,
            "mono_token": s.mono_token,
            "enabled": s.acquiring_enabled,
        },
    }


def _deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    out = deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def cached_platform() -> dict[str, Any]:
    return _deep_merge(default_platform_data(), _CACHE)


def set_platform_cache(data: dict[str, Any] | None) -> None:
    global _CACHE
    _CACHE = deepcopy(data or {})


async def load_platform(db: AsyncSession) -> dict[str, Any]:
    row = await db.get(PlatformConfig, 1)
    set_platform_cache(row.data if row else {})
    return cached_platform()


async def get_or_create_platform(db: AsyncSession) -> PlatformConfig:
    row = await db.get(PlatformConfig, 1)
    if row:
        return row
    existing = (
        await db.execute(select(PlatformConfig).order_by(PlatformConfig.id).limit(1))
    ).scalar_one_or_none()
    if existing:
        return existing
    row = PlatformConfig(id=1, data={})
    db.add(row)
    await db.flush()
    return row


async def save_platform(db: AsyncSession, patch: dict[str, Any]) -> dict[str, Any]:
    row = await get_or_create_platform(db)
    merged = _deep_merge(row.data or {}, patch)
    row.data = merged
    await db.flush()
    set_platform_cache(merged)
    return cached_platform()


def platform_price(code: str) -> int | None:
    data = cached_platform()
    if code == "business":
        return None
    prices = data.get("prices") or {}
    if code not in prices:
        return None
    return int(prices[code])


def platform_business_from() -> int:
    return int((cached_platform().get("prices") or {}).get("business_from") or 2499)


def platform_limit(key: str, fallback: int) -> int:
    limits = cached_platform().get("limits") or {}
    try:
        return int(limits.get(key, fallback))
    except (TypeError, ValueError):
        return fallback


def platform_addon_price(channel: str) -> int:
    addons = cached_platform().get("addons") or {}
    try:
        return int(addons.get(channel, 0))
    except (TypeError, ValueError):
        return 0


def platform_acquiring() -> dict[str, Any]:
    data = cached_platform().get("acquiring") or {}
    defaults = default_platform_data()["acquiring"]
    return {**defaults, **data}


def _public_payment_copy(text: str) -> str:
    raw = (text or "").strip()
    if not raw:
        return "Оплатіть підписку в кабінеті — після зарахування доступ оновиться."
    banned = ("я оплатив", "ручний переказ", "оплата вручну")
    if not any(token in raw.lower() for token in banned):
        return raw
    kept = [
        line.strip()
        for line in raw.splitlines()
        if line.strip() and not any(token in line.lower() for token in banned)
    ]
    cleaned = " ".join(kept).strip(" .")
    if cleaned:
        return cleaned if cleaned.endswith((".", "!", "?")) else f"{cleaned}."
    return "Оплатіть підписку в кабінеті — після зарахування доступ оновиться."


def platform_payment_instructions() -> str:
    return _public_payment_copy(
        str(
            cached_platform().get("payment_instructions")
            or get_settings().payment_instructions
            or ""
        )
    )

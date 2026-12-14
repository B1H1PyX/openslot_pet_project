from __future__ import annotations

from typing import Any

from fastapi import Request

from app.core.config import get_settings
from app.core.i18n import TranslatedLabels, tr


def brand_ctx() -> dict[str, Any]:
    settings = get_settings()
    from app.services.addons import list_channel_addons, list_feature_addons
    from app.services.billing_catalog import catalog_for_template
    from app.services.plans import list_plans, list_pricing_plans, plan_comparison_rows
    from app.services.platform import (
        cached_platform,
        resolve_support_telegram_url,
        resolve_support_telegram_username,
    )
    from app.services.subscription_builder import min_price_uah

    plat = cached_platform()
    support_url = resolve_support_telegram_url()
    support_user = resolve_support_telegram_username()
    return {
        "app_name": settings.app_name,
        "app_tagline": tr(settings.app_tagline),
        "contact_email": plat.get("contact_email") or settings.contact_email,
        # Unified public support link from admin config username.
        "contact_telegram": support_url,
        "support_telegram_url": support_url,
        "support_telegram_username": support_user,
        "support_telegram_label": tr("Написати в підтримку"),
        "trial_days": plat.get("trial_days") or settings.trial_days,
        "referral_trial_days": plat.get("referral_trial_days") or settings.referral_trial_days,
        "price_uah": settings.plan_pro_price_uah,
        "price_start_uah": settings.plan_start_price_uah,
        "price_basic_uah": settings.plan_basic_price_uah,
        "min_price_uah": max(199, int(min_price_uah() or 199)),
        "price_pro_uah": settings.plan_pro_price_uah,
        "price_plus_uah": settings.plan_plus_price_uah,
        "price_business_from_uah": settings.plan_business_from_uah,
        "annual_months_free": plat.get("annual_months_free") or settings.annual_months_free,
        "discount_percent": plat.get("referral_discount_percent")
        or settings.referral_discount_percent,
        "plans": list_plans(),
        "pricing_plans": list_pricing_plans(),
        "plan_comparison_rows": plan_comparison_rows(),
        "channel_addons": list_channel_addons(),
        "feature_addons": list_feature_addons(),
        "catalog_skus": catalog_for_template(),
        "signup_bonus_uah": plat.get("wallet", {}).get("signup_bonus_uah")
        or settings.signup_bonus_uah,
    }


def pop_flash(request: Request) -> dict[str, Any]:
    return {
        "flash": request.session.pop("flash", None),
        "flash_error": request.session.pop("flash_error", None),
    }


def set_flash(request: Request, message: str) -> None:
    request.session["flash"] = message


def set_flash_error(request: Request, message: str) -> None:
    request.session["flash_error"] = message


STATUS_LABELS_UK = TranslatedLabels(
    {
        "trialing": "Пробний період",
        "active": "Активна",
        "past_due": "Очікує оплату",
        "expired": "Закінчилась",
        "pending": "Очікує",
        "confirmed": "Підтверджено",
        "completed": "Завершено",
        "cancelled": "Скасовано",
        "no_show": "Не зʼявився",
        "rejected": "Відхилено",
        "custom": "Збірка",
        "start": "Start",
        "basic": "Basic",
        "pro": "Pro",
        "plus": "Plus",
        "business": "Business",
    }
)

APPOINTMENT_STATUS_CHOICES = (
    ("confirmed", "Підтверджено"),
    ("completed", "Завершено"),
    ("cancelled", "Скасовано"),
    ("no_show", "Не зʼявився"),
)

STEP_LABELS_UK = TranslatedLabels(
    {
        "welcome": "Вітання",
        "services": "Послуги",
        "catalog": "Каталог",
        "cart": "Кошик",
        "order_confirm": "Замовлення",
        "order_success": "Прийнято",
        "date": "Дата",
        "time": "Час",
        "contacts": "Контакти",
        "confirm": "Підтвердження",
        "success": "Успіх",
    }
)

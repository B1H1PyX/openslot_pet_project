"""Paid add-ons on top of a subscription plan: Telegram channels + feature packs."""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from app.db.models import BotChannel, Subscription, SubscriptionStatus
from app.services.platform import platform_addon_price

CHANNEL_ORDER: tuple[str, ...] = (
    BotChannel.none.value,
    BotChannel.text.value,
    BotChannel.miniapp.value,
    BotChannel.both.value,
)

CHANNEL_LABELS: dict[str, str] = {
    BotChannel.none.value: "Лише сторінка",
    BotChannel.text.value: "Бот у Telegram",
    BotChannel.miniapp.value: "Вітрина в Telegram",
    BotChannel.both.value: "Бот і вітрина в Telegram",
}

CHANNEL_HINTS: dict[str, str] = {
    BotChannel.none.value: "Клієнти користуються сторінкою без Telegram.",
    BotChannel.text.value: "Бот із кнопками для запису чи замовлень.",
    BotChannel.miniapp.value: "Магазин або меню прямо в Telegram.",
    BotChannel.both.value: "Бот і вітрина разом.",
}

FEATURE_ORDER: tuple[str, ...] = ("crm", "email")

FEATURE_LABELS: dict[str, str] = {
    "crm": "База клієнтів",
    "email": "Нагадування на email",
}

FEATURE_HINTS: dict[str, str] = {
    "crm": "Картки клієнтів з історією записів і замовлень, задачі «передзвонити».",
    "email": "Лист клієнту за добу до візиту.",
}

FEATURE_DEFAULTS: dict[str, int] = {
    "crm": 50,
    "email": 30,
}

PACKS_BY_MODE: dict[str, dict[str, Any]] = {
    "appointments": {
        "channel": BotChannel.text.value,
        "addons": ("crm", "email"),
        "label": "Салон: текстовий бот + CRM + листи",
    },
    "shop": {
        "channel": BotChannel.miniapp.value,
        "addons": ("crm",),
        "label": "Магазин: Mini App + CRM (фото — з тарифу Basic+)",
    },
    "hospitality": {
        "channel": BotChannel.both.value,
        "addons": ("crm",),
        "label": "Кафе: бот, Mini App, CRM і QR на столики",
    },
}


def list_channel_addons() -> list[dict[str, object]]:
    return [
        {
            "code": code,
            "name": CHANNEL_LABELS[code],
            "hint": CHANNEL_HINTS[code],
            "price_uah": platform_addon_price(code),
        }
        for code in CHANNEL_ORDER
    ]


def list_feature_addons() -> list[dict[str, object]]:
    return [
        {
            "code": code,
            "name": FEATURE_LABELS[code],
            "hint": FEATURE_HINTS[code],
            "price_uah": feature_addon_price_uah(code),
        }
        for code in FEATURE_ORDER
    ]


def normalize_bot_channel(code: str | None) -> str:
    if code in CHANNEL_ORDER:
        return code
    return BotChannel.none.value


def addon_price_uah(channel: str | None) -> int:
    return platform_addon_price(normalize_bot_channel(channel))


def addon_price_for_period(channel: str | None, months: int) -> int:
    monthly = addon_price_uah(channel)
    if monthly <= 0:
        return 0
    return monthly * max(1, months)


def feature_addon_price_uah(code: str | None) -> int:
    key = (code or "").strip()
    if key not in FEATURE_ORDER:
        return 0
    price = platform_addon_price(key)
    if price:
        return price
    return FEATURE_DEFAULTS.get(key, 0)


def parse_addon_codes(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return []
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            raw = [part.strip() for part in text.split(",") if part.strip()]
    if not isinstance(raw, (list, tuple, set)):
        return []
    wanted = {str(item).strip() for item in raw}
    return [code for code in FEATURE_ORDER if code in wanted]


def normalize_addon_codes(codes: Iterable[str] | None) -> list[str]:
    return parse_addon_codes(list(codes or []))


def feature_addons_price_for_period(codes: Iterable[str] | None, months: int) -> int:
    monthly = sum(feature_addon_price_uah(code) for code in normalize_addon_codes(codes))
    if monthly <= 0:
        return 0
    return monthly * max(1, months)


def addon_codes_of(sub: Subscription | None) -> list[str]:
    if not sub:
        return []
    qty = getattr(sub, "addon_qty", None)
    if qty is not None:
        from app.services.billing_catalog import feature_codes_from_qty

        return feature_codes_from_qty(qty)
    return parse_addon_codes(getattr(sub, "addon_codes", None))


def effective_addon_codes(sub: Subscription | None) -> list[str]:
    """Trial unlocks every feature add-on."""
    if not sub:
        return []
    if sub.status == SubscriptionStatus.trialing:
        return list(FEATURE_ORDER)
    return addon_codes_of(sub)


def has_feature_addon(sub: Subscription | None, code: str) -> bool:
    return code in effective_addon_codes(sub)


def has_builtin_crm(sub: Subscription | None) -> bool:
    return has_feature_addon(sub, "crm")


def has_email_reminders(sub: Subscription | None) -> bool:
    return has_feature_addon(sub, "email")


def pack_for_mode(mode: str | None) -> dict[str, Any]:
    key = (mode or "appointments").strip()
    return dict(PACKS_BY_MODE.get(key) or PACKS_BY_MODE["appointments"])


def effective_bot_channel(sub: Subscription | None) -> str:
    """Trial unlocks the full Telegram bundle so owners can try both channels."""
    if not sub:
        return BotChannel.none.value
    if sub.status == SubscriptionStatus.trialing:
        return BotChannel.both.value
    qty = getattr(sub, "addon_qty", None)
    if qty is not None:
        from app.services.billing_catalog import channel_from_qty

        return channel_from_qty(qty)
    return normalize_bot_channel(getattr(sub, "bot_channel", None))


def has_text_bot(sub: Subscription | None) -> bool:
    return effective_bot_channel(sub) in (
        BotChannel.text.value,
        BotChannel.both.value,
    )


def has_miniapp(sub: Subscription | None) -> bool:
    return effective_bot_channel(sub) in (
        BotChannel.miniapp.value,
        BotChannel.both.value,
    )

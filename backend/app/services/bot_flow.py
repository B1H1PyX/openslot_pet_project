from __future__ import annotations

from copy import deepcopy
from typing import Any

DEFAULT_BOT_UI_CONFIG: dict[str, Any] = {
    "bot_display_name": "OpenSlot",
    "steps": {
        "welcome": {
            "text": "Вітаємо в {business_name}!\nОберіть дію:",
            "buttons": [{"id": "book", "label": "Записатися"}],
        },
        "services": {
            "text": "Оберіть послугу:",
            "buttons": [],  # filled from services
        },
        "date": {
            "text": "Оберіть дату:",
        },
        "time": {
            "text": "Оберіть час:",
        },
        "contacts": {
            "text": "Введіть ваше імʼя та телефон у форматі:\nІмʼя\n+380...",
        },
        "confirm": {
            "text": "Підтвердіть запис:\n{summary}",
            "buttons": [
                {"id": "confirm", "label": "Підтвердити"},
                {"id": "cancel", "label": "Скасувати"},
            ],
        },
        "success": {
            "text": "Готово! Ви записані.\n{summary}",
        },
        "unavailable": {
            "text": "Запис тимчасово недоступний. Спробуйте пізніше.",
        },
        "owner_notify": {
            "text": "Новий запис!\n{summary}",
        },
        "catalog": {
            "text": "Оберіть товар або страву:",
            "buttons": [],
        },
        "cart": {
            "text": "Ваше замовлення:\n{cart_summary}",
        },
        "order_confirm": {
            "text": "Підтвердіть замовлення:\n{cart_summary}",
            "buttons": [
                {"id": "confirm", "label": "Підтвердити"},
                {"id": "cancel", "label": "Скасувати"},
            ],
        },
        "order_success": {
            "text": "Замовлення прийнято!\n{cart_summary}",
        },
        "order_notify": {
            "text": "Нове замовлення!\n{cart_summary}",
        },
    },
    "nav": {
        "back": "Назад",
        "cancel": "Скасувати",
    },
    "theme_id": "teal",
    "layout_id": "grid",
    "preview_channel": "miniapp",
}


STEP_ORDER = [
    "welcome",
    "services",
    "date",
    "time",
    "contacts",
    "confirm",
    "success",
]

SHOP_STEP_ORDER = [
    "welcome",
    "catalog",
    "cart",
    "contacts",
    "order_confirm",
    "order_success",
]

HOSPITALITY_STEP_ORDER = [
    "welcome",
    "services",
    "catalog",
    "date",
    "time",
    "contacts",
    "confirm",
    "success",
]


def steps_for_mode(mode: str | None) -> list[str]:
    if mode == "shop":
        return list(SHOP_STEP_ORDER)
    if mode == "hospitality":
        return list(HOSPITALITY_STEP_ORDER)
    return list(STEP_ORDER)


def default_bot_ui_config(business_name: str = "OpenSlot") -> dict[str, Any]:
    cfg = deepcopy(DEFAULT_BOT_UI_CONFIG)
    cfg["bot_display_name"] = business_name
    cfg["steps"]["welcome"]["text"] = DEFAULT_BOT_UI_CONFIG["steps"]["welcome"]["text"].format(
        business_name=business_name
    )
    return cfg


def merge_config(stored: dict[str, Any] | None, business_name: str) -> dict[str, Any]:
    base = default_bot_ui_config(business_name)
    if not stored:
        return base
    # shallow-merge top + steps
    out = deepcopy(base)
    out["bot_display_name"] = stored.get("bot_display_name", out["bot_display_name"])
    out["theme_id"] = stored.get("theme_id", out.get("theme_id", "teal"))
    out["layout_id"] = stored.get("layout_id", out.get("layout_id", "grid"))
    out["preview_channel"] = stored.get("preview_channel", out.get("preview_channel", "text"))
    if "nav" in stored:
        out["nav"].update(stored["nav"])
    for step, payload in (stored.get("steps") or {}).items():
        if step not in out["steps"]:
            out["steps"][step] = payload
        else:
            out["steps"][step].update(payload)
    return out

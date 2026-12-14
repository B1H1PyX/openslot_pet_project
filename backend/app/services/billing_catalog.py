"""Subscription assembled from admin-priced add-on SKUs."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from app.core.config import get_settings
from app.db.models import Subscription
from app.services.plans import PlanDef, get_plan
from app.services.platform import cached_platform, platform_addon_price, platform_limit

LEGACY_PRICE_KEYS = {
    "text_bot": "text",
    "miniapp": "miniapp",
    "crm": "crm",
    "email": "email",
}


@dataclass(frozen=True)
class AddonSku:
    code: str
    kind: str  # capacity | feature
    scope: str  # project | account
    title: str
    hint: str
    entitlement: str
    unit_size: int
    default_price_uah: int
    max_qty: int
    group: str


DEFAULT_SKUS: tuple[AddonSku, ...] = (
    AddonSku(
        "extra_products",
        "capacity",
        "project",
        "Товари / страви",
        "Кожні +100 позицій каталогу",
        "max_products",
        100,
        20,
        50,
        "limits",
    ),
    AddonSku(
        "extra_services",
        "capacity",
        "project",
        "Послуги",
        "Кожні +5 послуг у записі",
        "max_services",
        5,
        20,
        40,
        "limits",
    ),
    AddonSku(
        "extra_project",
        "capacity",
        "account",
        "Додатковий проєкт",
        "+1 бізнес у кабінеті на місяць",
        "max_projects",
        1,
        100,
        20,
        "limits",
    ),
    AddonSku(
        "extra_seat",
        "capacity",
        "project",
        "Місце в команді",
        "+1 користувач у цьому проєкті",
        "max_members",
        1,
        50,
        20,
        "limits",
    ),
    AddonSku(
        "extra_blocks",
        "capacity",
        "project",
        "Блоки часу",
        "+20 блоків у графіку",
        "max_blocks",
        20,
        10,
        20,
        "limits",
    ),
    AddonSku(
        "extra_portfolio",
        "capacity",
        "project",
        "Портфоліо",
        "+10 робіт у портфоліо",
        "portfolio_limit",
        10,
        15,
        20,
        "limits",
    ),
    AddonSku(
        "crm",
        "feature",
        "project",
        "База клієнтів",
        "Картки клієнтів і прості задачі",
        "builtin_crm",
        1,
        50,
        1,
        "features",
    ),
    AddonSku(
        "email",
        "feature",
        "project",
        "Нагадування на email",
        "Лист за добу до візиту",
        "email_reminders",
        1,
        30,
        1,
        "features",
    ),
    AddonSku(
        "text_bot",
        "feature",
        "project",
        "Бот у Telegram",
        "Бот із кнопками для запису чи замовлень",
        "text_bot",
        1,
        50,
        1,
        "channels",
    ),
    AddonSku(
        "miniapp",
        "feature",
        "project",
        "Вітрина в Telegram",
        "Каталог і запис прямо в Telegram",
        "miniapp",
        1,
        150,
        1,
        "channels",
    ),
    AddonSku(
        "photos",
        "feature",
        "project",
        "Фото каталогу",
        "Зображення послуг і товарів",
        "service_photos",
        1,
        20,
        1,
        "features",
    ),
    AddonSku(
        "templates",
        "feature",
        "project",
        "Шаблони для ніш",
        "Готові тексти під салон, магазин, кафе",
        "templates",
        1,
        30,
        1,
        "features",
    ),
    AddonSku(
        "reviews",
        "feature",
        "project",
        "Відгуки",
        "Збір і модерація оцінок",
        "reviews",
        1,
        20,
        1,
        "features",
    ),
    AddonSku(
        "waitlist",
        "feature",
        "project",
        "Лист очікування",
        "Заявки на зайняті слоти",
        "waitlist",
        1,
        20,
        1,
        "features",
    ),
    AddonSku(
        "channel_gate",
        "feature",
        "project",
        "Перевірка Telegram-каналу",
        "Доступ лише для підписників",
        "channel_gate",
        1,
        20,
        1,
        "features",
    ),
    AddonSku(
        "no_branding",
        "feature",
        "project",
        "Без брендингу OpenSlot",
        "Сторінка й бот без нашого логотипа",
        "remove_branding",
        1,
        40,
        1,
        "features",
    ),
)

SKU_BY_CODE: dict[str, AddonSku] = {sku.code: sku for sku in DEFAULT_SKUS}


def _catalog_cfg() -> dict[str, Any]:
    data = cached_platform().get("catalog") or {}
    return data if isinstance(data, dict) else {}


def list_skus(*, enabled_only: bool = True) -> list[AddonSku]:
    disabled = set(_catalog_cfg().get("disabled") or [])
    out = []
    for sku in DEFAULT_SKUS:
        if enabled_only and sku.code in disabled:
            continue
        out.append(sku)
    return out


def sku_price_uah(code: str) -> int:
    sku = SKU_BY_CODE.get(code)
    if not sku:
        return 0
    prices = _catalog_cfg().get("prices") or {}
    if code in prices:
        try:
            return max(0, int(prices[code]))
        except (TypeError, ValueError):
            pass
    legacy = LEGACY_PRICE_KEYS.get(code)
    if legacy:
        mapped = platform_addon_price(legacy)
        if mapped:
            return mapped
    return sku.default_price_uah


def sku_unit(code: str) -> int:
    sku = SKU_BY_CODE.get(code)
    if not sku:
        return 0
    units = _catalog_cfg().get("units") or {}
    if code in units:
        try:
            return max(1, int(units[code]))
        except (TypeError, ValueError):
            pass
    return max(1, sku.unit_size)


def _qty_from_value(value: Any) -> int | None:
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"on", "true", "yes", "checked"}:
            return 1
        if text in {"off", "false", "no", ""}:
            return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_addon_qty(raw: Any) -> dict[str, int]:
    if raw is None:
        return {}
    if isinstance(raw, str):
        import json

        text = raw.strip()
        if not text:
            return {}
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            return {}
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, int] = {}
    for code, value in raw.items():
        sku = SKU_BY_CODE.get(str(code))
        if not sku:
            continue
        qty = _qty_from_value(value)
        if qty is None or qty <= 0:
            continue
        out[sku.code] = min(qty, sku.max_qty)
    return out


def split_qty(qty: Mapping[str, int] | None) -> tuple[dict[str, int], dict[str, int]]:
    parsed = parse_addon_qty(qty)
    project: dict[str, int] = {}
    account: dict[str, int] = {}
    for code, n in parsed.items():
        if SKU_BY_CODE[code].scope == "account":
            account[code] = n
        else:
            project[code] = n
    return project, account


def merge_qty(*parts: Mapping[str, int] | None) -> dict[str, int]:
    merged: dict[str, int] = {}
    for part in parts:
        for code, n in parse_addon_qty(part).items():
            merged[code] = merged.get(code, 0) + n
            sku = SKU_BY_CODE[code]
            merged[code] = min(merged[code], sku.max_qty)
    return {code: n for code, n in merged.items() if n > 0}


def addon_qty_price_uah(qty: Mapping[str, int] | None, months: int = 1) -> int:
    monthly = sum(sku_price_uah(code) * n for code, n in parse_addon_qty(qty).items())
    if monthly <= 0:
        return 0
    return monthly * max(1, months)


def qty_from_form(form: Mapping[str, Any]) -> dict[str, int]:
    raw = {}
    for sku in DEFAULT_SKUS:
        key = f"qty_{sku.code}"
        if key in form:
            raw[sku.code] = form.get(key)
    return parse_addon_qty(raw)


def included_limits() -> dict[str, int]:
    s = get_settings()
    return {
        "max_services": platform_limit("start_max_services", s.plan_start_max_services),
        "max_products": platform_limit("start_max_products", s.plan_start_max_products),
        "max_projects": platform_limit("start_max_projects", s.plan_start_max_projects),
        "max_members": platform_limit("start_max_members", s.plan_start_max_members),
        "max_blocks": platform_limit("start_max_blocks", s.plan_start_max_blocks),
        "portfolio_limit": 0,
    }


def entitlements_from_qty(qty: Mapping[str, int] | None) -> PlanDef:
    base = get_plan("start")
    limits = included_limits()
    flags = {
        "service_photos": False,
        "templates": False,
        "channel_gate": False,
        "remove_branding": False,
        "reviews": False,
        "waitlist": False,
        "reminders": False,
    }
    parsed = parse_addon_qty(qty)
    for code, n in parsed.items():
        sku = SKU_BY_CODE[code]
        if sku.kind == "capacity":
            key = sku.entitlement
            if key in limits:
                limits[key] = limits[key] + sku_unit(code) * n
        elif sku.entitlement in flags:
            flags[sku.entitlement] = n > 0
        if code == "email":
            flags["reminders"] = True
    template_limit = 99 if flags["templates"] else 1
    return replace(
        base,
        code="custom",
        name="Збірка",
        tagline="Підписка зібрана з аддонів",
        price_uah=addon_qty_price_uah(parsed),
        max_services=limits["max_services"],
        max_blocks=limits["max_blocks"],
        max_products=limits["max_products"],
        max_projects=limits["max_projects"],
        max_members=limits["max_members"],
        portfolio_limit=limits["portfolio_limit"],
        service_photos=flags["service_photos"],
        templates=flags["templates"],
        template_limit=template_limit,
        channel_gate=flags["channel_gate"],
        remove_branding=flags["remove_branding"],
        reminders=flags["reminders"],
        reviews=flags["reviews"],
        waitlist=flags["waitlist"],
        cta_label="Зібрати підписку",
        cta_href="/app/billing",
    )


def qty_of(sub: Subscription | None) -> dict[str, int] | None:
    if not sub:
        return None
    raw = getattr(sub, "addon_qty", None)
    if raw is None:
        return None
    return parse_addon_qty(raw)


def channel_from_qty(qty: Mapping[str, int] | None) -> str:
    parsed = parse_addon_qty(qty)
    has_text = parsed.get("text_bot", 0) > 0
    has_app = parsed.get("miniapp", 0) > 0
    if has_text and has_app:
        return "both"
    if has_text:
        return "text"
    if has_app:
        return "miniapp"
    return "none"


def feature_codes_from_qty(qty: Mapping[str, int] | None) -> list[str]:
    parsed = parse_addon_qty(qty)
    return [code for code in ("crm", "email") if parsed.get(code, 0) > 0]


def catalog_for_template() -> list[dict[str, Any]]:
    items = []
    for sku in list_skus():
        items.append(
            {
                "code": sku.code,
                "title": sku.title,
                "hint": sku.hint,
                "kind": sku.kind,
                "scope": sku.scope,
                "group": sku.group,
                "unit_size": sku_unit(sku.code),
                "price_uah": sku_price_uah(sku.code),
                "max_qty": sku.max_qty,
            }
        )
    return items


def qty_from_iterable(pairs: Iterable[tuple[str, int]]) -> dict[str, int]:
    return parse_addon_qty({code: n for code, n in pairs})

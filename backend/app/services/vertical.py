"""Business mode helpers: appointments, shop, hospitality.

Product launch gate: only appointments (майстри) are selectable for new
businesses and mode switches. Shop / hospitality stay in the enum and work
for existing inactive businesses, but creation and switch surfaces say «скоро».
"""

from __future__ import annotations

from app.db.models import Business, BusinessMode

SHOP_TYPES = {
    "shop",
    "clothing",
    "flowers",
    "cosmetics_shop",
    "electronics",
    "bakery",
    "grocery",
    "jewelry",
}
HOSPITALITY_TYPES = {"cafe", "restaurant", "banquet", "pizza"}

MODE_LABELS = {
    BusinessMode.appointments.value: "Запис",
    BusinessMode.shop.value: "Магазин",
    BusinessMode.hospitality.value: "Кафе / ресторан",
}

MODE_CHOICES = ((BusinessMode.appointments.value, "Салон / послуги — онлайн-запис"),)

ALL_MODE_CHOICES = (
    (BusinessMode.appointments.value, "Салон / послуги — онлайн-запис"),
    (BusinessMode.shop.value, "Інтернет-магазин — каталог і замовлення"),
    (BusinessMode.hospitality.value, "Кафе / ресторан — столик і меню"),
)

LAUNCHABLE_MODES = frozenset({BusinessMode.appointments.value})
COMING_SOON_MODES = frozenset({BusinessMode.shop.value, BusinessMode.hospitality.value})
COMING_SOON_MODE_MESSAGE = (
    "Магазин і кафе / ресторан — скоро. Зараз доступний онлайн-запис для майстрів."
)


def is_mode_launchable(mode: str | None) -> bool:
    return (mode or "").strip() in LAUNCHABLE_MODES


def coerce_launchable_mode(mode: str | None) -> str:
    cleaned = (mode or "").strip()
    if cleaned in LAUNCHABLE_MODES:
        return cleaned
    return BusinessMode.appointments.value


def mode_switch_allowed(*, current: str | None, target: str | None) -> bool:
    cur = (current or "").strip()
    wanted = (target or "").strip()
    if not wanted or wanted == cur:
        return True
    return is_mode_launchable(wanted)


def mode_choices_for_form(current_mode: str | None = None) -> tuple[tuple[str, str], ...]:
    choices: list[tuple[str, str]] = list(MODE_CHOICES)
    cur = (current_mode or "").strip()
    known = {code for code, _ in choices}
    if cur and cur not in known:
        label = MODE_LABELS.get(cur, cur)
        choices.append((cur, f"{label} (поточний)"))
    return tuple(choices)


def mode_from_type(business_type: str | None) -> str:
    kind = (business_type or "").strip()
    if kind in SHOP_TYPES:
        return BusinessMode.shop.value
    if kind in HOSPITALITY_TYPES:
        return BusinessMode.hospitality.value
    return BusinessMode.appointments.value


def business_mode(business: Business | None) -> str:
    if not business:
        return BusinessMode.appointments.value
    stored = (getattr(business, "mode", None) or "").strip()
    if stored in {m.value for m in BusinessMode}:
        return stored
    return mode_from_type(business.business_type)


def is_shop(business: Business | None) -> bool:
    return business_mode(business) == BusinessMode.shop.value


def is_hospitality(business: Business | None) -> bool:
    return business_mode(business) == BusinessMode.hospitality.value


def has_catalog(business: Business | None) -> bool:
    return business_mode(business) in (
        BusinessMode.shop.value,
        BusinessMode.hospitality.value,
    )


def has_bookings(business: Business | None) -> bool:
    return business_mode(business) in (
        BusinessMode.appointments.value,
        BusinessMode.hospitality.value,
    )


def catalog_noun(business: Business | None) -> str:
    if is_hospitality(business):
        return "меню"
    if is_shop(business):
        return "товари"
    return "послуги"


def catalog_item_noun(business: Business | None) -> str:
    if is_hospitality(business):
        return "страву"
    if is_shop(business):
        return "товар"
    return "послугу"

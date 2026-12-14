"""Vertical business templates (selectable presets, not drag-drop).

Templates are organised along two axes:

- ``niche``: a specific, narrow business niche (manicure, barber, cafe, ...).
  We deliberately avoid broad "beauty salon does everything" buckets — each
  niche only ships copy/services relevant to that niche.
- ``size``: the rough size of the business (``small`` / ``medium`` /
  ``large``), which changes the tone of the bot copy and how many suggested
  services are offered. MVP still creates a single Resource regardless of
  size — "large" only means richer defaults, not more DB entities.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from app.services.bot_flow import default_bot_ui_config


@dataclass(frozen=True)
class SuggestedService:
    name: str
    price: int
    duration_minutes: int
    description: str = ""


@dataclass(frozen=True)
class SizeDef:
    id: str
    label: str
    sublabel: str
    description: str


SIZE_ORDER: tuple[str, ...] = ("small", "medium", "large")

SIZES: dict[str, SizeDef] = {
    "small": SizeDef(
        id="small",
        label="Малий бізнес",
        sublabel="Соло / 1 майстер",
        description=("Один спеціаліст, стислі тексти бота, мінімум послуг для старту."),
    ),
    "medium": SizeDef(
        id="medium",
        label="Середній бізнес",
        sublabel="Невелика команда",
        description=("Кілька фахівців чи столиків, ширший перелік послуг у боті."),
    ),
    "large": SizeDef(
        id="large",
        label="Великий бізнес",
        sublabel="Команда / кілька напрямків",
        description=("Розширені тексти під заклад із командою та повний перелік послуг."),
    ),
}


def list_sizes() -> list[SizeDef]:
    return [SIZES[s] for s in SIZE_ORDER]


NICHE_ORDER: tuple[str, ...] = (
    "manicure",
    "pedicure",
    "brows_lashes",
    "barber",
    "massage",
    "tutor",
    "photo_studio",
    "dental",
    "fitness",
    "auto_service",
    "cafe",
    "restaurant",
    "banquet",
    "clothing",
    "flowers",
    "cosmetics_shop",
    "bakery",
    "grocery",
    "electronics",
    "jewelry",
    "pizza",
)

NICHE_LABELS: dict[str, str] = {
    "manicure": "Манікюр",
    "pedicure": "Педикюр",
    "brows_lashes": "Брови / вії",
    "barber": "Барбер",
    "massage": "Масаж",
    "tutor": "Репетитор",
    "photo_studio": "Фотостудія",
    "dental": "Стоматологія",
    "fitness": "Фітнес / тренер",
    "auto_service": "Автосервіс",
    "cafe": "Кавʼярня",
    "restaurant": "Ресторан",
    "banquet": "Банкет / зал",
    "clothing": "Одяг / бутик",
    "flowers": "Квітковий магазин",
    "cosmetics_shop": "Косметика / shop",
    "bakery": "Пекарня",
    "grocery": "Лавка / продукти",
    "electronics": "Техніка",
    "jewelry": "Прикраси",
    "pizza": "Піцерія",
}

NICHE_MODES: dict[str, str] = {
    "cafe": "hospitality",
    "restaurant": "hospitality",
    "banquet": "hospitality",
    "clothing": "shop",
    "flowers": "shop",
    "cosmetics_shop": "shop",
    "bakery": "shop",
    "grocery": "shop",
    "electronics": "shop",
    "jewelry": "shop",
    "pizza": "hospitality",
}


def list_niches() -> list[dict[str, str]]:
    return [{"id": n, "name": NICHE_LABELS[n]} for n in NICHE_ORDER]


@dataclass(frozen=True)
class SuggestedProduct:
    name: str
    price: int
    category: str = ""
    description: str = ""


@dataclass(frozen=True)
class VerticalTemplate:
    id: str
    niche: str
    size: str
    name: str
    description: str
    business_type: str
    welcome_text: str
    book_label: str = "Записатися"
    suggested_services: tuple[SuggestedService, ...] = field(default_factory=tuple)
    suggested_products: tuple[SuggestedProduct, ...] = field(default_factory=tuple)
    feature_hints: tuple[str, ...] = field(default_factory=tuple)
    services_text: str = "Оберіть послугу:"
    date_text: str | None = None
    time_text: str | None = None
    contacts_text: str | None = None
    confirm_text: str | None = None
    success_text: str | None = None
    unavailable_text: str | None = None
    owner_notify_text: str | None = None
    confirm_label: str | None = None
    cancel_label: str | None = None
    mode: str = "appointments"
    order_label: str | None = None
    theme_id: str = "teal"
    catalog_text: str | None = None


def _table_reservation_ux(
    *,
    services_text: str,
    confirm_text: str,
    success_text: str,
    unavailable_text: str,
    owner_notify_text: str,
) -> dict[str, str]:
    """Shared Ukrainian bot_ui_config texts for table / hall reservation niches."""
    return {
        "services_text": services_text,
        "date_text": "Оберіть дату візиту:",
        "time_text": "Оберіть зручний час:",
        "contacts_text": ("Введіть імʼя та телефон для бронювання у форматі:\nІмʼя\n+380..."),
        "confirm_text": confirm_text,
        "success_text": success_text,
        "unavailable_text": unavailable_text,
        "owner_notify_text": owner_notify_text,
        "confirm_label": "Підтвердити",
        "cancel_label": "Скасувати",
    }


def _tpl(niche: str, size: str, **kwargs: Any) -> VerticalTemplate:
    kwargs.setdefault("mode", NICHE_MODES.get(niche, "appointments"))
    if kwargs["mode"] == "shop":
        kwargs.setdefault("book_label", "Каталог")
        kwargs.setdefault("services_text", "Оберіть товар:")
        kwargs.setdefault("theme_id", "sand")
    elif kwargs["mode"] == "hospitality":
        kwargs.setdefault("order_label", "Замовити з меню")
        kwargs.setdefault("theme_id", "sand")
        kwargs.setdefault(
            "catalog_text",
            "Оберіть напої та страви — додамо до замовлення.",
        )
    return VerticalTemplate(
        id=f"{niche}_{size}",
        niche=niche,
        size=size,
        name=NICHE_LABELS[niche],
        business_type=niche,
        **kwargs,
    )


_CAFE_UX = _table_reservation_ux(
    services_text="Оберіть тип столика:",
    confirm_text="Підтвердіть бронювання столика:\n{summary}",
    success_text="Столик заброньовано! Чекаємо вас.\n{summary}",
    unavailable_text=("На цей час немає вільних столиків. Оберіть інший слот або дату."),
    owner_notify_text="Нове бронювання столика!\n{summary}",
)

_RESTAURANT_UX = _table_reservation_ux(
    services_text="Оберіть столик:",
    confirm_text="Підтвердіть бронювання столика:\n{summary}",
    success_text="Столик заброньовано. До зустрічі!\n{summary}",
    unavailable_text=("На жаль, цей час уже зайнятий. Оберіть інший слот для столика."),
    owner_notify_text="Нове бронювання в ресторані!\n{summary}",
)

_BANQUET_UX = _table_reservation_ux(
    services_text="Оберіть формат залу:",
    confirm_text="Підтвердіть бронювання зали:\n{summary}",
    success_text="Залу заброньовано. Дякуємо!\n{summary}",
    unavailable_text=("На цей час зала недоступна. Оберіть інший слот або формат."),
    owner_notify_text="Нове бронювання зали!\n{summary}",
)

_CAFE_MENU = (
    SuggestedProduct("Еспресо", 45, "Напої"),
    SuggestedProduct("Капучино", 65, "Напої"),
    SuggestedProduct("Круасан", 80, "Випічка"),
)

_RESTAURANT_MENU = (
    SuggestedProduct("Борщ", 120, "Перші"),
    SuggestedProduct("Стейк", 390, "Гарячі"),
    SuggestedProduct("Тірамісу", 140, "Десерти"),
)


_TEMPLATE_LIST: list[VerticalTemplate] = [
    # ---- Манікюр -----------------------------------------------------
    _tpl(
        "manicure",
        "small",
        description=("Соло-майстриня манікюру: базові послуги, простий запис на зручний час."),
        welcome_text=("Вітаємо в {business_name}!\nЗапишіться на манікюр у зручний для вас час."),
        book_label="Записатися",
        suggested_services=(
            SuggestedService("Класичний манікюр", 350, 60),
            SuggestedService("Манікюр з покриттям (гель-лак)", 500, 90),
            SuggestedService("Зняття старого покриття", 100, 20),
        ),
        feature_hints=("Фото робіт у портфоліо", "Нагадування клієнткам за 24 год"),
    ),
    _tpl(
        "manicure",
        "medium",
        description=("Невеликий манікюрний кабінет із кількома майстринями та ширшим меню."),
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Наша команда майстринь чекає на вас — оберіть послугу "
            "манікюру та зручний час."
        ),
        book_label="Записатися",
        suggested_services=(
            SuggestedService("Класичний манікюр", 350, 60),
            SuggestedService("Манікюр з покриттям (гель-лак)", 500, 90),
            SuggestedService("Дизайн нігтів (2 нігті)", 100, 20),
            SuggestedService("Чоловічий манікюр", 400, 60),
        ),
        feature_hints=(
            "Ширше портфоліо фото",
            "Нагадування клієнткам за 24 год",
            "Кілька майстринь у розкладі (Pro)",
        ),
    ),
    _tpl(
        "manicure",
        "large",
        description=(
            "Мережа манікюрних студій або великий кабінет: повний спектр послуг і преміум-тексти."
        ),
        welcome_text=(
            "Вітаємо у студії {business_name}!\n"
            "Повний спектр манікюрних послуг — від класики до складного "
            "дизайну. Оберіть послугу та час."
        ),
        book_label="Записатися",
        suggested_services=(
            SuggestedService("Класичний манікюр", 400, 60),
            SuggestedService("Манікюр з покриттям (гель-лак)", 550, 90),
            SuggestedService("Складний дизайн (від 3 нігтів)", 200, 30),
            SuggestedService("Чоловічий манікюр", 450, 60),
            SuggestedService("Зняття + відновлення нігтя", 250, 40),
        ),
        feature_hints=(
            "Розширене портфоліо на кожній послузі",
            "Нагадування клієнткам за 24 год",
            "Кілька філій / фахівців (Business)",
        ),
    ),
    # ---- Педикюр -------------------------------------------------------
    _tpl(
        "pedicure",
        "small",
        description="Соло-майстриня педикюру, базові послуги для старту.",
        welcome_text=("Вітаємо в {business_name}!\nЗапишіться на педикюр у зручний час."),
        book_label="Записатися",
        suggested_services=(
            SuggestedService("Класичний педикюр", 450, 60),
            SuggestedService("Апаратний педикюр", 550, 75),
            SuggestedService("Педикюр з покриттям", 600, 90),
        ),
        feature_hints=("Фото робіт у портфоліо", "Нагадування клієнткам за 24 год"),
    ),
    _tpl(
        "pedicure",
        "medium",
        description="Кабінет педикюру з кількома майстринями та ширшим меню.",
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Наша команда майстринь педикюру чекає — оберіть послугу та час."
        ),
        book_label="Записатися",
        suggested_services=(
            SuggestedService("Класичний педикюр", 450, 60),
            SuggestedService("Апаратний педикюр", 550, 75),
            SuggestedService("Педикюр з покриттям", 600, 90),
            SuggestedService("Чоловічий педикюр", 500, 60),
        ),
        feature_hints=(
            "Ширше портфоліо фото",
            "Нагадування клієнткам за 24 год",
            "Кілька майстринь у розкладі (Pro)",
        ),
    ),
    _tpl(
        "pedicure",
        "large",
        description=("Велика студія педикюру: повний спектр SPA-послуг для ніг."),
        welcome_text=(
            "Вітаємо у студії {business_name}!\n"
            "Повний спектр педикюру та SPA-догляду для ніг — оберіть "
            "послугу та час."
        ),
        book_label="Записатися",
        suggested_services=(
            SuggestedService("Класичний педикюр", 500, 60),
            SuggestedService("Апаратний педикюр", 600, 75),
            SuggestedService("Педикюр з покриттям", 650, 90),
            SuggestedService("SPA-педикюр з масажем", 750, 90),
            SuggestedService("Чоловічий педикюр", 550, 60),
        ),
        feature_hints=(
            "Розширене портфоліо на кожній послузі",
            "Нагадування клієнткам за 24 год",
            "Кілька філій / фахівців (Business)",
        ),
    ),
    # ---- Брови / вії -----------------------------------------------------
    _tpl(
        "brows_lashes",
        "small",
        description="Одна майстриня з корекції брів та нарощування вій.",
        welcome_text=(
            "Вітаємо в {business_name}!\nОберіть послугу для брів чи вій та зручний час."
        ),
        book_label="Записатися",
        suggested_services=(
            SuggestedService("Корекція + фарбування брів", 300, 40),
            SuggestedService("Ламінування брів", 450, 60),
            SuggestedService("Нарощування вій (класика)", 600, 120),
        ),
        feature_hints=("Фото «до / після» на послугах", "Нагадування клієнткам"),
    ),
    _tpl(
        "brows_lashes",
        "medium",
        description="Кабінет брів і вій з кількома майстринями.",
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Наша команда майстринь чекає — оберіть послугу для брів "
            "чи вій та зручний час."
        ),
        book_label="Записатися",
        suggested_services=(
            SuggestedService("Корекція + фарбування брів", 300, 40),
            SuggestedService("Ламінування брів", 450, 60),
            SuggestedService("Нарощування вій (класика)", 600, 120),
            SuggestedService("Ламінування вій", 500, 60),
        ),
        feature_hints=(
            "Фото «до / після» на послугах",
            "Нагадування клієнткам",
            "Кілька майстринь у розкладі (Pro)",
        ),
    ),
    _tpl(
        "brows_lashes",
        "large",
        description="Студія брів і вій з повним спектром послуг та комплексами.",
        welcome_text=(
            "Вітаємо у студії {business_name}!\n"
            "Повний спектр послуг для брів і вій — оберіть послугу та час."
        ),
        book_label="Записатися",
        suggested_services=(
            SuggestedService("Корекція + фарбування брів", 350, 40),
            SuggestedService("Ламінування брів", 500, 60),
            SuggestedService("Об'ємне нарощування вій", 750, 150),
            SuggestedService("Ламінування вій", 550, 60),
            SuggestedService("Комплекс «брови + вії»", 900, 180),
        ),
        feature_hints=(
            "Розширене портфоліо «до / після»",
            "Нагадування клієнткам",
            "Кілька філій / фахівців (Business)",
        ),
    ),
    # ---- Барбер -----------------------------------------------------
    _tpl(
        "barber",
        "small",
        description="Один барбер: стрижки, борода, швидкий запис.",
        welcome_text=("Привіт! Це {business_name}.\nОбери стрижку чи комбо — і слот у календарі."),
        book_label="Записатись",
        suggested_services=(
            SuggestedService("Стрижка", 400, 45),
            SuggestedService("Борода", 250, 30),
            SuggestedService("Стрижка + борода", 550, 70, "Комбо"),
        ),
        feature_hints=("Перевірка підписки на канал шопу", "Фото стилів"),
    ),
    _tpl(
        "barber",
        "medium",
        description="Барбершоп із кількома майстрами та ширшим меню догляду.",
        welcome_text=(
            "Привіт! Це {business_name}.\n"
            "Наша команда барберів чекає — обери послугу та зручний час."
        ),
        book_label="Записатись",
        suggested_services=(
            SuggestedService("Стрижка", 400, 45),
            SuggestedService("Борода", 250, 30),
            SuggestedService("Стрижка + борода", 550, 70, "Комбо"),
            SuggestedService("Оформлення брів (чоловіче)", 150, 20),
        ),
        feature_hints=(
            "Перевірка підписки на канал шопу",
            "Фото стилів",
            "Кілька барберів у графіку (Pro)",
        ),
    ),
    _tpl(
        "barber",
        "large",
        description=("Мережа барбершопів чи великий заклад із повним меню грумінгу."),
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Повний спектр барбер-послуг — від класичної стрижки до "
            "преміум-догляду."
        ),
        book_label="Записатись",
        suggested_services=(
            SuggestedService("Стрижка", 450, 45),
            SuggestedService("Борода", 300, 30),
            SuggestedService("Стрижка + борода", 650, 70, "Комбо"),
            SuggestedService("Дитяча стрижка", 300, 30),
            SuggestedService("Преміум-догляд", 950, 90, "Стрижка + борода + SPA для обличчя"),
        ),
        feature_hints=(
            "Перевірка підписки на канал шопу",
            "Фото стилів",
            "Кілька філій / барберів (Business)",
        ),
    ),
    # ---- Масаж -----------------------------------------------------
    _tpl(
        "massage",
        "small",
        description="Один масажист, базові види масажу, простий запис.",
        welcome_text=("Вітаємо в {business_name}!\nОберіть вид масажу та зручний час для сеансу."),
        book_label="Записатися на масаж",
        suggested_services=(
            SuggestedService("Класичний масаж (60 хв)", 600, 60),
            SuggestedService("Спортивний масаж (60 хв)", 700, 60),
            SuggestedService("Антицелюлітний масаж", 650, 45),
        ),
        feature_hints=("Нагадування клієнтам за 24 год", "Опис протипоказань на послугах"),
    ),
    _tpl(
        "massage",
        "medium",
        description="Кабінет масажу з кількома фахівцями та ширшим меню.",
        welcome_text=(
            "Вітаємо в {business_name}!\nНаша команда масажистів чекає — оберіть вид масажу та час."
        ),
        book_label="Записатися на масаж",
        suggested_services=(
            SuggestedService("Класичний масаж (60 хв)", 600, 60),
            SuggestedService("Спортивний масаж (60 хв)", 700, 60),
            SuggestedService("Антицелюлітний масаж", 650, 45),
            SuggestedService("Масаж спини і шиї (30 хв)", 400, 30),
        ),
        feature_hints=(
            "Нагадування клієнтам за 24 год",
            "Опис протипоказань на послугах",
            "Кілька масажистів у графіку (Pro)",
        ),
    ),
    _tpl(
        "massage",
        "large",
        description="SPA-центр із командою фахівців та повним переліком процедур.",
        welcome_text=(
            "Вітаємо в SPA-центрі {business_name}!\n"
            "Повний спектр масажних та SPA-процедур — оберіть послугу та час."
        ),
        book_label="Записатися на масаж",
        suggested_services=(
            SuggestedService("Класичний масаж (60 хв)", 700, 60),
            SuggestedService("Спортивний масаж (60 хв)", 800, 60),
            SuggestedService("Антицелюлітний масаж", 750, 45),
            SuggestedService("Масаж спини і шиї (30 хв)", 450, 30),
            SuggestedService("Комплекс SPA-догляду (90 хв)", 1400, 90),
        ),
        feature_hints=(
            "Нагадування клієнтам за 24 год",
            "Опис протипоказань на послугах",
            "Кілька філій / кабінетів (Business)",
        ),
    ),
    # ---- Репетитор -----------------------------------------------------
    _tpl(
        "tutor",
        "small",
        description="Індивідуальні заняття: мови, школа, підготовка до ЗНО.",
        welcome_text=(
            "Вітаю! Я {business_name}.\nОберіть формат заняття та зручний час для уроку."
        ),
        book_label="Забронювати урок",
        suggested_services=(
            SuggestedService("Урок 45 хв", 400, 45, "Індивідуально"),
            SuggestedService("Урок 60 хв", 500, 60),
            SuggestedService("Пробне заняття", 250, 30, "Знайомство"),
        ),
        feature_hints=("Блокування зайнятих годин", "Нагадування учням"),
    ),
    _tpl(
        "tutor",
        "medium",
        description="Невеликий навчальний центр із кількома викладачами.",
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Наша команда викладачів чекає — оберіть формат заняття та час."
        ),
        book_label="Забронювати урок",
        suggested_services=(
            SuggestedService("Урок 45 хв", 400, 45, "Індивідуально"),
            SuggestedService("Урок 60 хв", 500, 60),
            SuggestedService("Пробне заняття", 250, 30, "Знайомство"),
            SuggestedService("Групове заняття (до 4 осіб)", 300, 60),
        ),
        feature_hints=(
            "Блокування зайнятих годин",
            "Нагадування учням",
            "Кілька викладачів у розкладі (Pro)",
        ),
    ),
    _tpl(
        "tutor",
        "large",
        description="Освітній центр / школа з командою викладачів і курсами.",
        welcome_text=(
            "Вітаємо в освітньому центрі {business_name}!\n"
            "Оберіть курс, формат заняття чи пробний урок і зручний час."
        ),
        book_label="Забронювати урок",
        suggested_services=(
            SuggestedService("Урок 45 хв", 450, 45, "Індивідуально"),
            SuggestedService("Урок 60 хв", 550, 60),
            SuggestedService("Пробне заняття", 250, 30, "Знайомство"),
            SuggestedService("Групове заняття (до 6 осіб)", 350, 60),
            SuggestedService("Курс підготовки (пакет 10 занять)", 4500, 60),
        ),
        feature_hints=(
            "Блокування зайнятих годин",
            "Нагадування учням",
            "Кілька філій / викладачів (Business)",
        ),
    ),
    # ---- Фотостудія -----------------------------------------------------
    _tpl(
        "photo_studio",
        "small",
        description="Оренда залу / фотосесії з фіксованою тривалістю слота.",
        welcome_text=("Вітаємо в {business_name}!\nОберіть пакет зйомки або оренду залу."),
        book_label="Забронювати слот",
        suggested_services=(
            SuggestedService("Оренда залу 1 год", 800, 60),
            SuggestedService("Портретна зйомка", 1500, 90),
            SuggestedService("Express 30 хв", 500, 30),
        ),
        feature_hints=("Фото залу на послугах", "Ліміти Business-тарифу"),
    ),
    _tpl(
        "photo_studio",
        "medium",
        description="Фотостудія з кількома залами або фотографами.",
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Наша команда фотографів чекає — оберіть пакет зйомки чи "
            "оренду залу."
        ),
        book_label="Забронювати слот",
        suggested_services=(
            SuggestedService("Оренда залу 1 год", 800, 60),
            SuggestedService("Портретна зйомка", 1500, 90),
            SuggestedService("Express 30 хв", 500, 30),
            SuggestedService("Пакет «Сім'я»", 2000, 120),
        ),
        feature_hints=(
            "Фото залу на послугах",
            "Кілька фотографів / залів (Pro)",
        ),
    ),
    _tpl(
        "photo_studio",
        "large",
        description="Мережа фотостудій із кількома залами та повним переліком пакетів.",
        welcome_text=(
            "Вітаємо у студії {business_name}!\n"
            "Повний перелік пакетів зйомки та оренди залів — оберіть слот."
        ),
        book_label="Забронювати слот",
        suggested_services=(
            SuggestedService("Оренда залу 1 год", 900, 60),
            SuggestedService("Портретна зйомка", 1700, 90),
            SuggestedService("Express 30 хв", 550, 30),
            SuggestedService("Пакет «Сім'я»", 2200, 120),
            SuggestedService("Весільна / event-зйомка", 6000, 240),
        ),
        feature_hints=(
            "Фото залів на послугах",
            "Кілька філій / залів (Business)",
        ),
    ),
    # ---- Кавʼярня (столики) -----------------------------------------------------
    _tpl(
        "cafe",
        "small",
        description="Невелика кавʼярня з кількома столиками, простий запис.",
        welcome_text=(
            "Вітаємо в {business_name}!\nМи невелика кавʼярня — забронюйте столик заздалегідь."
        ),
        book_label="Забронювати столик",
        suggested_services=(
            SuggestedService("Столик на 2", 0, 60, "Без передоплати"),
            SuggestedService("Столик на 4", 0, 60, "Без передоплати"),
        ),
        feature_hints=("Нагадування гостям",),
        suggested_products=_CAFE_MENU,
        **_CAFE_UX,
    ),
    _tpl(
        "cafe",
        "medium",
        description=(
            "Бронювання столика: тексти бота під кавʼярню, без дзвінків і переписки «чи є місце?»."
        ),
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Оберіть столик і зручний час — ми підготуємо місце для вас."
        ),
        book_label="Забронювати столик",
        suggested_services=(
            SuggestedService("Столик на 2", 0, 90, "Без передоплати"),
            SuggestedService("Столик на 4", 0, 90, "Без передоплати"),
            SuggestedService("Місце біля вікна", 0, 60, "На двох"),
        ),
        feature_hints=("Нагадування гостям", "Фото зали на послугах"),
        suggested_products=_CAFE_MENU,
        **_CAFE_UX,
    ),
    _tpl(
        "cafe",
        "large",
        description="Велика кавʼярня чи мережа з кількома залами / точками.",
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Оберіть зручний зал і час — забронюємо столик у будь-якій "
            "нашій точці."
        ),
        book_label="Забронювати столик",
        suggested_services=(
            SuggestedService("Столик на 2", 0, 90, "Без передоплати"),
            SuggestedService("Столик на 4", 0, 90, "Без передоплати"),
            SuggestedService("Місце біля вікна", 0, 60, "На двох"),
            SuggestedService("Столик на компанію 6–8", 0, 120, "Для групи"),
        ),
        feature_hints=(
            "Нагадування гостям",
            "Фото зали на послугах",
            "Кілька точок / залів (Business)",
        ),
        **_CAFE_UX,
    ),
    # ---- Ресторан -----------------------------------------------------
    _tpl(
        "restaurant",
        "small",
        description="Невеликий ресторан чи бістро на кілька столиків.",
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Забронюйте столик на зручний час — місць небагато, тож "
            "радимо бронювати заздалегідь."
        ),
        book_label="Забронювати столик",
        suggested_services=(
            SuggestedService("Столик на 2", 0, 90, "Романтична вечеря"),
            SuggestedService("Столик на 4", 0, 120),
        ),
        feature_hints=("Нагадування гостям",),
        **_RESTAURANT_UX,
    ),
    _tpl(
        "restaurant",
        "medium",
        description=(
            "Бронювання столика на вечерю чи компанію. Тексти бота під ресторанний reserve-flow."
        ),
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Забронюйте столик на зручний час — без дзвінків і очікування "
            "відповіді."
        ),
        book_label="Забронювати столик",
        suggested_services=(
            SuggestedService("Столик на 2", 0, 120, "Романтична вечеря"),
            SuggestedService("Столик на 4", 0, 150),
            SuggestedService("Столик на компанію 6–8", 0, 180, "Для групи"),
        ),
        feature_hints=("Нагадування гостям", "Перевірка підписки на канал"),
        **_RESTAURANT_UX,
    ),
    _tpl(
        "restaurant",
        "large",
        description="Великий ресторан із кількома залами та бенкетним меню.",
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Оберіть зал і зручний час — забронюємо столик чи місце для "
            "вашої компанії."
        ),
        book_label="Забронювати столик",
        suggested_services=(
            SuggestedService("Столик на 2", 0, 120, "Романтична вечеря"),
            SuggestedService("Столик на 4", 0, 150),
            SuggestedService("Столик на компанію 6–8", 0, 180, "Для групи"),
            SuggestedService("VIP-зал на компанію", 0, 180, "Окрема зала"),
        ),
        feature_hints=(
            "Нагадування гостям",
            "Перевірка підписки на канал",
            "Кілька залів / філій (Business)",
        ),
        **_RESTAURANT_UX,
    ),
    # ---- Банкет / зал -----------------------------------------------------
    _tpl(
        "banquet",
        "small",
        description="Невелика зала для камерних подій та святкувань.",
        welcome_text=(
            "Вітаємо в {business_name}!\nОберіть слот — забронюємо залу під вашу камерну подію."
        ),
        book_label="Забронювати залу",
        suggested_services=(
            SuggestedService("Оренда зали 2 год", 2000, 120),
            SuggestedService("Банкет до 10 гостей", 3500, 180),
        ),
        feature_hints=("Фото зали на послугах",),
        **_BANQUET_UX,
    ),
    _tpl(
        "banquet",
        "medium",
        description=(
            "Оренда зали та банкети: той самий слот-flow, але тексти про бронювання приміщення."
        ),
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Оберіть формат заходу та слот — забронюємо залу під вашу подію."
        ),
        book_label="Забронювати залу",
        suggested_services=(
            SuggestedService("Банкет до 10 гостей", 4000, 180),
            SuggestedService("Банкет до 20 гостей", 8000, 240),
            SuggestedService("Оренда зали 2 год", 2500, 120),
        ),
        feature_hints=("Фото зали на послугах", "Ліміти Business-тарифу"),
        **_BANQUET_UX,
    ),
    _tpl(
        "banquet",
        "large",
        description="Кілька зал / банкетний комплекс для великих подій.",
        welcome_text=(
            "Вітаємо в {business_name}!\n"
            "Оберіть залу, формат заходу та слот — підготуємо приміщення "
            "під вашу подію."
        ),
        book_label="Забронювати залу",
        suggested_services=(
            SuggestedService("Банкет до 20 гостей", 8000, 240),
            SuggestedService("Банкет до 50 гостей", 18000, 300),
            SuggestedService("Оренда великої зали 3 год", 6000, 180),
        ),
        feature_hints=(
            "Фото зал на послугах",
            "Ліміти Business-тарифу",
            "Кілька зал одночасно (Business)",
        ),
        **_BANQUET_UX,
    ),
    # ---- Стоматологія -----------------------------------------------------
    _tpl(
        "dental",
        "small",
        description="Кабінет стоматолога: огляд, гігієна, запис на прийом.",
        welcome_text=("Вітаємо в {business_name}!\nОберіть послугу та зручний час прийому."),
        suggested_services=(
            SuggestedService("Консультація", 400, 30),
            SuggestedService("Професійна гігієна", 1200, 60),
            SuggestedService("Лікування карієсу", 1800, 60),
        ),
        feature_hints=("Нагадування пацієнтам", "Правила скасування"),
    ),
    _tpl(
        "dental",
        "medium",
        description="Стоматологічна клініка з кількома лікарями.",
        welcome_text=("Вітаємо в {business_name}!\nОберіть послугу — запишемо до лікаря."),
        suggested_services=(
            SuggestedService("Консультація", 500, 30),
            SuggestedService("Професійна гігієна", 1400, 60),
            SuggestedService("Лікування карієсу", 2000, 75),
            SuggestedService("Відбілювання", 3500, 90),
        ),
        feature_hints=("Нагадування пацієнтам", "Лист очікування"),
    ),
    _tpl(
        "dental",
        "large",
        description="Багатопрофільна стоматологія з кількома кабінетами.",
        welcome_text=(
            "Вітаємо в клініці {business_name}!\n"
            "Повний спектр стоматології — оберіть послугу та час."
        ),
        suggested_services=(
            SuggestedService("Консультація", 600, 30),
            SuggestedService("Професійна гігієна", 1600, 60),
            SuggestedService("Лікування каналів", 2800, 90),
            SuggestedService("Імплантація (консультація)", 800, 40),
            SuggestedService("Відбілювання", 4000, 90),
        ),
        feature_hints=("CRM пацієнтів", "Кілька кабінетів (Business)"),
        theme_id="mist",
    ),
    # ---- Фітнес -----------------------------------------------------
    _tpl(
        "fitness",
        "small",
        description="Персональний тренер: тренування та консультації.",
        welcome_text=("Привіт! Це {business_name}.\nОберіть тренування і слот у залі."),
        suggested_services=(
            SuggestedService("Персональне тренування", 600, 60),
            SuggestedService("Консультація з харчування", 400, 40),
        ),
        feature_hints=("Нагадування клієнтам",),
        theme_id="forest",
    ),
    _tpl(
        "fitness",
        "medium",
        description="Невелика студія з груповими та персональними заняттями.",
        welcome_text=("Вітаємо в {business_name}!\nОберіть заняття та зручний час."),
        suggested_services=(
            SuggestedService("Персональне тренування", 650, 60),
            SuggestedService("Групове заняття", 250, 50),
            SuggestedService("Розтяжка / mobility", 300, 45),
        ),
        feature_hints=("Нагадування", "Фото залу"),
        theme_id="forest",
    ),
    _tpl(
        "fitness",
        "large",
        description="Фітнес-клуб з розкладом залів і тренерів.",
        welcome_text=(
            "Вітаємо в {business_name}!\nОберіть напрям і час — місце в групі чи з тренером."
        ),
        suggested_services=(
            SuggestedService("Персональне тренування", 800, 60),
            SuggestedService("Групове заняття", 280, 50),
            SuggestedService("Йога", 320, 60),
            SuggestedService("Функціональне тренування", 350, 55),
        ),
        feature_hints=("Розклад груп", "Кілька залів"),
        theme_id="forest",
    ),
    # ---- Автосервіс -----------------------------------------------------
    _tpl(
        "auto_service",
        "small",
        description="Один пост: заміна оливи, діагностика, шиномонтаж.",
        welcome_text=("Це {business_name}.\nОберіть послугу й час, щоб не чекати в черзі."),
        suggested_services=(
            SuggestedService("Заміна оливи", 800, 60),
            SuggestedService("Діагностика", 500, 40),
            SuggestedService("Шиномонтаж (4 колеса)", 700, 50),
        ),
        feature_hints=("Нагадування про візит",),
        theme_id="ink",
    ),
    _tpl(
        "auto_service",
        "medium",
        description="СТО з кількома постами й типовим меню робіт.",
        welcome_text=("Вітаємо в {business_name}!\nОберіть послугу — підженемо пост під ваш час."),
        suggested_services=(
            SuggestedService("Заміна оливи", 900, 60),
            SuggestedService("Діагностика підвіски", 700, 50),
            SuggestedService("Шиномонтаж", 750, 50),
            SuggestedService("Розвал-сходження", 1100, 70),
        ),
        feature_hints=("Нагадування", "Лист очікування"),
        theme_id="ink",
    ),
    _tpl(
        "auto_service",
        "large",
        description="Велике СТО: кузов, електрика, кілька постів.",
        welcome_text=("Вітаємо в {business_name}!\nПовний спектр робіт — оберіть послугу та слот."),
        suggested_services=(
            SuggestedService("Заміна оливи", 1000, 60),
            SuggestedService("Комплексна діагностика", 1200, 80),
            SuggestedService("Шиномонтаж + балансування", 900, 60),
            SuggestedService("Розвал-сходження", 1300, 80),
        ),
        feature_hints=("CRM клієнтів", "Кілька постів"),
        theme_id="ink",
    ),
    # ---- Магазин одягу -----------------------------------------------------
    _tpl(
        "clothing",
        "small",
        description="Бутик: каталог, розміри, замовлення з самовивозом.",
        welcome_text=("Вітаємо в {business_name}!\nОберіть речі з каталогу — зберемо замовлення."),
        suggested_products=(
            SuggestedProduct("Футболка oversize", 890, "Одяг"),
            SuggestedProduct("Джинси", 1890, "Одяг"),
            SuggestedProduct("Шопер", 350, "Аксесуари"),
        ),
        feature_hints=("Фото товарів", "Замовлення в боті й Mini App"),
        catalog_text="Оберіть товар:",
    ),
    _tpl(
        "clothing",
        "medium",
        description="Магазин одягу з ширшим каталогом і доставкою.",
        welcome_text=("Вітаємо в {business_name}!\nКаталог оновлюється щотижня — оберіть речі."),
        suggested_products=(
            SuggestedProduct("Футболка oversize", 890, "Одяг"),
            SuggestedProduct("Джинси", 1890, "Одяг"),
            SuggestedProduct("Сукня", 2200, "Одяг"),
            SuggestedProduct("Шопер", 350, "Аксесуари"),
        ),
        feature_hints=("Фото товарів", "CRM замовлень"),
        catalog_text="Оберіть товар:",
    ),
    _tpl(
        "clothing",
        "large",
        description="Мережа бутиків або великий шоурум з повним каталогом.",
        welcome_text=(
            "Вітаємо в {business_name}!\nПовний каталог — замовлення онлайн або самовивіз."
        ),
        suggested_products=(
            SuggestedProduct("Футболка oversize", 990, "Одяг"),
            SuggestedProduct("Джинси", 2100, "Одяг"),
            SuggestedProduct("Сукня", 2500, "Одяг"),
            SuggestedProduct("Куртка", 4200, "Одяг"),
            SuggestedProduct("Шопер", 390, "Аксесуари"),
        ),
        feature_hints=("Великий каталог", "Mini App-вітрина"),
        catalog_text="Оберіть товар:",
    ),
    # ---- Квіти -----------------------------------------------------
    _tpl(
        "flowers",
        "small",
        description="Квітковий кіоск: букети на замовлення.",
        welcome_text=("Вітаємо в {business_name}!\nОберіть букет або зберіть композицію."),
        suggested_products=(
            SuggestedProduct("Монобукет троянд", 750, "Букети"),
            SuggestedProduct("Сезонний мікс", 650, "Букети"),
            SuggestedProduct("Тюльпани 15 шт", 450, "Букети"),
        ),
        feature_hints=("Фото робіт", "Самовивіз і доставка"),
        catalog_text="Оберіть букет:",
        theme_id="mist",
    ),
    _tpl(
        "flowers",
        "medium",
        description="Квіткова студія з доставкою по місту.",
        welcome_text=(
            "Вітаємо в {business_name}!\nБукети, композиції й доставка — оберіть з каталогу."
        ),
        suggested_products=(
            SuggestedProduct("Монобукет троянд", 850, "Букети"),
            SuggestedProduct("Коробка з квітами", 1200, "Композиції"),
            SuggestedProduct("Сезонний мікс", 700, "Букети"),
            SuggestedProduct("Доставка по місту", 150, "Послуги"),
        ),
        feature_hints=("Доставка", "Mini App-каталог"),
        catalog_text="Оберіть букет:",
        theme_id="mist",
    ),
    _tpl(
        "flowers",
        "large",
        description="Мережа квіткових або студія з подіями.",
        welcome_text=("Вітаємо в {business_name}!\nБукети, оформлення свят і доставка."),
        suggested_products=(
            SuggestedProduct("Преміум-букет", 1800, "Букети"),
            SuggestedProduct("Коробка з квітами", 1400, "Композиції"),
            SuggestedProduct("Оформлення столу", 3500, "Події"),
            SuggestedProduct("Доставка", 180, "Послуги"),
        ),
        feature_hints=("Події", "Великий каталог"),
        catalog_text="Оберіть букет:",
        theme_id="mist",
    ),
    # ---- Косметика shop -----------------------------------------------------
    _tpl(
        "cosmetics_shop",
        "small",
        description="Невеликий магазин догляду: каталог і самовивіз.",
        welcome_text=("Вітаємо в {business_name}!\nОберіть засоби з полиці — зберемо замовлення."),
        suggested_products=(
            SuggestedProduct("Крем для рук", 220, "Догляд"),
            SuggestedProduct("Олія для кутикули", 180, "Догляд"),
            SuggestedProduct("Спрей для волосся", 340, "Волосся"),
        ),
        feature_hints=("Фото товарів",),
        catalog_text="Оберіть товар:",
        theme_id="sand",
    ),
    _tpl(
        "cosmetics_shop",
        "medium",
        description="Магазин косметики з доставкою та консультацією.",
        welcome_text=(
            "Вітаємо в {business_name}!\nКаталог догляду — замовлення в боті або Mini App."
        ),
        suggested_products=(
            SuggestedProduct("Крем для рук", 240, "Догляд"),
            SuggestedProduct("Сироватка", 690, "Обличчя"),
            SuggestedProduct("Спрей для волосся", 360, "Волосся"),
            SuggestedProduct("Набір мініатюр", 490, "Набори"),
        ),
        feature_hints=("CRM клієнтів", "Mini App"),
        catalog_text="Оберіть товар:",
        theme_id="sand",
    ),
    _tpl(
        "cosmetics_shop",
        "large",
        description="Великий beauty-shop або мережа з повним каталогом.",
        welcome_text=("Вітаємо в {business_name}!\nПовний каталог догляду — замовляйте онлайн."),
        suggested_products=(
            SuggestedProduct("Крем для рук", 260, "Догляд"),
            SuggestedProduct("Сироватка", 790, "Обличчя"),
            SuggestedProduct("Спрей для волосся", 390, "Волосся"),
            SuggestedProduct("Набір мініатюр", 560, "Набори"),
            SuggestedProduct("Подарунковий бокс", 1290, "Набори"),
        ),
        feature_hints=("Великий каталог", "Інтеграція з CRM"),
        catalog_text="Оберіть товар:",
        theme_id="sand",
    ),
    # ---- Пекарня -----------------------------------------------------------
    _tpl(
        "bakery",
        "small",
        description="Пекарня біля дому: хліб, випічка, самовивіз.",
        welcome_text="Вітаємо в {business_name}!\nСвіжа випічка — оберіть і заберіть.",
        suggested_products=(
            SuggestedProduct("Багет", 45, "Хліб"),
            SuggestedProduct("Круасан", 55, "Випічка"),
            SuggestedProduct("Сирник", 70, "Десерти"),
        ),
        feature_hints=("Передзамовлення на ранок",),
        catalog_text="Оберіть випічку:",
        theme_id="clay",
    ),
    _tpl(
        "bakery",
        "medium",
        description="Пекарня з доставкою по району.",
        welcome_text="Вітаємо в {business_name}!\nХліб і десерти — замовлення на сьогодні.",
        suggested_products=(
            SuggestedProduct("Багет", 48, "Хліб"),
            SuggestedProduct("Бородинський", 52, "Хліб"),
            SuggestedProduct("Круасан", 58, "Випічка"),
            SuggestedProduct("Торт дня", 420, "Десерти"),
        ),
        feature_hints=("Доставка", "Mini App"),
        catalog_text="Оберіть випічку:",
        theme_id="clay",
    ),
    _tpl(
        "bakery",
        "large",
        description="Мережа пекарень або виробництво з вітриною.",
        welcome_text="Вітаємо в {business_name}!\nПовний асортимент — замовляйте на точку або з доставкою.",
        suggested_products=(
            SuggestedProduct("Багет", 50, "Хліб"),
            SuggestedProduct("Бородинський", 55, "Хліб"),
            SuggestedProduct("Круасан", 62, "Випічка"),
            SuggestedProduct("Торт дня", 490, "Десерти"),
            SuggestedProduct("Бокс печива", 280, "Набори"),
        ),
        feature_hints=("Кілька точок", "CRM замовлень"),
        catalog_text="Оберіть випічку:",
        theme_id="clay",
    ),
    # ---- Лавка -------------------------------------------------------------
    _tpl(
        "grocery",
        "small",
        description="Невелика лавка: бакалія і самовивіз.",
        welcome_text="Вітаємо в {business_name}!\nОберіть продукти — зберемо кошик.",
        suggested_products=(
            SuggestedProduct("Молоко 1 л", 42, "Молочне"),
            SuggestedProduct("Яйця 10 шт", 68, "Бакалія"),
            SuggestedProduct("Хліб", 28, "Хліб"),
        ),
        feature_hints=("Самовивіз",),
        catalog_text="Оберіть продукти:",
        theme_id="linen",
    ),
    _tpl(
        "grocery",
        "medium",
        description="Магазин продуктів із доставкою по району.",
        welcome_text="Вітаємо в {business_name}!\nКошик із полиці — доставимо або заберіть самі.",
        suggested_products=(
            SuggestedProduct("Молоко 1 л", 44, "Молочне"),
            SuggestedProduct("Яйця 10 шт", 72, "Бакалія"),
            SuggestedProduct("Сир 300 г", 96, "Молочне"),
            SuggestedProduct("Кава мелена", 210, "Бакалія"),
        ),
        feature_hints=("Доставка", "XML-каталог"),
        catalog_text="Оберіть продукти:",
        theme_id="linen",
    ),
    _tpl(
        "grocery",
        "large",
        description="Велика лавка або мінімаркет з повним каталогом.",
        welcome_text="Вітаємо в {business_name}!\nКаталог на кожен день — замовляйте онлайн.",
        suggested_products=(
            SuggestedProduct("Молоко 1 л", 46, "Молочне"),
            SuggestedProduct("Яйця 10 шт", 75, "Бакалія"),
            SuggestedProduct("Сир 300 г", 110, "Молочне"),
            SuggestedProduct("Кава мелена", 230, "Бакалія"),
            SuggestedProduct("Набір на тиждень", 890, "Набори"),
        ),
        feature_hints=("Великий каталог", "CRM"),
        catalog_text="Оберіть продукти:",
        theme_id="linen",
    ),
    # ---- Техніка -----------------------------------------------------------
    _tpl(
        "electronics",
        "small",
        description="Невеликий магазин гаджетів і аксесуарів.",
        welcome_text="Вітаємо в {business_name}!\nОберіть гаджет або аксесуар.",
        suggested_products=(
            SuggestedProduct("Кабель USB-C", 250, "Аксесуари"),
            SuggestedProduct("Чохол", 390, "Аксесуари"),
            SuggestedProduct("Power bank", 890, "Гаджети"),
        ),
        feature_hints=("Артикули", "Самовивіз"),
        catalog_text="Оберіть товар:",
        theme_id="ink",
    ),
    _tpl(
        "electronics",
        "medium",
        description="Магазин техніки з гарантією та доставкою.",
        welcome_text="Вітаємо в {business_name}!\nКаталог техніки — замовлення з доставкою.",
        suggested_products=(
            SuggestedProduct("Кабель USB-C", 270, "Аксесуари"),
            SuggestedProduct("Навушники", 1290, "Аудіо"),
            SuggestedProduct("Power bank", 990, "Гаджети"),
            SuggestedProduct("Колонка", 1590, "Аудіо"),
        ),
        feature_hints=("XML/YML імпорт", "CRM"),
        catalog_text="Оберіть товар:",
        theme_id="ink",
    ),
    _tpl(
        "electronics",
        "large",
        description="Великий магазин або мережа техніки.",
        welcome_text="Вітаємо в {business_name}!\nПовний каталог — замовляйте онлайн.",
        suggested_products=(
            SuggestedProduct("Кабель USB-C", 290, "Аксесуари"),
            SuggestedProduct("Навушники", 1490, "Аудіо"),
            SuggestedProduct("Power bank", 1190, "Гаджети"),
            SuggestedProduct("Колонка", 1890, "Аудіо"),
            SuggestedProduct("Планшет", 8990, "Техніка"),
        ),
        feature_hints=("Великий каталог", "Інтеграція з CRM"),
        catalog_text="Оберіть товар:",
        theme_id="ink",
    ),
    # ---- Прикраси ----------------------------------------------------------
    _tpl(
        "jewelry",
        "small",
        description="Майстерня прикрас: каталог і самовивіз.",
        welcome_text="Вітаємо в {business_name}!\nОберіть прикрасу з вітрини.",
        suggested_products=(
            SuggestedProduct("Каблучка", 1200, "Каблучки"),
            SuggestedProduct("Сережки", 890, "Сережки"),
            SuggestedProduct("Браслет", 760, "Браслети"),
        ),
        feature_hints=("Фото виробів",),
        catalog_text="Оберіть прикрасу:",
        theme_id="mist",
    ),
    _tpl(
        "jewelry",
        "medium",
        description="Салон прикрас із доставкою.",
        welcome_text="Вітаємо в {business_name}!\nКаталог прикрас — замовлення в боті або Mini App.",
        suggested_products=(
            SuggestedProduct("Каблучка", 1450, "Каблучки"),
            SuggestedProduct("Сережки", 980, "Сережки"),
            SuggestedProduct("Браслет", 860, "Браслети"),
            SuggestedProduct("Кулон", 720, "Кулони"),
        ),
        feature_hints=("Mini App-вітрина",),
        catalog_text="Оберіть прикрасу:",
        theme_id="mist",
    ),
    _tpl(
        "jewelry",
        "large",
        description="Ювелірний салон з широким каталогом.",
        welcome_text="Вітаємо в {business_name}!\nПовна вітрина — замовляйте онлайн.",
        suggested_products=(
            SuggestedProduct("Каблучка", 2100, "Каблучки"),
            SuggestedProduct("Сережки", 1600, "Сережки"),
            SuggestedProduct("Браслет", 1400, "Браслети"),
            SuggestedProduct("Кулон", 990, "Кулони"),
            SuggestedProduct("Подарунковий набір", 3200, "Набори"),
        ),
        feature_hints=("Великий каталог", "CRM клієнтів"),
        catalog_text="Оберіть прикрасу:",
        theme_id="mist",
    ),
    # ---- Піцерія -----------------------------------------------------------
    _tpl(
        "pizza",
        "small",
        description="Невелика піцерія: меню і самовивіз, плюс столик.",
        welcome_text="Вітаємо в {business_name}!\nЗамовте піцу або забронюйте столик.",
        book_label="Забронювати столик",
        suggested_services=(
            SuggestedService("Столик на 2", 0, 60, "Без передоплати"),
            SuggestedService("Столик на 4", 0, 60),
        ),
        suggested_products=(
            SuggestedProduct("Маргарита 30 см", 189, "Піца"),
            SuggestedProduct("Пепероні 30 см", 229, "Піца"),
            SuggestedProduct("Кола 0.5", 35, "Напої"),
        ),
        feature_hints=("QR на стіл", "Самовивіз"),
        theme_id="clay",
        **_CAFE_UX,
    ),
    _tpl(
        "pizza",
        "medium",
        description="Піцерія з доставкою і бронюванням столиків.",
        welcome_text="Вітаємо в {business_name}!\nПіца, напої, столик — усе в одному боті.",
        book_label="Забронювати столик",
        suggested_services=(
            SuggestedService("Столик на 2", 0, 90),
            SuggestedService("Столик на 4", 0, 90),
            SuggestedService("Столик на компанію", 0, 120),
        ),
        suggested_products=(
            SuggestedProduct("Маргарита 30 см", 199, "Піца"),
            SuggestedProduct("Пепероні 30 см", 249, "Піца"),
            SuggestedProduct("Чотири сири 30 см", 269, "Піца"),
            SuggestedProduct("Кола 0.5", 38, "Напої"),
        ),
        feature_hints=("Доставка", "Mini App"),
        theme_id="clay",
        **_CAFE_UX,
    ),
    _tpl(
        "pizza",
        "large",
        description="Мережа піцерій: меню, доставка, кілька залів.",
        welcome_text="Вітаємо в {business_name}!\nОберіть точку, піцу або столик.",
        book_label="Забронювати столик",
        suggested_services=(
            SuggestedService("Столик на 2", 0, 90),
            SuggestedService("Столик на 4", 0, 90),
            SuggestedService("Столик на компанію", 0, 120),
            SuggestedService("Тераса", 0, 90),
        ),
        suggested_products=(
            SuggestedProduct("Маргарита 30 см", 219, "Піца"),
            SuggestedProduct("Пепероні 30 см", 269, "Піца"),
            SuggestedProduct("Чотири сири 30 см", 289, "Піца"),
            SuggestedProduct("М'ясна 40 см", 359, "Піца"),
            SuggestedProduct("Кола 0.5", 40, "Напої"),
        ),
        feature_hints=("Кілька точок", "CRM"),
        theme_id="clay",
        **_CAFE_UX,
    ),
]

TEMPLATES: dict[str, VerticalTemplate] = {t.id: t for t in _TEMPLATE_LIST}

# Free-tier default: the single template a Start-plan business can apply
# without upgrading. Kept as the most common solo-business niche.
FREE_TEMPLATE_ID = "manicure_small"


def list_templates() -> list[VerticalTemplate]:
    """All templates, ordered size-major (small, medium, large) then by niche."""
    order: list[str] = []
    for size in SIZE_ORDER:
        for niche in NICHE_ORDER:
            tpl_id = f"{niche}_{size}"
            if tpl_id in TEMPLATES:
                order.append(tpl_id)
    return [TEMPLATES[k] for k in order]


def list_templates_for_size(size: str) -> list[VerticalTemplate]:
    return [t for t in list_templates() if t.size == size]


def get_template(template_id: str) -> VerticalTemplate | None:
    return TEMPLATES.get(template_id)


def template_step_overrides(
    template: VerticalTemplate, business_name: str
) -> dict[str, dict[str, Any]]:
    """bot_ui_config step payloads this template should apply (Ukrainian)."""
    payloads: dict[str, dict[str, Any]] = {
        "welcome": {
            "text": template.welcome_text.format(business_name=business_name),
            "buttons": [{"id": "book", "label": template.book_label}],
        },
        "services": {"text": template.services_text},
    }
    if template.order_label:
        payloads["welcome"]["buttons"].append({"id": "order", "label": template.order_label})
    if template.catalog_text:
        payloads["catalog"] = {"text": template.catalog_text}
    if template.mode == "shop":
        payloads["welcome"]["buttons"] = [{"id": "catalog", "label": template.book_label}]
        payloads["catalog"] = {"text": template.catalog_text or template.services_text}
    optional_texts = {
        "date": template.date_text,
        "time": template.time_text,
        "contacts": template.contacts_text,
        "confirm": template.confirm_text,
        "success": template.success_text,
        "unavailable": template.unavailable_text,
        "owner_notify": template.owner_notify_text,
    }
    for step, text in optional_texts.items():
        if text:
            payloads.setdefault(step, {})["text"] = text
    if template.confirm_label or template.cancel_label:
        confirm = payloads.setdefault("confirm", {})
        confirm["buttons"] = [
            {"id": "confirm", "label": template.confirm_label or "Підтвердити"},
            {"id": "cancel", "label": template.cancel_label or "Скасувати"},
        ]
    return payloads


def build_template_bot_config(template: VerticalTemplate, business_name: str) -> dict[str, Any]:
    cfg = default_bot_ui_config(business_name)
    cfg["bot_display_name"] = business_name
    for step, payload in template_step_overrides(template, business_name).items():
        cfg["steps"].setdefault(step, {})
        cfg["steps"][step].update(payload)
    cfg["template_id"] = template.id
    cfg["theme_id"] = template.theme_id
    return deepcopy(cfg)

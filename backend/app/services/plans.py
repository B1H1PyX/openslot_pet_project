"""Subscription plans and feature entitlements (config-driven MVP)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.config import get_settings
from app.core.i18n import tr
from app.db.models import PlanCode, Subscription, SubscriptionStatus
from app.services.platform import (
    platform_business_from,
    platform_limit,
    platform_price,
)

PLAN_ORDER: tuple[str, ...] = (
    PlanCode.start.value,
    PlanCode.basic.value,
    PlanCode.pro.value,
    PlanCode.plus.value,
    PlanCode.business.value,
)

BILLING_PERIODS: dict[str, int] = {"monthly": 1, "annual": 12}


@dataclass(frozen=True)
class PlanDef:
    code: str
    name: str
    price_uah: int | None  # None = custom/negotiated price (Business), not a fixed amount
    tagline: str
    description: str
    max_services: int
    max_blocks: int
    service_photos: bool
    templates: bool  # apply any vertical template
    template_limit: int  # 1 = only current/default; high = all
    channel_gate: bool
    remove_branding: bool
    reminders: bool
    referrals: bool
    priority_support: bool
    reviews: bool = False
    portfolio_limit: int = 0
    waitlist: bool = False
    catalog: bool = False
    orders: bool = False
    crm: bool = False
    qr_kit: bool = True
    max_products: int = 0
    max_projects: int = 1
    max_members: int = 1
    max_monthly_volume: int = 0
    is_custom_price: bool = False
    cta_label: str = ""
    cta_href: str = ""
    value_note: str = ""
    features_yes: tuple[str, ...] = field(default_factory=tuple)
    features_no: tuple[str, ...] = field(default_factory=tuple)

    @property
    def price_annual_uah(self) -> int | None:
        """Yearly prepay total: `annual_months_free` months come free."""
        if self.price_uah is None or self.price_uah <= 0:
            return None
        settings = get_settings()
        from app.services.platform import cached_platform

        free = int(cached_platform().get("annual_months_free") or settings.annual_months_free)
        billed_months = max(1, 12 - free)
        return self.price_uah * billed_months

    @property
    def annual_savings_uah(self) -> int:
        annual = self.price_annual_uah
        if annual is None or self.price_uah is None:
            return 0
        return self.price_uah * 12 - annual

    @property
    def price_annual_per_month_uah(self) -> int:
        annual = self.price_annual_uah
        if annual is None:
            return 0
        return round(annual / 12)


def _plans() -> dict[str, PlanDef]:
    s = get_settings()
    start_price = platform_price("start")
    if start_price is None:
        start_price = s.plan_start_price_uah
    basic_price = platform_price("basic")
    if basic_price is None:
        basic_price = s.plan_basic_price_uah
    pro_price = platform_price("pro")
    if pro_price is None:
        pro_price = s.plan_pro_price_uah
    plus_price = platform_price("plus")
    if plus_price is None:
        plus_price = s.plan_plus_price_uah
    business_from = platform_business_from()
    start_services = platform_limit("start_max_services", s.plan_start_max_services)
    basic_services = platform_limit("basic_max_services", s.plan_basic_max_services)
    pro_services = platform_limit("pro_max_services", s.plan_pro_max_services)
    plus_services = platform_limit("plus_max_services", s.plan_plus_max_services)
    biz_services = platform_limit("business_max_services", s.plan_business_max_services)
    start_blocks = platform_limit("start_max_blocks", s.plan_start_max_blocks)
    basic_blocks = platform_limit("basic_max_blocks", s.plan_basic_max_blocks)
    pro_blocks = platform_limit("pro_max_blocks", s.plan_pro_max_blocks)
    plus_blocks = platform_limit("plus_max_blocks", s.plan_plus_max_blocks)
    biz_blocks = platform_limit("business_max_blocks", s.plan_business_max_blocks)
    start_products = platform_limit("start_max_products", s.plan_start_max_products)
    basic_products = platform_limit("basic_max_products", s.plan_basic_max_products)
    pro_products = platform_limit("pro_max_products", s.plan_pro_max_products)
    plus_products = platform_limit("plus_max_products", s.plan_plus_max_products)
    biz_products = platform_limit("business_max_products", s.plan_business_max_products)
    start_projects = platform_limit("start_max_projects", s.plan_start_max_projects)
    basic_projects = platform_limit("basic_max_projects", s.plan_basic_max_projects)
    pro_projects = platform_limit("pro_max_projects", s.plan_pro_max_projects)
    plus_projects = platform_limit("plus_max_projects", s.plan_plus_max_projects)
    biz_projects = platform_limit("business_max_projects", s.plan_business_max_projects)
    start_members = platform_limit("start_max_members", s.plan_start_max_members)
    basic_members = platform_limit("basic_max_members", s.plan_basic_max_members)
    pro_members = platform_limit("pro_max_members", s.plan_pro_max_members)
    plus_members = platform_limit("plus_max_members", s.plan_plus_max_members)
    biz_members = platform_limit("business_max_members", s.plan_business_max_members)
    basic_pf = platform_limit("basic_portfolio_limit", s.plan_basic_portfolio_limit)
    pro_pf = platform_limit("pro_portfolio_limit", s.plan_pro_portfolio_limit)
    plus_pf = platform_limit("plus_portfolio_limit", s.plan_plus_portfolio_limit)
    biz_pf = platform_limit("business_portfolio_limit", s.plan_business_portfolio_limit)
    return {
        PlanCode.start.value: PlanDef(
            code=PlanCode.start.value,
            name="Start",
            price_uah=start_price,
            tagline=tr("Безкоштовний мінімум після trial — з брендингом OpenSlot"),
            description=tr(
                "Мінімум після trial: одна послуга або невеликий каталог, сторінка й QR. "
                "Без нагадувань і фото. Основна пропозиція — конструктор / Basic+."
            ),
            max_services=start_services,
            max_blocks=start_blocks,
            service_photos=False,
            templates=False,
            template_limit=1,
            channel_gate=False,
            remove_branding=False,
            reminders=False,
            referrals=True,
            priority_support=False,
            reviews=False,
            portfolio_limit=0,
            waitlist=False,
            catalog=True,
            orders=True,
            crm=False,
            qr_kit=True,
            max_products=start_products,
            max_projects=start_projects,
            max_members=start_members,
            cta_label=tr("Залишитись на Start"),
            cta_href="/app/billing/builder",
            value_note=tr("Після trial · з брендингом OpenSlot"),
            features_yes=(
                tr(
                    "До {services} послуги або {products} товарів/страв",
                    services=start_services,
                    products=start_products,
                ),
                tr(
                    "{projects} проєкт · лише власник у команді",
                    projects=start_projects,
                ),
                tr("Сторінка запису, вітрини чи меню + QR-коди"),
                tr("Кабінет власника й реферальна програма"),
                tr("Бронювання столика або замовлення з меню (кафе)"),
            ),
            features_no=(
                tr("Фото послуг і товарів"),
                tr("Шаблони ніш і дизайну"),
                tr("Нагадування клієнтам"),
                tr("Відгуки, портфоліо, база клієнтів"),
                tr("Зняття брендингу"),
            ),
        ),
        PlanCode.basic.value: PlanDef(
            code=PlanCode.basic.value,
            name="Basic",
            price_uah=basic_price,
            tagline=tr("Один майстер, бутик чи кавʼярня: фото, нагадування, відгуки"),
            description=tr(
                "Для тих, хто вже приймає записи чи замовлення: фото, "
                "готові тексти, нагадування й відгуки."
            ),
            max_services=basic_services,
            max_blocks=basic_blocks,
            service_photos=True,
            templates=True,
            template_limit=99,
            channel_gate=False,
            remove_branding=False,
            reminders=True,
            referrals=True,
            priority_support=False,
            reviews=True,
            portfolio_limit=basic_pf,
            waitlist=False,
            catalog=True,
            orders=True,
            crm=False,
            qr_kit=True,
            max_products=basic_products,
            max_projects=basic_projects,
            max_members=basic_members,
            cta_label=tr("Взяти набір Basic"),
            cta_href="/app/billing?plan=basic",
            value_note=tr("≈ вартість однієї послуги або кількох замовлень на місяць"),
            features_yes=(
                tr(
                    "До {services} послуг і {products} товарів/страв",
                    services=basic_services,
                    products=basic_products,
                ),
                tr(
                    "{projects} проєкт · лише власник у команді",
                    projects=basic_projects,
                ),
                tr("Фото каталогу й портфоліо ({works} робіт)", works=basic_pf),
                tr("Шаблони ніш: краса, магазин, кафе, ресторан…"),
                tr("Нагадування за 24 год — менше неявок"),
                tr("Відгуки клієнтів з модерацією"),
            ),
            features_no=(
                tr("Лист очікування на зайняті слоти"),
                tr("Перевірка підписки на Telegram-канал"),
                tr("Підключення зовнішньої бази клієнтів"),
                tr("Зняття брендингу OpenSlot"),
            ),
        ),
        PlanCode.pro.value: PlanDef(
            code=PlanCode.pro.value,
            name="Pro",
            price_uah=pro_price,
            tagline=tr("Салон, магазин чи кафе: база клієнтів і лист очікування"),
            description=tr(
                "Повний набір: запис і замовлення, база клієнтів, "
                "лист очікування, перевірка Telegram-каналу."
            ),
            max_services=pro_services,
            max_blocks=pro_blocks,
            service_photos=True,
            templates=True,
            template_limit=99,
            channel_gate=True,
            remove_branding=False,
            reminders=True,
            referrals=True,
            priority_support=False,
            reviews=True,
            portfolio_limit=pro_pf,
            waitlist=True,
            catalog=True,
            orders=True,
            crm=True,
            qr_kit=True,
            max_products=pro_products,
            max_projects=pro_projects,
            max_members=pro_members,
            cta_label=tr("Взяти набір Pro"),
            cta_href="/app/billing?plan=pro",
            value_note=tr("Окупається з 1–2 повернених клієнтів на місяць"),
            features_yes=(
                tr(
                    "До {services} послуг і {products} товарів/страв",
                    services=pro_services,
                    products=pro_products,
                ),
                tr(
                    "До {projects} проєктів і {members} людей у команді",
                    projects=pro_projects,
                    members=pro_members,
                ),
                tr("Усе з набору Basic"),
                tr("Лист очікування на зайняті слоти"),
                tr("База клієнтів і підключення KeyCRM / Bitrix"),
                tr("Перевірка підписки на Telegram-канал"),
            ),
            features_no=(
                tr("Зняття брендингу OpenSlot"),
                tr("Пріоритетна підтримка"),
            ),
        ),
        PlanCode.plus.value: PlanDef(
            code=PlanCode.plus.value,
            name="Plus",
            price_uah=plus_price,
            tagline=tr("Студія, магазин або кафе з командою: свій бренд"),
            description=tr(
                "Більше лімітів, сторінка без напису OpenSlot і пріоритетна підтримка "
                "для активніших команд."
            ),
            max_services=plus_services,
            max_blocks=plus_blocks,
            service_photos=True,
            templates=True,
            template_limit=99,
            channel_gate=True,
            remove_branding=True,
            reminders=True,
            referrals=True,
            priority_support=True,
            reviews=True,
            portfolio_limit=plus_pf,
            waitlist=True,
            catalog=True,
            orders=True,
            crm=True,
            qr_kit=True,
            max_products=plus_products,
            max_projects=plus_projects,
            max_members=plus_members,
            cta_label=tr("Взяти набір Plus"),
            cta_href="/app/billing?plan=plus",
            value_note=tr("Дешевше за один пропущений візит або замовлення на тиждень"),
            features_yes=(
                tr(
                    "До {services} послуг і {products} товарів/страв",
                    services=plus_services,
                    products=plus_products,
                ),
                tr(
                    "До {projects} проєктів і {members} людей у команді",
                    projects=plus_projects,
                    members=plus_members,
                ),
                tr("Усе з набору Pro"),
                tr("До {blocks} блоків часу", blocks=plus_blocks),
                tr("Сторінка без брендингу OpenSlot"),
                tr("Пріоритетна підтримка"),
            ),
            features_no=(),
        ),
        PlanCode.business.value: PlanDef(
            code=PlanCode.business.value,
            name="Business",
            price_uah=None,
            tagline=tr("Мережі салонів, магазинів і закладів — індивідуально"),
            description=tr(
                "Максимум лімітів для мереж філій, кількох закладів чи великого "
                "каталогу. Ціна обговорюється індивідуально."
            ),
            max_services=biz_services,
            max_blocks=biz_blocks,
            service_photos=True,
            templates=True,
            template_limit=99,
            channel_gate=True,
            remove_branding=True,
            reminders=True,
            referrals=True,
            priority_support=True,
            reviews=True,
            portfolio_limit=biz_pf,
            waitlist=True,
            catalog=True,
            orders=True,
            crm=True,
            qr_kit=True,
            max_products=biz_products,
            max_projects=biz_projects,
            max_members=biz_members,
            is_custom_price=True,
            cta_label=tr("Зв'язатися з нами"),
            cta_href="/contacts",
            value_note=tr("від {business_from} грн/міс", business_from=business_from),
            features_yes=(
                tr(
                    "До {services} послуг і {products} товарів/страв",
                    services=biz_services,
                    products=biz_products,
                ),
                tr(
                    "До {projects} проєктів і {members} користувачів у команді",
                    projects=biz_projects,
                    members=biz_members,
                ),
                tr("Усе з тарифу Plus"),
                tr("Виділений менеджер і онбординг команди"),
                tr("Перенесення бази клієнтів, каталогу й навчання"),
                tr("Індивідуальні умови оплати та рахунок для ФОП/ТОВ"),
            ),
            features_no=(),
        ),
    }


def list_plans() -> list[PlanDef]:
    plans = _plans()
    return [plans[c] for c in PLAN_ORDER]


def list_pricing_plans() -> list[PlanDef]:
    """Public /pricing table: paid presets + Business. No Start forever column."""
    return [p for p in list_plans() if p.code != PlanCode.start.value]


def get_plan(code: str | PlanCode | None) -> PlanDef:
    plans = _plans()
    key = (code.value if isinstance(code, PlanCode) else code) or PlanCode.pro.value
    return plans.get(key) or plans[PlanCode.pro.value]


def normalize_plan_code(code: str | None) -> str:
    if code in PLAN_ORDER:
        return code
    return PlanCode.pro.value


def normalize_billing_period(period: str | None) -> str:
    return period if period in BILLING_PERIODS else "monthly"


def period_months(period: str | None) -> int:
    return BILLING_PERIODS[normalize_billing_period(period)]


def plan_price_for_period(plan: PlanDef, period: str | None) -> int | None:
    if normalize_billing_period(period) == "annual":
        return plan.price_annual_uah
    return plan.price_uah


def effective_plan_code(sub: Subscription | None) -> str:
    """Trial uses Pro entitlements; otherwise stored plan_code."""
    if not sub:
        return PlanCode.start.value
    if sub.status == SubscriptionStatus.trialing:
        return PlanCode.pro.value
    return normalize_plan_code(getattr(sub, "plan_code", None) or PlanCode.pro.value)


def entitlements_for(sub: Subscription | None, account_qty: dict | None = None) -> PlanDef:
    from app.services.billing_catalog import entitlements_from_qty, parse_addon_qty

    extra_projects = parse_addon_qty(account_qty).get("extra_project", 0)
    # Builder snapshot is the source of truth when present (incl. trial full snapshot).
    if sub is not None:
        raw = getattr(sub, "builder_config", None)
        if isinstance(raw, dict) and raw:
            from dataclasses import replace

            from app.services.billing_catalog import sku_unit
            from app.services.subscription_builder import to_entitlements

            plan = to_entitlements(raw)
            if extra_projects:
                return replace(
                    plan,
                    max_projects=plan.max_projects + extra_projects * sku_unit("extra_project"),
                )
            return plan
    if sub and sub.status == SubscriptionStatus.trialing:
        plan = get_plan(PlanCode.pro.value)
        if extra_projects:
            from dataclasses import replace

            from app.services.billing_catalog import sku_unit

            return replace(
                plan,
                max_projects=plan.max_projects + extra_projects * sku_unit("extra_project"),
            )
        return plan
    raw_qty = getattr(sub, "addon_qty", None) if sub else None
    if raw_qty is not None:
        merged = parse_addon_qty(raw_qty)
        if extra_projects:
            merged["extra_project"] = merged.get("extra_project", 0) + extra_projects
        return entitlements_from_qty(merged)
    plan = get_plan(effective_plan_code(sub))
    if extra_projects:
        from dataclasses import replace

        from app.services.billing_catalog import sku_unit

        return replace(
            plan,
            max_projects=plan.max_projects + extra_projects * sku_unit("extra_project"),
        )
    return plan


def has_feature(sub: Subscription | None, feature: str) -> bool:
    ent = entitlements_for(sub)
    mapping: dict[str, bool] = {
        "service_photos": ent.service_photos,
        "templates": ent.templates,
        "channel_gate": ent.channel_gate,
        "remove_branding": ent.remove_branding,
        "reminders": ent.reminders,
        "referrals": ent.referrals,
        "priority_support": ent.priority_support,
        "reviews": ent.reviews,
        "waitlist": ent.waitlist,
        "portfolio": ent.portfolio_limit > 0,
        "catalog": ent.catalog,
        "orders": ent.orders,
        "crm": ent.crm,
        "qr_kit": ent.qr_kit,
    }
    return bool(mapping.get(feature, False))


def _price_label(plan: PlanDef) -> str:
    if plan.is_custom_price or plan.price_uah is None:
        return tr("Індивідуально")
    if plan.price_uah == 0:
        return tr("Безкоштовно")
    return tr("{n} грн", n=plan.price_uah)


def _annual_label(plan: PlanDef) -> str:
    annual = plan.price_annual_uah
    if plan.is_custom_price or plan.price_uah is None:
        return tr("Індивідуально")
    if annual is None:
        return tr("Безкоштовно")
    return tr("{n} грн (−{saved})", n=annual, saved=plan.annual_savings_uah)


def plan_comparison_rows(*, include_start: bool = False) -> list[dict[str, Any]]:
    """Rows for pricing comparison table. Start omitted on public /pricing by default."""
    plans = list_plans() if include_start else list_pricing_plans()
    rows = [
        {
            "label": tr("Ціна / міс"),
            "by_plan": {p.code: _price_label(p) for p in plans},
        },
        {
            "label": tr("Ціна / рік (2 місяці в подарунок)"),
            "by_plan": {p.code: _annual_label(p) for p in plans},
        },
        {
            "label": tr("Макс. послуг"),
            "by_plan": {p.code: str(p.max_services) for p in plans},
        },
        {
            "label": tr("Макс. товарів / страв у меню"),
            "by_plan": {p.code: str(p.max_products) for p in plans},
        },
        {
            "label": tr("Проєкти"),
            "by_plan": {p.code: str(p.max_projects) for p in plans},
        },
        {
            "label": tr("Користувачі в проєкті"),
            "by_plan": {p.code: str(p.max_members) for p in plans},
        },
        {
            "label": tr("Макс. блоків часу"),
            "by_plan": {p.code: str(p.max_blocks) for p in plans},
        },
        {
            "label": tr("Фото послуг"),
            "by_plan": {p.code: p.service_photos for p in plans},
        },
        {
            "label": tr("Портфоліо робіт"),
            "by_plan": {
                p.code: (str(p.portfolio_limit) if p.portfolio_limit else False) for p in plans
            },
        },
        {
            "label": tr("Відгуки клієнтів"),
            "by_plan": {p.code: p.reviews for p in plans},
        },
        {
            "label": tr("Лист очікування"),
            "by_plan": {p.code: p.waitlist for p in plans},
        },
        {
            "label": tr("Шаблони ніш"),
            "by_plan": {p.code: p.templates for p in plans},
        },
        {
            "label": tr("Перевірка каналу Telegram"),
            "by_plan": {p.code: p.channel_gate for p in plans},
        },
        {
            "label": tr("Нагадування клієнтам"),
            "by_plan": {p.code: p.reminders for p in plans},
        },
        {
            "label": tr("Правила скасування й передоплати"),
            "by_plan": {p.code: True for p in plans},
        },
        {
            "label": tr("QR-коди (сторінка, стіл, бот)"),
            "by_plan": {p.code: p.qr_kit for p in plans},
        },
        {
            "label": tr("Каталог товарів / меню кафе"),
            "by_plan": {p.code: p.catalog for p in plans},
        },
        {
            "label": tr("Замовлення (магазин і кафе)"),
            "by_plan": {p.code: p.orders for p in plans},
        },
        {
            "label": tr("База клієнтів / інтеграції"),
            "by_plan": {p.code: p.crm for p in plans},
        },
        {
            "label": tr("Реферали (−20%)"),
            "by_plan": {p.code: p.referrals for p in plans},
        },
        {
            "label": tr("Зняття брендингу OpenSlot"),
            "by_plan": {p.code: p.remove_branding for p in plans},
        },
        {
            "label": tr("Пріоритетна підтримка"),
            "by_plan": {p.code: p.priority_support for p in plans},
        },
    ]
    return rows

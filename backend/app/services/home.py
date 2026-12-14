"""Owner-home overview: activation next step, polish checklist, open CRM tasks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.i18n import tr
from app.core.security import utcnow
from app.db.models import (
    Appointment,
    AppointmentStatus,
    CrmTask,
    Order,
    OrderStatus,
    PortfolioImage,
    Product,
    Resource,
    Service,
    WaitlistEntry,
    WaitlistStatus,
    WorkingHours,
)
from app.services.reviews import pending_review_count, rating_summary
from app.services.vertical import (
    business_mode,
    has_bookings,
    has_catalog,
    is_hospitality,
    is_shop,
)


@dataclass
class HomeOverview:
    tz: ZoneInfo
    today: date
    tomorrow: date
    today_appointments: list
    tomorrow_appointments: list
    services_count: int
    products_count: int
    today_orders: int
    has_service: bool
    has_products: bool
    has_schedule: bool
    setup_complete: bool
    bot_connected: bool
    portfolio_count: int
    waitlist_open: int
    reviews_pending: int
    rating: object
    open_crm_tasks: list
    checklist: list[dict[str, object]]
    next_step: dict[str, object] | None
    done_steps: int
    setup_percent: int
    activation_steps: list[dict[str, object]]
    total_steps: int


def _step(
    key: str,
    *,
    done: bool,
    title: str,
    hint: str,
    href: str,
    cta: str,
) -> dict[str, object]:
    return {
        "key": key,
        "done": done,
        "title": title,
        "hint": hint,
        "href": href,
        "cta": cta,
    }


def activation_steps(
    business,
    *,
    has_service: bool,
    has_products: bool,
    has_schedule: bool,
    bot_connected: bool,
    has_first_booking: bool,
    has_first_order: bool,
    resources_count: int,
) -> list[dict[str, object]]:
    """Single primary path to first value, by business mode.

    GTM week: appointments → тестовий запис for masters.
    Shop → 1 товар → замовлення. Hospitality → 1 ресурс → слот.
    """
    public = f"/b/{business.slug}"
    mode = business_mode(business)
    steps: list[dict[str, object]] = []

    if mode == "appointments" or (has_bookings(business) and not has_catalog(business)):
        steps.append(
            _step(
                "service",
                done=has_service,
                title=tr("Додайте першу послугу"),
                hint=tr("Назва, тривалість і ціна — далі зробите тестовий запис за пару хвилин."),
                href="/app/services",
                cta=tr("Додати послугу"),
            )
        )
        steps.append(
            _step(
                "test_booking",
                done=has_first_booking,
                title=tr("Зробіть тестовий запис"),
                hint=tr(
                    "Відкрийте сторінку запису й запишіться самі — так перевірите, що все працює."
                ),
                href=public,
                cta=tr("Відкрити сторінку запису"),
            )
        )
        steps.append(
            _step(
                "bot",
                done=bot_connected,
                title=tr("Підключіть Telegram-бота"),
                hint=tr("Клієнти зможуть записуватись у Telegram, а ви отримаєте сповіщення."),
                href="/app/bot",
                cta=tr("Підключити бота"),
            )
        )
        return steps

    if is_shop(business):
        steps.append(
            _step(
                "catalog",
                done=has_products,
                title=tr("Додайте перший товар"),
                hint=tr("Одна позиція з ціною — достатньо, щоб прийняти тестове замовлення."),
                href="/app/products",
                cta=tr("Додати товар"),
            )
        )
        steps.append(
            _step(
                "test_order",
                done=has_first_order,
                title=tr("Зробіть тестове замовлення"),
                hint=tr("Відкрийте вітрину й оформіть замовлення самі — перевірите шлях клієнта."),
                href=public,
                cta=tr("Відкрити вітрину"),
            )
        )
        steps.append(
            _step(
                "bot",
                done=bot_connected,
                title=tr("Підключіть Telegram-бота"),
                hint=tr("Замовлення й сповіщення зручніше отримувати в Telegram."),
                href="/app/bot",
                cta=tr("Підключити бота"),
            )
        )
        return steps

    # hospitality (and fallback catalog+bookings)
    steps.append(
        _step(
            "resource",
            done=resources_count >= 1,
            title=tr("Додайте столик або залу"),
            hint=tr("Потрібен хоча б один ресурс, щоб відкрити слот для гостей."),
            href="/app/settings",
            cta=tr("Відкрити налаштування"),
        )
    )
    steps.append(
        _step(
            "schedule",
            done=has_schedule,
            title=tr("Вкажіть години роботи"),
            hint=tr("Гості бачать лише час, коли заклад відкритий."),
            href="/app/schedule",
            cta=tr("Відкрити графік"),
        )
    )
    steps.append(
        _step(
            "test_slot",
            done=has_first_booking,
            title=tr("Зробіть тестове бронювання слота"),
            hint=tr("Відкрийте сторінку для гостей і забронюйте слот самі."),
            href=public,
            cta=tr("Відкрити сторінку"),
        )
    )
    steps.append(
        _step(
            "bot",
            done=bot_connected,
            title=tr("Підключіть Telegram-бота"),
            hint=tr("Сповіщення про бронювання прийдуть у Telegram."),
            href="/app/bot",
            cta=tr("Підключити бота"),
        )
    )
    return steps


def polish_checklist(
    business,
    *,
    has_service: bool,
    has_products: bool = False,
    has_schedule: bool,
    bot_connected: bool,
    portfolio_count: int,
    rating_count: int,
) -> list[dict[str, object]]:
    """Secondary / ghost checklist — not the primary CTA."""
    steps: list[dict[str, object]] = []
    if has_catalog(business) and not is_shop(business):
        title = tr("Додайте меню") if is_hospitality(business) else tr("Додайте товари")
        steps.append(
            _step(
                "catalog",
                done=has_products,
                title=title,
                hint=tr("Вручну, шаблоном ніші або імпортом файлу."),
                href="/app/products",
                cta=tr("Додати позиції"),
            )
        )
    if has_bookings(business) and not is_hospitality(business):
        steps.append(
            _step(
                "schedule",
                done=has_schedule,
                title=tr("Перевірте графік роботи"),
                hint=tr("Клієнт бачить лише вільний час."),
                href="/app/schedule",
                cta=tr("Відкрити графік"),
            )
        )
        steps.append(
            _step(
                "policy",
                done=bool(business.cancellation_policy or business.prepay_note),
                title=tr("Правила скасування"),
                hint=tr("Клієнт бачить їх перед записом — менше неявок."),
                href="/app/settings",
                cta=tr("Додати правила"),
            )
        )
        steps.append(
            _step(
                "portfolio",
                done=portfolio_count > 0,
                title=tr("Додайте фото робіт"),
                hint=tr("Галерея допомагає новому клієнту обрати вас."),
                href="/app/portfolio",
                cta=tr("Додати фото"),
            )
        )
    elif is_shop(business):
        steps.append(
            _step(
                "schedule",
                done=has_schedule,
                title=tr("Вкажіть години роботи"),
                hint=tr("Клієнт бачить, коли можна забрати замовлення."),
                href="/app/schedule",
                cta=tr("Відкрити графік"),
            )
        )
    if has_bookings(business) or has_catalog(business):
        steps.append(
            _step(
                "reviews",
                done=rating_count > 0,
                title=tr("Зберіть перші відгуки"),
                hint=tr("Рейтинг на сторінці допомагає новим клієнтам."),
                href="/app/reviews",
                cta=tr("Відкрити відгуки"),
            )
        )
    # Keep unused params referenced for call-site stability / future polish.
    _ = (has_service, bot_connected)
    return steps


# Back-compat alias used by older imports/tests.
def setup_checklist(
    business,
    *,
    has_service: bool,
    has_products: bool = False,
    has_schedule: bool,
    bot_connected: bool,
    portfolio_count: int,
    rating_count: int,
    has_first_booking: bool = False,
    has_first_order: bool = False,
    resources_count: int = 1,
) -> list[dict[str, object]]:
    """Activation steps first (primary), then polish — for callers that expect one list."""
    activation = activation_steps(
        business,
        has_service=has_service,
        has_products=has_products,
        has_schedule=has_schedule,
        bot_connected=bot_connected,
        has_first_booking=has_first_booking,
        has_first_order=has_first_order,
        resources_count=resources_count,
    )
    polish = polish_checklist(
        business,
        has_service=has_service,
        has_products=has_products,
        has_schedule=has_schedule,
        bot_connected=bot_connected,
        portfolio_count=portfolio_count,
        rating_count=rating_count,
    )
    seen = {s["key"] for s in activation}
    return activation + [s for s in polish if s["key"] not in seen]


async def load_home_overview(db: AsyncSession, business) -> HomeOverview:
    tz = ZoneInfo(business.timezone)
    today = utcnow().astimezone(tz).date()
    start = datetime.combine(today, datetime.min.time(), tzinfo=tz)
    end = start + timedelta(days=2)

    appts = (
        (
            await db.execute(
                select(Appointment)
                .where(
                    Appointment.business_id == business.id,
                    Appointment.starts_at >= start,
                    Appointment.starts_at < end,
                    Appointment.status != AppointmentStatus.cancelled,
                )
                .options(
                    selectinload(Appointment.service),
                    selectinload(Appointment.customer),
                )
                .order_by(Appointment.starts_at)
            )
        )
        .scalars()
        .all()
    )
    tomorrow = today + timedelta(days=1)
    today_appts = [a for a in appts if a.starts_at.astimezone(tz).date() == today]
    tomorrow_appts = [a for a in appts if a.starts_at.astimezone(tz).date() == tomorrow]

    async def _count(model, *where):
        return (
            await db.execute(select(func.count()).select_from(model).where(*where))
        ).scalar_one()

    services_count = await _count(
        Service, Service.business_id == business.id, Service.is_active.is_(True)
    )
    products_count = await _count(
        Product, Product.business_id == business.id, Product.is_active.is_(True)
    )
    today_orders = await _count(
        Order,
        Order.business_id == business.id,
        Order.created_at >= start,
        Order.created_at < start + timedelta(days=1),
        Order.status != OrderStatus.cancelled,
    )
    appointments_total = await _count(
        Appointment,
        Appointment.business_id == business.id,
        Appointment.status != AppointmentStatus.cancelled,
    )
    orders_total = await _count(
        Order,
        Order.business_id == business.id,
        Order.status != OrderStatus.cancelled,
    )
    resources_count = await _count(
        Resource, Resource.business_id == business.id, Resource.is_active.is_(True)
    )
    open_days = await _count(
        WorkingHours,
        WorkingHours.business_id == business.id,
        WorkingHours.is_day_off.is_(False),
    )
    portfolio_count = await _count(PortfolioImage, PortfolioImage.business_id == business.id)
    waitlist_open = await _count(
        WaitlistEntry,
        WaitlistEntry.business_id == business.id,
        WaitlistEntry.status == WaitlistStatus.open,
    )
    bot_connected = bool(business.bot and business.bot.token and business.bot.is_active)
    has_service = services_count > 0
    has_products = products_count > 0
    has_schedule = open_days > 0
    has_first_booking = appointments_total > 0
    has_first_order = orders_total > 0
    setup_complete = (has_products if has_catalog(business) else has_service) and has_schedule
    reviews_pending = await pending_review_count(db, business.id)
    rating = await rating_summary(db, business.id)
    open_crm_tasks = (
        (
            await db.execute(
                select(CrmTask)
                .where(
                    CrmTask.business_id == business.id,
                    CrmTask.is_done.is_(False),
                )
                .options(selectinload(CrmTask.customer))
                .order_by(CrmTask.due_at.is_(None), CrmTask.due_at, CrmTask.id.desc())
                .limit(12)
            )
        )
        .scalars()
        .all()
    )

    activation = activation_steps(
        business,
        has_service=has_service,
        has_products=has_products,
        has_schedule=has_schedule,
        bot_connected=bot_connected,
        has_first_booking=has_first_booking,
        has_first_order=has_first_order,
        resources_count=resources_count,
    )
    checklist = polish_checklist(
        business,
        has_service=has_service,
        has_products=has_products,
        has_schedule=has_schedule,
        bot_connected=bot_connected,
        portfolio_count=portfolio_count,
        rating_count=rating.count,
    )
    done_steps = sum(1 for step in activation if step["done"])
    total_steps = len(activation) or 1
    setup_percent = round(done_steps * 100 / total_steps)
    next_step = next((step for step in activation if not step["done"]), None)
    return HomeOverview(
        tz=tz,
        today=today,
        tomorrow=tomorrow,
        today_appointments=today_appts,
        tomorrow_appointments=tomorrow_appts,
        services_count=services_count,
        products_count=products_count,
        today_orders=today_orders,
        has_service=has_service,
        has_products=has_products,
        has_schedule=has_schedule,
        setup_complete=setup_complete,
        bot_connected=bot_connected,
        portfolio_count=portfolio_count,
        waitlist_open=waitlist_open,
        reviews_pending=reviews_pending,
        rating=rating,
        open_crm_tasks=open_crm_tasks,
        checklist=checklist,
        next_step=next_step,
        done_steps=done_steps,
        setup_percent=setup_percent,
        activation_steps=activation,
        total_steps=total_steps,
    )
